"""하나은행 고시 매매기준율 (네이버 증권 경유, 키 불필요).

토스뱅크 외화통장은 매매기준율에 환율우대 100%를 적용하므로 이 값과 거의 같다.
엔화는 100엔 기준으로 고시되므로 1엔 기준으로 바꿔서 돌려준다.
"""
from __future__ import annotations

import datetime as dt

import requests

BASE = "https://m.stock.naver.com/front-api/marketIndex"
CODES = {"USD": "FX_USDKRW", "JPY": "FX_JPYKRW"}
UNIT = {"USD": 1, "JPY": 100}
HEADERS = {"User-Agent": "Mozilla/5.0 (fx-dashboard)"}


def _num(s: str) -> float:
    return float(str(s).replace(",", ""))


def latest(currency: str) -> tuple[float, float]:
    """(1단위당 원화, 고시 시각 epoch초)."""
    r = requests.get(f"{BASE}/productDetail", headers=HEADERS, timeout=20,
                     params={"category": "exchange", "reutersCode": CODES[currency]})
    r.raise_for_status()
    res = r.json()["result"]
    ts = dt.datetime.fromisoformat(res["localTradedAt"]).timestamp()
    return _num(res["closePrice"]) / UNIT[currency], ts


def daily(currency: str, days: int = 120) -> list[tuple[dt.date, float]]:
    """일별 매매기준율 [(날짜, 1단위당 원화)] 오래된 → 최신. 오늘 값은 최신 고시."""
    out: list[tuple[dt.date, float]] = []
    page = 1
    while len(out) < days and page <= 5:
        r = requests.get(f"{BASE}/prices", headers=HEADERS, timeout=20,
                         params={"category": "exchange", "reutersCode": CODES[currency],
                                 "page": page, "pageSize": 60})
        r.raise_for_status()
        rows = r.json().get("result") or []
        if not rows:
            break
        out += [(dt.date.fromisoformat(x["localTradedAt"]), _num(x["closePrice"]) / UNIT[currency])
                for x in rows]
        page += 1
    out = sorted(set(out))[-days:]
    return out
