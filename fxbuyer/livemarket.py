"""실시간(몇 분 단위) 해외 지표: 엔/달러·닛케이·달러인덱스·미국 10년 금리 (야후 파이낸스, 키 불필요).

- 화면: 정세 탭에 작은 지표로 표시 (오늘 변화·1시간 변화). 급변 알림은 토스 앱 환율 알림에 맡김
지수는 몇 분 늦을 수 있고, 공식 API가 아니라 가끔 실패할 수 있음 → 실패한 지표만 빠짐.
"""
from __future__ import annotations

import time

import requests

URL = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
HEADERS = {"User-Agent": "Mozilla/5.0 (fx-dashboard)"}

# 키: (야후 심볼, 이름, 변화 단위 'pct'|'bp', 관련 통화, 설명)
SYMBOLS = {
    "USDJPY": ("JPY=X", "엔/달러", "pct", "JPY", "오르면 엔화 약세"),
    "N225": ("^N225", "닛케이225", "pct", "JPY", "일본 증시"),
    "DXY": ("DX-Y.NYB", "달러인덱스", "pct", "USD", "오르면 달러 강세"),
    "US10Y": ("^TNX", "미국 10년 금리", "bp", "USD", "오르면 달러 강세 요인"),
}


def _chg(kind: str, a: float, b: float) -> float:
    return (b - a) * 100 if kind == "bp" else (b / a - 1) * 100


def parse(res: dict, kind: str) -> dict | None:
    """야후 chart 결과 하나 → 마지막 값·오늘 변화·1시간 변화."""
    meta = res.get("meta") or {}
    ts = res.get("timestamp") or []
    closes = ((res.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
    pts = [(t, c) for t, c in zip(ts, closes) if c is not None]
    last = meta.get("regularMarketPrice") or (pts[-1][1] if pts else None)
    if not last:
        return None
    last_ts = int(meta.get("regularMarketTime") or (pts[-1][0] if pts else 0))
    prev = meta.get("chartPreviousClose") or meta.get("previousClose")
    hour_ago = None
    for t, c in pts:  # 1시간 전 (그 시각 이전의 마지막 값)
        if t <= last_ts - 3600:
            hour_ago = c
    return {"last": float(last), "ts": last_ts, "prev": float(prev) if prev else None,
            "day": _chg(kind, prev, last) if prev else None,
            "hour": _chg(kind, hour_ago, last) if hour_ago else None,
            "spark": [round(c, 4) for _, c in pts[-36:]]}  # 최근 3시간 (5분 간격)


def fetch(sym: str) -> dict:
    r = requests.get(URL.format(sym=sym), params={"range": "1d", "interval": "5m"}, headers=HEADERS, timeout=15)
    r.raise_for_status()
    return r.json()["chart"]["result"][0]


def snapshot() -> dict:
    out = {}
    for key, (sym, name, kind, cur, desc) in SYMBOLS.items():
        try:
            it = parse(fetch(sym), kind)
        except Exception as e:  # noqa: BLE001 - 한 지표가 실패해도 나머지는 사용
            print(f"[livemarket] {key} 실패: {e}", flush=True)
            it = None
        if it:
            out[key] = {"name": name, "kind": kind, "cur": cur, "desc": desc, **it}
    return {"updated": int(time.time()), "items": out}


def fmt(it: dict, field: str) -> str:
    v = it.get(field)
    if v is None:
        return "-"
    return f"{v:+.0f}bp" if it["kind"] == "bp" else f"{v:+.2f}%"
