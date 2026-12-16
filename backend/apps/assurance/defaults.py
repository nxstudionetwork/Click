"""Audit starting configuration (idempotent, editable afterwards): roles that keep audit independent of the areas it
audits and of management, approval policies (annual plan, plan changes, scope changes, final reports, due-date
extensions), a default methodology and program templates by audit type. Templates hold procedures — never results."""

from decimal import Decimal

D = Decimal


def _actions(module, actions=None):
    from apps.access import registry

    return [c for c, (m, r, a) in registry.PERMISSIONS.items() if m.key == module and (actions is None or a in actions)]


def roles():
    res = lambda scope, *pairs: [(f"assurance.{r}.{a}", scope) for r, acts in pairs for a in acts.split(",")]  # noqa: E731
    return [
        {"key": "audit-head", "name": "Head of Internal Audit", "priority": 26, "audience": "employee", "requires_mfa": False,
         "description": "Owns the audit charter, methodology and annual plan; approves scope changes, extensions and final reports; sees confidential engagements. "
                        "Reports to the audit committee.",
         "grants": [(c, "organization") for c in _actions("assurance")], "widgets": ["approvals", "alerts"]},
        {"key": "audit-manager", "name": "Audit Manager", "priority": 36, "audience": "employee",
         "description": "Plans and staffs engagements, reviews procedures and working papers, issues findings, validates remediation and performs quality "
                        "reviews of engagements they didn't run.",
         "grants": res("organization", ("universe", "view,manage"), ("plan", "view,create,edit"), ("engagement", "view,create,edit,export"),
                       ("fieldwork", "view,manage"), ("workpaper", "view,manage,review"), ("evidence", "view,review"), ("finding", "view,create,edit,approve,export"),
                       ("action", "view,manage,validate"), ("extension", "approve"), ("report", "view,create"), ("auditor", "view,manage"), ("committee", "view"),
                       ("quality", "review"), ("analytics", "view,export"), ("settings", "view")), "widgets": ["approvals", "my_work"]},
        {"key": "internal-auditor", "name": "Internal Auditor", "priority": 58, "audience": "employee",
         "description": "Performs procedures, requests and reviews evidence, prepares working papers and raises findings. A reviewer signs off their work; "
                        "they never audit an area they own or recently ran.",
         "grants": res("organization", ("universe", "view"), ("plan", "view"), ("engagement", "view"), ("fieldwork", "view,manage"), ("workpaper", "view,manage"),
                       ("evidence", "view,review"), ("finding", "view,create,edit"), ("action", "view,validate"), ("report", "view,create"), ("auditor", "view"),
                       ("analytics", "view")), "widgets": ["my_work"]},
        {"key": "external-auditor", "name": "External Auditor (engagement only)", "priority": 90, "audience": "employee",
         "description": "Sees only engagements they're assigned to, and only evidence, findings and final reports shared with them. Never working papers, "
                        "interviews or internal notes.",
         "grants": res("own", ("engagement", "view"), ("evidence", "view"), ("finding", "view"), ("report", "view")), "widgets": []},
        {"key": "audit-committee-member", "name": "Audit Committee Member", "priority": 24, "audience": "employee",
         "description": "Approves the annual audit plan; sees final reports, major findings, overdue remediation, disagreements and coverage.",
         "grants": res("organization", ("committee", "view,manage,approve"), ("plan", "view"), ("report", "view"), ("finding", "view"), ("engagement", "view"),
                       ("universe", "view"), ("analytics", "view")), "widgets": ["approvals"]},
    ]


# key, name, submit permission, [(level name, approver permission)], escalate after (hours)
POLICIES = [
    ("assurance.plan", "Annual audit plan", "assurance.plan.edit", [("Head of audit", "assurance.plan.approve"), ("Audit committee", "assurance.committee.approve")], 120),
    ("assurance.plan_change", "Audit plan change", "assurance.plan.edit", [("Head of audit", "assurance.plan.approve")], 72),
    ("assurance.scope_change", "Engagement scope change", "assurance.fieldwork.manage", [("Head of audit", "assurance.engagement.approve")], 48),
    ("assurance.report", "Final audit report", "assurance.report.create", [("Head of audit", "assurance.report.approve")], 72),
    ("assurance.extension", "Audit finding due-date extension", "workflows.request.create", [("Audit", "assurance.extension.approve")], 72),
]

METHODOLOGY = ("IA", "Click internal audit methodology", ["Planning", "Risk assessment", "Scoping", "Program", "Fieldwork", "Testing", "Findings", "Reporting",
                                                         "Follow-up"], "Click's internal audit charter. Risk-based planning; independent review of all fieldwork.")

