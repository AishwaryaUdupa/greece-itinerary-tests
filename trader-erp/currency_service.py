"""Currency pressure microservice wrapper. fetch() returns a label such as 'calm' or 'watch'. When the feed fails
repeatedly it is marked down once, an email goes out through the notification service, and callers get the last known
label marked stale. A recovery email goes out once when it works again."""
from __future__ import annotations
import time
from errors import ServiceUnavailable


class CurrencyPressureService:
    def __init__(self, fetch, notifier, audiences=("trader", "desk", "compliance"), down_after=3, clock=time.time):
        self.fetch, self.notifier, self.aud, self.down_after, self.clock = fetch, notifier, audiences, down_after, clock
        self.fails, self.down, self.last, self.last_at, self.err = 0, False, None, None, ""
        self.alerts: list = []
    def check(self) -> dict:
        try:
            label = self.fetch()
            if not isinstance(label, str) or not label.strip(): raise ServiceUnavailable("empty label")
            label = label.strip().lower()
        except Exception as e:                           # any failure of the feed counts, none escapes to the caller
            self.fails += 1; self.err = f"{type(e).__name__}: {e}"
            if self.fails >= self.down_after and not self.down:
                self.down = True
                self.alerts += self.notifier.notify("currency_service_down", self.aud, {"reason": f"{self.fails} failed checks. Last error: {self.err}"}, key=f"cur-down-{self.clock():.0f}")
            return {"label": self.last, "stale": True, "down": self.down, "error": self.err}
        was_down = self.down
        self.fails, self.down, self.last, self.last_at = 0, False, label, self.clock()
        if was_down: self.alerts += self.notifier.notify("currency_service_up", self.aud, {"reason": label}, key=f"cur-up-{self.clock():.0f}")
        return {"label": label, "stale": False, "down": False, "error": ""}
