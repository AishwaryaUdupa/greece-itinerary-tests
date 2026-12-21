import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest
import roles as R
from kafka_queue.broker import InMemoryBroker
from kafka_queue.service import RequestQueue
from gateway.gateway import Gateway
from auth import TokenService, FailurePatterns, Claims
from router import Router, Endpoint
from currency_service import CurrencyPressureService
from notifications import Notifier, MemoryAdapter
from admin import RoleRegistry
from errors import *
from recommend import recommend
import messages as M
import queue_pricing as QP

NOW = [1000.0]
clock = lambda: NOW[0]
FAIR = {"BISA": 35.48, "BCP": 20972.85}


def mk(parts=3):
    from kafka_queue.service import TOPIC, DLQ
    b = InMemoryBroker({TOPIC: parts, DLQ: 1})
    tk = TokenService(b"0123456789abcdef", clock=clock)
    return Gateway(tk, RequestQueue(b), FAIR, clock=clock), tk, b


def good(**kw):
    d = dict(trader_id="t1", bank_id="BISA", shares=2000, window_start="2026-12-20", window_end="2026-12-31", role="desk",
             strategy="threshold", limit=36.0, price=35.0, quote_age_min=5, currency="calm", volume=100000)
    d.update(kw); return d


def test_blank_null_invalid_never_reach_queue():
    g, tk, b = mk(); t = tk.issue("bisa-desk", "desk", ["BISA"])
    for bad in [None, {}, good(shares=None), good(shares="  "), good(price="abc"), good(window_start="31-31-2026"), good(window_end="2026-12-01"), good(bank_id="")]:
        r = g.submit(t, bad)
        assert r["status"] in ("REJECTED_AT_UI", "FORBIDDEN"), (bad, r)
        assert not r.get("reached_queue")
    assert g.stats["queued"] == 0


def test_pattern_hints_decimal_comma_and_dates():
    g, tk, _ = mk(); t = tk.issue("x", "desk", ["BISA"])
    r = g.submit(t, good(price="35,00", window_start="20/12/2026", window_end="31/12/2026", quote_age_min="1h", shares="2.000"))
    assert r["status"] in ("QUEUED", "NO_GO")          # read correctly, not rejected
    assert any("day first" in h for h in r.get("hints", []) ) or r["status"] == "NO_GO"
    assert M.parse_number("1.200,50")[0] == 1200.5 and M.parse_number("1,200")[0] == 1200 and M.parse_number("Bs 9,5")[0] == 9.5


def test_duplicate_in_hashset_and_ttl():
    g, tk, _ = mk(); t = tk.issue("x", "desk", ["BISA"])
    a = g.submit(t, good()); assert a["status"] == "QUEUED"
    assert g.submit(t, good())["status"] == "DUPLICATE"
    assert g.submit(t, good(shares=2001))["status"] != "DUPLICATE"
    NOW[0] += 4000; t = tk.issue("x", "desk", ["BISA"])
    assert g.submit(t, good())["status"] == "QUEUED"           # entry expired
    assert g.stats["duplicates"] == 1


def test_no_go_not_queued_with_recommendations():
    g, tk, b = mk(); t = tk.issue("x", "retail", ["BISA"])
    r = g.submit(t, good(role="x", shares=900_000, strategy="threshold", limit=99))
    assert r["status"] == "NO_GO" and not r["reached_queue"]
    rec = r["recommendation"]
    assert rec["fixes"] and all("text" in f for f in rec["fixes"])
    assert any("shares" in f["change"] for f in rec["fixes"])
    assert g.stats["queued"] == 0


def test_recommendation_path_only_rises_and_alternatives_are_go():
    rec = recommend("desk", "threshold", "BISA", 35.48, 28.0, 2000, 30, 5, "calm", limit=60.0)
    assert rec["decision"] == "NO GO"
    ex = [p["expected_net"] for p in rec["path"]]
    assert ex == sorted(ex) and len(set(ex)) == len(ex)
    import decision as D
    for a in rec["alternatives"]:
        assert D.decide("desk", a["strategy"], "BISA", 35.48, 28.0, 2000, 30, 5, "calm", limit=a["limit"])["decision"] == "GO"
    assert rec["suggested_prices"] == sorted(rec["suggested_prices"])


def test_recommendation_handles_missing_data():
    r = recommend("desk", "threshold", "BISA", 35.48, None, 2000, 30, 5, "calm")
    assert r["fixes"] and r["alternatives"] == []


