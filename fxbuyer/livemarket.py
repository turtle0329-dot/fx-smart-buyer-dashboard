"""실시간(몇 분 단위) 해외 지표: 엔/달러·닛케이·달러인덱스·미국 10년 금리 (야후 파이낸스, 키 불필요).

- 화면: 정세 탭·실시간 환율 화면에 작은 지표로 표시 (오늘 변화·1시간 변화)
- 알림: 엔/달러가 1시간에 0.5% 넘게 움직이면 (원/엔보다 먼저 움직이는 경우가 많음)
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
MOVE_PCT = 0.5      # 엔/달러 1시간 변화 알림 기준 (%)
STALE_SEC = 1800    # 마지막 값이 30분보다 오래되면 (주말·휴장) 알림 안 함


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


def move_alert(seen: dict, it: dict | None, now: float, pct: float = MOVE_PCT) -> str | None:
    """엔/달러 1시간 급변 → 알림 문구 (같은 방향은 2시간에 한 번). seen은 상태에 저장되는 dict."""
    if not it or it.get("hour") is None or now - it["ts"] > STALE_SEC:
        return None
    h = it["hour"]
    if abs(h) < pct:
        return None
    d = "up" if h > 0 else "down"
    if seen.get("dir") == d and now - seen.get("at", 0) < 7200:
        return None
    seen.update(dir=d, at=now)
    if d == "up":
        what = "엔화 약세(달러 대비) — 원/엔도 곧 내려갈 수 있어요. 엔화를 살 기회일 수 있으니 실시간 환율을 확인하세요."
    else:
        what = "엔화 강세(달러 대비) — 원/엔도 곧 오를 수 있어요. 살 계획이면 미루지 말고 나눠서 사는 걸 권해요."
    return (f"⚡ 엔/달러 1시간 {h:+.2f}% ({it['last']:.2f})\n{what}\n"
            "(원/엔은 원·달러 움직임에도 영향을 받아 반대로 갈 수도 있어요)")
