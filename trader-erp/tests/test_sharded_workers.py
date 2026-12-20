import sys, threading, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest
from kafka_queue.broker import InMemoryBroker
from kafka_queue.service import RequestQueue, Worker, TOPIC, DLQ, BankLocks, SharedSet
from kafka_queue.sharded import ShardedRunner, ClashGuard, ClashError

BANKS = ["BISA", "BNB", "BCP", "FIE", "Ganadero", "BancoSol", "Fortaleza", "Banco Union"]
def req(bank, n): return {"trader_id": "t1", "bank_id": bank, "shares": n, "window_start": "2026-12-20", "window_end": "2026-12-31"}
def fill(b, per_bank=10):
    q = RequestQueue(b)
    for i in range(1, per_bank + 1):
        for bank in BANKS: assert q.submit(req(bank, i))["accepted"]

def test_each_partition_has_exactly_one_worker():
    b = InMemoryBroker({TOPIC: 4, DLQ: 1}); r = ShardedRunner(b, lambda x: None, 4)
    owned = [tuple(b.assign[("trader-workers", w.member)]) for w in r.workers]
    assert sorted(p for o in owned for p in o) == [(TOPIC, i) for i in range(4)] and all(len(o) == 1 for o in owned)

def test_parallel_workers_no_clash_and_per_bank_order():
    b = InMemoryBroker({TOPIC: 4, DLQ: 1}); seen, g = [], threading.Lock()
    def h(x):
        time.sleep(0.002)
        with g: seen.append((x["bank_id"], x["shares"], threading.current_thread().name))
    r = ShardedRunner(b, h, 4); fill(b)
    assert r.run_until_drained(10) and not r.errors
    assert len(seen) == 80 and len(r.done) == 80
    for bank in BANKS:
        assert [n for k, n, _ in seen if k == bank] == list(range(1, 11))          # FIFO per bank
        assert len({w for k, _, w in seen if k == bank}) == 1                       # one worker per bank
        assert r.guard.max_active[bank] == 1                                        # never two at once
    assert len({w for _, _, w in seen}) > 1                                         # more than one worker did work

def test_different_partitions_really_run_at_the_same_time():
    b = InMemoryBroker({TOPIC: 2, DLQ: 1}); both = threading.Barrier(2, timeout=3); hit = []
    banks = []
    for cand in BANKS:                                    # pick one bank per partition
        if b.partition_for(TOPIC, cand) not in [b.partition_for(TOPIC, x) for x in banks]: banks.append(cand)
    q = RequestQueue(b); [q.submit(req(k, 1)) for k in banks]
    def h(x):
        both.wait(); hit.append(x["bank_id"])           # both must be inside at once, or the barrier times out
    r = ShardedRunner(b, h, 2, retries=0)
    assert r.run_until_drained(5) and sorted(hit) == sorted(banks)

def test_no_duplicate_handling_under_load():
    b = InMemoryBroker({TOPIC: 4, DLQ: 1}); count = {}; g = threading.Lock()
    def h(x):
        with g: count[(x["bank_id"], x["shares"])] = count.get((x["bank_id"], x["shares"]), 0) + 1
    r = ShardedRunner(b, h, 4); fill(b, 25)
    assert r.run_until_drained(10) and set(count.values()) == {1} and len(count) == 200

def test_rebalance_overlap_is_serialised_by_bank_lock():
    """Old owner still inside a bank when a new owner takes the partition: the new one waits, and the
    request is not run twice."""
    b = InMemoryBroker({TOPIC: 1, DLQ: 1}); locks, done = BankLocks(), SharedSet()
    inside, release, runs = threading.Event(), threading.Event(), []
    def slow(x): inside.set(); release.wait(3); runs.append("old")
    old = Worker(b, slow, member="old", done=done, locks=locks)
    RequestQueue(b).submit(req("BISA", 1), request_id="r1")
    t = threading.Thread(target=old.run_once); t.start(); assert inside.wait(2)
    new = Worker(b, lambda x: runs.append("new"), member="new", done=done, locks=locks)   # rebalance: new reads the uncommitted record
    t2 = threading.Thread(target=new.run_once); t2.start(); time.sleep(0.1)
    assert runs == []                                    # new is blocked, not running alongside old
    release.set(); t.join(3); t2.join(3)
    assert runs == ["old"]                               # handled once, by the owner that was already in it

def test_clash_guard_detects_two_workers_in_one_bank():
    inside, go = threading.Event(), threading.Event(); g = ClashGuard(lambda x: (inside.set(), go.wait(2)))
    t = threading.Thread(target=g, args=(req("BISA", 1),), name="a"); t.start(); assert inside.wait(2)
    with pytest.raises(ClashError): g(req("BISA", 2))
    go.set(); t.join(2)

def test_poison_request_in_one_shard_does_not_stop_the_others():
    b = InMemoryBroker({TOPIC: 3, DLQ: 1}); seen = []; g = threading.Lock()
    def h(x):
        if x["bank_id"] == "BISA" and x["shares"] == 3: raise RuntimeError("boom")
        with g: seen.append((x["bank_id"], x["shares"]))
    r = ShardedRunner(b, h, 3, retries=0); fill(b, 5)
    assert r.run_until_drained(10)
    assert len(seen) == 39 and len(b.logs[(DLQ, 0)]) == 1
    assert [n for k, n in seen if k == "BISA"] == [1, 2, 4, 5]
