"""Request queue for the trader ERP on top of a Broker.

submit(): validates first (blank/null/empty handled by validation.py), so bad requests never enter the queue,
          then writes to TOPIC keyed by bank_id and returns the partition and offset (the queue position).
Worker:   reads in offset order, runs the handler, commits only after success (at-least-once), skips a
          request id it already handled (so a redelivery after a crash does not run twice), retries a failing
          handler, then moves the request to the dead-letter topic so one bad request cannot block its partition.
"""
from __future__ import annotations
import sys, threading, uuid
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validation import validate_request
from .broker import Broker, Record

TOPIC, DLQ = "trader.requests", "trader.requests.dlq"


class RequestQueue:
    def __init__(self, broker: Broker):
        self.broker = broker

    def submit(self, payload, request_id: str | None = None) -> dict:
        res = validate_request(payload)
        if not res.ok:
            return {"accepted": False, "issues": [i.__dict__ for i in res.issues]}
        rid = (request_id or "").strip() or str(uuid.uuid4())
        p, o = self.broker.produce(TOPIC, res.value.bank_id, {"request_id": rid, "request": payload}, {"request_id": rid})
        return {"accepted": True, "request_id": rid, "partition": p, "offset": o}


class BankLocks:
    """One lock per bank. Normally a bank has one worker, so these never wait; they matter during a
    rebalance, when an old and a new owner of the same partition could briefly overlap."""
    def __init__(self):
        self._g, self._l = threading.Lock(), {}
    def lock(self, bank: str):
        with self._g:
            return self._l.setdefault(bank, threading.Lock())


class SharedSet:
    """Thread-safe 'already handled' set (in production: a table keyed by request_id)."""
    def __init__(self):
        self._s, self._g = set(), threading.Lock()
    def __contains__(self, x):
        with self._g: return x in self._s
    def add(self, x):
        with self._g: self._s.add(x)
    def __len__(self):
        with self._g: return len(self._s)


class Worker:
    def __init__(self, broker: Broker, handler, group="trader-workers", member="w1", retries=2, done=None, locks: BankLocks | None = None):
        self.broker, self.handler, self.group, self.member, self.retries = broker, handler, group, member, retries
        self.done = done if done is not None else set()
        self.locks = locks or BankLocks()
        self.dead: list[Record] = []
        broker.join(group, member, [TOPIC])

    def run_once(self, max_records=10) -> list[str]:
        handled = []
        for r in self.broker.poll(self.group, self.member, max_records):
            with self.locks.lock(r.key):                 # check, handle, mark done and commit as one step per bank
                rid = self._one(r, handled)
        return handled

    def _one(self, r, handled):
        rid = (r.value or {}).get("request_id")
        if rid and rid in self.done:
            self.broker.commit(self.group, r); return rid         # redelivery: already handled
        err = None
        for _ in range(self.retries + 1):
            try:
                self.handler((r.value or {}).get("request")); err = None; break
            except Exception as e:                                # handler failures are data, not crashes
                err = f"{type(e).__name__}: {e}"
        if err is None:
            if rid: self.done.add(rid)
            handled.append(rid)
        else:
            self.broker.produce(DLQ, r.key or "unknown", r.value if isinstance(r.value, dict) else {"raw": str(r.value)},
                                {"error": err, "from": f"{r.topic}:{r.partition}:{r.offset}"})
        self.broker.commit(self.group, r)
        return rid
