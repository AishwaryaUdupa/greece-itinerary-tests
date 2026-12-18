"""Sharding by strategy type. Each type is its own shard with its own lock, so ladders are
ranked without waiting on threshold runs. Ranking inside a shard is independent; a merge step
compares across shards for the final list the trader sees."""
from __future__ import annotations
import threading
from dataclasses import dataclass, field
from validation import STRATEGY_TYPES

SHARD_OF = {t: f"shard-{i}" for i, t in enumerate(STRATEGY_TYPES)}


def shard_for(strategy_type: str) -> str:
    try:
        return SHARD_OF[strategy_type]
    except KeyError:
        raise ValueError(f"unknown strategy type: {strategy_type}") from None


@dataclass
class Shard:
    name: str
    lock: threading.Lock = field(default_factory=threading.Lock)

    def rank(self, results: list[dict]) -> list[dict]:
        with self.lock:
            return sorted(results, key=lambda r: (-r["expected_net"], -r["p10_net"], r["name"]))


class ShardRouter:
    def __init__(self):
        self.shards = {n: Shard(n) for n in SHARD_OF.values()}

    def rank_all(self, results: list[dict]) -> list[dict]:
        by: dict[str, list[dict]] = {}
        for r in results:
            by.setdefault(shard_for(r["type"]), []).append(r)
        ranked = []
        for name, rs in by.items():
            for i, r in enumerate(self.shards[name].rank(rs), 1):
                ranked.append({**r, "shard": name, "rank_in_shard": i})
        # merge: best expected net first; ties by safer p10
        return sorted(ranked, key=lambda r: (-r["expected_net"], -r["p10_net"], r["name"]))
