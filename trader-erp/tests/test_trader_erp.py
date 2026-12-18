import sys, threading
from pathlib import Path
from datetime import datetime, timezone, timedelta
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest
from validation import validate_request
from quotes import InMemoryQuoteStore, Quote
from orders import OfferBook
from shards import shard_for, ShardRouter
import pipeline as P

GOOD = {"trader_id": " t1 ", "bank_id": "BISA", "shares": "100", "window_start": "2026-12-20", "window_end": "2026-12-31"}
NOW = datetime.now(timezone.utc)
def q(price=10.0, vol=5000, age=0): return Quote("BISA", price, NOW - timedelta(seconds=age), "test", vol)

# 1. empty and null values
@pytest.mark.parametrize("body", [None, {}, [], "", 0])
def test_empty_body(body):
    r = validate_request(body); assert not r.ok and r.issues[0].field == "body"

def test_nulls_blanks_and_empty_lists_are_missing():
    r = validate_request({**GOOD, "trader_id": None, "bank_id": "   ", "shares": "", "window_start": None})
    assert {i.field for i in r.issues} == {"trader_id", "bank_id", "shares", "window_start"}
    assert all(i.code == "required" for i in r.issues)

def test_optional_null_becomes_none_and_clean_values_pass():
    r = validate_request({**GOOD, "min_price": None, "cost_basis": "", "strategy_types": []})
    assert r.ok and r.value.min_price is None and r.value.cost_basis is None
    assert r.value.trader_id == "t1" and r.value.shares == 100 and len(r.value.strategy_types) == 5

@pytest.mark.parametrize("patch,field", [({"shares": 0}, "shares"), ({"shares": 1.5}, "shares"), ({"shares": True}, "shares"),
    ({"shares": "nan"}, "shares"), ({"window_end": "2026-01-01"}, "window_end"), ({"window_start": "x"}, "window_start"),
    ({"strategy_types": ["ladder", "yolo"]}, "strategy_types"), ({"min_price": -1}, "min_price")])
def test_bad_values_never_raise(patch, field):
    r = validate_request({**GOOD, **patch}); assert not r.ok and field in {i.field for i in r.issues}

# 2. stale only when not in use
def test_stale_waits_for_release():
    s = InMemoryQuoteStore(); s.put(q())
    with s.lease("BISA"):
        assert s.mark_stale("BISA") is False and not s.get("BISA").stale
    assert s.get("BISA").stale
def test_stale_now_when_idle_and_put_resets():
    s = InMemoryQuoteStore(); s.put(q()); assert s.mark_stale("BISA") and s.get("BISA").stale
    assert not s.put(q(11)).stale and s.get("BISA").version == 2
def test_expire_old_skips_in_use():
    s = InMemoryQuoteStore(ttl_seconds=60); s.put(q(age=500))
    with s.lease("BISA"):
        assert s.expire_old() == [] and not s.get("BISA").stale
    assert s.get("BISA").stale
def test_missing_quote_is_none():
    s = InMemoryQuoteStore(); assert s.get("X") is None and s.acquire("X") is None and not s.mark_stale("X")

# 3. sharding by strategy type
def test_each_type_has_own_shard():
    names = {shard_for(t) for t in ("ladder", "threshold", "time_slices", "wait_fair_value", "exit_now")}
    assert len(names) == 5
    with pytest.raises(ValueError): shard_for("nope")

# 4. two traders at the same price
def test_two_traders_same_price_never_oversell():
    b = OfferBook({10.0: 100}); out = []
    def go(name): out.append(b.buy(name, 10.0, 60, 1))
    ts = [threading.Thread(target=go, args=(n,)) for n in ("a", "b")]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert sum(f.qty for f in out) == 100 and b.total() == 0
    assert sorted(f.status for f in out) == ["FILLED", "PARTIAL"]
    assert {f.seq for f in out} == {1, 2}
def test_second_trader_steps_up_when_allowed():
    b = OfferBook({10.0: 60, 10.2: 50}, tick=0.2)
    a = b.buy("a", 10.0, 60, 1); c = b.buy("b", 10.0, 40, 1, allow_next_tier=True)
    assert a.status == "FILLED" and c.status == "FILLED" and c.price == 10.2
def test_taken_level_without_step_up():
    b = OfferBook({10.0: 10}); b.buy("a", 10.0, 10, 1)
    assert b.buy("b", 10.0, 5, 1).status == "PRICE_LEVEL_TAKEN"
def test_stale_quote_and_duplicate_and_invalid():
    b = OfferBook({10.0: 100}); b.bump_quote()
    assert b.buy("a", 10.0, 1, 1).status == "STALE_QUOTE"
    f = b.buy("a", 10.0, 5, 2, key="k1"); assert b.buy("a", 10.0, 5, 2, key="k1") is f and b.total() == 95
    assert b.buy("", 10.0, 5, 2).status == "INVALID" and b.buy("a", 10.0, 0, 2).status == "INVALID"

# pipeline
def mk(store=None):
    s = store or InMemoryQuoteStore(); s.put(q()); return s, P.FairValueRepo({"BISA": (9.5, 12.0)})
def test_pipeline_runs_and_ranks(tmp_path):
    s, repo = mk(); out = P.run(GOOD, s, repo, log_path=tmp_path / "d.jsonl")
    assert out["status"] == "OK" and out["decision"] == "PROPOSED" and len(out["ranked"]) == 5
    e = [r["expected_net"] for r in out["ranked"]]; assert e == sorted(e, reverse=True)
    assert (tmp_path / "d.jsonl").read_text().count("\n") == 1
def test_pipeline_invalid_and_missing_data(tmp_path):
    s, repo = mk()
    assert P.run({}, s, repo, log_path=tmp_path / "d.jsonl")["status"] == "INVALID"
    assert P.run({**GOOD, "bank_id": "ZZZ"}, s, repo, log_path=tmp_path / "d.jsonl")["status"] == "NO_QUOTE"
    assert P.run(GOOD, s, P.FairValueRepo({}), log_path=tmp_path / "d.jsonl")["status"] == "NO_FAIR_VALUE"
def test_approval_expires_if_quote_moves(tmp_path):
    s, repo = mk(); out = P.run(GOOD, s, repo, log_path=tmp_path / "d.jsonl")
    assert P.approve(out, s)["decision"] == "APPROVED"
    s.put(q(price=12.0)); assert P.approve(out, s)["decision"] == "EXPIRED"
    assert P.approve(out, s, action="reject")["decision"] == "REJECTED"
def test_stale_flag_and_thin_market_flags(tmp_path):
    s, repo = mk(); s.mark_stale("BISA")
    out = P.run({**GOOD, "shares": 100000}, s, repo, log_path=tmp_path / "d.jsonl")
    assert "position_cap" in out["flags"] and "thin_market" in out["flags"]
