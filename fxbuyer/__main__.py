"""python -m fxbuyer intraday [--no-notify]  — 오늘 환율 수집 + docs/data/fx.json 갱신 + 최저가 알림"""
from __future__ import annotations

import argparse

from . import config, intraday, rates, telegram


def main() -> None:
    p = argparse.ArgumentParser(prog="fxbuyer")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("intraday").add_argument("--no-notify", action="store_true")
    a = p.parse_args()

    cfg = config.load()
    currencies = sorted({g.currency for g in cfg.goals}) or ["USD", "JPY"]
    closes = {}
    for c in currencies:
        try:
            closes[c] = rates.fetch(c, cfg.lookback_days).daily_closes[-cfg.lookback_days:]
        except Exception as e:  # noqa: BLE001
            print(f"[intraday] {c} 120일 데이터 실패: {e}")
    _, msgs = intraday.update(currencies, closes)
    for m in msgs:
        print(m)
        if not a.no_notify:
            telegram.send(m)
    print(f"updated {intraday.OUT}")


if __name__ == "__main__":
    main()
