"""Quote store interface. A quote is marked stale only when no step is using it.

Steps take a lease (acquire/release). mark_stale() on a quote with open leases is deferred and
applied when the last lease is released, so a ranking in progress never sees its quote flip.
A Redis implementation only has to satisfy QuoteStore; the in-memory one is used in tests.
"""
from __future__ import annotations
import threading
from abc import ABC, abstractmethod
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timezone


@dataclass(frozen=True)
class Quote:
    bank_id: str
    price: float
    as_of: datetime
    source: str
    volume: int | None = None
    version: int = 1
    stale: bool = False


class QuoteStore(ABC):
    @abstractmethod
    def put(self, quote: Quote) -> Quote: ...
    @abstractmethod
    def get(self, bank_id: str) -> Quote | None: ...
    @abstractmethod
    def acquire(self, bank_id: str) -> Quote | None: ...
    @abstractmethod
    def release(self, bank_id: str) -> None: ...
    @abstractmethod
    def mark_stale(self, bank_id: str) -> bool:
        """True if marked now; False if deferred (in use) or nothing stored."""

    @contextmanager
    def lease(self, bank_id: str):
        q = self.acquire(bank_id)
        try:
            yield q
        finally:
            self.release(bank_id)


class InMemoryQuoteStore(QuoteStore):
    def __init__(self, ttl_seconds: int = 900):
        self._q: dict[str, Quote] = {}
        self._use: dict[str, int] = {}
        self._pending: set[str] = set()
        self._lock = threading.RLock()
        self.ttl = ttl_seconds

    def put(self, quote: Quote) -> Quote:
        with self._lock:
            old = self._q.get(quote.bank_id)
            new = replace(quote, version=(old.version + 1) if old else 1, stale=False)
            self._q[quote.bank_id] = new
            self._pending.discard(quote.bank_id)
            return new

    def get(self, bank_id: str) -> Quote | None:
        with self._lock:
            return self._q.get(bank_id)

    def acquire(self, bank_id: str) -> Quote | None:
        with self._lock:
            if bank_id not in self._q:
                return None
            self._use[bank_id] = self._use.get(bank_id, 0) + 1
            return self._q[bank_id]

    def release(self, bank_id: str) -> None:
        with self._lock:
            n = self._use.get(bank_id, 0)
            if n <= 0:
                return
            self._use[bank_id] = n - 1
            if n - 1 == 0 and bank_id in self._pending:
                self._pending.discard(bank_id)
                self._apply_stale(bank_id)

    def mark_stale(self, bank_id: str) -> bool:
        with self._lock:
            if bank_id not in self._q:
                return False
            if self._use.get(bank_id, 0) > 0:
                self._pending.add(bank_id)
                return False
            self._apply_stale(bank_id)
            return True

    def _apply_stale(self, bank_id: str) -> None:
        self._q[bank_id] = replace(self._q[bank_id], stale=True)

    def expire_old(self, now: datetime | None = None) -> list[str]:
        """Ask for stale on every quote older than the TTL; in-use ones are deferred."""
        now = now or datetime.now(timezone.utc)
        done = []
        with self._lock:
            for b, q in list(self._q.items()):
                if not q.stale and (now - q.as_of).total_seconds() > self.ttl and self.mark_stale(b):
                    done.append(b)
        return done
