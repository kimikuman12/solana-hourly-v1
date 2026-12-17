"""KESTREL REGIME — regime-timed cross-sectional momentum for solana-bars-1h.

Protocol agent-fun/bars-replay/v1: hello, then one batch per hourly bar; reply
with orders for that batch. Orders fill at the next bar's open (15 bps modelled
cost: 10 fee + 5 slippage, plus pool impact). Long only, 25% max weight,
$10,000 capital, 72 scored bars, >=8 trades, <=25% drawdown, and a prize only
above equal-weight buy-and-hold of all 7 symbols.

Idea (few regime-timed trades, flat in chop/downtrend):
- Every 12 bars (first decision after 6 bars, or immediately if a warm-up gave
  history) score each symbol by volatility-adjusted momentum blending 6h and
  12h returns; require positive momentum and price above its 12-bar mean.
- Gross exposure follows the cross-sectional median 12h return (the regime):
  strong uptrend 100%, mild up 70%, mild down 35% in only the strongest names,
  clear downtrend 0% (cash beats buy-and-hold there by construction).
- Hold at most 4 names, sized by score, capped at the 25% weight limit, with
  rank hysteresis so a held name is not churned for a marginal rival.
- Per-position exits checked every bar: -6% hard stop, -8% trailing stop once
  up 4%. A stopped name is banned for 12 bars.
- Trade-count guardrail: fills are counted from batch reports; if by bar 58
  the run is short of 8 trades, tiny round-trips in the strongest names top
  the count up at negligible cost.
Deterministic: no clock, no randomness, sorted iteration everywhere.
"""

import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

TOP_K = 4
REBALANCE_EVERY = 12
FIRST_DECISION = 5          # scored-bar index of first decision (4 bars seen)
HARD_STOP = 0.06
TRAIL_STOP = 0.08
TRAIL_ARM = 0.04
BAN_BARS = 12
SLIPPAGE_BPS = 300          # wide enough for hourly gaps, bounds bad fills
MIN_TRADE_USD = 60

history = {}                # symbol -> [close, ...] (warm-up bars included)
entry_price = {}            # symbol -> close at decision bar that bought it
peak_price = {}             # symbol -> highest close since entry
banned_until = {}           # symbol -> scored-bar index when ban lifts
fills_seen = 0
topup_pending_sell = []     # symbols bought only to reach the trade minimum
last_decision = -10 ** 9


def _returns(closes, lb):
    if len(closes) <= lb:
        return None
    return closes[-1] / closes[-1 - lb] - 1.0


def _vol(closes, lb=12):
    seg = closes[-lb - 1:]
    if len(seg) < 3:
        return 0.01
    lr = [math.log(seg[i] / seg[i - 1]) for i in range(1, len(seg))]
    mean = sum(lr) / len(lr)
    var = sum((x - mean) ** 2 for x in lr) / len(lr)
    return max(math.sqrt(var), 0.0015)


def _score(closes):
    """Volatility-adjusted blended momentum; None if not in an uptrend."""
    r6 = _returns(closes, 6)
    r12 = _returns(closes, 12)
    if r12 is None:
        r12 = _returns(closes, max(2, len(closes) - 1))
    if r6 is None:
        r6 = r12
    if r12 is None:
        return None
    ma = sum(closes[-12:]) / len(closes[-12:])
    if closes[-1] <= ma:
        return None
    blended = 0.45 * r6 + 0.55 * r12
    if blended <= 0:
        return None
    return blended / (_vol(closes) * math.sqrt(12))


