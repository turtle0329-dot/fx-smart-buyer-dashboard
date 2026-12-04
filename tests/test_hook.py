import datetime as dt

import pytest

from fxbuyer import ledger
from fxbuyer.config import Config, Goal
from server import live_server as L


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(ledger, "DATA", tmp_path)
    monkeypatch.setattr(ledger, "PURCHASES", tmp_path / "purchases.csv")
    monkeypatch.setattr(ledger, "STATE", tmp_path / "state.json")
    cfg = Config(goals=[Goal("미국주식", "invest", "USD", monthly_krw=500_000),
                        Goal("일본여행", "travel", "JPY", target_krw=1_000_000, deadline=dt.date(2027, 2, 1))])
    monkeypatch.setattr(L, "_cfg", lambda: cfg)
    monkeypatch.setattr(L, "_current", lambda: {"USD": 1400.0, "JPY": 8.2})
    sent = []
    monkeypatch.setattr(L.telegram, "send", lambda t: sent.append(("send", t)))
    monkeypatch.setattr(L.telegram, "send_button", lambda t, b, d, link=None: sent.append(("button", t, d)))
    return sent


def test_records_toss_screen_and_undo(env):
    assert L.handle_hook("12 JPY 샀어요 환전 금액 98원 → 12 JPY 적용 환율 819.97원") == "recorded"
    ps = ledger.load_purchases()
    assert len(ps) == 1 and ps[0].goal == "일본여행" and ps[0].foreign_amount == 12 and round(ps[0].krw) == 98
    kind, text, data = env[-1]
    assert kind == "button" and text.startswith("🤖 토스 알림으로 환전을 기록했어요") and data.startswith("undo:JPY:12:")
    assert L.handle_hook("12 JPY 샀어요 환전 금액 98원 → 12 JPY 적용 환율 819.97원") == "duplicate"
    assert "지웠어요" in L._undo(data) and ledger.load_purchases() == []


def test_partial_uses_current_rate_and_manual_duplicate(env):
    assert L.handle_hook("100 USD 샀어요") == "recorded"
    assert "고시 환율로 계산" in env[-1][1] and "⚠️" not in env[-1][1]
    L.planner.record(L._cfg(), "JPY", 5000, 8.2)  # 버튼으로 기록한 것처럼
    assert L.handle_hook("5,000 JPY 환전 완료 41,000원") == "recorded"  # 같은 금액이라도 기록하고
    assert "같은 금액" in env[-1][1] and "되돌리기" in env[-1][1]      # 버튼 기록과 겹쳤을 수 있다고 알림


def test_test_unknown_ignore(env):
    assert L.handle_hook("테스트") == "test" and "연결 확인" in env[-1][1]
    assert L.handle_hook("이번 주 혜택") == "ignored"
    assert L.handle_hook("환전이 완료됐어요") == "unknown" and "못 읽었어요" in env[-1][1]


def test_hook_token(monkeypatch):
    monkeypatch.setattr(L, "PASSWORD", "pw1")
    t1 = L.hook_token()
    monkeypatch.setattr(L, "PASSWORD", "pw2")
    assert len(t1) == 24 and L.hook_token() != t1
    monkeypatch.setattr(L, "PASSWORD", "")
    assert L.hook_token() == ""


def test_typed_and_photo(env, monkeypatch):
    assert L.record_text("30000엔 샀어", "입력") == "recorded"
    assert "보내주신 메시지로" in env[-1][1] and "지금 고시 환율" in env[-1][1]
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setattr(L.telegram, "download_file", lambda fid: (b"img", "image/jpeg"))
    monkeypatch.setattr(L.vision, "read_text", lambda data, mime, key, model=None:
                        "12 JPY\n샀어요\n환전 수수료 평생 무료\n환전 금액 98원 → 12 JPY\n적용 환율 819.97원")
    assert L.handle_photo("f1") == "recorded"
    assert env[-1][1].startswith("🤖 토스 캡처로 환전을 기록했어요")
    monkeypatch.setattr(L.vision, "read_text", lambda *a, **k: "오늘의 혜택")
    assert L.handle_photo("f2") == "ignored" and "찾지 못했어요" in env[-1][1]
    monkeypatch.delenv("GEMINI_API_KEY")
    assert L.handle_photo("f3") == "no-key"


