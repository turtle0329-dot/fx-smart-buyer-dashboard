"""상시 서버용 실시간 환율 서비스 (오라클/AWS 등 리눅스 VM).

- 15초마다 하나은행 고시 매매기준율을 확인해 오늘 기록(fx.json)을 갱신
- 오늘 최저가를 새로 찍으면 텔레그램 발송 (TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID 환경변수)
- HTTP (기본 127.0.0.1:8787, 앞단 Caddy가 HTTPS 처리)
    GET /fx.json  : 웹페이지용 오늘 전체 기록 (GitHub Pages의 data/fx.json과 같은 형식)
    GET /rates    : 최신 고시만 (Cloudflare Worker와 같은 형식)
    GET /health   : 상태 확인
    GET /         : 웹페이지 (docs/ 폴더를 그대로 제공 → 서버 주소만으로 접속 가능)
    GET /plan     : 내 환전 계획·기록 (FX_PASSWORD 비밀번호, 아이디는 아무거나)
- 환전 계획 (FX_CONFIG 예산 설정 + 과거 환율 + 뉴스): 30분마다 계산
    오늘 최저가 신호 → 텔레그램 '지금 OO원 환전' + [✅ 환전했어요] 버튼(누르면 기록)
    평일 09:30 계획 요약, 금요일 14:00 이번 주 남은 금액 알림

실행:  python -m server.live_server   (저장소 루트에서)
"""
from __future__ import annotations

import base64
import datetime as dt
import hmac
import json
import mimetypes
import os
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from fxbuyer import config, intraday, ledger, naver, planner, telegram
from server import plan_page

POLL_SEC = int(os.environ.get("FX_POLL_SEC", "15"))
DAILY_REFRESH_SEC = 3600
CURRENCIES = ["USD", "JPY"]
HOST = os.environ.get("FX_HOST", "127.0.0.1")
PORT = int(os.environ.get("FX_PORT", "8787"))
ALLOWED_ORIGINS = os.environ.get(
    "FX_ALLOWED_ORIGINS", "https://turtle0329-dot.github.io"
).split(",")

DOCS = Path(__file__).resolve().parent.parent / "docs"

# 서버에서는 저장소의 docs/data 대신 별도 파일에 기록
intraday.OUT = Path(os.environ.get("FX_DATA", "/var/lib/fx-live/fx.json"))

PLAN_EVERY_SEC = 1800
PASSWORD = os.environ.get("FX_PASSWORD", "")
KST = dt.timezone(dt.timedelta(hours=9))

_lock = threading.Lock()
_state = {"fx": b"{}", "rates": b"{}", "ok": False, "last_error": None, "last_poll": 0,
          "daily": {}, "quotes": {}, "plan": None, "plan_error": None}
_fails: dict[str, list[float]] = {}   # IP별 비밀번호 실패 시각 (무차별 대입 방지)
MAX_FAILS, LOCK_SEC = 8, 900
_plan_lock = threading.Lock()   # 계획 계산·기록 저장은 한 번에 하나씩
_plan_wake = threading.Event()


def _cfg():
    try:
        cfg = config.load()
        return cfg if cfg.goals and any(g.monthly_krw or g.target_krw or g.target_foreign for g in cfg.goals) else None
    except Exception as e:  # noqa: BLE001
        print(f"[plan] 설정 읽기 실패: {e}", flush=True)
        return None


def refresh_plan() -> dict | None:
    """과거 환율·최신 고시·뉴스·구매 기록으로 계획을 다시 계산."""
    cfg = _cfg()
    with _lock:
        daily, quotes = dict(_state["daily"]), dict(_state["quotes"])
    if not cfg or not quotes:
        return None
    with _plan_lock:
        st = ledger.load_state()
        closes = {c: [v for _, v in rows] for c, rows in daily.items()}
        current = {c: q[0] for c, q in quotes.items()}
        try:
            plan = planner.build(cfg, st, closes, current)
            ledger.save_state(st)
        except Exception as e:  # noqa: BLE001
            with _lock:
                _state["plan_error"] = str(e)
            print(f"[plan] 계산 실패: {e}", flush=True)
            return None
    with _lock:
        _state.update(plan=plan, plan_error=None)
    return plan


