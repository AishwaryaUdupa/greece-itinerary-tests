import sys, threading
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest
from kafka_queue.broker import InMemoryBroker
from kafka_queue.service import RequestQueue, Worker, TOPIC, DLQ
from quotes import InMemoryQuoteStore, Quote
import pipeline as P
from datetime import datetime, timezone

def req(bank="BISA", n=1, **kw):
    return {"trader_id": "t1", "bank_id": bank, "shares": n, "window_start": "2026-12-20", "window_end": "2026-12-31", **kw}
def mk(parts=3): return InMemoryBroker({TOPIC: parts, DLQ: 1})

def test_same_bank_same_partition_and_fifo_offsets():
    b = mk(); q = RequestQueue(b)
    rs = [q.submit(req("BISA", n)) for n in range(1, 8)]
    assert len({r["partition"] for r in rs}) == 1 and [r["offset"] for r in rs] == list(range(7))
    seen = []; w = Worker(b, lambda r: seen.append(r["shares"])); w.run_once(20)
    assert seen == list(range(1, 8))                       # processed in arrival order

def test_banks_spread_and_each_bank_keeps_its_order():
    b = mk(); q = RequestQueue(b); seen = []
    for i in range(1, 6):
        for bank in ("BISA", "BNB", "BCP", "FIE"): q.submit(req(bank, i))
    Worker(b, lambda r: seen.append((r["bank_id"], r["shares"]))).run_once(100)
    for bank in ("BISA", "BNB", "BCP", "FIE"):
        assert [s for k, s in seen if k == bank] == [1, 2, 3, 4, 5]
    assert len({b.partition_for(TOPIC, k) for k in ("BISA", "BNB", "BCP", "FIE")}) > 1

def test_invalid_and_empty_requests_never_enter_the_queue():
    b = mk(); q = RequestQueue(b)
    for bad in (None, {}, req(bank=" "), req(n=0), {**req(), "window_end": None}):
        r = q.submit(bad); assert r["accepted"] is False and r["issues"]
    assert sum(len(v) for v in b.logs.values()) == 0

def test_crash_before_commit_redelivers_but_handler_runs_once():
    b = mk(); q = RequestQueue(b); calls = []; done = set()
    q.submit(req("BNB", 1), request_id="r1")
    w = Worker(b, lambda r: calls.append(1), done=done)
    recs = b.poll("trader-workers", "w1"); assert len(recs) == 1       # read but never committed (crash)
    b.restart("trader-workers")
    assert w.run_once() == ["r1"] and calls == [1]
    b.restart("trader-workers"); w.run_once()                          # redelivered again after commit? no: committed
    assert calls == [1]
    # redelivery of an uncommitted record already handled is skipped by request id
    q.submit(req("BNB", 2), request_id="r2"); w.run_once(); done_before = len(calls)
    b.committed.clear(); b.restart("trader-workers"); w.run_once()
    assert len(calls) == done_before                                    # r1 and r2 not run again

def test_poison_request_goes_to_dlq_and_does_not_block():
    b = mk(1); q = RequestQueue(b); seen = []
    def h(r):
        if r["shares"] == 2: raise RuntimeError("boom")
        seen.append(r["shares"])
    for n in (1, 2, 3): q.submit(req("BISA", n))
    Worker(b, h, retries=1).run_once()
    assert seen == [1, 3]
    dead = b.logs[(DLQ, 0)]; assert len(dead) == 1 and "boom" in dead[0].headers["error"]

def test_two_workers_split_partitions_without_overlap():
    b = mk(4); q = RequestQueue(b); s1, s2 = [], []
    w1 = Worker(b, lambda r: s1.append(r["bank_id"]), member="w1"); w2 = Worker(b, lambda r: s2.append(r["bank_id"]), member="w2")
    for bank in ("BISA", "BNB", "BCP", "FIE", "Ganadero", "BancoSol"):
        for n in range(1, 4): q.submit(req(bank, n))
    w1.run_once(100); w2.run_once(100)
    assert len(s1) + len(s2) == 18 and not (set(s1) & set(s2))         # a bank is read by one worker only

def test_concurrent_producers_keep_one_order_per_offset():
    b = mk(); q = RequestQueue(b)
    def go(i):
        for n in range(1, 21): q.submit(req("BISA", n + 100 * i))
    ts = [threading.Thread(target=go, args=(i,)) for i in range(4)]; [t.start() for t in ts]; [t.join() for t in ts]
    p = b.partition_for(TOPIC, "BISA"); offs = [r.offset for r in b.logs[(TOPIC, p)]]
    assert offs == list(range(80))
    per = {i: [r.value["request"]["shares"] - 100 * i for r in b.logs[(TOPIC, p)] if r.value["request"]["shares"] // 100 == i] for i in range(4)}
    assert all(v == sorted(v) for v in per.values())                   # each producer's own order is kept

def test_pipeline_as_handler(tmp_path):
    store = InMemoryQuoteStore(); store.put(Quote("BISA", 10.0, datetime.now(timezone.utc), "t", 5000))
    repo = P.FairValueRepo({"BISA": (9.5, 12.0)}); out = []
    b = mk(); RequestQueue(b).submit(req("BISA", 100))
    Worker(b, lambda r: out.append(P.run(r, store, repo, log_path=tmp_path / "d.jsonl"))).run_once()
    assert out and out[0]["decision"] == "PROPOSED"

def test_missing_key_rejected():
    with pytest.raises(ValueError): mk().produce(TOPIC, "", {})
