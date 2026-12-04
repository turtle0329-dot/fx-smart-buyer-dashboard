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
SALES = DATA / "sales.csv"  # 외화를 원화로 판 기록 (환전 계획의 원금 계산과는 따로)
SALE_FIELDS = ["date", "currency", "foreign_amount", "rate", "krw"]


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


def remove_purchase(when: dt.date, currency: str, foreign: float, rate: float) -> bool:
    """같은 날·통화·금액·환율(±0.1%)인 기록 하나를 지운다 (자동 기록 되돌리기용)."""
    ps = load_purchases()
    for i in range(len(ps) - 1, -1, -1):
        p = ps[i]
        if (p.date == when and p.currency == currency and abs(p.foreign_amount - foreign) < 1e-6
                and abs(p.rate - rate) <= rate * 0.001):
            del ps[i]
            DATA.mkdir(parents=True, exist_ok=True)
            tmp = PURCHASES.with_suffix(".tmp")
            with tmp.open("w", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow(FIELDS)
                for q in ps:
                    w.writerow([q.date.isoformat(), q.goal, q.currency, q.foreign_amount, q.rate, round(q.krw)])
            tmp.replace(PURCHASES)
            return True
    return False


@dataclass
class Sale:
    date: dt.date
    currency: str
    foreign_amount: float
    rate: float  # 1단위당 원화
    krw: float   # 받은 원화


def load_sales() -> list[Sale]:
    if not SALES.exists():
        return []
    with SALES.open(encoding="utf-8") as f:
        return [Sale(dt.date.fromisoformat(r["date"]), r["currency"], float(r["foreign_amount"]),
                     float(r["rate"]), float(r["krw"])) for r in csv.DictReader(f)]


def add_sale(s: Sale) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    new = not SALES.exists()
    with SALES.open("a", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(SALE_FIELDS)
        w.writerow([s.date.isoformat(), s.currency, s.foreign_amount, s.rate, round(s.krw)])


def remove_sale(when: dt.date, currency: str, foreign: float, rate: float) -> bool:
    ss = load_sales()
    for i in range(len(ss) - 1, -1, -1):
        x = ss[i]
        if (x.date == when and x.currency == currency and abs(x.foreign_amount - foreign) < 1e-6
                and abs(x.rate - rate) <= rate * 0.001):
            del ss[i]
            tmp = SALES.with_suffix(".tmp")
            with tmp.open("w", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow(SALE_FIELDS)
                for y in ss:
                    w.writerow([y.date.isoformat(), y.currency, y.foreign_amount, y.rate, round(y.krw)])
            tmp.replace(SALES)
            return True
    return False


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
