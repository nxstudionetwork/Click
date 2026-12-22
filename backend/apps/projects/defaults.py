"""Projects starting configuration (idempotent, editable afterwards): roles, approval policies, scoring and templates."""

from decimal import Decimal

D = Decimal


def _actions(module, actions=None):
    from apps.access import registry

    return [c for c, (m, r, a) in registry.PERMISSIONS.items() if m.key == module and (actions is None or a in actions)]


def roles():
    allp = [(c, "organization") for c in _actions("projects")]
    res = lambda scope, *pairs: [(f"projects.{r}.{a}", scope) for r, acts in pairs for a in acts.split(",")]  # noqa: E731
    return [
        {"key": "pmo-director", "name": "Portfolio / PMO Director", "priority": 36, "audience": "employee",
         "description": "Owns the portfolio: prioritization, approvals, gates, capacity, templates and settings across the organization.", "grants": allp,
         "widgets": ["approvals", "alerts"]},
        {"key": "project-manager", "name": "Project Manager", "priority": 52, "audience": "employee",
         "description": "Runs projects in their area: plan, team, RAID, change requests, status reports, gates and closure. Budgets visible, not approvable.",
         "grants": res("department", ("project", "view,create,edit,export"), ("task", "view,create,edit,assign"), ("raid", "view,manage"),
                       ("change", "view,create"), ("resource", "view,request"), ("budget", "view"), ("timesheet", "submit,approve"), ("analytics", "view"),
                       ("settings", "view")) + res("organization", ("portfolio", "view")), "widgets": ["my_work", "approvals"]},
        {"key": "project-contributor", "name": "Project Contributor", "priority": 72, "audience": "employee",
         "description": "Works on assigned tasks in projects they're a member of: updates, deliverables, time.",
         "grants": res("own", ("task", "view,edit"), ("timesheet", "submit")), "widgets": ["my_work"]},
        {"key": "project-external", "name": "External Project Collaborator", "priority": 85, "audience": "partner",
         "description": "Partner, vendor or consultant: sees only the tasks and deliverables shared with them on projects they're a member of.",
         "grants": res("own", ("task", "view,edit"), ("timesheet", "submit")), "widgets": ["my_work"]},
        {"key": "project-finance", "name": "Project Finance Controller", "priority": 54, "audience": "employee",
         "description": "Budget and actuals across projects; Finance approval level for large proposals and budget changes.",
         "grants": res("organization", ("project", "view,export"), ("budget", "view,manage"), ("change", "view,approve"), ("analytics", "view,export"),
                       ("portfolio", "view")), "widgets": ["approvals"]},
        {"key": "portfolio-analyst", "name": "Portfolio Analyst", "priority": 62, "audience": "employee", "description": "Portfolio health and analytics (read-only).",
         "grants": res("organization", ("project", "view,export"), ("portfolio", "view"), ("analytics", "view,export"), ("raid", "view"), ("task", "view")),
         "widgets": []},
    ]


POLICIES = [
    {"key": "projects.proposal", "name": "Project proposal", "requires_amount": True, "finance_level": True,
     "description": "Business approval; Finance joins at or above the review threshold; the PMO confirms portfolio fit.",
     "submit_permission": "projects.project.create",
     "levels": [("Business approval", "projects.project.approve", 0, 48), ("Finance review", "projects.budget.manage", 500000, 48),
                ("Portfolio (PMO)", "projects.portfolio.manage", 0, 72)]},
    {"key": "projects.proposal_nobudget", "name": "Project proposal (no budget)", "requires_amount": False,
     "description": "Proposals without a financial model: business approval and portfolio fit.", "submit_permission": "projects.project.create",
     "levels": [("Business approval", "projects.project.approve", 0, 48), ("Portfolio (PMO)", "projects.portfolio.manage", 0, 72)]},
    {"key": "projects.change", "name": "Project change request", "requires_amount": True,
     "description": "Scope, schedule or budget change. Approved changes update the baseline as a new version.",
     "submit_permission": "projects.change.create", "levels": [("Change approval", "projects.change.approve", 0, 48)]},
    {"key": "projects.gate", "name": "Stage gate", "requires_amount": False, "description": "Each gate passes only with every required item done and evidenced.",
     "submit_permission": "projects.project.edit", "levels": [("Gate approval", "projects.project.approve", 0, 72)]},
    {"key": "projects.closure", "name": "Project closure / cancellation", "requires_amount": False,
     "description": "Closure after the checklist is complete, or cancellation with a reason.",
     "submit_permission": "projects.project.edit", "levels": [("Sponsor / PMO approval", "projects.project.approve", 0, 72)]},
]


def _ph(name, *tasks):
    return {"name": name, "tasks": [{"title": t[0], "kind": t[1], "offset_days": t[2], "duration_days": t[3], **({"module": t[4]} if len(t) > 4 else {})} for t in tasks]}


