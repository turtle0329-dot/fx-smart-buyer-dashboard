"""텔레그램 알림 + 명령 처리 (서버 없이 실행 때마다 쌓인 메시지를 읽음)."""
from __future__ import annotations

import os

import requests

API = "https://api.telegram.org/bot{token}/{method}"


def enabled() -> bool:
    return bool(os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"))


def _call(method: str, **params):
    r = requests.post(API.format(token=os.environ["TELEGRAM_BOT_TOKEN"], method=method),
                      json=params, timeout=30)
    r.raise_for_status()
    return r.json()["result"]


def send(text: str) -> None:
    if not enabled():
        return
    for i in range(0, len(text), 4000):  # 텔레그램 메시지 길이 제한
        _call("sendMessage", chat_id=os.environ["TELEGRAM_CHAT_ID"], text=text[i:i + 4000],
              disable_web_page_preview=True)


def fetch_commands(offset: int | None) -> tuple[list[str], int | None]:
    """내 chat에서 온 새 텍스트 메시지와 다음 offset을 돌려준다."""
    if not enabled():
        return [], offset
    params = {"timeout": 0}
    if offset is not None:
        params["offset"] = offset
    updates = _call("getUpdates", **params)
    chat_id = str(os.environ["TELEGRAM_CHAT_ID"])
    texts = []
    for u in updates:
        offset = u["update_id"] + 1
        msg = u.get("message") or {}
        if str(msg.get("chat", {}).get("id")) == chat_id and msg.get("text"):
            texts.append(msg["text"].strip())
    return texts, offset
