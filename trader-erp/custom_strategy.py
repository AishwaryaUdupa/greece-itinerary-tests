"""Custom strategy: the user picks (and may edit) one of the recommended sale plans, new investors sized from the market cap are
added to the market, and the plan is tested against the baselines on the same simulated price paths.

 1 new_entrants()   synthetic new investors sized from the market cap: buyers, sellers, two-sided and REFINANCE candidates
 2 options()        recommended plans for the user: first tier (baseline), DP best split, DP best split limited to tiers the price
                    is likely to reach (reach-aware)
 3 pick()           the user chooses a plan and may change quantities per tier; checked against tier demand and the holding
 4 compare()        every plan is run on the SAME seeded price paths (paired), so differences are not luck of the draw

Assumptions, all editable: daily volatility 1.5% with no drift, tier ladder in 1% steps, demand at the current price fills in full, and only `fill_rate` of a higher tier's demand is
really there when the price reaches it, unsold shares go at the last price of the window, fees are a fixed fee per tier used plus a rate.
Shares outstanding are an example (banks.csv has none). This is an illustration on simulated data, not a measured margin, and it
places no orders."""
from __future__ import annotations
import math, random, statistics
from dataclasses import dataclass
import investors as INV
import profit_dp as DP
from errors import ValidationFailed
from investors import Investor

VOL = 0.015


def _bad(msg, field, code="range"): return ValidationFailed(msg, issues=[{"field": field, "code": code}])
def _pos(v, name):
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) or v <= 0: raise _bad(f"{name} must be a number above 0", name)
    return float(v)
def _whole(v, name, lo=1, hi=None):
    if not isinstance(v, int) or isinstance(v, bool) or v < lo or (hi is not None and v > hi): raise _bad(f"{name} must be a whole number of at least {lo}", name)
    return v
def _frac(v, name):
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not (0 < v <= 1): raise _bad(f"{name} must be above 0 and at most 1", name)
    return float(v)


def market_cap(price, shares_outstanding):
    return _pos(price, "price") * _whole(shares_outstanding, "shares_outstanding")


# ---- 1 new investors from the market cap ---------------------------------------------------------------------------------
def new_entrants(price, shares_outstanding, n=30, float_pct=0.2, entrant_share=0.25, seed=7, prefix="new"):
    """n new investors who together hold entrant_share of the free float (float_pct of the shares outstanding).
    Mix: 40% buyers, 20% sellers, 25% REFINANCE candidates (ask + reinvest), 15% two-sided. Limits sit within about -3% to +9% of price."""
    price = _pos(price, "price"); so = _whole(shares_outstanding, "shares_outstanding"); n = _whole(n, "n", 1, 500)
    fl, es = _frac(float_pct, "float_pct"), _frac(entrant_share, "entrant_share")
    rnd = random.Random(seed); total = so * fl * es
    w = [rnd.uniform(0.5, 1.5) for _ in range(n)]; s = sum(w); out = []
    for k in range(n):
        qty = max(1, int(total * w[k] / s)); cost = round(price * rnd.uniform(0.8, 1.1), 4); r = rnd.random()
        up = lambda lo, hi: round(price * (1 + rnd.uniform(lo, hi)), 4)
        if r < 0.40: inv = Investor(f"{prefix}-{k+1:03d}", cost, qty, bid=up(-0.01, 0.09))
        elif r < 0.60: inv = Investor(f"{prefix}-{k+1:03d}", cost, qty, ask=up(0.0, 0.08))
        elif r < 0.85: inv = Investor(f"{prefix}-{k+1:03d}", cost, qty, ask=up(0.0, 0.08), reinvest=True)
        else: inv = Investor(f"{prefix}-{k+1:03d}", cost, qty, bid=up(-0.03, 0.0), ask=up(0.02, 0.08))
        out.append(inv)
    return out


# ---- market: tier ladder, simulated paths --------------------------------------------------------------------------------
def tier_ladder(price, steps=8, step_pct=0.01):
    price = _pos(price, "price"); steps = _whole(steps, "steps", 1, 60); step_pct = _frac(step_pct, "step_pct")
    return [round(price * (1 + k * step_pct), 4) for k in range(steps + 1)]


