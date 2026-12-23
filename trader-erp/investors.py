"""Investor matrix. Rows are exit pointers (the price tiers the slow pointer reaches in queue_pricing), columns are investors.
Each cell says which way an investor is expected to move at that price, from the limits they have put in:
  COST       the investor is expected to buy (price <= their bid): money goes out, shares come in
  REVENUE    the investor is expected to sell (price >= their ask): money comes in and stays out of the stock
  REFINANCE  the investor sells (price >= their ask) and reinvests the entire proceeds: money in and the same money out again
  BOTH       two-sided investor (has a bid and an ask) with the price between them, or crossed limits: could go either way
A cell where no limit is reached has no category (None) and no cash: there is no expected move.
This is a rule on stated limits, not a forecast of what investors will do."""
from __future__ import annotations
import math
from dataclasses import dataclass
from errors import ValidationFailed

COST, REVENUE, REFINANCE, BOTH = "COST", "REVENUE", "REFINANCE", "BOTH"


@dataclass(frozen=True)
class Investor:
    id: str
    cost: float                  # average price they paid for the shares they hold
    qty: int                     # shares they would trade
    bid: float | None = None     # they would buy at or below this
    ask: float | None = None     # they would sell at or above this
    reinvest: bool = False       # True: when they sell, they put the entire proceeds back into the stock (needs an ask)


def _pos(v): return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0


def check_investors(investors):
    """Raises ValidationFailed listing every bad row; blank ids, non-positive numbers and duplicate ids are rejected."""
    issues, seen = [], set()
    for n, i in enumerate(investors or []):
        if not isinstance(i, Investor): issues.append({"row": n, "field": "investor", "code": "type"}); continue
        if not str(i.id or "").strip(): issues.append({"row": n, "field": "id", "code": "required"})
        elif i.id in seen: issues.append({"row": n, "field": "id", "code": "duplicate"})
        seen.add(i.id)
        if not _pos(i.cost): issues.append({"row": n, "field": "cost", "code": "range"})
        if not isinstance(i.qty, int) or isinstance(i.qty, bool) or i.qty < 1: issues.append({"row": n, "field": "qty", "code": "range"})
        for f in ("bid", "ask"):
            v = getattr(i, f)
            if v is not None and not _pos(v): issues.append({"row": n, "field": f, "code": "range"})
        if i.bid is None and i.ask is None: issues.append({"row": n, "field": "bid/ask", "code": "required"})
        if not isinstance(i.reinvest, bool): issues.append({"row": n, "field": "reinvest", "code": "type"})
        elif i.reinvest and i.ask is None: issues.append({"row": n, "field": "reinvest", "code": "needs_ask"})
    if issues: raise ValidationFailed("invalid investor list", issues=issues)
    return list(investors or [])


def exit_pointers(trace):
    """Distinct prices the slow pointer traded at (its tier during each tick), in the order it reached them."""
    out = []
    for t in trace or []:
        p = t.get("exit_price", t["price"])
        if not out or out[-1] != p: out.append(p)
    return out


def classify(inv: Investor, price: float) -> str:
    sells = inv.ask is not None and price >= inv.ask
    buys = inv.bid is not None and price <= inv.bid
    if sells and buys: return BOTH                       # crossed limits
    if sells: return REFINANCE if inv.reinvest else REVENUE
    if buys: return COST
    if inv.bid is not None and inv.ask is not None: return BOTH   # between bid and ask
    return None


def build_matrix(prices, investors):
    """matrix[row][col] = dict(cat, qty, cost_out, revenue_in, profit). Cash is from the investor's side."""
    inv = check_investors(investors); m = []
    for p in prices:
        row = []
        for i in inv:
            c = classify(i, p)
            cell = {"cat": c, "qty": 0 if c is None else i.qty, "cost_out": 0.0, "revenue_in": 0.0, "profit": 0.0, "reinvested": 0.0}
            if c == COST: cell["cost_out"] = i.qty * p
            elif c in (REVENUE, REFINANCE):
                cell["revenue_in"] = i.qty * p; cell["profit"] = i.qty * (p - i.cost)
                if c == REFINANCE: cell["cost_out"] = cell["reinvested"] = cell["revenue_in"]       # the entire proceeds go back in
            row.append(cell)
        m.append(row)
    return m


def summarise(prices, matrix):
    """One line per exit pointer: how much is expected to buy (COST), sell (REVENUE), or go either way (BOTH)."""
    out = []
    for p, row in zip(prices, matrix):
        q = lambda c: sum(x["qty"] for x in row if x["cat"] == c)
        out.append({"price": p, "buy_qty": q(COST), "sell_qty": q(REVENUE), "refinance_qty": q(REFINANCE), "both_qty": q(BOTH),
                    "reinvested": sum(x["reinvested"] for x in row),
                    "cost_out": sum(x["cost_out"] for x in row), "revenue_in": sum(x["revenue_in"] for x in row),
                    "investor_profit": sum(x["profit"] for x in row)})
    return out


def demand_by_tier(prices, investors):
    """Shares a seller can place at each tier. An investor who would buy at or below their bid is counted once, at the highest
    tier that is not above their bid, so the same shares are never counted at two tiers (conservative). BOTH investors are left out.
    A refinancing investor adds demand where they sell: the first tier at or above their ask, buying back the same number of shares
    with the entire proceeds, whatever their bid says. That is an assumption about where they reinvest."""
    inv = check_investors(investors); cap = {p: 0 for p in prices}
    for i in inv:
        if i.reinvest and i.ask is not None:
            at = [p for p in prices if p >= i.ask]
            if at: cap[min(at)] += i.qty          # proceeds = qty x tier price, spent at that same price = qty shares
            continue
        if classify(i, max(prices, default=0)) == BOTH or i.bid is None: continue
        ok = [p for p in prices if p <= i.bid]
        if ok and not (i.ask is not None and max(ok) >= i.ask): cap[max(ok)] += i.qty
    return cap


def buy_recommendations(exit_price, investors, qty_wanted):
    """Investors willing to sell below the exit pointer's price, cheapest first, so a buyer can beat that price."""
    inv = check_investors(investors)
    if not isinstance(qty_wanted, int) or isinstance(qty_wanted, bool) or qty_wanted < 1: raise ValidationFailed("quantity must be a whole number of at least 1", issues=[{"field": "qty", "code": "range"}])
    out, left = [], qty_wanted
    for i in sorted((i for i in inv if i.ask is not None and i.ask < exit_price), key=lambda i: (i.ask, i.id)):
        if left <= 0: break
        take = min(left, i.qty); left -= take
        out.append({"investor": i.id, "ask": i.ask, "qty": take, "saving_per_share": round(exit_price - i.ask, 6), "saving": round((exit_price - i.ask) * take, 6)})
    return {"exit_price": exit_price, "offers": out, "filled": qty_wanted - left, "total_saving": round(sum(o["saving"] for o in out), 6)}
