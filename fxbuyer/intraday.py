"""하루 환율 추적 → docs/data/fx.json (GitHub Pages 웹페이지가 읽음) + 일중 최저가 알림.

- 하루 = 한국시간 00:00~24:00
- 매 실행마다 Yahoo 5분봉으로 '오늘 전체'를 다시 받아오므로 Actions 실행이 늦어도 빈 구간이 없다.
"""
from __future__ import annotations

import datetime as dt
import json
import time
from dataclasses import dataclass

from .config import ROOT
from .rates import TICKERS, fmt

KST = dt.timezone(dt.timedelta(hours=9))
OUT = ROOT / "docs" / "data" / "fx.json"
HISTORY_DAYS = 30


@dataclass
class LowAlertRule:
    min_elapsed_min: int = 120   # 하루 시작 후 2시간 지나야 '최저' 판단 (자정 직후 오알림 방지)
    min_drop_pct: float = 0.10   # 직전 알림가보다 0.1% 이상 더 내려야 재알림
    cooldown_min: int = 60       # 알림 간 최소 간격


def fetch_bars(currency: str) -> list[list[float]]:
    """최근 2일 5분봉 [[epoch초, 가격], ...] (가격은 외화 1단위당 원화)."""
    import yfinance as yf

    h = yf.Ticker(TICKERS[currency]).history(period="2d", interval="5m")["Close"].dropna()
    return [[int(ts.timestamp()), round(float(p), 6)] for ts, p in h.items()]


def kst_date(ts: float) -> dt.date:
    return dt.datetime.fromtimestamp(ts, KST).date()


def summarize(points: list[list[float]]) -> dict:
    prices = [p for _, p in points]
    lo_i = min(range(len(prices)), key=prices.__getitem__)
    hi_i = max(range(len(prices)), key=prices.__getitem__)
    return {
        "open": prices[0], "last": prices[-1],
        "low": prices[lo_i], "low_ts": points[lo_i][0],
        "high": prices[hi_i], "high_ts": points[hi_i][0],
    }


def should_alert_low(points: list[list[float]], day_start_ts: float, now_ts: float,
                     last_alert: dict | None, rule: LowAlertRule) -> bool:
    """마지막 가격이 오늘 최저가이고, 조건(경과시간·추가하락·쿨다운)을 만족하면 True."""
    if not points or now_ts - day_start_ts < rule.min_elapsed_min * 60:
        return False
    last = points[-1][1]
    if last > min(p for _, p in points):
        return False
    if last_alert:
        if now_ts - last_alert["ts"] < rule.cooldown_min * 60:
            return False
        if last > last_alert["price"] * (1 - rule.min_drop_pct / 100):
            return False
    return True


def update(currencies: list[str], daily_closes: dict[str, list[float]] | None = None,
           rule: LowAlertRule | None = None, bars_fn=fetch_bars, now_ts: float | None = None
           ) -> tuple[dict, list[str]]:
    """fx.json을 갱신하고 보낼 알림 메시지 목록을 돌려준다."""
    rule = rule or LowAlertRule()
    now_ts = now_ts or time.time()
    today = kst_date(now_ts)
    day_start = dt.datetime.combine(today, dt.time(), KST).timestamp()
    try:
        data = json.loads(OUT.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        data = {}
    data.setdefault("currencies", {})
    messages = []

    for cur in currencies:
        c = data["currencies"].setdefault(cur, {"history": []})
        # 날짜가 바뀌었으면 어제 요약을 history로 보관
        if c.get("date") and c["date"] != today.isoformat() and c.get("points"):
            s = summarize(c["points"])
            c["history"] = ([h for h in c["history"] if h["date"] != c["date"]]
                            + [{"date": c["date"], "open": s["open"], "high": s["high"],
                                "low": s["low"], "close": s["last"]}])[-HISTORY_DAYS:]
            c["points"], c["alerts"] = [], []
        try:
            bars = bars_fn(cur)
        except Exception as e:  # noqa: BLE001
            print(f"[intraday] {cur} 수집 실패: {e}")
            continue
        today_bars = [b for b in bars if kst_date(b[0]) == today]
        prev_bars = [b for b in bars if kst_date(b[0]) < today]
        if not today_bars:
            continue
        merged = {int(t): p for t, p in c.get("points", []) if c.get("date") == today.isoformat()}
        merged.update({int(t): p for t, p in today_bars})
        c["date"] = today.isoformat()
        c["points"] = [[t, merged[t]] for t in sorted(merged)]
        c.setdefault("alerts", [])
        if prev_bars:
            c["prev_close"] = prev_bars[-1][1]
        c.update(summarize(c["points"]))
        if daily_closes and daily_closes.get(cur):
            win = daily_closes[cur]
            c["range120"] = {"low": min(win), "high": max(win),
                             "percentile": sum(1 for x in win if x < c["last"]) / len(win)}

        last_alert = c["alerts"][-1] if c["alerts"] else None
        if should_alert_low(c["points"], day_start, now_ts, last_alert, rule):
            ts, price = c["points"][-1]
            c["alerts"].append({"ts": ts, "price": price})
            chg = f" (전일 대비 {(price / c['prev_close'] - 1) * 100:+.2f}%)" if c.get("prev_close") else ""
            near = ""
            if c.get("range120") and c["range120"]["percentile"] <= 0.1:
                near = "\n📉 최근 120일 기준으로도 하위 10% 구간입니다."
            messages.append(
                f"🔔 {cur} 오늘 최저가 갱신: {fmt(cur, price)}{chg}\n"
                f"   오늘 범위 {fmt(cur, c['low'])} ~ {fmt(cur, c['high'])}{near}"
            )

    data["updated"] = int(now_ts)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return data, messages
