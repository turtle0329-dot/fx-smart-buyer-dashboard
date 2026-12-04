from fxbuyer import telegram
from server import live_server, plan_page


def test_toss_link(monkeypatch):
    monkeypatch.delenv("FX_PUBLIC_URL", raising=False)
    assert live_server._toss_link("USD", "buy:0:88.12:1400.000000") is None
    monkeypatch.setenv("FX_PUBLIC_URL", "https://1-2-3-4.sslip.io/")
    label, url = live_server._toss_link("USD", "buy:0:88.12:1400.000000")
    assert label == "💙 토스 열기"
    assert url == "https://1-2-3-4.sslip.io/go/toss?cur=USD&f=88.12&krw=123368"
    assert live_server._toss_link("USD", "buy:bad") is None


def test_toss_page_values_and_escaping():
    html = plan_page.toss_page("JPY", "30000", "268500")
    assert "268,500원" in html and "30,000엔" in html and 'data-v="268500"' in html
    assert "supertoss://" in html and "viva.republica.toss" in html
    bad = plan_page.toss_page("<script>", "x", "<b>")
    assert "<script>" not in bad.split("<body>")[1].split("<script>(function")[0]
    assert 'id="copy"' not in bad  # 금액이 이상하면 금액 없이 열기 버튼만


def test_send_button_adds_link_row(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")
    sent = []
    monkeypatch.setattr(telegram, "_call", lambda m, **kw: sent.append(kw))
    telegram.send_button("hi", "✅ 기록", "buy:0:1:2", ("💙 토스 열기", "https://x.sslip.io/go/toss"))
    rows = sent[0]["reply_markup"]["inline_keyboard"]
    assert rows[0][0]["url"].startswith("https://") and rows[1][0]["callback_data"] == "buy:0:1:2"
    telegram.send_button("hi", "✅ 기록", "buy:0:1:2", ("x", "javascript:alert(1)"))
    assert len(sent[1]["reply_markup"]["inline_keyboard"]) == 1