def simulate_paths(price, days=10, vol=VOL, n=2000, seed=11):
    """[(highest price seen, last price)] per path. Daily log-normal steps with a mean change of exactly 0 (the price is a martingale). The start price counts as seen."""
    price = _pos(price, "price"); days = _whole(days, "days", 1, 250); n = _whole(n, "n", 10, 100000); vol = _pos(vol, "vol")
    rnd = random.Random(seed); out = []
    for _ in range(n):
        p = hi = price
        for _ in range(days):
            p *= math.exp(rnd.gauss(-vol * vol / 2, vol)); hi = max(hi, p)      # mean step is exactly 0%: no built-in edge
        out.append((hi, p))
    return out


def reach_probability(paths, tier_price): return sum(1 for hi, _ in paths if hi >= tier_price) / len(paths)


# ---- 2 recommended options, 3 user pick ----------------------------------------------------------------------------------
@dataclass(frozen=True)
class Plan:
    id: str
    label: str
    legs: tuple            # ((price, qty), ...)
    source: str = "recommendation"


def _legs(plan): return tuple((a["price"], a["qty"]) for a in plan["plan"])


def options(tiers_cap, qty, cost_basis, paths, fixed_fee=50.0, rate=0.005, min_reach=0.5):
    qty = _whole(qty, "qty"); cost_basis = _pos(cost_basis, "cost_basis")
    base = DP.sell_at_first_tier(tiers_cap, qty, cost_basis, fixed_fee, rate)
    best = DP.max_sell_profit(tiers_cap, qty, cost_basis, fixed_fee, rate)
    near = [(p, c) for p, c in tiers_cap if reach_probability(paths, p) >= min_reach]
    aware = DP.max_sell_profit(near, qty, cost_basis, fixed_fee, rate)
    return [Plan("first_tier", "Sell at the first tier with buyers", _legs(base)),
            Plan("dp_split", "Best split across all tiers (dynamic programming)", _legs(best)),
            Plan("reach_aware", f"Best split using only tiers the price reaches at least {min_reach:.0%} of the time", _legs(aware))]


def pick(opts, plan_id, tiers_cap, qty, edits=None, name="custom"):
    """The user's choice. edits: {tier price: quantity} replaces that tier's quantity (0 removes it). Checked against demand and the holding."""
    chosen = next((o for o in opts if o.id == plan_id), None)
    if chosen is None: raise ValidationFailed("unknown plan", issues=[{"field": "plan_id", "code": "choice"}])
    legs = dict(chosen.legs); cap = dict(tiers_cap)
    for p, q in (edits or {}).items():
        if p not in cap: raise ValidationFailed(f"{p} is not a tier in this market", issues=[{"field": "price", "code": "choice"}])
        if not isinstance(q, int) or isinstance(q, bool) or q < 0: raise _bad("edited quantity must be a whole number, 0 or more", "qty")
        if q > cap[p]: raise ValidationFailed(f"only {cap[p]} shares of demand at {p}", issues=[{"field": "qty", "code": "range"}])
        if q: legs[p] = q
        else: legs.pop(p, None)
    if sum(legs.values()) > qty: raise ValidationFailed(f"plan sells {sum(legs.values())} shares but the holding is {qty}", issues=[{"field": "qty", "code": "range"}])
    return Plan(name, f"Your pick: {chosen.label}" + (" (edited)" if edits else ""), tuple(sorted(legs.items())), source=f"picked:{plan_id}")


# ---- 4 evaluation on shared paths -----------------------------------------------------------------------------------------
def outcome_detail(plan, path, qty, cost_basis, fixed_fee, rate, fill_rate, start):
    """(profit, fees, gross proceeds) for one path. Fees are paid to the banker."""
    hi, last = path; profit = fees = gross = 0.0; sold = 0
    for p, q in plan.legs:
        if p <= start: x = q                                        # demand that is there now fills in full
        else: x = int(q * fill_rate) if hi >= p else 0              # a higher tier only fills if the price reached it, and only part of it
        if x: profit += x * (p * (1 - rate) - cost_basis) - fixed_fee; fees += fixed_fee + rate * x * p; gross += x * p; sold += x
    left = qty - sold                                                # unsold shares go at the last price of the window
    if left > 0: profit += left * (last * (1 - rate) - cost_basis) - fixed_fee; fees += fixed_fee + rate * left * last; gross += left * last
    return profit, fees, gross


