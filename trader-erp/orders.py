"""Race conditions on a sale: two traders at the same price, and the same trader twice.

OfferBook holds quantity offered per price level. buy() runs under one lock and
  1. rejects an order whose quote_version is out of date (STALE_QUOTE),
  2. rejects a repeated idempotency key (DUPLICATE),
  3. fills from the requested price level in arrival order (a sequence number stamped under the lock),
     so two traders at the same price never oversell the level: the first gets its quantity,
     the second gets what is left (PARTIAL) or nothing (PRICE_LEVEL_TAKEN),
  4. optionally lets the second trader step up to the next price tier (allow_next_tier).
"""
from __future__ import annotations
import threading
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Fill:
    trader_id: str
    status: str          # FILLED | PARTIAL | PRICE_LEVEL_TAKEN | STALE_QUOTE | DUPLICATE | INVALID
    seq: int
    qty: int
    price: float | None
    detail: str = ""


@dataclass
class OfferBook:
    levels: dict[float, int]            # price -> quantity offered
    quote_version: int = 1
    tick: float = 0.0                   # price step for next-tier fills (0 disables)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _seq: int = 0
    _seen: dict[str, Fill] = field(default_factory=dict, repr=False)

    def bump_quote(self) -> int:
        with self._lock:
            self.quote_version += 1
            return self.quote_version

    def buy(self, trader_id: str, price: float, qty: int, quote_version: int,
            key: str | None = None, allow_next_tier: bool = False, max_tiers: int = 3) -> Fill:
        with self._lock:
            self._seq += 1
            seq = self._seq
            if not trader_id or qty <= 0 or price is None or price <= 0:
                return Fill(trader_id or "", "INVALID", seq, 0, None, "trader, price and quantity are required")
            if key and key in self._seen:
                return self._seen[key]
            if quote_version != self.quote_version:
                return self._remember(key, Fill(trader_id, "STALE_QUOTE", seq, 0, None,
                                                f"quote v{quote_version} is not current (v{self.quote_version})"))
            got, paid, p = 0, 0.0, round(price, 6)
            tiers = max_tiers if (allow_next_tier and self.tick > 0) else 1
            for i in range(tiers):
                lvl = round(price + i * self.tick, 6)
                take = min(qty - got, self.levels.get(lvl, 0))
                if take > 0:
                    self.levels[lvl] -= take
                    got += take
                    paid += take * lvl
                if got == qty:
                    break
            if got == 0:
                return self._remember(key, Fill(trader_id, "PRICE_LEVEL_TAKEN", seq, 0, None, "nothing left at this price"))
            avg = round(paid / got, 6)
            return self._remember(key, Fill(trader_id, "FILLED" if got == qty else "PARTIAL", seq, got, avg))

    def _remember(self, key, fill):
        if key:
            self._seen[key] = fill
        return fill

    def total(self) -> int:
        with self._lock:
            return sum(self.levels.values())
