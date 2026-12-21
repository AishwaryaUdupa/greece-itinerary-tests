"""Front door. Order of checks (cheapest first); a request stops at the first one that fails and never reaches the queue:
1 token and bank access  2 failure-pattern throttle  3 blank/null/invalid input, with pattern hints  4 duplicate (hash set)
5 GO / NO GO  (NO GO returns recommendations, nothing is queued)  6 queue.
Nothing raises to the caller: every outcome is a dict with a status."""
from __future__ import annotations
import hashlib, json, logging, time
import decision as D
import messages as M
from auth import FailurePatterns, RequestLedger, TokenService
from errors import AuthError, Forbidden, QueueUnavailable, TraderError
from recommend import recommend
from validation import validate_request

log = logging.getLogger('trader.gateway')
NUM = ("shares", "price", "fair_value", "min_price", "cost_basis", "limit", "volume")


class Gateway:
    def __init__(self, tokens: TokenService, queue, fair_values: dict, router=None, messages=None, patterns=None, ledger=None,
                 notifier=None, dedupe_ttl=3600.0, clock=time.time):
        self.tokens, self.queue, self.fair = tokens, queue, fair_values
        self.router, self.msgs = router, messages or M.MessageService()
        self.patterns, self.ledger = patterns or FailurePatterns(clock=clock), ledger or RequestLedger()
        self.habits, self.clock, self.ttl = M.PatternMemory(), clock, dedupe_ttl
        self.seen: dict[str, float] = {}                      # fingerprint -> time first accepted (the hash set)
        self.stats = {"blocked_at_ui": 0, "duplicates": 0, "no_go": 0, "queued": 0, "auth": 0, "throttled": 0}

    # --- input clean-up (also what the UI runs before sending) ---------------------------------
    def clean(self, raw):
        """Returns (payload, hints, issues). Reads '9,50', 'Bs 1.200', '15 min', '31/12/2026'; never raises."""
        if not isinstance(raw, dict): return {}, [], [{"field": "body", "code": "required"}]
        out, hints, issues = {}, [], []
        for k, v in raw.items():
            if isinstance(v, str): v = v.strip()
            if v is None or v == "" or (isinstance(v, (list, dict)) and not v): continue      # blank and null count as missing
            if k in NUM:
                n, h = M.parse_number(v)
                if n is None: issues.append({"field": k, "code": "type"}); continue
                if h: hints.append(h)
                out[k] = int(n) if k == "shares" and n == int(n) else n
            elif k in ("window_start", "window_end"):
                d, h = M.parse_date(v)
                if d is None: issues.append({"field": k, "code": "type"}); continue
                if h: hints.append(h)
                out[k] = d.isoformat()
            elif k == "quote_age_min":
                n, h = M.parse_minutes(v)
                if n is None: issues.append({"field": k, "code": "type"}); continue
                if h: hints.append(h)
                out[k] = n
            else: out[k] = v
        return out, hints, issues

    @staticmethod
    def fingerprint(tenant, payload) -> str:
        return hashlib.sha256(json.dumps([tenant, payload], sort_keys=True, default=str).encode()).hexdigest()

    def _expire(self):
        now = self.clock()
        for k in [k for k, t in self.seen.items() if now - t > self.ttl]: del self.seen[k]

    def _fail(self, claims_tenant, code, fields, **extra):
        pat = FailurePatterns.pattern(code, fields)
        act = self.patterns.fail(claims_tenant, pat)
        ep = None
        if self.router is not None and act["action"] == "reroute":
            try: ep = self.router.pick(extra.pop("region", "la_paz"), avoid=act["avoid"]).name
            except TraderError: ep = None
        extra.pop("region", None)
        return {"next": act, "endpoint": ep, **extra}

    # --- main entry ---------------------------------------------------------------------------
    def submit(self, token, raw, region="la_paz"):
        stage = "token check"
        try:
            try: c = self.tokens.verify(token)
            except AuthError as e: self.stats["auth"] += 1; return {"status": "UNAUTHENTICATED", "message": str(e)}
            stage = "input clean-up"
            payload, hints, issues = self.clean(raw)
            bank = payload.get("bank_id")
            if bank:
                try: TokenService.check_bank(c, bank)
                except Forbidden as e: self.stats["auth"] += 1; return {"status": "FORBIDDEN", "message": str(e)}
            pat = None
            res = validate_request(payload) if not issues else None
            if res is not None and not res.ok: issues += [i.__dict__ for i in res.issues]
            if issues:
                fields = [i["field"] for i in issues]; pat = FailurePatterns.pattern("input", fields)
                wait = self.patterns.blocked_for(c.tenant, pat)
                if wait: self.stats["throttled"] += 1; return {"status": "THROTTLED", "retry_after_s": wait, "message": "the same input error was repeated several times; fix the fields first"}
                self.stats["blocked_at_ui"] += 1
                for h in hints: self.habits.note(c.tenant, h)
                r = self._fail(c.tenant, "input", fields, region=region)
                return {"status": "REJECTED_AT_UI", "reached_queue": False, **self.msgs.explain(issues, raw if isinstance(raw, dict) else {}), "hints": hints, "habit": self.habits.habit(c.tenant), **r}
            stage = "duplicate check"
            fp = self.fingerprint(c.tenant, payload); self._expire()
            if fp in self.seen:
                self.stats["duplicates"] += 1
                return {"status": "DUPLICATE", "reached_queue": False, "first_seen_s_ago": round(self.clock() - self.seen[fp], 1)}
            stage = "GO / NO GO decision"
            # GO / NO GO with the data the user entered
            fair = payload.get("fair_value", self.fair.get(payload["bank_id"]))
            args = dict(role=c.role, strategy=payload.get("strategy", "threshold"), bank=payload["bank_id"], fair_value=fair, price=payload.get("price"),
                        shares=payload["shares"], window_days=max(1, (res.value.window_end - res.value.window_start).days) if res else 1,
                        quote_age_min=payload.get("quote_age_min"), currency=payload.get("currency", "calm"))
            extra = {k: payload[k] for k in ("roe", "volume", "limit") if k in payload}
            dec = D.decide(**args, **extra)
            if dec["decision"] != "GO":
                self.stats["no_go"] += 1; stage = "recommendation"
                rec = recommend(args["role"], args["strategy"], args["bank"], args["fair_value"], args["price"], args["shares"], args["window_days"], args["quote_age_min"], args["currency"], **extra)
                self.patterns.fail(c.tenant, FailurePatterns.pattern("nogo", [g["name"] for g in dec["gates"] if g["status"] == "fail"]))
                return {"status": "NO_GO" if dec["decision"] == "NO GO" else dec["decision"].replace(" ", "_"), "reached_queue": False, "gates": dec["gates"], "recommendation": rec}
            stage = "queue"
            try:
                q = self.queue.submit(payload)
            except Exception as e:
                raise QueueUnavailable(str(e))
            if not q.get("accepted"): return {"status": "REJECTED_AT_QUEUE", "issues": q.get("issues", [])}
            self.seen[fp] = self.clock(); self.stats["queued"] += 1
            self.patterns.ok(c.tenant, FailurePatterns.pattern("input", [])); 
            self.ledger.record(c, q["request_id"], state="QUEUED", bank=payload["bank_id"], partition=q["partition"])
            return {"status": "QUEUED", "reached_queue": True, "request_id": q["request_id"], "partition": q["partition"], "route": dec["route"], "hints": hints}
        except TraderError as e:
            return {"status": "UNAVAILABLE" if e.retryable else "ERROR", "code": e.code, "message": str(e), "retryable": e.retryable}
        except Exception as e:                       # last net: never leak a stack trace to the caller
            log.exception("gateway failed during %s", stage)
            kind = type(e).__name__
            return {"status": "ERROR", "code": "internal_" + kind, "stage": stage, "exception": kind,
                    "message": f"{stage} failed with {kind}: {e}" if str(e) else f"{stage} failed with {kind}", "retryable": False}

    def status(self, token, request_id):
        try: return {"status": "OK", **self.ledger.status(self.tokens.verify(token), request_id)}
        except TraderError as e: return {"status": "FORBIDDEN" if isinstance(e, Forbidden) else "UNAUTHENTICATED", "message": str(e)}
