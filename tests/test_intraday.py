import datetime as dt
import json

from fxbuyer import intraday
from fxbuyer.intraday import KST, LowAlertRule, should_alert_low

DAY = dt.datetime(2026, 12, 3, tzinfo=KST).timestamp()
RULE = LowAlertRule()


def pts(prices, start_min=0, step=5):
    return [[DAY + (start_min + i * step) * 60, p] for i, p in enumerate(prices)]


def test_no_alert_too_early():
    p = pts([10, 9, 8])
    assert not should_alert_low(p, DAY, p[-1][0], None, RULE)


def test_alert_when_last_is_low():
    p = pts([10, 9, 8], start_min=180)
    assert should_alert_low(p, DAY, p[-1][0], None, RULE)
    assert not should_alert_low(pts([8, 9, 10], 180), DAY, DAY + 200 * 60, None, RULE)


def test_cooldown_and_min_drop():
    p = pts([1400, 1399], start_min=180)
    now = p[-1][0]
    assert not should_alert_low(p, DAY, now, {"ts": now - 30 * 60, "price": 1410}, RULE)  # 쿨다운
    assert not should_alert_low(p, DAY, now, {"ts": now - 90 * 60, "price": 1399.5}, RULE)  # 하락폭 부족
    assert should_alert_low(p, DAY, now, {"ts": now - 90 * 60, "price": 1402}, RULE)


def test_update_rollover_and_alert(tmp_path, monkeypatch):
    monkeypatch.setattr(intraday, "OUT", tmp_path / "fx.json")
    yday = DAY - 86400
    bars_y = [[yday + i * 300, 1400 + i] for i in range(10)]
    intraday.update(["USD"], bars_fn=lambda c: bars_y, now_ts=yday + 3000)
    bars_t = bars_y + [[DAY + i * 300, 1395 - i * 0.5] for i in range(40)]  # 오늘 계속 하락
    data, msgs = intraday.update(["USD"], {"USD": [1380, 1450]}, bars_fn=lambda c: bars_t,
                                 now_ts=DAY + 40 * 300)
    c = data["currencies"]["USD"]
    assert c["history"][-1]["low"] == 1400 and c["history"][-1]["close"] == 1409
    assert c["prev_close"] == 1409 and c["low"] == c["last"]
    assert len(msgs) == 1 and "최저가" in msgs[0]
    assert json.loads((tmp_path / "fx.json").read_text())["currencies"]["USD"]["alerts"]
