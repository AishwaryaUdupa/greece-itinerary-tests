"""Roles configured by an admin. Only a token with role 'admin' may change them; every change is validated and logged.
Applied roles are what roles.policy() and decision.decide() read, so workflows follow the configuration."""
from __future__ import annotations
import copy, time
import roles as R
from errors import Forbidden, ValidationFailed

FIELDS = {"label": str, "can_propose": bool, "can_trade": bool, "strategies": tuple, "cap_bs": (int, float), "max_quote_age_min": (int, float),
          "block_on_watch": bool, "block_thin": bool, "max_fee_share": (int, float), "second_approval_over_bs": (int, float, type(None)), "notify": tuple}
BUILTIN = tuple(R.ROLES)


class RoleRegistry:
    def __init__(self, clock=time.time):
        self.base = copy.deepcopy(R.ROLES); self.audit: list[dict] = []; self.clock = clock
    def _check(self, spec: dict) -> dict:
        errs = []
        if not isinstance(spec, dict) or not spec: raise ValidationFailed("role settings are missing", issues=[{"field": "body", "code": "required"}])
        out = {}
        for k, v in spec.items():
            if k not in FIELDS: errs.append({"field": k, "code": "choice"}); continue
            if k in ("strategies", "notify") and isinstance(v, list): v = tuple(v)
            ok = isinstance(v, FIELDS[k]) and not (isinstance(v, bool) and FIELDS[k] != bool)
            if not ok or v == "" : errs.append({"field": k, "code": "type"}); continue
            if k == "strategies" and not set(v) <= set(R.ALL): errs.append({"field": k, "code": "choice"}); continue
            if k in ("cap_bs", "max_quote_age_min", "max_fee_share") and v < 0: errs.append({"field": k, "code": "range"}); continue
            if k == "max_fee_share" and v > 1: errs.append({"field": k, "code": "range"}); continue
            out[k] = v
        missing = [k for k in FIELDS if k not in out and k not in spec and not self._has_default]
        if errs: raise ValidationFailed("invalid role settings", issues=errs)
        return out
    _has_default = True
    def upsert(self, claims, name: str, spec: dict):
        if getattr(claims, "role", None) != "admin": raise Forbidden("only an admin can change roles")
        name = (name or "").strip().lower()
        if not name: raise ValidationFailed("role name is missing", issues=[{"field": "name", "code": "required"}])
        fields = self._check(spec)
        cur = copy.deepcopy(R.ROLES.get(name) or R.ROLES["retail"])     # a new role starts from the most restricted one
        cur.update(fields)
        R.ROLES[name] = cur
        self.audit.append({"at": self.clock(), "by": claims.tenant, "role": name, "change": fields})
        return cur
    def remove(self, claims, name: str):
        if getattr(claims, "role", None) != "admin": raise Forbidden("only an admin can change roles")
        if name in BUILTIN: raise ValidationFailed("built-in roles cannot be removed", issues=[{"field": "name", "code": "choice"}])
        R.ROLES.pop(name, None); self.audit.append({"at": self.clock(), "by": claims.tenant, "role": name, "change": "removed"})
    def reset(self):
        R.ROLES.clear(); R.ROLES.update(copy.deepcopy(self.base))
