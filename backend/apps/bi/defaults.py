"""Analytics starting configuration (idempotent, editable afterwards): roles that separate defining metrics from consuming
them, the service role scheduled jobs run as, approval policies for KPI definitions and official reports, the core
catalog (datasets over the source modules), governed KPIs for Click's key measures and a starter set of quality rules.
Nothing here copies operational data — datasets describe where the facts live."""

from decimal import Decimal

D = Decimal


def _actions(module, actions=None):
    from apps.access import registry

    return [c for c, (m, r, a) in registry.PERMISSIONS.items() if m.key == module and (actions is None or a in actions)]


def roles():
    res = lambda scope, *pairs: [(f"analytics.{r}.{a}", scope) for r, acts in pairs for a in acts.split(",")]  # noqa: E731
    return [
        {"key": "analytics-head", "name": "Head of Analytics & BI", "priority": 26, "audience": "employee",
         "description": "Owns the semantic layer, KPI governance and certification, the data catalog and analytics settings. Approves KPI definitions "
                        "and official reports. Sees values only where their other roles allow — governing a KPI is not seeing every number.",
         "grants": [(c, "organization") for c in _actions("analytics")], "widgets": ["approvals", "alerts", "insights"]},
        {"key": "data-analyst", "name": "Data / BI Analyst", "priority": 50, "audience": "employee",
         "description": "Builds dashboards, reports, analyses, forecasts and scenarios from governed KPIs; drafts KPI definitions for approval; "
                        "investigates insights. Cannot approve their own definitions.",
         "grants": res("organization", ("business", "view"), ("kpi", "view,manage"), ("dashboard", "view,create,edit"), ("report", "view,create,export"),
                       ("explore", "view,export"), ("catalog", "view"), ("quality", "view"), ("forecast", "view,manage"), ("insight", "view,manage"),
                       ("workspace", "view")), "widgets": ["insights", "my_work"]},
        {"key": "data-steward", "name": "Data Steward", "priority": 55, "audience": "employee",
         "description": "Looks after datasets: documentation, dictionary, lineage, quality rules and issue resolution; certifies datasets.",
         "grants": res("organization", ("catalog", "view,manage,certify"), ("quality", "view,manage"), ("kpi", "view"), ("explore", "view"),
                       ("workspace", "view")), "widgets": ["my_work"]},
        {"key": "analytics-consumer", "name": "Analytics Consumer", "priority": 80, "audience": "employee",
         "description": "Uses dashboards, reports, Ask Data and saved analyses. Every figure is limited by their own module access.",
         "grants": res("organization", ("dashboard", "view"), ("report", "view"), ("explore", "view"), ("kpi", "view"), ("insight", "view"),
                       ("workspace", "view")), "widgets": []},
        {"key": "analytics-service", "name": "Analytics service (scheduled jobs)", "priority": 95, "audience": "service",
         "description": "Identity of the scheduled analytics jobs (refresh, quality, reconciliation). Reads platform-wide measures only; "
                        "never signs in interactively and never acts for a person.",
         "grants": [("analytics.catalog.view", "organization"), ("analytics.kpi.view", "organization"), ("analytics.quality.view", "organization"),
                    ("finance.overview.view", "organization"), ("finance.commission.view", "organization"), ("finance.settlement.view", "organization"),
                    ("finance.tax.view", "organization"), ("analytics.business.view", "organization")], "widgets": []},
    ]


POLICIES = [
    ("analytics.kpi", "KPI definition", "analytics.kpi.manage", [("Analytics governance", "analytics.kpi.approve")], 72),
    ("analytics.report", "Management / regulatory report", "analytics.report.create", [("Report approver", "analytics.report.approve")], 48),
]

