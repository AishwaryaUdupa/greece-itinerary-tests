"""One parallel worker per partition (shard). A bank maps to one partition, a partition to one worker,
so two workers never handle the same bank. Three layers keep them from clashing:
  1. Ownership: the group gives each partition to exactly one member.
  2. Bank locks: even during a rebalance, one bank is handled by one worker at a time (service.BankLocks).
  3. ClashGuard: a check that raises if two different workers are ever inside the same bank at once.
"""
from __future__ import annotations
import threading, time
from .service import BankLocks, SharedSet, Worker, RequestQueue, TOPIC


class ClashError(RuntimeError):
    pass


class ClashGuard:
    """Wraps a handler; records who is inside which bank and the highest overlap seen."""
    def __init__(self, handler):
        self.handler, self.active, self.max_active, self.owners = handler, {}, {}, {}
        self._g = threading.Lock()
    def __call__(self, request):
        bank, who = request["bank_id"], threading.current_thread().name
        with self._g:
            n = self.active.get(bank, 0) + 1
            self.active[bank] = n; self.max_active[bank] = max(self.max_active.get(bank, 0), n)
            self.owners.setdefault(bank, set()).add(who)
            if n > 1:
                self.active[bank] -= 1
                raise ClashError(f"two workers inside bank {bank}")
        try:
            return self.handler(request)
        finally:
            with self._g: self.active[bank] -= 1


class ShardedRunner:
    def __init__(self, broker, handler, partitions: int, group="trader-workers", retries=2):
        self.broker, self.group, self.n = broker, group, partitions
        self.done, self.locks = SharedSet(), BankLocks()
        self.guard = ClashGuard(handler)
        names = [f"w{i:02d}" for i in range(partitions)]      # zero-padded so the sorted order is stable
        self.workers = [Worker(broker, self.guard, group, m, retries, self.done, self.locks) for m in names]
        self.errors: list[str] = []

    def run_until_drained(self, timeout=10.0, poll_pause=0.005) -> bool:
        stop, t0 = threading.Event(), time.monotonic()
        def loop(w):
            while not stop.is_set():
                try:
                    if not w.run_once(5): time.sleep(poll_pause)
                except Exception as e:
                    self.errors.append(f"{w.member}: {type(e).__name__}: {e}"); time.sleep(poll_pause)
        threads = [threading.Thread(target=loop, args=(w,), name=w.member, daemon=True) for w in self.workers]
        [t.start() for t in threads]
        while self.broker.lag(self.group) > 0 and time.monotonic() - t0 < timeout:
            time.sleep(0.01)
        stop.set(); [t.join(2) for t in threads]
        return self.broker.lag(self.group) == 0
