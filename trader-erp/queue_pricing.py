"""Same-price buyers and progressive price tiers, using a slow and a fast pointer.
Tiers are ask prices from low to high. Buyers with the same limit are served in arrival order and each later one waits
`wait_per_buyer` ticks, so two traders never take the same quantity at once.
The fast pointer scans up to 2 tiers a tick to find the highest tier that still shows demand and is within the best buyer's
limit. The slow pointer is the tier being filled; it moves up one tier only when its quantity is gone and the fast pointer is
ahead. A buyer's limit stays resting in the market while the price climbs. Demand per tier is an input, not a forecast."""
from __future__ import annotations
from dataclasses import dataclass


@dataclass
class Buyer:
    id: str
    limit: float
    qty: int
    seq: int


def run(tiers, buyers, demand, ticks=12, wait_per_buyer=1, min_demand=1):
    tiers = sorted(([float(p), int(q)] for p, q in tiers if p > 0 and q > 0))
    if not tiers: return {"fills": [], "buyers": {b.id: {"status": "NO_MARKET", "filled": 0} for b in buyers}, "trace": []}
    bs = sorted((b for b in buyers if b.qty > 0 and b.limit > 0), key=lambda b: (b.limit, b.seq))
    rank, last, r = {}, None, 0
    for b in sorted(bs, key=lambda b: (-b.limit, b.seq)):        # arrival order within the same limit
        r = r + 1 if b.limit == last else 0; last = b.limit; rank[b.id] = r
    left = {b.id: b.qty for b in buyers if b.qty > 0}
    top = max((b.limit for b in bs), default=0)
    slow = fast = 0; fills, trace = [], []
    for t in range(ticks):
        steps = 0                                               # fast pointer: up to 2 tiers ahead
        while steps < 2 and fast + 1 < len(tiers) and tiers[fast + 1][0] <= top and demand.get(tiers[fast + 1][0], 0) >= min_demand:
            fast += 1; steps += 1
        price, qty = tiers[slow]
        for b in sorted(bs, key=lambda b: (b.seq)):               # first come, first served at this tier
            if t < rank[b.id] * wait_per_buyer or left[b.id] <= 0 or b.limit < price or qty <= 0: continue
            take = min(left[b.id], qty); qty -= take; left[b.id] -= take
            fills.append({"tick": t, "buyer": b.id, "price": price, "qty": take})
        tiers[slow][1] = qty
        if qty == 0 and slow < fast: slow += 1                  # slow pointer: one tier per tick
        trace.append({"tick": t, "slow": slow, "fast": fast, "price": tiers[slow][0], "exit_price": price})
    out = {}
    for b in buyers:
        f = b.qty - left.get(b.id, b.qty)
        st = "FILLED" if f == b.qty else ("RESTING" if b.limit >= tiers[slow][0] or b.limit >= tiers[min(fast + 1, len(tiers) - 1)][0] else "BELOW_MARKET")
        out[b.id] = {"status": st if f < b.qty else "FILLED", "filled": f, "left": b.qty - f, "limit": b.limit}
    return {"fills": fills, "buyers": out, "trace": trace}