def test_tokens_expiry_tamper_and_tenant_isolation():
    g, tk, _ = mk()
    t1, t2 = tk.issue("bankA", "desk", ["BISA"]), tk.issue("bankB", "desk", ["BCP"], ttl=10)
    assert g.submit("garbage", good())["status"] == "UNAUTHENTICATED"
    assert g.submit(t1[:-3] + "AAA", good())["status"] == "UNAUTHENTICATED"
    assert g.submit(t2, good(bank_id="BISA"))["status"] == "FORBIDDEN"
    r = g.submit(t1, good()); rid = r["request_id"]
    assert g.status(t1, rid)["status"] == "OK"
    assert g.status(t2, rid)["status"] == "FORBIDDEN"              # bank B cannot see bank A's request
    NOW[0] += 100
    assert g.submit(t2, good(bank_id="BCP"))["status"] == "UNAUTHENTICATED"
    with pytest.raises(ValueError): TokenService(b"short")


def test_failure_patterns_reroute_then_wait():
    p = FailurePatterns(reroute_after=2, throttle_after=4, wait_s=30, clock=clock)
    acts = [p.fail("A", "input:price")["action"] for _ in range(5)]
    assert acts == ["retry", "reroute", "reroute", "wait", "wait"]
    assert p.blocked_for("A", "input:price") > 0 and p.blocked_for("B", "input:price") == 0   # per tenant
    p.ok("A", "input:price"); assert p.blocked_for("A", "input:price") == 0


def test_gateway_reroutes_and_throttles_repeated_bad_input():
    eps = [Endpoint("lp", "la_paz", 20), Endpoint("sc", "santa_cruz", 40), Endpoint("cb", "cochabamba", 60)]
    g, tk, _ = mk(); g.router = Router(eps, clock=clock); t = tk.issue("A", "desk", ["BISA"]); seen = []
    for _ in range(6): seen.append(g.submit(t, good(price="abc")))
    assert seen[0]["next"]["action"] == "retry"
    assert seen[1]["endpoint"] == "sc"
    assert seen[-1]["status"] == "THROTTLED" and seen[-1]["retry_after_s"] > 0


def test_router_nearest_and_failover():
    eps = [Endpoint("lp", "la_paz", 20), Endpoint("sc", "santa_cruz", 5)]
    r = Router(eps, clock=clock, trip_after=2, cooldown=30)
    assert r.pick("la_paz").name == "lp" and r.pick("santa_cruz").name == "sc"
    r.record("lp", 0, False); r.record("lp", 0, False)
    assert r.pick("la_paz").name == "sc"                          # lp marked down
    NOW[0] += 31; assert r.pick("la_paz").name == "lp"
    r.record("sc", 5, False); r.record("sc", 5, False); r.record("lp", 5, False); r.record("lp", 5, False)
    with pytest.raises(ServiceUnavailable): r.pick("la_paz")


def test_currency_service_down_mail_once_and_recovery():
    mem = MemoryAdapter(); n = Notifier({"email": mem}, {"trader": ["a@x.bo"], "desk": ["b@x.bo"], "compliance": ["c@x.bo"]}, retries=1, sleep=lambda s: None)
    state = {"ok": True}
    def fetch():
        if not state["ok"]: raise ConnectionError("timeout")
        return " Watch "
    s = CurrencyPressureService(fetch, n, clock=clock)
    assert s.check()["label"] == "watch"
    state["ok"] = False
    for _ in range(5): r = s.check()
    assert r["stale"] and r["label"] == "watch" and r["down"]
    downs = [m for m in mem.sent if "down" in m.subject.lower()]
    assert len(downs) == 1 and set(downs[0].to) == {"a@x.bo", "b@x.bo", "c@x.bo"}
    state["ok"] = True; assert s.check()["down"] is False
    assert any("back" in m.subject.lower() for m in mem.sent)


