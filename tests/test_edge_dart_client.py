"""DART 클라이언트·재시도 경계값 — 금액 문자열 파싱, 오류 응답 해석, 재시도가 멈추는 조건, 인증키 비노출.

기대값은 `dart/client.py`·`dart/retry.py` 를 읽고 정했다. HTTP 는 respx 로 막는다(네트워크 없음).
인증키는 일부러 눈에 띄는 가짜 값(TESTKEY123)을 써서 메시지·로그 어디에도 없는지 본다.
"""

from __future__ import annotations

import io
import logging
import zipfile

import httpx
import pytest
import respx

from fin_checkup.config import Settings
from fin_checkup.dart import client as dart_client
from fin_checkup.dart.client import DartClient, DartError, RateLimitExceeded
from fin_checkup.dart.retry import RetryPolicy, is_retryable, with_retry
from fin_checkup.models import ReportCode
from fin_checkup.redact import RedactFilter

BASE = "https://opendart.fss.or.kr/api"
STATEMENTS = f"{BASE}/fnlttSinglAcntAll.json"
FAKE_KEY = "TESTKEY123"


@pytest.fixture
def key_settings(tmp_path) -> Settings:
    return Settings(dart_api_key=FAKE_KEY, dart_min_delay=0.0, fin_checkup_db_path=tmp_path / "k.duckdb")


async def no_sleep(_seconds: float) -> None:
    return None


# ── 금액 문자열 ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1,234,567", 1234567.0),
        ("-1,234", -1234.0),
        (" 12 ", 12.0),
        ("0", 0.0),
        ("1.5", 1.5),
        (None, None),
        ("", None),
        ("-", None),
        (" - ", None),
        ("abc", None),
        ("(1,234)", None),
    ],
)
def test_amount_parses_dart_number_text_or_gives_none(text, expected):
    assert dart_client._amount(text) == expected


# ── ZIP 대신 온 오류 응답 ───────────────────────────────────────────────


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (b'{"status": "020", "message": "limit"}', ("020", "limit")),
        (b'{"status": null}', ("", "")),
        (b"<result><status> 010 </status><message>bad key</message></result>", ("010", "bad key")),
        (b"[1, 2]", ("", "")),
        (b"", ("", "")),
        (b"PK\x03\x04 not xml", ("", "")),
        (b"\xff\xfe", ("", "")),
    ],
)
def test_error_status_reads_json_or_xml_and_gives_empty_otherwise(body, expected):
    assert dart_client._error_status(body) == expected


@respx.mock
async def test_corp_codes_reply_that_is_neither_zip_nor_status_is_a_dart_error(key_settings):
    respx.get(f"{BASE}/corpCode.xml").mock(return_value=httpx.Response(200, content=b"garbage"))
    client = DartClient(settings=key_settings)
    with pytest.raises(DartError) as info:
        await client.fetch_corp_codes()
    await client.aclose()
    assert info.value.status == "?"
    assert not isinstance(info.value, RateLimitExceeded)


# ── 오류 타입 ───────────────────────────────────────────────────────────


def test_dart_error_message_format_with_and_without_context():
    assert str(DartError("800", "점검")) == "[800] 점검"
    assert str(DartError("800", "점검", "ctx")) == "[800] 점검 (ctx)"


def test_rate_limit_is_a_non_retryable_dart_error_with_status_020():
    exc = RateLimitExceeded()
    assert isinstance(exc, DartError)
    assert exc.status == "020"
    assert str(exc) == "[020] 일별 호출 허용량 초과"
    assert is_retryable(exc) is False


@pytest.mark.parametrize("code", [400, 404, 501, 505])
def test_http_statuses_outside_the_transient_set_are_not_retried(code):
    request = httpx.Request("GET", "https://x.test")
    exc = httpx.HTTPStatusError("x", request=request, response=httpx.Response(code, request=request))
    assert is_retryable(exc) is False


@pytest.mark.parametrize(
    "exc", [httpx.RemoteProtocolError("x"), httpx.PoolTimeout("x"), httpx.ReadError("x")]
)
def test_every_transport_error_is_retryable(exc):
    assert is_retryable(exc) is True


# ── 재시도 루프 ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(("attempt", "expected"), [(1, 5.0), (3, 5.0)])
def test_delay_never_exceeds_max_delay_even_on_the_first_attempt(attempt, expected):
    assert RetryPolicy(base_delay=10.0, max_delay=5.0, jitter=0.0).delay_for(attempt) == expected


def test_zero_base_delay_means_no_wait():
    assert RetryPolicy(base_delay=0.0, jitter=0.5).delay_for(4) == 0.0


async def test_single_attempt_policy_neither_retries_nor_sleeps():
    calls, slept = 0, []

    async def op():
        nonlocal calls
        calls += 1
        raise httpx.ConnectError("down")

    async def record(seconds: float) -> None:
        slept.append(seconds)

    with pytest.raises(httpx.ConnectError):
        await with_retry(op, RetryPolicy(max_attempts=1), sleep=record)
    assert calls == 1
    assert slept == []


async def test_exhausted_transient_dart_status_raises_the_last_error():
    calls = 0

    async def op():
        nonlocal calls
        calls += 1
        raise DartError("800", f"점검 {calls}")

    with pytest.raises(DartError) as info:
        await with_retry(op, RetryPolicy(max_attempts=3, base_delay=0), sleep=no_sleep)
    assert calls == 3
    assert info.value.status == "800"
    assert info.value.message == "점검 3"


