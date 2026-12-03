import datetime as dt
import json

from fxbuyer import intraday
from fxbuyer.intraday import KST, LowAlertRule, should_alert_low

DAY = dt.datetime(2026, 12, 3, 9, 0, tzinfo=KST).timestamp()
RULE = LowAlertRule()


def pts(prices, step=10):
    return [[DAY + i * step * 60, p] for i, p in enumerate(prices)]


def test_no_alert_too_early_or_few_points():
    p = pts([10, 9, 8])
    assert not should_alert_low(p, p[-1][0] + 3600, None, RULE)  # 점 3개
    p = pts([10, 9.5, 9, 8.5, 8])  # 40분 경과
    assert not should_alert_low(p, p[-1][0], None, RULE)


def test_alert_when_last_is_low():
    p = pts([10, 9.8, 9.6, 9.4, 9.2, 9.0, 8.8])
    assert should_alert_low(p, p[-1][0], None, RULE)
    p = pts([8.8, 9.0, 9.2, 9.4, 9.6, 9.8, 10])
    assert not should_alert_low(p, p[-1][0], None, RULE)


def test_cooldown_and_min_drop():
    p = pts([1405, 1404, 1403, 1402, 1401, 1400, 1399])
    now = p[-1][0]
    assert not should_alert_low(p, now, {"ts": now - 30 * 60, "price": 1410}, RULE)  # 쿨다운
    assert not should_alert_low(p, now, {"ts": now - 90 * 60, "price": 1399.5}, RULE)  # 하락폭 부족
    assert should_alert_low(p, now, {"ts": now - 90 * 60, "price": 1402}, RULE)


def test_update_snapshots_rollover_and_alert(tmp_path, monkeypatch):
    monkeypatch.setattr(intraday, "OUT", tmp_path / "fx.json")
    yday = DAY - 86400
    daily = {"USD": [(dt.date(2026, 12, 1), 1410.0), (dt.date(2026, 12, 2), 1409.0), (dt.date(2026, 12, 3), 1395.0)]}
    for i in range(3):  # 어제 점 3개
        intraday.update(["USD"], daily, snap_fn=lambda c, i=i: (1400 + i, yday + i * 600), now_ts=yday + i * 600)
    msgs = []
    for i in range(8):  # 오늘 계속 하락
        data, m = intraday.update(["USD"], daily, snap_fn=lambda c, i=i: (1395 - i, DAY + i * 600),
                                  now_ts=DAY + i * 600)
        msgs += m
    c = data["currencies"]["USD"]
    assert c["history"][-1] == {"date": "2026-12-02", "open": 1400, "high": 1402, "low": 1400, "close": 1402}
    assert c["prev_close"] == 1409.0 and len(c["points"]) == 8 and c["low"] == c["last"] == 1388
    assert len(msgs) == 1 and "최저가" in msgs[0]
    assert json.loads((tmp_path / "fx.json").read_text())["source"].startswith("하나은행")


def test_skip_when_no_quote_today(tmp_path, monkeypatch):
    monkeypatch.setattr(intraday, "OUT", tmp_path / "fx.json")
    data, _ = intraday.update(["USD"], {}, snap_fn=lambda c: (1400, DAY - 86400 * 2), now_ts=DAY)
    assert not data["currencies"]["USD"].get("points")
