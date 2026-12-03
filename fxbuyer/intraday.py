"""하루 환율 추적 → docs/data/fx.json (GitHub Pages 웹페이지가 읽음) + 일중 최저가 알림.

- 가격 = 하나은행 고시 매매기준율 (토스뱅크 외화통장 적용 환율과 같은 기준)
- 실행할 때마다 최신 고시 1개를 기록 → 실행 간격(약 10분)마다 점이 쌓인다.
- 하루 = 한국시간 날짜 기준
"""
from __future__ import annotations

import datetime as dt
import json
import time
from dataclasses import dataclass

from . import naver
from .config import ROOT
from .rates import fmt

KST = dt.timezone(dt.timedelta(hours=9))
OUT = ROOT / "docs" / "data" / "fx.json"
HISTORY_DAYS = 30
SOURCE = "하나은행 고시 매매기준율"


@dataclass
class LowAlertRule:
    min_elapsed_min: int = 60    # 오늘 첫 고시 후 1시간 지나야 '최저' 판단 (장 초반 오알림 방지)
    min_points: int = 4
    min_drop_pct: float = 0.10   # 직전 알림가보다 0.1% 이상 더 내려야 재알림
    cooldown_min: int = 60       # 알림 간 최소 간격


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


def should_alert_low(points: list[list[float]], now_ts: float, last_alert: dict | None,
                     rule: LowAlertRule) -> bool:
    """마지막 가격이 오늘 최저가이고, 조건(경과시간·점 개수·추가하락·쿨다운)을 만족하면 True."""
    if len(points) < rule.min_points or now_ts - points[0][0] < rule.min_elapsed_min * 60:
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


def update(currencies: list[str], daily: dict[str, list] | None = None,
           rule: LowAlertRule | None = None, snap_fn=naver.latest, now_ts: float | None = None
           ) -> tuple[dict, list[str]]:
    """fx.json을 갱신하고 보낼 알림 메시지 목록을 돌려준다.
    daily[cur] = [(date, close), ...] 일별 매매기준율 (전일 종가·120일 범위 계산용)."""
    rule = rule or LowAlertRule()
    now_ts = now_ts or time.time()
    today = kst_date(now_ts)
    daily = daily or {}
    try:
        data = json.loads(OUT.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        data = {}
    if data.get("source") != SOURCE:  # 데이터 출처가 바뀌면 섞이지 않게 초기화
        data = {}
    data.setdefault("currencies", {})
    data["source"] = SOURCE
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
        rows = daily.get(cur) or []
        prev = [v for d, v in rows if d < today]
        if prev:
            c["prev_close"] = prev[-1]
        if rows:
            win = [v for _, v in rows]
            ref = c.get("last", win[-1])
            c["range120"] = {"low": min(win), "high": max(win),
                             "percentile": sum(1 for x in win if x < ref) / len(win)}
        try:
            price, ts = snap_fn(cur)
        except Exception as e:  # noqa: BLE001
            print(f"[intraday] {cur} 수집 실패: {e}")
            continue
        if kst_date(ts) != today:  # 주말·휴일: 오늘 고시 없음
            print(f"[intraday] {cur} 오늘 고시 없음 (마지막 {dt.datetime.fromtimestamp(ts, KST)})")
            continue
        pts = c.get("points", []) if c.get("date") == today.isoformat() else []
        merged = {int(t): p for t, p in pts}
        merged[int(ts)] = round(price, 6)
        c["date"] = today.isoformat()
        c["points"] = [[t, merged[t]] for t in sorted(merged)]
        c.setdefault("alerts", [])
        c.update(summarize(c["points"]))
        if rows:
            win = [v for _, v in rows]
            c["range120"]["percentile"] = sum(1 for x in win if x < c["last"]) / len(win)

        last_alert = c["alerts"][-1] if c["alerts"] else None
        if should_alert_low(c["points"], now_ts, last_alert, rule):
            t_last, p_last = c["points"][-1]
            c["alerts"].append({"ts": t_last, "price": p_last})
            chg = f" (전일 대비 {(p_last / c['prev_close'] - 1) * 100:+.2f}%)" if c.get("prev_close") else ""
            near = ""
            if c.get("range120") and c["range120"]["percentile"] <= 0.1:
                near = "\n📉 최근 120일 기준으로도 하위 10% 구간입니다."
            messages.append(
                f"🔔 {cur} 오늘 최저가 갱신: {fmt(cur, p_last)}{chg}\n"
                f"   오늘 범위 {fmt(cur, c['low'])} ~ {fmt(cur, c['high'])}{near}"
            )

    data["updated"] = int(now_ts)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return data, messages
