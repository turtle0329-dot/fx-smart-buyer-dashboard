"""앱 안 도우미(텔레그램 대신): 웹 푸시 암호화, 메시지·버튼·백업 엔드포인트."""
import base64
import datetime as dt
import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

from fxbuyer import ledger, webpush
from fxbuyer.config import Config, Goal
from server import live_server as L


def _b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(ledger, "DATA", tmp_path)
    monkeypatch.setattr(ledger, "PURCHASES", tmp_path / "purchases.csv")
    monkeypatch.setattr(ledger, "SALES", tmp_path / "sales.csv")
    monkeypatch.setattr(ledger, "STATE", tmp_path / "state.json")
    cfg = Config(goals=[Goal("미국주식", "invest", "USD", monthly_krw=500_000),
                        Goal("일본여행", "travel", "JPY", target_krw=1_000_000, deadline=dt.date(2027, 2, 1))])
    monkeypatch.setattr(L, "_cfg", lambda: cfg)
    monkeypatch.setattr(L, "_current", lambda: {"USD": 1400.0, "JPY": 8.2})
    sent = []
    monkeypatch.setattr(L.telegram, "send", lambda t: sent.append(("send", t)))
    monkeypatch.setattr(L.telegram, "send_button", lambda t, b, d, link=None: sent.append(("button", t, d)))
    return sent


def test_push_encrypt_roundtrip():
    ua = ec.generate_private_key(ec.SECP256R1())
    pub = ua.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    auth = _b64(b"0123456789abcdef")
    msg = json.dumps({"title": "엔화 최저가", "body": "지금 사세요"}, ensure_ascii=False).encode()
    data = webpush.encrypt(msg, _b64(pub), auth)
    assert data[16:20] == (4096).to_bytes(4, "big") and data[20] == 65
    assert webpush.decrypt(data, ua, auth) == msg


def test_push_rfc8291_vector():
    """RFC 8291 부록 A 예시와 같은 결과가 나와야 함."""
    as_priv = ec.derive_private_key(int.from_bytes(_unb64("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"), ec.SECP256R1())
    out = webpush.encrypt(b"When I grow up, I want to be a watermelon",
                          "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
                          "BTBZMqHH6r4Tts7J_aSIgg", salt=_unb64("DGv6ra1nlYgDCS1FRnbzlw"), as_priv=as_priv)
    assert _b64(out) == ("DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")


def test_vapid_header_verifies(env):
    h = webpush.vapid_header("https://fcm.googleapis.com/fcm/send/abc", sub="https://example.org")
    t, k = h[len("vapid t="):].split(", k=")
    head, claims, sig = t.split(".")
    c = json.loads(_unb64(claims))
    assert c["aud"] == "https://fcm.googleapis.com" and c["sub"] == "https://example.org"
    raw = _unb64(sig)
    pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), _unb64(k))
    pub.verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")),
               f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))
    assert k == webpush.public_key()  # 키는 저장돼서 다음에도 같음


