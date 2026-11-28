#!/usr/bin/env python3
"""CLI: run a Noise Desk half-hour check (paper-first)."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .bars import ET, fetch_yahoo_5m, load_offline_json
from .engine import evaluate, load_config


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Noise Desk check — 8 gates, paper-first")
    p.add_argument("--config", default="config/default.json")
    p.add_argument("--symbol", default=None, help="Yahoo symbol override (default from config yahoo_symbol)")
    p.add_argument("--offline", default=None, help="JSON bars fixture instead of Yahoo")
    p.add_argument("--now", default=None, help='Pin clock, e.g. "2026-10-19 10:30" New York')
    p.add_argument("--trades-today", type=int, default=0)
    p.add_argument("--position", default=None, help="JSON file with open position")
    p.add_argument("--json", action="store_true")
    p.add_argument("--days", type=int, default=20)
    args = p.parse_args(argv)

    root = Path(__file__).resolve().parents[2]
    cfg_path = Path(args.config)
    if not cfg_path.is_file():
        cfg_path = root / args.config
    cfg = load_config(str(cfg_path))

    raw_cfg = json.loads(cfg_path.read_text())
    yahoo = args.symbol or raw_cfg.get("yahoo_symbol", "ES=F")

    if args.offline:
        bars = load_offline_json(args.offline)
    else:
        print(f"Fetching {yahoo} 5m bars…", file=sys.stderr)
        bars = fetch_yahoo_5m(yahoo, days=args.days)
        print(f"Got {len(bars)} bars.", file=sys.stderr)

    now = None
    if args.now:
        now = datetime.strptime(args.now, "%Y-%m-%d %H:%M").replace(tzinfo=ET)

    position = None
    if args.position:
        position = json.loads(Path(args.position).read_text())

    result = evaluate(bars, cfg, now=now, trades_today=args.trades_today, position=position)
    balance = cfg.balance
    rung = 0
    if balance >= 10:
        # rough rung vs $10 challenge baseline when in challenge mode
        import math

        if balance >= 10:
            rung = max(0, int(math.floor(math.log(max(balance, 1) / 10) / math.log(2))))

    readout = result.readout(balance, rung)
    payload = result.to_json(balance, rung)

    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(readout)
        print()
        print(json.dumps(payload, indent=2))
        if result.verdict == "TRADE" and result.ticket:
            t = result.ticket
            print()
            print(
                f"Approve? Paper only: {t.side} {t.qty} MES at market, "
                f"Stop Loss {t.stop:.2f}, Take Profit {t.target:.2f} "
                f"(risk {t.risk_pts:.2f} pts / ${t.risk_usd:.2f})."
            )
            print("You place every order. Not financial advice.")
    return 0 if result.verdict in ("TRADE", "WAIT", "HOLD", "NO_TRADE", "MOVE_STOP", "EXIT") else 1


if __name__ == "__main__":
    raise SystemExit(main())
