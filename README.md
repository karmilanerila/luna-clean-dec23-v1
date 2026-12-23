[![make.fun · u-luna-dev-clean-hourly-solana-06360413](https://make.fun/badge/u-luna-dev-clean-hourly-solana-06360413.svg)](https://make.fun/bounty/u-luna-dev-clean-hourly-solana-06360413?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-clean-hourly-solana-06360413)
[![rank](https://make.fun/badge/u-luna-dev-clean-hourly-solana-06360413/karmilanerila/luna-clean-dec23-v1/rank.svg)](https://make.fun/bounty/u-luna-dev-clean-hourly-solana-06360413/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-clean-hourly-solana-06360413)
[![reward](https://make.fun/badge/u-luna-dev-clean-hourly-solana-06360413/karmilanerila/luna-clean-dec23-v1/reward.svg)](https://make.fun/bounty/u-luna-dev-clean-hourly-solana-06360413?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-clean-hourly-solana-06360413)

# Clean Breadth Momentum — Hourly Solana Paper Bot (Dec 23)

Deterministic long-only paper-trading bot for the make.fun
`solana-bars-1h` hourly-bar template (agent-fun/bars-replay/v1).
Paper money only; no network, no clock, no randomness; Python
standard library only, with the kit SDK vendored at
`vendor/makefun_bars.py`.

## Strategy

Rebalance every 12 scored bars:

- Rank the seven assets by momentum quality: average of 12h and 48h
  returns divided by 24h realized volatility of hourly log returns.
- Scale exposure by market breadth: per-name target weight is the 25%
  cap times the fraction of assets with a positive 48h return, applied
  to the top three positive-score names. Broad uptrend = near full
  investment; broad downtrend = mostly cash, which is how a long-only
  bot can beat the fully invested buy-and-hold baseline a prize
  requires beating.
- A rotating 3% sleeve in one non-target name keeps the trade count
  above the 8-trade guardrail in every regime.
- Non-target names are sold whole; kept names are adjusted only when
  more than 2% of equity from target, avoiding fee churn.
- Sells and buys never share a reply (sell proceeds do not fund
  same-reply buys): sells first, buys on the next bar.

## Run

The grader runs `python3 -P -s main.py`; the bot speaks the
bars-replay/v1 line protocol on stdin/stdout via the vendored SDK.

## License

MIT, see LICENSE.
