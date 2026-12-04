"""미국·한국·일본 기준금리 (네이버 증권 '기준금리', 키 불필요).

- 채팅 '금리': 지금 기준금리 · 마지막 결정(인상/인하/동결) · 다음 발표일
- 알림: 새 결정에서 금리가 바뀌면 (동결은 알리지 않음)
공식 API가 아니라 가끔 실패할 수 있음 → 실패한 나라만 빠짐.
"""
from __future__ import annotations

import datetime as dt

import requests

URL = "https://m.stock.naver.com/front-api/marketIndex/productDetail"
HEADERS = {"User-Agent": "Mozilla/5.0 (fx-dashboard)"}

# 키: (이름, 어느 통화에 어떤 영향인지 — 인상일 때 / 인하일 때)
BANKS = {
    "USA": ("미국", "달러 강세(원/달러↑) 요인", "달러 약세(원/달러↓) 요인"),
    "KOR": ("한국", "원화 강세(달러·엔 환전에 유리) 요인", "원화 약세(달러·엔 비싸짐) 요인"),
    "JPN": ("일본", "엔화 강세(원/엔↑) 요인", "엔화 약세(원/엔↓) 요인"),
}


def _date(s: str | None) -> dt.date | None:
    try:
        return dt.datetime.strptime(s, "%Y%m%d").date() if s else None
    except ValueError:
        return None


def parse(code: str, res: dict) -> dict | None:
    """네이버 응답 → {code, name, rate, change(+/-/0), at, decided, next}."""
    r = (res or {}).get("result") or {}
    try:
        rate = float(r["closePrice"])
    except (KeyError, TypeError, ValueError):
        return None
    try:
        chg = abs(float(r.get("fluctuations") or 0))
    except ValueError:
        chg = 0.0
    kind = ((r.get("fluctuationsType") or {}).get("name") or "").upper()
    if kind == "FALLING":
        chg = -chg
    elif kind != "RISING":
        chg = 0.0
    at = r.get("localTradedAt") or ""
    try:
        decided = dt.datetime.fromisoformat(at).date()
    except ValueError:
        decided = None
    return {"code": code, "name": BANKS[code][0], "rate": rate, "change": round(chg, 2),
            "at": at, "decided": decided, "next": _date(r.get("nextReleaseKoreaDate"))}


def fetch(code: str) -> dict | None:
    r = requests.get(URL, params={"category": "standardInterest", "reutersCode": code},
                     headers=HEADERS, timeout=15)
    r.raise_for_status()
    return parse(code, r.json())


def snapshot() -> dict[str, dict]:
    out = {}
    for code in BANKS:
        try:
            it = fetch(code)
        except Exception as e:  # noqa: BLE001
            print(f"[policyrate] {code} 실패: {e}", flush=True)
            continue
        if it:
            out[code] = it
    return out


def _md(d: dt.date | None) -> str:
    return f"{d.month}/{d.day}" if d else "?"


def _word(chg: float) -> str:
    return f"{abs(chg):.2f}%p {'인상' if chg > 0 else '인하'}" if chg else "동결"


def rate_text(snap: dict[str, dict]) -> str:
    """채팅 '금리' 답."""
    if not snap:
        return "기준금리를 지금 불러오지 못했어요. 잠시 후 다시 보내주세요."
    lines = ["🏦 기준금리"]
    for code in BANKS:
        it = snap.get(code)
        if it:
            lines.append(f"{it['name']} {it['rate']:.2f}% · {_md(it['decided'])} {_word(it['change'])}"
                         f" · 다음 {_md(it['next'])}")
    us, kr = snap.get("USA"), snap.get("KOR")
    if us and kr:
        gap = us["rate"] - kr["rate"]
        lines.append(f"한·미 금리 차 {abs(gap):.2f}%p ({'미국' if gap > 0 else '한국'}이 높음)" if gap else "한·미 금리 같음")
    lines.append("금리가 바뀌면 바로 알려드려요.")
    return "\n".join(lines)


def change_alert(seen: dict, snap: dict[str, dict]) -> list[str]:
    """새 결정이 나와 금리가 바뀌었으면 알림 문구. seen(state)에 마지막 값을 기억한다.
    처음 보는 나라는 기억만 하고 알리지 않음 (설치 직후 옛 결정으로 알림이 가지 않게)."""
    msgs = []
    for code, it in snap.items():
        old = seen.get(code)
        seen[code] = {"rate": it["rate"], "at": it["at"]}
        if not old or old.get("at") == it["at"] or abs(old.get("rate", it["rate"]) - it["rate"]) < 1e-9:
            continue
        diff = it["rate"] - old["rate"]
        name, up, down = BANKS[code]
        msgs.append(f"🏦 {name} 기준금리 {_word(round(diff, 2))}: {old['rate']:.2f}% → {it['rate']:.2f}%\n"
                    f"{up if diff > 0 else down} · 다음 결정 {_md(it['next'])}")
    return msgs
