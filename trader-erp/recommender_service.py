"""Recommendation service, separate from the decision gateway. It reads quotes and investor limits, works out where the best
exit is, and tells users through the notification service when the price surges or a better value appears.

Steps in analyse():
 1 run the two-pointer tier queue (queue_pricing) -> exit pointers (the slow pointer's price at each tick)
 2 put each exit pointer in a matrix against investors and mark each investor COST / REVENUE / REFINANCE / BOTH (no category if no limit is reached)  (investors.py)
 3 buy recommendations: investors willing to sell below the final exit pointer, cheapest first
 4 dynamic programming (profit_dp.py): best split of the user's sale across tiers, and best buy/sell sequence over time
All numbers come from the inputs given; investor limits are stated limits, not predictions."""
from __future__ import annotations
import math, time
import investors as INV
import profit_dp as DP
import queue_pricing as QP
from errors import ServiceUnavailable, TraderError, ValidationFailed


def _price(v, name="price"):
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) or v <= 0:
        raise ValidationFailed(f"{name} must be a number above 0", issues=[{"field": name, "code": "range"}])
    return float(v)


class RecommenderService:
    def __init__(self, notifier, surge_pct=0.03, improve_pct=0.02, step_pct=0.01, clock=time.time):
        self.notifier, self.surge, self.improve, self.step, self.clock = notifier, surge_pct, improve_pct, step_pct, clock
        self.watches: dict[tuple, dict] = {}
        self.errors: list[str] = []

    # ---- analysis ---------------------------------------------------------------------------
    def analyse(self, tiers, buyers, demand, investors, qty, cost_basis, ticks=12, fixed_fee=50.0, rate=0.005, buy_qty=None):
        invs = INV.check_investors(investors)
        run = QP.run(tiers, buyers, demand, ticks=ticks)
        prices = INV.exit_pointers(run["trace"])
        if not prices: return {"exit_pointers": [], "matrix": [], "summary": [], "buy": None, "sell_plan": None, "baseline": None, "uplift": 0.0, "trade_plan": None, "queue": run}
        matrix = INV.build_matrix(prices, invs)
        cap = INV.demand_by_tier(prices, invs)
        tiers_cap = [(p, cap[p]) for p in prices]
        plan = DP.max_sell_profit(tiers_cap, qty, cost_basis, fixed_fee, rate)
        base = DP.sell_at_first_tier(tiers_cap, qty, cost_basis, fixed_fee, rate)
        path = [t["price"] for t in run["trace"]]
        return {"exit_pointers": prices, "matrix": matrix, "summary": INV.summarise(prices, matrix),
                "buy": INV.buy_recommendations(prices[-1], invs, buy_qty or qty) if any(i.ask is not None and i.ask < prices[-1] for i in invs) else {"exit_price": prices[-1], "offers": [], "filled": 0, "total_saving": 0.0},
                "sell_plan": plan, "baseline": base, "uplift": round(plan["profit"] - base["profit"], 6),
                "trade_plan": DP.max_trade_profit(path, fixed_fee / max(qty, 1)), "queue": run}

    # ---- alerts -----------------------------------------------------------------------------
    def watch(self, user, bank, baseline_price, qty, cost_basis, side="sell", target=None, audiences=("trader",)):
        if not str(user or "").strip() or not str(bank or "").strip(): raise ValidationFailed("user and bank are required", issues=[{"field": "user/bank", "code": "required"}])
        if side not in ("sell", "buy"): raise ValidationFailed("side must be sell or buy", issues=[{"field": "side", "code": "choice"}])
        if not isinstance(qty, int) or isinstance(qty, bool) or qty < 1: raise ValidationFailed("quantity must be a whole number of at least 1", issues=[{"field": "qty", "code": "range"}])
        w = {"user": user.strip(), "bank": bank.strip(), "base": _price(baseline_price, "baseline_price"), "qty": qty, "cost": _price(cost_basis, "cost_basis"),
             "side": side, "target": _price(target, "target") if target is not None else None, "aud": tuple(audiences), "last_surge": None, "last_better": None}
        self.watches[(w["user"], w["bank"], side)] = w
        return w

    def _send(self, event, w, reason, key):
        try:
            d = self.notifier.notify(event, list(w["aud"]), {"bank": w["bank"], "reason": reason}, key=key)
            return [x.status for x in d]
        except Exception as e:                                         # a mail failure must never stop the service
            self.errors.append(f"{type(e).__name__}: {e}"); return ["failed"]

    def on_quote(self, bank, price, snapshot=None):
        """Call with each new quote. snapshot (optional) = dict of the analyse() inputs for this bank. Returns the alerts raised."""
        price = _price(price); alerts = []
        for w in list(self.watches.values()):
            if w["bank"] != bank: continue
            if w["side"] == "sell":
                gain = price / w["base"] - 1
                if gain >= self.surge and (w["last_surge"] is None or price >= w["last_surge"] * (1 + self.step)):
                    w["last_surge"] = price
                    r = f"{bank} rose {gain*100:.1f}% to Bs {price:.2f} from Bs {w['base']:.2f}. Review your sale."
                    alerts.append({"kind": "price_surge", "user": w["user"], "price": price, "status": self._send("price_surge", w, r, f"surge-{w['user']}-{bank}-{price:.2f}")})
                if snapshot:
                    try: res = self.analyse(**snapshot, qty=w["qty"], cost_basis=w["cost"])
                    except TraderError as e: self.errors.append(f"{e.code}: {e}"); continue
                    sp, bl = res["sell_plan"], res["baseline"]
                    if sp and bl and sp["sold"] and bl["sold"]:
                        per_plan, per_base = sp["profit"] / sp["sold"], bl["profit"] / bl["sold"]
                        gap = (per_plan - per_base) / price            # improvement as a share of the current price
                        if per_plan > 0 and gap >= self.improve and (w["last_better"] is None or per_plan >= w["last_better"] * (1 + self.step)):
                            w["last_better"] = per_plan
                            r = f"Splitting your {sp['sold']} shares across {len(sp['plan'])} price level(s) gives Bs {per_plan:.2f} profit per share, against Bs {per_base:.2f} selling at the first level: Bs {per_plan-per_base:.2f} more per share ({gap*100:.1f}% of the price). Estimate from the investor limits on file."
                            alerts.append({"kind": "better_value", "user": w["user"], "price": price, "status": self._send("better_value", w, r, f"better-{w['user']}-{bank}-{per_plan:.2f}")})
            else:
                best = self._best_ask(snapshot)
                limit = w["target"] if w["target"] is not None else w["base"]
                if best is not None and best[0] <= limit * (1 - self.improve) and (w["last_better"] is None or best[0] <= w["last_better"] * (1 - self.step)):
                    w["last_better"] = best[0]
                    r = f"Investor {best[1]} will sell {best[2]} shares of {bank} at Bs {best[0]:.2f}, {(1-best[0]/limit)*100:.1f}% below your target of Bs {limit:.2f}."
                    alerts.append({"kind": "better_buy", "user": w["user"], "price": best[0], "status": self._send("better_buy", w, r, f"buy-{w['user']}-{bank}-{best[0]:.2f}")})
        return alerts

    @staticmethod
    def _best_ask(snapshot):
        if not snapshot or not snapshot.get("investors"): return None
        try: invs = INV.check_investors(snapshot["investors"])
        except TraderError: return None
        asks = [(i.ask, i.id, i.qty) for i in invs if i.ask is not None]
        return min(asks) if asks else None