def test_same_amount_different_capture_time(env, monkeypatch):
    screen = "U+ {t}\n12 JPY\n샀어요\n환전 금액 98원 → 12 JPY\n적용 환율 {r}원"
    assert L.record_text(screen.format(t="3:15", r="819.97"), "캡처") == "recorded"
    assert "캡처 시각 03:15" in env[-1][1] and "⚠️" not in env[-1][1]
    assert L.record_text(screen.format(t="3:18", r="820.61"), "캡처") == "recorded"   # 시각 다름 → 새 환전
    assert "⚠️" not in env[-1][1]
    assert L.record_text(screen.format(t="3:18", r="820.61") + " ", "캡처") == "duplicate"  # 같은 캡처
    assert L.record_text("U+ 3:18 12 JPY 샀어요 환전 금액 98원 → 12 JPY 적용 환율 820.62원", "캡처") == "duplicate"
    assert len(ledger.load_purchases()) == 2


def test_stale_mark_without_record_is_not_duplicate(env):
    text = "U+ 3:18 12 JPY 샀어요 환전 금액 98원 → 12 JPY 적용 환율 820.61원"
    import hashlib, time
    key = hashlib.sha256(" ".join(text.split()).encode()).hexdigest()[:16]
    L._mutate_state(lambda st: st.__setitem__("hook_seen", [[key, time.time()]]))  # 예전 코드가 남긴 표시
    assert L.record_text(text, "캡처") == "recorded"
    assert L.record_text(text, "캡처") == "duplicate"


def test_no_warning_when_rate_differs_and_uses_screen_krw(env):
    L.planner.record(L._cfg(), "JPY", 12, 8.2061)  # 직접 입력 기록 (820.61원/100엔)
    assert L.record_text("U+ 3:27 12 JPY 샀어요 환전 금액 98원 → 12 JPY 적용 환율 821.62원", "캡처") == "recorded"
    assert "⚠️" not in env[-1][1]               # 환율이 다르니 다른 환전
    assert "= 98원" in env[-1][1]                # 화면의 원화 금액 그대로
    L.planner.record(L._cfg(), "JPY", 30, 8.2162)
    assert L.record_text("U+ 3:40 30 JPY 샀어요 환전 금액 246원 → 30 JPY 적용 환율 821.62원", "캡처") == "recorded"
    assert "⚠️" in env[-1][1]                    # 금액·환율 같음 → 겹쳤을 수 있다고 알림


def test_slow_plan_does_not_block(env, monkeypatch):
    import threading
    import time
    started, release = threading.Event(), threading.Event()

    def slow_build(cfg, st, closes, current):
        started.set()
        release.wait(5)  # Gemini가 오래 걸리는 상황
        st["briefing"] = {"text": "새 브리핑", "source": "auto", "ts": 1}
        return {"goals": [], "new": True}

    monkeypatch.setattr(L.planner, "build", slow_build)
    with L._lock:
        L._state.update(quotes={"USD": (1400.0, 0), "JPY": (8.2, 0)}, daily={}, plan={"old": True})
    t = threading.Thread(target=L.refresh_plan)
    t.start()
    assert started.wait(2)
    t0 = time.time()
    assert L.refresh_plan() == {"old": True}                 # 계산 중이면 기다리지 않고 직전 계획
    L._mutate_state(lambda st: st.__setitem__("alerts", [1]))  # 기록·알림 저장도 안 막힘
    assert time.time() - t0 < 1
    release.set()
    t.join(5)
    st = L.ledger.load_state()
    assert st["alerts"] == [1] and st["briefing"]["text"] == "새 브리핑"  # 계산 중 바뀐 값 + 캐시 모두 보존
    assert L._state["plan"] == {"goals": [], "new": True}
