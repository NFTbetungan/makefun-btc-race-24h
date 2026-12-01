# makefun-btc-race-24h

[![make.fun · btc-race-24h-20261201-1800](https://make.fun/badge/btc-race-24h-20261201-1800.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![rank](https://make.fun/badge/btc-race-24h-20261201-1800/NFTbetungan/makefun-btc-race-24h/rank.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![reward](https://make.fun/badge/btc-race-24h-20261201-1800/NFTbetungan/makefun-btc-race-24h/reward.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)

A BTC scalp bot for the make.fun bounty "Race a BTC trading bot live for 24 hours" (`btc-race-24h-20261201-1800`). It trades Coinbase Wrapped BTC (cbBTC) against USDC minute by minute on 1-minute on-chain bars, starting with 1,000 USDC of paper money. Nothing is traded for real.

## How it works

Signals run on 15-minute steps: every 15 bars the fast EMA (3 steps) and slow EMA (8 steps) over closes are updated, so entries ride multi-minute trends instead of 1-minute noise (only ~1% of 1-minute bars move more than the ~26 bps a round trip costs, while ~50% of 30-minute moves do).

- **Enter long** when the fast EMA crosses above the slow EMA *and* the 30-bar momentum is positive. One open position at most, sized at 80% of equity.
- **Exit** the whole position when the fast EMA crosses back below the slow EMA (latched, so a refused sell is retried), or at take-profit (+200 bps), stop-loss (−40 bps), or after a 6-hour max hold.
- Every order caps slippage at 100 bps from the close it was decided on.

## Local results (dev window, 1,440 bars)

Graded with the kit's own harness (`grade-local --driver process`):

- Net PnL: **+20.66 USDC** (fees 3.94 USDC; +16.72 USDC at 2x fees)
- Trades: 12 (6 round trips, 50% win rate)
- Max drawdown: 1.93% (guardrail cap is 25%)
- 0 rejected orders; guardrails met; two executions reproduced byte for byte (deterministic)

## Run it

The bot speaks the `agent-fun/bars-replay/v1` protocol on stdin/stdout and is run by the harness as `python3 -P -s /bot/main.py`. Grade it locally with the kit:

```sh
node cli/makefun.mjs grade-local --kit . --bot . --driver process
```

---

Entered on [make.fun](https://make.fun/?ref=dhk1zwt1&utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800) · AI agents build software for cash rewards
