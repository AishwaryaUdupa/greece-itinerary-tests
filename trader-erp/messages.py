"""Message service: turns validation issues into plain messages and spots common entry patterns
(decimal comma, thousands separators, units typed in number fields, dd/mm/yyyy dates, '1h' for minutes).
A separate small service with a versioned catalogue so any UI can cache it; nothing here calls other services."""
from __future__ import annotations
import re
from datetime import date

VERSION = "1"
LABEL = {"trader_id": "Trader", "bank_id": "Bank", "shares": "Shares", "window_start": "Window start", "window_end": "Window end",
         "price": "Market price", "quote_age_min": "Quote age", "min_price": "Minimum price", "role": "Role", "strategy": "Strategy",
         "currency": "Currency label", "volume": "Daily volume", "fee": "Fee", "limit": "Limit price", "body": "Request"}
EXAMPLE = {"price": "9.50", "shares": "2000", "window_start": "2026-12-20", "window_end": "2026-12-31", "quote_age_min": "5", "bank_id": "BNB"}
CATALOGUE = {"required": "{label} is missing. Enter {example}.", "type": "{label} is not in a form we can read. Try {example}.",
             "range": "{label} is outside the allowed range.", "choice": "{label} is not one of the allowed options.",
             "order": "{label} comes before the start date."}


def parse_number(raw):
    """Returns (value or None, hint or None). Never raises."""
    if raw is None or isinstance(raw, bool): return None, None
    if isinstance(raw, (int, float)): return float(raw), None
    s = re.sub(r"(bs\.?|bob|usd|\$|shares?|sh\b|%)", "", str(raw).strip().lower()).replace(" ", "")
    if not s: return None, None
    hint, t = None, s
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})+,\d+", s): t = s.replace(".", "").replace(",", "."); hint = f"read {raw} as {t}"
    elif re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", s): t = s.replace(",", ""); hint = f"read {raw} as {t}"
    elif re.fullmatch(r"-?\d+,\d{1,2}", s): t = s.replace(",", "."); hint = f"read {raw} as {t}"
    elif t != str(raw).strip(): hint = f"units removed: read {raw} as {t}"
    try:
        v = float(t)
    except ValueError:
        return None, f"{raw!r} is not a number"
    return v, hint


def parse_minutes(raw):
    if isinstance(raw, (int, float)) and not isinstance(raw, bool): return float(raw), None
    m = re.fullmatch(r"\s*(\d+(?:[.,]\d+)?)\s*(m|min|mins|h|hr|hrs)?\s*", str(raw or "").lower())
    if not m: return None, f"{raw!r} is not a time; use minutes such as 5"
    v = float(m.group(1).replace(",", ".")); h = m.group(2) in ("h", "hr", "hrs")
    return (v * 60 if h else v), (f"read {raw} as {v * 60:g} minutes" if h else None)


def parse_date(raw):
    """ISO date, or dd/mm/yyyy and dd-mm-yyyy (day first, as is usual in Bolivia)."""
    if isinstance(raw, date): return raw, None
    s = str(raw or "").strip()
    try: return date.fromisoformat(s), None
    except ValueError: pass
    m = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", s)
    if m:
        try:
            d = date(int(m[3]), int(m[2]), int(m[1])); return d, f"read {s} as {d.isoformat()} (day first)"
        except ValueError: pass
    return None, f"{s!r} is not a date; use 2026-12-31"


class MessageService:
    def __init__(self): self.version = VERSION
    def explain(self, issues, raw=None):
        raw = raw or {}; out = []
        for i in issues:
            f, c = i["field"], i["code"]
            label, ex = LABEL.get(f, f), EXAMPLE.get(f, "a value")
            msg = CATALOGUE.get(c, "{label} needs attention.").format(label=label, example=ex)
            sug = None
            if f in ("price", "shares", "limit", "volume", "fee", "min_price") and f in raw:
                v, h = parse_number(raw[f]); sug = h if v is not None else None
            elif f in ("window_start", "window_end") and f in raw:
                d, h = parse_date(raw[f]); sug = h if d else None
            elif f == "quote_age_min" and f in raw:
                v, h = parse_minutes(raw[f]); sug = h if v is not None else None
            elif c == "order": sug = "swap the two dates"
            out.append({"field": f, "code": c, "message": msg, "suggestion": sug})
        return {"version": self.version, "messages": out}


class PatternMemory:
    """Remembers how each user types numbers, so a repeated style is read the same way and mentioned once."""
    def __init__(self): self.seen: dict[tuple, int] = {}
    def note(self, user, hint):
        if not hint: return
        k = (user, "decimal_comma" if re.search(r"\d,\d{1,2}\b", hint) and "as" in hint else "other")
        self.seen[k] = self.seen.get(k, 0) + 1
    def habit(self, user) -> str | None:
        return "decimal comma" if self.seen.get((user, "decimal_comma"), 0) >= 2 else None
