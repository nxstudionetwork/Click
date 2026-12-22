"""Sales & Commerce starting configuration (idempotent, editable afterwards): pipeline stages, fee definitions, a membership
plan, a default territory, roles with separation of duties, and approval policies (quote discounts, price rules,
promotions, refunds)."""

from decimal import Decimal

D = Decimal
SERIES = {"lead": "LEAD-", "opportunity": "OPP-", "quote": "QT-", "sales_order": "SO-", "sales_account": "ACC-", "subscription": "SUB-",
          "promotion": "PROMO-", "price_rule": "PRC-", "after_sales": "ASR-"}

STAGES = [("new", "New", 10, False, False), ("qualification", "Qualification", 20, False, False), ("discovery", "Discovery", 30, False, False),
          ("proposal", "Proposal", 50, False, False), ("negotiation", "Negotiation", 70, False, False), ("approval", "Approval", 85, False, False),
          ("won", "Closed won", 100, True, False), ("lost", "Closed lost", 0, False, True)]

FEES = [("platform", "Platform fee", "platform", "Per order fee charged to the customer for using Click.", "fixed", "5"),
        ("convenience", "Convenience fee", "convenience", "Charged on online bookings (tickets, travel).", "pct", "2"),
        ("service", "Service fee", "service", "Charged on Click-operated services.", "pct", "5")]


def _actions(module, actions=None):
    from apps.access import registry

    return [c for c, (m, r, a) in registry.PERMISSIONS.items() if m.key == module and (actions is None or a in actions)]


def roles():
    allp = [(c, "organization") for c in _actions("sales")]
    view = lambda scope: [(c, scope) for c in _actions("sales", {"view"})]  # noqa: E731
    res = lambda scope, *pairs: [(f"sales.{r}.{a}", scope) for r, acts in pairs for a in acts.split(",")]  # noqa: E731
    return [
        {"key": "sales-director", "name": "Sales & Commerce Director", "priority": 38, "audience": "employee",
         "description": "Owns sales and commerce: pipeline, pricing, promotions, targets; approves within limits.", "grants": allp,
         "limits": {"discount": None, "refund": D("500000"), "commercial": None}, "widgets": ["approvals", "alerts"]},
        {"key": "sales-manager", "name": "Sales Manager", "priority": 48, "audience": "employee",
         "description": "Leads a sales team in a unit: sees the team's pipeline, approves quote discounts within limit.",
         "grants": view("branch") + res("branch", ("lead", "create,edit,export"), ("opportunity", "create,edit,export"), ("quote", "create,edit,approve,reject,export"),
                                      ("order", "create,edit,cancel"), ("account", "create,edit"), ("aftersales", "request"), ("target", "configure")),
         "limits": {"discount": D("100000")}, "widgets": ["approvals", "my_work"]},
        {"key": "sales-executive", "name": "Sales Executive", "priority": 60, "audience": "employee",
         "description": "Works own leads, opportunities and quotes. Can't approve their own discounts.",
         "grants": res("own", ("lead", "view,create,edit"), ("opportunity", "view,create,edit"), ("quote", "view,create,edit"), ("order", "view,create"),
                       ("account", "view,create"), ("target", "view"), ("customer", "view"))
                   + [("sales.pricing.view", "organization"), ("sales.promotion.view", "organization"), ("sales.forecast.view", "own")],
         "widgets": ["my_work"]},
        {"key": "pricing-manager", "name": "Pricing & Promotions Manager", "priority": 50, "audience": "employee",
         "description": "Configures price rules, fees and promotions (someone else approves them).",
         "grants": view("organization") + res("organization", ("pricing", "configure"), ("promotion", "configure")), "widgets": ["my_work"]},
        {"key": "commercial-approver", "name": "Commercial Approver", "priority": 45, "audience": "employee",
         "description": "Approves price rules and promotions (not their own). Sees marketplace economics.",
         "grants": view("organization") + res("organization", ("pricing", "approve"), ("promotion", "approve"), ("quote", "approve,reject")),
         "limits": {"discount": D("500000"), "commercial": None}, "widgets": ["approvals"]},
        {"key": "commerce-manager", "name": "Commerce Manager", "priority": 52, "audience": "employee",
         "description": "Marketplace operations: orders, cancellations, returns and refund requests, subscriptions, commercial risk.",
         "grants": view("organization") + res("organization", ("order", "edit,cancel,export"), ("aftersales", "request,approve"), ("subscription", "manage"),
                                              ("marketplace", "export"), ("risk", "manage")),
         "limits": {"refund": D("25000")}, "widgets": ["alerts", "my_work"]},
        {"key": "sales-analyst", "name": "Sales Operations Analyst", "priority": 58, "audience": "employee",
         "description": "Analytics, forecasts and targets. Read-only on deals.",
         "grants": view("organization") + res("organization", ("analytics", "export"), ("target", "configure"), ("marketplace", "export")), "widgets": []},
    ]


