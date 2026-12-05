from fxbuyer import telegram
from server import live_server, plan_page


def test_toss_page_values_and_escaping():
    html = plan_page.toss_page("JPY", "30000", "268500", "8.9512")
    assert "268,500원" in html and "30,000엔" in html and 'data-v="268500"' in html
    assert "원하는 환율에 환전하기" in html and 'data-v="895.12"' in html
    assert "supertoss://" in html and "viva.republica.toss" in html
    bad = plan_page.toss_page("<script>", "x", "<b>")
    assert "<script>" not in bad.split("<body>")[1].split("<script>(function")[0]
    assert 'class="tp-copy"' not in bad  # 값이 이상하면 복사 버튼 없이 열기 버튼만


def test_send_button_adds_link_row(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")
    sent = []
    monkeypatch.setattr(telegram, "_call", lambda m, **kw: sent.append(kw))
    telegram.send_button("hi", "✅ 기록", "buy:0:1:2", ("토스 열기", "https://x.sslip.io/go/toss"))
    rows = sent[0]["reply_markup"]["inline_keyboard"]
    assert rows[0][0]["url"].startswith("https://") and rows[1][0]["callback_data"] == "buy:0:1:2"
    telegram.send_button("hi", "✅ 기록", "buy:0:1:2", ("x", "javascript:alert(1)"))
    assert len(sent[1]["reply_markup"]["inline_keyboard"]) == 1


def test_poll_updates_photo(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "7")

    class R:
        def raise_for_status(self):
            pass

        def json(self):
            return {"result": [
                {"update_id": 1, "message": {"chat": {"id": 7}, "photo": [{"file_id": "small"}, {"file_id": "big"}], "caption": "엔화"}},
                {"update_id": 2, "message": {"chat": {"id": 7}, "document": {"file_id": "doc", "mime_type": "image/png"}}},
                {"update_id": 3, "message": {"chat": {"id": 999}, "photo": [{"file_id": "stranger"}]}},
            ]}

    monkeypatch.setattr(telegram.requests, "post", lambda *a, **k: R())
    events, off = telegram.poll_updates(None)
    assert off == 4
    assert events == [{"kind": "photo", "file_id": "big", "caption": "엔화"},
                      {"kind": "photo", "file_id": "doc", "caption": ""}]  # 다른 사람 사진은 무시


def test_vision_request(monkeypatch):
    from fxbuyer import gemini, vision
    seen = {}
    gemini._picked.clear()

    class R:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": "12 JPY\n샀어요"}]}}]}

    def post(url, **kw):
        seen.update(url=url, **kw)
        return R()

    monkeypatch.setattr(gemini.requests, "post", post)
    assert vision.read_text(b"\x89PNG", "image/png", "k", "m1") == "12 JPY\n샀어요"
    part = seen["json"]["contents"][0]["parts"][0]["inline_data"]
    assert part["mime_type"] == "image/png" and part["data"] == "iVBORw==" and "models/m1:" in seen["url"]
