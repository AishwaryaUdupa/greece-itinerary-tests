"""Recommendation service: when a request is NO GO, say what would make it GO and which path raises expected price.
All numbers come from decision.decide() and a seeded simulation; volatility 1.5% a day is an assumption."""
from __future__ import annotations
import math, random, statistics
import decision as D
from roles import policy, ALL

FEE = 0.005


def _sim(strategy, fair, price, shares, days, o, n=600, seed=11):
    r, steps, low = random.Random(seed), max(1, round(days)) + 1, fair * D.LOW
    k = int(o.get("slices") or (5 if strategy == "time_slices" else 4))
    lim = {"threshold": o.get("limit") or fair, "wait_fair_value": low, "ladder": o.get("limit") or max(price, low)}.get(strategy)
    nets = []
    for _ in range(n):
        path, x = [price], price
        for _ in range(steps - 1):
            x *= 1 + D.VOL * r.gauss(0, 1); path.append(x)
        first = lambda l: next((p for p in path if p >= l), path[-1])
        if strategy == "exit_now": g = shares * path[0]
        elif strategy == "time_slices":
            q = shares // k; g = sum((q if j < k - 1 else shares - q * (k - 1)) * path[min(steps - 1, round(j * (steps - 1) / max(1, k - 1)))] for j in range(k))
        elif strategy == "ladder":
            q = shares // k; left = shares; g = 0
            for j in range(k):
                qty = q if j < k - 1 else left; g += qty * first(lim * (1 + 0.02 * j)); left -= qty
        else: g = shares * first(lim)
        nets.append(g * (1 - FEE) / shares)
    nets.sort(); return statistics.fmean(nets), nets[len(nets) // 10]


def fixes(role, strategy, fair, price, shares, days, age, currency, o, result):
    """One concrete change per failed gate, each re-checked by the caller."""
    p, out, low = policy(role), [], fair * D.LOW
    reach = 2 * D.VOL * math.sqrt(days)
    for g in result["gates"]:
        if g["status"] != "fail": continue
        n = g["name"]
        if n == "position": out.append({"gate": n, "change": {"shares": int(p["cap_bs"] // price)}, "text": f"sell at most {int(p['cap_bs'] // price)} shares to stay under the cap"})
        elif n == "cost":
            need = math.ceil(2 * o.get("fee", 50) / (p["max_fee_share"] * price)); out.append({"gate": n, "change": {"shares": need}, "text": f"sell at least {need} shares so fees stay under {p['max_fee_share']:.0%}"})
        elif n == "data": out.append({"gate": n, "change": {"quote_age_min": 0}, "text": f"enter a fresh quote (under {p['max_quote_age_min']} minutes old)"})
        elif n == "market depth" and o.get("volume"):
            d = math.ceil(shares / (D.PARTICIPATION * o["volume"])); out.append({"gate": n, "change": {"window_days": d}, "text": f"extend the window to {d} days, or sell fewer shares"})
        elif n == "currency": out.append({"gate": n, "change": {"strategy": "exit_now"}, "text": "wait for calm, or use exit now if you want out"})
        elif n == "strategy" and strategy == "threshold":
            lim = round(price * (1 + reach * 0.9), 2); out.append({"gate": n, "change": {"limit": lim}, "text": f"lower the limit to Bs {lim} (within typical reach)"})
        elif n == "strategy" and strategy == "ladder":
            lim = round(price * (1 + reach * 0.9), 2); out.append({"gate": n, "change": {"limit": lim}, "text": f"start the first rung at Bs {lim}"})
        elif n == "strategy" and strategy == "time_slices":
            k = max(1, min(int(days), int(shares), 5)); out.append({"gate": n, "change": {"slices": k}, "text": f"use {k} slices"})
        elif n == "strategy" and strategy == "exit_now": out.append({"gate": n, "change": {}, "text": f"price is below the low end Bs {low:.2f}: hold or use wait for fair value"})
        elif n == "strategy" and strategy == "wait_fair_value": out.append({"gate": n, "change": {}, "text": "price is already in range: use threshold" if price >= low else "extend the window to at least 5 days"})
        elif n == "role": out.append({"gate": n, "change": {}, "text": "ask an admin to enable this strategy, or pick one your role allows"})
    return out


def recommend(role, strategy, bank, fair, price, shares, days, age, currency, **o):
    """Returns the failed gates' fixes, GO alternatives, and a path whose expected net price only rises."""
    base = D.decide(role, strategy, bank, fair, price, shares, days, age, currency, **o)
    if base["decision"] == "GO": return {"decision": "GO", "fixes": [], "alternatives": [], "path": [], "suggested_prices": []}
    low, reach = fair * D.LOW, 2 * D.VOL * math.sqrt(max(days, 1)) if isinstance(days, (int, float)) else 0
    ok = all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in (fair, price, shares, days, age))
    if not ok or price <= 0 or shares < 1 or days < 1:
        return {"decision": base["decision"], "fixes": [{"gate": "data", "change": {}, "text": "complete the price, shares, window and quote time first"}], "alternatives": [], "path": [], "suggested_prices": []}
    alts = []
    for s in policy(role)["strategies"]:
        for lim in ([None] if s in ("exit_now", "time_slices", "wait_fair_value") else [None, round(price * (1 + reach * 0.5), 2), round(price * (1 + reach * 0.9), 2)]):
            oo = {**o, "limit": lim if lim else (o.get("limit") if s == strategy else None)}
            r = D.decide(role, s, bank, fair, price, shares, days, age, currency, **oo)
            if r["decision"] == "GO":
                e, p10 = _sim(s, fair, price, shares, days, oo); alts.append({"strategy": s, "limit": oo.get("limit"), "expected_net": round(e, 4), "p10_net": round(p10, 4)})
    alts.sort(key=lambda a: (a["expected_net"], a["p10_net"]))
    path, best = [], -1
    for a in alts:                                           # keep only steps that raise expected net
        if a["expected_net"] > best + 1e-9: path.append(a); best = a["expected_net"]
    prices = [round(price * (1 + reach * f), 2) for f in (0.25, 0.5, 0.75, 0.9)]
    return {"decision": base["decision"], "fixes": fixes(role, strategy, fair, price, shares, days, age, currency, o, base),
            "alternatives": sorted(alts, key=lambda a: -a["expected_net"])[:5], "path": path, "suggested_prices": prices}
