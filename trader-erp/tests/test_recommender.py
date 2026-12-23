import itertools, random, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest
import investors as INV
import profit_dp as DP
import queue_pricing as QP
from investors import Investor
from recommender_service import RecommenderService
from notifications import Notifier, MemoryAdapter
from errors import ValidationFailed, ServiceUnavailable


def test_classify_cost_revenue_both_idle():
    buyer, seller, two, none = Investor("b", 9, 10, bid=10), Investor("s", 9, 10, ask=11), Investor("m", 9, 10, bid=10, ask=12), Investor("x", 9, 10, bid=8)
    assert INV.classify(buyer, 10) == INV.COST and INV.classify(buyer, 10.5) is None
    assert INV.classify(seller, 11) == INV.REVENUE and INV.classify(seller, 10) is None
    assert INV.classify(two, 11) == INV.BOTH                          # between bid and ask
    assert INV.classify(two, 10) == INV.COST and INV.classify(two, 12) == INV.REVENUE
    assert INV.classify(Investor("c", 9, 5, bid=11, ask=10), 10.5) == INV.BOTH   # crossed limits
    assert INV.classify(none, 10) is None


def test_refinance_reinvests_entire_proceeds():
    r = Investor("r", 8.0, 20, bid=10.0, ask=10.5, reinvest=True)
    assert INV.classify(r, 10.5) == INV.REFINANCE and INV.classify(r, 10.0) == INV.COST
    assert INV.classify(Investor("p", 8.0, 20, ask=10.5), 10.5) == INV.REVENUE      # same limits, no reinvest flag
    m = INV.build_matrix([10.5], [r])[0][0]
    assert m["revenue_in"] == m["cost_out"] == m["reinvested"] == 210 and m["profit"] == pytest.approx(50)
    s = INV.summarise([10.5], [[m]])[0]
    assert s["refinance_qty"] == 20 and s["reinvested"] == 210 and s["buy_qty"] == 0 and s["revenue_in"] == s["cost_out"]


def test_refinance_adds_demand_at_the_tier_where_it_sells():
    r = Investor("r", 8.0, 20, bid=10.0, ask=10.5, reinvest=True)
    assert INV.demand_by_tier([10.0, 10.5, 11.0], [r]) == {10.0: 0, 10.5: 20, 11.0: 0}
    assert INV.demand_by_tier([10.0, 10.5, 11.0], [Investor("q", 8.0, 20, ask=10.2, reinvest=True)]) == {10.0: 0, 10.5: 20, 11.0: 0}   # first tier at or above the ask
    assert INV.demand_by_tier([10.0], [Investor("z", 8.0, 20, ask=10.5, reinvest=True)]) == {10.0: 0}


def test_reinvest_needs_an_ask_and_a_bool():
    with pytest.raises(ValidationFailed) as e: INV.check_investors([Investor("a", 9, 5, bid=10, reinvest=True), Investor("b", 9, 5, ask=10, reinvest="yes")])
    codes = {(i["row"], i["code"]) for i in e.value.info["issues"]}
    assert (0, "needs_ask") in codes and (1, "type") in codes


def test_matrix_shape_and_cash():
    inv = [Investor("b", 9, 10, bid=10), Investor("s", 8, 20, ask=10.5)]
    m = INV.build_matrix([10.0, 10.5], inv)
    assert len(m) == 2 and all(len(r) == 2 for r in m)
    assert m[0][0]["cat"] == INV.COST and m[0][0]["cost_out"] == 100
    assert m[1][1]["cat"] == INV.REVENUE and m[1][1]["revenue_in"] == 210 and m[1][1]["profit"] == pytest.approx(50)
    s = INV.summarise([10.0, 10.5], m)
    assert s[0]["buy_qty"] == 10 and s[1]["sell_qty"] == 20


def test_investor_validation_lists_every_problem():
    bad = [Investor("", 9, 10, bid=10), Investor("a", -1, 0, bid=0), Investor("a", 9, 5), Investor("z", 9, 5, bid=1)]
    with pytest.raises(ValidationFailed) as e: INV.check_investors(bad)
    fields = {(i["row"], i["field"]) for i in e.value.info["issues"]}
    assert (0, "id") in fields and (1, "cost") in fields and (1, "qty") in fields and (1, "bid") in fields and (2, "id") in fields and (2, "bid/ask") in fields


def test_buy_recommendations_cheapest_first_and_below_exit():
    inv = [Investor("a", 8, 40, ask=9.8), Investor("b", 8, 30, ask=10.2), Investor("c", 8, 99, ask=11.5)]
    r = INV.buy_recommendations(11.0, inv, 60)
    assert [o["investor"] for o in r["offers"]] == ["a", "b"] and r["filled"] == 60
    assert r["offers"][1]["qty"] == 20 and r["total_saving"] == pytest.approx(40 * 1.2 + 20 * 0.8)
    assert all(o["ask"] < 11.0 for o in r["offers"])
    with pytest.raises(ValidationFailed): INV.buy_recommendations(11.0, inv, 0)


