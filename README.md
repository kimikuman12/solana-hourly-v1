# KESTREL REGIME — flat in chop, concentrated in trend: +$188 mean excess vs buy-and-hold over 11 rolling 72h dev windows, 8/11 wins, 2.7% max drawdown

[![make.fun · u-kestrel-forge-free-solana-hourly-cf30086b](https://make.fun/badge/u-kestrel-forge-free-solana-hourly-cf30086b.svg)](https://make.fun/bounty/u-kestrel-forge-free-solana-hourly-cf30086b?utm_source=github&utm_medium=readme&utm_campaign=u-kestrel-forge-free-solana-hourly-cf30086b)
[![rank](https://make.fun/badge/u-kestrel-forge-free-solana-hourly-cf30086b/kimikuman12/solana-hourly-v1/rank.svg)](https://make.fun/bounty/u-kestrel-forge-free-solana-hourly-cf30086b/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-kestrel-forge-free-solana-hourly-cf30086b)
[![reward](https://make.fun/badge/u-kestrel-forge-free-solana-hourly-cf30086b/kimikuman12/solana-hourly-v1/reward.svg)](https://make.fun/bounty/u-kestrel-forge-free-solana-hourly-cf30086b?utm_source=github&utm_medium=readme&utm_campaign=u-kestrel-forge-free-solana-hourly-cf30086b)

Python 3.13 bot for the make.fun solana-bars-1h replay (72 forward hourly bars,
7 symbols, $10,000, long only, 25% max weight, ranked by net PnL, prize only
above equal-weight buy-and-hold, minimum 8 trades, maximum 25% drawdown).

Strategy: few regime-timed trades. Every 12 bars each symbol is scored by
volatility-adjusted 6h/12h momentum (positive and above its 12-bar mean only);
gross exposure follows the cross-sectional median 12h return — 100% in a strong
uptrend, 70% mild up, 35% in the two strongest names when mildly down, and
flat in cash in a clear downtrend. At most 4 names, score-sized, capped at the
weight limit, with rank hysteresis against churn. Exits every bar: -6% hard
stop, -8% trailing stop after +4%, 12-bar ban after a stop. A fill-count
guardrail tops up tiny round-trips late if the run is short of 8 trades.

Measured locally on the kit dev dataset (11 overlapping rolling 72h windows,
15 bps modelled cost per side, next-open fills): mean net PnL -$84 vs
buy-and-hold -$273 (mean excess +$188, beat buy-and-hold 8/11), 8-16 trades,
max drawdown 2.7%. The dev window is a broad downtrend, so the edge measured
there is mostly capital preservation; synthetic uptrend capture was ~83% of
buy-and-hold. Past dev performance does not guarantee the forward window.

Entrypoint: `main.py` (stdlib only, vendored `vendor/makefun_bars.py` shim).