TEMPLATES = [
    ("BRANCH-LAUNCH", "Branch / location launch", "launch", "Open a new branch: site, people, systems, stock, launch marketing, operational handover.",
     [_ph("Plan", ("Site selection approved", "decision", 0, 5, "locations"), ("Launch plan & budget", "deliverable", 0, 10)),
      _ph("Prepare", ("Lease / agreements signed", "approval", 10, 15, "legal"), ("Hiring & training", "task", 10, 30, "people"),
          ("Equipment & IT setup", "task", 20, 15, "procurement"), ("Opening stock", "task", 30, 7, "inventory")),
      _ph("Launch", ("Launch campaign", "task", 35, 10, "marketing"), ("Opening checklist passed", "milestone", 45, 0, "operations")),
      _ph("Handover", ("Operational handover", "deliverable", 46, 5, "operations"), ("Lessons learned", "task", 50, 3))],
     [{"title": "Site readiness slips", "category": "schedule", "probability": 3, "impact": 4}, {"title": "Hiring gap at opening", "category": "resource", "probability": 3, "impact": 3}]),
    ("SOFTWARE", "Software delivery", "software", "Requirements, build, test, release and handover to support.",
     [_ph("Discover", ("Requirements signed off", "deliverable", 0, 10), ("Architecture decision", "decision", 5, 5)),
      _ph("Build", ("Sprint 1", "task", 10, 10), ("Sprint 2", "task", 20, 10), ("Security review", "review", 28, 4, "risk")),
      _ph("Release", ("UAT accepted", "deliverable", 30, 7), ("Go-live", "milestone", 38, 0)),
      _ph("Handover", ("Support handover", "deliverable", 38, 5), ("Lessons learned", "task", 42, 2))],
     [{"title": "Scope creep", "category": "scope", "probability": 4, "impact": 3}, {"title": "Key engineer unavailable", "category": "resource", "probability": 2, "impact": 4}]),
    ("PARTNER-ONBOARD", "Partner onboarding program", "partner", "Bring a partner group live: agreements, verification, setup, training, go-live.",
     [_ph("Agree", ("Commercial terms approved", "approval", 0, 7, "sales"), ("Agreement signed", "deliverable", 7, 7, "legal")),
      _ph("Set up", ("Verification complete", "task", 14, 7, "relationships"), ("Catalogue / services set up", "task", 14, 10), ("Training", "task", 21, 5)),
      _ph("Go live", ("Go-live", "milestone", 28, 0), ("30-day review", "review", 58, 2))], []),
    ("PROCESS-IMPROVE", "Process improvement", "process_improvement", "Measure, analyse, improve, control — with a benefits owner.",
     [_ph("Measure", ("Baseline measured", "deliverable", 0, 10, "operations")), _ph("Improve", ("Pilot", "task", 10, 15), ("SOP updated", "deliverable", 25, 5, "operations")),
      _ph("Control", ("Benefits review", "review", 60, 2))], []),
    ("COMPLIANCE", "Compliance / regulatory project", "compliance", "Gap assessment, remediation, evidence and sign-off.",
     [_ph("Assess", ("Gap assessment", "deliverable", 0, 10, "risk")), _ph("Remediate", ("Controls implemented", "task", 10, 30, "risk"), ("Evidence collected", "deliverable", 35, 10)),
      _ph("Sign-off", ("Compliance sign-off", "approval", 45, 5))], [{"title": "Regulatory deadline missed", "category": "compliance", "probability": 2, "impact": 5}]),
]


def install(organization) -> None:
    from apps.access.defaults import expand
    from apps.access.models import Permission, Role, RolePermission
    from apps.workflows.models import ApprovalLevel, ApprovalPolicy

    from . import models as m
    from . import plan

    plan.policy(organization)
    for code, name, ptype, desc, phases, risks in TEMPLATES:
        m.ProjectTemplate.objects.get_or_create(organization=organization, code=code, defaults={"name": name, "project_type": ptype, "description": desc,
                                                                                              "phases": phases, "risks": risks})
    perms = {p.code: p for p in Permission.objects.all()}
    for spec in roles():
        role, _ = Role.objects.update_or_create(organization=organization, key=spec["key"], defaults={
            "name": spec["name"], "description": spec["description"], "priority": spec["priority"], "audience": spec["audience"],
            "home_widgets": spec.get("widgets", []), "is_system": True, "is_active": True})
        role.grants.all().delete()
        RolePermission.objects.bulk_create([RolePermission(role=role, permission=perms[c], scope=s) for c, s in expand(spec["grants"]) if c in perms])
    for spec in POLICIES:
        pol, created = ApprovalPolicy.objects.get_or_create(organization=organization, key=spec["key"], defaults={
            "name": spec["name"], "module": "projects", "approval_type": "general", "description": spec["description"],
            "submit_permission": spec["submit_permission"], "requires_amount": spec["requires_amount"], "currency": organization.base_currency,
            "amount_unit": "currency" if spec["requires_amount"] else "count"})
        if created:
            for i, (name, perm, mn, hours) in enumerate(spec["levels"], start=1):
                ApprovalLevel.objects.create(policy=pol, sequence=i, name=name, approver_permission=perm, min_amount=D(mn), escalate_after_hours=hours, enforce_limit=False)
