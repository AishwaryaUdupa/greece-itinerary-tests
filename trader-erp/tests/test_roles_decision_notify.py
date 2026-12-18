import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest
from roles import policy, approval_route
from decision import decide
from notifications import Notifier, MemoryAdapter, SmtpAdapter, Message

def run(role="desk", strat="threshold", **kw):
    a = dict(bank="BNB", fair_value=10.32, price=9.0, shares=2000, window_days=30, quote_age_min=5, currency="calm", roe=0.128, volume=5000)
    a.update(kw); return decide(role, strat, a.pop("bank"), a.pop("fair_value"), a.pop("price"), a.pop("shares"), a.pop("window_days"), a.pop("quote_age_min"), a.pop("currency"), **a)
def st(r, n): return next(g["status"] for g in r["gates"] if g["name"] == n)

def test_go_and_route():
    r = run(); assert r["decision"] == "GO" and r["route"] == ["trader confirms"]
def test_desk_big_position_needs_compliance():
    r = run(price=9.0, shares=20000, volume=10**7, window_days=30); assert r["decision"] == "GO" and r["route"] == ["trader confirms", "compliance approves"]
def test_retail_cap_and_strategy_access():
    assert st(run("retail", shares=5000), "position") == "fail"
    assert st(run("retail", "ladder"), "role") == "fail"
def test_roles_differ_on_watch():
    assert run("retail", currency="watch")["decision"] == "NO GO"
    assert run("desk", currency="watch")["decision"] == "GO"
def test_stress_only_allows_exit():
    assert run(currency="stress")["decision"] == "NO GO"
    assert run(strat="exit_now", currency="stress")["decision"] == "GO"
def test_analyst_recommends_compliance_has_no_access():
    assert run("analyst")["route"] == ["desk trader reviews", "desk trader confirms"]
    assert run("compliance")["decision"] == "NO ACCESS"
def test_bad_inputs_never_raise():
    for kw in ({"price": None}, {"price": float("nan")}, {"shares": 0}, {"shares": 2.5}, {"fair_value": None}, {"window_days": None}, {"quote_age_min": None}, {"quote_age_min": 999}):
        r = run(**kw); assert r["decision"] == "NO GO" and r["gates"][-1]["name"] == "data"
    with pytest.raises(ValueError): policy("ceo")
def test_strategy_gates():
    assert st(run(strat="threshold", limit=9.0), "strategy") == "fail"
    assert st(run(strat="threshold", limit=20.0), "strategy") == "fail"
    assert st(run(strat="wait_fair_value", price=9.0), "strategy") == "fail"       # 9.0 is above low end 8.77
    assert run(strat="wait_fair_value", price=7.0, shares=2500)["decision"] == "GO"
    assert st(run(strat="wait_fair_value", price=7.0, window_days=3), "strategy") == "fail"
    assert st(run(strat="time_slices", shares=3), "strategy") == "fail"
    assert st(run(strat="ladder", shares=3), "strategy") == "fail"
    assert st(run(strat="exit_now", price=7.0), "strategy") == "fail"
    assert run(strat="exit_now", price=9.0)["decision"] == "GO"
def test_thin_market_blocks_retail_only():
    assert st(run("retail", shares=900, volume=100), "market depth") == "fail"
    assert st(run("desk", shares=900, volume=100), "market depth") == "warn"

DIR = {"trader": ["t@x.com", " ", None, "bad"], "compliance": ["c@x.com", "t@x.com"]}
CTX = dict(actor="Ana", bank="BNB", strategy="threshold", shares=100, decision="GO", reasons="ok", step="compliance approves")
def test_notifier_sends_skips_dedups():
    m = MemoryAdapter(); n = Notifier({"email": m}, DIR, sleep=lambda s: None)
    d = n.notify("approval_needed", ["trader", "compliance"], CTX, key="d1")
    assert d[0].status == "sent" and m.sent[0].to == ["t@x.com", "c@x.com"] and "BNB" in m.sent[0].subject
    assert n.notify("approval_needed", ["trader"], CTX, key="d1")[0].status == "duplicate"
    assert n.notify("approved", ["nobody"], CTX)[0].status == "skipped"
    assert n.notify("nope", ["trader"], CTX)[0].status == "skipped"
    assert n.notify("approved", ["trader"], CTX, channels=("slack",))[0].status == "skipped"
def test_retry_then_fail_does_not_stop_other_channels():
    flaky, good, waits = MemoryAdapter(fail_times=2), MemoryAdapter(), []
    n = Notifier({"email": flaky, "webhook": good}, DIR, sleep=waits.append)
    d = n.notify("approved", ["trader"], CTX, channels=("email", "webhook"))
    assert [x.status for x in d] == ["sent", "sent"] and d[0].attempts == 3 and waits == [0.5, 1.0]
    bad = MemoryAdapter(fail_times=9); n2 = Notifier({"email": bad, "webhook": good}, DIR, sleep=lambda s: None)
    d2 = n2.notify("rejected", ["trader"], dict(CTX, reason="x"), channels=("email", "webhook"), key="k2")
    assert d2[0].status == "failed" and d2[1].status == "sent"
def test_smtp_adapter_uses_factory():
    calls = []
    class S:
        def __init__(s, h, p, timeout): calls.append(("init", h, p))
        def __enter__(s): return s
        def __exit__(s, *a): pass
        def starttls(s): calls.append("tls")
        def login(s, u, p): calls.append("login")
        def send_message(s, m): calls.append(("to", m["To"]))
    SmtpAdapter("smtp.x", 587, "a@x.com", "u", "p", factory=S).send(Message(["t@x.com"], "s", "b"))
    assert calls == [("init", "smtp.x", 587), "tls", "login", ("to", "t@x.com")]
