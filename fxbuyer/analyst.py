"""Claude로 뉴스 헤드라인을 읽고 통화별 단기 방향 점수를 매긴다."""
from __future__ import annotations

import json
from dataclasses import dataclass

import anthropic


@dataclass
class Outlook:
    currency: str
    score: float        # +1 = 외화가 원화 대비 오를 것(= 빨리 사는 게 유리), -1 = 내릴 것(= 기다리는 게 유리)
    confidence: float   # 0~1
    summary: str        # 한국어 한두 문장
    drivers: list[str]


SYSTEM = """당신은 외환 리서치 애널리스트입니다. 개인이 여행 경비와 해외주식 투자용으로
원화를 달러(USD)·엔화(JPY)로 환전하는 시점을 정하는 데 도움을 줍니다.

주어진 최근 48시간 뉴스 헤드라인과 환율 수치만 근거로, 앞으로 1~4주 동안
각 통화가 원화 대비 어느 쪽으로 움직일 가능성이 큰지 판단하세요.

점수 규칙:
- score: -1.0 ~ +1.0. +는 해당 외화 강세(원화 약세, 지금 사는 게 유리), -는 외화 약세(기다리는 게 유리).
- confidence: 0.0 ~ 1.0. 헤드라인이 적거나 엇갈리거나 이미 가격에 반영됐을 가능성이 크면 낮게.
  대부분의 경우 0.2~0.5 사이가 정상입니다. 환율은 예측이 어렵다는 점을 반영하세요.
- 금리 결정, 물가 지표, 정부 개입, 지정학 이슈처럼 실제 환율을 움직이는 요인에 무게를 두고
  단순 시황 중계 기사는 가볍게 보세요.
- summary는 한국어 1~2문장, drivers는 핵심 요인 최대 3개(한국어, 짧게)."""

SCHEMA = {
    "type": "object",
    "properties": {
        "outlooks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "currency": {"type": "string", "enum": ["USD", "JPY"]},
                    "score": {"type": "number"},
                    "confidence": {"type": "number"},
                    "summary": {"type": "string"},
                    "drivers": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["currency", "score", "confidence", "summary", "drivers"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["outlooks"],
    "additionalProperties": False,
}


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def analyze(model: str, headlines: dict[str, list[str]], rate_lines: dict[str, str],
            currencies: list[str]) -> dict[str, Outlook]:
    parts = []
    for cur in currencies:
        parts.append(f"## {cur} (현재 {rate_lines.get(cur, '?')})")
        parts += [f"- {h}" for h in headlines.get(cur, [])] or ["- (헤드라인 없음)"]
    parts.append("## 원화/한국 공통")
    parts += [f"- {h}" for h in headlines.get("COMMON", [])] or ["- (헤드라인 없음)"]
    user = (f"분석할 통화: {', '.join(currencies)}\n\n" + "\n".join(parts)
            + "\n\n각 통화의 outlook을 작성하세요.")

    client = anthropic.Anthropic()
    resp = client.beta.messages.create(
        model=model,
        max_tokens=16000,
        system=SYSTEM,
        messages=[{"role": "user", "content": user}],
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",  # 안전 분류기가 거절하면 서버가 다른 모델로 자동 재시도
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError("Claude가 요청을 거절했습니다")
    text = next(b.text for b in resp.content if b.type == "text")
    data = json.loads(text)
    out = {}
    for o in data["outlooks"]:
        out[o["currency"]] = Outlook(
            currency=o["currency"],
            score=_clamp(float(o["score"]), -1, 1),
            confidence=_clamp(float(o["confidence"]), 0, 1),
            summary=o["summary"],
            drivers=list(o["drivers"])[:3],
        )
    return out