# code, title, kind, domain, source module, grain, read permission, refresh, upstream, transformations, dictionary
DATASETS = [
    ("platform-transactions", "Platform transactions (Finance breakdown)", "data_product", "finance", "finance", "One transaction breakdown line",
     "finance.overview.view", "scheduled", ["payments.Payment", "finance.TransactionBreakdown"],
     ["Captured payments split by Finance into gross, commission, platform fee, partner share, gateway fee, Click discount and tax",
      "Stored-value top-ups excluded", "Aggregated per day / month by occurred_at"],
     [{"name": "gross", "label": "Gross value", "type": "money", "definition": "What the customer paid (GTV component).", "sensitivity": "internal"},
      {"name": "commission", "label": "Commission", "type": "money", "definition": "Commission Click retains.", "sensitivity": "confidential"},
      {"name": "platform_fee", "label": "Platform fee", "type": "money", "definition": "Fee charged to the partner.", "sensitivity": "confidential"},
      {"name": "partner_share", "label": "Partner earnings", "type": "money", "definition": "Owed to the partner — not Click revenue.", "sensitivity": "confidential"},
      {"name": "click_revenue", "label": "Click revenue", "type": "money", "definition": "Commission + fees − Click-funded discounts.", "sensitivity": "confidential"},
      {"name": "occurred_at", "label": "Occurred at", "type": "datetime", "definition": "When the transaction was captured.", "sensitivity": "internal"}]),
    ("orders", "Orders, bookings and rides", "dataset", "operations", "orders", "One order", "", "live", ["orders.Order"], ["Awaiting-payment orders excluded"],
     [{"name": "status", "label": "Status", "type": "text", "definition": "Order lifecycle status.", "sensitivity": "internal"},
      {"name": "created_at", "label": "Created at", "type": "datetime", "definition": "When the order was placed.", "sensitivity": "internal"}]),
    ("projects", "Projects portfolio", "dataset", "projects", "projects", "One project", "projects.project.view", "live", ["projects.Project"],
     ["Row-level security by project membership and scope"], []),
    ("risks", "Risk register", "dataset", "risk", "grc", "One risk", "risk.risk.view", "live", ["grc.Risk"], ["Residual rating from the latest assessment"], []),
    ("procurement-orders", "Purchase orders", "dataset", "procurement", "procurement", "One purchase order", "procurement.order.view", "live",
     ["procurement.PurchaseOrder"], ["Drafts, pending, cancelled and rejected excluded"], []),
]

# code, title, metric, dataset code, domain, unit, direction, definition, formula, sensitivity, certified
KPIS = [
    ("gtv", "Gross transaction value (GTV)", "gmv", "platform-transactions", "finance", "money", "up",
     "Total value customers paid through Click for partner services in the period. Most of it belongs to partners.",
     "Sum of captured payment amounts by capture date.", "internal", True),
    ("click-revenue", "Click revenue", "click_revenue", "platform-transactions", "finance", "money", "up",
     "Revenue Click itself earns from transactions: commission and platform fees less Click-funded discounts.",
     "Sum of TransactionBreakdown.click_revenue for sales and refunds (stored value excluded).", "confidential", True),
    ("commission", "Commission", "commission", "platform-transactions", "finance", "money", "up", "Commission Click retains on partner transactions.",
     "Sum of TransactionBreakdown.commission.", "confidential", True),
    ("platform-fees", "Platform fees", "platform_fees", "platform-transactions", "finance", "money", "up", "Platform fees charged to partners.",
     "Sum of TransactionBreakdown.platform_fee.", "confidential", False),
    ("partner-earnings", "Partner earnings", "partner_earnings", "platform-transactions", "partners", "money", "up",
     "What partners earned from transactions — owed to partners, never Click revenue.", "Sum of TransactionBreakdown.partner_share.", "confidential", True),
    ("gateway-costs", "Payment gateway costs", "gateway_costs", "platform-transactions", "finance", "money", "down", "Gateway fees Click pays on payments.",
     "Sum of TransactionBreakdown.gateway_fee.", "confidential", False),
    ("orders", "Orders", "orders", "orders", "operations", "count", "up", "Orders placed (excluding those still awaiting payment).",
     "Count of orders by creation date.", "internal", True),
    ("projects-at-risk", "Projects at risk", "projects_at_risk", "projects", "projects", "count", "down",
     "Projects you can see that are at risk, blocked, or active past their planned end date.", "Count of visible projects in those states today.",
     "internal", False),
    ("high-risks", "High & critical risks", "high_risks", "risks", "risk", "count", "down", "Open risks rated high or critical after controls.",
     "Count of open risks with residual level high / very high / critical.", "confidential", False),
    ("po-commitments", "Purchase-order commitments", "po_spend", "procurement-orders", "procurement", "money", "down",
     "Value of purchase orders approved or later in the period.", "Sum of PurchaseOrder.total by creation date.", "internal", False),
]

