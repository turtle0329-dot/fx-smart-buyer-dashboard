"""구글 Gemini 무료 API 호출 (브리핑·캡처 읽기 공용).

모델 이름이 바뀌거나 없어져도 동작하도록, 지정한 모델이 '없음'이면
내 키로 쓸 수 있는 모델 목록에서 Flash 계열을 골라 다시 시도한다.
"""
from __future__ import annotations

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


def generate(parts: list[dict], key: str, model: str | None = None, temperature: float = 0.4,
             max_tokens: int = 2048) -> str:
    """parts: [{"text": ...}, {"inline_data": {...}}] → 응답 글자. 실패하면 GeminiError."""
    tag = key[:8]
    tried: list[str] = []
    candidates = [_picked.get(tag) or model or DEFAULT_MODEL]
    while candidates:
        m = candidates.pop(0)
        if m in tried:
            continue
        tried.append(m)
        r = requests.post(f"{BASE}/models/{m}:generateContent", timeout=60,
                          headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                          json={"contents": [{"parts": parts}],
                                "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens}})
        if r.status_code == 404 and len(tried) < 4:  # 모델 이름이 없음 → 쓸 수 있는 Flash 모델로
            candidates += [x for x in _models(key) if x not in tried][:3]
            continue
        if r.status_code != 200:
            raise GeminiError(_reason(r))
        cands = r.json().get("candidates") or []
        ps = (cands[0].get("content") or {}).get("parts", []) if cands else []
        text = "".join(p.get("text", "") for p in ps if not p.get("thought")).strip()
        if not text:
            raise GeminiError(f"빈 응답 ({cands[0].get('finishReason') if cands else '결과 없음'})")
        _picked[tag] = m
        return text
    raise GeminiError("쓸 수 있는 Gemini 모델을 찾지 못함")
