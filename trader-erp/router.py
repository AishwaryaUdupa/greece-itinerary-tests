"""Nearest-endpoint choice by region and measured speed. A real CDN only helps with static files (the web page,
the message catalogue); decisions need fresh data, so they go to the closest healthy service instance."""
from __future__ import annotations
import time
from dataclasses import dataclass, field
from errors import ServiceUnavailable

DIST = {("la_paz", "la_paz"): 0, ("la_paz", "santa_cruz"): 1, ("la_paz", "cochabamba"): 1, ("santa_cruz", "cochabamba"): 1}


def _d(a, b): return 0 if a == b else DIST.get((a, b), DIST.get((b, a), 2))


@dataclass
class Endpoint:
    name: str
    region: str
    ewma_ms: float = 50.0
    fails: int = 0
    down_until: float = 0.0


class Router:
    def __init__(self, endpoints, clock=time.time, alpha=0.3, trip_after=3, cooldown=30.0):
        self.eps = {e.name: e for e in endpoints}; self.clock, self.alpha, self.trip, self.cool = clock, alpha, trip_after, cooldown
    def healthy(self, e): return e.down_until <= self.clock()
    def pick(self, client_region: str, avoid=()) -> Endpoint:
        """avoid: names to skip, or an int N to skip the N best (used when a failure pattern asks for rerouting)."""
        ok = sorted((e for e in self.eps.values() if self.healthy(e)), key=lambda e: (_d(client_region, e.region), e.ewma_ms, e.name))
        if isinstance(avoid, int): ok = ok[avoid:] or ok[-1:]
        else: ok = [e for e in ok if e.name not in avoid] or ok
        if not ok: raise ServiceUnavailable("no healthy endpoint")
        return ok[0]
    def record(self, name: str, ms: float, ok: bool):
        e = self.eps[name]
        if ok:
            e.fails = 0; e.ewma_ms = (1 - self.alpha) * e.ewma_ms + self.alpha * max(0.0, ms)
        else:
            e.fails += 1
            if e.fails >= self.trip: e.down_until = self.clock() + self.cool; e.fails = 0
