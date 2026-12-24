import statistics, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest
import custom_strategy as C
import investors as INV
from investors import Investor
from errors import ValidationFailed

EX = [Investor("a", 8.5, 400, bid=10.2), Investor("b", 9.0, 300, bid=10.5), Investor("c", 8.0, 250, ask=10.4, reinvest=True), Investor("d", 9.5, 200, bid=10.0, ask=10.8)]


def test_entrants_sized_from_market_cap_and_include_refinance_candidates():
    e = C.new_entrants(10.0, 2_000_000, n=60, float_pct=0.2, entrant_share=0.25)
    assert len(e) == 60 and len({i.id for i in e}) == 60
    assert sum(i.qty for i in e) == pytest.approx(2_000_000 * 0.2 * 0.25, rel=0.01)       # entrants hold 25% of a 20% float
    assert any(i.reinvest for i in e) and all(i.ask is not None for i in e if i.reinvest)
    assert any(i.bid is not None and i.ask is None for i in e) and any(i.bid is None and i.ask is not None and not i.reinvest for i in e)
    INV.check_investors(e)                                                                  # every generated investor is valid
    assert e == C.new_entrants(10.0, 2_000_000, n=60) and e != C.new_entrants(10.0, 2_000_000, n=60, seed=8)
    assert C.market_cap(10.0, 2_000_000) == 20_000_000


def test_entrant_and_market_inputs_are_validated():
    for kw in [dict(price=0, shares_outstanding=10), dict(price=10, shares_outstanding=0), dict(price=10, shares_outstanding=10, n=0), dict(price=10, shares_outstanding=10, float_pct=0),
               dict(price=10, shares_outstanding=10, entrant_share=1.5), dict(price=10, shares_outstanding=True)]:
        with pytest.raises(ValidationFailed): C.new_entrants(**kw)
    with pytest.raises(ValidationFailed): C.simulate_paths(10, days=0)
    with pytest.raises(ValidationFailed): C.tier_ladder(10, steps=0)


def test_paths_are_seeded_and_have_no_built_in_drift():
    a, b = C.simulate_paths(10, 10, n=4000, seed=1), C.simulate_paths(10, 10, n=4000, seed=1)
    assert a == b and a != C.simulate_paths(10, 10, n=4000, seed=2)
    assert statistics.fmean(l for _, l in a) == pytest.approx(10.0, abs=0.03)
    assert all(h >= max(10, l) - 1e-9 for h, l in a)
    assert C.reach_probability(a, 10.0) == 1.0 and C.reach_probability(a, 20.0) == 0.0


def test_outcome_rules():
    plan = C.Plan("p", "p", ((10.0, 100), (11.0, 100)))
    cost, fee, rate = 9.0, 10.0, 0.0
    # price never reaches 11: 100 sold at the current price in full, 100 left go at the last price
    low = C.outcome(plan, (10.5, 9.5), 200, cost, fee, rate, 0.5, 10.0)
    assert low == pytest.approx(100 * 1.0 - 10 + 100 * 0.5 - 10)
    # price reaches 11: only half of that tier fills (fill_rate 0.5), the other 50 shares go at the last price
    hit = C.outcome(plan, (11.2, 10.0), 200, cost, fee, rate, 0.5, 10.0)
    assert hit == pytest.approx(100 * 1.0 - 10 + 50 * 2.0 - 10 + 50 * 1.0 - 10)


def test_pick_is_checked_against_demand_and_holding():
    tiers = [(10.0, 200), (10.2, 400), (10.4, 250)]
    paths = C.simulate_paths(10, 10, n=200)
    opts = C.options(tiers, 500, 9.4, paths)
    assert [o.id for o in opts] == ["first_tier", "dp_split", "reach_aware"]
    p = C.pick(opts, "dp_split", tiers, 500, edits={10.4: 0})
    assert 10.4 not in dict(p.legs) and p.source == "picked:dp_split" and p.id == "custom" and "edited" in p.label
    for plan_id, edits in [("nope", None), ("dp_split", {9.9: 5}), ("dp_split", {10.0: 201}), ("dp_split", {10.0: -1}), ("dp_split", {10.2: 400, 10.0: 200, 10.4: 250})]:
        with pytest.raises(ValidationFailed): C.pick(opts, plan_id, tiers, 500, edits)


def test_unedited_pick_equals_the_recommendation_and_runs_repeat():
    r = C.run_comparison(10.0, 2_000_000, EX, qty=2000, cost_basis=9.4, paths_n=500)
    for m in r["markets"].values():
        base = next(x for x in m["results"] if x["id"] == "first_tier")
        assert base["mean_uplift"] == 0 and base["win_rate"] == 0
        cust = next(x for x in m["results"] if x["id"] == "custom"); same = next(x for x in m["results"] if x["id"] == "reach_aware")
        assert cust["legs"] == same["legs"]                                                 # unedited pick = the recommendation
    assert r["markets"]["with new investors from the market cap"]["investors"] == len(EX) + 30
    assert r["markets"]["with new investors from the market cap"]["refinance_candidates"] > r["markets"]["existing investors only"]["refinance_candidates"]
    again = C.run_comparison(10.0, 2_000_000, EX, qty=2000, cost_basis=9.4, paths_n=500)
    assert again == r                                                                       # same seeds, same answer


def test_new_investors_add_demand_so_more_of_the_holding_can_be_placed():
    r = C.run_comparison(10.0, 2_000_000, EX, qty=2000, cost_basis=9.4, paths_n=300)
    a, b = r["markets"]["existing investors only"], r["markets"]["with new investors from the market cap"]
    assert sum(a["demand"].values()) < sum(b["demand"].values())
    assert sum(q for _, q in next(x for x in a["results"] if x["id"] == "first_tier")["legs"]) < 2000      # only 200 shares of demand today
    assert sum(q for _, q in next(x for x in b["results"] if x["id"] == "first_tier")["legs"]) == 2000


def test_earnings_split_between_banker_and_investor():
    plan = C.Plan("p", "p", ((10.0, 100),))
    path = (10.0, 10.0)
    profit, fees, gross = C.outcome_detail(plan, path, 100, 9.0, 10.0, 0.01, 0.5, 10.0)
    assert gross == 1000 and fees == pytest.approx(10 + 10) and profit == pytest.approx(100 * (10 * 0.99 - 9) - 10)
    assert profit == pytest.approx(gross - 100 * 9.0 - fees)                                # nothing is lost between the two sides
    e = C.earnings([plan], [path], 100, 9.0, 10.0, 10.0, 0.01)[0]
    assert e["banker_fees"] == 20 and e["banker_fee_pct_of_proceeds"] == 2.0 and e["investor_return_pct"] == pytest.approx(100 * profit / 900, abs=0.001)


def test_run_comparison_reports_earnings_and_counterparties():
    r = C.run_comparison(10.0, 2_000_000, EX, qty=2000, cost_basis=9.4, paths_n=200)
    for m in r["markets"].values():
        assert [e["id"] for e in m["earnings"]] == [x["id"] for x in m["results"]]
        assert all(e["banker_fees"] > 0 for e in m["earnings"])
        assert all(c["reinvested"] >= 0 for c in m["counterparties"])
    for m in r["markets"].values():
        for e, x in zip(m["earnings"], m["results"]): assert e["investor_profit"] == pytest.approx(x["mean_profit"], abs=0.02)
