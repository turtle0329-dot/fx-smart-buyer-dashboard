"""토스 환전 알림 → 자동 기록 (안드로이드 MacroDroid가 알림 글자를 서버로 보냄).

알림 문구는 토스가 바꿀 수 있으므로 여러 형태를 넓게 읽는다:
  토스 실제 화면: '12 JPY 샀어요 · 환전 금액 98원 → 12 JPY · 적용 환율 819.97원'
  그 밖에: '30,000엔을 268,500원에 샀어요'  '$100 구매 (적용환율 1,395.20원)'
읽은 값이 말이 안 되면(환율 범위 밖) 기록하지 않고 사용자에게 묻는다.
"""
from __future__ import annotations

import re

NUM = r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
CUR_WORDS = {"USD": r"(?:USD|usd|달러|\$|US\$)", "JPY": r"(?:JPY|jpy|엔(?!화로)|¥|円)"}
BUY_WORDS = ("환전", "샀", "구매", "매수", "충전", "바꿨")
SELL_WORDS = ("팔았", "팔아", "매도", "판매", "원화로", "원화 환전", "재환전")
# 1단위당 원화의 그럴듯한 범위 (넘으면 잘못 읽은 것으로 봄)
RATE_RANGE = {"USD": (500.0, 3000.0), "JPY": (3.0, 20.0)}


def _n(s: str) -> float:
    return float(s.replace(",", ""))


def _foreign(text: str) -> tuple[str, float] | None:
    text = re.sub(r"원\s*/\s*(?:100\s*엔|달러|USD|JPY)", "원", text)  # '895.00원/100엔' 같은 환율 단위는 금액이 아님
    for cur, w in CUR_WORDS.items():
        m = re.search(NUM + r"\s*" + w, text) or re.search(w + r"\s*" + NUM, text)
        if m:
            return cur, _n(m.group(1))
    return None


def clock(text: str) -> str | None:
    """캡처 상단 시계 'U+ 3:18' 같은 첫 시각 → '03:18' (없으면 None)."""
    m = re.search(r"(?<![\d.:])([01]?\d|2[0-3]):([0-5]\d)(?![\d:])", text or "")
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else None


def parse(text: str) -> dict:
    """→ {'kind': 'buy'|'sell'|'partial'|'ignore'|'unknown', 'currency', 'foreign', 'krw', 'rate'(1단위)}"""
    t = " ".join((text or "").split())
    if not any(w in t for w in BUY_WORDS + SELL_WORDS):
        return {"kind": "ignore"}
    sell = any(w in t for w in SELL_WORDS)
    kind = "sell" if sell else "buy"
    f = _foreign(t)
    if not f:
        return {"kind": "unknown", "text": t}
    cur, foreign = f
    won = [_n(m.group(1)) for m in re.finditer(NUM + r"\s*원", t)]
    rate = None
    m = re.search(r"(?:적용\s*)?환율\s*:?\s*" + NUM, t)
    if m:
        rate = _n(m.group(1))
    elif len(won) >= 2:
        rate = min(won)  # '139,520원 (1,395.20원)' 처럼 원 숫자가 둘이면 작은 쪽이 환율
    if rate is not None:
        won = [w for w in won if abs(w - rate) > 1e-6]  # 환율 숫자는 원화 금액 후보에서 뺌
        if cur == "JPY" and rate > 50:
            rate /= 100  # 100엔 기준 → 1엔
    krw = max(won) if won else None
    if krw is None and rate is not None:
        krw = round(foreign * rate)
    if foreign <= 0:
        return {"kind": "unknown", "text": t}
    if krw is None:  # '12 JPY 샀어요'처럼 외화 금액만 있음 → 서버가 지금 고시 환율로 채움
        return {"kind": "partial", "sell": sell, "currency": cur, "foreign": foreign, "text": t, "clock": clock(t)}
    implied = krw / foreign
    lo, hi = RATE_RANGE[cur]
    if not lo <= implied <= hi:
        return {"kind": "unknown", "text": t}
    use = rate if rate is not None and lo <= rate <= hi else implied  # 토스가 알려준 환율이 있으면 그대로
    return {"kind": kind, "currency": cur, "foreign": foreign, "krw": round(krw), "rate": use, "clock": clock(t)}