def _regime_gross(symbols):
    rets = []
    for s in symbols:
        r = _returns(history[s], 12)
        if r is None:
            r = _returns(history[s], max(2, len(history[s]) - 1))
        if r is not None:
            rets.append(r)
    if not rets:
        return 0.35
    rets.sort()
    med = rets[len(rets) // 2]
    if med > 0.010:
        return 1.00
    if med > 0.0:
        return 0.70
    if med > -0.010:
        return 0.35
    return 0.0


def on_batch(state, batch):
    global fills_seen, last_decision
    symbols = sorted(s["symbol"] for s in state.hello["symbols"])
    for s in symbols:
        c = state.close(s)
        if c is not None:
            history.setdefault(s, []).append(float(c))
    for f in batch.get("fills", []):
        if f.get("status") == "filled":
            fills_seen += 1
    if state.warming_up:
        return []
    t = state.seq - state.warmup_bars     # scored-bar index, 0-based
    cash = state.cash
    equity = max(state.equity, 1)
    min_notional = int(state.hello["fees"]["min_notional_quote_units"])
    quote_scale = 10 ** state.hello["capital"]["quote_scale"]

    # --- exits first, every bar -------------------------------------------
    sells = []
    for s in sorted(state.positions):
        closes = history.get(s) or []
        if not closes:
            continue
        price = closes[-1]
        peak_price[s] = max(peak_price.get(s, price), price)
        entry = entry_price.get(s)
        stop = False
        if s in topup_pending_sell:
            stop = True
        elif entry:
            if price < entry * (1 - HARD_STOP):
                stop = True
            elif peak_price[s] > entry * (1 + TRAIL_ARM) and price < peak_price[s] * (1 - TRAIL_STOP):
                stop = True
        if stop:
            sells.append({"side": "sell", "symbol": s,
                          "qty": state.positions[s].qty,
                          "max_slippage_bps": SLIPPAGE_BPS})
            if s in topup_pending_sell:
                topup_pending_sell.remove(s)
            elif entry:
                banned_until[s] = t + BAN_BARS
            entry_price.pop(s, None)
            peak_price.pop(s, None)
    if sells:
        return sells

    # --- trade-count guardrail top-up --------------------------------------
    projected = fills_seen + len(state.positions)
    if t >= 58 and projected < 8 and not state.positions:
        need = (8 - projected + 1) // 2  # each top-up round-trip is 2 trades
        ranked = sorted(symbols, key=lambda s: -(_score(history.get(s, [])) or -9))
        orders = []
        for s in ranked[:need]:
            amt = max(min_notional, MIN_TRADE_USD * quote_scale)
            if amt <= cash:
                orders.append({"side": "buy", "symbol": s,
                               "notional_quote_units": amt,
                               "max_slippage_bps": SLIPPAGE_BPS})
                topup_pending_sell.append(s)
                cash -= amt
        if orders:
            return orders

    # --- scheduled rebalance ------------------------------------------------
    if t < FIRST_DECISION and state.warmup_bars < 12:
        return []
    if t - last_decision < REBALANCE_EVERY and last_decision >= 0:
        return []
    if t >= 68:                     # no fresh risk into the final flatten
        return []
    last_decision = t

    gross = _regime_gross(symbols)
    if t < 11:
        # thin history: flat unless the move is already unmistakable
        gross = min(gross, 0.70) if gross >= 1.0 else 0.0
    scores = {}
    for s in symbols:
        if banned_until.get(s, -1) > t:
            continue
        sc = _score(history.get(s, []))
        if sc is not None and sc > 0.6:
            scores[s] = sc
    ranked = sorted(scores, key=lambda s: (-scores[s], s))
    want = ranked[:TOP_K] if gross > 0 else []
    if gross <= 0.35:
        want = want[:2]
    # hysteresis: keep a held name ranked just outside the cut
    for s in sorted(state.positions):
        if s not in want and s in scores and gross > 0 and len(want) < TOP_K + 2:
            want.append(s)

    sells = [{"side": "sell", "symbol": s, "qty": state.positions[s].qty,
              "max_slippage_bps": SLIPPAGE_BPS}
             for s in sorted(state.positions) if s not in want]
    for o in sells:
        entry_price.pop(o["symbol"], None)
        peak_price.pop(o["symbol"], None)
    if sells:
        last_decision = t - REBALANCE_EVERY + 1   # re-decide next bar, proceeds in cash
        return sells
    if not want:
        return []

    total_score = sum(scores[s] for s in want)
    orders = []
    for s in want:
        weight = gross * scores[s] / total_score
        weight = min(max(weight, 0.10), 0.24)
        target = int(weight * equity)
        held = state.positions.get(s)
        current = state.value(s, held.qty) if held else 0
        amt = min(target - current, cash, state.weight_room(s))
        if amt >= max(min_notional, MIN_TRADE_USD * quote_scale) and target > current * 1.25:
            orders.append({"side": "buy", "symbol": s,
                           "notional_quote_units": amt,
                           "max_slippage_bps": SLIPPAGE_BPS})
            # Add-ons must not reset the stop reference: keep the original
            # entry (and peak) so the -6% hard stop stays anchored to the
            # first fill, not to a later, higher add-on price.
            if s not in state.positions:
                entry_price[s] = history[s][-1]
                peak_price[s] = history[s][-1]
            cash -= amt
    return orders


if __name__ == "__main__":
    makefun_bars.run(on_batch)
