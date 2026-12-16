"""
Partner App ↔ Business OS: partner edits Click must inspect go to the OS Approvals inbox (Partner Managers decide);
the decision is applied back here by the hooks below, in the approval's transaction.
"""

from __future__ import annotations

POLICIES = [
    {"key": "partners.profile_change", "name": "Partner profile change", "levels": [("Partner inspection", 24)],
     "description": "A partner edited their business profile, address or category details in the Partner App. Inspect and approve before customers see it."},
    {"key": "partners.payout_change", "name": "Partner payout account", "levels": [("Partner inspection", 24), ("Finance check", 24)],
     "description": "A partner added or changed the bank account / UPI ID Click pays settlements into."},
]
APPROVER = {"Partner inspection": "partners.verification.approve", "Finance check": "finance.settlement.approve"}


def install(organization, ApprovalPolicy=None, ApprovalLevel=None) -> None:
    """Idempotent. Runs from access.defaults.install (new organizations) and the partners data migration."""
    if ApprovalPolicy is None:
        from apps.workflows.models import ApprovalLevel, ApprovalPolicy  # noqa: F811
    for spec in POLICIES:
        pol, created = ApprovalPolicy.objects.get_or_create(organization=organization, key=spec["key"], defaults={
            "name": spec["name"], "module": "partners", "approval_type": "general", "description": spec["description"],
            "submit_permission": "partners.workspace.view", "requires_amount": False, "currency": "INR", "amount_unit": "count",
            "allow_request_changes": False})
        if created or not pol.levels.exists():
            for i, (name, hours) in enumerate(spec["levels"], start=1):
                ApprovalLevel.objects.get_or_create(policy=pol, sequence=i, defaults={
                    "name": name, "approver_permission": APPROVER[name], "min_amount": 0, "escalate_after_hours": hours,
                    "enforce_limit": False})


def connect() -> None:
    from apps.access import defaults as access_defaults
    from apps.workflows.hooks import on_decision

    if install not in access_defaults.INSTALLERS:
        access_defaults.INSTALLERS.append(install)

    def apply(req, outcome):
        from .account import decide_change
        from .models import PartnerChangeRequest

        if outcome not in ("approved", "rejected"):
            return
        change = PartnerChangeRequest.objects.filter(pk=req.resource_id).first() if req.resource_id else None
        if change is None:
            return
        note = ""
        if outcome == "rejected":
            last = req.history.filter(kind="rejected").order_by("-created_at").first()
            note = (last.body if last else "").split(". ", 1)[-1]
        decide_change(change, outcome == "approved", note)

    for spec in POLICIES:
        on_decision(spec["key"])(apply)
