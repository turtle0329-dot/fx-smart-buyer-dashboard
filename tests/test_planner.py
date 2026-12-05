import datetime as dt

import pytest

from fxbuyer import strategy, ledger, planner
from fxbuyer.analyst import Outlook
from fxbuyer.config import Config, Goal

TODAY = dt.date(2026, 12, 3)  # 목요일
NEUTRAL = {c: Outlook(c, 0.0, 0.0, "-", []) for c in ("USD", "JPY")}


@pytest.fixture(autouse=True)
def tmp_ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(ledger, "DATA", tmp_path)
    monkeypatch.setattr(ledger, "PURCHASES", tmp_path / "purchases.csv")
    monkeypatch.setattr(ledger, "STATE", tmp_path / "state.json")


def cfg():
    return Config(goals=[
        Goal("미국주식", "invest", "USD", monthly_krw=500_000),
        Goal("일본여행", "travel", "JPY", target_krw=1_000_000, deadline=dt.date(2027, 3, 3)),
    ])


def build(current, closes=None):
    closes = closes or {"USD": list(range(1300, 1420)), "JPY": [8 + i / 100 for i in range(120)]}
    return planner.build(cfg(), {"start_date": "2026-12-01"}, closes, current, TODAY, NEUTRAL)


def test_cheap_rate_buys_more_than_expensive():
    cheap = build({"USD": 1301, "JPY": 8.01})
    dear = build({"USD": 1418, "JPY": 9.18})
    for a, b in zip(cheap["goals"], dear["goals"]):
        assert a["buy_krw"] > b["buy_krw"] > 0


def test_travel_budget_in_krw():
    g = build({"USD": 1360, "JPY": 8.6})["goals"][1]
    assert g["budget_krw"] == 1_000_000
    # 약 13주 남음 → 1주 기본 약 7.7만원 근처 (점수에 따라 0.3~2배)
    assert 20_000 < g["buy_krw"] < 160_000


def test_recording_reduces_this_weeks_amount():
    before = build({"USD": 1360, "JPY": 8.6})["goals"][0]["buy_krw"]
    msg = planner.record(cfg(), "USD", 50, 1360, when=TODAY)
    assert "기록 완료" in msg
    after = build({"USD": 1360, "JPY": 8.6})["goals"][0]
    assert after["buy_krw"] == pytest.approx(max(0, before - 68_000), abs=2)
    assert after["spent_krw"] == 68_000


def test_toss_setup_text_and_target():
    plan = build({"USD": 1301, "JPY": 8.01})
    for g in plan["goals"]:
        assert 0 < g["target_rate"] <= g["rate"]
    text = planner.toss_setup_text(plan)
    assert "원하는 환율에 환전하기" in text and "이하" in text
    assert planner.toss_setup_text({"goals": []}) is None


def test_toss_target_depth():
    closes = [1400 * (1 + 0.004 * ((-1) ** i)) for i in range(70)]
    cheap = strategy.toss_target(closes, 1400, 0.5)
    dear = strategy.toss_target(closes, 1400, -0.5)
    assert dear < cheap < 1400
    assert strategy.toss_target(closes, 1400, -0.5, days_left=5) == 1400

def test_bought_command_and_jpy_per_100():
    assert "기록 완료" in planner.parse_bought(cfg(), "/bought JPY 30000 921.5")
    p = ledger.load_purchases()[0]
    assert p.rate == pytest.approx(9.215) and p.krw == pytest.approx(276450)
    assert planner.parse_bought(cfg(), "/plan") is None
    assert "형식" in planner.parse_bought(cfg(), "/bought USD 10")
