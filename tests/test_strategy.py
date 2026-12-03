import datetime as dt

from fxbuyer import strategy
from fxbuyer.planner import normalize_rate
from fxbuyer.config import Goal

TODAY = dt.date(2026, 12, 3)


def test_technical_cheap_vs_expensive():
    closes = list(range(1300, 1420))  # 1300~1419
    assert strategy.technical(closes, 1300, 120).value_score > 0.9
    assert strategy.technical(closes, 1419, 120).value_score < -0.9


def test_levels_and_multiplier():
    assert strategy.level_of(0.5)[0] == "STRONG_BUY"
    assert strategy.level_of(0.2)[0] == "BUY"
    assert strategy.level_of(0.0)[0] == "NORMAL"
    assert strategy.level_of(-0.5)[0] == "WAIT"
    assert strategy.multiplier(0) == 1.0
    assert strategy.multiplier(1) == 2.0
    assert strategy.multiplier(-1) == 0.3


def test_news_weight():
    assert strategy.combined_score(0.0, 1.0, 1.0, 0.35) == 0.35
    assert strategy.combined_score(1.0, -1.0, 0.0, 0.35) == 0.65  # 확신 0이면 뉴스 무시


def test_travel_spreads_until_deadline():
    g = Goal("여행", "travel", "JPY", target_foreign=300000, deadline=TODAY + dt.timedelta(days=70))
    r = strategy.plan_travel(g, TODAY, 9.2, 0.0, 0)
    assert r.buy_foreign == 30000  # 10주 / 1배
    cheap = strategy.plan_travel(g, TODAY, 9.2, 0.5, 0)
    assert cheap.buy_foreign > r.buy_foreign


def test_travel_buy_all_near_deadline_and_done():
    g = Goal("여행", "travel", "JPY", target_foreign=300000, deadline=TODAY + dt.timedelta(days=5))
    assert strategy.plan_travel(g, TODAY, 9.2, -0.9, 100000).buy_foreign == 200000
    assert strategy.plan_travel(g, TODAY, 9.2, 0, 300000).note == "목표 달성 ✅"


def test_travel_without_amount():
    g = Goal("여행", "travel", "JPY")
    r = strategy.plan_travel(g, TODAY, 9.2, 0.3, 0)
    assert r.buy_foreign is None and "배" in r.note


def test_invest_budget_and_carryover():
    g = Goal("주식", "invest", "USD", monthly_krw=1_000_000)
    weekly = 1_000_000 * 12 / 52
    r = strategy.plan_invest(g, TODAY, 1400, 0.0, 0, 0, 1)
    assert abs(r.buy_krw - weekly) < 1
    # 이미 이번 주에 샀으면 추가 없음
    assert strategy.plan_invest(g, TODAY, 1400, 0.0, weekly, weekly, 1).buy_krw == 0
    # 예산 소진 시 0
    assert strategy.plan_invest(g, TODAY, 1400, 0.8, 1_000_000, 0, 1).buy_krw == 0
    # 이월 한도(3개월) 도달 → 비싸도 기본량은 집행
    r = strategy.plan_invest(g, TODAY, 1400, -0.9, 0, 0, 5)
    assert abs(r.buy_krw - weekly) < 1


def test_months_between():
    assert strategy.months_between(dt.date(2026, 12, 1), dt.date(2026, 12, 31)) == 1
    assert strategy.months_between(dt.date(2026, 12, 1), dt.date(2027, 2, 1)) == 3


def test_jpy_rate_normalize():
    assert normalize_rate("JPY", 921.5) == 9.215
    assert normalize_rate("JPY", 9.215) == 9.215
    assert normalize_rate("USD", 1385) == 1385