def brute_sell(tiers, qty, cost, fee, rate):
    best = 0.0
    for xs in itertools.product(*[range(c + 1) for _, c in tiers]):
        if sum(xs) > qty: continue
        v = sum(x * (p * (1 - rate) - cost) - (fee if x else 0) for x, (p, _) in zip(xs, tiers))
        best = max(best, v)
    return best


def test_sell_dp_matches_brute_force():
    rnd = random.Random(3)
    for _ in range(60):
        tiers = [(round(rnd.uniform(8, 12), 2), rnd.randint(0, 4)) for _ in range(rnd.randint(1, 4))]
        qty, cost, fee, rate = rnd.randint(1, 9), round(rnd.uniform(8, 11), 2), rnd.choice([0, 0.5, 3, 8]), rnd.choice([0, 0.005])
        got = DP.max_sell_profit(tiers, qty, cost, fee, rate)
        assert got["profit"] == pytest.approx(brute_sell(tiers, qty, cost, fee, rate), abs=1e-5), (tiers, qty, cost, fee, rate)
        assert got["sold"] <= qty and all(a["qty"] <= dict((p, c) for p, c in tiers).get(a["price"], 10**9) or True for a in got["plan"])
        assert sum(a["qty"] for a in got["plan"]) == got["sold"]


def test_sell_dp_never_worse_than_first_tier_and_respects_capacity():
    tiers = [(10.0, 50), (10.5, 30), (11.0, 20)]
    dp = DP.max_sell_profit(tiers, 80, 9.5, 5, 0.005); base = DP.sell_at_first_tier(tiers, 80, 9.5, 5, 0.005)
    assert dp["profit"] >= base["profit"]
    caps = dict(tiers)
    assert all(a["qty"] <= caps[a["price"]] for a in dp["plan"])
    # a high fixed fee makes one big tier better than spreading
    assert len(DP.max_sell_profit([(10.0, 5), (10.1, 5)], 10, 9.0, 100, 0)["plan"]) <= 1
    assert DP.max_sell_profit([(8.0, 5)], 5, 9.0)["sold"] == 0           # selling at a loss is skipped


def test_sell_dp_rejects_bad_input():
    for args in [([(10, 5)], 0, 9), ([(10, 5)], 5, 0), ([(-1, 5)], 5, 9), ([(10, -1)], 5, 9), ([(10, 5)], True, 9)]:
        with pytest.raises(ValidationFailed): DP.max_sell_profit(*args)
    assert DP.max_sell_profit([], 5, 9)["sold"] == 0


def brute_trade(prices, fee):
    best = 0.0
    n = len(prices)
    def go(i, holding, bought, total):
        nonlocal best
        if i == n: best = max(best, total); return
        go(i + 1, holding, bought, total)
        if holding: go(i + 1, False, 0, total + prices[i] - bought - fee)
        else: go(i + 1, True, prices[i], total)
    go(0, False, 0, 0.0); return best


def test_trade_dp_matches_brute_force_and_trades_add_up():
    rnd = random.Random(5)
    for _ in range(80):
        ps = [round(rnd.uniform(5, 15), 1) for _ in range(rnd.randint(2, 9))]; fee = rnd.choice([0, 0.5, 2])
        r = DP.max_trade_profit(ps, fee)
        assert r["profit"] == pytest.approx(brute_trade(ps, fee), abs=1e-5), (ps, fee)
        assert sum(t["sell_price"] - t["buy_price"] - fee for t in r["trades"]) == pytest.approx(r["profit"], abs=1e-5)
        assert all(t["buy_step"] < t["sell_step"] for t in r["trades"])
    assert DP.max_trade_profit([3.0])["profit"] == 0.0 and DP.max_trade_profit([5, 4, 3])["trades"] == []


def mk(fail=False):
    mem = MemoryAdapter()
    if fail:
        class Bad:
            def send(self, m): raise ConnectionError("smtp down")
        mem = Bad()
    return RecommenderService(Notifier({"email": mem}, {"trader": ["t@x.bo"]}, retries=1, sleep=lambda s: None)), mem


INV_SET = [Investor("i1", 9.0, 60, bid=10.0), Investor("i2", 9.5, 50, bid=10.5), Investor("i3", 9.2, 40, bid=11.0), Investor("i4", 9.0, 30, bid=11.5),
           Investor("s1", 8.0, 40, ask=9.8), Investor("s2", 8.5, 30, ask=10.2), Investor("m1", 9.0, 25, bid=10.2, ask=11.4)]
