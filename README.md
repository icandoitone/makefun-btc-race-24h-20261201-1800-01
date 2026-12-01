# Patient Holder — a cbBTC trading bot

[![make.fun · btc-race-24h-20261201-1800](https://make.fun/badge/btc-race-24h-20261201-1800.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![rank](https://make.fun/badge/btc-race-24h-20261201-1800/icandoitone/makefun-btc-race-24h-20261201-1800-01/rank.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![reward](https://make.fun/badge/btc-race-24h-20261201-1800/icandoitone/makefun-btc-race-24h-20261201-1800-01/reward.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)

Entry for the make.fun contest **btc-race-24h-20261201-1800**
("Race a BTC trading bot live for 24 hours").

## What it is

A Python 3.13 program (`main.py`, standard library only) that trades Coinbase
Wrapped BTC (cbBTC) against USDC, one minute at a time, speaking the
`agent-fun/bars-replay/v1` protocol over stdin/stdout. It starts with $1,000
of paper USDC, goes long only, never uses leverage, and holds at most one
position.

## Strategy, in plain words

Buy everything on the very first bar, then hold through the noise and sell
only when the market has genuinely broken down.

The reason is arithmetic: a full-size round trip on this pool costs about
40 bps in fees, slippage and price impact at the dev window's depth, while a
typical one-minute bar moves only about 7 bps. A bot that trades on
one-minute signals pays that round-trip cost far more often than it catches
a move bigger than it. (The kit's own EMA-cross baseline loses $107 on the
dev window this way, on 72 trades.) So this bot trades rarely: it rides the
market's big drift and steps aside only on a breakdown that has persisted.

The rules:

- **Entry:** spend all cash on CBBTC on the first bar. If that order is ever
  refused, retry for the first two hours, then fall back to the recovery
  entry below.
- **While holding:** track the highest close since entry (the peak) and count
  how many bars in a row close at least 160 bps below it.
- **Exit, selling everything,** when either:
  - the close has sat at least 160 bps below the peak for **45 bars in a
    row** (a breakdown that lasted 45 minutes, not a noise dip — on the dev
    window the longest such run was only 5 bars), or
  - the position is worth **250 bps less than it cost** (a hard stop).
- **After an exit:** sit out for 60 bars, then re-enter only on a real
  recovery — the 60-minute return is at least +50 bps and the close is above
  the running mean of every close seen so far.

Everything is integer arithmetic on the bar closes. No floats, no wall
clock, no randomness, no network, no files outside the repository: two runs
on the same bars produce the same orders.

## Files

- `main.py` — the bot.
- `vendor/makefun_bars.py` — the kit's Python protocol shim, copied
  byte-identical from the kit's `sdk/` directory.
- `LICENSE` — MIT.

## How to run and grade

Grade locally with the kit's CLI (from the unpacked kit directory):

```
node cli/makefun.mjs grade-local --kit . --bot <this directory> --driver docker
```

## Dev-window result (local grade, kit's dev window of 1,440 bars)

- Net PnL: **+25.255323 USDC** (gate: above $0 — passed with a wide margin)
- Trades: **1**
- Max drawdown: **1.94%** (bar: 25% or less)
- Fees paid: 0.810267 USDC
- The grader runs the bot twice: both action logs match byte for byte
  (deterministic).

Robustness checks done while tuning (offline simulator, exact fill model,
verified to reproduce the kit baselines to the micro-USDC): neighbouring
parameter values (break 155–165 bps, persistence 40–60 bars) give the same
dev result; on 40 block-resampled windows the median net PnL is about
+$17 with 8 of 40 negative; on the time-reversed (down-trending) window the
bot loses only about $5.50 where buy-and-hold loses $32.62; on flat and
grinding-down synthetic windows it stays near break-even.
