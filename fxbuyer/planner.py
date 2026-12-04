"""환전 계획: 과거 환율 위치 + 뉴스 점수 + 원금(예산)·구매 기록 → '이번 주 얼마 환전할지'.

서버(server/live_server.py)가 주기적으로 build()를 호출하고,
오늘 최저가 신호가 뜨면 buy_prompts()로 '지금 OO원 환전' 알림을 만든다.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import time

from . import briefing, freeview, ledger, market, news, strategy
from .analyst import Outlook
from .config import Config, Goal
from .rates import fmt

KST = dt.timezone(dt.timedelta(hours=9))
NEWS_CACHE_HOURS = 6
WORLD_CACHE_MIN = 60   # 무료 정세(헤드라인·지표) 갱신 간격

HELP = """사용법 (앞에 / 없이 '뉴스', '계획', '리포트', '알림', '도움말'만 보내도 돼요)
/plan — 이번 주 환전 계획
/bought <USD|JPY|목표이름> <외화금액> <환율> — 직접 기록
   예) /bought USD 300 1385.2
   예) /bought JPY 30000 921.5   (엔화 환율은 100엔 기준도 OK)
/alert JPY 900 — 100엔이 900원 이하가 되면 알림 (/alert 목록, /alert del 1 삭제)
/report — 이번 달 환전 리포트 (/report 2026-11 지난달)
/news — 국제 정세: 시장 지표·금리 일정·환율 뉴스
/schedule — 일정: 다가오는 금리 결정·여행 출발일 ('일정'만 보내도 돼요)
알림테스트 — 30초 뒤 테스트 알림 (화면 끄고 확인)
/rate — 금리: 미국·한국·일본 기준금리 (새 결정 나오면 동결 포함 자동 알림 + 1시간 뒤 환율 반응)
/leftover 30000 — 여행 후 남은 엔화: 보관할지 되팔지 (/leftover 0 다 씀)
3500엔 · $25 · 5만원 — 그냥 보내면 환율 계산
토스 — 토스 앱 열기 버튼
수익 — 지금 팔면 얼마인지 (평균가보다 3% 오르면 자동 알림, 수익 5 로 기준 변경)
백업 — 서버가 매일 자동 저장(30일 보관), 서버 옮길 때만 받기
환전 기록 3가지: ① 토스 '○○ JPY 샀어요' 화면 캡처를 이 봇에 보내기  ② '30000엔 샀어' 입력  ③ 알림의 [✅ 환전했어요]
판매 기록: '30000엔 팔았어' (받은 원화도 적으면 정확: '30000엔 팔았어 276000원') 또는 토스 판매 화면 캡처
/help — 도움말
알림의 [✅ 환전했어요] 버튼을 누르면 추천 금액이 그대로 기록됩니다.
자동 알림: 기준금리 결정(동결 포함), 오늘 최저가, 평일 09:30 요약, 금 14:00 남은 금액, 급변(전일 대비 1%↑), 금리 결정 전날, 매달 1일 리포트"""


def today_kst() -> dt.date:
    return dt.datetime.now(KST).date()


def normalize_rate(currency: str, rate: float) -> float:
    """엔화는 보통 100엔 기준(예: 921.5)으로 말하므로 1엔 기준으로 바꾼다."""
    return rate / 100 if currency == "JPY" and rate > 50 else rate


def resolve_goal(cfg: Config, key: str) -> Goal | None:
    for g in cfg.goals:
        if g.name == key:
            return g
    for g in cfg.goals:
        if g.currency == key.upper():
            return g
    return None


def record(cfg: Config, key: str, amount: float, rate: float, when: dt.date | None = None,
           krw: float | None = None) -> str:
    """krw: 토스 화면에 나온 실제 원화 금액이 있으면 그대로 사용 (없으면 금액×환율)."""
    g = resolve_goal(cfg, key)
    if not g:
        return f"'{key}'에 해당하는 목표가 없습니다."
    if amount <= 0 or rate <= 0:
        return "금액과 환율은 0보다 커야 합니다."
    r = normalize_rate(g.currency, rate)
    paid = krw if krw and abs(krw - amount * r) <= max(2.0, amount * r * 0.01) else amount * r
    p = ledger.Purchase(when or today_kst(), g.name, g.currency, amount, r, paid)
    ledger.add_purchase(p)
    return f"기록 완료: [{g.name}] {amount:,.2f} {g.currency} @ {fmt(g.currency, r)} = {p.krw:,.0f}원"


def parse_bought(cfg: Config, text: str) -> str | None:
    parts = text.split()
    if not parts or parts[0].split("@")[0].lower() != "/bought":
        return None
    if len(parts) != 4:
        return "형식: /bought <USD|JPY|목표> <외화금액> <환율>"
    try:
        amount = float(parts[2].replace(",", ""))
        rate = float(parts[3].replace(",", ""))
    except ValueError:
        return "금액과 환율은 숫자로 입력하세요."
    return record(cfg, parts[1], amount, rate)


# ---------- 뉴스 (캐시) ----------

def ai_enabled() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


def use_claude(cfg: Config) -> bool:
    return cfg.news_mode == "claude" and ai_enabled()


def get_world_raw(state: dict, currencies: list[str], force: bool = False) -> tuple[dict, dict]:
    """헤드라인(링크 포함)과 시장 지표. 1시간 캐시 (state['world_cache'])."""
    cache = state.get("world_cache", {})
    if not force and time.time() - cache.get("ts", 0) < WORLD_CACHE_MIN * 60 and cache.get("items"):
        return cache["items"], cache.get("market", {})
    items = {g: news.fetch_items(g) for g in ["COMMON", *currencies]}
    m = market.snapshot()
    if any(items.values()) or m:
        state["world_cache"] = {"ts": time.time(), "items": items, "market": m}
    return items, m


def _claude_outlooks(cfg: Config, state: dict, currencies: list[str], rate_lines: dict[str, str],
                     heads: dict[str, list[str]]) -> dict[str, Outlook]:
    cache = state.get("news_cache", {})
    if time.time() - cache.get("ts", 0) < NEWS_CACHE_HOURS * 3600 and set(currencies) <= set(cache.get("outlooks", {})):
        return {c: Outlook(**cache["outlooks"][c]) for c in currencies}
    h = hashlib.sha256(json.dumps(heads, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    if cache.get("hash") == h and set(currencies) <= set(cache.get("outlooks", {})):
        cache["ts"] = time.time()
        return {c: Outlook(**cache["outlooks"][c]) for c in currencies}
    from .analyst import analyze
    out = analyze(cfg.model, heads, rate_lines, currencies)
    for c in currencies:
        out.setdefault(c, Outlook(c, 0.0, 0.0, "분석 결과 없음", []))
    state["news_cache"] = {"hash": h, "ts": time.time(), "outlooks": {c: vars(o) for c, o in out.items()}}
    return out


def analyze_world(cfg: Config, state: dict, currencies: list[str], rate_lines: dict[str, str],
                  today: dt.date) -> tuple[dict[str, Outlook], dict, str]:
    """(통화별 판단, 페이지용 정세 묶음, 방식 'free'|'claude')."""
    items, m = get_world_raw(state, currencies)
    events = freeview.load_calendar()
    world = freeview.world(items, m, events, today)
    titles = {g: [i["title"] for i in its] for g, its in items.items()}
    if use_claude(cfg) and any(titles.values()):
        try:
            return _claude_outlooks(cfg, state, currencies, rate_lines, titles), world, "claude"
        except Exception as e:  # noqa: BLE001 - 실패하면 무료 판단으로
            print(f"[analyst] 실패, 무료 판단 사용: {e}", flush=True)
    out = {}
    for c in currencies:
        o = freeview.outlook(c, titles.get(c, []) + titles.get("COMMON", []), m, world["events"])
        out[c] = Outlook(**o)
    return out, world, "free"


def get_outlooks(cfg: Config, state: dict, currencies: list[str], rate_lines: dict[str, str]) -> dict[str, Outlook]:
    return analyze_world(cfg, state, currencies, rate_lines, today_kst())[0]


# ---------- 계획 ----------

def build(cfg: Config, state: dict, closes: dict[str, list[float]], current: dict[str, float],
          today: dt.date | None = None, outlooks: dict[str, Outlook] | None = None) -> dict:
    """현재 환율·과거 종가·뉴스·구매기록으로 목표별 추천을 만든다 (JSON으로 저장 가능한 dict)."""
    today = today or today_kst()
    state.setdefault("start_date", today.isoformat())
    currencies = sorted({g.currency for g in cfg.goals})
    techs = {c: strategy.technical(closes.get(c, []), current[c], cfg.lookback_days) for c in currencies}
    world, mode = None, "test"
    if outlooks is None:
        outlooks, world, mode = analyze_world(cfg, state, currencies,
                                              {c: fmt(c, current[c]) for c in currencies}, today)
    purchases = ledger.load_purchases()
    start = dt.date.fromisoformat(state["start_date"])
    goals = []
    for g in cfg.goals:
        rate, t, o = current[g.currency], techs[g.currency], outlooks[g.currency]
        score = round(strategy.combined_score(t.value_score, o.score, o.confidence, cfg.news_weight), 3)
        tot = ledger.totals(purchases, g.name, today)
        if g.type == "travel":
            r = strategy.plan_travel(g, today, rate, score, tot["foreign"], tot["krw"], tot["foreign_this_week"])
            budget = g.target_krw or (g.target_foreign * rate if g.target_foreign else None)
        else:
            r = strategy.plan_invest(g, today, rate, score, tot["krw"], tot["krw_this_week"],
                                     strategy.months_between(start, today))
            budget = (g.monthly_krw or 0) * strategy.months_between(start, today) or None
        goals.append({
            "goal": g.name, "type": g.type, "currency": g.currency, "rate": rate,
            "level": r.level, "label": r.label, "score": r.score, "mult": r.mult,
            "buy_foreign": r.buy_foreign, "buy_krw": r.buy_krw, "note": r.note,
            "value_score": round(t.value_score, 3), "percentile": round(t.percentile, 3),
            "spent_krw": round(tot["krw"]), "bought_foreign": round(tot["foreign"], 2),
            "avg_rate": tot["avg_rate"], "budget_krw": round(budget) if budget else None,
            "monthly_krw": g.monthly_krw, "deadline": g.deadline.isoformat() if g.deadline else None,
        })
    plan = {
        "updated": int(time.time()), "date": today.isoformat(), "news_weight": cfg.news_weight,
        "news_mode": mode, "world": world,
        "lookback_days": cfg.lookback_days,
        "outlooks": {c: vars(o) for c, o in outlooks.items()},
        "techs": {c: {"percentile": round(t.percentile, 3), "low": t.low, "high": t.high, "mean": t.mean}
                  for c, t in techs.items()},
        "goals": goals,
        "purchases": [{"date": p.date.isoformat(), "goal": p.goal, "currency": p.currency,
                       "foreign": p.foreign_amount, "rate": p.rate, "krw": round(p.krw)}
                      for p in purchases[-50:]],
    }
    # AI 브리핑(설명만): Gemini 무료 → 실패하면 자동 문장. 테스트(world 없음)에서는 자동 문장만
    plan["briefing"] = briefing.make(plan, state, cfg.briefing_model)
    return plan


def report_text(plan: dict) -> str:
    lines = [f"💱 이번 주 환전 계획 ({plan['date']})"]
    b = plan.get("briefing")
    if b and b.get("text"):
        lines += ["", f"🤖 오늘의 브리핑{' (Gemini)' if b['source'] == 'gemini' else ''}", b["text"]]
    for c, o in plan["outlooks"].items():
        t = plan["techs"][c]
        lines += ["", f"■ {c}: 최근 {plan['lookback_days']}일 중 하위 {t['percentile'] * 100:.0f}% 위치",
                  f"  정세 {o['score']:+.2f} (확신 {o['confidence']:.0%}) {o['summary']}"]
    w = plan.get("world")
    if w and w["events"]:
        lines += ["", "📅 다가오는 일정"] + [f"  {freeview.dday(e['days'])} {e['name']}" for e in w["events"][:3]]
    if w:
        tops = [i["title"] for c in ("USD", "JPY") for i in w["headlines"].get(c, {}).get("items", [])[:2]]
        if tops:
            lines += ["", "📰 오늘의 환율 뉴스"] + [f"  · {t[:70]}" for t in tops[:4]]
    lines.append("")
    for g in plan["goals"]:
        lines.append(f"▶ [{g['goal']}] {g['label']}  (점수 {g['score']:+.2f}, 기본의 {g['mult']}배)")
        if g["buy_krw"] and g["buy_krw"] >= 1000:
            lines.append(f"   이번 주 남은 권장: {g['buy_krw']:,.0f}원 ≈ {g['buy_foreign']:,.0f} {g['currency']}")
            lines.append("   → 오늘 최저가 신호가 오면 알려드릴게요")
        elif g["buy_krw"] is not None:
            lines.append("   이번 주 추가 환전 없음")
        lines.append(f"   {g['note']}")
        if g["avg_rate"]:
            lines.append(f"   누적 {g['spent_krw']:,.0f}원 → {g['bought_foreign']:,.0f} {g['currency']},"
                         f" 평균 {fmt(g['currency'], g['avg_rate'])}")
    return "\n".join(lines)


def news_text(plan: dict) -> str:
    """/news: 지표·일정·헤드라인·키워드 집계."""
    w = plan.get("world")
    if not w:
        return "아직 정세 정보를 모으는 중입니다. 잠시 후 다시 보내주세요."
    lines = ["🌏 국제 정세 (무료 분석)" if plan.get("news_mode") != "claude" else "🌏 국제 정세 (Claude 분석)"]
    b = plan.get("briefing")
    if b and b.get("text"):
        lines += ["", f"🤖 브리핑{' (Gemini)' if b['source'] == 'gemini' else ' (자동)'}", b["text"]]
    if w["market"]:
        lines.append("")
        lines.append("📈 시장 지표 (5일 변화)")
        for it in w["market"].values():
            last = f"{it['last']:.2f}"
            lines.append(f"  {it['name']} {last} ({market.fmt_change(it)}) — {it['desc']}")
    lines += ["", "📅 2주 안 일정"]
    lines += ([f"  {freeview.dday(e['days'])} {e['date']} {e['name']}" for e in w["events"]]
              or (["  예정된 발표 없음"] if w["calendar_count"] else ["  일정 파일이 비어 있음 (cb_calendar.yaml)"]))
    for c in ("USD", "JPY"):
        h = w["headlines"].get(c, {})
        o = plan["outlooks"].get(c, {})
        lines += ["", f"■ {c}: {o.get('summary', '')}",
                  f"  키워드 강세 {h.get('up', 0)} · 약세 {h.get('down', 0)}"]
        lines += [f"  · {i['title'][:80]}" for i in h.get("items", [])[:4]]
    return "\n".join(lines)


def news_brief(plan: dict, width: int = 60) -> str:
    """앱 채팅용 뉴스 3줄: 달러 · 엔화 · 가까운 발표."""
    w = plan.get("world") or {}
    b = (plan.get("briefing") or {}).get("text") or ""
    lines = []
    for c, emoji in (("USD", "💵"), ("JPY", "💴")):
        line = next((x.strip() for x in b.splitlines() if x.strip().startswith(emoji)), "")
        if not line:
            o = (plan.get("outlooks") or {}).get(c) or {}
            line = f"{emoji} {o.get('summary', '').split('.')[0] or '정보를 모으는 중'}"
        lines.append(line if len(line) <= width else line[:width - 1].rstrip() + "…")
    heads = w.get("headlines") or {}
    top = next((i["title"] for c in ("JPY", "USD") for i in (heads.get(c) or {}).get("items", [])[:1]), "")
    if top:  # 금리 일정은 '일정'에서 따로 보여줌
        line = f"📰 {top}"
        lines.append(line if len(line) <= width else line[:width - 1].rstrip() + "…")
    return "\n".join(lines)


def schedule_text(events: list[dict], today: dt.date, goals: list | None = None, days: int = 60) -> str:
    """'일정': 다가오는 금리 결정(60일) + 여행 출발일."""
    rows = [(e["date"], f"{freeview.dday((e['date'] - today).days)} {e['date'].month}/{e['date'].day} "
                        f"{freeview.BANKS[e['bank']][0]}" + (f" · {e['note']}" if e.get("note") else ""))
            for e in events if 0 <= (e["date"] - today).days <= days]
    for g in goals or []:
        dl = getattr(g, "deadline", None)
        if dl and 0 <= (dl - today).days <= 365:
            rows.append((dl, f"✈️ {freeview.dday((dl - today).days)} {dl.month}/{dl.day} {g.name} 출발"))
    rows.sort(key=lambda r: r[0])
    if not rows:
        return f"📅 {days}일 안에 예정된 금리 결정이 없어요."
    out = ["📅 다가오는 일정"] + [r[1] for r in rows[:7]]
    if any(not r[1].startswith("✈️") for r in rows):
        out.append("금리 결정 전날 18시에 알림으로 알려요. 발표 전후엔 나눠서 환전하세요.")
    return "\n".join(out)


def buy_prompts(plan: dict, currency: str, price: float, reason: str) -> list[tuple[str, str]]:
    """해당 통화 목표 중 이번 주 살 금액이 남은 것 → (메시지, 버튼 콜백 데이터) 목록."""
    out = []
    for i, g in enumerate(plan.get("goals", [])):
        if g["currency"] != currency or not g["buy_krw"] or g["buy_krw"] < 1000:
            continue
        foreign = round(g["buy_krw"] / price, 2 if currency == "USD" else 0)
        krw = foreign * price
        text = (f"🔔 {reason}\n[{g['goal']}] 지금 {fmt(currency, price)}\n"
                f"권장: {krw:,.0f}원 → {foreign:,.{2 if currency == 'USD' else 0}f} {currency} 환전\n"
                f"판단: {g['label']} · {g['note']}\n토스에서 환전 후 아래 버튼을 눌러 기록하세요.")
        out.append((text, f"buy:{i}:{foreign}:{price:.6f}"))
    return out
