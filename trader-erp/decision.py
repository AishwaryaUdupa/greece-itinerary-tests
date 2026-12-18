"""GO / NO GO for selling a holding with one strategy type. Mirrors web/index.html (parity-tested).
Fair-value range is an assumption: low = 85% and high = 115% of the stored fair value.
Volatility 1.5% a day is an assumption. Decision support only; places no orders."""
from __future__ import annotations
import math
from roles import policy, approval_route

LOW, HIGH, VOL, PARTICIPATION = 0.85, 1.15, 0.015, 0.2


def _g(name, status, detail): return {"name": name, "status": status, "detail": detail}


def decide(role, strategy, bank, fair_value, price, shares, window_days, quote_age_min, currency,
           roe=None, volume=None, fee_bs=50.0, limit=None, slices=5, rungs=4):
    p = policy(role)
    if not p["can_propose"]:
        return {"decision": "NO ACCESS", "gates": [_g("role", "fail", f"{p['label']} cannot run strategies; approve pending items instead")], "route": []}
    gates = []
    def add(*a): gates.append(_g(*a))
    ok_num = lambda v: v is not None and isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
    # access
    add("role", "pass" if strategy in p["strategies"] else "fail",
        f"{strategy} {'is' if strategy in p['strategies'] else 'is not'} available to {p['label']}")
    # data
    if not ok_num(fair_value) or fair_value <= 0:
        add("data", "fail", f"no fair value on file for {bank or 'this bank'}")
    elif not ok_num(price) or price <= 0:
        add("data", "fail", "a real market price is required")
    elif not ok_num(shares) or shares < 1 or shares != int(shares):
        add("data", "fail", "shares must be a whole number of at least 1")
    elif not ok_num(window_days) or window_days < 1:
        add("data", "fail", "window must be at least 1 day")
    elif not ok_num(quote_age_min) or quote_age_min > p["max_quote_age_min"]:
        add("data", "fail", f"quote is older than {p['max_quote_age_min']} minutes or has no timestamp")
    else:
        add("data", "warn" if roe is None else "pass", "ROE missing, valuation uses a fallback" if roe is None else "fair value, price and fresh quote present")
    if gates[-1]["name"] == "data" and gates[-1]["status"] == "fail":
        return {"decision": "NO GO", "gates": gates, "route": []}
    low, high = fair_value * LOW, fair_value * HIGH
    exit_now = strategy == "exit_now"
    # currency
    if currency == "stress":
        add("currency", "pass" if exit_now else "fail", "stress: only a protective exit is allowed" if exit_now else "currency stress: selling later is not advised")
    elif currency == "watch":
        add("currency", "fail" if (p["block_on_watch"] and not exit_now) else "warn", "currency on watch")
    else:
        add("currency", "pass", "calm")
    value = price * shares
    add("position", "pass" if value <= p["cap_bs"] else "fail", f"position Bs {value:,.0f} vs cap Bs {p['cap_bs']:,.0f}")
    share = 2 * fee_bs / value
    add("cost", "pass" if share <= p["max_fee_share"] else "fail", f"round-trip fees {share:.2%} of position (limit {p['max_fee_share']:.0%})")
    if volume is None:
        add("market depth", "warn", "daily volume unknown; shares trade rarely")
    else:
        need = shares / (PARTICIPATION * volume)
        bad = need > window_days
        add("market depth", ("fail" if p["block_thin"] else "warn") if bad else "pass", f"needs {need:.1f} days at {PARTICIPATION:.0%} of volume; window {window_days:g}")
    reach = 2 * VOL * math.sqrt(window_days)
    # strategy gate
    if strategy == "exit_now":
        ok = currency == "stress" or price >= low
        add("strategy", "pass" if ok else "fail", "protective exit" if currency == "stress" else (f"price at or above low end Bs {low:.2f}" if ok else f"price below low end Bs {low:.2f}: selling now gives away value"))
    elif strategy == "threshold":
        lim = limit if ok_num(limit) else fair_value
        if lim <= price: add("strategy", "fail", "limit is not above price: use exit now")
        elif lim / price - 1 > reach: add("strategy", "fail", f"limit needs +{lim/price-1:.1%}, typical reach in window is +{reach:.1%}")
        else: add("strategy", "warn" if lim > high else "pass", f"limit Bs {lim:.2f} within reach (+{lim/price-1:.1%} of +{reach:.1%})")
    elif strategy == "ladder":
        start = limit if ok_num(limit) else max(price, low)
        if shares < rungs: add("strategy", "fail", f"needs at least {rungs} shares for {rungs} rungs")
        elif start / price - 1 > reach: add("strategy", "fail", f"first rung needs +{start/price-1:.1%}, typical reach is +{reach:.1%}")
        else: add("strategy", "pass", f"{rungs} rungs from Bs {start:.2f}, step +2%")
    elif strategy == "time_slices":
        if slices > window_days or shares < slices: add("strategy", "fail", "slices exceed window days or shares")
        else: add("strategy", "warn" if price < low else "pass", "selling below low end" if price < low else f"{slices} slices across {window_days:g} days")
    elif strategy == "wait_fair_value":
        if price >= low: add("strategy", "fail", f"price already at or above low end Bs {low:.2f}: use threshold or exit")
        elif window_days < 5: add("strategy", "fail", "waiting needs a window of at least 5 days")
        else: add("strategy", "pass", f"waiting for Bs {low:.2f}; price is {1-price/low:.1%} below")
    else:
        add("strategy", "fail", f"unknown strategy {strategy}")
    decision = "GO" if all(g["status"] != "fail" for g in gates) else "NO GO"
    return {"decision": decision, "gates": gates, "route": approval_route(role, value) if decision == "GO" else []}