def test_subs_and_send(env, monkeypatch):
    ua = ec.generate_private_key(ec.SECP256R1())
    pub = _b64(ua.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
    with pytest.raises(ValueError):
        webpush.add_sub({"endpoint": "http://x"})
    webpush.add_sub({"endpoint": "https://push.example/a", "keys": {"p256dh": pub, "auth": _b64(b"x" * 16)}})
    webpush.add_sub({"endpoint": "https://push.example/gone", "keys": {"p256dh": pub, "auth": _b64(b"x" * 16)}})
    got = []

    class R:
        def __init__(self, code):
            self.status_code, self.text = code, ""

    def post(url, data, timeout, headers):
        got.append((url, webpush.decrypt(data, ua, _b64(b"x" * 16)), headers))
        return R(410 if url.endswith("gone") else 201)
    monkeypatch.setattr(webpush.requests, "post", post)
    n = webpush.send(webpush.message("🔔 엔화 최저가\n지금 8.2원", action=("✅ 환전했어요", "buy:1:30000:8.2")))
    assert n == 1 and [s["endpoint"] for s in webpush.load_subs()] == ["https://push.example/a"]  # 만료 구독 삭제
    m = json.loads(got[0][1])
    assert m["title"] == "엔화 최저가" and m["action"]["label"] == "환전했어요" and m["action"]["data"] == "buy:1:30000:8.2"
    assert got[0][2]["Content-Encoding"] == "aes128gcm" and got[0][2]["Authorization"].startswith("vapid t=")


def test_handle_text_collect(env):
    out = L.Collect()
    L.handle_text("30000엔 샀어", out)
    assert len(ledger.load_purchases()) == 1 and env == []  # 앱에서 보낸 건 텔레그램으로 안 감
    it = out.items[-1]
    assert "환전을 기록했어요" in it["text"] and it["button"]["data"].startswith("undo:JPY:30000:")
    assert "지웠어요" in L.do_action(it["button"]["data"]) and ledger.load_purchases() == []
    out = L.Collect()
    L.handle_text("3500엔", out)
    assert "원" in out.items[0]["text"]
    out = L.Collect()
    L.handle_text("백업", out)
    assert out.items[0]["link"]["url"] == "/plan/backup"


def test_action_desc(env):
    assert "30,000 JPY" in L.action_desc("buy:1:30000:8.2") and "기록할까요" in L.action_desc("buy:1:30000:8.2")
    assert "되돌릴까요" in L.action_desc("undo:JPY:30000:8.200000:2026-12-04")
    assert L.action_desc("zzz") == ""


def test_notify_goes_both(env, monkeypatch):
    pushed = []
    monkeypatch.setattr(L.webpush, "has_subs", lambda: True)
    monkeypatch.setattr(L, "_push", lambda *a: pushed.append(a))
    L.notify("🔔 JPY 오늘 최저가", ("✅ 환전했어요 (기록)", "buy:1:30000:8.2"))
    for t in threading.enumerate():
        if t is not threading.current_thread() and t.daemon:
            t.join(0.5)
    assert env[-1][0] == "button" and pushed and pushed[0][1][1] == "buy:1:30000:8.2"


@pytest.fixture
def server(env, monkeypatch):
    monkeypatch.setattr(L, "PASSWORD", "pw")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), L.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    auth = "Basic " + base64.b64encode(b"x:pw").decode()

    def call(path, body=None, ctype="application/json", origin=True, method=None):
        req = urllib.request.Request(base + path, data=body, method=method or ("POST" if body is not None else "GET"))
        req.add_header("Authorization", auth)
        if body is not None:
            req.add_header("Content-Type", ctype)
        if origin:
            req.add_header("Origin", base)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()
    yield call
    srv.shutdown()


def test_endpoints(server):
    code, _, b = server("/plan/say", json.dumps({"text": "100달러 샀어"}).encode())
    rep = json.loads(b)["replies"]
    assert code == 200 and "기록했어요" in rep[-1]["text"]
    code, _, b = server("/plan/act", json.dumps({"data": rep[-1]["button"]["data"]}).encode())
    assert "지웠어요" in json.loads(b)["text"]
    assert server("/plan/say", b"{}", origin=False)[0] == 403  # 다른 사이트에서 보낸 요청 차단
    code, _, b = server("/plan/capture", b"not an image", ctype="text/plain")
    assert code == 415
    code, _, b = server("/plan/capture", b"\x89PNG", ctype="image/png")
    assert "Gemini 키" in json.loads(b)["replies"][0]["text"]
    code, _, b = server("/plan/push/key")
    assert len(_unb64(json.loads(b)["key"])) == 65


def test_backup_download(server):
    L.planner.record(L._cfg(), "JPY", 5000, 8.2)
    code, h, b = server("/plan/backup")
    assert code == 200 and h["Content-Type"] == "application/zip" and b[:2] == b"PK"
    assert "attachment" in h["Content-Disposition"]


def test_news_brief_three_lines(env, monkeypatch):
    plan = {"briefing": {"text": "💵 달러: FOMC 전이라 나눠 사는 게 좋아요. 이번 주는 변동이 클 수 있어서 한 번에 몰아 사지 마세요.\n💴 엔화: 낮은 편", "source": "gemini"},
            "outlooks": {"USD": {"summary": "달러 강세 흐름"}, "JPY": {"summary": "엔화 약세 흐름"}},
            "world": {"events": [{"days": 3, "date": "2026-12-10", "name": "미국 FOMC", "currencies": ["USD"], "note": "", "bank": "FED"}],
                      "headlines": {"JPY": {"items": [{"title": "日銀、追加利上げを議論"}]}}}}
    lines = L.planner.news_brief(plan).splitlines()
    assert len(lines) == 3 and lines[0].startswith("💵") and lines[0].endswith("…") and len(lines[0]) <= 60
    assert lines[1] == "💴 엔화: 낮은 편" and lines[2] == "📰 日銀、追加利上げを議論"
    assert "FOMC" not in "\n".join(lines[1:])  # 금리 일정은 '일정'으로
    plan2 = dict(plan, briefing=None, world={"events": []})
    assert L.planner.news_brief(plan2).splitlines() == ["💵 달러 강세 흐름", "💴 엔화 약세 흐름"]
    monkeypatch.setitem(L._state, "plan", plan)
    out = L.Collect()
    L.handle_text("뉴스", out, brief=True)
    assert out.items[0]["text"].count("\n") == 2 and out.items[0]["link"]["url"] == "/plan#world"


