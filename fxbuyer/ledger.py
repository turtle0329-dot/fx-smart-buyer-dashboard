"""매수 기록(purchases.csv)과 실행 상태(state.json)."""
from __future__ import annotations

import csv
import datetime as dt
import json
from dataclasses import dataclass

import os
from pathlib import Path

from .config import ROOT

# 개인 기록은 공개 저장소 밖(서버: /var/lib/fx-live)에 둔다
DATA = Path(os.environ.get("FX_STATE_DIR", ROOT / "private"))
PURCHASES = DATA / "purchases.csv"
STATE = DATA / "state.json"
FIELDS = ["date", "goal", "currency", "foreign_amount", "rate", "krw"]


@dataclass
class Purchase:
    date: dt.date
    goal: str
    currency: str
    foreign_amount: float
    rate: float  # 1단위당 원화
    krw: float


def load_purchases() -> list[Purchase]:
    if not PURCHASES.exists():
        return []
    with PURCHASES.open(encoding="utf-8") as f:
        return [Purchase(dt.date.fromisoformat(r["date"]), r["goal"], r["currency"],
                         float(r["foreign_amount"]), float(r["rate"]), float(r["krw"]))
                for r in csv.DictReader(f)]


def add_purchase(p: Purchase) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    new = not PURCHASES.exists()
    with PURCHASES.open("a", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(FIELDS)
        w.writerow([p.date.isoformat(), p.goal, p.currency, p.foreign_amount, p.rate, round(p.krw)])


def totals(purchases: list[Purchase], goal: str, today: dt.date) -> dict:
    mine = [p for p in purchases if p.goal == goal]
    week_start = today - dt.timedelta(days=today.weekday())
    foreign = sum(p.foreign_amount for p in mine)
    krw = sum(p.krw for p in mine)
    return {
        "foreign": foreign,
        "krw": krw,
        "krw_this_week": sum(p.krw for p in mine if p.date >= week_start),
        "foreign_this_week": sum(p.foreign_amount for p in mine if p.date >= week_start),
        "avg_rate": krw / foreign if foreign else None,
    }


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_state(state: dict) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(STATE)