def test_admin_roles_only_admin_validated_audited():
    reg = RoleRegistry(clock=clock)
    try:
        admin, desk = Claims("root", "admin", (), 9e9), Claims("t", "desk", (), 9e9)
        with pytest.raises(Forbidden): reg.upsert(desk, "junior", {"cap_bs": 1})
        with pytest.raises(ValidationFailed): reg.upsert(admin, "junior", {"cap_bs": -5})
        with pytest.raises(ValidationFailed): reg.upsert(admin, "junior", {"strategies": ["bogus"]})
        with pytest.raises(ValidationFailed): reg.upsert(admin, "junior", {"cap_bs": True})
        with pytest.raises(ValidationFailed): reg.upsert(admin, "", {"cap_bs": 1})
        reg.upsert(admin, "junior", {"cap_bs": 5000, "strategies": ["exit_now", "time_slices"], "can_trade": True})
        import decision as D
        r = D.decide("junior", "ladder", "BISA", 35.48, 35.0, 100, 30, 5, "calm")
        assert r["decision"] != "GO" and any(g["name"] == "role" and g["status"] == "fail" for g in r["gates"])
        assert reg.audit and reg.audit[-1]["by"] == "root"
        with pytest.raises(ValidationFailed): reg.remove(admin, "desk")
    finally:
        reg.reset()
    assert "junior" not in R.ROLES


def test_queue_pricing_same_price_buyers_dont_clash():
    tiers = [(10.0, 100), (10.5, 100), (11.0, 100), (11.5, 100)]
    buyers = [QP.Buyer("A", 11.0, 100, 1), QP.Buyer("B", 11.0, 100, 2), QP.Buyer("C", 11.0, 100, 3)]
    demand = {10.5: 5, 11.0: 5, 11.5: 5}
    out = QP.run(tiers, buyers, demand, ticks=12)
    assert out["buyers"]["A"]["status"] == out["buyers"]["B"]["status"] == out["buyers"]["C"]["status"] == "FILLED"
    t = {f["buyer"]: f["tick"] for f in out["fills"]}
    assert t["A"] < t["B"] < t["C"]                                    # arrival order, waiting period
    price = {f["buyer"]: f["price"] for f in out["fills"]}
    assert price["A"] <= price["B"] <= price["C"] <= 11.0               # price climbs, never past the limit
    per_tier = {}
    for f in out["fills"]: per_tier[f["price"]] = per_tier.get(f["price"], 0) + f["qty"]
    assert all(q <= 100 for q in per_tier.values())                    # no tier oversold
    tr = out["trace"]; assert all(x["slow"] <= x["fast"] for x in tr) and all(b["slow"] >= a["slow"] for a, b in zip(tr, tr[1:]))


def test_queue_pricing_no_demand_holds_and_limit_rests():
    out = QP.run([(10, 50), (12, 50)], [QP.Buyer("A", 9.0, 10, 1)], {}, ticks=5)
    assert out["buyers"]["A"]["filled"] == 0 and out["buyers"]["A"]["status"] == "BELOW_MARKET"
    out = QP.run([(10, 50), (12, 50)], [QP.Buyer("A", 12.0, 80, 1)], {12.0: 3}, ticks=6)
    assert out["buyers"]["A"]["filled"] == 80 and out["fills"][0]["price"] == 10.0
    assert QP.run([], [QP.Buyer("A", 1, 1, 1)], {})["buyers"]["A"]["status"] == "NO_MARKET"


def test_messages_never_raise_on_garbage():
    s = M.MessageService()
    for raw in (None, {"price": object()}, {"price": [1]}):
        s.explain([{"field": "price", "code": "type"}], raw or {})
    assert M.parse_date("2026-13-45")[0] is None and M.parse_minutes("soon")[0] is None and M.parse_number(float("nan"))[0] is not None


def test_queue_failure_is_reported_not_raised():
    g, tk, _ = mk(); t = tk.issue("x", "desk", ["BISA"])
    class Boom:
        def submit(self, p): raise RuntimeError("broker down")
    g.queue = Boom()
    r = g.submit(t, good())
    assert r["status"] == "UNAVAILABLE" and r["retryable"] and r["code"] == "queue_unavailable"
    assert g.stats["queued"] == 0 and g.submit(t, good())["status"] == "UNAVAILABLE"    # not marked seen, so a retry is possible


def test_unexpected_error_names_stage_and_exception():
    import decision as D
    g, tk, _ = mk(); t = tk.issue("x", "desk", ["BISA"])
    orig = D.decide
    D.decide = lambda *a, **k: {}["gates"]          # simulates a bug inside the decision code
    try: r = g.submit(t, good())
    finally: D.decide = orig
    assert r["status"] == "ERROR" and r["stage"] == "GO / NO GO decision" and r["exception"] == "KeyError"
    assert r["code"] == "internal_KeyError" and "KeyError" in r["message"] and "try again" not in r["message"]
