# Noise Desk

A paper-first **day-trading desk** that mirrors the [Green Giraff3 / Nightly Tea “Claude’s $10 Day-Trading Desk”](https://nightlytea.beehiiv.com/p/claude-day-trading-desk) setup — including the **TradingView indicator**, the **8-gate desk prompt**, the **spider dashboard**, and a **Python checker** you can run without Claude Desktop.

Not financial advice. Futures can lose more than you deposit. You place every order.

## What’s in the box

| Path | What |
| --- | --- |
| `tradingview/noise_desk.pine` | Noise Desk Pine v6 strategy (MES/ES 5m) |
| `prompts/desk.raw.txt` | Full 8-gate desk prompt |
| `prompts/spotter.raw.txt` | 30-minute screen-spotter prompt (Claude Desktop) |
| `spider/` | Spider dashboard (open `index.html`) |
| `python/noise_desk/` | Half-hour checker + gates (Yahoo `ES=F` by default) |
| `config/default.json` | Account mode: $1000 / $200 max loss / paper |

Strategy in one line: first 5-minute candle sets bias; trade only on a half-hour close outside the 14-day noise band; target 10R; move stop to entry at +3R; flat by 15:55 ET.

Based on Zarattini & Aziz (2023) and Barbon, Aziz & Zarattini (2024), plus the house rules from the public write-up.

## Quick start

### 1. TradingView indicator

1. Open [TradingView](https://www.tradingview.com) → chart `MES1!` → **5 minutes**.
2. Pine Editor → paste `tradingview/noise_desk.pine` → Save → Add to chart.
3. Connect **Paper Trading**. The script draws the band and prints the panel Claude (or you) reads.

### 2. Python checker (no computer-use required)

```bash
cd noise-desk
python3 -m python.noise_desk --config config/default.json
# or:
PYTHONPATH=python python3 -m noise_desk --config config/default.json
```

Pin a clock (New York):

```bash
PYTHONPATH=python python3 -m noise_desk --now "2026-10-22 11:00" --json
```

Offline fixture:

```bash
PYTHONPATH=python python3 -m noise_desk --offline tests/fixtures/es_5m.json
```

### 3. Spider dashboard

```bash
cd spider && python3 -m http.server 8765
# open http://127.0.0.1:8765
```

Paste a desk JSON reply (from the Python checker or Claude) → **Render pasted reply**.  
**approve · copy order** only copies text — it never sends an order.

### 4. Optional: Claude Desktop phone pings

Use `prompts/spotter.raw.txt` as a scheduled task (weekdays :12 and :42 ET for free delayed CME data), with TradingView visible. See the original guide for computer-use setup.

## Account mode vs $10 challenge

`config/default.json` defaults to **account** mode (`budget_usd: 1000`, `max_loss_per_trade_usd: 200`, `paper: true`).  
Set `"active_mode": "challenge"` and use the challenge block to mimic the $10 doubling ledger on the panel.

If one MES contract’s stop risk exceeds your max loss, the Python desk returns **NO TRADE**.

## Tests

```bash
cd noise-desk
PYTHONPATH=python python3 -m unittest discover -s tests -v
```

## Safety

- Paper trade first. One month of YouTube results is not a proof of edge.
- Always attach the stop. The public challenge blew up after skipping it overnight.
- Claude / this repo only compute signals. **You** approve and place.
- Not financial advice.

## Credits

- Public desk write-up: [nightlytea.beehiiv.com/p/claude-day-trading-desk](https://nightlytea.beehiiv.com/p/claude-day-trading-desk) (Green Giraff3)
- Papers cited there: Zarattini & Aziz (2023); Barbon, Aziz & Zarattini (2024), SFI N°24-97

MIT — see `LICENSE`.
