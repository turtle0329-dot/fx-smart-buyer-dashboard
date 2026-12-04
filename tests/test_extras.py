import datetime as dt

from fxbuyer import extras
from fxbuyer.ledger import Purchase

NOW = {"USD": 1400.0, "JPY": 9.2}


def test_alert_add_direction_and_fire_once():
    reply, alerts = extras.handle_alert_cmd("/alert JPY 900", [], NOW)
    assert "설정 완료" in reply and alerts == [{"cur": "JPY", "op": "<=", "rate": 9.0}]
    _, alerts = extras.handle_alert_cmd("/alert USD 1450", alerts, NOW)
    assert alerts[1]["op"] == ">="
    fired, rest = extras.check_alerts(alerts, {"USD": 1410.0, "JPY": 8.99})
    assert len(fired) == 1 and "JPY" in fired[0] and rest == alerts[1:]
    reply, rest = extras.handle_alert_cmd("/alert del 1", rest, NOW)
    assert rest == [] and "삭제" in reply


def test_alert_bad_input():
    for t in ("/alert EUR 1", "/alert JPY abc", "/alert del 5"):
        _, alerts = extras.handle_alert_cmd(t, [], NOW)
        assert alerts == []


def test_parse_amount():
    assert extras.parse_amount("3500엔") == ("JPY", 3500)
    assert extras.parse_amount("¥3,500") == ("JPY", 3500)
    assert extras.parse_amount("1.5만엔") == ("JPY", 15000)
    assert extras.parse_amount("$25") == ("USD", 25)
    assert extras.parse_amount("25 달러") == ("USD", 25)
    assert extras.parse_amount("5만원") == ("KRW", 50000)
    assert extras.parse_amount("3500") is None
    assert extras.parse_amount("안녕") is None


def test_calc_text():
    t = extras.calc_text("JPY", 3500, NOW, {"JPY": 9.0})
    assert "32,200원" in t and "31,500원" in t
    assert "35.71 USD" in extras.calc_text("KRW", 50000, NOW, {})


def test_monthly_report_savings():
    daily = {"USD": [(dt.date(2026, 11, 2), 1400.0), (dt.date(2026, 11, 15), 1380.0),
                     (dt.date(2026, 11, 30), 1390.0)]}
    ps = [Purchase(dt.date(2026, 11, 15), "미국주식", "USD", 100, 1380.0, 138000)]
    t = extras.monthly_report(ps, daily, "2026-11")
    assert "2,000원 아낌" in t  # 1일 1400 대비
    assert "1,000원 아낌" in t  # 월평균 1390 대비
    assert "기록이 없습니다" in extras.monthly_report(ps, daily, "2026-10")
    assert extras.prev_month(dt.date(2027, 1, 1)) == "2026-12"


def test_move_alert_levels():
    assert extras.move_level(1414, 1400, 1.0) == 1
    assert extras.move_level(1371, 1400, 1.0) == -2
    assert extras.move_level(1405, 1400, 1.0) == 0
    seen = {}
    assert extras.should_alert_move(seen, "d1", "USD", 1)
    assert not extras.should_alert_move(seen, "d1", "USD", 1)
    assert extras.should_alert_move(seen, "d1", "USD", 2)
    assert extras.should_alert_move(seen, "d1", "USD", -1)
    assert extras.should_alert_move(seen, "d2", "USD", 1)
    assert "급락" in extras.move_text("USD", 1371, 1400, {"summary": "연준", "drivers": ["금리"]})


def test_leftover():
    assert "보관 추천" in extras.leftover_advice(30000, 9.0, 8.8, 0.5, "일본여행2")
    assert "되팔기 좋은 때" in extras.leftover_advice(30000, 9.5, 8.8, 0.9, None)
    assert "보관 추천" in extras.leftover_advice(30000, 8.5, 8.8, 0.1, None)
    lo = {"amount": 30000}
    assert extras.leftover_sell_signal(lo, 9.5, 0.9, "W1")
    assert extras.leftover_sell_signal(lo, 9.5, 0.9, "W1") is None
    assert extras.leftover_sell_signal(lo, 9.5, 0.5, "W2") is None


