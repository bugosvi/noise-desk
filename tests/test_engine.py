"""Offline unit tests for Noise Desk gates."""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from noise_desk.bars import Bar
from noise_desk.engine import DeskConfig, evaluate

ET = ZoneInfo("America/New_York")


def _day(session: str, opens: list[tuple[str, float, float, float, float]]) -> list[Bar]:
    """Build RTH bars for one day. opens: (HH:MM, o,h,l,c)."""
    d = datetime.strptime(session, "%Y-%m-%d").date()
    bars = []
    for hm, o, h, l, c in opens:
        hh, mm = map(int, hm.split(":"))
        start = datetime(d.year, d.month, d.day, hh, mm, tzinfo=ET)
        bars.append(Bar(start=start, open=o, high=h, low=l, close=c, volume=1000))
    return bars


def _history_flat(n_sessions: int = 14, base: float = 5000.0) -> list[Bar]:
    """Synthetic quiet history so sigma is small but warm."""
    bars: list[Bar] = []
    d = datetime(2026, 10, 1, tzinfo=ET).date()
    made = 0
    while made < n_sessions:
        if d.weekday() < 5:
            px = base
            for i in range(78):
                m = 570 + i * 5
                hh, mm = divmod(m, 60)
                o = px
                c = px * (1 + 0.0002 * ((i % 7) - 3))
                bars.append(
                    Bar(
                        start=datetime(d.year, d.month, d.day, hh, mm, tzinfo=ET),
                        open=o,
                        high=max(o, c) * 1.0001,
                        low=min(o, c) * 0.9999,
                        close=c,
                        volume=1000,
                    )
                )
                px = c
            made += 1
        d += timedelta(days=1)
    return bars


class EngineTests(unittest.TestCase):
    def test_inside_noise_is_wait(self):
        hist = _history_flat(14)
        last_day = hist[-1].start.date()
        # next weekday after history
        d = last_day + timedelta(days=1)
        while d.weekday() >= 5:
            d += timedelta(days=1)
        day = []
        px = 5000.0
        for i in range(18):  # through 10:55 open → 11:00 close check
            m = 570 + i * 5
            hh, mm = divmod(m, 60)
            # flat green first candle then stay near open
            if i == 0:
                o, c = px, px + 2
            else:
                o, c = px, px + 0.1
            day.append(
                Bar(
                    start=datetime(d.year, d.month, d.day, hh, mm, tzinfo=ET),
                    open=o,
                    high=max(o, c) + 0.25,
                    low=min(o, c) - 0.25,
                    close=c,
                    volume=1000,
                )
            )
            px = c
        cfg = DeskConfig(lookback_days=14, max_loss_per_trade_usd=99999)
        res = evaluate(hist + day, cfg, now=day[-1].close_et)
        self.assertEqual(res.verdict, "WAIT")
        self.assertTrue(any(g.id == "02" and g.state == "WAIT" for g in res.gates))

    def test_breakout_long_trade(self):
        hist = _history_flat(14, base=5000.0)
        last_day = hist[-1].start.date()
        d = last_day + timedelta(days=1)
        while d.weekday() >= 5:
            d += timedelta(days=1)
        # huge breakout above tiny sigma band
        day = []
        for i in range(12):  # last bar open 10:25 close 10:30
            m = 570 + i * 5
            hh, mm = divmod(m, 60)
            if i == 0:
                o, c = 5000.0, 5005.0  # green first candle
                h, l = 5006.0, 4999.0
            else:
                o = 5005.0 + i
                c = 5200.0 if i == 11 else o + 1
                h, l = c + 1, o - 1
            day.append(
                Bar(
                    start=datetime(d.year, d.month, d.day, hh, mm, tzinfo=ET),
                    open=o,
                    high=h,
                    low=l,
                    close=c,
                    volume=1000,
                )
            )
        cfg = DeskConfig(lookback_days=14, max_loss_per_trade_usd=99999, cost_pts=0.75)
        res = evaluate(hist + day, cfg, now=day[-1].close_et)
        self.assertEqual(res.verdict, "TRADE", res.why)
        self.assertIsNotNone(res.ticket)
        self.assertEqual(res.ticket.side, "BUY")
        self.assertEqual(res.score_passed, 8)


if __name__ == "__main__":
    unittest.main()
