"""Notification service: one Notifier, many channels (email by SMTP, webhook, file outbox, memory for tests).

Rules: blank or invalid recipients are skipped, never raised; the same dedup key is sent once;
a failing channel is retried with backoff and then reported as failed without stopping the others.
Nothing is sent unless an adapter is configured: the default adapters here do not contact any server."""
from __future__ import annotations
import json, re, smtplib, time, urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from email.message import EmailMessage

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

TEMPLATES = {
    "decision_ready": ("{decision} for {bank}: {strategy}", "{actor} ran {strategy} on {shares} shares of {bank}.\nDecision: {decision}.\n{reasons}\nThis is decision support, not advice."),
    "approval_needed": ("Approval needed: {bank} {strategy}", "A GO decision for {shares} shares of {bank} ({strategy}) needs: {step}.\nOpen the app to approve or reject."),
    "approved": ("Approved: {bank} {strategy}", "{actor} approved {strategy} on {shares} shares of {bank}. No order was placed by the system."),
    "rejected": ("Rejected: {bank} {strategy}", "{actor} rejected {strategy} on {shares} shares of {bank}. Reason: {reason}"),
    "currency_service_down": ("Currency pressure feed is down", "The currency pressure service has been unreachable. {reason}\nDecisions that depend on it use the last known label and are marked as such until it recovers."),
    "currency_service_up": ("Currency pressure feed is back", "The currency pressure service is reachable again. Current label: {reason}."),
    "price_surge": ("Price surge: {bank}", "{reason}"),
    "better_value": ("Better value to sell: {bank}", "{reason}"),
    "better_buy": ("Better price to buy: {bank}", "{reason}"),
    "quote_stale": ("Quote is stale: {bank}", "The quote for {bank} is older than the freshness limit. Enter a new quote before approving."),
}


@dataclass
class Message:
    to: list[str]
    subject: str
    body: str
    channel: str = "email"
    key: str = ""


@dataclass
class Delivery:
    channel: str
    to: list[str]
    status: str          # sent | failed | skipped | duplicate
    detail: str = ""
    attempts: int = 0


class Adapter(ABC):
    @abstractmethod
    def send(self, msg: Message) -> None: ...


class SmtpAdapter(Adapter):
    def __init__(self, host, port=587, sender="", user=None, password=None, starttls=True, factory=smtplib.SMTP):
        self.host, self.port, self.sender, self.user, self.password, self.starttls, self.factory = host, port, sender, user, password, starttls, factory
    def send(self, msg: Message) -> None:
        m = EmailMessage(); m["From"], m["To"], m["Subject"] = self.sender, ", ".join(msg.to), msg.subject; m.set_content(msg.body)
        with self.factory(self.host, self.port, timeout=10) as s:
            if self.starttls: s.starttls()
            if self.user: s.login(self.user, self.password)
            s.send_message(m)


class WebhookAdapter(Adapter):
    def __init__(self, url, opener=urllib.request.urlopen): self.url, self.opener = url, opener
    def send(self, msg: Message) -> None:
        req = urllib.request.Request(self.url, data=json.dumps({"subject": msg.subject, "body": msg.body, "to": msg.to}).encode(),
                                     headers={"Content-Type": "application/json"})
        self.opener(req, timeout=10)


class FileOutboxAdapter(Adapter):
    def __init__(self, path): self.path = path
    def send(self, msg: Message) -> None:
        with open(self.path, "a") as f: f.write(json.dumps(msg.__dict__) + "\n")


@dataclass
class MemoryAdapter(Adapter):
    sent: list = field(default_factory=list)
    fail_times: int = 0
    def send(self, msg: Message) -> None:
        if self.fail_times > 0:
            self.fail_times -= 1; raise ConnectionError("simulated failure")
        self.sent.append(msg)


class Notifier:
    def __init__(self, adapters: dict[str, Adapter], directory: dict[str, list[str]], retries=3, sleep=time.sleep):
        self.adapters, self.directory, self.retries, self.sleep = adapters, directory, retries, sleep
        self._seen: set[str] = set()

    def notify(self, event: str, audiences, context: dict, channels=("email",), key: str | None = None) -> list[Delivery]:
        if event not in TEMPLATES: return [Delivery("-", [], "skipped", f"unknown event {event}")]
        subj, body = TEMPLATES[event]
        ctx = {k: ("" if v is None else v) for k in ("actor", "bank", "strategy", "shares", "decision", "reasons", "step", "reason") for v in [context.get(k)]}
        subject, text = subj.format(**ctx), body.format(**ctx)
        raw = [a for aud in (audiences or []) for a in self.directory.get(aud, [])]
        to = [a.strip() for a in dict.fromkeys(raw) if isinstance(a, str) and EMAIL.match(a.strip())]
        out = []
        for ch in channels or ():
            k = f"{key or event}:{ch}"
            if not to: out.append(Delivery(ch, [], "skipped", "no valid recipient")); continue
            if k in self._seen: out.append(Delivery(ch, to, "duplicate", "already sent")); continue
            ad = self.adapters.get(ch)
            if ad is None: out.append(Delivery(ch, to, "skipped", "channel not configured")); continue
            out.append(self._send(ad, Message(to, subject, text, ch, k), k))
        return out

    def _send(self, ad, msg, k) -> Delivery:
        err = ""
        for i in range(1, self.retries + 1):
            try:
                ad.send(msg); self._seen.add(k); return Delivery(msg.channel, msg.to, "sent", "", i)
            except Exception as e:
                err = f"{type(e).__name__}: {e}"
                if i < self.retries: self.sleep(0.5 * 2 ** (i - 1))
        return Delivery(msg.channel, msg.to, "failed", err, self.retries)
