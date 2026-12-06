# Embedding in blogs and READMEs

[한국어](embed.md) | **English**

Every company page (`/c/<stock code>/`) already has ready-made code for that company in **"블로그에 붙이기"** (Embed in a blog) at the bottom. Copying it from there is the easiest way. This document covers where to paste it on each platform and the one rule to follow.

The examples below use Samsung Electronics (005930). For another company, change only the six-digit stock code in the URLs.

| What | URL |
|---|---|
| Company page | `https://younghwan91.github.io/fin-checkup/c/005930/` |
| Badge (SVG) | `https://younghwan91.github.io/fin-checkup/badge/005930.svg` |

## The rule: a badge always links to its company page

A badge shows only the fiscal year and how many signals of each kind there are (how many 🟢·🟡·🔴·⚪·⊘·⚫). **It is not a score or a grade.** From the badge alone you cannot tell which metric got which colour, from which formula and threshold. That reasoning, the source (DART, Korea's electronic disclosure system) and the disclaimer are on the company page.

- When you use the badge image, **wrap it in a link to the company page** (every snippet below already does).
- Don't crop the fiscal year out of the badge, and don't present the signal counts as a "score" or "grade".
- The badge is a measurement, not an investment opinion. Presenting it in a post as grounds to buy or sell would make it say something this tool does not say ([`REGULATORY.md`](REGULATORY.md), in Korean).

The badge numbers change whenever the site is rebuilt. If you want to keep the values as of the time you wrote, mention the fiscal year in your text.

## By platform

### Naver Blog

Smart Editor ONE does not support HTML editing or inserting external image URLs, so use a **link card** instead of the badge.

1. Paste the company page URL into the post: `https://younghwan91.github.io/fin-checkup/c/005930/`
2. The editor builds a preview card from the page title and description (Open Graph). Clicking the card opens the company page.

If you upload a screenshot of the badge instead, put the company page URL right below it.

### Tistory

Switch the editor from **기본모드 (Basic) → HTML** at the top right, then paste where you want it.

```html
<a href="https://younghwan91.github.io/fin-checkup/c/005930/"><img src="https://younghwan91.github.io/fin-checkup/badge/005930.svg" alt="fin-checkup 삼성전자 2024 재무 신호등"></a>
```

The badge and link stay when you switch back to Basic mode. For a link card, just paste the URL as on Naver.

### Velog

Paste the Markdown as is.

```markdown
[![fin-checkup 삼성전자 2024 재무 신호등](https://younghwan91.github.io/fin-checkup/badge/005930.svg)](https://younghwan91.github.io/fin-checkup/c/005930/)
```

### GitHub README and other Markdown

The same Markdown as Velog. GitHub caches external images through its own proxy, so the badge may not update right away.

```markdown
[![fin-checkup 삼성전자 2024 재무 신호등](https://younghwan91.github.io/fin-checkup/badge/005930.svg)](https://younghwan91.github.io/fin-checkup/c/005930/)
```

The alt text (`fin-checkup 삼성전자 2024 재무 신호등` = "fin-checkup Samsung Electronics 2024 financial signals") is Korean because the company page generates it. You may translate the alt text; keep the link around the image.

### Anywhere else that accepts HTML

Use the same HTML snippet as Tistory. The site has no cookies or tracking scripts, so embedding the badge does not send your readers' information to this site (image requests are served by GitHub Pages).

## Share links and preview cards

The **링크 복사** (Copy link) button near the top of a company page copies only the page URL (it drops anything after `?` or `#` and adds no tracking parameters). When you paste that URL into a messenger, social network or blog, the service builds a preview from the page title and description (Open Graph and Twitter card meta tags). The preview text includes the fiscal year, the report type and the line "지표마다 계산식과 경계값을 함께 적었습니다" (each metric comes with its formula and thresholds), and clicking the card opens the company page where that reasoning is.
