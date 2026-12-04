"""구글 Gemini 무료 API 호출 (브리핑·캡처 읽기 공용).

모델 이름이 바뀌거나 없어져도 동작하도록, 지정한 모델이 '없음'이면
내 키로 쓸 수 있는 모델 목록에서 Flash 계열을 골라 다시 시도한다.
"""
from __future__ import annotations

import time

import requests

BASE = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_MODEL = "gemini-flash-latest"
_picked: dict[str, str] = {}   # 키 앞부분 → 실제로 동작한 모델 (프로세스 동안 기억)


class GeminiError(RuntimeError):
    """사용자에게 보여줄 짧은 원인(키는 포함하지 않음)."""


def _reason(r: requests.Response) -> str:
    try:
        msg = r.json().get("error", {}).get("message", "")
    except ValueError:
        msg = r.text[:120]
    hint = {400: "요청 또는 키 형식 오류", 403: "API 키 오류/권한 없음", 404: "모델 없음",
            429: "무료 한도 초과(잠시 후 다시)"}.get(r.status_code, "일시 오류")
    return f"{r.status_code} {hint}: {msg[:120]}"


def _models(key: str) -> list[str]:
    r = requests.get(f"{BASE}/models", headers={"x-goog-api-key": key}, params={"pageSize": 200}, timeout=30)
    if r.status_code != 200:
        raise GeminiError(_reason(r))
    out = []
    for m in r.json().get("models", []):
        name = m.get("name", "").removeprefix("models/")
        if "generateContent" in m.get("supportedGenerationMethods", []) and "flash" in name:
            out.append(name)
    # 정식(-latest 또는 숫자 버전) 우선, 미리보기·실험·lite·이미지/음성 전용은 뒤로
    def rank(n: str) -> tuple:
        bad = any(w in n for w in ("preview", "exp", "image", "tts", "audio", "live", "thinking"))
        return (bad, "lite" in n, "latest" not in n, n)
    return sorted(out, key=rank)


RETRY = {429, 500, 502, 503, 504}   # 몰림·일시 오류 → 다른 모델로 재시도


def generate(parts: list[dict], key: str, model: str | None = None, temperature: float = 0.4,
             max_tokens: int = 2048, attempts: int = 4, timeout: int = 45) -> str:
    """parts: [{"text": ...}, {"inline_data": {...}}] → 응답 글자. 실패하면 GeminiError.

    모델이 없거나(404) 몰리거나(503) 시간이 걸리면, 내 키로 쓸 수 있는 다른 Flash 모델로 최대 attempts번 시도."""
    tag = key[:8]
    tried: list[str] = []
    candidates = [_picked.get(tag) or model or DEFAULT_MODEL]
    listed = False
    last = "쓸 수 있는 Gemini 모델을 찾지 못함"
    while candidates and len(tried) < attempts:
        m = candidates.pop(0)
        if m in tried:
            continue
        if tried:
            time.sleep(2)  # 몰릴 때 바로 다시 치지 않게
        tried.append(m)
        try:
            r = requests.post(f"{BASE}/models/{m}:generateContent", timeout=timeout,
                              headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                              json={"contents": [{"parts": parts}],
                                    "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens}})
        except requests.RequestException as e:  # 시간 초과·연결 끊김
            last = f"응답 지연({type(e).__name__})"
            r = None
        if r is not None and r.status_code == 200:
            cands = r.json().get("candidates") or []
            ps = (cands[0].get("content") or {}).get("parts", []) if cands else []
            text = "".join(p.get("text", "") for p in ps if not p.get("thought")).strip()
            if text:
                _picked[tag] = m
                return text
            last = f"빈 응답 ({cands[0].get('finishReason') if cands else '결과 없음'})"
        elif r is not None:
            last = _reason(r)
            if r.status_code not in RETRY and r.status_code != 404:
                raise GeminiError(last)  # 키 오류 등은 다른 모델로 해도 같음
            if _picked.get(tag) == m:
                _picked.pop(tag, None)
        if not listed:  # 처음 실패했을 때 한 번만 목록을 받아 다른 모델 후보를 붙임
            listed = True
            try:
                candidates += [x for x in _models(key) if x not in tried]
            except GeminiError:
                pass
    raise GeminiError(last)
