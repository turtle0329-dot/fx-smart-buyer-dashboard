"""미국·한국·일본 기준금리 (네이버 증권 '기준금리', 키 불필요).

- 채팅 '금리': 지금 기준금리 · 마지막 결정(인상/인하/동결) · 다음 발표일
- 알림: 새 결정이 나오면 (인상·인하·동결 모두) + 1시간 뒤 환율 반응
공식 API가 아니라 가끔 실패할 수 있음 → 실패한 나라만 빠짐.
"""
from __future__ import annotations

import datetime as dt

import requests

URL = "https://m.stock.naver.com/front-api/marketIndex/productDetail"
HEADERS = {"User-Agent": "Mozilla/5.0 (fx-dashboard)"}
KST = dt.timezone(dt.timedelta(hours=9))
FOLLOW_SEC = 3600   # 발표 후 반응을 볼 시간
FLAT_PCT = 0.3      # 이보다 작게 움직이면 '거의 그대로'
CURS = {"USA": ["USD"], "KOR": ["USD", "JPY"], "JPN": ["JPY"]}  # 나라별로 볼 환율
CAL_BANK = {"USA": "FOMC", "KOR": "BOK", "JPN": "BOJ"}  # 일정 파일(cb_calendar.yaml)의 이름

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
    lines.append("새 결정이 나오면 (동결 포함) 바로 알려드려요.")
    return "\n".join(lines)


def change_alert(seen: dict, snap: dict[str, dict], decided: list | None = None) -> list[str]:
    """새 결정(발표일이 바뀜)이 나오면 알림 문구 — 인상·인하·동결 모두. seen(state)에 마지막 값을 기억한다.
    처음 보는 나라는 기억만 하고 알리지 않음 (설치 직후 옛 결정으로 알림이 가지 않게)."""
    msgs = []
    for code, it in snap.items():
        old = seen.get(code)
        seen[code] = {"rate": it["rate"], "at": it["at"]}
        if not old or str(old.get("at", ""))[:10] == it["at"][:10]:  # 같은 날 자료 수정은 새 결정 아님
            continue
        diff = round(it["rate"] - old.get("rate", it["rate"]), 2)
        name, up, down = BANKS[code]
        if decided is not None:
            decided.append((code, _word(diff)))
        if diff:
            msgs.append(f"🏦 {name} 기준금리 {_word(diff)}: {old['rate']:.2f}% → {it['rate']:.2f}%\n"
                        f"{up if diff > 0 else down} · 다음 결정 {_md(it['next'])}")
        else:
            msgs.append(f"🏦 {name} 기준금리 동결: {it['rate']:.2f}% 유지\n"
                        f"시장 예상대로면 환율 영향은 작아요 · 다음 결정 {_md(it['next'])}")
    return msgs


# ---------- 발표 후 환율 반응 ----------

def follow_due(ts: float) -> float:
    """반응을 볼 시각: 발표 감지 1시간 뒤. 원화 환율이 멈춘 새벽(02~10시)이면 그날 10시 (FOMC는 새벽 발표)."""
    t = dt.datetime.fromtimestamp(ts + FOLLOW_SEC, KST)
    if 2 <= t.hour < 10:
        t = t.replace(hour=10, minute=0, second=0, microsecond=0)
    return t.timestamp()


def _cur_line(cur: str, a: float, b: float) -> str:
    pct = (b / a - 1) * 100
    if cur == "JPY":
        name, va, vb = "100엔", f"{a * 100:,.2f}", f"{b * 100:,.2f}"
    else:
        name, va, vb = "1달러", f"{a:,.1f}", f"{b:,.1f}"
    verdict = ("싸짐 · 환전 유리" if pct <= -FLAT_PCT else
               "비싸짐 · 급하지 않으면 기다리기" if pct >= FLAT_PCT else "거의 그대로")
    return f"{name} {va} → {vb}원 ({pct:+.2f}%) {verdict}"


def reaction_text(code: str, word: str, base: dict, now: dict,
                  uj_base: float | None = None, uj_now: float | None = None) -> str | None:
    """발표 때 환율(base) → 지금(now) 비교 문구. 비교할 값이 없으면 None."""
    lines = [_cur_line(c, base[c], now[c]) for c in CURS.get(code, []) if base.get(c) and now.get(c)]
    if not lines:
        return None
    if code != "KOR" and uj_base and uj_now:
        lines.append(f"엔/달러 {uj_base:,.2f} → {uj_now:,.2f} ({(uj_now / uj_base - 1) * 100:+.2f}%)")
    return f"⏱ {BANKS[code][0]} 금리 {word} 뒤 환율 반응\n" + "\n".join(lines)