def _send_prompts(cur: str, price: float, reason: str) -> int:
    plan = refresh_plan()
    if not plan:
        return 0
    n = 0
    for text, data in planner.buy_prompts(plan, cur, price, reason):
        telegram.send_button(text, "✅ 환전했어요 (기록)", data)
        n += 1
    return n


def plan_loop() -> None:
    """30분마다 계획 갱신 + 아침 요약 + 금요일 남은 금액 알림."""
    while True:
        _plan_wake.wait(PLAN_EVERY_SEC)
        _plan_wake.clear()
        try:
            plan = refresh_plan()
            if not plan or not telegram.enabled():
                continue
            now = dt.datetime.now(KST)
            st = ledger.load_state()
            today = now.date().isoformat()
            if now.weekday() < 5 and (now.hour, now.minute) >= (9, 30) and st.get("last_morning") != today:
                telegram.send(planner.report_text(plan))
                st["last_morning"] = today
            week = f"{now.isocalendar()[0]}-W{now.isocalendar()[1]}"
            if now.weekday() == 4 and now.hour >= 14 and st.get("last_friday") != week:
                with _lock:
                    quotes = dict(_state["quotes"])
                for cur, (price, _ts) in quotes.items():
                    _send_prompts(cur, price, f"{cur} 이번 주 남은 환전 금액 (금요일 알림)")
                st["last_friday"] = week
            with _plan_lock:
                fresh = ledger.load_state()
                fresh.update({k: st[k] for k in ("last_morning", "last_friday") if k in st})
                ledger.save_state(fresh)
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


def telegram_loop() -> None:
    """텔레그램 명령·버튼 처리 (롱폴링)."""
    offset = None
    while telegram.enabled():
        try:
            events, offset = telegram.poll_updates(offset)
        except Exception as e:  # noqa: BLE001
            print(f"[telegram] 수신 실패: {e}", flush=True)
            time.sleep(10)
            continue
        for ev in events:
            try:
                if ev["kind"] == "button" and ev["data"].startswith("buy:"):
                    telegram.answer_button(ev["id"], ev["message_id"], ev["text"], _handle_button(ev["data"]))
                    continue
                text = ev.get("text", "")
                cmd = text.split()[0].split("@")[0].lower() if text.split() else ""
                if cmd in ("/start", "/help"):
                    telegram.send(planner.HELP)
                elif cmd in ("/plan", "/status"):
                    plan = refresh_plan()
                    telegram.send(planner.report_text(plan) if plan else "예산 설정(config.yaml)이 없거나 아직 환율을 못 받았습니다.")
                elif cmd == "/bought":
                    cfg = _cfg()
                    if not cfg:
                        telegram.send("예산 설정(config.yaml)이 없습니다.")
                        continue
                    with _plan_lock:
                        reply = planner.parse_bought(cfg, text)
                    telegram.send(reply)
                    _plan_wake.set()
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
            with _lock:
                _state.update(daily=daily, quotes=dict(quotes))
            for m in msgs:
                print(m, flush=True)
                try:
                    cur = m.split()[1]
                    # 이번 주 살 금액이 남아 있으면 '지금 OO원 환전' + 기록 버튼, 아니면 최저가 알림만
                    if not (cur in quotes and _send_prompts(cur, quotes[cur][0], m.splitlines()[0].lstrip("🔔 "))):
                        telegram.send(m)
                except Exception as e:  # noqa: BLE001
                    print(f"[telegram] 실패: {e}", flush=True)
            body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
            rates = json.dumps(_rates_payload(data, quotes), ensure_ascii=False).encode()
            with _lock:
                _state.update(fx=body, rates=rates, ok=True, last_error=None, last_poll=int(started))
        except Exception as e:  # noqa: BLE001 - 일시 장애는 다음 주기에 재시도
            with _lock:
                _state.update(ok=False, last_error=str(e), last_poll=int(started))
            print(f"[poll] 실패: {e}", flush=True)
        time.sleep(max(1.0, POLL_SEC - (time.time() - started)))


