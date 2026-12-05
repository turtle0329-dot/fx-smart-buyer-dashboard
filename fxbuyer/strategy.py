"""매수 판단 로직 (네트워크 없는 순수 함수 → 테스트 가능).

최종 점수 = (1-w) × 환율 위치 점수 + w × 뉴스 점수×확신도
  - 환율 위치 점수: 최근 N거래일 중 지금 환율이 얼마나 싼지 (+1 가장 쌈, -1 가장 비쌈)
  - 뉴스 점수: +면 외화가 오를 전망(빨리 사는 게 유리)
점수로 '기본 매수량의 몇 배'를 정한다. 수수료가 0(토스)이므로 쪼개 사도 손해가 없다.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

LEVELS = [  # (최소 점수, 코드, 표시)
    (0.45, "STRONG_BUY", "🟢 적극 매수"),
    (0.15, "BUY", "🟢 매수"),
    (-0.25, "NORMAL", "⚪ 평소대로"),
    (-9.0, "WAIT", "🟠 대기(조금만)"),
]
LEVEL_RANK = {code: i for i, (_, code, _) in enumerate(reversed(LEVELS))}


@dataclass
class Technical:
    percentile: float   # 0 = 기간 최저, 1 = 기간 최고
    value_score: float  # +1 쌈 ~ -1 비쌈
    mean: float
    low: float
    high: float


def technical(closes: list[float], current: float, lookback: int) -> Technical:
    window = closes[-lookback:] if len(closes) >= 2 else [current]
    below = sum(1 for c in window if c < current)
    equal = sum(1 for c in window if c == current)
    pct = (below + 0.5 * equal) / len(window)
    return Technical(
        percentile=pct, value_score=1 - 2 * pct,
        mean=sum(window) / len(window), low=min(window + [current]), high=max(window + [current]),
    )


def combined_score(value_score: float, news_score: float, news_conf: float, news_weight: float) -> float:
    return (1 - news_weight) * value_score + news_weight * news_score * news_conf


def level_of(score: float) -> tuple[str, str]:
    for th, code, label in LEVELS:
        if score >= th:
            return code, label
    return LEVELS[-1][1], LEVELS[-1][2]


def multiplier(score: float) -> float:
    """기본 매수량 대비 배수. 점수 0 → 1배, +0.67 이상 → 2배, -0.47 이하 → 0.3배."""
    return round(max(0.3, min(2.0, 1 + 1.5 * score)), 2)


@dataclass
class Recommendation:
    goal: str
    currency: str
    level: str
    label: str
    score: float
    mult: float
    buy_foreign: float | None  # 이번 주 권장 매수량(외화). None = 금액 미설정
    buy_krw: float | None
    note: str


def plan_travel(goal, today: dt.date, rate: float, score: float, bought_foreign: float,
                spent_krw: float = 0.0, bought_this_week: float = 0.0) -> Recommendation:
    code, label = level_of(score)
    m = multiplier(score)
    base = dict(goal=goal.name, currency=goal.currency, level=code, label=label, score=score, mult=m)
    target_krw = getattr(goal, "target_krw", None)
    if not (goal.target_foreign or target_krw) or not goal.deadline:
        return Recommendation(**base, buy_foreign=None, buy_krw=None,
                              note=f"목표금액/출발일 미설정 → 평소 매수량의 {m}배 권장")
    if goal.target_foreign:
        remaining = goal.target_foreign - bought_foreign
    else:  # 원화 예산 기준: 남은 예산을 지금 환율로 환산
        remaining = (target_krw - spent_krw) / rate
    if remaining <= 0:
        return Recommendation(**base, buy_foreign=0, buy_krw=0, note="목표 달성 ✅")
    days_left = (goal.deadline - today).days
    if days_left <= 7:
        buy = remaining
        note = f"출발 {max(days_left, 0)}일 전 → 남은 금액 전부 환전 권장"
    else:
        weeks_left = days_left / 7
        buy = max(0.0, min(remaining, remaining / weeks_left * m - bought_this_week))
        note = f"출발까지 {days_left}일, 남은 목표 {remaining:,.0f} {goal.currency}"
    return Recommendation(**base, buy_foreign=round(buy, 2), buy_krw=round(buy * rate), note=note)


def plan_invest(goal, today: dt.date, rate: float, score: float, spent_krw_total: float,
                spent_krw_this_week: float, months_active: int) -> Recommendation:
    code, label = level_of(score)
    m = multiplier(score)
    base = dict(goal=goal.name, currency=goal.currency, level=code, label=label, score=score, mult=m)
    if not goal.monthly_krw:
        return Recommendation(**base, buy_foreign=None, buy_krw=None,
                              note=f"월 예산 미설정 → 평소 매수량의 {m}배 권장")
    monthly = goal.monthly_krw
    weekly = monthly * 12 / 52
    # 안 쓴 예산은 이월 (최대 3개월치) → 비쌀 땐 아끼고 쌀 때 몰아서 산다
    pool = min(monthly * months_active - spent_krw_total, monthly * 3)
    want = weekly * m
    if pool >= monthly * 3:  # 이월 한도 도달 → 최소 기본량은 집행
        want = max(want, weekly)
    buy_krw = max(0.0, min(pool, want - spent_krw_this_week))
    note = f"사용 가능 예산 {max(pool, 0):,.0f}원 (이월 포함), 이번 주 기본 {weekly:,.0f}원"
    return Recommendation(**base, buy_foreign=round(buy_krw / rate, 2), buy_krw=round(buy_krw), note=note)


def months_between(start: dt.date, today: dt.date) -> int:
    """시작월 포함 경과 개월 수 (같은 달이면 1)."""
    return (today.year - start.year) * 12 + (today.month - start.month) + 1


def toss_target(closes: list[float], current: float, score: float, days_left: int | None = None) -> float:
    """토스 '원하는 환율에 환전하기'에 걸어 둘 목표 환율 (외화 1단위당 원화).

    최근 60거래일의 하루 변동폭으로 '한 주에 흔히 내려오는 폭'을 구하고,
    점수가 높을수록(쌀수록) 지금 가격 가까이, 낮을수록(비쌀수록) 더 아래에 건다.
    출발 7일 이내면 지금 가격 (바로 환전).
    """
    if days_left is not None and days_left <= 7:
        return current
    w = [c for c in closes[-61:] if c > 0]
    rets = [b / a - 1 for a, b in zip(w, w[1:])]
    if len(rets) >= 10:
        m = sum(rets) / len(rets)
        week = (sum((r - m) ** 2 for r in rets) / (len(rets) - 1)) ** 0.5 * 5 ** 0.5
    else:
        week = 0.01
    week = min(max(week, 0.003), 0.03)
    depth = 0.25 if score >= 0.3 else 0.5 if score >= 0 else 0.75 if score >= -0.3 else 1.0
    t = current * (1 - week * depth)
    step = 1.0 if current >= 100 else 0.001  # 달러 1원, 엔화 100엔당 0.1원 단위로 내림 (토스에 넣기 쉽게)
    return round(int(t / step) * step, 3)
