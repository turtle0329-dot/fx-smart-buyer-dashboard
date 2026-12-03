"""Google News RSS에서 환율 관련 헤드라인 수집 (API 키 불필요)."""
from __future__ import annotations

import calendar
import time
import urllib.parse

import feedparser

QUERIES = {
    "COMMON": [("원달러 환율 OR 원화 환율 OR 한국은행 기준금리", "ko")],
    "USD": [
        ("달러 환율 OR 연준 금리", "ko"),
        ("Federal Reserve rate decision OR US CPI OR dollar index", "en"),
    ],
    "JPY": [
        ("엔화 환율 OR 일본은행 금리", "ko"),
        ("Bank of Japan rate OR yen intervention", "en"),
    ],
}


def _feed_url(q: str, lang: str) -> str:
    if lang == "ko":
        return ("https://news.google.com/rss/search?q=" + urllib.parse.quote(q + " when:2d")
                + "&hl=ko&gl=KR&ceid=KR:ko")
    return ("https://news.google.com/rss/search?q=" + urllib.parse.quote(q + " when:2d")
            + "&hl=en-US&gl=US&ceid=US:en")


def fetch_items(group: str, limit: int = 20, max_age_h: int = 48) -> list[dict]:
    """[{title, link, source, ts}] 최신순 아님(검색 순). 같은 제목(앞 40자)은 하나만."""
    seen, out = set(), []
    now = time.time()
    for q, lang in QUERIES[group]:
        try:
            feed = feedparser.parse(_feed_url(q, lang))
        except Exception as e:  # noqa: BLE001
            print(f"[news] {group} 실패: {e}")
            continue
        for e in feed.entries:
            title = e.get("title", "").strip()
            pub = e.get("published_parsed")
            ts = calendar.timegm(pub) if pub else None
            if ts and now - ts > max_age_h * 3600:
                continue
            key = title[:40]
            if title and key not in seen:
                seen.add(key)
                link = e.get("link", "")
                out.append({"title": title, "link": link if link.startswith("https://") else "",
                            "source": (e.get("source") or {}).get("title", ""), "ts": ts})
            if len(out) >= limit:
                return out
    return out


def fetch_headlines(group: str, limit: int = 20, max_age_h: int = 48) -> list[str]:
    return [it["title"] for it in fetch_items(group, limit, max_age_h)]
