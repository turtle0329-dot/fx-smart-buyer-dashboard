"""상시 서버용 실시간 환율 서비스 (오라클/AWS 등 리눅스 VM).

- 15초마다 하나은행 고시 매매기준율을 확인해 오늘 기록(fx.json)을 갱신
- 오늘 최저가를 새로 찍으면 텔레그램 + 앱 알림(웹 푸시, fxbuyer/webpush.py) 발송
- 앱 채팅: /plan/say(메시지), /plan/capture(캡처), /plan/act(알림 버튼), /plan/backup(백업 zip)
- HTTP (기본 127.0.0.1:8787, 앞단 Caddy가 HTTPS 처리)
    GET /fx.json  : 웹페이지용 오늘 전체 기록 (GitHub Pages의 data/fx.json과 같은 형식)
    GET /rates    : 최신 고시만 (Cloudflare Worker와 같은 형식)
    GET /health   : 상태 확인
    GET /         : 웹페이지 (docs/ 폴더를 그대로 제공 → 서버 주소만으로 접속 가능)
    GET /plan     : 내 환전 계획·기록 (FX_PASSWORD 비밀번호, 아이디는 아무거나)
- 환전 계획 (FX_CONFIG 예산 설정 + 과거 환율 + 뉴스): 30분마다 계산
    오늘 최저가 신호 → 텔레그램 '지금 OO원 환전' + [✅ 환전했어요] 버튼(누르면 기록)
    평일 09:30 계획 요약, 금요일 14:00 이번 주 남은 금액 알림
- 생활 기능 (fxbuyer/extras.py): 목표 환율 알림(/alert), 환율 계산기('3500엔'),
    월간 절약 리포트(매달 1일, /report), 급변 알림(전일 대비 1%↑, 뉴스 요약), 남은 엔화 처리(/leftover)

실행:  python -m server.live_server   (저장소 루트에서)
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import json
import mimetypes
import os
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from fxbuyer.plain import plain
from fxbuyer import autorecord, config, extras, freeview, gemini, intraday, ledger, livemarket, naver, planner, policyrate, telegram, vision, webpush
from server import plan_page

POLL_SEC = int(os.environ.get("FX_POLL_SEC", "15"))
IDLE_POLL_SEC = 60  # 환율이 거의 안 움직이는 시간(평일 02~08시·주말)엔 1분마다만 확인 (서버·네이버 부담 줄이기)
DAILY_REFRESH_SEC = 3600
CURRENCIES = ["USD", "JPY"]
HOST = os.environ.get("FX_HOST", "127.0.0.1")
PORT = int(os.environ.get("FX_PORT", "8787"))
ALLOWED_ORIGINS = os.environ.get(
    "FX_ALLOWED_ORIGINS", "https://turtle0329-dot.github.io"
).split(",")

DOCS = Path(__file__).resolve().parent.parent / "docs"
mimetypes.add_type("application/manifest+json", ".webmanifest")
SESSION_DAYS = 90   # 앱(홈 화면)에서 로그인 유지 기간

# 서버에서는 저장소의 docs/data 대신 별도 파일에 기록
intraday.OUT = Path(os.environ.get("FX_DATA", "/var/lib/fx-live/fx.json"))

PLAN_EVERY_SEC = 1800
PASSWORD = os.environ.get("FX_PASSWORD", "")
KST = dt.timezone(dt.timedelta(hours=9))

_lock = threading.Lock()
_state = {"fx": b"{}", "rates": b"{}", "ok": False, "last_error": None, "last_poll": 0,
          "daily": {}, "quotes": {}, "prev": {}, "plan": None, "plan_error": None,
          "macro": None, "macro_json": b'{"items":{}}', "policy": {}, "policy_ts": 0.0}
MACRO_SEC = 120   # 실시간 해외 지표 (엔/달러 등) 확인 주기
POLICY_SEC = 600  # 미·한·일 기준금리 확인 주기 (바뀌면 알림)
_fails: dict[str, list[float]] = {}   # IP별 비밀번호 실패 시각 (무차별 대입 방지)
MAX_FAILS, LOCK_SEC = 8, 900
_plan_lock = threading.Lock()   # 계획 계산·기록 저장은 한 번에 하나씩
_plan_wake = threading.Event()


# ── 알림 출력: 텔레그램 + 앱(웹 푸시) ──────────────────────
# out(text, button=None, link=None): button = (이름, 동작 data), link = (이름, https 주소)
def _tg(text: str, button: tuple[str, str] | None = None, link: tuple[str, str] | None = None) -> None:
    """텔레그램으로만 (텔레그램에서 온 명령의 답)."""
    if button:
        telegram.send_button(text, button[0], button[1], link)
    elif link:
        telegram.send_link(text, link[0], link[1])
    else:
        telegram.send(text)


def _push(text: str, button: tuple[str, str] | None = None, link: tuple[str, str] | None = None) -> None:
    url = "/plan"
    if button:  # 알림을 누르면(아이폰은 버튼이 없음) 앱에서 '기록할까요?' 확인
        url = "/plan?act=" + urllib.parse.quote(button[1]) + (
            "&toss=" + urllib.parse.quote(link[1]) if link else "") + "#plan"
    webpush.send(webpush.message(text, action=button, url=url))


def alerts_on() -> bool:
    return telegram.enabled() or webpush.has_subs()


def notify(text: str, button: tuple[str, str] | None = None, link: tuple[str, str] | None = None) -> None:
    """서버가 먼저 보내는 알림: 텔레그램과 앱 알림 둘 다 (하나가 실패해도 다른 하나는 감)."""
    try:
        _tg(text, button, link)
    except Exception as e:  # noqa: BLE001
        print(f"[notify] 텔레그램 실패: {e}", flush=True)
    if webpush.has_subs():
        threading.Thread(target=_push, args=(text, button, link), daemon=True).start()


class Collect:
    """앱에서 보낸 요청의 답을 모아 화면에 돌려줌."""
    def __init__(self):
        self.items: list[dict] = []

    def __call__(self, text, button=None, link=None):
        it = {"text": plain(text)}
        if button:
            it["button"] = {"label": plain(button[0]), "data": button[1]}
        if link:
            it["link"] = {"label": plain(link[0]), "url": link[1]}
        self.items.append(it)


def _cfg():
    try:
        cfg = config.load()
        return cfg if cfg.goals and any(g.monthly_krw or g.target_krw or g.target_foreign for g in cfg.goals) else None
    except Exception as e:  # noqa: BLE001
        print(f"[plan] 설정 읽기 실패: {e}", flush=True)
        return None


_refresh_lock = threading.Lock()   # 계획 계산은 한 번에 하나 (다른 요청은 기다리지 않고 직전 결과 사용)
CACHE_KEYS = ("start_date", "news_cache", "world_cache", "briefing")


def refresh_plan() -> dict | None:
    """과거 환율·최신 고시·뉴스·구매 기록으로 계획을 다시 계산.

    뉴스·지표·Gemini처럼 오래 걸릴 수 있는 일은 잠금 밖에서 하고, 결과를 저장할 때만 잠깐 잠근다.
    이미 다른 곳에서 계산 중이면 기다리지 않고 직전 계획을 돌려준다 (앱·기록·알림이 멈추지 않게)."""
    cfg = _cfg()
    with _lock:
        daily, quotes = dict(_state["daily"]), dict(_state["quotes"])
    if not cfg or not quotes:
        return None
    if not _refresh_lock.acquire(blocking=False):
        with _lock:
            return _state["plan"]
    try:
        with _plan_lock:
            st = ledger.load_state()
        closes = {c: [v for _, v in rows] for c, rows in daily.items()}
        current = {c: q[0] for c, q in quotes.items()}
        try:
            plan = planner.build(cfg, st, closes, current)
        except Exception as e:  # noqa: BLE001
            with _lock:
                _state["plan_error"] = str(e)
            print(f"[plan] 계산 실패: {e}", flush=True)
            return None

        def merge(fresh):  # 계산하는 동안 바뀐 다른 값(알림·기록 표시 등)은 지키고 캐시만 반영
            for k in CACHE_KEYS:
                if k in st:
                    fresh[k] = st[k]
        _mutate_state(merge)
    finally:
        _refresh_lock.release()
    with _lock:
        _state.update(plan=plan, plan_error=None)
    return plan


def _mutate_state(fn):
    """state.json을 잠금 안에서 읽고 fn(state)로 고친 뒤 저장. fn의 반환값을 돌려준다."""
    with _plan_lock:
        st = ledger.load_state()
        out = fn(st)
        ledger.save_state(st)
    return out


def _current() -> dict[str, float]:
    with _lock:
        return {c: q[0] for c, q in _state["quotes"].items()}


def _avg_rates() -> dict[str, float | None]:
    """통화별 내 평균 매입 환율 (전체 기록 기준)."""
    out: dict[str, float | None] = {}
    ps = ledger.load_purchases()
    for cur in CURRENCIES:
        mine = [p for p in ps if p.currency == cur]
        f = sum(p.foreign_amount for p in mine)
        out[cur] = sum(p.krw for p in mine) / f if f else None
    return out


def _move_alert(cur: str, price: float, prev: float) -> None:
    """급변 알림: 뉴스를 새로 분석해서 이유와 함께 보냄 (별도 스레드)."""
    try:
        def force_news(st):  # 뉴스·지표를 새로 받아 판단
            st.setdefault("news_cache", {})["ts"] = 0
            st.setdefault("world_cache", {})["ts"] = 0
            st.setdefault("briefing", {})["ts"] = 0
        _mutate_state(force_news)
        plan = refresh_plan()
        outlook = (plan or {}).get("outlooks", {}).get(cur)
        notify(extras.move_text(cur, price, prev, outlook))
    except Exception as e:  # noqa: BLE001
        print(f"[move] 실패: {e}", flush=True)


def check_live(data: dict, quotes: dict) -> None:
    """매 수집마다: 목표 환율 도달 + 급변 감지."""
    if not alerts_on() or not quotes:
        return
    current = {c: q[0] for c, q in quotes.items()}
    cfg = _cfg()
    pct = cfg.move_alert_pct if cfg else 1.0
    today = dt.datetime.now(KST).date().isoformat()
    moves = []

    hold = extras.holdings(ledger.load_purchases(), ledger.load_sales())

    def work(st):
        fired, st["alerts"] = extras.check_alerts(st.get("alerts", []), current)
        pseen = st.setdefault("profit_seen", {})
        ppct = st.get("profit_pct", extras.PROFIT_PCT)
        for cur, (price, ts) in quotes.items():
            if dt.datetime.fromtimestamp(ts, KST).date().isoformat() == today and cur in hold:
                m = extras.profit_alert(pseen, cur, price, *hold[cur], ppct)
                if m:
                    fired.append(m)
        seen = st.setdefault("move_seen", {})
        for cur, (price, ts) in quotes.items():
            prev = data.get("currencies", {}).get(cur, {}).get("prev_close")
            if dt.datetime.fromtimestamp(ts, KST).date().isoformat() != today:
                continue  # 주말·휴일: 오늘 고시 없음
            if extras.should_alert_move(seen, today, cur, extras.move_level(price, prev, pct)):
                moves.append((cur, price, prev))
        return fired

    for msg in _mutate_state(work):
        notify(msg)
    for args in moves:
        threading.Thread(target=_move_alert, args=args, daemon=True).start()


def daily_extras(plan: dict, now: dt.datetime) -> None:
    """plan_loop에서: 매달 1일 리포트, 여행 후 남은 엔화 질문, 되팔기 좋은 때 알림."""
    today = now.date()
    with _lock:
        daily = dict(_state["daily"])
    msgs = []

    def work(st):
        month = extras.prev_month(today)
        if today.day == 1 and now.hour >= 9 and st.get("last_monthly") != month:
            msgs.append(extras.monthly_report(ledger.load_purchases(), daily, month))
            st["last_monthly"] = month
        asked = st.setdefault("leftover_asked", [])
        for g in plan["goals"]:
            if g["type"] != "travel" or not g["deadline"] or g["goal"] in asked or not g["bought_foreign"]:
                continue
            dl = dt.date.fromisoformat(g["deadline"])
            if dl < today <= dl + dt.timedelta(days=5) and now.hour >= 10:
                msgs.append(f"✈️ [{g['goal']}] 여행 잘 다녀오셨나요?\n"
                            "남은 엔화가 있으면 /leftover 30000 처럼 보내주세요. 보관/되팔기를 알려드릴게요.")
                asked.append(g["goal"])
        # 금리 결정 전날 18시: 내일 발표 예고 (이벤트마다 한 번)
        done = st.setdefault("event_alerted", [])
        for e in (plan.get("world") or {}).get("events", []):
            key = f"{e['bank']}:{e['date']}"
            if e["days"] == 1 and now.hour >= 18 and key not in done:
                curs = "·".join({"USD": "달러", "JPY": "엔화"}[c] for c in e["currencies"])
                msgs.append(f"📅 내일({e['date']}) {e['name']} 발표 예정 {('— ' + e['note']) if e['note'] else ''}\n"
                            f"발표 전후로 {curs} 환율이 크게 움직일 수 있어요.\n"
                            "→ 오늘·내일은 한 번에 몰아서 사지 말고 나눠서 환전하세요.")
                done.append(key)
        del done[:-30]
        t = plan["techs"].get("JPY")
        rate = next((g["rate"] for g in plan["goals"] if g["currency"] == "JPY"), None)
        if t and rate:
            week = f"{now.isocalendar()[0]}-W{now.isocalendar()[1]}"
            m = extras.leftover_sell_signal(st.get("leftover"), rate, t["percentile"], week)
            if m:
                msgs.append(m)

    _mutate_state(work)
    for m in msgs:
        notify(m)


BACKUP_DIR = ledger.DATA / "backups"  # 서버 자동 백업 (매일 1개, 30일 보관)


def _backup_files() -> list[Path]:
    cfg_path = Path(os.environ.get("FX_CONFIG", ledger.DATA / "config.yaml"))
    return [ledger.PURCHASES, ledger.SALES, ledger.STATE, cfg_path, ledger.DATA / "cb_calendar.yaml",
            ledger.DATA / "push_subs.json"]


def backup_zip() -> tuple[str, bytes, list[str]]:
    """개인 기록(환전 기록·상태·설정·금리 일정)을 zip으로."""
    with _plan_lock:  # 기록 중간에 묶이지 않게
        return extras.make_backup(_backup_files(), dt.datetime.now(KST))


def auto_backup() -> None:
    """하루 한 번 서버 안에 자동 저장 (직접 받을 필요 없음)."""
    try:
        with _plan_lock:
            p = extras.save_daily_backup(BACKUP_DIR, _backup_files(), dt.datetime.now(KST))
        if p:
            print(f"[backup] 자동 백업 저장: {p}", flush=True)
    except Exception as e:  # noqa: BLE001
        print(f"[backup] 자동 백업 실패: {e}", flush=True)


def send_backup(reason: str, out=_tg) -> None:
    """백업 zip을 텔레그램으로 보낸다. 앱에서 요청하면 내려받기 링크를 준다."""
    if out is not _tg and out is not notify:
        last = extras.latest_backup(BACKUP_DIR)
        out(f"🗂 서버가 매일 자동으로 저장해요 (최근 {last or '오늘 중'}, {extras.BACKUP_KEEP_DAYS}일 보관).\n"
            "직접 받을 필요는 없고, 서버를 옮길 때만 받으세요.", link=("백업 받기", "/plan/backup"))
        return
    name, data, names = backup_zip()
    if not names:
        out("백업할 기록 파일이 아직 없어요.")
        return
    telegram.send_document(name, data, f"🗂 {reason}\n담긴 파일: {', '.join(names)}\n\n{extras.RESTORE_HELP}")


def _leftover_cmd(text: str) -> str:
    parts = text.split()
    try:
        amount = float(parts[1].replace(",", "").replace("엔", ""))
    except (IndexError, ValueError):
        return extras.LEFTOVER_HELP
    return set_leftover(amount)


def set_leftover(amount: float) -> str:
    if amount <= 0:
        _mutate_state(lambda st: st.pop("leftover", None))
        return "남은 엔화 기록을 지웠습니다."
    _mutate_state(lambda st: st.__setitem__("leftover", {"amount": amount}))
    return leftover_advice(amount)


def leftover_advice(amount: float, fresh: bool = True) -> str:
    if fresh:
        plan = refresh_plan()
    else:  # 앱 화면을 그릴 때는 기다리지 않고 직전 계획 사용
        with _lock:
            plan = _state["plan"]
    rate = _current().get("JPY")
    if not rate:
        return "아직 환율을 받지 못했습니다. 잠시 후 다시 보내주세요."
    pct = (plan or {}).get("techs", {}).get("JPY", {}).get("percentile")
    if pct is None:
        with _lock:
            closes = [v for _, v in _state["daily"].get("JPY", [])]
        pct = sum(1 for v in closes if v < rate) / len(closes) if closes else 0.5
    today = dt.datetime.now(KST).date()
    next_trip = next((g["goal"] for g in (plan or {}).get("goals", [])
                      if g["currency"] == "JPY" and g["type"] == "travel" and g["deadline"]
                      and dt.date.fromisoformat(g["deadline"]) > today), None)
    return extras.leftover_advice(amount, rate, _avg_rates().get("JPY"), pct, next_trip)


def _report_cmd(text: str) -> str:
    parts = text.split()
    month = parts[1] if len(parts) > 1 else dt.datetime.now(KST).date().isoformat()[:7]
    try:
        dt.date.fromisoformat(month + "-01")
    except ValueError:
        return "형식: /report 또는 /report 2026-11"
    with _lock:
        daily = dict(_state["daily"])
    return extras.monthly_report(ledger.load_purchases(), daily, month)


def page_extras(month: str | None) -> dict:
    """/plan 페이지의 '생활 도구' 영역에 필요한 값."""
    with _lock:
        daily, prev = dict(_state["daily"]), dict(_state["prev"])
    st = ledger.load_state()
    ps = ledger.load_purchases()
    this_month = dt.datetime.now(KST).date().isoformat()[:7]
    months = sorted({p.date.isoformat()[:7] for p in ps} | {this_month}, reverse=True)
    month = month if month in months else this_month
    cfg = _cfg()
    lo = st.get("leftover")
    return {
        "current": _current(), "avg": _avg_rates(), "prev": prev,
        "alerts": st.get("alerts", []), "telegram": telegram.enabled(),
        "move_pct": cfg.move_alert_pct if cfg else 1.0,
        "month": month, "months": months, "report": extras.monthly_stats(ps, daily, month),
        "report_total": extras.total_savings(ps, daily),
        "leftover": lo, "leftover_advice": leftover_advice(lo["amount"], fresh=False) if lo and lo.get("amount") else None,
        "hook_url": hook_url(),
        "macro": _state.get("macro"),
    }


def hook_token() -> str:
    """자동 기록 주소의 비밀값 (비밀번호에서 만들어짐 → 비밀번호를 바꾸면 주소도 바뀜)."""
    if not PASSWORD:
        return ""
    return hmac.new(hashlib.sha256(b"fx-hook:" + PASSWORD.encode()).digest(), b"hook", hashlib.sha256).hexdigest()[:24]


def hook_url() -> str:
    base = os.environ.get("FX_PUBLIC_URL", "").rstrip("/")
    return f"{base}/hook/toss?t={hook_token()}" if base.startswith("https://") and PASSWORD else ""


SRC = {"알림": "토스 알림", "캡처": "토스 캡처", "입력": "보내주신 메시지"}
SRC_BY = {"알림": "토스 알림으로", "캡처": "토스 캡처로", "입력": "보내주신 메시지로"}


def handle_hook(text: str) -> str:
    """토스 알림 글자(MacroDroid) → 자동 기록."""
    text = " ".join((text or "").split())[:500]
    if not text or "테스트" in text or text in ("[notification_title] [notification]", "[notification]"):
        notify("✅ 자동 기록 연결 확인: 폰(MacroDroid) → 서버 전송이 잘 돼요.")
        return "test"
    return record_text(text, "알림", notify)


def record_text(text: str, source: str, out=_tg) -> str:
    """토스 문구(알림·캡처 글자·직접 입력) → 해석 → 기록 + 확인 메시지([되돌리기]). 상태 문자열을 돌려준다.
    out: 답을 보낼 곳 (텔레그램 / 앱 화면 / 둘 다)."""
    text = " ".join((text or "").split())[:800]
    r = autorecord.parse(text)
    if r["kind"] == "ignore":
        if source != "알림":
            out(f"{SRC[source]}에서 환전 내용을 찾지 못했어요. 토스의 '○○ JPY 샀어요' 화면이 맞는지 확인해 주세요.")
        return "ignored"
    if r["kind"] == "sell" or (r["kind"] == "partial" and r.get("sell")):
        return record_sale(r, source, out)
    if r["kind"] == "partial":
        rate = _current().get(r["currency"])
        if rate:
            r.update(kind="buy", krw=round(r["foreign"] * rate), rate=rate, estimated=True)
    if r["kind"] != "buy":
        out(f"{SRC[source]}에서 금액을 못 읽었어요.\n「{text[:200]}」\n"
                      "직접 기록: '30000엔 샀어' 처럼 보내주세요 (이 문구를 Claude에게 보내주시면 읽게 고칠게요)")
        return "unknown"
    cfg = _cfg()
    if not cfg:
        return "no-config"
    today = dt.datetime.now(KST).date()
    key = hashlib.sha256(text.encode()).hexdigest()[:16]

    cur, foreign, clk = r["currency"], r["foreign"], r.get("clock")
    day = today.isoformat()
    # 오늘 같은 통화·금액 기록이 실제로 있는지 (없으면 '처리함' 표시가 남아 있어도 중복이 아님)
    same_today = [p for p in ledger.load_purchases()
                  if p.date == today and p.currency == cur and abs(p.foreign_amount - foreign) <= foreign * 0.005]
    on_ledger = len(same_today)

    def seen(st):
        """중복 판단: ① 완전히 같은 내용이 30분 안에 다시 옴  ② 캡처 시각까지 같은 같은 금액 기록.
        시각이 다르면(같은 금액이라도) 새 환전으로 본다."""
        now = time.time()
        lst = [x for x in st.get("hook_seen", []) if now - x[1] < 1800]
        recent = [x for x in st.get("recent_auto", []) if x.get("day") == day]
        dup = on_ledger > 0 and (any(x[0] == key for x in lst) or (clk is not None and any(
            x["cur"] == cur and abs(x["foreign"] - foreign) < 1e-6 and x.get("clock") == clk for x in recent)))
        if not dup:
            st["hook_seen"] = (lst + [[key, now]])[-50:]
            st["recent_auto"] = (recent + [{"day": day, "cur": cur, "foreign": foreign, "clock": clk}])[-50:]
        return dup, len([x for x in recent if x["cur"] == cur and abs(x["foreign"] - foreign) < 1e-6])

    dup, same_auto = _mutate_state(seen)
    if dup:
        if source != "알림":
            out(f"같은 캡처(같은 시각{' ' + clk if clk else ''})로 이미 기록했어요.")
        return "duplicate"
    # 같은 금액·거의 같은 환율(±0.05%)인 기록이 자동 기록 말고 또 있으면 버튼·직접 기록과 겹쳤을 수 있음 → 기록은 하고 알림
    # (환율이 다르면 다른 시각의 다른 환전이 분명하므로 알리지 않음. 환율을 모르는 경우는 금액만으로 판단)
    near = [p for p in same_today if r.get("estimated") or abs(p.rate - r["rate"]) <= r["rate"] * 0.0005]
    warn = len(near) > same_auto
    with _plan_lock:
        msg = planner.record(cfg, cur, foreign, r["rate"], krw=None if r.get("estimated") else r.get("krw"))
    note = "\n(환율 정보가 없어서 지금 고시 환율로 계산했어요)" if r.get("estimated") else ""
    if clk and source == "캡처":
        note += f"\n캡처 시각 {clk}"
    if warn:
        note += f"\n⚠️ 오늘 같은 금액({foreign:,g} {cur}) 기록이 이미 있어요. 중복이면 [되돌리기]를 누르세요."
    _plan_wake.set()
    try:  # 기록은 끝났으니 알림 실패는 기록 결과에 영향 없음
        out(f"🤖 {SRC_BY[source]} 환전을 기록했어요\n{msg}{note}",
            ("되돌리기", f"undo:{cur}:{foreign:g}:{r['rate']:.6f}:{today.isoformat()}"))
    except Exception as e:  # noqa: BLE001
        print(f"[record] 확인 메시지 실패: {e}", flush=True)
    return "recorded"


def record_sale(r: dict, source: str, out=_tg) -> str:
    """외화를 원화로 판 기록. 환전 계획(원금)은 그대로 두고, 가진 외화·수익 계산에만 반영."""
    cur, foreign = r["currency"], r["foreign"]
    rate, krw, est = r.get("rate"), r.get("krw"), False
    if not rate:
        rate = _current().get(cur)
        if not rate:
            out("지금 환율을 아직 못 받았어요. '30000엔 팔았어 276000원'처럼 받은 원화도 같이 보내주세요.")
            return "no-rate"
        krw, est = round(foreign * rate), True
    rate = planner.normalize_rate(cur, rate)
    today = dt.datetime.now(KST).date()
    ps = ledger.load_purchases()
    with _plan_lock:
        have = extras.holdings(ps, ledger.load_sales()).get(cur, (0.0, 0.0))[0]
        ledger.add_sale(ledger.Sale(today, cur, foreign, rate, krw))
        left = extras.holdings(ps, ledger.load_sales()).get(cur, (0.0, 0.0))[0]
    mine = [p for p in ps if p.currency == cur]
    f = sum(p.foreign_amount for p in mine)
    gain = krw - foreign * (sum(p.krw for p in mine) / f) if f else None

    def fix_leftover(st):  # 여행 후 남은 엔화를 적어뒀으면 판 만큼 줄임
        lo = st.get("leftover")
        if cur == "JPY" and lo and lo.get("amount", 0) > 0:
            lo["amount"] = max(0, lo["amount"] - foreign)
    _mutate_state(fix_leftover)
    _plan_wake.set()
    note = "\n(받은 원화 정보가 없어서 지금 고시 환율로 계산했어요)" if est else ""
    if foreign > have + 1e-6:
        note += f"\n⚠️ 기록상 가진 {extras.CUR_NAME[cur]}({extras._amt(cur, have)})보다 많이 팔았어요. 틀렸으면 [되돌리기]를 누르세요."
    try:
        out(f"💸 {SRC_BY[source]} 판매를 기록했어요\n{extras.sale_text(cur, foreign, krw, rate, gain, left)}{note}",
            ("되돌리기", f"unsell:{cur}:{foreign:g}:{rate:.6f}:{today.isoformat()}"))
    except Exception as e:  # noqa: BLE001
        print(f"[sale] 확인 메시지 실패: {e}", flush=True)
    return "sold"


def handle_photo(file_id: str, caption: str = "") -> str:
    """텔레그램으로 받은 토스 완료 화면 캡처 → 기록."""
    try:
        data, mime = telegram.download_file(file_id)
    except Exception as e:  # noqa: BLE001
        _tg(f"캡처를 받지 못했어요 ({type(e).__name__}). 다시 보내주세요.")
        return "error"
    return read_capture(data, mime, caption, _tg)


def read_capture(data: bytes, mime: str, caption: str = "", out=_tg) -> str:
    """토스 완료 화면 캡처(텔레그램·앱 업로드) → Gemini로 글자 읽기 → 기록."""
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        out("캡처를 읽으려면 Gemini 키(GEMINI_API_KEY)가 필요해요. 대신 '30000엔 샀어'처럼 보내주세요.")
        return "no-key"
    try:
        cfg = _cfg()
        text = vision.read_text(data, mime, key, cfg.briefing_model if cfg else None)
    except Exception as e:  # noqa: BLE001
        print(f"[photo] 읽기 실패: {e}", flush=True)
        why = str(e)[:160] if isinstance(e, gemini.GeminiError) else type(e).__name__
        out(f"캡처를 읽지 못했어요.\n원인: {why}\n잠시 후 다시 보내거나 '30000엔 샀어'처럼 보내주세요.")
        return "error"
    return record_text(f"{caption} {text}", "캡처", out)


BOUGHT_WORDS = ("샀", "환전했", "환전 했", "구매했", "바꿨")


def _undo(data: str) -> str:
    try:
        kind, cur, foreign, rate, day = data.split(":")
        remove = ledger.remove_sale if kind == "unsell" else ledger.remove_purchase
        with _plan_lock:
            ok = remove(dt.date.fromisoformat(day), cur, float(foreign), float(rate))
    except Exception as e:  # noqa: BLE001
        return f"되돌리기 실패: {e}"
    _plan_wake.set()
    return ("판매 기록을 지웠어요" if kind == "unsell" else "자동 기록을 지웠어요") if ok else "지울 기록을 찾지 못했어요 (이미 지웠을 수 있어요)"


def _toss_link(cur: str, data: str) -> tuple[str, str] | None:
    """텔레그램 '토스 열기' 버튼 (https 주소가 있어야 함: FX_PUBLIC_URL)."""
    base = os.environ.get("FX_PUBLIC_URL", "").rstrip("/")
    if not base.startswith("https://"):
        return None
    try:
        _, _, foreign, price = data.split(":")
        krw = round(float(foreign) * float(price))
    except ValueError:
        return None
    q = urllib.parse.urlencode({"cur": cur, "f": foreign, "krw": krw})
    return "토스 열기", f"{base}/go/toss?{q}"


def _send_prompts(cur: str, price: float, reason: str) -> int:
    plan = refresh_plan()
    if not plan:
        return 0
    n = 0
    for text, data in planner.buy_prompts(plan, cur, price, reason):
        notify(text, ("✅ 환전했어요 (기록)", data), _toss_link(cur, data))
        n += 1
    return n


def plan_loop() -> None:
    """30분마다 계획 갱신 + 아침 요약 + 금요일 남은 금액 알림."""
    while True:
        _plan_wake.wait(PLAN_EVERY_SEC)
        _plan_wake.clear()
        auto_backup()
        try:
            plan = refresh_plan()
            if not plan or not alerts_on():
                continue
            now = dt.datetime.now(KST)
            st = ledger.load_state()
            today = now.date().isoformat()
            if now.weekday() < 5 and (now.hour, now.minute) >= (9, 30) and st.get("last_morning") != today:
                notify(planner.report_text(plan))
                st["last_morning"] = today
            week = f"{now.isocalendar()[0]}-W{now.isocalendar()[1]}"
            if now.weekday() == 4 and now.hour >= 14 and st.get("last_friday") != week:
                with _lock:
                    quotes = dict(_state["quotes"])
                for cur, (price, _ts) in quotes.items():
                    _send_prompts(cur, price, f"{cur} 이번 주 남은 환전 금액 (금요일 알림)")
                st["last_friday"] = week
            backup = now.weekday() == 6 and now.hour >= 21 and st.get("last_backup") != week
            if backup:
                st["last_backup"] = week
            with _plan_lock:
                fresh = ledger.load_state()
                fresh.update({k: st[k] for k in ("last_morning", "last_friday", "last_backup") if k in st})
                ledger.save_state(fresh)
            if backup:
                send_backup("주간 자동 백업 (매주 일요일 21시)")
            daily_extras(plan, now)
        except Exception as e:  # noqa: BLE001
            print(f"[plan] 루프 오류: {e}", flush=True)


def _handle_button(data: str) -> str:
    try:
        _, idx, foreign, price = data.split(":")
        cfg = _cfg()
        g = cfg.goals[int(idx)]
        with _plan_lock:
            msg = planner.record(cfg, g.name, float(foreign), float(price))
    except Exception as e:  # noqa: BLE001
        return f"기록 실패: {e}"
    _plan_wake.set()
    return msg


def do_action(data: str) -> str:
    """알림·답장의 버튼 동작 (텔레그램 버튼, 앱 알림 버튼, 앱 화면 버튼 공통)."""
    if data.startswith(("undo:", "unsell:")):
        return _undo(data)
    if data.startswith("buy:"):
        return _handle_button(data)
    return "알 수 없는 동작이에요."


def action_desc(data: str) -> str:
    """앱에서 '기록할까요?' 확인 문구."""
    try:
        parts = data.split(":")
        if parts[0] == "buy":
            g = _cfg().goals[int(parts[1])]
            return f"{g.name}: {float(parts[2]):,g} {g.currency} (환율 {float(parts[3]):,.2f}) 환전을 기록할까요?"
        if parts[0] in ("undo", "unsell"):
            what = "판매" if parts[0] == "unsell" else "환전"
            return f"{parts[4]} {float(parts[2]):,g} {parts[1]} {what} 기록을 되돌릴까요?"
    except Exception:  # noqa: BLE001
        pass
    return ""


def _alert_cmd(st: dict, text: str) -> str:
    reply, st["alerts"] = extras.handle_alert_cmd(text, st.get("alerts", []), _current())
    return reply


def handle_text(raw: str, out=_tg, brief: bool = False) -> None:
    """명령·기록·계산 메시지 처리 (텔레그램 채팅과 앱 채팅 공통). brief: 앱 채팅용 짧은 답."""
    text = extras.normalize_command(raw or "")
    cmd = text.split()[0].split("@")[0].lower() if text.split() else ""
    if cmd in ("/start", "/help"):
        out(planner.HELP)
    elif cmd in ("/plan", "/status"):
        plan = refresh_plan()
        out(planner.report_text(plan) if plan else "예산 설정(config.yaml)이 없거나 아직 환율을 못 받았습니다.")
    elif cmd == "/bought":
        cfg = _cfg()
        if not cfg:
            out("예산 설정(config.yaml)이 없습니다.")
            return
        with _plan_lock:
            reply = planner.parse_bought(cfg, text)
        out(reply)
        _plan_wake.set()
    elif cmd in ("/alert", "/alerts"):
        reply = _mutate_state(lambda st: _alert_cmd(st, text))
        out(reply)
    elif cmd == "/news":
        if brief:  # 앱: 기다리지 않게 직전 계획으로 3줄
            with _lock:
                plan = _state["plan"]
            plan = plan or refresh_plan()
            if plan and plan.get("world"):
                out(planner.news_brief(plan), link=("자세히 보기", "/plan#world"))
            else:
                out("아직 정세 정보를 모으는 중이에요. 잠시 후 다시 눌러 주세요.")
            return
        plan = refresh_plan()
        out(planner.news_text(plan) if plan else "예산 설정이 없거나 아직 환율을 못 받았습니다.")
    elif cmd == "/toss":
        base = os.environ.get("FX_PUBLIC_URL", "").rstrip("/")
        if base.startswith("https://"):
            out("토스에서 환전하세요. 끝나면 '30000엔 샀어'처럼 보내거나 캡처를 올리면 기록돼요.",
                link=("토스 열기", base + "/go/toss"))
        else:
            out("서버 주소(FX_PUBLIC_URL)가 없어요. update.sh를 한 번 실행해 주세요.")
    elif cmd == "/pushtest":
        if not webpush.has_subs():
            out("알림 받는 기기가 없어요. 알림 탭에서 '이 기기에서 알림 받기'를 먼저 눌러주세요.")
        else:
            out("30초 뒤에 테스트 알림을 보낼게요. 지금 화면을 끄거나 다른 앱으로 가서 기다려 보세요.")
            threading.Timer(30, lambda: webpush.send(webpush.message(
                "알림 테스트 (30초 뒤)\n화면을 안 보고 있어도 잘 와요.", tag="pushtest"))).start()
    elif cmd == "/rate":
        out(policyrate.rate_text(policy_rates()))
    elif cmd == "/schedule":
        cfg = _cfg()
        out(planner.schedule_text(freeview.load_calendar(), dt.datetime.now(KST).date(), cfg.goals if cfg else None),
            link=("정세 탭에서 보기", "/plan#world") if brief else None)
    elif cmd == "/report":
        out(_report_cmd(text))
    elif cmd == "/leftover":
        out(_leftover_cmd(text))
    elif cmd == "/profit":
        def prof(st, text=text):
            return extras.handle_profit_cmd(text, st), st.get("profit_pct", extras.PROFIT_PCT)
        reply, ppct = _mutate_state(prof)
        ps, ss = ledger.load_purchases(), ledger.load_sales()
        out(reply or extras.profit_text(extras.holdings(ps, ss), _current(), ppct, extras.realized(ps, ss)))
    elif cmd == "/backup":
        send_backup("요청하신 백업", out)
    elif not text.startswith("/") and any(w in text for w in autorecord.SELL_WORDS):
        record_text(text, "입력", out)  # '30000엔 팔았어', '100달러 팔았어 139000원'
    elif not text.startswith("/") and any(w in text for w in BOUGHT_WORDS):
        record_text(text, "입력", out)  # '30000엔 샀어', '100달러 샀어요 139500원'
    elif not text.startswith("/"):
        amt = extras.parse_amount(text)
        out(extras.calc_text(*amt, _current(), _avg_rates()) if amt else
            "금액을 '3500엔', '$25', '5만원' 처럼 보내면 환산해 드려요.\n"
            "명령: 뉴스 · 금리 · 계획 · 리포트 · 알림 · 수익 · 도움말 (앞에 / 없이 보내도 돼요)\n"
            "기록: '30000엔 샀어' · '30000엔 팔았어'")


def telegram_loop() -> None:
    """텔레그램 명령·버튼 처리 (롱폴링)."""
    offset = None
    try:  # 입력창 / 메뉴에 명령 목록 표시
        telegram.set_commands(extras.BOT_COMMANDS)
    except Exception as e:  # noqa: BLE001
        print(f"[telegram] 메뉴 설정 실패: {e}", flush=True)
    while telegram.enabled():
        try:
            events, offset = telegram.poll_updates(offset)
        except Exception as e:  # noqa: BLE001
            print(f"[telegram] 수신 실패: {e}", flush=True)
            time.sleep(10)
            continue
        for ev in events:
            try:
                if ev["kind"] == "button":
                    telegram.answer_button(ev["id"], ev["message_id"], ev["text"], do_action(ev["data"]))
                    continue
                if ev["kind"] == "photo":  # 읽는 데 시간이 걸리니 따로 처리 (다른 명령이 막히지 않게)
                    telegram.send("캡처를 읽는 중이에요… (보통 10~30초)")
                    threading.Thread(target=handle_photo, args=(ev["file_id"], ev.get("caption", "")),
                                     daemon=True).start()
                    continue
                handle_text(ev.get("text", ""), _tg)
            except Exception as e:  # noqa: BLE001
                print(f"[telegram] 처리 실패: {e}", flush=True)


def _rates_payload(data: dict, quotes: dict) -> dict:
    return {
        "updated": int(time.time()),
        "rates": {
            c: {"price": q[0], "ts": int(q[1]),
                "prevClose": data.get("currencies", {}).get(c, {}).get("prev_close"),
                "status": None}
            for c, q in quotes.items()
        },
    }


def macro_loop() -> None:
    """2분마다 엔/달러·닛케이·달러인덱스·미 10년 금리 + 엔/달러 1시간 급변 알림."""
    while True:
        try:
            snap = livemarket.snapshot()
            with _lock:
                _state.update(macro=snap, macro_json=json.dumps(snap, ensure_ascii=False).encode())
            if alerts_on():
                msg = _mutate_state(lambda st: livemarket.move_alert(
                    st.setdefault("macro_seen", {}), snap["items"].get("USDJPY"), time.time()))
                if msg:
                    notify(msg)
        except Exception as e:  # noqa: BLE001
            print(f"[macro] 실패: {e}", flush=True)
        check_policy()
        check_policy_follow()
        time.sleep(MACRO_SEC * 5 if fx_weekend() else MACRO_SEC)  # 주말엔 10분마다


def policy_rates(max_age: float = POLICY_SEC) -> dict:
    """미·한·일 기준금리 (max_age초 안에 받은 값은 다시 받지 않음)."""
    with _lock:
        if _state["policy"] and time.time() - _state["policy_ts"] < max_age:
            return _state["policy"]
    snap = policyrate.snapshot()
    if snap:
        with _lock:
            _state.update(policy=snap, policy_ts=time.time())
    return snap or _state["policy"]


def check_policy() -> None:
    """10분마다 기준금리 확인 → 새 결정에서 바뀌었으면 알림."""
    try:
        with _lock:
            fresh = time.time() - _state["policy_ts"] < POLICY_SEC
        if fresh:
            return
        snap = policy_rates()
        if not snap:
            return
        nexts = {policyrate.CAL_BANK[c]: it["next"].isoformat() for c, it in snap.items() if it.get("next")}
        if nexts:  # 네이버 다음 발표일 → 일정(금리 결정 전날 알림·'일정')에 반영
            (ledger.DATA / freeview.NEXT_FILE).write_text(json.dumps(nexts), encoding="utf-8")
        decided: list = []
        msgs = _mutate_state(lambda st: policyrate.change_alert(st.setdefault("policy_seen", {}), snap, decided))
        if alerts_on():
            for m in msgs:
                notify(m)
            if decided:  # 1시간 뒤 환율 반응 알림 예약 (발표 때 환율 기억)
                base, uj, now = _current(), _usdjpy(), time.time()
                _mutate_state(lambda st: st.setdefault("policy_follow", []).extend(
                    {"code": c, "word": w, "due": policyrate.follow_due(now), "base": base, "uj": uj}
                    for c, w in decided))
    except Exception as e:  # noqa: BLE001
        print(f"[policy] 실패: {e}", flush=True)


def _usdjpy() -> float | None:
    with _lock:
        it = ((_state.get("macro") or {}).get("items") or {}).get("USDJPY")
    return it["last"] if it else None


def check_policy_follow() -> None:
    """예약된 '발표 후 환율 반응' 알림 중 시간이 된 것을 보냄."""
    try:
        now = time.time()

        def pop_due(st):
            todo = st.get("policy_follow") or []
            st["policy_follow"] = [f for f in todo if f.get("due", 0) > now]
            return [f for f in todo if f.get("due", 0) <= now < f.get("due", 0) + 6 * 3600]  # 6시간 넘게 늦으면 버림
        due = _mutate_state(pop_due)
        if not due:
            return
        cur, uj = _current(), _usdjpy()
        for f in due:
            msg = policyrate.reaction_text(f["code"], f["word"], f.get("base") or {}, cur, f.get("uj"), uj)
            if msg and alerts_on():
                notify(msg)
    except Exception as e:  # noqa: BLE001
        print(f"[policy] 반응 알림 실패: {e}", flush=True)


def market_quiet(now: dt.datetime | None = None) -> bool:
    """원화 환율이 멈춰 있는 시간: 평일 02~08시, 토요일 02시 ~ 월요일 08시 (한국시간)."""
    now = now or dt.datetime.now(KST)
    wd, h = now.weekday(), now.hour
    if wd == 5:
        return h >= 2
    if wd == 6:
        return True
    if wd == 0 and h < 8:
        return True
    return 2 <= h < 8


def fx_weekend(now: dt.datetime | None = None) -> bool:
    """해외 환율(엔/달러 등)이 쉬는 시간: 토요일 07시 ~ 월요일 06시 (한국시간)."""
    now = now or dt.datetime.now(KST)
    wd, h = now.weekday(), now.hour
    return (wd == 5 and h >= 7) or wd == 6 or (wd == 0 and h < 6)


def poll_every() -> float:
    return IDLE_POLL_SEC if market_quiet() else POLL_SEC


def poll_loop() -> None:
    daily, daily_at = {}, 0.0
    while True:
        started = time.time()
        try:
            if started - daily_at > DAILY_REFRESH_SEC:
                daily = {c: naver.daily(c, 120) for c in CURRENCIES}
                daily_at = started
            quotes = {}

            def snap(cur):
                q = naver.latest(cur)
                quotes[cur] = q
                return q

            data, msgs = intraday.update(CURRENCIES, daily, snap_fn=snap)
            prev = {c: v.get("prev_close") for c, v in data.get("currencies", {}).items()}
            with _lock:
                _state.update(daily=daily, quotes=dict(quotes), prev=prev)
            for m in msgs:
                print(m, flush=True)
                try:
                    cur = m.split()[1]
                    # 이번 주 살 금액이 남아 있으면 '지금 OO원 환전' + 기록 버튼, 아니면 최저가 알림만
                    if not (cur in quotes and _send_prompts(cur, quotes[cur][0], m.splitlines()[0].lstrip("🔔 "))):
                        notify(m)
                except Exception as e:  # noqa: BLE001
                    print(f"[notify] 실패: {e}", flush=True)
            body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
            rates = json.dumps(_rates_payload(data, quotes), ensure_ascii=False).encode()
            with _lock:
                _state.update(fx=body, rates=rates, ok=True, last_error=None, last_poll=int(started))
            try:
                check_live(data, quotes)
            except Exception as e:  # noqa: BLE001
                print(f"[extras] 실패: {e}", flush=True)
        except Exception as e:  # noqa: BLE001 - 일시 장애는 다음 주기에 재시도
            with _lock:
                _state.update(ok=False, last_error=str(e), last_poll=int(started))
            print(f"[poll] 실패: {e}", flush=True)
        time.sleep(max(1.0, poll_every() - (time.time() - started)))


APP_POSTS = ("/plan/say", "/plan/capture", "/plan/act", "/plan/push/sub", "/plan/push/unsub", "/plan/push/test")
MAX_UPLOAD = 8_000_000


class Handler(BaseHTTPRequestHandler):
    def _cors(self):
        origin = self.headers.get("Origin", "")
        if origin in ALLOWED_ORIGINS or "*" in ALLOWED_ORIGINS:
            self.send_header("Access-Control-Allow-Origin", origin or "*")
            self.send_header("Vary", "Origin")

    def _send(self, code: int, body: bytes, ctype="application/json; charset=utf-8", cache: str | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", cache or "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        self._cors()
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):  # noqa: N802
        self.send_response(204)
        self._cors()
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.end_headers()

    def _client_ip(self) -> str:
        # Caddy 뒤에서는 X-Forwarded-For의 마지막 값이 실제 접속 IP
        fwd = self.headers.get("X-Forwarded-For", "")
        return fwd.split(",")[-1].strip() if fwd else self.client_address[0]

    @staticmethod
    def _sign(exp: int) -> str:
        key = hashlib.sha256(b"fx-session:" + PASSWORD.encode()).digest()  # 비밀번호를 바꾸면 기존 로그인 모두 해제
        return f"{exp}.{hmac.new(key, str(exp).encode(), hashlib.sha256).hexdigest()}"

    def _cookie_ok(self) -> bool:
        for part in self.headers.get("Cookie", "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "fxs" and "." in v:
                try:
                    exp = int(v.split(".", 1)[0])
                except ValueError:
                    return False
                return exp > time.time() and hmac.compare_digest(v, self._sign(exp))
        return False

    def _locked(self) -> bool:
        ip, now = self._client_ip(), time.time()
        with _lock:
            recent = [t for t in _fails.get(ip, []) if now - t < LOCK_SEC]
            _fails[ip] = recent
        return len(recent) >= MAX_FAILS

    def _fail(self) -> None:
        with _lock:
            _fails.setdefault(self._client_ip(), []).append(time.time())

    def _authed(self, login_page: bool = False) -> bool:
        """/plan 은 비밀번호 로그인(쿠키 90일 유지) 또는 Basic 인증. FX_PASSWORD 미설정이면 꺼짐.
        15분 안에 8번 틀리면 15분 잠금."""
        if not PASSWORD:
            self._send(404, "비밀번호(FX_PASSWORD)가 설정되지 않아 계획 페이지가 꺼져 있습니다.".encode(),
                       "text/plain; charset=utf-8")
            return False
        if self._cookie_ok():
            return True
        if self._locked():
            self._send(429, "비밀번호를 여러 번 틀려 15분간 잠겼습니다.".encode(), "text/plain; charset=utf-8")
            return False
        h = self.headers.get("Authorization", "")
        if h.startswith("Basic "):  # curl 등 프로그램 접근용
            try:
                pw = base64.b64decode(h[6:]).decode().split(":", 1)[1]
                if hmac.compare_digest(pw.encode(), PASSWORD.encode()):
                    return True
            except Exception:  # noqa: BLE001
                pass
            self._fail()
        if login_page:
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            self._send(200, plan_page.login_page(bool(q.get("fail"))).encode(), "text/html; charset=utf-8")
        else:
            self._send(401, b'{"error":"login required"}')
        return False

    def _hook(self) -> None:
        """MacroDroid가 보내는 토스 알림 (비밀 주소의 t 값으로 확인). 본문: 글자 그대로 / text= / {"text": ...}"""
        if self._locked():
            return self._send(429, b'{"error":"locked"}')
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        tok = hook_token()
        if not tok or not hmac.compare_digest(q.get("t", [""])[0].encode(), tok.encode()):
            self._fail()
            return self._send(403, b'{"error":"token"}')
        n = int(self.headers.get("Content-Length", "0") or 0)
        raw = self.rfile.read(min(n, 8192)).decode("utf-8", "replace")
        text = raw
        try:
            if raw.lstrip().startswith("{"):
                text = str(json.loads(raw).get("text", ""))
            elif raw.startswith("text="):
                text = urllib.parse.parse_qs(raw).get("text", [""])[0]
        except ValueError:
            pass
        try:
            status = handle_hook(text)
        except Exception as e:  # noqa: BLE001
            print(f"[hook] 실패: {e}", flush=True)
            status = "error"
        self._send(200, json.dumps({"ok": status not in ("error",), "status": status}).encode())

    def _login(self, form: dict) -> None:
        pw = (form.get("password") or [""])[0]
        if self._locked():
            return self._send(429, "비밀번호를 여러 번 틀려 15분간 잠겼습니다.".encode(), "text/plain; charset=utf-8")
        if not PASSWORD or not hmac.compare_digest(pw.encode(), PASSWORD.encode()):
            self._fail()
            return self._go("/plan?fail=1")
        exp = int(time.time()) + SESSION_DAYS * 86400
        secure = "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""
        self._go("/plan", f"fxs={self._sign(exp)}; Path=/; Max-Age={SESSION_DAYS * 86400}; HttpOnly; SameSite=Lax{secure}")

    def _go(self, location: str, cookie: str | None = None) -> None:
        self.send_response(303)
        self.send_header("Location", location)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self):  # noqa: N802
        path = self.path.split("?")[0]
        if path == "/hook/toss":
            return self._hook()
        if path not in ("/plan/record", "/plan/alert", "/plan/leftover", "/plan/delete", "/plan/delete_sale",
                        "/plan/login", "/plan/logout") + APP_POSTS:
            return self._send(404, b'{"error":"not found"}')
        # 다른 사이트에서 몰래 보내는 요청 차단 (Origin/Referer가 이 서버여야 함)
        src = self.headers.get("Origin") or self.headers.get("Referer") or ""
        if urllib.parse.urlparse(src).netloc != self.headers.get("Host"):
            return self._send(403, b'{"error":"origin"}')
        n = int(self.headers.get("Content-Length", "0") or 0)
        if path in APP_POSTS:
            if not self._authed():
                return
            return self._app_post(path, n)
        form = urllib.parse.parse_qs(self.rfile.read(min(n, 4096)).decode())
        if path == "/plan/login":
            return self._login(form)
        if path == "/plan/logout":
            return self._go("/plan", "fxs=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax")
        if not self._authed():
            return
        if path != "/plan/record":
            anchor = {"/plan/leftover": "#leftover", "/plan/delete": "#history", "/plan/delete_sale": "#history"}.get(path, "#alerts")
            return self._redirect(self._tool_post(path, form), anchor)
        cfg = _cfg()
        try:
            msg = "예산 설정이 없습니다." if not cfg else None
            if cfg:
                with _plan_lock:
                    msg = planner.record(cfg, form["goal"][0], float(form["foreign"][0].replace(",", "")),
                                         float(form["rate"][0].replace(",", "")))
        except (KeyError, ValueError):
            msg = "금액과 환율을 숫자로 입력하세요."
        refresh_plan()
        self._redirect(msg, "#record")

    def _json(self, obj, code: int = 200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode())

    def _app_post(self, path: str, n: int) -> None:
        """앱 채팅(텔레그램 대신): 메시지·캡처·버튼 동작·알림 구독."""
        if path == "/plan/capture":
            if n > MAX_UPLOAD:
                return self._json({"error": "사진이 너무 커요 (8MB까지)"}, 413)
            mime = self.headers.get("Content-Type", "image/jpeg").split(";")[0].strip()
            if not mime.startswith("image/"):
                return self._json({"error": "사진 파일만 올릴 수 있어요"}, 415)
            data = self.rfile.read(n)
            out = Collect()
            read_capture(data, mime, "", out)
            return self._json({"replies": out.items})
        raw = self.rfile.read(min(n, 16384)).decode("utf-8", "replace")
        try:
            body = json.loads(raw) if raw.lstrip().startswith("{") else {
                k: v[0] for k, v in urllib.parse.parse_qs(raw).items()}
        except ValueError:
            return self._json({"error": "잘못된 요청"}, 400)
        if path == "/plan/say":
            out = Collect()
            text = str(body.get("text", "")).strip()[:500]
            if text:
                try:
                    handle_text(text, out, brief=True)
                except Exception as e:  # noqa: BLE001
                    print(f"[app] 처리 실패: {e}", flush=True)
                    out(f"처리하지 못했어요: {type(e).__name__}")
            return self._json({"replies": out.items or [{"text": "(답할 내용이 없어요. '도움말'을 보내보세요)"}]})
        if path == "/plan/act":
            msg = plain(do_action(str(body.get("data", ""))))
            if "json" in self.headers.get("Accept", "") or "json" in self.headers.get("Content-Type", ""):
                return self._json({"text": msg})
            return self._redirect(msg, "#plan")
        if path == "/plan/push/sub":
            try:
                n_dev = webpush.add_sub(body.get("sub") or {}, str(body.get("label", "")))
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
            return self._json({"ok": True, "devices": n_dev})
        if path == "/plan/push/unsub":
            webpush.remove_sub(str(body.get("endpoint", "")))
            return self._json({"ok": True})
        if path == "/plan/push/test":
            ok = webpush.send(webpush.message("알림 테스트\n이 기기에서 환전 알림을 받을 수 있어요.", tag="pushtest"))
            return self._json({"ok": ok > 0, "sent": ok, "devices": len(webpush.load_subs()),
                               "error": webpush.LAST_ERROR["text"]})
        self._json({"error": "not found"}, 404)

    def _redirect(self, msg: str, anchor: str = ""):
        self._go("/plan?msg=" + urllib.parse.quote(msg) + anchor)

    def _tool_post(self, path: str, form: dict) -> str:
        f = {k: v[0] for k, v in form.items()}
        try:
            if path == "/plan/delete_sale":
                with _plan_lock:
                    ok = ledger.remove_sale(dt.date.fromisoformat(f["date"]), f["cur"], float(f["foreign"]), float(f["rate"]))
                _plan_wake.set()
                return "판매 기록을 지웠어요." if ok else "지울 기록을 찾지 못했어요 (이미 지웠을 수 있어요)."
            if path == "/plan/delete":
                with _plan_lock:
                    ok = ledger.remove_purchase(dt.date.fromisoformat(f["date"]), f["cur"],
                                                float(f["foreign"]), float(f["rate"]))
                _plan_wake.set()
                return "기록을 지웠어요." if ok else "지울 기록을 찾지 못했어요 (이미 지웠을 수 있어요)."
            if path == "/plan/leftover":
                return set_leftover(float(f.get("amount", "0").replace(",", "") or 0)).splitlines()[0]
            if f.get("action") == "del":
                cmd = f"/alert del {int(f['idx'])}"
            else:
                cmd = f"/alert {f['cur']} {f['rate']}"
            return _mutate_state(lambda st: _alert_cmd(st, cmd)).splitlines()[0]
        except (KeyError, ValueError):
            return "입력값을 확인하세요."

    def do_GET(self):  # noqa: N802
        path = self.path.split("?")[0]
        with _lock:
            st = dict(_state)
        if path in ("/plan", "/plan.json"):
            if not self._authed(login_page=path == "/plan"):
                return
            plan = st["plan"] or refresh_plan()
            if plan:  # 기록 목록은 파일에서 바로 (지우거나 추가한 게 곧바로 보이게)
                plan = dict(plan, purchases=[
                    {"date": p.date.isoformat(), "goal": p.goal, "currency": p.currency, "foreign": p.foreign_amount,
                     "rate": p.rate, "krw": round(p.krw)} for p in ledger.load_purchases()[-50:]])
                ps, ss = ledger.load_purchases(), ledger.load_sales()
                plan["sales"] = [{"date": x.date.isoformat(), "currency": x.currency, "foreign": x.foreign_amount,
                                  "rate": x.rate, "krw": round(x.krw)} for x in ss[-50:]]
                plan["holdings"] = extras.holdings(ps, ss)
                plan["realized"] = extras.realized(ps, ss)
            if path == "/plan.json":
                return self._send(200, json.dumps(plan, ensure_ascii=False).encode())
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            try:
                ext = page_extras(q.get("month", [None])[0])
                act = q.get("act", [""])[0][:120]
                if act and action_desc(act):  # 앱 알림을 눌러서 열었을 때 '기록할까요?' 확인
                    toss = q.get("toss", [""])[0]
                    ext["act"] = {"data": act, "desc": action_desc(act),
                                  "toss": toss if toss.startswith(os.environ.get("FX_PUBLIC_URL", "-") or "-") else ""}
                ext["push"] = webpush.available()
                ext["push_devices"] = len(webpush.load_subs())
            except Exception as e:  # noqa: BLE001 - 도구 영역이 실패해도 계획은 보여줌
                print(f"[page] 도구 영역 실패: {e}", flush=True)
                ext = None
            html = plan_page.render(plan, _cfg(), st["plan_error"], q.get("msg", [""])[0], ext)
            return self._send(200, html.encode(), "text/html; charset=utf-8")
        if path in ("/plan/backup", "/plan/push/key"):
            if not self._authed():
                return
            if path == "/plan/push/key":
                return self._json({"key": webpush.public_key() if webpush.available() else ""})
            name, data, names = backup_zip()
            if not names:
                return self._send(404, "백업할 기록 파일이 아직 없어요.".encode(), "text/plain; charset=utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if path in ("/fx.json", "/data/fx.json"):
            self._send(200, st["fx"])
        elif path == "/go/toss":  # 토스 앱 열기 + 권장 금액 복사 (개인 기록 없음, 로그인 불필요)
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            self._send(200, plan_page.toss_page(q.get("cur", [""])[0], q.get("f", [""])[0],
                                                q.get("krw", [""])[0]).encode(), "text/html; charset=utf-8")
        elif path == "/rates":
            self._send(200, st["rates"])
        elif path == "/macro.json":  # 실시간 해외 지표 (개인 정보 없음)
            self._send(200, st["macro_json"])
        elif path == "/data/live.json":  # 서버에서 연 페이지는 같은 서버의 실시간 데이터를 사용
            proto = self.headers.get("X-Forwarded-Proto", "http")
            host = self.headers.get("Host", f"{HOST}:{PORT}")
            self._send(200, json.dumps({"url": f"{proto}://{host}", "server": True}).encode())
        elif path == "/health":
            self._send(200 if st["ok"] else 503, json.dumps(
                {"ok": st["ok"], "last_poll": st["last_poll"], "error": st["last_error"]}).encode())
        else:
            self._static(path)

    def _static(self, path: str):
        rel = "index.html" if path in ("", "/") else path.lstrip("/")
        f = (DOCS / rel).resolve()
        if DOCS not in f.parents or not f.is_file() or rel.startswith("data/"):
            return self._send(404, b'{"error":"not found"}')
        ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        cache = "public, max-age=2592000, immutable" if rel.startswith("icons/") else None  # 아이콘은 폰에 30일 보관
        self._send(200, f.read_bytes(), ctype, cache)

    def log_message(self, *args):  # 접속 로그는 생략
        pass


def main() -> None:
    intraday.OUT.parent.mkdir(parents=True, exist_ok=True)
    threading.Thread(target=poll_loop, daemon=True).start()
    threading.Thread(target=plan_loop, daemon=True).start()
    threading.Thread(target=macro_loop, daemon=True).start()
    threading.Thread(target=telegram_loop, daemon=True).start()
    threading.Timer(30, _plan_wake.set).start()  # 첫 환율을 받은 뒤 바로 계획 계산
    print(f"fx-live listening on {HOST}:{PORT}, poll {POLL_SEC}s, data {intraday.OUT}", flush=True)
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