def test_korean_aliases():
    assert extras.normalize_command("뉴스") == "/news"
    assert extras.normalize_command(" News ") == "/news"
    assert extras.normalize_command("알림 JPY 900") == "/alert JPY 900"
    assert extras.normalize_command("/plan") == "/plan"
    assert extras.normalize_command("3500엔") == "3500엔"
    assert extras.normalize_command("안녕") == "안녕"


def test_make_backup(tmp_path):
    import datetime as dt
    import io
    import zipfile
    from fxbuyer import extras
    (tmp_path / "purchases.csv").write_text("date,goal\n2026-12-01,여행\n", encoding="utf-8")
    (tmp_path / "state.json").write_text("{}", encoding="utf-8")
    name, data, names = extras.make_backup(
        [tmp_path / "purchases.csv", tmp_path / "state.json", tmp_path / "없음.yaml"], dt.datetime(2026, 12, 6, 21))
    assert name == "fx-backup-20261206.zip"
    assert names == ["purchases.csv", "state.json"]
    z = zipfile.ZipFile(io.BytesIO(data))
    assert z.read("purchases.csv").decode() == "date,goal\n2026-12-01,여행\n"


def test_backup_alias():
    from fxbuyer import extras
    assert extras.normalize_command("백업") == "/backup"


def test_profit_alert_steps():
    from fxbuyer import extras
    seen = {}
    # 평균 9.0원/엔(=900원/100엔)에 30000엔
    assert extras.profit_alert(seen, "JPY", 9.2, 30000, 270000, 3) is None        # +2.2%
    m = extras.profit_alert(seen, "JPY", 9.28, 30000, 270000, 3)                  # +3.1%
    assert m and "3.1%" in m and "+8,400원" in m
    assert extras.profit_alert(seen, "JPY", 9.30, 30000, 270000, 3) is None       # 같은 단계
    assert extras.profit_alert(seen, "JPY", 9.37, 30000, 270000, 3)               # +4.1% → 다음 단계
    assert extras.profit_alert(seen, "JPY", 9.0, 30000, 270000, 3) is None        # 내려오면 초기화
    assert seen == {}
    assert extras.profit_alert(seen, "JPY", 9.28, 30000, 270000, 0) is None       # 꺼짐


def test_profit_cmd():
    from fxbuyer import extras
    st = {}
    assert extras.handle_profit_cmd("/profit", st) is None
    assert "5%" in extras.handle_profit_cmd("/profit 5", st) and st["profit_pct"] == 5
    extras.handle_profit_cmd("/profit 끄기", st)
    assert st["profit_pct"] == 0
    assert extras.normalize_command("수익 5") == "/profit 5"
    t = extras.profit_text({"JPY": (30000, 270000)}, {"JPY": 9.3}, 3)
    assert "+9,000원" in t and "+3.3%" in t


def test_holdings_after_sale():
    import datetime as dt
    from fxbuyer import extras
    from fxbuyer.ledger import Purchase, Sale
    d = dt.date(2026, 12, 1)
    ps = [Purchase(d, "여행", "JPY", 30000, 9.0, 270000), Purchase(d, "여행", "JPY", 10000, 9.4, 94000)]
    ss = [Sale(d, "JPY", 20000, 9.5, 190000)]
    f, k = extras.holdings(ps, ss)["JPY"]
    assert f == 20000 and round(k) == 182000           # 평균 9.1원 × 2만엔
    assert round(extras.realized(ps, ss)["JPY"]) == 8000  # 190000 - 20000×9.1
    assert "JPY" not in extras.holdings(ps, ss + [Sale(d, "JPY", 20000, 9.5, 190000)])  # 다 팜


