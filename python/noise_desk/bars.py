"""Fetch and normalize 5-minute RTH bars (Yahoo Finance chart API)."""

from __future__ import annotations

import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
UA = "NoiseDesk/0.1 (paper; research; contact via repo issues)"


@dataclass(frozen=True)
class Bar:
    start: datetime  # ET-aware, bar open
    open: float
    high: float
    low: float
    close: float
    volume: float

    @property
    def close_et(self) -> datetime:
        return self.start + timedelta(minutes=5)

    @property
    def tod_open_min(self) -> int:
        return self.start.hour * 60 + self.start.minute


def _get_json(url: str, pause: float = 0.35) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        if e.code == 429:
            time.sleep(2.0)
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode())
        else:
            raise
    time.sleep(pause)
    return data


def fetch_yahoo_5m(symbol: str, days: int = 20) -> list[Bar]:
    """Download ~`days` of 5m bars. Yahoo caps intraday history (~60d for 5m)."""
    params = urllib.parse.urlencode(
        {"range": f"{max(days, 5)}d", "interval": "5m", "includePrePost": "false"}
    )
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}?{params}"
    payload = _get_json(url)
    result = payload["chart"]["result"][0]
    ts = result["timestamp"]
    q = result["indicators"]["quote"][0]
    bars: list[Bar] = []
    for i, t in enumerate(ts):
        o, h, l, c, v = q["open"][i], q["high"][i], q["low"][i], q["close"][i], q["volume"][i]
        if any(x is None or (isinstance(x, float) and math.isnan(x)) for x in (o, h, l, c)):
            continue
        start = datetime.fromtimestamp(t, tz=timezone.utc).astimezone(ET)
        bars.append(Bar(start=start, open=float(o), high=float(h), low=float(l), close=float(c), volume=float(v or 0)))
    return bars


def load_offline_json(path: str) -> list[Bar]:
    raw = json.loads(open(path, encoding="utf-8").read())
    bars: list[Bar] = []
    for row in raw:
        start = datetime.fromisoformat(row["start"])
        if start.tzinfo is None:
            start = start.replace(tzinfo=ET)
        else:
            start = start.astimezone(ET)
        bars.append(
            Bar(
                start=start,
                open=float(row["open"]),
                high=float(row["high"]),
                low=float(row["low"]),
                close=float(row["close"]),
                volume=float(row.get("volume", 0)),
            )
        )
    return bars


def rth_bars(bars: list[Bar]) -> list[Bar]:
    """Regular session bars whose open is in [09:30, 15:55) ET."""
    out = []
    for b in bars:
        m = b.tod_open_min
        if 570 <= m < 960:  # 09:30–15:55
            out.append(b)
    return out


def session_dates(bars: list[Bar]) -> list[date]:
    seen: list[date] = []
    for b in rth_bars(bars):
        d = b.start.date()
        if not seen or seen[-1] != d:
            seen.append(d)
    return seen