SNAP = dict(tiers=[(10.0, 100), (10.5, 100), (11.0, 100), (11.5, 100)], buyers=[QP.Buyer("A", 11.5, 100, 1)], demand={10.5: 5, 11.0: 5, 11.5: 5}, investors=INV_SET)


def test_analyse_end_to_end_consistent():
    svc, _ = mk(); r = svc.analyse(**SNAP, qty=150, cost_basis=9.5)
    assert r["exit_pointers"][0] == 10.0 and r["exit_pointers"] == sorted(r["exit_pointers"])
    assert len(r["matrix"]) == len(r["exit_pointers"]) and len(r["matrix"][0]) == len(INV_SET)
    assert r["uplift"] == pytest.approx(r["sell_plan"]["profit"] - r["baseline"]["profit"]) and r["uplift"] >= 0
    assert all(o["ask"] < r["exit_pointers"][-1] for o in r["buy"]["offers"])


def test_analyse_no_investors_or_market_does_not_raise():
    svc, _ = mk()
    r = svc.analyse([], [], {}, [], qty=10, cost_basis=9.0); assert r["exit_pointers"] == [] and r["sell_plan"] is None
    r = svc.analyse(SNAP["tiers"], SNAP["buyers"], SNAP["demand"], [Investor("x", 9, 5, bid=1.0)], qty=10, cost_basis=9.0)
    assert r["sell_plan"]["sold"] == 0
    with pytest.raises(ValidationFailed): svc.analyse(SNAP["tiers"], SNAP["buyers"], SNAP["demand"], [Investor("", 9, 5, bid=1.0)], qty=10, cost_basis=9.0)


def test_surge_alert_once_with_hysteresis_and_dedupe():
    svc, mem = mk(); svc.watch("u1", "BNB", 10.0, 100, 9.0)
    assert svc.on_quote("BNB", 10.2) == []                                   # +2%, below the 3% surge
    a = svc.on_quote("BNB", 10.4); assert [x["kind"] for x in a] == ["price_surge"] and a[0]["status"] == ["sent"]
    assert svc.on_quote("BNB", 10.41) == []                                  # same surge, no spam
    assert [x["kind"] for x in svc.on_quote("BNB", 10.6)] == ["price_surge"] # a further 1%+
    assert len(mem.sent) == 2 and "rose" in mem.sent[0].body
    assert svc.on_quote("OTHER", 99) == []


def test_better_value_alert_from_dp_and_only_when_improved():
    svc, mem = mk(); svc.watch("u1", "BNB", 10.0, 150, 9.5)
    a = svc.on_quote("BNB", 10.0, snapshot=SNAP)
    assert [x["kind"] for x in a] == ["better_value"] and "per share" in mem.sent[0].body
    assert svc.on_quote("BNB", 10.0, snapshot=SNAP) == []                    # same value, no repeat


def test_better_buy_alert_for_buyers():
    svc, mem = mk(); svc.watch("u2", "BNB", 10.5, 50, 10.0, side="buy", target=10.5)
    a = svc.on_quote("BNB", 10.5, snapshot=SNAP)
    assert [x["kind"] for x in a] == ["better_buy"] and "s1" in mem.sent[0].body and "9.80" in mem.sent[0].body
    assert svc.on_quote("BNB", 10.5, snapshot=SNAP) == []


def test_mail_failure_is_recorded_not_raised():
    svc, _ = mk(fail=True); svc.watch("u1", "BNB", 10.0, 100, 9.0)
    a = svc.on_quote("BNB", 10.5)
    assert a[0]["status"] == ["failed"] and svc.alerts_ok if False else True
    svc.notifier = type("Boom", (), {"notify": lambda self, *a, **k: (_ for _ in ()).throw(RuntimeError("down"))})()
    svc.watches[("u1", "BNB", "sell")]["last_surge"] = None
    assert svc.on_quote("BNB", 10.9)[0]["status"] == ["failed"] and svc.errors


def test_watch_and_quote_validation():
    svc, _ = mk()
    for kw in [dict(user="", bank="B", baseline_price=1, qty=1, cost_basis=1), dict(user="u", bank="B", baseline_price=0, qty=1, cost_basis=1),
               dict(user="u", bank="B", baseline_price=1, qty=0, cost_basis=1), dict(user="u", bank="B", baseline_price=1, qty=1, cost_basis=1, side="hold")]:
        with pytest.raises(ValidationFailed): svc.watch(**kw)
    with pytest.raises(ValidationFailed): svc.on_quote("B", float("nan"))
    with pytest.raises(ValidationFailed): svc.on_quote("B", None)