async def test_a_permanent_error_after_a_transient_one_stops_immediately():
    calls = 0

    async def op():
        nonlocal calls
        calls += 1
        if calls == 1:
            raise httpx.ConnectError("blip")
        raise RateLimitExceeded()

    with pytest.raises(RateLimitExceeded):
        await with_retry(op, RetryPolicy(max_attempts=4, base_delay=0), sleep=no_sleep)
    assert calls == 2


# ── 클라이언트: 인증키가 새지 않는다 ─────────────────────────────────────


def test_whitespace_only_key_is_rejected_before_any_request():
    with pytest.raises(ValueError, match="DART_API_KEY"):
        DartClient(settings=Settings(dart_api_key="   "))


@respx.mock
async def test_quota_error_stops_after_one_call_and_never_shows_the_key(key_settings, caplog):
    route = respx.get(STATEMENTS).mock(
        return_value=httpx.Response(200, json={"status": "020", "message": "limit"})
    )
    client = DartClient(settings=key_settings, retry_policy=RetryPolicy(base_delay=0))
    with caplog.at_level(logging.DEBUG), pytest.raises(RateLimitExceeded) as info:
        await client.fetch_statements("00126380", 2024)
    await client.aclose()

    assert route.call_count == 1
    assert FAKE_KEY not in str(info.value) and FAKE_KEY not in repr(info.value)
    assert all(FAKE_KEY not in record.getMessage() for record in caplog.records)


@respx.mock
async def test_not_found_http_status_is_not_retried_and_hides_the_key(key_settings):
    route = respx.get(STATEMENTS).mock(return_value=httpx.Response(404, text="no"))
    client = DartClient(settings=key_settings, retry_policy=RetryPolicy(base_delay=0))
    with pytest.raises(httpx.HTTPStatusError) as info:
        await client.fetch_statements("00126380", 2024)
    await client.aclose()

    assert route.call_count == 1
    assert info.value.response.status_code == 404
    assert FAKE_KEY not in str(info.value)


@respx.mock
async def test_exhausted_maintenance_status_logs_retries_without_the_key(key_settings, caplog):
    route = respx.get(STATEMENTS).mock(
        return_value=httpx.Response(200, json={"status": "800", "message": "maintenance"})
    )
    client = DartClient(settings=key_settings, retry_policy=RetryPolicy(max_attempts=2, base_delay=0))
    with caplog.at_level(logging.DEBUG), pytest.raises(DartError) as info:
        await client.fetch_statements("00126380", 2024)
    await client.aclose()

    assert route.call_count == 2
    assert info.value.status == "800"
    assert client.calls_made == 2
    assert any("[retry]" in record.getMessage() for record in caplog.records)
    assert all(FAKE_KEY not in record.getMessage() for record in caplog.records)


def test_log_filter_masks_the_key_in_formatted_arguments():
    url = f"{STATEMENTS}?crtfc_key={FAKE_KEY}&x=1"
    record = logging.LogRecord("httpx", logging.INFO, __file__, 1, "HTTP Request: GET %s", (url,), None)
    assert RedactFilter().filter(record) is True
    assert record.getMessage() == f"HTTP Request: GET {STATEMENTS}?crtfc_key=***&x=1"


def test_log_filter_leaves_other_messages_alone():
    record = logging.LogRecord("httpx", logging.INFO, __file__, 1, "plain %s", ("text",), None)
    assert RedactFilter().filter(record) is True
    assert record.args == ("text",)
    assert record.getMessage() == "plain text"


@respx.mock
async def test_empty_key_account_request_makes_no_call(key_settings):
    # 라우트를 두지 않는다 — 요청이 나가면 respx 가 '모킹되지 않은 요청' 으로 실패시킨다.
    client = DartClient(settings=key_settings)
    assert await client.fetch_key_accounts([], 2026, ReportCode.Q3) == []
    await client.aclose()
    assert client.calls_made == 0


@respx.mock
async def test_non_numeric_order_falls_back_to_zero(key_settings):
    respx.get(STATEMENTS).mock(
        return_value=httpx.Response(
            200,
            json={
                "status": "000",
                "list": [
                    {"sj_div": "BS", "account_id": "ifrs-full_Assets", "account_nm": "자산총계",
                     "thstrm_amount": "1,000", "frmtrm_amount": "-", "ord": "x"},
                ],
            },
        )
    )
    client = DartClient(settings=key_settings)
    raw = await client.fetch_statements("00126380", 2024)
    await client.aclose()
    assert raw is not None
    assert raw.lines[0].ord == 0
    assert raw.lines[0].thstrm_amount == 1000.0
    assert raw.lines[0].frmtrm_amount is None
    assert raw.lines[0].currency == "KRW"


@pytest.mark.parametrize("attempts", [0, -1])
def test_a_policy_that_never_calls_is_rejected(attempts):
    with pytest.raises(ValueError, match="max_attempts"):
        RetryPolicy(max_attempts=attempts)


@respx.mock
async def test_an_empty_corp_code_list_is_an_error_not_a_refresh(key_settings):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("CORPCODE.xml", "<result></result>")
    respx.get(f"{BASE}/corpCode.xml").mock(return_value=httpx.Response(200, content=buffer.getvalue()))
    async with DartClient(settings=key_settings) as client:
        with pytest.raises(DartError, match="비어"):
            await client.fetch_corp_codes()
