"""AI & Automation starting configuration (idempotent, editable afterwards): roles that separate building automations from
approving them and from governing AI, the service role scheduled automations run as (read-only on the trigger sources),
approval policies, the built-in provider / model / capabilities, and a library of automation templates. Nothing here is
active: templates become drafts that still need review, approval and activation."""

from decimal import Decimal

D = Decimal


def _actions(module, actions=None):
    from apps.access import registry

    return [c for c, (m, r, a) in registry.PERMISSIONS.items() if m.key == module and (actions is None or a in actions)]


def roles():
    res = lambda scope, *pairs: [(f"ai.{r}.{a}", scope) for r, acts in pairs for a in acts.split(",")]  # noqa: E731
    return [
        {"key": "ai-admin", "name": "AI & Automation Administrator", "priority": 27, "audience": "employee",
         "description": "Runs the AI and automation platform: settings, providers and models, agents, emergency stop, usage and cost. Approves "
                        "automations and agents. Holding this role does not show any business data — every answer still uses the asker's access.",
         "grants": [(c, "organization") for c in _actions("ai")], "widgets": ["approvals", "alerts"]},
        {"key": "automation-builder", "name": "Automation Builder", "priority": 52, "audience": "employee",
         "description": "Designs automations from the action catalog, runs dry runs and submits them for approval; handles exceptions on their own "
                        "automations. Cannot approve or activate medium / high-risk automations they built.",
         "grants": res("organization", ("assistant", "view"), ("automation", "view,create,edit"), ("run", "view,manage"), ("recommendation", "view"),
                       ("agent", "view,use"), ("usage", "view")), "widgets": ["my_work"]},
        {"key": "ai-governance", "name": "AI Governance & Risk", "priority": 40, "audience": "employee",
         "description": "Approves models, capabilities and agents; reviews evaluations, AI incidents, blocked requests and the AI audit trail; can stop "
                        "AI in an emergency.",
         "grants": res("organization", ("assistant", "view"), ("governance", "view,manage"), ("model", "view,manage"), ("agent", "view,approve"),
                       ("automation", "view,approve"), ("run", "view"), ("recommendation", "view"), ("emergency", "view,manage"), ("usage", "view"),
                       ("settings", "view")), "widgets": ["approvals", "alerts"]},
        {"key": "automation-service", "name": "Automation service (scheduled automations)", "priority": 96, "audience": "service",
         "description": "Identity of scheduled and event automations. Reads the trigger sources only; every action goes through the normal services "
                        "(notifications, tasks, approval requests) and is logged as this service.",
         "grants": [("ai.automation.view", "organization"), ("legal.contract.view", "organization"), ("projects.project.view", "organization"),
                    ("analytics.insight.view", "organization"), ("analytics.kpi.view", "organization"), ("assurance.action.view", "organization"),
                    ("workflows.request.view", "organization"), ("inventory.stock.view", "organization"), ("crm.customer.view", "organization"),
                    ("documents.document.view", "organization")],
         "widgets": []},
        {"key": "ai-agent-reader", "name": "AI agent · business reader", "priority": 97, "audience": "service",
         "description": "Role for read-only AI agents. An agent invoked by a person can use only the permissions held by both this role and "
                        "that person, so this sets the agent's ceiling — never more than its user.",
         "grants": [("ai.assistant.view", "organization"), ("analytics.kpi.view", "organization"), ("analytics.business.view", "organization"),
                    ("workflows.request.view", "organization"), ("projects.project.view", "organization"), ("legal.contract.view", "organization")],
         "widgets": []},
    ]


POLICIES = [
    ("ai.automation", "Automation activation", "ai.automation.create", [("Automation approver", "ai.automation.approve")], 48),
    ("ai.agent", "AI agent deployment", "ai.agent.manage", [("AI governance", "ai.agent.approve")], 72),
    ("ai.recommendation", "AI recommendation", "ai.recommendation.view", [("Recommendation approver", "ai.recommendation.manage")], 48),
    ("ai.automation_action", "Action requested by an automation", "ai.automation.view", [("Automation approver", "ai.automation.approve")], 24),
]

# key, name, description, risk, human review
CAPABILITIES = [
    ("assistant", "Business assistant", "Answers questions from Business OS records the asker can see.", "low", False),
    ("analysis", "AI analyst", "Explains movements in governed KPIs: what, when, by how much, with sources and limits.", "low", False),
    ("summarization", "Summaries", "Summarises records, runs and documents — facts from the record only.", "low", False),
    ("recommendation", "Recommendations", "Proposes next steps. Proposals become tasks or approval requests, never actions.", "medium", True),
    ("automation_builder", "Automation builder", "Drafts an automation from a description, for review.", "medium", True),
    ("agent", "Agents", "Multi-step assistance with the agent's role intersected with the person's.", "medium", True),
]

