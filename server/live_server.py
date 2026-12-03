"""상시 서버용 실시간 환율 서비스 (오라클/AWS 등 리눅스 VM).

- 15초마다 하나은행 고시 매매기준율을 확인해 오늘 기록(fx.json)을 갱신
- 오늘 최저가를 새로 찍으면 텔레그램 발송 (TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID 환경변수)
- HTTP (기본 127.0.0.1:8787, 앞단 Caddy가 HTTPS 처리)
    GET /fx.json  : 웹페이지용 오늘 전체 기록 (GitHub Pages의 data/fx.json과 같은 형식)
    GET /rates    : 최신 고시만 (Cloudflare Worker와 같은 형식)
    GET /health   : 상태 확인

실행:  python -m server.live_server   (저장소 루트에서)
"""
from __future__ import annotations

import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from fxbuyer import intraday, naver, telegram

POLL_SEC = int(os.environ.get("FX_POLL_SEC", "15"))
DAILY_REFRESH_SEC = 3600
CURRENCIES = ["USD", "JPY"]
HOST = os.environ.get("FX_HOST", "127.0.0.1")
PORT = int(os.environ.get("FX_PORT", "8787"))
ALLOWED_ORIGINS = os.environ.get(
    "FX_ALLOWED_ORIGINS", "https://turtle0329-dot.github.io"
).split(",")

# 서버에서는 저장소의 docs/data 대신 별도 파일에 기록
intraday.OUT = Path(os.environ.get("FX_DATA", "/var/lib/fx-live/fx.json"))

_lock = threading.Lock()
_state = {"fx": b"{}", "rates": b"{}", "ok": False, "last_error": None, "last_poll": 0}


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
            for m in msgs:
                print(m, flush=True)
                try:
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
        self._cors()
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):  # noqa: N802
        self.send_response(204)
        self._cors()
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.end_headers()

    def do_GET(self):  # noqa: N802
        path = self.path.split("?")[0]
        with _lock:
            st = dict(_state)
        if path == "/fx.json":
            self._send(200, st["fx"])
        elif path == "/rates":
            self._send(200, st["rates"])
        elif path == "/health":
            self._send(200 if st["ok"] else 503, json.dumps(
                {"ok": st["ok"], "last_poll": st["last_poll"], "error": st["last_error"]}).encode())
        else:
            self._send(404, b'{"error":"not found"}')

    def log_message(self, *args):  # 접속 로그는 생략
        pass


def main() -> None:
    intraday.OUT.parent.mkdir(parents=True, exist_ok=True)
    threading.Thread(target=poll_loop, daemon=True).start()
    print(f"fx-live listening on {HOST}:{PORT}, poll {POLL_SEC}s, data {intraday.OUT}", flush=True)
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
