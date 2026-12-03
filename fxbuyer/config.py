"""설정 로드."""
from __future__ import annotations

import datetime as dt
import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CURRENCIES = ("USD", "JPY")


@dataclass
class Goal:
    name: str
    type: str  # "travel" | "invest"
    currency: str
    target_foreign: float | None = None
    deadline: dt.date | None = None
    monthly_krw: float | None = None
    target_krw: float | None = None  # 여행: 원화 예산으로 목표를 정할 때


@dataclass
class Config:
    model: str = "claude-opus-5-5"
    briefing_model: str = "gemini-flash-latest"   # AI 브리핑 모델 (GEMINI_API_KEY 있을 때)
    news_mode: str = "free"   # free: 무료(지표+키워드) · claude: Claude 뉴스 분석(키 필요, 유료)
    news_weight: float = 0.35
    lookback_days: int = 120
    goals: list[Goal] = field(default_factory=list)
    weekly_digest_weekday: int = 0
    move_alert_pct: float = 1.0


def _load_dotenv() -> None:
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            if v.strip():
                os.environ.setdefault(k.strip(), v.strip())


def load(path: Path | None = None) -> Config:
    _load_dotenv()
    path = path or Path(os.environ.get("FX_CONFIG", ROOT / "config.yaml"))
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    goals = []
    for g in raw.get("goals", []):
        cur = str(g["currency"]).upper()
        if cur not in CURRENCIES:
            raise ValueError(f"지원하지 않는 통화: {cur}")
        if g["type"] not in ("travel", "invest"):
            raise ValueError(f"goal type은 travel/invest 중 하나: {g['type']}")
        deadline = g.get("deadline")
        if isinstance(deadline, str):
            deadline = dt.date.fromisoformat(deadline)
        goals.append(Goal(
            name=g["name"], type=g["type"], currency=cur,
            target_foreign=g.get("target_foreign"), deadline=deadline,
            monthly_krw=g.get("monthly_krw"), target_krw=g.get("target_krw"),
        ))
    n = raw.get("notify", {}) or {}
    return Config(
        model=raw.get("model", "claude-opus-5-5"),
        news_mode=str(raw.get("news_mode", "free")).lower(),
        briefing_model=str(raw.get("briefing_model", "gemini-flash-latest")),
        news_weight=float(raw.get("news_weight", 0.35)),
        lookback_days=int(raw.get("lookback_days", 120)),
        goals=goals,
        weekly_digest_weekday=int(n.get("weekly_digest_weekday", 0)),
        move_alert_pct=float(n.get("move_alert_pct", 1.0)),
    )
