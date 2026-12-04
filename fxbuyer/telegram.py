"""텔레그램 알림 + 명령 처리 (서버 없이 실행 때마다 쌓인 메시지를 읽음)."""
from __future__ import annotations

import os

import requests

from .plain import plain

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
    text = plain(text)
    for i in range(0, len(text), 4000):  # 텔레그램 메시지 길이 제한
        _call("sendMessage", chat_id=os.environ["TELEGRAM_CHAT_ID"], text=text[i:i + 4000],
              disable_web_page_preview=True)


def send_document(filename: str, data: bytes, caption: str = "") -> None:
    """파일 보내기 (백업용)."""
    if not enabled():
        return
    r = requests.post(API.format(token=os.environ["TELEGRAM_BOT_TOKEN"], method="sendDocument"),
                      data={"chat_id": os.environ["TELEGRAM_CHAT_ID"], "caption": caption[:1000]},
                      files={"document": (filename, data, "application/zip")}, timeout=60)
    r.raise_for_status()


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


# ---------- 서버용 (상시 실행: 버튼 + 롱폴링) ----------

def set_commands(commands: list[tuple[str, str]]) -> None:
    if enabled():
        _call("setMyCommands", commands=[{"command": c, "description": d} for c, d in commands])


def send_link(text: str, label: str, url: str) -> None:
    text, label = plain(text), plain(label)
    if enabled() and url.startswith("https://"):
        _call("sendMessage", chat_id=os.environ["TELEGRAM_CHAT_ID"], text=text[:4000],
              disable_web_page_preview=True, reply_markup={"inline_keyboard": [[{"text": label, "url": url}]]})


def send_button(text: str, button_text: str, callback_data: str, link: tuple[str, str] | None = None) -> None:
    """버튼 1개(누르면 서버로 콜백) + 선택: 링크 버튼 1개 (예: 토스 열기)."""
    if not enabled():
        return
    text, button_text = plain(text), plain(button_text)
    rows = [[{"text": button_text, "callback_data": callback_data[:64]}]]
    if link and link[1].startswith("https://"):
        rows.insert(0, [{"text": link[0], "url": link[1]}])
    _call("sendMessage", chat_id=os.environ["TELEGRAM_CHAT_ID"], text=text[:4000],
          disable_web_page_preview=True, reply_markup={"inline_keyboard": rows})


def poll_updates(offset: int | None, timeout: int = 25) -> tuple[list[dict], int | None]:
    """내 chat에서 온 텍스트/버튼 이벤트. 반환: [{"kind": "text"|"button", ...}], 다음 offset."""
    if not enabled():
        return [], offset
    params = {"timeout": timeout, "allowed_updates": ["message", "callback_query"]}
    if offset is not None:
        params["offset"] = offset
    r = requests.post(API.format(token=os.environ["TELEGRAM_BOT_TOKEN"], method="getUpdates"),
                      json=params, timeout=timeout + 10)
    r.raise_for_status()
    chat_id = str(os.environ["TELEGRAM_CHAT_ID"])
    events = []
    for u in r.json()["result"]:
        offset = u["update_id"] + 1
        msg = u.get("message") or {}
        cq = u.get("callback_query") or {}
        mine = str(msg.get("chat", {}).get("id")) == chat_id
        doc = msg.get("document") or {}
        if mine and msg.get("text"):
            events.append({"kind": "text", "text": msg["text"].strip()})
        elif mine and msg.get("photo"):  # 캡처 (가장 큰 크기)
            events.append({"kind": "photo", "file_id": msg["photo"][-1]["file_id"], "caption": msg.get("caption", "")})
        elif mine and str(doc.get("mime_type", "")).startswith("image/"):  # '파일로 보내기'한 이미지
            events.append({"kind": "photo", "file_id": doc["file_id"], "caption": msg.get("caption", "")})
        elif cq and str((cq.get("message") or {}).get("chat", {}).get("id")) == chat_id:
            events.append({"kind": "button", "id": cq["id"], "data": cq.get("data", ""),
                           "message_id": cq["message"]["message_id"], "text": cq["message"].get("text", "")})
    return events, offset


def download_file(file_id: str, max_bytes: int = 8_000_000) -> tuple[bytes, str]:
    """텔레그램에 올라온 파일 → (내용, mime)."""
    info = _call("getFile", file_id=file_id)
    if info.get("file_size", 0) > max_bytes:
        raise ValueError("파일이 너무 커요")
    path = info["file_path"]
    r = requests.get(f"https://api.telegram.org/file/bot{os.environ['TELEGRAM_BOT_TOKEN']}/{path}", timeout=30)
    r.raise_for_status()
    mime = "image/png" if path.lower().endswith(".png") else "image/jpeg"
    return r.content[:max_bytes], mime


def answer_button(callback_id: str, message_id: int, old_text: str, result: str) -> None:
    """버튼을 누른 뒤: 토스트 표시 + 버튼 제거하고 결과를 메시지에 덧붙임."""
    result = plain(result)
    _call("answerCallbackQuery", callback_query_id=callback_id, text=result[:190])
    _call("editMessageText", chat_id=os.environ["TELEGRAM_CHAT_ID"], message_id=message_id,
          text=(plain(old_text) + "\n\n" + result)[:4000])
