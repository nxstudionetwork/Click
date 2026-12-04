"""Operations starting configuration (idempotent, editable afterwards)."""

from decimal import Decimal

D = Decimal
SERIES = {"ops_work": "OPS-", "ops_incident": "INC-", "ops_exception": "EXC-", "ops_capa": "OCA-", "ops_plan": "PLAN-", "ops_improvement": "IMP-"}

SLAS = [("critical", "Critical work", "", "critical", 15, 240), ("high", "High priority", "", "high", 60, 480), ("medium", "Standard", "", "medium", 240, 1440),
        ("low", "Low priority", "", "low", None, 4320), ("inspection", "Inspection", "inspection", "", None, 2880)]


def _ck(*rows):
    return [{"key": k, "label": label, "required": req, "evidence": ev, "failure_action": fa} for k, label, req, ev, fa in rows]


CHECKLISTS = [
    ("OPENING", "Branch opening", "opening", _ck(("unlock", "Location unlocked, alarm off", True, "none", ""), ("safety", "Safety walk-through", True, "note", "Raise a safety incident"),
                                                ("equipment", "Equipment & systems online", True, "none", "Raise an equipment exception"),
                                                ("resources", "Required staff / resources present", True, "none", "Raise a missing-resource exception"),
                                                ("inventory", "Stock status verified (Inventory)", False, "none", ""), ("customer_area", "Customer area ready", True, "photo", ""),
                                                ("services", "Services enabled", True, "none", ""))),
    ("CLOSING", "Branch closing", "closing", _ck(("work", "Orders / tasks completed or handed over", True, "note", ""), ("cash", "Cash reconciliation reference (Finance)", True, "note", ""),
                                                ("equipment", "Equipment status", True, "none", ""), ("security", "Security check & lock-up", True, "photo", "Escalate to security"),
                                                ("cleaning", "Cleaning done", False, "none", ""), ("incidents", "Incidents reviewed", True, "none", ""))),
    ("INSPECT", "Site inspection", "inspection", _ck(("fire", "Fire safety equipment in date", True, "photo", "Raise corrective action"), ("exits", "Emergency exits clear", True, "photo", ""),
                                                    ("hygiene", "Hygiene standards met", True, "note", ""), ("signage", "Signage & accessibility", False, "none", ""))),
    ("FIELD", "Field visit", "field_visit", _ck(("arrive", "Arrived on site (location check)", True, "note", ""), ("work", "Work done as instructed", True, "photo", ""),
                                               ("signoff", "Customer / partner sign-off", True, "signature", "Record refusal and escalate"))),
    ("SAFETY", "Field safety", "safety", _ck(("ppe", "Required equipment worn", True, "none", "Stop work"), ("risk", "Site risks identified", True, "note", ""))),
]

KPIS = [("sla", "SLA compliance", "Share of completed work that met its SLA", "sla_compliance_pct", 95, 85, True),
        ("ftr", "First-time-right", "Quality checks passed first time", "first_time_right_pct", 92, 80, True),
        ("completion", "Completion rate", "Completed ÷ closed work", "completion_rate_pct", 95, 85, True),
        ("capa_overdue", "Overdue corrective actions", "Open actions past their due date", "overdue_capa", 0, 5, False),
        ("cycle", "Average completion time (h)", "Start to completion", "avg_completion_hours", 8, 24, False)]


def _actions(module, actions=None):
    from apps.access import registry

    return [c for c, (m, r, a) in registry.PERMISSIONS.items() if m.key == module and (actions is None or a in actions)]


def roles():
    allp = [(c, "organization") for c in _actions("operations")]
    view = lambda scope: [(c, scope) for c in _actions("operations", {"view"})]  # noqa: E731
    res = lambda scope, *pairs: [(f"operations.{r}.{a}", scope) for r, acts in pairs for a in acts.split(",")]  # noqa: E731
    return [
        {"key": "ops-director", "name": "Operations Director", "priority": 38, "audience": "employee",
         "description": "Owns execution and control: approves processes, plans, critical exceptions; reviews critical incidents.", "grants": allp,
         "widgets": ["approvals", "alerts"]},
        {"key": "ops-manager", "name": "Operations Manager (city / branch)", "priority": 50, "audience": "employee",
         "description": "Runs operations in their branch: work, assignment, capacity, incidents, exceptions, inspections.",
         "grants": view("branch") + res("branch", ("task", "create,edit,assign,export"), ("incident", "create,edit,manage"), ("exception", "manage"),
                                        ("quality", "manage"), ("capacity", "manage"), ("field", "manage"), ("plan", "manage"), ("improvement", "manage")),
         "widgets": ["my_work", "alerts"]},
        {"key": "ops-coordinator", "name": "Operations Coordinator / Dispatcher", "priority": 58, "audience": "employee",
         "description": "Creates and assigns work, watches the queue and SLAs, logs incidents.",
         "grants": res("branch", ("overview", "view"), ("task", "view,create,edit,assign"), ("incident", "view,create"), ("exception", "view"), ("capacity", "view"),
                       ("field", "view")), "widgets": ["my_work"]},
        {"key": "field-operator", "name": "Field Operator", "priority": 70, "audience": "employee",
         "description": "Sees and executes own assignments: checklists, evidence, completion, incident reporting.",
         "grants": res("own", ("task", "view,edit"), ("field", "view"), ("incident", "create")), "widgets": ["my_work"]},
        {"key": "quality-manager", "name": "Quality Manager", "priority": 52, "audience": "employee",
         "description": "Inspections, audits, corrective actions (verifies others' actions), processes and SOP authoring.",
         "grants": view("organization") + res("organization", ("quality", "manage"), ("process", "manage"), ("incident", "manage")), "widgets": ["alerts"]},
        {"key": "ops-analyst", "name": "Operations Analyst", "priority": 60, "audience": "employee", "description": "Analytics, KPIs and bottlenecks (read-only).",
         "grants": view("organization") + res("organization", ("analytics", "export")), "widgets": []},
    ]


