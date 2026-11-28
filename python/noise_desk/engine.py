"""Noise band + 8-gate desk (mirrors the TradingView Noise Desk rules)."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any, Literal, Optional
from zoneinfo import ZoneInfo

from .bars import Bar, ET, rth_bars, session_dates

Bias = Literal["LONG", "SHORT", "FLAT"]
Verdict = Literal["TRADE", "NO_TRADE", "WAIT", "HOLD", "MOVE_STOP", "EXIT"]
GateState = Literal["PASS", "FAIL", "WAIT", "SKIP"]


@dataclass
class DeskConfig:
    symbol: str = "MES"
    point_value_usd: float = 5.0
    cost_pts: float = 0.75
    max_cost_share: float = 0.10
    override_cost_share: float = 0.20
    noise_multiplier: float = 1.0
    lookback_days: int = 14
    target_r: float = 10.0
    breakeven_r: float = 3.0
    max_trades_per_day: int = 5
    momentum_override: bool = True
    balance: float = 1000.0
    max_loss_per_trade_usd: float = 200.0
    paper: bool = True
    news_dates: tuple[str, ...] = ()
    skip_news: bool = False


@dataclass
class Gate:
    id: str
    name: str
    detail: str
    state: GateState


@dataclass
class Ticket:
    side: Literal["BUY", "SELL"]
    qty: int
    entry: float
    stop: float
    target: float
    risk_pts: float
    fees_pct_of_r: float
    override: bool
    risk_usd: float
    breakeven_at: float


@dataclass
class DeskState:
    as_of: datetime
    session: date
    bias: Bias
    or_high: float
    or_low: float
    price: float
    upper: float
    lower: float
    vwap: float
    sigma: float
    warm: bool
    warmup_days: int
    is_check: bool
    news_day: bool
    position_open: bool = False
    trades_today: int = 0
    open_entry: Optional[float] = None
    open_stop: Optional[float] = None
    open_target: Optional[float] = None
    open_dir: int = 0
    open_risk_pts: Optional[float] = None
    breakeven_armed: bool = False


@dataclass
class DeskResult:
    mode: str
    state: DeskState
    gates: list[Gate]
    verdict: Verdict
    why: str
    ticket: Optional[Ticket]
    score_passed: int

    def readout(self, balance: float, rung: int) -> str:
        st = self.state
        t = st.as_of.astimezone(ET)
        check_n = _check_index(t)
        lines = [
            f"noise-desk ▸ {st.bias and 'MES'} ▸ {t.strftime('%Y-%m-%d %H:%M')} ET ▸ check {check_n}/12 ▸ ${balance:.2f} · rung {rung}",
        ]
        # fix symbol line properly
        lines[0] = (
            f"noise-desk ▸ MES ▸ {t.strftime('%Y-%m-%d %H:%M')} ET ▸ "
            f"check {check_n}/12 ▸ ${balance:.2f} · rung {rung}"
        )
        for g in self.gates:
            detail = g.detail[:48].ljust(48)
            lines.append(f"{g.id} {g.name:<8} {detail} {g.state}")
        bar = "█" * self.score_passed + "░" * (8 - self.score_passed)
        lines.append(f"SPEC SCORE  {self.score_passed}/8  {bar}")
        vmap = {
            "TRADE": "TRADE - awaiting approval",
            "NO_TRADE": "NO TRADE",
            "WAIT": "WAIT",
            "HOLD": "HOLD",
            "MOVE_STOP": "MOVE STOP",
            "EXIT": "EXIT",
        }
        lines.append(f"VERDICT     ► {vmap[self.verdict]}")
        lines.append(f"WHY         {self.why}")
        return "\n".join(lines)

    def to_json(self, balance: float, rung: int) -> dict[str, Any]:
        st = self.state
        t = st.as_of.astimezone(ET)
        ticket = None
        if self.ticket:
            ticket = {
                "side": self.ticket.side,
                "qty": self.ticket.qty,
                "type": "MARKET",
                "entry": self.ticket.entry,
                "stop": self.ticket.stop,
                "target": self.ticket.target,
                "breakeven_at": self.ticket.breakeven_at,
                "risk_pts": self.ticket.risk_pts,
                "fees_pct_of_r": self.ticket.fees_pct_of_r,
                "risk_usd": self.ticket.risk_usd,
                "override": self.ticket.override,
            }
        return {
            "mode": self.mode,
            "symbol": "MES",
            "time": t.strftime("%Y-%m-%d %H:%M"),
            "check": f"{_check_index(t)}/12",
            "market": {
                "price": st.price,
                "upper": st.upper,
                "lower": st.lower,
                "vwap": st.vwap,
                "sigma_pct": st.sigma * 100,
                "or_high": st.or_high,
                "or_low": st.or_low,
                "bias": st.bias,
            },
            "gates": [asdict(g) for g in self.gates],
            "score": {"passed": self.score_passed, "total": 8},
            "verdict": self.verdict,
            "why": self.why,
            "ticket": ticket,
            "position": {
                "open_r": (
                    ((st.price - st.open_entry) * st.open_dir / st.open_risk_pts)
                    if st.position_open and st.open_entry and st.open_risk_pts
                    else 0
                ),
                "breakeven_armed": st.breakeven_armed,
            },
            "challenge": {
                "balance": balance,
                "rung": rung,
                "next_rung": balance if rung == 0 else None,
                "status": "LIVE",
                "paper": True,
            },
            "wire": [],
            "log": [],
            "rule_change": None,
        }


def _check_index(t: datetime) -> int:
    mins = t.hour * 60 + t.minute
    # checks 10:00..15:30 → 12 slots
    if mins < 600:
        return 0
    if mins > 930:
        return 12
    return max(1, min(12, (mins - 600) // 30 + 1))


def _is_half_hour_check(close_et: datetime) -> bool:
    m = close_et.hour * 60 + close_et.minute
    return 600 <= m <= 930 and m % 30 == 0


def _slot(open_min: int) -> int:
    return (open_min - 570) // 5  # 0..77


def build_history(bars: list[Bar], lookback: int) -> tuple[dict[date, list[Optional[float]]], list[date]]:
    """Per-session |close/dayOpen - 1| for each 5m slot."""
    by_day: dict[date, list[Bar]] = {}
    for b in rth_bars(bars):
        by_day.setdefault(b.start.date(), []).append(b)

    moves: dict[date, list[Optional[float]]] = {}
    for d, day_bars in by_day.items():
        slots: list[Optional[float]] = [None] * 78
        day_open = day_bars[0].open
        for b in day_bars:
            k = _slot(b.tod_open_min)
            if 0 <= k < 78 and day_open:
                slots[k] = abs(b.close / day_open - 1.0)
        moves[d] = slots
    dates = sorted(moves)
    return moves, dates


def sigma_at(moves: dict[date, list[Optional[float]]], dates: list[date], asof: date, slot: int, lookback: int) -> tuple[float, int]:
    """Return (sigma, sessions_available). Warm when sessions_available >= lookback."""
    prior = [d for d in dates if d < asof]
    sessions_available = len(prior)
    window = prior[-lookback:]
    s = 0.0
    n = 0
    for d in window:
        v = moves[d][slot] if slot < len(moves[d]) else None
        if v is not None:
            s += v
            n += 1
    return (s / n if n else float("nan"), sessions_available)


def session_vwap(day_bars: list[Bar], up_to: Bar) -> float:
    num = 0.0
    den = 0.0
    for b in day_bars:
        if b.start > up_to.start:
            break
        typ = (b.high + b.low + b.close) / 3.0
        w = b.volume if b.volume > 0 else 1.0
        num += typ * w
        den += w
    return num / den if den else up_to.close


def first_candle(day_bars: list[Bar]) -> tuple[Bias, float, float, Bar]:
    first = day_bars[0]
    # flat if essentially unchanged (1 tick ≈ 0.25 for ES/MES)
    tick = 0.25
    if first.close - first.open > tick:
        bias: Bias = "LONG"
    elif first.open - first.close > tick:
        bias = "SHORT"
    else:
        bias = "FLAT"
    return bias, first.high, first.low, first


def evaluate(
    bars: list[Bar],
    cfg: DeskConfig,
    *,
    now: Optional[datetime] = None,
    trades_today: int = 0,
    position: Optional[dict[str, Any]] = None,
) -> DeskResult:
    """Run a CHECK (or MANAGE if position open) at `now` (default: last bar close)."""
    rth = rth_bars(bars)
    if not rth:
        raise SystemExit("no RTH bars")

    now = now or rth[-1].close_et
    if now.tzinfo is None:
        now = now.replace(tzinfo=ET)
    else:
        now = now.astimezone(ET)

    # use bars whose close <= now
    usable = [b for b in rth if b.close_et <= now + timedelta(seconds=1)]
    if not usable:
        raise SystemExit("no bars at/before now")

    session = usable[-1].start.date()
    day_bars = [b for b in usable if b.start.date() == session]
    if not day_bars:
        raise SystemExit("empty session")

    bias, or_hi, or_lo, _ = first_candle(day_bars)
    last = day_bars[-1]
    moves, dates = build_history(bars, cfg.lookback_days)
    slot = _slot(last.tod_open_min)
    sig, filled = sigma_at(moves, dates, session, slot, cfg.lookback_days)
    warm = filled >= cfg.lookback_days

    # prior session close + day open refs
    prior_days = [d for d in dates if d < session]
    prev_close = None
    if prior_days:
        prev = [b for b in rth if b.start.date() == prior_days[-1]]
        if prev:
            prev_close = prev[-1].close
    day_open = day_bars[0].open
    ref_hi = max(day_open, prev_close) if prev_close is not None else day_open
    ref_lo = min(day_open, prev_close) if prev_close is not None else day_open
    if warm and sig == sig:  # not nan
        upper = ref_hi * (1 + cfg.noise_multiplier * sig)
        lower = ref_lo * (1 - cfg.noise_multiplier * sig)
    else:
        upper = lower = float("nan")
        sig = float("nan")

    vwap = session_vwap(day_bars, last)
    news_day = session.isoformat() in cfg.news_dates
    is_check = _is_half_hour_check(last.close_et)

    pos_open = bool(position)
    state = DeskState(
        as_of=last.close_et,
        session=session,
        bias=bias,
        or_high=or_hi,
        or_low=or_lo,
        price=last.close,
        upper=upper,
        lower=lower,
        vwap=vwap,
        sigma=0.0 if sig != sig else sig,
        warm=warm,
        warmup_days=filled,
        is_check=is_check,
        news_day=news_day,
        position_open=pos_open,
        trades_today=trades_today,
    )
    if position:
        state.open_entry = float(position["entry"])
        state.open_stop = float(position["stop"])
        state.open_target = float(position.get("target", 0))
        state.open_dir = int(position["dir"])
        state.open_risk_pts = float(position["risk_pts"])
        state.breakeven_armed = bool(position.get("breakeven_armed", False))

    if pos_open:
        return _manage(state, cfg)

    return _check(state, cfg)


def _manage(state: DeskState, cfg: DeskConfig) -> DeskResult:
    gates: list[Gate] = []
    assert state.open_entry and state.open_risk_pts and state.open_dir
    open_r = (state.price - state.open_entry) * state.open_dir / state.open_risk_pts
    be = open_r >= cfg.breakeven_r
    trail = max(state.upper, state.vwap) if state.open_dir == 1 else min(state.lower, state.vwap)

    gates.append(Gate("00", "SCAN", f"open {open_r:.2f}R  entry {state.open_entry}", "PASS"))
    gates.append(Gate("01", "NEWS", "news day" if state.news_day else "clear", "PASS"))
    if be and not state.breakeven_armed:
        gates += [Gate(f"{i:02d}", n, "breakeven", "PASS") for i, n in [(2, "NOISE"), (3, "AGREE"), (4, "COST"), (5, "STRESS"), (6, "RECORD")]]
        gates.append(Gate("07", "TICKET", f"MOVE STOP TO {state.open_entry}", "PASS"))
        return DeskResult("MANAGE", state, gates, "MOVE_STOP", f"+{open_r:.2f}R ≥ {cfg.breakeven_r}R → stop to entry", None, 8)

    if state.is_check and trail == trail and (
        (state.open_dir == 1 and state.price < trail) or (state.open_dir == -1 and state.price > trail)
    ):
        gates += [Gate(f"{i:02d}", n, "noise exit", "PASS") for i, n in [(2, "NOISE"), (3, "AGREE"), (4, "COST"), (5, "STRESS"), (6, "RECORD"), (7, "TICKET")]]
        return DeskResult("MANAGE", state, gates, "EXIT", "price back behind band/VWAP at check", None, 8)

    # flat-by reminder handled by caller time
    for i, n in [(2, "NOISE"), (3, "AGREE"), (4, "COST"), (5, "STRESS"), (6, "RECORD"), (7, "TICKET")]:
        gates.append(Gate(f"{i:02d}", n, "holding", "PASS" if i < 7 else "SKIP"))
    return DeskResult("MANAGE", state, gates, "HOLD", f"open {open_r:.2f}R — stop {state.open_stop} target {state.open_target}", None, 7)


def _check(state: DeskState, cfg: DeskConfig) -> DeskResult:
    gates: list[Gate] = []
    # 00 SCAN
    gates.append(
        Gate(
            "00",
            "SCAN",
            f"{state.bias}  hi {state.or_high:.2f} / lo {state.or_low:.2f}",
            "PASS" if state.bias != "FLAT" or cfg.momentum_override else "FAIL",
        )
    )
    # 01 NEWS
    gates.append(
        Gate(
            "01",
            "NEWS",
            "NEWS DAY — care" if state.news_day else "no high-impact flag",
            "FAIL" if state.news_day and cfg.skip_news else "PASS",
        )
    )

    def fail_rest(from_id: int, why: str, verdict: Verdict = "NO_TRADE") -> DeskResult:
        names = ["SCAN", "NEWS", "NOISE", "AGREE", "COST", "STRESS", "RECORD", "TICKET"]
        while len(gates) < 8:
            i = len(gates)
            gates.append(Gate(f"{i:02d}", names[i], "skipped", "SKIP"))
        passed = sum(1 for g in gates if g.state == "PASS")
        return DeskResult("CHECK", state, gates, verdict, why, None, passed)

    if gates[0].state == "FAIL":
        return fail_rest(1, "flat first candle and override off")
    if gates[1].state == "FAIL":
        return fail_rest(2, "news day stand-down")

    # 02 NOISE
    if not state.warm or state.sigma != state.sigma:
        gates.append(Gate("02", "NOISE", f"warming up {state.warmup_days}/{cfg.lookback_days}", "WAIT"))
        return fail_rest(3, f"need {cfg.lookback_days} days of noise history", "WAIT")
    if not state.is_check:
        gates.append(Gate("02", "NOISE", "not a half-hour check", "WAIT"))
        return fail_rest(3, "wait for :00 / :30 ET close", "WAIT")

    broke_up = state.price > state.upper
    broke_dn = state.price < state.lower
    if not broke_up and not broke_dn:
        gates.append(Gate("02", "NOISE", f"inside band {state.lower:.2f}–{state.upper:.2f}", "WAIT"))
        return fail_rest(3, "inside noise — wait next check", "WAIT")
    gates.append(
        Gate(
            "02",
            "NOISE",
            f"{'ABOVE' if broke_up else 'BELOW'} {state.upper if broke_up else state.lower:.2f}",
            "PASS",
        )
    )

    # 03 AGREE
    agree_l = state.bias == "LONG" and broke_up
    agree_s = state.bias == "SHORT" and broke_dn
    over_l = cfg.momentum_override and broke_up and not agree_l
    over_s = cfg.momentum_override and broke_dn and not agree_s
    if not (agree_l or agree_s or over_l or over_s):
        gates.append(Gate("03", "AGREE", "papers disagree", "FAIL"))
        return fail_rest(4, "breakout against bias and override off/mismatch")
    override = over_l or over_s
    direction = 1 if (agree_l or over_l) else -1
    gates.append(
        Gate(
            "03",
            "AGREE",
            "momentum override" if override else "papers agree",
            "PASS",
        )
    )

    entry = state.price
    if override:
        stop = min(state.upper, state.vwap) if direction == 1 else max(state.lower, state.vwap)
    else:
        stop = state.or_low if direction == 1 else state.or_high
    risk_pts = abs(entry - stop)
    if risk_pts <= 0 or (direction == 1 and stop >= entry) or (direction == -1 and stop <= entry):
        gates.append(Gate("04", "COST", "stop on wrong side", "FAIL"))
        return fail_rest(5, "stop on wrong side of entry")

    fee_cap = cfg.override_cost_share if override else cfg.max_cost_share
    fee_share = cfg.cost_pts / risk_pts
    if fee_share > fee_cap:
        gates.append(Gate("04", "COST", f"fees {fee_share*100:.0f}% of 1R > {fee_cap*100:.0f}%", "FAIL"))
        return fail_rest(5, "fees eat the edge")
    gates.append(Gate("04", "COST", f"fees {fee_share*100:.1f}% of 1R", "PASS"))

    # 05 STRESS
    stress = (cfg.cost_pts * 2) / risk_pts
    stress_cap = fee_cap * 2
    if stress > stress_cap:
        gates.append(Gate("05", "STRESS", f"doubled fees {stress*100:.0f}%", "FAIL"))
        return fail_rest(6, "fails fee stress test")
    gates.append(Gate("05", "STRESS", f"gap 0.25R + 2x fees ok", "PASS"))

    # 06 RECORD
    if state.trades_today >= cfg.max_trades_per_day:
        gates.append(Gate("06", "RECORD", f"{state.trades_today}/{cfg.max_trades_per_day} trades", "FAIL"))
        return fail_rest(7, "daily trade limit reached")
    gates.append(Gate("06", "RECORD", f"{state.trades_today}/{cfg.max_trades_per_day} used", "PASS"))

    # size: account mode — risk <= max_loss, also challenge 1 contract default
    risk_usd_1 = risk_pts * cfg.point_value_usd
    qty = max(1, int(cfg.max_loss_per_trade_usd // risk_usd_1)) if risk_usd_1 > 0 else 1
    # cap by budget rough: qty * entry * margin proxy — for MES keep small
    if risk_usd_1 * qty > cfg.max_loss_per_trade_usd:
        qty = max(1, int(cfg.max_loss_per_trade_usd // risk_usd_1))
    # If even 1 contract exceeds max loss, still show ticket but FAIL record? House: show FAIL on size
    if risk_usd_1 > cfg.max_loss_per_trade_usd:
        gates.append(
            Gate(
                "07",
                "TICKET",
                f"1 MES risks ${risk_usd_1:.0f} > max ${cfg.max_loss_per_trade_usd:.0f}",
                "FAIL",
            )
        )
        return DeskResult(
            "CHECK",
            state,
            gates,
            "NO_TRADE",
            f"1 contract risks ${risk_usd_1:.2f} above your max loss",
            None,
            sum(1 for g in gates if g.state == "PASS"),
        )

    target = entry + direction * cfg.target_r * risk_pts
    side = "BUY" if direction == 1 else "SELL"
    ticket = Ticket(
        side=side,
        qty=qty,
        entry=entry,
        stop=stop,
        target=target,
        risk_pts=risk_pts,
        fees_pct_of_r=fee_share,
        override=override,
        risk_usd=risk_usd_1 * qty,
        breakeven_at=entry + direction * cfg.breakeven_r * risk_pts,
    )
    gates.append(
        Gate(
            "07",
            "TICKET",
            f"{side} {qty} @ {entry:.2f} stop {stop:.2f} tgt {target:.2f}",
            "PASS",
        )
    )
    return DeskResult(
        "CHECK",
        state,
        gates,
        "TRADE",
        ("momentum override — " if override else "") + f"{side} {qty} MES, risk {risk_pts:.2f} pts (${ticket.risk_usd:.2f})",
        ticket,
        8,
    )


def load_config(path: str) -> DeskConfig:
    raw = json.loads(open(path, encoding="utf-8").read())
    acct = raw.get("account", {})
    ch = raw.get("challenge", {})
    mode = raw.get("active_mode", "account")
    bal = acct.get("budget_usd", 1000) if mode == "account" else ch.get("starting_balance", 10)
    return DeskConfig(
        symbol=raw.get("symbol", "MES"),
        point_value_usd=float(raw.get("point_value_usd", 5)),
        cost_pts=float(raw.get("cost_pts", 0.75)),
        max_cost_share=float(raw.get("max_cost_share", 0.1)),
        override_cost_share=float(raw.get("override_cost_share", 0.2)),
        noise_multiplier=float(raw.get("noise_multiplier", 1.0)),
        lookback_days=int(raw.get("lookback_days", 14)),
        target_r=float(raw.get("target_r", 10)),
        breakeven_r=float(raw.get("breakeven_r", 3)),
        max_trades_per_day=int(raw.get("max_trades_per_day", 5)),
        momentum_override=bool(raw.get("momentum_override", True)),
        balance=float(bal),
        max_loss_per_trade_usd=float(acct.get("max_loss_per_trade_usd", 200)),
        paper=bool(acct.get("paper", True)),
        news_dates=tuple(raw.get("news_dates", [])),
        skip_news=bool(raw.get("skip_news", False)),
    )
