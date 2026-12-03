"""무료 시장 지표 (야후 파이낸스 차트, 키 불필요): 달러인덱스·미 국채금리·엔/달러·VIX.

각 지표의 5거래일 변화를 '평소 변동폭' 대비 몇 배인지(z)로 바꿔 점수에 쓴다.
"""
from __future__ import annotations

import math

import requests

URL = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
HEADERS = {"User-Agent": "Mozilla/5.0 (fx-dashboard)"}

# 키: (야후 심볼, 이름, 단위 설명, 변화 표시 방식 'pct'|'bp')
SYMBOLS = {
    "DXY": ("DX-Y.NYB", "달러인덱스", "주요 6개 통화 대비 달러 힘", "pct"),
    "US10Y": ("^TNX", "미국 10년 국채금리", "오르면 달러 강세 요인", "bp"),
    "USDJPY": ("JPY=X", "엔/달러", "오르면 엔화 약세", "pct"),
    "VIX": ("^VIX", "VIX 공포지수", "오르면 안전자산(달러·엔) 선호", "pct"),
}


def closes(sym: str) -> list[float]:
    r = requests.get(URL.format(sym=sym), params={"range": "3mo", "interval": "1d"},
                     headers=HEADERS, timeout=20)
    r.raise_for_status()
    res = r.json()["chart"]["result"][0]
    return [x for x in res["indicators"]["quote"][0]["close"] if x is not None]


def stats(series: list[float], kind: str, days: int = 5) -> dict | None:
    """마지막 값, 1일·5일 변화, 5일 변화의 z (평소 5일 변동폭 대비)."""
    if len(series) < days + 10:
        return None

    def chg(a: float, b: float) -> float:
        return (b - a) * 100 if kind == "bp" else (b / a - 1) * 100  # bp 또는 %

    daily = [chg(a, b) for a, b in zip(series[:-1], series[1:])]
    sd = math.sqrt(sum(d * d for d in daily) / len(daily)) or 1e-9
    c5 = chg(series[-days - 1], series[-1])
    return {"last": series[-1], "chg1": chg(series[-2], series[-1]), "chg5": c5,
            "z5": max(-3.0, min(3.0, c5 / (sd * math.sqrt(days))))}


def snapshot() -> dict:
    out = {}
    for key, (sym, name, desc, kind) in SYMBOLS.items():
        try:
            s = stats(closes(sym), kind)
        except Exception as e:  # noqa: BLE001 - 한 지표가 실패해도 나머지는 사용
            print(f"[market] {key} 실패: {e}", flush=True)
            s = None
        if s:
            out[key] = {"name": name, "desc": desc, "kind": kind, **s}
    return out


def fmt_change(item: dict, field: str = "chg5") -> str:
    v = item[field]
    return f"{v:+.0f}bp" if item["kind"] == "bp" else f"{v:+.2f}%"
