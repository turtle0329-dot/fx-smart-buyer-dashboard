"""환율 데이터 (기본: 하나은행 고시 매매기준율). 모든 환율은 '외화 1단위당 원화'로 통일 (JPY도 1엔 기준, 표시할 때만 100엔)."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

import requests

TICKERS = {"USD": "KRW=X", "JPY": "JPYKRW=X"}


@dataclass
class RateData:
    currency: str
    current: float               # 최신 환율
    prev_24h: float | None       # 전일 기준 환율
    daily_closes: list[float]    # 과거 일별 종가 (오래된 → 최신)


def _from_yfinance(currency: str, lookback_days: int) -> RateData:
    import yfinance as yf

    t = yf.Ticker(TICKERS[currency])
    daily = t.history(period=f"{max(lookback_days * 2, 200)}d", interval="1d")["Close"].dropna()
    hourly = t.history(period="5d", interval="1h")["Close"].dropna()
    if daily.empty:
        raise RuntimeError("yfinance daily empty")
    current = float(hourly.iloc[-1]) if not hourly.empty else float(daily.iloc[-1])
    prev = None
    if len(hourly) > 24:
        cutoff = hourly.index[-1] - dt.timedelta(hours=24)
        before = hourly[hourly.index <= cutoff]
        if not before.empty:
            prev = float(before.iloc[-1])
    return RateData(currency, current, prev, [float(x) for x in daily.tolist()])


def _from_frankfurter(currency: str, lookback_days: int) -> RateData:
    """백업: ECB 기준 일별 환율 (실시간 아님)."""
    start = (dt.date.today() - dt.timedelta(days=int(lookback_days * 1.6))).isoformat()
    r = requests.get(
        f"https://api.frankfurter.app/{start}..",
        params={"from": currency, "to": "KRW"}, timeout=20,
    )
    r.raise_for_status()
    rates = r.json()["rates"]
    closes = [float(rates[d]["KRW"]) for d in sorted(rates)]
    return RateData(currency, closes[-1], closes[-2] if len(closes) > 1 else None, closes)


def _from_naver(currency: str, lookback_days: int) -> RateData:
    """하나은행 고시 매매기준율 (토스뱅크 외화통장과 같은 기준)."""
    from . import naver

    rows = naver.daily(currency, lookback_days)
    current, ts = naver.latest(currency)
    today = dt.datetime.fromtimestamp(ts, dt.timezone(dt.timedelta(hours=9))).date()
    prev = [v for d, v in rows if d < today]
    return RateData(currency, current, prev[-1] if prev else None, [v for _, v in rows])


def fetch(currency: str, lookback_days: int) -> RateData:
    """1순위 매매기준율(네이버/하나은행) → 2순위 Yahoo → 3순위 ECB."""
    for name, fn in (("naver", _from_naver), ("yfinance", _from_yfinance)):
        try:
            return fn(currency, lookback_days)
        except Exception as e:  # noqa: BLE001 - 데이터 소스 장애는 다음 소스로
            print(f"[rates] {name} 실패({currency}): {e}")
    return _from_frankfurter(currency, lookback_days)


def fmt(currency: str, rate: float) -> str:
    if currency == "JPY":
        return f"{rate * 100:,.2f}원/100엔"
    return f"{rate:,.2f}원/달러"
