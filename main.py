"""BTC 24h race bot: trend-following scalper on 1-minute cbBTC bars.

Strategy (original, written for this bounty):
  - Signals run on 15-minute steps: every 15 bars the fast EMA (3 steps)
    and slow EMA (8 steps) over closes are updated, so entries ride
    multi-minute trends instead of 1-minute noise (only ~1% of 1-minute
    bars move more than the ~26 bps a round trip costs, while ~50% of
    30-minute moves do).
  - Enter long when the fast EMA crosses above the slow EMA *and* the
    30-bar momentum is positive (close above the close 30 bars ago). One
    open position at most, sized at 80% of equity.
  - Exit the whole position when the fast EMA crosses back below the slow
    EMA (latched, so a refused sell is retried), or at take-profit
    (+200 bps over cost), stop-loss (-40 bps under cost), or after a
    6-hour max hold, whichever comes first. A trailing stop is implemented
    but left off: backtests showed it cuts winners short on this data.
  - Every order caps slippage at 100 bps from the close it was decided on.
  - No clock, no environment, no randomness: the same bars always give the
    same orders.

Protocol: agent-fun/bars-replay/v1, spoken through the kit's Python shim
(vendor/makefun_bars.py, byte-for-byte copy of the kit SDK). Orders decided
on a bar's close fill at the next bar's open.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"
FAST_SPAN = 3
SLOW_SPAN = 8
MOM_BARS = 30
MOM_MIN_BPS = 0  # minimum 30-bar momentum (bps) required to enter
GAP_MIN_BPS = 0  # minimum fast-slow gap (bps of price) required to enter
AGG_BARS = 15  # bars per signal step: 1 = every bar, 15 = 15-minute signals
SIZE_BPS = 8000  # 80% of equity per entry
TAKE_BPS = 200  # take profit: +200 bps over cost
STOP_BPS = 40  # stop loss: -40 bps under cost
TRAIL_BPS = 0  # trailing stop: exit when value falls this far below its peak since entry (0 = off)
MAX_HOLD_BARS = 360  # 6 hours, then re-evaluate
MAX_SLIPPAGE_BPS = 100


class Ema:
    """One EMA: seeded as the mean of its first span of closes."""

    def __init__(self, span):
        self.span = span
        self.warm = []
        self.value = None

    def step(self, close):
        if self.value is not None:
            self.value += (2.0 / (self.span + 1)) * (close - self.value)
            return
        self.warm.append(close)
        if len(self.warm) == self.span:
            self.value = sum(self.warm) / self.span


class Series:
    def __init__(self):
        self.closes = []
        self.fast = Ema(FAST_SPAN)
        self.slow = Ema(SLOW_SPAN)
        self.prev_gap = None  # fast - slow after the previous bar
        self.gap = None  # fast - slow after this bar
        self.down = False  # latched sell signal: set on a down-cross, held while fast stays below slow
        self.entry_seq = None  # seq of the batch where the position appeared
        self.peak_value = 0  # highest position value (quote units) since entry
        self._agg_count = 0

    def push(self, close):
        self.closes.append(close)
        self._agg_count += 1
        if self._agg_count % AGG_BARS != 0:
            return
        self.fast.step(close)
        self.slow.step(close)
        self.prev_gap = self.gap
        if self.fast.value is not None and self.slow.value is not None:
            self.gap = self.fast.value - self.slow.value
        else:
            self.gap = None
        if self.gap is not None and self.gap >= 0:
            self.down = False

    def momentum_up(self):
        if len(self.closes) <= MOM_BARS:
            return False
        old = self.closes[-1 - MOM_BARS]
        return (self.closes[-1] - old) * 10000 >= MOM_MIN_BPS * old

    def gap_strong(self):
        if self.gap is None or not self.closes:
            return False
        return self.gap * 10000 >= GAP_MIN_BPS * self.closes[-1]

    def crossed_up(self):
        return (
            self.prev_gap is not None
            and self.gap is not None
            and self.prev_gap <= 0
            and self.gap > 0
        )

    def crossed_down(self):
        return (
            self.prev_gap is not None
            and self.gap is not None
            and self.prev_gap >= 0
            and self.gap < 0
        )

    def latch_down(self):
        """Set the latched sell signal on a down-cross; held while fast stays below slow."""
        if self.crossed_down():
            self.down = True


SERIES = Series()


def on_batch(state, batch):
    fresh = False
    for bar in batch["bars"]:
        if bar["symbol"] == SYMBOL:
            fresh = True
            SERIES.push(int(bar["c"]))
    SERIES.latch_down()
    if state.warming_up:
        return []
    held = state.positions.get(SYMBOL)
    if held is not None:
        if SERIES.entry_seq is None:
            SERIES.entry_seq = state.seq
        value = state.value(SYMBOL, held.qty)
        cost = held.cost
        if value > SERIES.peak_value:
            SERIES.peak_value = value
        take = value * 10000 >= cost * (10000 + TAKE_BPS)
        stop = value * 10000 <= cost * (10000 - STOP_BPS)
        trail = (
            TRAIL_BPS > 0
            and SERIES.peak_value > 0
            and value * 10000 <= SERIES.peak_value * (10000 - TRAIL_BPS)
        )
        stale = state.seq - SERIES.entry_seq >= MAX_HOLD_BARS
        if SERIES.down or take or stop or trail or stale:
            SERIES.entry_seq = None
            SERIES.peak_value = 0
            return [
                {
                    "side": "sell",
                    "symbol": SYMBOL,
                    "qty": held.qty,
                    "max_slippage_bps": MAX_SLIPPAGE_BPS,
                }
            ]
        return []
    # Flat: look for an entry, only on a batch that carried a fresh bar.
    SERIES.entry_seq = None
    SERIES.peak_value = 0
    if not fresh or not SERIES.crossed_up() or not SERIES.momentum_up() or not SERIES.gap_strong():
        return []
    size = state.equity * SIZE_BPS // 10000
    room = state.weight_room(SYMBOL)
    if room < size:
        size = room
    if size > state.cash:
        size = state.cash
    if size < int(state.hello["fees"]["min_notional_quote_units"]):
        return []
    return [
        {
            "side": "buy",
            "symbol": SYMBOL,
            "notional_quote_units": size,
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        }
    ]


def main():
    makefun_bars.run(on_batch)


if __name__ == "__main__":
    main()
