"""Trader ERP pipeline. Nodes are plain functions over a state dict, so they run (and test) without
LangGraph. build_graph() wires the same nodes into a LangGraph StateGraph when langgraph is installed.

System-design roles:  load_context = load balancer, refresh_market = cache, value = database,
propose_strategies = strategy service, simulate = frontend-facing service, critique = race/rule guard,
rank_and_explain = sharded by strategy type, human_approval = frontend step, log = append-only audit.
All prices and volatilities here are assumptions; this is not financial advice and places no orders.
"""
from __future__ import annotations
import json, random, statistics, time
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from validation import validate_request
from quotes import QuoteStore, Quote
from shards import ShardRouter

FEE_RATE = 0.005          # assumed round-trip fee per sale
POSITION_CAP = 50_000.0   # Bs, assumed
PARTICIPATION = 0.2       # assumed max share of daily volume sold per day
VOL = 0.015               # assumed daily volatility
PATHS = 2000


class FairValueRepo:
    """Database role. Replace with a real store; values come from the valuation model."""
    def __init__(self, ranges: dict[str, tuple[float, float]]):
        self.ranges = ranges
    def get(self, bank_id: str):
        return self.ranges.get(bank_id)


# --- nodes -------------------------------------------------------------------------------
def load_context(s: dict) -> dict:
    res = validate_request(s.get("request"))
    if not res.ok:
        return {**s, "status": "INVALID", "issues": [asdict(i) for i in res.issues]}
    memory = s.get("memory") or {}     # Meko memory snapshot, injected by the caller
    return {**s, "req": res.value, "context": {"algorithms": ["ladder", "threshold", "time_slices",
            "wait_fair_value", "exit_now"], "memory_notes": len(memory)}, "status": "OK", "retries": 0}


def refresh_market(s: dict, store: QuoteStore, fresh: Callable[[str], Quote | None] | None = None) -> dict:
    if s["status"] != "OK":
        return s
    bank = s["req"].bank_id
    if fresh:
        try:
            q = fresh(bank)
            if q is not None:
                store.put(q)
        except Exception:
            pass                           # fall back to cache below
    with store.lease(bank) as q:           # held while this step reads; stale marks wait for release
        if q is None:
            return {**s, "status": "NO_QUOTE", "issues": [{"field": "quote", "code": "required",
                    "message": "no quote available, enter one"}]}
        return {**s, "quote": q, "quote_version": q.version, "quote_stale": q.stale}


def value(s: dict, repo: FairValueRepo) -> dict:
    if s["status"] != "OK":
        return s
    fv = repo.get(s["req"].bank_id)
    if not fv:
        return {**s, "status": "NO_FAIR_VALUE", "issues": [{"field": "fair_value", "code": "required",
                "message": "no fair-value range stored for this bank"}]}
    return {**s, "fair_low": fv[0], "fair_high": fv[1]}


def propose_strategies(s: dict) -> dict:
    if s["status"] != "OK":
        return s
    p, lo, hi = s["quote"].price, s["fair_low"], s["fair_high"]
    mid = (lo + hi) / 2
    floor = s["req"].min_price or 0
    cands = {
        "ladder": {"start": max(mid, floor), "step": 0.02, "tranches": 4},
        "threshold": {"limit": max(mid, floor)},
        "time_slices": {"slices": 5},
        "wait_fair_value": {"limit": max(lo, floor)},
        "exit_now": {},
    }
    t = s["req"].strategy_types
    return {**s, "candidates": [{"type": k, "name": k, "params": v} for k, v in cands.items() if k in t]}


def _days(s) -> int:
    return max(1, (s["req"].window_end - s["req"].window_start).days)


def _sell_prices(c, path, shares):
    """Return list of (qty, price) sold along one path; unsold shares go at the last price."""
    t, prm, n = c["type"], c["params"], len(path)
    sold, left = [], shares
    if t == "exit_now":
        return [(shares, path[0])]
    if t == "time_slices":
        k = prm["slices"]; q = shares // k
        for i in range(k):
            sold.append((q if i < k - 1 else shares - q * (k - 1), path[min(n - 1, round(i * (n - 1) / max(1, k - 1)))]))
        return sold
    if t in ("threshold", "wait_fair_value"):
        for px in path:
            if px >= prm["limit"]:
                return [(shares, px)]
        return [(shares, path[-1])]
    if t == "ladder":
        k = prm["tranches"]; q = shares // k
        for i in range(k):
            lim = prm["start"] * (1 + prm["step"] * i)
            qty = q if i < k - 1 else left
            hit = next((px for px in path if px >= lim), None)
            sold.append((qty, hit if hit is not None else path[-1])); left -= qty
        return sold
    raise ValueError(c["type"])


