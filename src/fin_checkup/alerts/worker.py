"""위험 공시 감시 워커.

관심종목으로 등록된 기업의 최근 공시를 훑어 위험 공시만 골라 알린다.

호출 절약이 설계의 중심이다. 관심종목이 100개라고 100번 호출하지 않는다 —
기간으로 한 번에 긁어 corp_code로 거를 수 있으면 그렇게 한다.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, timedelta

from fin_checkup.alerts.classify import (
    MARKET_WIDE_MIN_SEVERITY,
    RiskDisclosure,
    Severity,
    classify_all,
    same_event_key,
)
from fin_checkup.alerts.message import format_alert, format_channel_alert
from fin_checkup.alerts.telegram import Notifier
from fin_checkup.clock import kst_today
from fin_checkup.config import Settings
from fin_checkup.config import settings as default_settings
from fin_checkup.dart.client import DartClient
from fin_checkup.models import PblntfTy
from fin_checkup.storage import Cache, today_key

logger = logging.getLogger(__name__)

#: 공시검색을 이 유형들로 나눠 호출한다. 정기공시(A)는 위험 공시가 아니라 뺀다.
WATCH_TYPES: tuple[PblntfTy, ...] = (
    PblntfTy.MAJOR,  # B 주요사항보고 — 유상증자·CB/BW·부도·회생
    PblntfTy.ISSUANCE,  # C 발행공시
    PblntfTy.OWNERSHIP,  # D 지분공시 — 최대주주·대량보유
    PblntfTy.AUDIT,  # F 외부감사 — 감사보고서
    PblntfTy.EXCHANGE,  # I 거래소공시 — 관리종목·상장폐지
)

#: 유가(Y)·코스닥(K)·코넥스(N). 알림은 상장사만 본다 — 관심종목은 종목코드로 등록하고(`service.search`),
#: 사이트의 공시 수집(`disclosures.py`)도 같은 범위다. corp_cls 없이 시장 전체를 긁으면 감사보고서 시즌에
#: 비상장 외부감사 대상의 감사보고서가 하루 수천 건이라 페이지 상한에서 상장사 공시가 잘린다.
WATCH_CORP_CLS: tuple[str, ...] = ("Y", "K", "N")
#: 유형·시장 하나당 따라갈 최대 페이지(페이지당 100건). 장애 뒤 최대 30일을 몰아 조회해도 닿도록 넉넉히 둔다.
WATCH_MAX_PAGES = 30


def _collapse_same_event(
    risks: list[RiskDisclosure],
) -> tuple[list[RiskDisclosure], dict[str, list[str]]]:
    """한 사건이 여러 공시로 쪼개져 오는 경우를 하나로 묶는다.

    실제로 이런 게 나왔다 — 퓨쳐메디신의 '주권매매거래정지(지정자문인 선임계약 해지)'와
    '기타시장안내(지정자문인 선임계약 해지에 따른 상장폐지절차 안내)'. 같은 사건인데
    채널에는 두 번 나간다.

    같은 회사·같은 날·같은 종류면 접수번호가 빠른 것 하나만 남긴다. 종류가 다르면
    (유상증자와 감사의견처럼) 별개 사건이므로 묶지 않는다.

    반환값의 두 번째는 {대표 접수번호: [묶여서 빠진 접수번호들]}이다. 대표를 보낸 뒤
    이것들도 함께 발송 기록에 남겨야 한다 — 안 그러면 다음 회차에 남은 게 대표가 돼서
    결국 같은 사건이 두 번 나간다.

    Args:
        risks: 묶을 위험 공시 목록.

    Returns:
        (접수번호 순으로 정렬한 대표 목록, {대표 접수번호: [묶여서 빠진 접수번호들]}).
    """
    kept: dict[tuple[str, str, str], RiskDisclosure] = {}
    absorbed: dict[str, list[str]] = {}
    for risk in sorted(risks, key=lambda r: r.disclosure.rcept_no):
        d = risk.disclosure
        key = same_event_key(d.corp_code, d.rcept_dt, risk.kind)
        leader = kept.setdefault(key, risk)
        if leader is not risk:
            absorbed.setdefault(leader.disclosure.rcept_no, []).append(d.rcept_no)
    return sorted(kept.values(), key=lambda r: r.disclosure.rcept_no), absorbed


@dataclass
class PollReport:
    """한 번 훑은 결과. 워커가 무엇을 했는지 그대로 보고한다."""

    scanned: int = 0
    risky: int = 0
    sent: int = 0
    skipped_duplicate: int = 0
    failed: int = 0
    by_chat: dict[str, int] = field(default_factory=dict)
    #: 페이지 상한에 걸려 오래된 공시가 빠졌을 수 있는 "유형/시장" (예: "F/Y"). 비어 있어야 정상이다.
    truncated: list[str] = field(default_factory=list)

    def summary(self) -> str:
        """로그 한 줄용 요약.

        Returns:
            확인·위험·발송·중복 제외·실패 건수를 담은 문장.
        """
        return (
            f"공시 {self.scanned}건 확인 · 위험 {self.risky}건 · "
            f"발송 {self.sent}건 · 중복 제외 {self.skipped_duplicate}건 · 실패 {self.failed}건"
        )


class AlertWorker:
    """관심종목·채널에 위험 공시 알림을 보내는 워커."""

    def __init__(
        self,
        cache: Cache,
        notifier: Notifier,
        settings: Settings | None = None,
        min_severity: Severity | None = None,
        record: bool = True,
    ) -> None:
        """워커를 만든다.

        Args:
            cache: 관심종목·발송 기록(notified)을 담은 캐시.
            notifier: 메시지를 보낼 채널.
            settings: DART 인증키 등 설정. None 이면 전역 설정.
            min_severity: 관심종목 알림의 강도 하한. None 이면 MEDIUM(전부).
            record: False 면 발송 기록을 남기지 않는다(미리보기·콘솔 출력용).
        """
        self.cache = cache
        self.notifier = notifier
        self.settings = settings or default_settings
        #: 관심종목 알림의 하한. 기본은 걸지 않는다 — 등록한 종목이면 다 보낸다.
        self.min_severity = min_severity or Severity.MEDIUM
        #: False 면 발송 기록(notified)을 남기지 않는다. 미리보기·콘솔 출력용이다 —
        #: 거기서 기록을 남기면 나중에 진짜로 보낼 때 "이미 보냄"으로 빠진다.
        self.record = record

    def _mark(self, chat_id: str, rcept_no: str) -> None:
        """`record` 가 켜져 있을 때만 발송 기록을 남긴다.

        Args:
            chat_id: 보낸 대화방(채널) ID.
            rcept_no: 보낸 공시의 접수번호.
        """
        if self.record:
            self.cache.mark_notified(chat_id, rcept_no)

    def _record_call(self, endpoint: str) -> None:
        """DART 호출 한 번을 오늘의 호출 기록(`dart_call_log`)에 남긴다.

        기록하지 않으면 `cli budget`·`/health` 가 워커 호출을 빼고 보여 주고, 같은 DB 에서 도는
        `collect --budget` 이 남은 여유를 실제보다 크게 잡아 DART `020` 에 먼저 부딪힌다.
        기록이 실패해도 조회는 막지 않는다(`CheckupService._record_call` 과 같다).

        Args:
            endpoint: 부를 DART API 이름.
        """
        try:
            self.cache.record_dart_call(endpoint, today_key())
        except Exception:  # noqa: BLE001
            logger.debug("[worker] 호출량 기록 실패", exc_info=True)

    async def collect(
        self,
        days: int,
        today: date | None,
        report: PollReport,
        only_corp_codes: set[str] | None = None,
    ) -> list[RiskDisclosure] | None:
        """기간 내 위험 공시를 모은다. 인증키가 없으면 None.

        관심종목 알림과 채널 브로드캐스트가 이 수집을 공유한다. 둘이 각자 DART를
        긁으면 호출량이 두 배가 된다.

        Args:
            days: 오늘을 포함해 거슬러 볼 일수.
            today: 기준일. None 이면 KST 오늘.
            report: 확인 건수·잘린 구간을 채워 넣을 보고서.
            only_corp_codes: 주면 이 회사들의 공시만 남긴다.

        Returns:
            접수번호 기준으로 중복을 뺀 위험 공시 목록. 인증키가 없으면 None.

        Raises:
            DartError: DART 조회가 실패하면 잡지 않고 올린다(스케줄러가 다음 회차에 다시 본다).
        """
        if not self.settings.has_api_key:
            logger.warning("[worker] DART 인증키가 없어 공시를 조회할 수 없다")
            return None

        end = today or kst_today()
        begin = end - timedelta(days=max(days - 1, 0))
        bgn_de, end_de = begin.strftime("%Y%m%d"), end.strftime("%Y%m%d")

        # 한 공시가 둘 이상의 공시유형 조회에 함께 잡힐 수 있다. 접수번호로 한 번만 남긴다.
        seen: set[str] = set()
        risks: list[RiskDisclosure] = []
        async with DartClient(settings=self.settings, on_call=self._record_call) as client:
            for pblntf_ty in WATCH_TYPES:
                found = []
                for corp_cls in WATCH_CORP_CLS:
                    found += await client.search_disclosures(
                        bgn_de=bgn_de, end_de=end_de, pblntf_ty=pblntf_ty, corp_cls=corp_cls,
                        max_pages=WATCH_MAX_PAGES,
                    )
                    if client.last_search_truncated:
                        # 결과가 최신순이라 잘린 쪽은 오래된 공시다. 이 구간은 조회 완료로 기록되므로
                        # 조용히 넘기면 그 공시는 영영 안 나간다 — 보고서와 오류 로그에 남긴다.
                        report.truncated.append(f"{pblntf_ty.value}/{corp_cls}")
                        logger.error(
                            "[worker] 공시검색 %s/%s 가 %d페이지 상한에 걸려 오래된 공시가 빠졌다 (%s~%s)",
                            pblntf_ty.value, corp_cls, WATCH_MAX_PAGES, bgn_de, end_de,
                        )
                report.scanned += len(found)
                if only_corp_codes is not None:
                    found = [d for d in found if d.corp_code in only_corp_codes]
                for risk in classify_all(found):
                    rcept_no = risk.disclosure.rcept_no
                    if rcept_no in seen:
                        continue
                    seen.add(rcept_no)
                    risks.append(risk)
        return risks

    async def broadcast(
        self,
        channel_id: str,
        days: int = 1,
        today: date | None = None,
        min_severity: Severity = MARKET_WIDE_MIN_SEVERITY,
        max_per_run: int = 30,
        bot_username: str = "",
    ) -> PollReport:
        """관심종목과 무관하게 시장 전체의 위험 공시를 채널 하나로 보낸다.

        실측하면 위험 공시는 하루 145건이고 그중 78%가 임원·대주주 소유 변동이다.
        그건 '내 종목일 때만' 의미가 있어서 채널에는 CRITICAL만 내보낸다(하루 ~10건).

        max_per_run은 폭주 방지다. 며칠 밀렸다가 한꺼번에 수백 건이 나가면 채널이
        죽는다 — 넘치면 오래된 것부터 보내고 나머지는 다음 회차로 넘긴다.

        Args:
            channel_id: 보낼 채널 ID.
            days: 오늘을 포함해 거슬러 볼 일수.
            today: 기준일. None 이면 KST 오늘.
            min_severity: 채널에 내보낼 강도 하한.
            max_per_run: 한 회차에 보낼 최대 건수.
            bot_username: 메시지 끝 관심종목 봇 안내에 쓸 사용자명. 비면 안내를 넣지 않는다.

        Returns:
            이번 회차 보고서. 인증키가 없으면 빈 보고서.

        Raises:
            DartError: DART 조회가 실패하면 `collect` 에서 그대로 올라온다.
        """
        report = PollReport()
        risks = await self.collect(days, today, report)
        if risks is None:
            return report

        eligible = [r for r in risks if r.severity.rank >= min_severity.rank]
        report.risky = len(eligible)

        fresh = [
            r
            for r in eligible
            if not self.cache.was_notified(channel_id, r.disclosure.rcept_no)
        ]
        fresh, absorbed = _collapse_same_event(fresh)
        report.skipped_duplicate = len(eligible) - len(fresh)

        # 오래된 것부터 — 밀린 구간이 시간순으로 복구된다.
        fresh.sort(key=lambda r: r.disclosure.rcept_no)
        if len(fresh) > max_per_run:
            logger.warning(
                "[broadcast] 대상 %d건이 한 회차 상한(%d)을 넘어 나머지는 다음 회차로 넘긴다",
                len(fresh), max_per_run,
            )
            fresh = fresh[:max_per_run]

        for risk in fresh:
            ok = await self.notifier.send(
                channel_id, format_channel_alert(risk, bot_username)
            )
            if ok:
                rcept_no = risk.disclosure.rcept_no
                self._mark(channel_id, rcept_no)
                # 같은 사건으로 묶여 빠진 것들도 발송된 것으로 친다.
                for absorbed_no in absorbed.get(rcept_no, []):
                    self._mark(channel_id, absorbed_no)
                report.sent += 1
                report.by_chat[channel_id] = report.by_chat.get(channel_id, 0) + 1
            else:
                report.failed += 1

        logger.info("[broadcast] %s", report.summary())
        return report

    async def poll(self, days: int = 1, today: date | None = None) -> PollReport:
        """최근 N일치 공시를 훑어 알림을 보낸다.

        Args:
            days: 오늘을 포함해 거슬러 볼 일수.
            today: 기준일. None 이면 KST 오늘.

        Returns:
            이번 회차 보고서. 관심종목이 없거나 인증키가 없으면 빈 보고서.

        Raises:
            DartError: DART 조회가 실패하면 `collect` 에서 그대로 올라온다.
        """
        report = PollReport()
        watchers = self.cache.all_watchers()
        if not watchers:
            logger.info("[worker] 관심종목이 등록된 대상이 없다")
            return report

        watched = set(self.cache.watched_corp_codes())
        risks = await self.collect(days, today, report, only_corp_codes=watched)
        if risks is None:
            return report

        risks_by_corp: dict[str, list[RiskDisclosure]] = {}
        for risk in risks:
            risks_by_corp.setdefault(risk.disclosure.corp_code, []).append(risk)
        report.risky = len(risks)

        floor = self.min_severity
        for chat_id, corps in watchers.items():
            for corp in corps:
                for risk in risks_by_corp.get(corp.corp_code, []):
                    if risk.severity.rank < floor.rank:
                        continue
                    rcept_no = risk.disclosure.rcept_no
                    if self.cache.was_notified(chat_id, rcept_no):
                        report.skipped_duplicate += 1
                        continue
                    ok = await self.notifier.send(chat_id, format_alert(risk))
                    if ok:
                        self._mark(chat_id, rcept_no)
                        report.sent += 1
                        report.by_chat[chat_id] = report.by_chat.get(chat_id, 0) + 1
                    else:
                        # 실패한 건 기록하지 않는다 — 다음 폴링에서 다시 시도한다.
                        report.failed += 1

        logger.info("[worker] %s", report.summary())
        return report
