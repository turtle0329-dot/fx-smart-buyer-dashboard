"""무료 정세 판단 (Claude 없이): ① 헤드라인 ② 중앙은행 일정 ③ 시장 지표 ④ 키워드 점수.

점수 규칙은 analyst.Outlook과 같다: +는 외화 강세 예상(빨리 사는 게 유리), -는 기다리는 게 유리.
확신도는 0.2~0.45로 낮게 둔다 (단순 규칙이므로 환율 위치 판단을 크게 흔들지 않게).
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
from pathlib import Path

import yaml

from . import market as mk

# ---------- ④ 키워드 ----------
# (단어, 점수). 영어는 소문자로 비교. +는 해당 통화 강세.
KEYWORDS = {
    "USD": [
        ("금리 인상", 1), ("금리인상", 1), ("매파", 1), ("hawkish", 1), ("rate hike", 1),
        ("강달러", 1), ("달러 강세", 1), ("달러강세", 1), ("strong dollar", 1), ("dollar rises", 1),
        ("dollar gains", 1), ("물가 상승", 1), ("인플레 우려", 1), ("hot inflation", 1),
        ("금리 인하", -1), ("금리인하", -1), ("비둘기", -1), ("dovish", -1), ("rate cut", -1),
        ("약달러", -1), ("달러 약세", -1), ("달러약세", -1), ("weak dollar", -1), ("dollar falls", -1),
        ("dollar slips", -1), ("경기 둔화", -1), ("고용 둔화", -1), ("recession", -1),
    ],
    "JPY": [
        ("일본은행 금리 인상", 1), ("일본은행 인상", 1), ("boj hike", 1), ("boj raises", 1),
        ("엔화 강세", 1), ("엔화강세", 1), ("엔고", 1), ("yen strengthens", 1), ("yen rises", 1),
        ("yen gains", 1), ("개입", 1), ("intervention", 1), ("안전자산", 1), ("safe haven", 1),
        ("엔저", -1), ("엔화 약세", -1), ("엔화약세", -1), ("yen weakens", -1), ("yen falls", -1),
        ("yen slides", -1), ("완화 유지", -1), ("boj holds", -1), ("boj keeps", -1),
    ],
    # 원화 관련 뉴스는 두 통화 모두에 반영 (원화 약세 = 외화 강세)
    "KRW": [
        ("원화 약세", 1), ("원화약세", 1), ("외국인 매도", 1),
        ("지정학", 1), ("북한", 1), ("전쟁", 1),
        ("원화 강세", -1), ("원화강세", -1), ("외국인 매수", -1),
    ],
}


# "환율 ... 최저/하락" 처럼 원화 대비 환율이 움직였다는 제목: 언급된 통화에만 적용
RATE_UP = ("최고", "급등", "상승", "올라", "뛰", "치솟")
RATE_DOWN = ("최저", "급락", "하락", "떨어", "내려", "밀려")
MENTION = {"USD": ("달러", "dollar"), "JPY": ("엔", "yen")}


def _rate_move(low: str, cur: str) -> int:
    if "환율" not in low:
        return 0
    mentioned = [c for c, ws in MENTION.items() if any(w in low for w in ws)]
    if mentioned and cur not in mentioned:
        return 0
    up = any(w in low for w in RATE_UP)
    down = any(w in low for w in RATE_DOWN)
    return 1 if up and not down else (-1 if down and not up else 0)


def keyword_score(titles: list[str], cur: str) -> dict:
    """제목들에서 강세/약세 단어 개수 → 점수(-1~1). 한 제목에서 같은 방향은 1번만 셈."""
    up, down, hits = 0, 0, []
    rules = KEYWORDS[cur] + KEYWORDS["KRW"]
    for t in titles:
        low = t.lower()
        signs = {s for w, s in rules if w in low}
        move = _rate_move(low, cur)
        if move:
            signs = {move}  # 실제 환율 움직임 보도가 단어 추측보다 우선
        if 1 in signs and -1 not in signs:
            up += 1
            hits.append(("▲", t))
        elif -1 in signs and 1 not in signs:
            down += 1
            hits.append(("▼", t))
    n = up + down
    return {"up": up, "down": down, "score": (up - down) / (n + 2), "hits": hits[:5]}


# ---------- ② 중앙은행 일정 ----------
BANKS = {
    "FOMC": ("미국 FOMC 금리 결정", ["USD"]),
    "BOJ": ("일본은행 금리 결정", ["JPY"]),
    "BOK": ("한국은행 기준금리 결정", ["USD", "JPY"]),
}
DEFAULT_CAL = Path(__file__).with_name("cb_calendar.yaml")
NEXT_FILE = "cb_next.json"  # 서버가 네이버 '다음 발표일'을 적어 두는 파일 → 일정 파일보다 우선
NEXT_NOTE = "네이버 다음 발표일 기준"


def apply_next(events: list[dict], nexts: dict[str, str], today: dt.date) -> list[dict]:
    """은행별 '다음 발표일'(네이버)로 일정을 바로잡는다.
    오늘~그 날짜 사이에 있는 일정은 틀린 것이라 빼고, 그 뒤 30일 안의 첫 일정은 그 날짜로 옮긴 것으로 보고 뺀 뒤 넣는다."""
    out = list(events)
    for bank, s in (nexts or {}).items():
        try:
            nxt = dt.date.fromisoformat(s)
        except (TypeError, ValueError):
            continue
        if bank not in BANKS or nxt < today:
            continue
        mine = [e for e in out if e["bank"] == bank and e["date"] >= today]
        if any(e["date"] == nxt for e in mine):
            continue
        wrong = [e for e in mine if e["date"] < nxt]
        later = [e for e in mine if nxt < e["date"] <= nxt + dt.timedelta(days=30)]
        drop = wrong + later[:1]
        note = next((e["note"] for e in drop if e["note"]), "")
        out = [e for e in out if not any(e is d for d in drop)]
        out.append({"date": nxt, "bank": bank, "note": f"{note} ({NEXT_NOTE})" if note else NEXT_NOTE})
    return sorted(out, key=lambda e: e["date"])


def load_calendar(path: Path | None = None) -> list[dict]:
    """서버의 /var/lib/fx-live/cb_calendar.yaml(있으면) → 저장소 기본 파일 순."""
    cands = [path] if path else []
    if os.environ.get("FX_STATE_DIR"):
        cands.append(Path(os.environ["FX_STATE_DIR"]) / "cb_calendar.yaml")
    cands.append(DEFAULT_CAL)
    for p in cands:
        if p and p.exists():
            raw = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
            out = []
            for e in raw.get("events") or []:
                d = e.get("date")
                d = dt.date.fromisoformat(d) if isinstance(d, str) else d
                if isinstance(d, dt.date) and e.get("bank") in BANKS:
                    out.append({"date": d, "bank": e["bank"], "note": e.get("note", "")})
            nf = Path(os.environ["FX_STATE_DIR"]) / NEXT_FILE if os.environ.get("FX_STATE_DIR") else None
            if nf and nf.exists():
                try:
                    nexts = json.loads(nf.read_text(encoding="utf-8"))
                except ValueError:
                    nexts = {}
                return apply_next(out, nexts, dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date())
            return sorted(out, key=lambda e: e["date"])
    return []


def upcoming(events: list[dict], today: dt.date, days: int = 14) -> list[dict]:
    out = []
    for e in events:
        d = (e["date"] - today).days
        if 0 <= d <= days:
            name, curs = BANKS[e["bank"]]
            out.append({"date": e["date"].isoformat(), "bank": e["bank"], "name": name, "currencies": curs,
                        "days": d, "note": e["note"]})
    return out


def dday(days: int) -> str:
    return "오늘" if days == 0 else ("내일" if days == 1 else f"D-{days}")


# ---------- ③ 시장 지표 → 점수 ----------
# 통화별 (지표, 가중치): z(5일 변화가 평소의 몇 배)에 곱한다
MARKET_WEIGHTS = {
    "USD": [("DXY", 0.5), ("US10Y", 0.3), ("VIX", 0.2)],
    "JPY": [("USDJPY", -0.6), ("VIX", 0.2), ("US10Y", -0.2)],
}
REASON = {
    ("DXY", 1): "달러인덱스 상승", ("DXY", -1): "달러인덱스 하락",
    ("US10Y", 1): "미 국채금리 상승", ("US10Y", -1): "미 국채금리 하락",
    ("VIX", 1): "불안 심리 확대", ("VIX", -1): "불안 심리 완화",
    ("USDJPY", 1): "엔화 약세 흐름", ("USDJPY", -1): "엔화 강세 흐름",
}


def market_score(m: dict, cur: str) -> tuple[float | None, list[str]]:
    parts = [(k, w, m[k]) for k, w in MARKET_WEIGHTS[cur] if k in m]
    if not parts:
        return None, []
    total = sum(w * it["z5"] for _, w, it in parts)
    reasons = []
    for k, w, it in sorted(parts, key=lambda p: -abs(p[1] * p[2]["z5"])):
        if abs(it["z5"]) >= 0.5:
            reasons.append(f"{REASON[(k, 1 if it['chg5'] > 0 else -1)]}({mk.fmt_change(it)})")
    return math.tanh(total * 0.8), reasons[:2]


# ---------- 종합 ----------

def outlook(cur: str, titles: list[str], m: dict, events_soon: list[dict]) -> dict:
    """analyst.Outlook과 같은 필드의 dict."""
    kw = keyword_score(titles, cur)
    ms, reasons = market_score(m, cur)
    score = kw["score"] if ms is None else 0.6 * ms + 0.4 * kw["score"]
    conf = 0.2 + 0.1 * min(1.0, (kw["up"] + kw["down"]) / 8) + (0.15 if ms is not None else 0)
    drivers = list(reasons)
    if kw["up"] or kw["down"]:
        drivers.append(f"뉴스 키워드 강세 {kw['up']}·약세 {kw['down']}")
    near = [e for e in events_soon if cur in e["currencies"] and e["days"] <= 2]
    if near:
        e = near[0]
        conf *= 0.7  # 큰 발표 직전엔 방향을 더 모름
        drivers.insert(0, f"⚠️ {dday(e['days'])} {e['name']}")
    direction = "강세" if score > 0.15 else ("약세" if score < -0.15 else "뚜렷한 방향 없음")
    name = {"USD": "달러", "JPY": "엔화"}[cur]
    summary = f"{name} {direction}" + (" 흐름" if direction != "뚜렷한 방향 없음" else "")
    if near:
        summary += f". {near[0]['name']} 발표 전후엔 나눠서 환전하세요"
    return {"currency": cur, "score": round(max(-1.0, min(1.0, score)), 3), "confidence": round(conf, 2),
            "summary": summary, "drivers": drivers[:3]}


def world(items: dict[str, list[dict]], m: dict, events: list[dict], today: dt.date) -> dict:
    """페이지·텔레그램용 묶음: 지표, 통화별 헤드라인·키워드, 2주 일정."""
    soon = upcoming(events, today)
    heads = {}
    for cur in ("USD", "JPY"):
        its = items.get(cur, []) + items.get("COMMON", [])
        kw = keyword_score([i["title"] for i in its], cur)
        heads[cur] = {"items": its[:6], "up": kw["up"], "down": kw["down"]}
    return {"market": m, "headlines": heads, "events": soon, "calendar_count": len(events)}
