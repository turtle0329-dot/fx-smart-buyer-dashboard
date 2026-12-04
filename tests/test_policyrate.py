"""미·한·일 기준금리: 네이버 응답 해석, 채팅 문구, 변경 알림."""
import datetime as dt

from fxbuyer import extras, policyrate as P


def _res(price, fl, kind, at, nxt):
    return {"result": {"closePrice": price, "fluctuations": fl, "fluctuationsType": {"name": kind},
                       "localTradedAt": at, "nextReleaseKoreaDate": nxt}}


def test_parse():
    it = P.parse("KOR", _res("3.25", "0.25", "RISING", "2026-11-26T10:00:00+09:00", "20270114"))
    assert it["rate"] == 3.25 and it["change"] == 0.25
    assert it["decided"] == dt.date(2026, 11, 26) and it["next"] == dt.date(2027, 1, 14)
    assert P.parse("USA", _res("3.75", "0.25", "FALLING", "2026-12-10T04:00:00+09:00", ""))["change"] == -0.25
    assert P.parse("JPN", _res("1.25", "0.00", "UNCHANGED", "x", None))["change"] == 0
    assert P.parse("USA", {"result": {}}) is None


def test_rate_text():
    snap = {"USA": P.parse("USA", _res("4.00", "0", "UNCHANGED", "2026-10-29T03:00:00+09:00", "20261210")),
            "KOR": P.parse("KOR", _res("3.25", "0.25", "RISING", "2026-11-26T10:00:00+09:00", "20270114"))}
    t = P.rate_text(snap)
    assert "미국 4.00% · 10/29 동결 · 다음 12/10" in t
    assert "한국 3.25% · 11/26 0.25%p 인상 · 다음 1/14" in t
    assert "한·미 금리 차 0.75%p (미국이 높음)" in t
    assert "불러오지 못했어요" in P.rate_text({})


def test_change_alert():
    seen = {}
    old = {"USA": P.parse("USA", _res("4.00", "0", "UNCHANGED", "2026-10-29T03:00:00+09:00", "20261210"))}
    assert P.change_alert(seen, old) == [] and seen["USA"]["rate"] == 4.0   # 처음엔 기억만
    assert P.change_alert(seen, old) == []                                   # 같은 결정
    hold = {"USA": P.parse("USA", _res("4.00", "0", "UNCHANGED", "2026-12-10T04:00:00+09:00", "20270128"))}
    m = P.change_alert(seen, hold)                                           # 동결도 알림
    assert len(m) == 1 and "미국 기준금리 동결: 4.00% 유지" in m[0] and "다음 결정 1/28" in m[0]
    cut = {"USA": P.parse("USA", _res("3.75", "0.25", "FALLING", "2027-01-28T04:00:00+09:00", "20270318"))}
    m = P.change_alert(seen, cut)
    assert len(m) == 1 and "미국 기준금리 0.25%p 인하: 4.00% → 3.75%" in m[0] and "달러 약세" in m[0]
    assert P.change_alert(seen, cut) == []


def test_alias():
    assert extras.normalize_command("금리") == "/rate"
    assert extras.normalize_command("금리일정") == "/schedule"