TEMPLATES = [
    ("financial", "Financial controls audit", "Assess the design and operating effectiveness of key financial controls.", [
        ("Walk through the procure-to-pay process", "walkthrough"), ("Re-perform a sample of bank reconciliations", "reperformance"),
        ("Inspect journal entries above the approval threshold for approval", "sampling"), ("Analyse duplicate vendor payments", "data_analysis"),
        ("Test segregation of duties in payment approval", "control_test")]),
    ("operational", "Operational audit", "Assess whether the process achieves its objectives efficiently and within policy.", [
        ("Map the process and its controls", "walkthrough"), ("Observe the process in operation", "observation"), ("Inspect SLA and exception reports", "inspection"),
        ("Analyse operational KPIs for trends", "analytical")]),
    ("it", "IT general controls audit", "Assess access, change, backup and operations controls over in-scope systems.", [
        ("Test user access reviews", "control_test"), ("Inspect privileged access assignments", "inspection"), ("Sample production changes for approval and testing", "sampling"),
        ("Inspect backup configuration and restore tests", "config_review"), ("Review logging and monitoring configuration", "config_review")]),
    ("security", "Cybersecurity audit", "Assess identity, MFA, vulnerability management, incident response and recovery.", [
        ("Inspect MFA enforcement on in-scope systems", "config_review"), ("Test vulnerability remediation against SLA", "sampling"),
        ("Walk through the incident response process", "walkthrough"), ("Inspect third-party security assessments", "inspection")]),
    ("compliance", "Compliance audit", "Assess whether controls meet the requirements in scope and evidence supports it.", [
        ("Trace requirements to controls", "analytical"), ("Test key controls independently", "control_test"), ("Inspect compliance evidence for sufficiency", "inspection")]),
    ("supplier", "Supplier audit", "Assess a supplier against its contract, quality, delivery, security and compliance obligations.", [
        ("Inspect contract obligations and audit rights", "inspection"), ("Sample deliveries for quality and timeliness", "sampling"),
        ("Interview the supplier's account owner", "inquiry"), ("Inspect security and compliance certificates", "inspection")]),
    ("partner", "Partner audit", "Assess a partner against SLA, safety, service quality and contract obligations.", [
        ("Inspect SLA reports", "inspection"), ("Sample orders for service quality and complaints", "sampling"), ("Observe operations on site", "observation")]),
    ("branch", "Branch / location audit", "Assess cash, inventory, safety, security and SOP adherence at a location.", [
        ("Count cash and reconcile", "reperformance"), ("Count a sample of inventory", "sampling"), ("Inspect safety and security checklists", "inspection"),
        ("Observe SOP adherence", "observation")]),
    ("project", "Project audit", "Assess governance, budget reference, procurement, risks, change control and delivery.", [
        ("Inspect the project charter and governance minutes", "inspection"), ("Trace change requests to approvals", "sampling"),
        ("Compare budget reference to actuals reported by Finance", "analytical")]),
    ("process", "Process audit", "Assess a business process end to end.", [
        ("Walk through the process", "walkthrough"), ("Test key process controls", "control_test"), ("Analyse exceptions", "data_analysis")]),
]


def install(organization) -> None:
    from apps.access.defaults import expand
    from apps.access.models import Permission, Role, RolePermission
    from apps.workflows.models import ApprovalLevel, ApprovalPolicy

    from . import core
    from . import models as m

    core.policy(organization)
    code, name, phases, standards = METHODOLOGY
    m.Methodology.objects.get_or_create(organization=organization, code=code, version=1, defaults={"name": name, "phases": phases, "standards": standards,
                                                                                                   "status": "approved"})
    for typ, tname, objective, procs in TEMPLATES:
        m.AuditTemplate.objects.get_or_create(organization=organization, audit_type=typ, name=tname, defaults={
            "objective": objective, "procedures": [{"title": t, "type": k, "objective": "", "evidence": ""} for t, k in procs]})
    perms = {p.code: p for p in Permission.objects.all()}
    for spec in roles():
        role, _ = Role.objects.update_or_create(organization=organization, key=spec["key"], defaults={
            "name": spec["name"], "description": spec["description"], "priority": spec["priority"], "audience": spec["audience"],
            "requires_mfa": spec.get("requires_mfa", False), "home_widgets": spec.get("widgets", []), "is_system": True, "is_active": True})
        role.grants.all().delete()
        RolePermission.objects.bulk_create([RolePermission(role=role, permission=perms[c], scope=s) for c, s in expand(spec["grants"]) if c in perms])
    for key, pname, submit, levels, hours in POLICIES:
        pol, created = ApprovalPolicy.objects.get_or_create(organization=organization, key=key, defaults={
            "name": pname, "module": "assurance", "approval_type": "general", "description": pname, "submit_permission": submit, "requires_amount": False,
            "currency": organization.base_currency, "amount_unit": "currency"})
        if created:
            for i, (lname, perm) in enumerate(levels, start=1):
                ApprovalLevel.objects.create(policy=pol, sequence=i, name=lname, approver_permission=perm, min_amount=D(0), escalate_after_hours=hours,
                                             enforce_limit=False)
