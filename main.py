"""Patient Holder: a cbBTC trading bot for make.fun btc-race-24h-20261201-1800.

The idea, in one sentence: buy the whole stake at the first bar, then hold
through the noise and sell only when the market has broken down badly and
stayed down.

Why this shape: a full-size round trip on this pool costs about 40 bps in
fees, slippage and price impact at the dev window's depth, while a typical
one-minute bar moves only ~7 bps. Any bot that trades on one-minute signals
pays the round-trip cost far more often than it catches a move bigger than
it, so frequent trading bleeds money (the kit's own EMA-cross baseline loses
$107 on the dev window that way, on 72 trades). The winning move is to trade
rarely: be long for the market's big drift, and step aside only on a genuine,
persistent breakdown.

Rules (all decisions on a bar's close, filled at the next bar's open):
- Entry: spend all cash on CBBTC on the very first bar. If that first order
  is ever refused, keep retrying for the first two hours, then fall back to
  the recovery entry below.
- While holding, track the highest close since entry (the peak). Count how
  many consecutive bars close at least 160 bps below that peak.
- Exit, selling the whole position, when either:
    (a) the close has sat at least 160 bps below the peak for 45 bars in a
        row (a breakdown that persisted for 45 minutes, not a noise dip --
        on the dev window the longest such run was only 5 bars), or
    (b) the position is worth 250 bps less than it cost (a hard stop).
- After an exit, sit out for 60 bars, then re-enter only on a real
  recovery: the 60-minute return is at least +50 bps and the close is above
  the running mean of every close seen so far.

Everything is integer arithmetic on the bar closes, no floats, no clock, no
randomness, no network, no files: two runs on the same bars give the same
orders. The bot speaks agent-fun/bars-replay/v1 through the kit's Python
shim, vendored byte-identical under vendor/.

Tuning note: parameters were picked on the kit's dev window and checked for
robustness, not peak-fitted: break 155-165 bps with persistence 40-60 bars
all give the same dev result, and the chosen values (160 bps / 45 bars)
also behave well on resampled windows, on the time-reversed (down-trending)
window, and on flat and grinding-down synthetic windows. Local grade of
this file on the dev window: net PnL +25.255323 USDC, 1 trade, max drawdown
1.94%, two runs byte-identical. The dev gate is passed with a wide margin,
and the drawdown stays far under the 25% bar.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars

SYMBOL = "CBBTC"

# --- tuned parameters (see the module docstring) ---
BREAK_BPS = 160          # exit (a): how far below the peak counts as broken
PERSIST_BARS = 45        # exit (a): consecutive bars below that line to sell
HARD_STOP_BPS = 250      # exit (b): position value vs its cost
REENTRY_RET_BPS = 50     # re-entry: 60-minute return needed
REENTRY_LOOKBACK = 60    # re-entry: return measured over this many bars
COOLDOWN_BARS = 60       # bars to sit out after an exit
INITIAL_RETRY_BARS = 120  # keep retrying the first buy for this many bars
MAX_SLIPPAGE_BPS = 100   # 1% past the close the order was decided on


class PatientHolder:
    """State for one run: the closes seen, the peak since entry, and the
    counters for the persistent-break exit and the post-exit cooldown."""

    def __init__(self):
        self.closes = []
        self.run_sum = 0
        self.peak = 0
        self.below = 0
        self.cool = 0
        self.initial_pending = True

    def on_batch(self, state, batch):
        bar = None
        for b in batch.get("bars", []):
            if b.get("symbol") == SYMBOL:
                bar = b
        if bar is None:
            return []
        close = int(bar["c"])
        self.closes.append(close)
        self.run_sum += close
        i = len(self.closes) - 1

        if state.warming_up:
            return []

        held = state.positions.get(SYMBOL)
        qty = held.qty if held is not None else 0
        if qty > 0:
            self.initial_pending = False
            if close > self.peak:
                self.peak = close
                self.below = 0
            elif close <= self.peak * (10000 - BREAK_BPS) // 10000:
                self.below += 1
            else:
                self.below = 0
            value = state.value(SYMBOL, qty)
            cost = held.cost
            if value <= cost * (10000 - HARD_STOP_BPS) // 10000:
                self.cool = COOLDOWN_BARS
                self.below = 0
                return [self._sell(qty)]
            if self.below >= PERSIST_BARS:
                self.cool = COOLDOWN_BARS
                self.below = 0
                return [self._sell(qty)]
            return []

        # Not holding.
        if self.initial_pending:
            if i < INITIAL_RETRY_BARS:
                self.peak = close
                order = self._buy(state)
                return [order] if order is not None else []
            self.initial_pending = False
        if self.cool > 0:
            self.cool -= 1
            return []
        if i < REENTRY_LOOKBACK:
            return []
        ret = (close - self.closes[i - REENTRY_LOOKBACK]) * 10000 // self.closes[i - REENTRY_LOOKBACK]
        if ret >= REENTRY_RET_BPS and close * len(self.closes) > self.run_sum:
            self.peak = close
            self.cool = COOLDOWN_BARS
            order = self._buy(state)
            return [order] if order is not None else []
        return []

    @staticmethod
    def _buy(state):
        # Never send a buy the replay would refuse for being under the
        # minimum notional: with no position and too little cash, wait for
        # the recovery entry instead of wasting the order.
        min_notional = int(state.hello["fees"]["min_notional_quote_units"])
        if state.cash < min_notional:
            return None
        return {
            "side": "buy",
            "symbol": SYMBOL,
            "notional_quote_units": state.cash,
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        }

    @staticmethod
    def _sell(qty):
        return {
            "side": "sell",
            "symbol": SYMBOL,
            "qty": qty,
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        }


makefun_bars.run(PatientHolder().on_batch)