def outcome(plan, path, qty, cost_basis, fixed_fee, rate, fill_rate, start):
    return outcome_detail(plan, path, qty, cost_basis, fixed_fee, rate, fill_rate, start)[0]


def earnings(plans, paths, qty, cost_basis, start, fixed_fee=50.0, rate=0.005, fill_rate=0.7):
    """Who earns what, averaged over the paths. banker = fees paid (revenue before the banker's own costs, which are not known).
    investor = the selling investor's net profit and its return on the cost of the shares sold."""
    out = []
    for pl in plans:
        d = [outcome_detail(pl, pa, qty, cost_basis, fixed_fee, rate, fill_rate, start) for pa in paths]
        gross, fees, prof = (statistics.fmean(x[i] for x in d) for i in (2, 1, 0))
        out.append({"id": pl.id, "banker_fees": round(fees, 2), "banker_fee_pct_of_proceeds": round(100 * fees / gross, 3),
                    "investor_profit": round(prof, 2), "investor_return_pct": round(100 * prof / (qty * cost_basis), 3)})
    return out


def counterparties(ladder, investors):
    """Other investors at each price by stated limits: what sellers would book (qty x (price - cost)) and what refinancers put back in."""
    s = INV.summarise(ladder, INV.build_matrix(ladder, investors))
    return [{"price": r["price"], "seller_profit": round(r["investor_profit"], 2), "refinance_qty": r["refinance_qty"], "reinvested": round(r["reinvested"], 2), "buy_qty": r["buy_qty"]} for r in s]


def compare(plans, paths, qty, cost_basis, start, fixed_fee=50.0, rate=0.005, fill_rate=0.7, baseline_id="first_tier"):
    fill_rate = _frac(fill_rate, "fill_rate"); res = {pl.id: [outcome(pl, pa, qty, cost_basis, fixed_fee, rate, fill_rate, start) for pa in paths] for pl in plans}
    base = res[baseline_id]; out = []
    for pl in plans:
        v = res[pl.id]; d = [a - b for a, b in zip(v, base)]; srt = sorted(v)
        out.append({"id": pl.id, "label": pl.label, "legs": list(pl.legs), "mean_profit": round(statistics.fmean(v), 2),
                    "mean_uplift": round(statistics.fmean(d), 2), "uplift_stderr": round(statistics.pstdev(d) / math.sqrt(len(d)), 2),
                    "win_rate": round(sum(1 for x in d if x > 0) / len(d), 3), "p5_profit": round(srt[int(0.05 * len(srt))], 2)})
    return out


def run_comparison(price, shares_outstanding, existing, qty, cost_basis, days=10, steps=8, n_entrants=30, fill_rate=0.7, pick_id="reach_aware",
                   edits=None, fixed_fee=50.0, rate=0.005, paths_n=2000, seed=11, entrant_seed=7):
    """Same market twice: without and with the new investors. Returns one report per market; the user's pick is compared with the baselines."""
    ladder = tier_ladder(price, steps); paths = simulate_paths(price, days, n=paths_n, seed=seed); rep = {"market_cap": market_cap(price, shares_outstanding), "markets": {}}
    ent = new_entrants(price, shares_outstanding, n=n_entrants, seed=entrant_seed)
    for name, invs in (("existing investors only", list(existing)), ("with new investors from the market cap", list(existing) + ent)):
        cap = INV.demand_by_tier(ladder, invs); tiers_cap = [(p, cap[p]) for p in ladder]
        opts = options(tiers_cap, qty, cost_basis, paths, fixed_fee, rate)
        mine = pick(opts, pick_id, tiers_cap, qty, edits)
        mat = INV.summarise(ladder, INV.build_matrix(ladder, invs))
        rep["markets"][name] = {"investors": len(invs), "refinance_candidates": sum(1 for i in invs if i.reinvest), "demand": {p: c for p, c in tiers_cap if c},
                                "refinance_qty_at_top_tier": mat[-1]["refinance_qty"], "results": compare(opts + [mine], paths, qty, cost_basis, price, fixed_fee, rate, fill_rate),
            "earnings": earnings(opts + [mine], paths, qty, cost_basis, price, fixed_fee, rate, fill_rate), "counterparties": counterparties(ladder, invs)}
    return rep