def simulate(s: dict, seed: int = 7) -> dict:
    if s["status"] != "OK":
        return s
    rng = random.Random(seed)
    n, p0, shares = _days(s) + 1, s["quote"].price, s["req"].shares
    out = []
    for c in s["candidates"]:
        nets, hits = [], 0
        for _ in range(PATHS):
            path, x = [p0], p0
            for _ in range(n - 1):
                x *= 1 + rng.gauss(0, VOL); path.append(x)
            fills = _sell_prices(c, path, shares)
            gross = sum(q * px for q, px in fills)
            nets.append(gross * (1 - FEE_RATE) / shares)
            lim = c["params"].get("limit", c["params"].get("start"))
            hits += 1 if (lim is None or any(px >= lim for px in path)) else 0
        nets.sort()
        out.append({**c, "expected_net": round(statistics.fmean(nets), 4), "p10_net": round(nets[len(nets) // 10], 4),
                    "fill_chance": round(hits / PATHS, 3), "fee_rate": FEE_RATE})
    return {**s, "results": out}


def critique(s: dict) -> dict:
    if s["status"] != "OK":
        return s
    flags, q, shares = [], s["quote"], s["req"].shares
    if s.get("quote_stale"):
        flags.append("stale_quote")
    if shares * q.price > POSITION_CAP:
        flags.append("position_cap")
    if q.volume is not None and shares > PARTICIPATION * q.volume * _days(s):
        flags.append("thin_market")
    if q.volume is None:
        flags.append("volume_unknown")
    retry = ("stale_quote" in flags) and s.get("retries", 0) < 2
    return {**s, "flags": flags, "retry": retry, "retries": s.get("retries", 0) + (1 if retry else 0)}


def rank_and_explain(s: dict, router: ShardRouter) -> dict:
    if s["status"] != "OK":
        return s
    ranked = router.rank_all(s["results"])
    best = ranked[0]
    txt = (f"{best['name']} has the best expected net price {best['expected_net']:.2f} "
           f"(10th percentile {best['p10_net']:.2f}, fill chance {best['fill_chance']:.0%}). "
           f"Flags: {', '.join(s['flags']) or 'none'}. Assumed volatility {VOL:.1%} a day, fee {FEE_RATE:.1%}; not advice.")
    return {**s, "ranked": ranked, "explanation": txt, "decision": "PROPOSED"}


def human_approval(s: dict) -> dict:
    """The frontend shows s['ranked'] and calls approve() below; the graph pauses here."""
    return s


def approve(s: dict, store: QuoteStore, tolerance: float = 0.02, action: str = "approve") -> dict:
    """Frontend action. Re-checks the quote just before accepting."""
    if s.get("decision") != "PROPOSED":
        return {**s, "decision": "REJECTED", "reason": "nothing proposed"}
    if action != "approve":
        return {**s, "decision": "REJECTED", "reason": "trader rejected"}
    cur = store.get(s["req"].bank_id)
    if cur is None or cur.stale:
        return {**s, "decision": "EXPIRED", "reason": "quote missing or stale"}
    moved = abs(cur.price - s["quote"].price) / s["quote"].price
    if cur.version != s["quote_version"] and moved > tolerance:
        return {**s, "decision": "EXPIRED", "reason": f"quote moved {moved:.1%}, run again"}
    return {**s, "decision": "APPROVED"}


def log(s: dict, path: str | Path = "decisions.jsonl") -> dict:
    rec = {"at": datetime.now(timezone.utc).isoformat(), "status": s["status"], "decision": s.get("decision"),
           "issues": s.get("issues"), "flags": s.get("flags"), "explanation": s.get("explanation"),
           "quote_version": s.get("quote_version"), "ranked": [{k: r[k] for k in ("name", "shard", "expected_net", "p10_net", "fill_chance")}
                                                              for r in s.get("ranked", [])]}
    with open(path, "a") as f:
        f.write(json.dumps(rec) + "\n")
    return {**s, "logged": True}


def run(request: dict, store: QuoteStore, repo: FairValueRepo, router: ShardRouter | None = None,
        fresh=None, memory=None, log_path="decisions.jsonl") -> dict:
    router = router or ShardRouter()
    s = load_context({"request": request, "memory": memory})
    s = refresh_market(s, store, fresh); s = value(s, repo)
    while True:
        s = propose_strategies(s); s = simulate(s); s = critique(s)
        if not s.get("retry"):
            break
        # a stale quote is re-read (fresh feed or cache) up to twice, then the flag stays on the result
        s = refresh_market(s, store, fresh)
    s = rank_and_explain(s, router); s = human_approval(s)
    return log(s, log_path)


def build_graph(store: QuoteStore, repo: FairValueRepo, router: ShardRouter | None = None, fresh=None, log_path="decisions.jsonl"):
    """LangGraph wiring of the same nodes. Needs `pip install langgraph`; not run in this repo's tests."""
    from langgraph.graph import StateGraph, END          # type: ignore
    from langgraph.checkpoint.memory import MemorySaver  # type: ignore
    router = router or ShardRouter()
    g = StateGraph(dict)
    g.add_node("load_context", load_context)
    g.add_node("refresh_market", lambda s: refresh_market(s, store, fresh))
    g.add_node("value", lambda s: value(s, repo))
    g.add_node("propose_strategies", propose_strategies)
    g.add_node("simulate", simulate)
    g.add_node("critique", critique)
    g.add_node("rank_and_explain", lambda s: rank_and_explain(s, router))
    g.add_node("human_approval", human_approval)
    g.add_node("log", lambda s: log(s, log_path))
    g.set_entry_point("load_context")
    g.add_edge("load_context", "refresh_market"); g.add_edge("refresh_market", "value")
    g.add_edge("value", "propose_strategies"); g.add_edge("propose_strategies", "simulate"); g.add_edge("simulate", "critique")
    g.add_conditional_edges("critique", lambda s: "refresh_market" if s.get("retry") else "rank_and_explain")
    g.add_edge("rank_and_explain", "human_approval"); g.add_edge("human_approval", "log"); g.add_edge("log", END)
    return g.compile(checkpointer=MemorySaver(), interrupt_before=["human_approval"])
