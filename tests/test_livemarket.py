from fxbuyer import livemarket as M


def _res(closes, prev=150.0, step=300, start=1_000_000):
    ts = [start + i * step for i in range(len(closes))]
    return {"meta": {"regularMarketPrice": closes[-1], "regularMarketTime": ts[-1], "chartPreviousClose": prev},
            "timestamp": ts, "indicators": {"quote": [{"close": closes}]}}


def test_parse_day_and_hour():
    closes = [150.0] * 12 + [150.3, None, 151.0]  # 5분 간격 → 1시간 전 = 150.0
    it = M.parse(_res(closes), "pct")
    assert round(it["day"], 3) == round((151 / 150 - 1) * 100, 3)
    assert round(it["hour"], 3) == round((151 / 150 - 1) * 100, 3)
    assert it["spark"][-1] == 151.0 and None not in it["spark"]
    tnx = M.parse(_res([4.20] * 13 + [4.25], prev=4.10), "bp")
    assert round(tnx["day"]) == 15 and round(tnx["hour"]) == 5 and M.fmt(dict(tnx, kind="bp"), "day") == "+15bp"
    assert M.parse({"meta": {}, "timestamp": [], "indicators": {"quote": [{"close": []}]}}, "pct") is None


def test_world_card_live_tiles():
    from server import plan_page
    macro = {"items": {"USDJPY": {"name": "엔/달러", "kind": "pct", "cur": "JPY", "desc": "오르면 엔화 약세",
                                  "last": 151.23, "ts": 1_765_000_000, "day": 0.41, "hour": -0.1, "spark": [150, 151, 151.2]}}}
    h = plan_page._live_tiles(macro)
    assert "151.23" in h and "오늘 +0.41%" in h and "<polyline" in h and 'data-cur="JPY"' in h
    assert "불러오는 중" in plan_page._live_tiles(None)
    both = plan_page._live_tiles(macro, {"USDJPY": {"name": "엔/달러", "desc": "", "kind": "pct", "last": 151.0, "chg5": 0.8},
                                         "VIX": {"name": "VIX", "desc": "", "kind": "pct", "last": 15.0, "chg5": -2.0}})
    assert both.count('class="tile"') == 2 and "5일 +0.80%" in both and "5일 -2.00%" in both
