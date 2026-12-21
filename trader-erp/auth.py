"""Per-bank tokens and failed-request patterns.
Tokens are signed with HMAC-SHA256 and carry tenant, role, allowed banks and an expiry. A tenant can only read its own
request status and retry history. Failed requests are grouped by (tenant, error pattern) in a hash map; repeats are
sent to another endpoint first, then slowed with a wait, so a stuck client cannot hammer one endpoint."""
from __future__ import annotations
import base64, hashlib, hmac, json, time
from dataclasses import dataclass
from errors import AuthError, Forbidden


@dataclass(frozen=True)
class Claims:
    tenant: str
    role: str
    banks: tuple
    exp: float


def _b(x: bytes) -> str: return base64.urlsafe_b64encode(x).decode().rstrip("=")
def _u(s: str) -> bytes: return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


class TokenService:
    def __init__(self, secret: bytes, clock=time.time):
        if not secret or len(secret) < 16: raise ValueError("secret must be at least 16 bytes")
        self._k, self.clock = secret, clock
    def issue(self, tenant: str, role: str, banks, ttl: float = 900) -> str:
        if not str(tenant or "").strip() or not str(role or "").strip(): raise ValueError("tenant and role are required")
        body = _b(json.dumps({"t": tenant.strip(), "r": role.strip(), "b": sorted(set(banks or [])), "e": self.clock() + ttl}, separators=(",", ":")).encode())
        return body + "." + _b(hmac.new(self._k, body.encode(), hashlib.sha256).digest())
    def verify(self, token) -> Claims:
        try:
            body, sig = str(token or "").split(".")
            good = hmac.new(self._k, body.encode(), hashlib.sha256).digest()
            if not hmac.compare_digest(good, _u(sig)): raise AuthError("bad signature")
            d = json.loads(_u(body))
            c = Claims(d["t"], d["r"], tuple(d["b"]), float(d["e"]))
        except AuthError: raise
        except Exception: raise AuthError("token is missing or malformed")
        if self.clock() >= c.exp: raise AuthError("token expired")
        return c
    @staticmethod
    def check_bank(c: Claims, bank: str):
        if bank not in c.banks: raise Forbidden(f"token is not valid for bank {bank}")


class RequestLedger:
    """Request status and retry counts, keyed by tenant. A tenant can only read its own rows."""
    def __init__(self): self._rows: dict[tuple, dict] = {}
    def record(self, c: Claims, request_id: str, **row):
        self._rows.setdefault((c.tenant, request_id), {"retries": 0}).update(row)
    def bump_retry(self, c: Claims, request_id: str):
        self._rows.setdefault((c.tenant, request_id), {"retries": 0})["retries"] += 1
    def status(self, c: Claims, request_id: str):
        r = self._rows.get((c.tenant, request_id))
        if r is None: raise Forbidden("no such request for this tenant")     # same answer as 'not yours'
        return dict(r)


class FailurePatterns:
    """(tenant, pattern) -> count. pattern = error code plus the fields involved, never the values."""
    def __init__(self, reroute_after=2, throttle_after=4, wait_s=30.0, clock=time.time):
        self.m: dict[tuple, int] = {}; self.until: dict[tuple, float] = {}
        self.reroute_after, self.throttle_after, self.wait_s, self.clock = reroute_after, throttle_after, wait_s, clock
    @staticmethod
    def pattern(code: str, fields=()) -> str: return code + ":" + ",".join(sorted(set(fields)))
    def blocked_for(self, tenant, pat) -> float:
        return max(0.0, self.until.get((tenant, pat), 0) - self.clock())
    def fail(self, tenant, pat) -> dict:
        k = (tenant, pat); self.m[k] = self.m.get(k, 0) + 1; n = self.m[k]
        if n >= self.throttle_after:
            self.until[k] = self.clock() + self.wait_s * (n - self.throttle_after + 1)
            return {"action": "wait", "retry_after_s": self.blocked_for(tenant, pat), "count": n}
        if n >= self.reroute_after: return {"action": "reroute", "avoid": n - self.reroute_after + 1, "count": n}
        return {"action": "retry", "count": n}
    def ok(self, tenant, pat): self.m.pop((tenant, pat), None); self.until.pop((tenant, pat), None)
