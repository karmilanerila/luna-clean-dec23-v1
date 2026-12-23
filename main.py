"""Clean Hourly Solana paper bot (Dec 23): breadth-scaled momentum, clean rotation.

Scoring facts this design answers (official kit, solana-bars-1h template):
the final phase is 72 hourly bars after entries close, long-only, at most
25% of equity per symbol, 10 bps fee + 5 bps slippage + pool impact per
side, fills at the next bar's open, guardrails of at least 8 trades and
max drawdown at most 25%, and a prize only for a net PnL above the
equal-weight buy-and-hold baseline, which stays fully invested in every
regime. Paper money only; deterministic; standard library only.

Strategy, rebalanced every 12 scored bars:
- Rank the seven assets by momentum quality: the average of the 12h and
  48h returns, divided by 24h realized volatility of hourly log returns.
  Dividing by volatility prefers a steady climber over a meme name that
  reached the same return through violent hourly swings, which matters
  when the whole final window is only three days.
- Exposure is scaled by market breadth: the per-name target weight is
  the 25% cap times the fraction of assets whose 48h return is positive.
  A broad uptrend therefore runs near full investment in the top three
  positive-score names, while a broad downtrend sits mostly in cash --
  the asymmetry that lets a long-only bot beat a fully invested
  buy-and-hold baseline when the window falls, without giving up the
  upside when it rises.
- A small rotating 3% sleeve in one non-target name keeps the trade
  count safely above the 8-trade guardrail in every regime (including a
  flat window where no name has a positive score) at a cost of roughly
  15 bps on 3% of equity per rotation.
- Names outside the target are sold whole; a kept name is trimmed or
  topped up only when it is more than 2% of equity away from target,
  so fees are not paid on churn.
- Sells and buys never share a reply, because sell proceeds do not fund
  same-reply buys in this harness: sells go out on the rebalance bar and
  the buys follow on the next bar.

Lookbacks shorten gracefully while history is still building, so a cold
start (no warmup bars) still ranks and trades from the first rebalance.
"""

import math
import os
import statistics
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

REBALANCE_BARS = 12      # scored bars between rebalances
HOLDINGS = 3             # momentum names held at most
CAP_BPS = 2500           # kit per-symbol cap: 25% of equity
SLEEVE_BPS = 300         # rotating guardrail sleeve: 3% of equity
CHURN_BAND_BPS = 200     # ignore target drift below 2% of equity
SLIPPAGE_BPS = 300       # max accepted slippage per order
FAST_LB = 12             # fast momentum lookback, hours
SLOW_LB = 48             # slow momentum / breadth lookback, hours
VOL_LB = 24              # realized-volatility lookback, hours
MIN_BARS = 7             # closes needed before the first ranking

history = {}             # symbol -> [close, ...] in arrival order
pending_target = None    # target weights whose buys wait for the next bar
rotation = 0             # rebalance counter, drives the sleeve rotation


def _momentum_table(state):
    """[(score, slow_return, symbol)] sorted best first; [] if too little data."""
    table = []
    for symbol in state.symbols:
        closes = history.get(symbol, [])
        slow = min(SLOW_LB, len(closes) - 1)
        fast = min(FAST_LB, len(closes) - 1)
        if slow < 6 or closes[-1 - slow] <= 0 or closes[-1 - fast] <= 0:
            continue
        slow_ret = closes[-1] / closes[-1 - slow] - 1.0
        fast_ret = closes[-1] / closes[-1 - fast] - 1.0
        window = closes[-(VOL_LB + 1):]
        hourly = [math.log(window[i] / window[i - 1])
                  for i in range(1, len(window)) if window[i - 1] > 0]
        vol = statistics.pstdev(hourly) if len(hourly) > 2 else 0.01
        score = 0.5 * (fast_ret + slow_ret) / max(vol, 0.002)
        table.append((score, slow_ret, symbol))
    table.sort(key=lambda row: (-row[0], row[2]))
    return table


def _desired_weights(state):
    """Target weights {symbol: bps of equity} for one rebalance."""
    global rotation
    table = _momentum_table(state)
    if not table:
        return {}
    rising = sum(1 for _, slow_ret, _ in table if slow_ret > 0)
    per_name = CAP_BPS * rising // len(table)
    weights = {}
    if per_name > 0:
        for score, _, symbol in table[:HOLDINGS]:
            if score > 0:
                weights[symbol] = per_name
    bench = [symbol for _, _, symbol in table if symbol not in weights]
    if bench:
        sleeve_pick = bench[rotation % len(bench)]
        weights[sleeve_pick] = weights.get(sleeve_pick, 0) + SLEEVE_BPS
    rotation += 1
    return weights




def _sells(state, weights):
    orders = []
    band = state.equity * CHURN_BAND_BPS // 10000
    for symbol in sorted(state.positions):
        holding = state.positions[symbol]
        have = state.value(symbol, holding.qty)
        if have <= 0:
            continue
        want = state.equity * weights.get(symbol, 0) // 10000
        if want == 0:
            orders.append({"side": "sell", "symbol": symbol, "qty": holding.qty,
                           "max_slippage_bps": SLIPPAGE_BPS})
        elif have - want > band:
            qty = holding.qty * (have - want) // have
            if qty > 0:
                orders.append({"side": "sell", "symbol": symbol, "qty": qty,
                               "max_slippage_bps": SLIPPAGE_BPS})
    return orders


def _buys(state, weights):
    orders = []
    cash = state.cash
    band = state.equity * CHURN_BAND_BPS // 10000
    for symbol in sorted(weights):
        want = state.equity * weights[symbol] // 10000
        holding = state.positions.get(symbol)
        have = state.value(symbol, holding.qty) if holding else 0
        spend = min(want - have, cash, state.weight_room(symbol))
        if want - have <= band or spend < 1_000_000:
            continue
        orders.append({"side": "buy", "symbol": symbol,
                       "notional_quote_units": spend,
                       "max_slippage_bps": SLIPPAGE_BPS})
        cash -= spend
    return orders


def on_batch(state, batch):
    global pending_target
    for symbol in state.symbols:
        close = state.close(symbol)
        if close is not None:
            history.setdefault(symbol, []).append(close)
    if state.warming_up:
        return []
    if pending_target is not None:
        weights, pending_target = pending_target, None
        return _buys(state, weights)
    if (state.seq - state.warmup_bars) % REBALANCE_BARS != 0:
        return []
    if max((len(v) for v in history.values()), default=0) < MIN_BARS:
        return []
    weights = _desired_weights(state)
    sells = _sells(state, weights)
    if sells:
        pending_target = weights
        return sells
    return _buys(state, weights)


makefun_bars.run(on_batch)
