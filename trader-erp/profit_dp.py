"""Dynamic programming for maximum profit.
1) max_sell_profit: split a sale across price tiers. Each tier has a price and the shares investors will take there.
   A fixed fee is paid for every tier used, and a rate fee on revenue, so the best split is not always 'fill the top tier first'.
   dp[j][q] = best profit using the first j tiers to sell q shares.
2) max_trade_profit: buy and sell along the sequence of exit pointers (prices over time), any number of times, one position at a time,
   with a fee per sale. States: holding or in cash."""
from __future__ import annotations
import math
from errors import ValidationFailed


def _num(v, name, lo=0.0, strict=False):
    ok = isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and (v > lo if strict else v >= lo)
    if not ok: raise ValidationFailed(f"{name} is not valid", issues=[{"field": name, "code": "range"}])
    return float(v)


def max_sell_profit(tiers, qty, cost_basis, fixed_fee=0.0, rate=0.0):
    """tiers: [(price, capacity)]. Returns {profit, sold, revenue, fees, plan:[{price, qty}]}. Selling fewer than qty is allowed."""
    if not isinstance(qty, int) or isinstance(qty, bool) or qty < 1: raise ValidationFailed("quantity must be a whole number of at least 1", issues=[{"field": "qty", "code": "range"}])
    cost_basis = _num(cost_basis, "cost_basis", strict=True); fixed_fee = _num(fixed_fee, "fixed_fee"); rate = _num(rate, "rate")
    if rate >= 1: raise ValidationFailed("rate must be below 1", issues=[{"field": "rate", "code": "range"}])
    ts = []
    for p, c in tiers or []:
        p = _num(p, "price", strict=True)
        if not isinstance(c, int) or isinstance(c, bool) or c < 0: raise ValidationFailed("capacity must be a whole number, 0 or more", issues=[{"field": "capacity", "code": "range"}])
        if c: ts.append((p, c))
    NEG = float("-inf"); J = len(ts)
    dp = [[NEG] * (qty + 1) for _ in range(J + 1)]; take = [[0] * (qty + 1) for _ in range(J + 1)]
    dp[0][0] = 0.0
    for j in range(1, J + 1):
        p, cap = ts[j - 1]; unit = p * (1 - rate) - cost_basis
        for q in range(qty + 1):
            best, bx = dp[j - 1][q], 0                           # use none of this tier
            for x in range(1, min(cap, q) + 1):
                prev = dp[j - 1][q - x]
                if prev == NEG: continue
                v = prev + x * unit - fixed_fee
                if v > best + 1e-12: best, bx = v, x
            dp[j][q], take[j][q] = best, bx
    q_best = max(range(qty + 1), key=lambda q: (dp[J][q], -q)); profit = dp[J][q_best]
    plan, q = [], q_best
    for j in range(J, 0, -1):
        x = take[j][q]
        if x: plan.append({"price": ts[j - 1][0], "qty": x}); q -= x
    plan.reverse()
    revenue = sum(a["price"] * a["qty"] for a in plan); fees = fixed_fee * len(plan) + rate * revenue
    return {"profit": round(profit, 6), "sold": q_best, "revenue": round(revenue, 6), "fees": round(fees, 6), "plan": plan}


def sell_at_first_tier(tiers, qty, cost_basis, fixed_fee=0.0, rate=0.0):
    """Baseline: sell as much as the first tier with buyers will take. What a trader without the split would do."""
    for p, c in tiers or []:
        if c > 0:
            x = min(qty, c); return {"profit": round(x * (p * (1 - rate) - cost_basis) - fixed_fee, 6), "sold": x, "plan": [{"price": p, "qty": x}]}
    return {"profit": 0.0, "sold": 0, "plan": []}


def max_trade_profit(prices, fee=0.0):
    """Best total profit per share from buying and selling along `prices`, with `fee` per sale. Returns profit and the trades."""
    fee = _num(fee, "fee")
    ps = [_num(p, "price", strict=True) for p in prices or []]
    if len(ps) < 2: return {"profit": 0.0, "trades": []}
    n = len(ps); NEG = float("-inf")
    cash = [0.0] * n; hold = [NEG] * n; hold_from = [0] * n; cash_from = [None] * n   # cash_from[i]: None = stayed in cash, else bought at that index
    hold[0] = -ps[0]; hold_from[0] = 0
    for i in range(1, n):
        sell = hold[i - 1] + ps[i] - fee
        if sell > cash[i - 1] + 1e-12: cash[i] = sell; cash_from[i] = hold_from[i - 1]
        else: cash[i] = cash[i - 1]; cash_from[i] = None
        buy = cash[i - 1] - ps[i]
        if buy > hold[i - 1] + 1e-12: hold[i] = buy; hold_from[i] = i
        else: hold[i] = hold[i - 1]; hold_from[i] = hold_from[i - 1]
    trades, i = [], n - 1
    while i > 0:
        if cash_from[i] is not None:
            b = cash_from[i]; trades.append({"buy_step": b, "buy_price": ps[b], "sell_step": i, "sell_price": ps[i]}); i = b - 1
        else: i -= 1
    trades.reverse()
    return {"profit": round(cash[-1], 6), "trades": trades}