POLICIES = [
    {"key": "operations.process", "name": "Process / SOP version", "description": "A new process or SOP version takes effect only after someone else approves it.",
     "submit_permission": "operations.process.manage", "levels": [("Operations approval", "operations.settings.configure", 48)]},
    {"key": "operations.exception", "name": "Critical / high exception", "description": "Resolution of a critical or high exception is approved by someone else.",
     "submit_permission": "operations.exception.manage", "levels": [("Operations approval", "operations.plan.manage", 24)]},
    {"key": "operations.plan", "name": "Operating plan / improvement", "description": "Launch, event, emergency and other plans, and improvements, before execution.",
     "submit_permission": "operations.plan.manage", "levels": [("Operations approval", "operations.settings.configure", 48)]},
]


def install(organization) -> None:
    from apps.access.defaults import expand
    from apps.access.models import Permission, Role, RolePermission
    from apps.workflows.models import ApprovalLevel, ApprovalPolicy

    from . import models as m

    m.OpsPolicy.objects.get_or_create(organization=organization, defaults={"escalation_levels": [{"after_minutes_overdue": 0, "notify": "owner"},
                                                                                                {"after_minutes_overdue": 60, "notify": "manager"},
                                                                                                {"after_minutes_overdue": 240, "notify": "director"}]})
    for key, name, wt, pr, resp, comp in SLAS:
        m.SlaRule.objects.get_or_create(organization=organization, key=key, defaults={"name": name, "work_type": wt, "priority": pr, "response_minutes": resp,
                                                                                     "completion_minutes": comp})
    for code, name, kind, items in CHECKLISTS:
        m.ChecklistTemplate.objects.get_or_create(organization=organization, code=code, defaults={"name": name, "kind": kind, "items": items})
    for key, name, definition, formula, target, threshold, hib in KPIS:
        m.Kpi.objects.get_or_create(organization=organization, key=key, defaults={"name": name, "definition": definition, "formula": formula, "target": D(target),
                                                                                 "threshold": D(threshold), "higher_is_better": hib})
    if not m.Process.objects.filter(organization=organization, code="SERVICE-BOOKING").exists():
        m.Process.objects.create(organization=organization, code="SERVICE-BOOKING", name="Customer service booking", purpose="Deliver a booked service end to end",
                                 trigger="Booking confirmed (Sales / Services)", status="approved", maturity="standardized",
                                 steps=[{"key": k, "name": n, "required": True, "sla_minutes": s} for k, n, s in (
                                     ("validate", "Validation", 30), ("assign", "Assignment", 60), ("execute", "Execution", 240), ("verify", "Verification", 60),
                                     ("complete", "Completion", 30), ("feedback", "Feedback", 1440))],
                                 kpis=["sla_compliance_pct", "first_time_right_pct"])
    perms = {p.code: p for p in Permission.objects.all()}
    for spec in roles():
        role, _ = Role.objects.update_or_create(organization=organization, key=spec["key"], defaults={
            "name": spec["name"], "description": spec["description"], "priority": spec["priority"], "audience": spec["audience"],
            "home_widgets": spec.get("widgets", []), "is_system": True, "is_active": True})
        role.grants.all().delete()
        RolePermission.objects.bulk_create([RolePermission(role=role, permission=perms[c], scope=s) for c, s in expand(spec["grants"]) if c in perms])
    for spec in POLICIES:
        pol, created = ApprovalPolicy.objects.get_or_create(organization=organization, key=spec["key"], defaults={
            "name": spec["name"], "module": "operations", "approval_type": "general", "description": spec["description"],
            "submit_permission": spec["submit_permission"], "requires_amount": False, "currency": organization.base_currency, "amount_unit": "count"})
        if created:
            for i, (name, perm, hours) in enumerate(spec["levels"], start=1):
                ApprovalLevel.objects.create(policy=pol, sequence=i, name=name, approver_permission=perm, min_amount=D(0), escalate_after_hours=hours, enforce_limit=False)
