import pytest

from fxbuyer import autorecord as ar


@pytest.mark.parametrize("text,cur,foreign,krw", [
    ("12 JPY 샀어요 환전 수수료 평생 무료 환전 금액 98원 → 12 JPY 적용 환율 819.97원", "JPY", 12.0, 98),
    ("달러 100.00 USD 환전 완료 · 139,520원", "USD", 100.0, 139520),
    ("30,000엔을 268,500원에 샀어요", "JPY", 30000.0, 268500),
    ("$100 구매 (적용환율 1,395.20원)", "USD", 100.0, 139520),
    ("외화통장 엔화 환전 JPY 5,000 · 44,750원 (895.00원/100엔)", "JPY", 5000.0, 44750),
    ("USD 88.12 매수 완료 123,368원", "USD", 88.12, 123368),
])
def test_buy_formats(text, cur, foreign, krw):
    r = ar.parse(text)
    assert r["kind"] == "buy" and r["currency"] == cur
    assert r["foreign"] == pytest.approx(foreign) and r["krw"] == pytest.approx(krw, abs=1)


def test_partial_when_only_foreign():
    r = ar.parse("12 JPY 샀어요")
    assert r["kind"] == "partial" and r["currency"] == "JPY" and r["foreign"] == 12.0
    assert ar.parse("100 USD 샀어요")["kind"] == "partial"


def test_toss_screen_rate():
    r = ar.parse("12 JPY 샀어요 환전 금액 98원 → 12 JPY 적용 환율 819.97원")
    assert r["rate"] == pytest.approx(8.1997)  # 토스가 알려준 적용 환율 819.97원/100엔


def test_other_kinds():
    assert ar.parse("이번 주 혜택이 도착했어요")["kind"] == "ignore"
    assert ar.parse("100 USD를 원화로 환전했어요 139,000원")["kind"] == "sell"
    assert ar.parse("환전이 완료됐어요")["kind"] == "unknown"
    assert ar.parse("100 USD 환전 1,000원")["kind"] == "unknown"  # 환율 범위 밖 = 잘못 읽음
    assert ar.parse("")["kind"] == "ignore"


def test_clock():
    assert ar.clock("U+ 3:18 12 JPY") == "03:18"
    assert ar.clock("적용 환율 819.97원") is None
    assert ar.clock("오후 14:05 결제") == "14:05"


def test_parse_sell_amounts():
    r = ar.parse("30000엔 팔았어 276000원")
    assert r["kind"] == "sell" and r["currency"] == "JPY" and r["foreign"] == 30000 and r["krw"] == 276000
    r = ar.parse("100달러 팔았어")
    assert r["kind"] == "partial" and r["sell"] and r["foreign"] == 100
    assert ar.parse("30000엔 샀어")["kind"] == "partial" and not ar.parse("30000엔 샀어")["sell"]
