"""Broker interface with Kafka's ordering rules, plus an in-memory broker for tests.

Kafka keeps order only inside one partition. So the queue keys every request by holding (bank_id):
all requests for one bank go to one partition and are read in the order they were written (FIFO).
Requests for different banks may be processed in parallel. For one global FIFO use one partition.
"""
from __future__ import annotations
import threading, zlib
from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Record:
    topic: str
    partition: int
    offset: int
    key: str
    value: dict
    headers: dict = field(default_factory=dict)


class Broker(ABC):
    @abstractmethod
    def produce(self, topic: str, key: str, value: dict, headers: dict | None = None) -> tuple[int, int]:
        """Append; returns (partition, offset). Same key -> same partition."""
    @abstractmethod
    def join(self, group: str, member: str, topics: list[str]) -> None: ...
    @abstractmethod
    def poll(self, group: str, member: str, max_records: int = 10) -> list[Record]: ...
    @abstractmethod
    def commit(self, group: str, record: Record) -> None:
        """Mark the record (and everything before it in its partition) as processed."""


class InMemoryBroker(Broker):
    def __init__(self, partitions: dict[str, int]):
        self.n = dict(partitions)
        self.logs = {(t, p): [] for t, n in partitions.items() for p in range(n)}
        self.members: dict[str, dict[str, list[str]]] = {}
        self.pos: dict[tuple, int] = {}
        self.committed: dict[tuple, int] = {}
        self.assign: dict[tuple, list] = {}
        self._lock = threading.RLock()

    def partition_for(self, topic: str, key: str) -> int:
        if not key:
            raise ValueError("key is required: it decides the partition and so the order")
        return zlib.crc32(key.encode()) % self.n[topic]

    def produce(self, topic, key, value, headers=None):
        with self._lock:
            p = self.partition_for(topic, key)
            log = self.logs[(topic, p)]
            log.append(Record(topic, p, len(log), key, value, dict(headers or {})))
            return p, len(log) - 1

    def join(self, group, member, topics):
        with self._lock:
            self.members.setdefault(group, {})[member] = list(topics)
            self._rebalance(group)

    def leave(self, group, member):
        with self._lock:
            self.members.get(group, {}).pop(member, None)
            self._rebalance(group)

    def _rebalance(self, group):
        """Range-style assignment; positions restart from the committed offset, like a real rebalance."""
        ms = sorted(self.members.get(group, {}))
        parts = sorted({tp for m in ms for t in self.members[group][m] for tp in self.logs if tp[0] == t})
        for m in ms:
            self.assign[(group, m)] = parts[ms.index(m)::len(ms)]
        for tp in parts:
            self.pos[(group, tp)] = self.committed.get((group, tp), 0)

    def poll(self, group, member, max_records=10):
        with self._lock:
            out = []
            for tp in self.assign.get((group, member), []):
                while len(out) < max_records and self.pos[(group, tp)] < len(self.logs[tp]):
                    out.append(self.logs[tp][self.pos[(group, tp)]]); self.pos[(group, tp)] += 1
            return out

    def commit(self, group, record):
        with self._lock:
            tp = (record.topic, record.partition)
            self.committed[(group, tp)] = max(self.committed.get((group, tp), 0), record.offset + 1)

    def lag(self, group):
        """Records written but not yet committed by the group, summed over its partitions."""
        with self._lock:
            return sum(len(l) - self.committed.get((group, tp), 0) for tp, l in self.logs.items() if tp[0] == 'trader.requests')

    def restart(self, group):
        """Simulate a crash: unread-but-uncommitted records are delivered again."""
        with self._lock:
            self._rebalance(group)
