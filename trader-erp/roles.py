"""User roles that can use the trader ERP, and how each changes the workflow.
All limits are assumptions to be set by the firm. Not financial advice."""
from __future__ import annotations

ALL = ("ladder", "threshold", "time_slices", "wait_fair_value", "exit_now")

ROLES = {
    "retail": dict(label="Retail trader", can_propose=True, can_trade=True, strategies=("threshold", "time_slices", "wait_fair_value", "exit_now"),
                   cap_bs=20_000, max_quote_age_min=30, block_on_watch=True, block_thin=True, max_fee_share=0.01,
                   second_approval_over_bs=None, notify=("trader",)),
    "desk": dict(label="Desk trader", can_propose=True, can_trade=True, strategies=ALL,
                 cap_bs=500_000, max_quote_age_min=15, block_on_watch=False, block_thin=False, max_fee_share=0.02,
                 second_approval_over_bs=100_000, notify=("trader", "compliance")),
    "analyst": dict(label="Analyst (recommends only)", can_propose=True, can_trade=False, strategies=ALL,
                    cap_bs=500_000, max_quote_age_min=60, block_on_watch=False, block_thin=False, max_fee_share=0.02,
                    second_approval_over_bs=None, notify=("desk",)),
    "compliance": dict(label="Compliance approver", can_propose=False, can_trade=False, strategies=(),
                       cap_bs=0, max_quote_age_min=0, block_on_watch=False, block_thin=False, max_fee_share=0,
                       second_approval_over_bs=None, notify=("desk",)),
}


def policy(role: str) -> dict:
    p = ROLES.get((role or "").strip().lower())
    if p is None:
        raise ValueError(f"unknown role: {role!r}")
    return p


def approval_route(role: str, position_bs: float) -> list[str]:
    """Who must act before a GO becomes an approved decision."""
    p = policy(role)
    if role == "compliance":
        return []
    if role == "analyst":
        return ["desk trader reviews", "desk trader confirms"]
    steps = ["trader confirms"]
    lim = p["second_approval_over_bs"]
    if lim is not None and position_bs > lim:
        steps.append("compliance approves")
    return steps
