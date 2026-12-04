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


def test_follow_due():
    kst = P.KST
    t = dt.datetime(2026, 12, 10, 4, 5, tzinfo=kst).timestamp()       # FOMC 새벽 발표 → 그날 10시
    assert dt.datetime.fromtimestamp(P.follow_due(t), kst) == dt.datetime(2026, 12, 10, 10, 0, tzinfo=kst)
    t = dt.datetime(2026, 12, 18, 12, 10, tzinfo=kst).timestamp()     # 일본은행 낮 발표 → 1시간 뒤
    assert dt.datetime.fromtimestamp(P.follow_due(t), kst) == dt.datetime(2026, 12, 18, 13, 10, tzinfo=kst)


def test_reaction_text():
    t = P.reaction_text("USA", "동결", {"USD": 1400.0, "JPY": 9.0}, {"USD": 1393.0, "JPY": 9.01}, 155.0, 154.0)
    assert t.startswith("⏱ 미국 금리 동결 뒤 환율 반응")
    assert "1달러 1,400.0 → 1,393.0원 (-0.50%) 싸짐 · 환전 유리" in t and "100엔" not in t
    assert "엔/달러 155.00 → 154.00" in t
    k = P.reaction_text("KOR", "0.25%p 인상", {"USD": 1400.0, "JPY": 9.0}, {"USD": 1401.0, "JPY": 9.05})
    assert "1달러" in k and "100엔 900.00 → 905.00원 (+0.56%) 비싸짐" in k and "엔/달러" not in k
    assert P.reaction_text("JPN", "동결", {}, {"JPY": 9.0}) is None


def test_change_alert_decided():
    seen = {"JPN": {"rate": 1.25, "at": "2026-10-30T23:59:59+09:00"}}
    got = []
    P.change_alert(seen, {"JPN": P.parse("JPN", _res("1.50", "0.25", "RISING", "2026-12-18T12:00:00+09:00", ""))}, got)
    assert got == [("JPN", "0.25%p 인상")]


def test_apply_next():
    from fxbuyer import freeview as F
    d = dt.date
    ev = [{"date": d(2027, 4, 9), "bank": "BOK", "note": "기준금리 결정"},
          {"date": d(2027, 5, 27), "bank": "BOK", "note": ""},
          {"date": d(2027, 3, 18), "bank": "BOJ", "note": ""}]
    today = d(2027, 2, 26)
    out = F.apply_next(ev, {"BOK": "2027-04-22"}, today)          # 일정 4/9가 틀렸을 때
    bok = [(e["date"], e["note"]) for e in out if e["bank"] == "BOK"]
    assert bok == [(d(2027, 4, 22), "기준금리 결정 (네이버 다음 발표일 기준)"), (d(2027, 5, 27), "")]
    ev2 = [{"date": d(2027, 4, 22), "bank": "BOK", "note": ""}]
    assert [e["date"] for e in F.apply_next(ev2, {"BOK": "2027-04-09"}, today)] == [d(2027, 4, 9)]  # 반대 경우
    assert F.apply_next(ev, {"BOK": "2027-04-09", "BOJ": "2027-03-18"}, today) == sorted(ev, key=lambda e: e["date"])
    assert F.apply_next(ev, {"BOK": "2026-01-01", "XX": "2027-01-01", "BOJ": "bad"}, today) == sorted(ev, key=lambda e: e["date"])


def test_load_calendar_with_next(tmp_path, monkeypatch):
    import json
    from fxbuyer import freeview as F
    monkeypatch.setenv("FX_STATE_DIR", str(tmp_path))
    (tmp_path / F.NEXT_FILE).write_text(json.dumps({"BOK": "2027-01-21"}))   # 네이버가 다른 날짜를 말하면
    bok = [e["date"] for e in F.load_calendar() if e["bank"] == "BOK"]
    assert dt.date(2027, 1, 21) in bok and dt.date(2027, 1, 14) not in bok and dt.date(2027, 2, 25) in bok