POLICIES = [
    {"key": "sales.quote", "name": "Quote discount", "approval_type": "discount", "submit_permission": "sales.quote.create", "requires_amount": True,
     "description": "Quotes whose discount is above the auto-approval threshold. The amount is the discount value; the owner can't approve.",
     "levels": [("Sales manager", "sales.quote.approve", 0, 24), ("Commercial approval", "sales.pricing.approve", 100000, 48)]},
    {"key": "sales.pricing", "name": "Price rule", "approval_type": "commercial", "submit_permission": "sales.pricing.configure", "requires_amount": False,
     "description": "A price rule only applies to live prices once someone other than its author approves it.",
     "levels": [("Commercial approval", "sales.pricing.approve", 0, 48)]},
    {"key": "sales.promotion", "name": "Promotion / discount campaign", "approval_type": "discount", "submit_permission": "sales.promotion.configure",
     "requires_amount": True, "description": "Promotions with their funding. The amount is Click's share of the budget; Finance joins for large budgets.",
     "levels": [("Commercial approval", "sales.promotion.approve", 0, 48), ("Finance approval", "finance.ledger.approve", 200000, 48)]},
    {"key": "sales.refund", "name": "Cancellation / return / refund request", "approval_type": "refund", "submit_permission": "sales.aftersales.request",
     "requires_amount": True, "description": "Approved requests go to Finance, which executes the refund; the requester can't approve or complete it.",
     "levels": [("Commerce approval", "sales.aftersales.approve", 0, 24), ("Finance approval", "finance.refund.approve", 25000, 24)]},
]


def install(organization) -> None:
    from apps.access.defaults import expand
    from apps.access.models import Permission, Role, RoleApprovalLimit, RolePermission
    from apps.workflows.models import ApprovalLevel, ApprovalPolicy

    from . import models as m

    for i, (key, name, prob, won, lost) in enumerate(STAGES, start=1):
        m.PipelineStage.objects.get_or_create(organization=organization, key=key, defaults={"name": name, "sequence": i * 10, "probability": prob,
                                                                                            "is_won": won, "is_lost": lost})
    for key, name, kind, definition, method, value in FEES:
        m.Fee.objects.get_or_create(organization=organization, key=key, defaults={"name": name, "kind": kind, "definition": definition, "method": method,
                                                                                  "value": D(value)})
    m.SubscriptionPlan.objects.get_or_create(organization=organization, code="CLICK-PLUS", defaults={
        "name": "Click Plus membership", "kind": "membership", "price": D("149"), "interval": "monthly", "trial_days": 14,
        "benefits": ["Free delivery over ₹199", "Member prices", "Priority support"]})
    m.SalesPolicy.objects.get_or_create(organization=organization)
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
            "name": spec["name"], "module": "sales", "approval_type": spec["approval_type"], "description": spec["description"],
            "submit_permission": spec["submit_permission"], "requires_amount": spec["requires_amount"], "currency": organization.base_currency,
            "amount_unit": "currency" if spec["requires_amount"] else "count"})
        if created:
            for i, (name, perm, min_amount, hours) in enumerate(spec["levels"], start=1):
                ApprovalLevel.objects.create(policy=pol, sequence=i, name=name, approver_permission=perm, min_amount=D(min_amount), escalate_after_hours=hours,
                                             enforce_limit=spec["approval_type"] in ("discount", "refund") and perm.startswith("sales."))
