"""Marketing starting configuration: settings, roles (budget approval, campaign approval, launch and content review are
separate duties) and approval policies."""

from decimal import Decimal

D = Decimal
SERIES = {"mkt_campaign": "CMP-", "mkt_program": "MKP-", "mkt_audience": "AUD-"}


def _actions(module, actions=None):
    from apps.access import registry

    return [c for c, (m, r, a) in registry.PERMISSIONS.items() if m.key == module and (actions is None or a in actions)]


def roles():
    allp = [(c, "organization") for c in _actions("marketing")]
    view = [(c, "organization") for c in _actions("marketing", {"view"})]
    res = lambda *pairs: [(f"marketing.{r}.{a}", "organization") for r, acts in pairs for a in acts.split(",")]  # noqa: E731
    return [
        {"key": "marketing-director", "name": "Marketing Director", "priority": 40, "audience": "employee",
         "description": "Owns marketing: approves plans and campaigns (not their own), budgets within limit, emergency stop.", "grants": allp,
         "limits": {"discount": D("1000000")}, "widgets": ["approvals", "alerts"]},
        {"key": "campaign-manager", "name": "Campaign Manager", "priority": 52, "audience": "employee",
         "description": "Builds campaigns, briefs, audiences and journeys; launches approved campaigns. Can't approve them.",
         "grants": view + res(("campaign", "create,edit,export,launch"), ("audience", "manage"), ("automation", "manage"), ("plan", "manage"), ("content", "create,edit")),
         "widgets": ["my_work"]},
        {"key": "content-manager", "name": "Content & Brand Manager", "priority": 55, "audience": "employee",
         "description": "Creates and reviews content and brand assets (reviews others' work, not their own).",
         "grants": res(("campaign", "view"), ("content", "view,create,edit,approve")), "widgets": ["my_work"]},
        {"key": "ads-manager", "name": "Advertising Manager", "priority": 55, "audience": "employee",
         "description": "Reviews sponsored placements for policy and quality; watches spend and abuse.",
         "grants": res(("campaign", "view"), ("sponsored", "view,configure,approve"), ("analytics", "view")), "widgets": ["alerts"]},
        {"key": "marketing-analyst", "name": "Marketing Analyst", "priority": 60, "audience": "employee",
         "description": "Analytics, attribution, CAC and ROI (read-only).", "grants": view + res(("analytics", "export")), "widgets": []},
    ]


POLICIES = [
    {"key": "marketing.campaign", "name": "Campaign", "approval_type": "discount", "submit_permission": "marketing.campaign.edit", "requires_amount": True,
     "description": "Every campaign before launch; Finance joins above the budget threshold. The creator can't approve.",
     "levels": [("Marketing approval", "marketing.campaign.approve", 0, 48), ("Finance approval", "finance.budget.approve", 100000, 48)]},
    {"key": "marketing.plan", "name": "Marketing plan / experiment winner", "approval_type": "general", "submit_permission": "marketing.plan.manage",
     "requires_amount": False, "description": "Plans and programmes, and deploying an experiment's winner.",
     "levels": [("Marketing approval", "marketing.plan.approve", 0, 48)]},
]


def install(organization) -> None:
    from apps.access.defaults import expand
    from apps.access.models import Permission, Role, RoleApprovalLimit, RolePermission
    from apps.workflows.models import ApprovalLevel, ApprovalPolicy

    from . import models as m

    m.MarketingSettings.objects.get_or_create(organization=organization, defaults={"channels_enabled": ["in_app", "push", "whatsapp"],
                                                                                  "brand_guidelines": {"voice": "Warm, clear, never pushy",
                                                                                                       "required_disclosures": ["Sponsored", "T&C apply"]}})
    perms = {p.code: p for p in Permission.objects.all()}
    for spec in roles():
        role, _ = Role.objects.update_or_create(organization=organization, key=spec["key"], defaults={
            "name": spec["name"], "description": spec["description"], "priority": spec["priority"], "audience": spec["audience"],
            "home_widgets": spec.get("widgets", []), "is_system": True, "is_active": True})
        role.grants.all().delete()
        RolePermission.objects.bulk_create([RolePermission(role=role, permission=perms[c], scope=s) for c, s in expand(spec["grants"]) if c in perms])
        role.approval_limits.all().delete()
        RoleApprovalLimit.objects.bulk_create([RoleApprovalLimit(role=role, approval_type=t, max_amount=v, currency=organization.base_currency)
                                               for t, v in spec.get("limits", {}).items()])
    for spec in POLICIES:
        pol, created = ApprovalPolicy.objects.get_or_create(organization=organization, key=spec["key"], defaults={
            "name": spec["name"], "module": "marketing", "approval_type": spec["approval_type"], "description": spec["description"],
            "submit_permission": spec["submit_permission"], "requires_amount": spec["requires_amount"], "currency": organization.base_currency,
            "amount_unit": "currency" if spec["requires_amount"] else "count"})
        if created:
            for i, (name, perm, min_amount, hours) in enumerate(spec["levels"], start=1):
                ApprovalLevel.objects.create(policy=pol, sequence=i, name=name, approver_permission=perm, min_amount=D(min_amount), escalate_after_hours=hours,
                                             enforce_limit=False)