def test_save_daily_backup(tmp_path):
    import datetime as dt
    from fxbuyer import extras
    src = tmp_path / "purchases.csv"
    src.write_text("date\n", encoding="utf-8")
    folder = tmp_path / "backups"
    folder.mkdir()
    (folder / "fx-backup-20261101.zip").write_bytes(b"old")   # 30일 넘음 → 지움
    (folder / "fx-backup-20261120.zip").write_bytes(b"keep")
    now = dt.datetime(2026, 12, 6, 10)
    p = extras.save_daily_backup(folder, [src], now)
    assert p and p.name == "fx-backup-20261206.zip"
    assert sorted(f.name for f in folder.iterdir()) == ["fx-backup-20261120.zip", "fx-backup-20261206.zip"]
    assert extras.save_daily_backup(folder, [src], now) is None      # 하루 한 번만
    assert extras.latest_backup(folder) == "2026-12-06"
    assert extras.save_daily_backup(tmp_path / "x", [tmp_path / "없음"], now) is None
    assert extras.latest_backup(tmp_path / "x") == ""


def test_total_savings():
    import datetime as dt
    from fxbuyer import extras
    from fxbuyer.ledger import Purchase
    d = dt.date
    ps = [Purchase(d(2026, 11, 5), "여행", "JPY", 10000, 9.0, 90000),       # 11월 평균 9.1 → 1,000원 아낌
          Purchase(d(2026, 12, 2), "여행", "JPY", 10000, 9.2, 92000),       # 12월 평균 9.1 → 1,000원 더 씀
          Purchase(d(2026, 6, 2), "여행", "JPY", 10000, 9.2, 92000)]        # 자료 없음 → 빠짐
    daily = {"JPY": [(d(2026, 11, 3), 9.0), (d(2026, 11, 20), 9.2), (d(2026, 12, 1), 9.1)]}
    t = extras.total_savings(ps, daily)
    assert t["months"] == ["2026-11", "2026-12"] and t["skipped"] == ["2026-06"] and abs(t["save_mean"]) < 1e-6
    daily["JPY"].append((d(2026, 12, 3), 9.3))                                # 12월 평균 9.2 → 차이 없음
    t = extras.total_savings(ps, daily)
    assert round(t["save_mean"]) == 1000 and "누적 2개월: 월평균 환율 대비 1,000원 아낌" in extras.total_line(t)
    assert "누적" in extras.monthly_report(ps, daily, "2026-11")


def test_plain():
    from fxbuyer.plain import plain
    assert plain("🔔 USD 오늘 최저가\n  · 뉴스 제목") == "USD 오늘 최저가\n  · 뉴스 제목"
    assert plain("⚡📈 USD 급등 +1.20%") == "USD 급등 +1.20%"
    assert plain("알림의 [✅ 환전했어요] 버튼") == "알림의 [환전했어요] 버튼"
    assert plain("✈️ D-3 2/10 일본여행 출발") == "D-3 2/10 일본여행 출발"
    assert plain("1,000원 → 900원 · ① ② ≈ ■") == "1,000원 → 900원 · ① ② ≈ ■"   # 기호는 그대로


def test_pushtest_alias():
    from fxbuyer import extras
    assert extras.normalize_command("알림테스트") == "/pushtest"
    assert extras.normalize_command("알림 테스트") == "/pushtest"
    assert extras.normalize_command("알림 JPY 900") == "/alert JPY 900"


def test_market_quiet():
    import datetime as dt
    from server import live_server as L
    k = L.KST
    assert L.market_quiet(dt.datetime(2026, 12, 7, 3, 0, tzinfo=k))        # 월 03시
    assert not L.market_quiet(dt.datetime(2026, 12, 7, 9, 0, tzinfo=k))    # 월 09시
    assert not L.market_quiet(dt.datetime(2026, 12, 5, 1, 0, tzinfo=k))    # 토 01시 (금요일 밤 거래)
    assert L.market_quiet(dt.datetime(2026, 12, 6, 15, 0, tzinfo=k))       # 일요일
    assert L.fx_weekend(dt.datetime(2026, 12, 6, 15, 0, tzinfo=k)) and not L.fx_weekend(dt.datetime(2026, 12, 7, 7, 0, tzinfo=k))