class Handler(BaseHTTPRequestHandler):
    def _cors(self):
        origin = self.headers.get("Origin", "")
        if origin in ALLOWED_ORIGINS or "*" in ALLOWED_ORIGINS:
            self.send_header("Access-Control-Allow-Origin", origin or "*")
            self.send_header("Vary", "Origin")

    def _send(self, code: int, body: bytes, ctype="application/json; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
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

    def _authed(self) -> bool:
        """/plan 은 비밀번호(Basic 인증). FX_PASSWORD 미설정이면 꺼짐. 15분 안에 8번 틀리면 15분 잠금."""
        if not PASSWORD:
            self._send(404, "비밀번호(FX_PASSWORD)가 설정되지 않아 계획 페이지가 꺼져 있습니다.".encode(),
                       "text/plain; charset=utf-8")
            return False
        ip, now = self._client_ip(), time.time()
        with _lock:
            recent = [t for t in _fails.get(ip, []) if now - t < LOCK_SEC]
            _fails[ip] = recent
        if len(recent) >= MAX_FAILS:
            self._send(429, "비밀번호를 여러 번 틀려 15분간 잠겼습니다.".encode(), "text/plain; charset=utf-8")
            return False
        h = self.headers.get("Authorization", "")
        if h.startswith("Basic "):
            try:
                pw = base64.b64decode(h[6:]).decode().split(":", 1)[1]
                if hmac.compare_digest(pw.encode(), PASSWORD.encode()):
                    return True
            except Exception:  # noqa: BLE001
                pass
            with _lock:
                _fails.setdefault(ip, []).append(now)
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="fx-plan", charset="UTF-8"')
        self.send_header("Content-Length", "0")
        self.end_headers()
        return False

    def do_POST(self):  # noqa: N802
        path = self.path.split("?")[0]
        if path != "/plan/record":
            return self._send(404, b'{"error":"not found"}')
        if not self._authed():
            return
        # 다른 사이트에서 몰래 보내는 기록 요청 차단 (Origin/Referer가 이 서버여야 함)
        src = self.headers.get("Origin") or self.headers.get("Referer") or ""
        if urllib.parse.urlparse(src).netloc != self.headers.get("Host"):
            return self._send(403, b'{"error":"origin"}')
        n = int(self.headers.get("Content-Length", "0") or 0)
        form = urllib.parse.parse_qs(self.rfile.read(min(n, 4096)).decode())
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
        self.send_response(303)
        self.send_header("Location", "/plan?msg=" + urllib.parse.quote(msg))
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):  # noqa: N802
        path = self.path.split("?")[0]
        with _lock:
            st = dict(_state)
        if path in ("/plan", "/plan.json"):
            if not self._authed():
                return
            plan = st["plan"] or refresh_plan()
            if path == "/plan.json":
                return self._send(200, json.dumps(plan, ensure_ascii=False).encode())
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            html = plan_page.render(plan, _cfg(), st["plan_error"], q.get("msg", [""])[0])
            return self._send(200, html.encode(), "text/html; charset=utf-8")
        if path in ("/fx.json", "/data/fx.json"):
            self._send(200, st["fx"])
        elif path == "/rates":
            self._send(200, st["rates"])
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
        self._send(200, f.read_bytes(), ctype)

    def log_message(self, *args):  # 접속 로그는 생략
        pass


def main() -> None:
    intraday.OUT.parent.mkdir(parents=True, exist_ok=True)
    threading.Thread(target=poll_loop, daemon=True).start()
    threading.Thread(target=plan_loop, daemon=True).start()
    threading.Thread(target=telegram_loop, daemon=True).start()
    threading.Timer(30, _plan_wake.set).start()  # 첫 환율을 받은 뒤 바로 계획 계산
    print(f"fx-live listening on {HOST}:{PORT}, poll {POLL_SEC}s, data {intraday.OUT}", flush=True)
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