# dataset, title, dimension, check, model, field, value, severity, critical
RULES = [
    ("platform-transactions", "Transaction kind is sale, refund or stored value", "validity", "allowed", "finance.TransactionBreakdown", "kind",
     "sale,refund,stored_value", "high", True),
    ("platform-transactions", "Every transaction has an occurrence time", "completeness", "not_null", "finance.TransactionBreakdown", "occurred_at", "", "high", True),
    ("platform-transactions", "No transactions dated in the future", "accuracy", "not_future", "finance.TransactionBreakdown", "occurred_at", "", "medium", False),
    ("platform-transactions", "Refreshed on schedule", "timeliness", "freshness", "", "", "", "medium", False),
    ("procurement-orders", "Purchase-order numbers are unique", "uniqueness", "unique", "procurement.PurchaseOrder", "number", "", "medium", False),
]


def install(organization) -> None:
    from apps.access.defaults import expand
    from apps.access.models import Permission, Role, RolePermission
    from apps.workflows.models import ApprovalLevel, ApprovalPolicy

    from . import core
    from . import models as m

    core.settings_for(organization)
    perms = {p.code: p for p in Permission.objects.all()}
    for spec in roles():
        role, _ = Role.objects.update_or_create(organization=organization, key=spec["key"], defaults={
            "name": spec["name"], "description": spec["description"], "priority": spec["priority"], "audience": spec["audience"],
            "requires_mfa": False, "home_widgets": spec.get("widgets", []), "is_system": True, "is_active": True})
        role.grants.all().delete()
        RolePermission.objects.bulk_create([RolePermission(role=role, permission=perms[c], scope=s) for c, s in expand(spec["grants"]) if c in perms])
    for key, pname, submit, levels, hours in POLICIES:
        pol, created = ApprovalPolicy.objects.get_or_create(organization=organization, key=key, defaults={
            "name": pname, "module": "analytics", "approval_type": "general", "description": pname, "submit_permission": submit, "requires_amount": False,
            "currency": organization.base_currency, "amount_unit": "currency"})
        if created:
            for i, (lname, perm) in enumerate(levels, start=1):
                ApprovalLevel.objects.create(policy=pol, sequence=i, name=lname, approver_permission=perm, min_amount=D(0), escalate_after_hours=hours,
                                             enforce_limit=False)
    ds_by = {}
    for code, title, kind, domain, src, grain, perm, refresh, up, tr, fields in DATASETS:
        ds = m.Dataset.objects.filter(organization=organization, code=code).first()
        if ds is None:
            ds = m.Dataset.objects.create(organization=organization, code=code, number=core.num(organization, "bi_dataset"), title=title, kind=kind,
                                          domain=domain, source_module=src, grain=grain, read_permission=perm, refresh_mode=refresh,
                                          refresh_minutes=1440 if refresh == "scheduled" else 0, upstream=up, transformations=tr, fields=fields,
                                          description=f"{title}. The {src} module is the source of truth.", sensitivity="confidential" if src == "finance" else "internal",
                                          retention="Monthly aggregates kept 24 months; no operational rows are copied.")
        ds_by[code] = ds
    for code, title, key, dsc, domain, unit, direction, definition, formula, sens, cert in KPIS:
        if m.KPI.objects.filter(organization=organization, code=code).exists():
            continue
        k = m.KPI.objects.create(organization=organization, code=code, number=core.num(organization, "bi_kpi"), title=title, metric_key=key, dataset=ds_by.get(dsc),
                             domain=domain, unit=unit, currency="INR" if unit == "money" else "", direction=direction, definition=definition, formula=formula,
                             sensitivity=sens, status="certified" if cert else "approved", grain="Day / month",
                             time_basis="point_in_time" if key in ("projects_at_risk", "high_risks") else "event_date")
        m.KPIVersion.objects.create(kpi=k, version=1, snapshot=core.kpi_snapshot(k), change_summary="Starting definition (Click standard)")
    for dsc, title, dim, check, model, field, value, sev, crit in RULES:
        ds = ds_by.get(dsc)
        if ds is None or m.QualityRule.objects.filter(organization=organization, dataset=ds, title=title).exists():
            continue
        m.QualityRule.objects.create(organization=organization, number=core.num(organization, "bi_rule"), dataset=ds, title=title, dimension=dim, check_type=check,
                                     model=model, field=field, value=value, severity=sev, critical=crit)
