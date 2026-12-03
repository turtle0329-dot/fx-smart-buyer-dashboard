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

from . import ledger, news, strategy
from .analyst import Outlook
from .config import Config, Goal
from .rates import fmt

KST = dt.timezone(dt.timedelta(hours=9))
NEWS_CACHE_HOURS = 6

HELP = """사용법
/plan — 이번 주 환전 계획
/bought <USD|JPY|목표이름> <외화금액> <환율> — 직접 기록
   예) /bought USD 300 1385.2
   예) /bought JPY 30000 921.5   (엔화 환율은 100엔 기준도 OK)
/alert JPY 900 — 100엔이 900원 이하가 되면 알림 (/alert 목록, /alert del 1 삭제)
/report — 이번 달 환전 리포트 (/report 2026-11 지난달)
/leftover 30000 — 여행 후 남은 엔화: 보관할지 되팔지 (/leftover 0 다 씀)
3500엔 · $25 · 5만원 — 그냥 보내면 환율 계산
/help — 도움말
알림의 [✅ 환전했어요] 버튼을 누르면 추천 금액이 그대로 기록됩니다.
자동 알림: 오늘 최저가, 평일 09:30 요약, 금 14:00 남은 금액, 급변(전일 대비 1%↑), 매달 1일 리포트"""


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


def record(cfg: Config, key: str, amount: float, rate: float, when: dt.date | None = None) -> str:
    g = resolve_goal(cfg, key)
    if not g:
        return f"'{key}'에 해당하는 목표가 없습니다."
    if amount <= 0 or rate <= 0:
        return "금액과 환율은 0보다 커야 합니다."
    r = normalize_rate(g.currency, rate)
    p = ledger.Purchase(when or today_kst(), g.name, g.currency, amount, r, amount * r)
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


def get_outlooks(cfg: Config, state: dict, currencies: list[str], rate_lines: dict[str, str]) -> dict[str, Outlook]:
    neutral = {c: Outlook(c, 0.0, 0.0, "뉴스 분석 꺼짐 (ANTHROPIC_API_KEY 없음)", []) for c in currencies}
    if not ai_enabled():
        return neutral
    cache = state.get("news_cache", {})
    if time.time() - cache.get("ts", 0) < NEWS_CACHE_HOURS * 3600 and set(currencies) <= set(cache.get("outlooks", {})):
        return {c: Outlook(**cache["outlooks"][c]) for c in currencies}
    heads = {g: news.fetch_headlines(g) for g in ["COMMON", *currencies]}
    if not any(heads.values()):
        return {c: Outlook(c, 0.0, 0.0, "뉴스 헤드라인을 가져오지 못함", []) for c in currencies}
    h = hashlib.sha256(json.dumps(heads, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    if cache.get("hash") == h and set(currencies) <= set(cache.get("outlooks", {})):
        cache["ts"] = time.time()
        return {c: Outlook(**cache["outlooks"][c]) for c in currencies}
    try:
        from .analyst import analyze
        out = analyze(cfg.model, heads, rate_lines, currencies)
    except Exception as e:  # noqa: BLE001 - 분석 실패해도 환율 기반 판단은 계속
        print(f"[analyst] 실패: {e}", flush=True)
        return {c: Outlook(c, 0.0, 0.0, "뉴스 분석 실패", []) for c in currencies}
    for c in currencies:
        out.setdefault(c, Outlook(c, 0.0, 0.0, "분석 결과 없음", []))
    state["news_cache"] = {"hash": h, "ts": time.time(), "outlooks": {c: vars(o) for c, o in out.items()}}
    return out


# ---------- 계획 ----------

def build(cfg: Config, state: dict, closes: dict[str, list[float]], current: dict[str, float],
          today: dt.date | None = None, outlooks: dict[str, Outlook] | None = None) -> dict:
    """현재 환율·과거 종가·뉴스·구매기록으로 목표별 추천을 만든다 (JSON으로 저장 가능한 dict)."""
    today = today or today_kst()
    state.setdefault("start_date", today.isoformat())
    currencies = sorted({g.currency for g in cfg.goals})
    techs = {c: strategy.technical(closes.get(c, []), current[c], cfg.lookback_days) for c in currencies}
    if outlooks is None:
        outlooks = get_outlooks(cfg, state, currencies, {c: fmt(c, current[c]) for c in currencies})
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
    return {
        "updated": int(time.time()), "date": today.isoformat(), "news_weight": cfg.news_weight,
        "lookback_days": cfg.lookback_days,
        "outlooks": {c: vars(o) for c, o in outlooks.items()},
        "techs": {c: {"percentile": round(t.percentile, 3), "low": t.low, "high": t.high, "mean": t.mean}
                  for c, t in techs.items()},
        "goals": goals,
        "purchases": [{"date": p.date.isoformat(), "goal": p.goal, "currency": p.currency,
                       "foreign": p.foreign_amount, "rate": p.rate, "krw": round(p.krw)}
                      for p in purchases[-50:]],
    }


def report_text(plan: dict) -> str:
    lines = [f"💱 이번 주 환전 계획 ({plan['date']})"]
    for c, o in plan["outlooks"].items():
        t = plan["techs"][c]
        lines += ["", f"■ {c}: 최근 {plan['lookback_days']}일 중 하위 {t['percentile'] * 100:.0f}% 위치",
                  f"  뉴스 {o['score']:+.2f} (확신 {o['confidence']:.0%}) {o['summary']}"]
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