def test_schedule(env, monkeypatch):
    today = dt.date(2026, 12, 4)
    ev = [{"date": dt.date(2026, 12, 10), "bank": "FOMC", "note": "점도표"},
          {"date": dt.date(2026, 12, 19), "bank": "BOJ", "note": ""},
          {"date": dt.date(2026, 11, 1), "bank": "BOK", "note": ""},      # 지난 일정
          {"date": dt.date(2027, 6, 1), "bank": "BOK", "note": ""}]       # 60일 넘음
    t = L.planner.schedule_text(ev, today, L._cfg().goals).splitlines()
    assert t[0] == "📅 다가오는 일정"
    assert t[1] == "D-6 12/10 미국 FOMC 금리 결정 · 점도표" and t[2] == "D-15 12/19 일본은행 금리 결정"
    assert t[3].startswith("✈️ D-59 2/1 일본여행 출발") and "전날 18시" in t[4]
    assert "없어요" in L.planner.schedule_text([], today)
    monkeypatch.setattr(L.freeview, "load_calendar", lambda: ev)
    out = L.Collect()
    L.handle_text("일정", out, brief=True)
    assert "다가오는 일정" in out.items[0]["text"] and out.items[0]["link"]["url"] == "/plan#world"


def test_rate_chat(env, monkeypatch):
    from fxbuyer import policyrate
    snap = {"KOR": policyrate.parse("KOR", {"result": {"closePrice": "3.25", "fluctuations": "0.25",
            "fluctuationsType": {"name": "RISING"}, "localTradedAt": "2026-11-26T10:00:00+09:00",
            "nextReleaseKoreaDate": "20270114"}})}
    monkeypatch.setattr(policyrate, "snapshot", lambda: snap)
    monkeypatch.setitem(L._state, "policy_ts", 0.0)
    out = L.Collect()
    L.handle_text("금리", out)
    assert "한국 3.25%" in out.items[0]["text"]
    sent = []
    monkeypatch.setattr(L, "notify", lambda m, *a, **k: sent.append(m))
    monkeypatch.setattr(L, "alerts_on", lambda: True)
    monkeypatch.setitem(L._state, "policy_ts", 0.0)
    L.check_policy()                       # 처음엔 기억만
    assert sent == []
    snap["KOR"] = dict(snap["KOR"], rate=3.0, at="2027-01-14T10:00:00+09:00")
    monkeypatch.setitem(L._state, "policy_ts", 0.0)
    L.check_policy()
    assert len(sent) == 1 and "한국 기준금리 0.25%p 인하" in sent[0]


def test_policy_follow(env, monkeypatch):
    import time as _t
    sent = []
    monkeypatch.setattr(L, "notify", lambda m, *a, **k: sent.append(m))
    monkeypatch.setattr(L, "alerts_on", lambda: True)
    monkeypatch.setattr(L, "_usdjpy", lambda: None)
    st = ledger.load_state()
    st["policy_follow"] = [{"code": "USA", "word": "동결", "due": _t.time() - 10, "base": {"USD": 1410.0}, "uj": None},
                           {"code": "JPN", "word": "동결", "due": _t.time() + 999, "base": {"JPY": 8.0}, "uj": None},
                           {"code": "KOR", "word": "동결", "due": _t.time() - 86400, "base": {"USD": 1.0}, "uj": None}]
    ledger.save_state(st)
    L.check_policy_follow()
    assert len(sent) == 1 and "1달러 1,410.0 → 1,400.0원" in sent[0]          # 늦은 KOR은 버림
    assert [f["code"] for f in ledger.load_state()["policy_follow"]] == ["JPN"]