# name, category, description, risk, trigger, conditions, actions
TEMPLATES = [
    ("Contract renewal reminder", "legal", "90 days before a contract ends: a renewal task for the contract owner and a reminder.", "low",
     {"type": "event", "source": "legal.contract.expiring", "params": {"days": 90}}, {"all": [{"field": "days_left", "op": "lte", "value": 90}]},
     [{"type": "create_task", "params": {"assign_to": "owner", "title": "Prepare renewal: {record}", "due_days": 14}},
      {"type": "notify", "params": {"to": "owner", "title": "Contract ending in {days_left} days", "body": "{record}"}}]),
    ("Low stock reorder request", "inventory", "When available stock falls to the reorder point: a reorder recommendation and a purchase approval request "
     "(nothing is bought without approval).", "medium",
     {"type": "event", "source": "inventory.stock.low"}, {},
     [{"type": "recommend", "params": {"title": "Reorder {record}", "module": "inventory"}},
      {"type": "request_approval", "params": {"title": "Purchase request: {record}"}}]),
    ("Late project escalation", "projects", "Late, at-risk or blocked projects: notify the project manager and open a recovery task.", "low",
     {"type": "event", "source": "projects.project.late"}, {"any": [{"field": "days_late", "op": "gt", "value": 0}, {"field": "status", "op": "in", "value": "at_risk,blocked"}]},
     [{"type": "notify", "params": {"to": "owner", "title": "Project needs attention: {record}", "priority": "important"}},
      {"type": "create_task", "params": {"assign_to": "owner", "title": "Recovery plan: {record}", "due_days": 3}}]),
    ("Approval waiting reminder", "workflows", "Approvals pending more than 48 hours: remind the requester (approvers are reminded by the engine).", "low",
     {"type": "event", "source": "workflows.approval.waiting", "params": {"hours": 48}}, {},
     [{"type": "notify", "params": {"to": "owner", "title": "Still waiting for approval: {record}"}}]),
    ("Insight triage", "analytics", "New analytics insights: a review task for the insight owner.", "low",
     {"type": "event", "source": "analytics.insight.new"}, {"any": [{"field": "severity", "op": "in", "value": "high,critical"}]},
     [{"type": "create_task", "params": {"assign_to": "owner", "title": "Review insight {record}", "due_days": 2}}]),
    ("Overdue audit action follow-up", "assurance", "Overdue corrective actions: notify the owner and raise an analytics insight.", "low",
     {"type": "event", "source": "assurance.action.overdue"}, {},
     [{"type": "notify", "params": {"to": "owner", "title": "Corrective action overdue: {record}", "priority": "important"}},
      {"type": "create_insight", "params": {"title": "Overdue audit action {record}", "category": "risk", "severity": "medium", "module": "assurance"}}]),
    ("Customer at risk outreach", "crm", "Customers in the at-risk band: an outreach recommendation for the CX team.", "low",
     {"type": "event", "source": "crm.customer.at_risk"}, {},
     [{"type": "recommend", "params": {"title": "Reach out: {record}", "module": "crm"}}]),
    ("Daily operations digest", "operations", "Every morning: an AI summary logged for the automation owner.", "low",
     {"type": "schedule", "params": {"every": "daily"}}, {}, [{"type": "ai_summary"}, {"type": "notify", "params": {"to": "automation_owner",
                                                                                                                  "title": "Daily digest ready"}}]),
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
            "name": pname, "module": "ai", "approval_type": "general", "description": pname, "submit_permission": submit, "requires_amount": False,
            "currency": organization.base_currency, "amount_unit": "currency"})
        if created:
            for i, (lname, perm) in enumerate(levels, start=1):
                ApprovalLevel.objects.create(policy=pol, sequence=i, name=lname, approver_permission=perm, min_amount=D(0), escalate_after_hours=hours,
                                             enforce_limit=False)
    prov, _ = m.AIProvider.objects.get_or_create(organization=organization, name="Click built-in", defaults={
        "kind": "builtin", "data_location": "Click servers (India)", "retains_data": False,
        "notes": "Deterministic, permission-checked tools over Business OS records. No data leaves Click."})
    model = m.AIModel.objects.filter(organization=organization, key="click-business-ai").first()
    if model is None:
        from django.utils import timezone

        model = m.AIModel.objects.create(organization=organization, number=core.num(organization, "ai_model"), provider=prov, key="click-business-ai",
                                         name="Click Business AI", version="1", max_risk="medium", cost_per_1k=D("0.0000"), context_window=8000, status="active",
                                         approved_at=timezone.now(), evaluation_summary="Built-in tools; answers only from records the asker can see.")
    for key, name, desc, risk, review in CAPABILITIES:
        m.AICapability.objects.get_or_create(organization=organization, key=key, defaults={"name": name, "description": desc, "risk": risk, "model": model,
                                                                                            "human_review": review})
    for name, cat, desc, risk, trig, cond, acts in TEMPLATES:
        if not m.AutomationTemplate.objects.filter(organization=organization, name=name).exists():
            m.AutomationTemplate.objects.create(organization=organization, number=core.num(organization, "auto_tpl"), name=name, category=cat, description=desc,
                                                risk=risk, trigger=trig, conditions=cond, actions=acts)
