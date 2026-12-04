import datetime as dt

from fxbuyer import freeview, market

TODAY = dt.date(2026, 12, 3)


def test_keyword_score_directions():
    t = ["연준 금리 인상 시사에 강달러", "Dollar gains on hawkish Fed", "원화 강세 지속", "날씨 맑음"]
    k = freeview.keyword_score(t, "USD")
    assert k["up"] == 2 and k["down"] == 1 and k["score"] > 0
    j = freeview.keyword_score(["엔저 심화, 엔화 약세", "BOJ hike expected, yen rises"], "JPY")
    assert j["up"] == 1 and j["down"] == 1


def test_rate_move_headlines():
    t = ["달러 환율 1321원, 26개월 만에 최저", "원엔 환율 19년만에 최저치", "원·달러 환율 급등"]
    usd = freeview.keyword_score(t, "USD")
    jpy = freeview.keyword_score(t, "JPY")
    assert (usd["up"], usd["down"]) == (1, 1)
    assert (jpy["up"], jpy["down"]) == (0, 1)


def test_market_stats_and_score():
    flat = [100 + (i % 2) * 0.1 for i in range(40)]
    rising = flat[:-5] + [101, 102, 103, 104, 105]
    s = market.stats(rising, "pct")
    assert s["chg5"] > 4 and s["z5"] == 3.0
    m = {"DXY": {**s, "kind": "pct"}, "USDJPY": {**s, "kind": "pct"}}
    usd, why = freeview.market_score(m, "USD")
    jpy, _ = freeview.market_score(m, "JPY")
    assert usd > 0.5 and jpy < -0.5 and "달러인덱스 상승" in why[0]
    assert market.stats([1, 2, 3], "pct") is None


def test_calendar_and_event_warning(tmp_path):
    f = tmp_path / "cal.yaml"
    f.write_text("events:\n  - {date: 2026-12-04, bank: FOMC, note: 새벽}\n  - {date: 2027-06-01, bank: BOJ}\n"
                 "  - {date: 2026-12-05, bank: XXX}\n", encoding="utf-8")
    ev = freeview.load_calendar(f)
    assert [e["bank"] for e in ev] == ["FOMC", "BOJ"]
    soon = freeview.upcoming(ev, TODAY)
    assert len(soon) == 1 and soon[0]["days"] == 1 and freeview.dday(1) == "내일"
    o = freeview.outlook("USD", ["강달러"], {}, soon)
    assert o["drivers"][0].startswith("⚠️ 내일") and "나눠서" in o["summary"]
    assert 0 < o["confidence"] < 0.45
    assert freeview.outlook("JPY", [], {}, soon)["drivers"] == []


def test_default_calendar_file_loads():
    ev = freeview.load_calendar(freeview.DEFAULT_CAL)
    assert ev and all(e["bank"] in freeview.BANKS for e in ev)
    assert [e["date"] for e in ev] == sorted(e["date"] for e in ev)
    assert {"FOMC", "BOJ"} <= {e["bank"] for e in ev}
