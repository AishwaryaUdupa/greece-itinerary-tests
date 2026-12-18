"""API validation: every field may arrive missing, null, empty or blank; nothing raises to the caller.

validate_request() returns a Result with either a clean TradeRequest or a list of Issue(field, code, message).
Rules: strings are stripped, blank strings count as missing, empty lists count as missing, optional
fields that are missing become None, required fields that are missing produce a 'required' issue.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import date
from typing import Any

STRATEGY_TYPES = ("ladder", "threshold", "time_slices", "wait_fair_value", "exit_now")


@dataclass(frozen=True)
class Issue:
    field: str
    code: str      # required | type | range | choice | order
    message: str


@dataclass(frozen=True)
class TradeRequest:
    trader_id: str
    bank_id: str
    shares: int
    window_start: date
    window_end: date
    min_price: float | None = None
    cost_basis: float | None = None
    strategy_types: tuple[str, ...] = STRATEGY_TYPES


@dataclass
class Result:
    ok: bool
    value: TradeRequest | None = None
    issues: list[Issue] = field(default_factory=list)


def _blank(v: Any) -> bool:
    return v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, (list, tuple, dict, set)) and len(v) == 0)


def _text(p: dict, key: str, issues: list[Issue], required=True) -> str | None:
    v = p.get(key)
    if _blank(v):
        if required:
            issues.append(Issue(key, "required", f"{key} is missing or empty"))
        return None
    if not isinstance(v, str):
        issues.append(Issue(key, "type", f"{key} must be text"))
        return None
    return v.strip()


def _number(p: dict, key: str, issues: list[Issue], required=True, minimum=0.0, exclusive=False) -> float | None:
    v = p.get(key)
    if _blank(v):
        if required:
            issues.append(Issue(key, "required", f"{key} is missing or empty"))
        return None
    if isinstance(v, bool):
        issues.append(Issue(key, "type", f"{key} must be a number"))
        return None
    try:
        n = float(v)
    except (TypeError, ValueError):
        issues.append(Issue(key, "type", f"{key} must be a number"))
        return None
    if n != n or n in (float("inf"), float("-inf")):
        issues.append(Issue(key, "range", f"{key} must be a finite number"))
        return None
    if n < minimum or (exclusive and n == minimum):
        issues.append(Issue(key, "range", f"{key} must be {'above' if exclusive else 'at least'} {minimum:g}"))
        return None
    return n


def _date(p: dict, key: str, issues: list[Issue]) -> date | None:
    v = p.get(key)
    if _blank(v):
        issues.append(Issue(key, "required", f"{key} is missing or empty"))
        return None
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v).strip())
    except ValueError:
        issues.append(Issue(key, "type", f"{key} must be a date like 2026-12-31"))
        return None


def validate_request(payload: Any) -> Result:
    if not isinstance(payload, dict) or not payload:
        return Result(False, None, [Issue("body", "required", "request body is missing or empty")])
    issues: list[Issue] = []
    trader = _text(payload, "trader_id", issues)
    bank = _text(payload, "bank_id", issues)
    shares_f = _number(payload, "shares", issues, minimum=0, exclusive=True)
    if shares_f is not None and shares_f != int(shares_f):
        issues.append(Issue("shares", "type", "shares must be a whole number"))
        shares_f = None
    start, end = _date(payload, "window_start", issues), _date(payload, "window_end", issues)
    if start and end and end < start:
        issues.append(Issue("window_end", "order", "window_end is before window_start"))
    min_price = _number(payload, "min_price", issues, required=False, minimum=0, exclusive=True)
    cost = _number(payload, "cost_basis", issues, required=False, minimum=0)
    raw = payload.get("strategy_types")
    types = STRATEGY_TYPES
    if not _blank(raw):
        if not isinstance(raw, (list, tuple)):
            issues.append(Issue("strategy_types", "type", "strategy_types must be a list"))
        else:
            cleaned = tuple(dict.fromkeys(str(x).strip() for x in raw if not _blank(x)))
            bad = [x for x in cleaned if x not in STRATEGY_TYPES]
            if bad:
                issues.append(Issue("strategy_types", "choice", f"unknown strategy type: {', '.join(bad)}"))
            elif cleaned:
                types = cleaned
    if issues:
        return Result(False, None, issues)
    return Result(True, TradeRequest(trader, bank, int(shares_f), start, end, min_price, cost, types), [])
