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


def test_move_alert_once_per_direction():
    it = {"last": 151.0, "ts": 1000, "hour": 0.6}
    seen = {}
    m = M.move_alert(seen, it, 1100)
    assert m and "엔화 약세" in m and "+0.60%" in m
    assert M.move_alert(seen, it, 1200) is None                      # 2시간 안 같은 방향은 한 번만
    assert "엔화 강세" in M.move_alert(seen, dict(it, hour=-0.7), 1300)  # 반대 방향은 바로
    assert M.move_alert({}, dict(it, hour=0.3), 1100) is None         # 기준 미만
    assert M.move_alert({}, it, 1000 + M.STALE_SEC + 1) is None       # 주말·휴장 (오래된 값)
    assert M.move_alert({}, None, 0) is None


def test_world_card_live_tiles():
    from server import plan_page
    macro = {"items": {"USDJPY": {"name": "엔/달러", "kind": "pct", "cur": "JPY", "desc": "오르면 엔화 약세",
                                  "last": 151.23, "ts": 1_765_000_000, "day": 0.41, "hour": -0.1, "spark": [150, 151, 151.2]}}}
    h = plan_page._live_tiles(macro)
    assert "151.23" in h and "오늘 +0.41%" in h and "1시간 -0.10%" in h and "<polyline" in h and 'data-cur="JPY"' in h
    assert "받는 중" in plan_page._live_tiles(None)
