"""AI & Automation registers (see apps.access.registers): automations, templates, runs, exceptions, agents, recommendations,
providers, models, capabilities, evaluations, incidents, AI requests (the usage / audit trail) and emergency stops.
Approved automation definitions are never edited in place — a change makes a new version that needs approval again."""

from __future__ import annotations

from django.db.models import Q

from apps.access.registers import F, Kind, Registry
from apps.core.api.exceptions import DomainError

from . import core
from .models import (LIFECYCLE, RISK, AIAgent, AICapability, AIEvaluation, AIEvent, AIIncident, AIModel, AIProvider, AIRecommendation, AIRequest, Automation,
                     AutomationException, AutomationRun, AutomationTemplate, EmergencyStop)


def _n(u):
    return (u.full_name or u.email) if u else None


def ch(model, name):
    return model._meta.get_field(name).choices


def _ev(obj, kind, from_, to, actor, reason):
    AIEvent.objects.create(organization_id=obj.organization_id, record_type=type(obj).__name__.lower(), record_id=str(obj.pk), kind=kind,
                           from_status=from_ or "", to_status=to or "", reason=(reason or "")[:500], actor=actor if getattr(actor, "pk", None) else None)


USERF = lambda name, label, **kw: F(name, label, "user", **kw)  # noqa: E731
NAMED = lambda x: f"{x.number} · {x.name}"  # noqa: E731
CATEGORIES = [(c, c.title()) for c in ("operations", "legal", "inventory", "projects", "workflows", "analytics", "assurance", "crm", "finance", "people",
                                        "support")]
SOURCE_OPTS = [(s.key, s.label) for s in core.SOURCES.values()]
DEF_HINT = "Trigger: {type: event|schedule|manual, source, params}. Conditions: {all|any: [...], not: {...}} with {field, op, value}. Actions: catalog only."


def _auto_defaults(ctx, request, data):
    return {"owner": request.user}


def _auto_created(ctx, request, a, data):
    core.validate_definition(a, ctx)
    a.save()
    core.AutomationVersion.objects.create(automation=a, version=1, snapshot=core.snapshot(a), change_summary="Created", author=request.user)


def _auto_edited(ctx, request, a, data, changed):
    if any(f in changed for f in ("trigger", "actions", "conditions")):
        core.validate_definition(a, ctx)
    core.auto_edited(ctx, request, a, data, changed)


def _auto_detail(ctx, a):
    return {"versions": [{"version": v.version, "summary": v.change_summary, "author": _n(v.author), "approvedBy": _n(v.approved_by),
                          "activatedAt": v.activated_at.isoformat() if v.activated_at else None, "at": v.created_at.isoformat()} for v in a.versions.all()[:20]],
            "runs": [{"id": str(r.pk), "number": r.number, "status": r.get_status_display(), "record": r.record_label, "dry": r.dry_run,
                      "at": r.created_at.isoformat()} for r in a.runs.all()[:10]],
            "exceptions": a.exceptions.filter(status__in=["open", "escalated"]).count(),
            "trigger_label": (core.SOURCES.get((a.trigger or {}).get("source")).label if (a.trigger or {}).get("source") in core.SOURCES
                              else (a.trigger or {}).get("type", "")),
            "actions_explained": [core.ACTIONS[x["type"]].label for x in a.actions or [] if x.get("type") in core.ACTIONS],
            "approval": str(a.approval_id) if a.approval_id else None}


AUTOMATIONS = Kind(
    "automations", "Automations", Automation, "ai.automation.view", "ai.automation.edit", series="auto", title_field="name", create_perm="ai.automation.create",
    desc="Trigger → conditions → actions from a fixed catalog. Medium and high-risk automations need an approved version before activation; every "
         "run is logged; failures raise an owned exception; any automation can be emergency-stopped.",
    fields=[F("name", "Name", required=True, half=False), F("purpose", "Business purpose", "textarea", required=True, half=False),
            F("category", "Category", "select", options=CATEGORIES), F("risk", "Risk", "select", options=RISK,
                                                                       hint="Raised automatically to the riskiest action's level."),
            F("trigger", "Trigger", "json", required=True, half=False, hint=DEF_HINT), F("conditions", "Conditions", "json", half=False),
            F("actions", "Actions", "json", required=True, half=False), F("max_runs_per_hour", "Max runs / hour", "int"),
            F("max_records_per_run", "Max records / run", "int"), F("cooldown_hours", "Duplicate cooldown (hours)", "int"),
            F("retry_limit", "Retry limit", "int"), F("timeout_seconds", "Timeout (seconds)", "int"),
            F("failure_policy", "On failure", "select", options=Automation.FAILURE), F("sla_hours", "Exception SLA (hours)", "int"),
            F("review_on", "Review on", "date"), USERF("owner_id", "Owner"), F("change_summary", "Change summary", create=False, half=False)],
    columns=[("category", "Category", lambda x: x.category), ("risk", "Risk", lambda x: x.get_risk_display()), ("v", "Version", lambda x: x.version),
             ("trigger", "Trigger", lambda x: (x.trigger or {}).get("source") or (x.trigger or {}).get("type")),
             ("owner", "Owner", lambda x: _n(x.owner)), ("last", "Last run", lambda x: x.last_run_at.isoformat() if x.last_run_at else None),
             ("stopped", "Stopped", lambda x: x.stopped)],
    statuses={"draft": ["review", "retired"], "review": ["draft"], "approved": ["active", "draft"], "active": ["paused", "deprecated"],
              "paused": ["active", "draft", "retired"], "deprecated": ["retired", "active"], "retired": []},
    status_perm={"active": "ai.automation.configure", "deprecated": "ai.automation.configure", "retired": "ai.automation.configure"},
    reason_on=("paused", "deprecated", "retired"), guard=core.auto_guard, after=core.auto_after, defaults=_auto_defaults, on_create=_auto_created,
    on_edit=_auto_edited, can_edit=core.auto_editable, detail=_auto_detail, filters=("status", "category", "risk"), search=("name", "purpose", "number"),
    related=("owner",), ordering=("name",), event=_ev)


TEMPLATES = Kind(
    "templates", "Automation templates", AutomationTemplate, "ai.automation.view", "ai.automation.configure", series="auto_tpl", title_field="name",
    desc="Reusable starting points. Using a template creates a draft automation that still needs review, approval and activation.",
    fields=[F("name", "Name", required=True, half=False), F("category", "Category", "select", options=CATEGORIES), F("risk", "Risk", "select", options=RISK),
            F("description", "Description", "textarea", half=False), F("trigger", "Trigger", "json", required=True, half=False),
            F("conditions", "Conditions", "json", half=False), F("actions", "Actions", "json", required=True, half=False)],
    columns=[("category", "Category", lambda x: x.category), ("risk", "Risk", lambda x: x.get_risk_display()),
             ("used", "In use", lambda x: x.automations.count())],
    statuses={"active": ["retired"], "retired": ["active"]}, filters=("status", "category"), search=("name", "description"), ordering=("category", "name"),
    event=_ev)


def _runs_visible(ctx, qs):
    return qs if ctx.has("ai.run.manage") or ctx.has("ai.automation.approve") else qs.filter(Q(automation__owner=ctx.user) | Q(started_by=ctx.user))


RUNS = Kind(
    "runs", "Automation runs", AutomationRun, "ai.run.view", "ai.run.manage", create_perm="ai.nobody.create", title_field="record_label",
    desc="Every execution and dry run: trigger, record, inputs, steps with outputs, affected records, executor, approvals and errors.",
    fields=[], columns=[("automation", "Automation", lambda x: NAMED(x.automation)), ("record", "Record", lambda x: x.record_label),
                        ("dry", "Dry run", lambda x: x.dry_run), ("executor", "Executor", lambda x: x.executor), ("ms", "Duration (ms)", lambda x: x.duration_ms),
                        ("error", "Error", lambda x: x.error or None)],
    filters=("status", "dry_run", "automation"), search=("number", "record_label", "error"), related=("automation",), visible=_runs_visible,
    can_edit=lambda ctx, x: False, detail=lambda ctx, r: {"steps": r.steps, "inputs": r.inputs, "affected": r.affected, "chain": r.chain,
                                                           "trigger": r.trigger, "approval": str(r.approval_id) if r.approval_id else None},
    event=_ev)


def _exc_guard(ctx, request, e, to, data):
    if to == "resolved" and not (data.get("resolution") or e.resolution):
        raise DomainError("Describe how it was resolved.", code="validation_error", details={"resolution": ["Required."]})
    if e.owner_id != ctx.user.pk and not ctx.has("ai.run.manage"):
        raise DomainError("Only the exception owner or a run manager can change it.", code="forbidden", status_code=403)


EXCEPTIONS = Kind(
    "exceptions", "Automation exceptions", AutomationException, "ai.run.view", "ai.run.manage", create_perm="ai.nobody.create", title_field="reason",
    desc="Automation never fails silently: each failure has an owner, an SLA, retry safety and a resolution. Unsafe steps are never retried automatically.",
    fields=[USERF("owner_id", "Owner"), F("severity", "Severity", "select", options=ch(AutomationException, "severity"), create=False),
            F("root_cause", "Root cause", "textarea", half=False, create=False), F("resolution", "Resolution", "textarea", half=False, create=False)],
    columns=[("automation", "Automation", lambda x: NAMED(x.automation)), ("step", "Step", lambda x: x.step), ("sev", "Severity", lambda x: x.get_severity_display()),
             ("owner", "Owner", lambda x: _n(x.owner)), ("due", "Due", lambda x: x.due_at.isoformat() if x.due_at else None),
             ("safe", "Retry-safe", lambda x: x.retry_safe)],
    statuses={"open": ["resolved", "cancelled", "escalated"], "escalated": ["resolved", "cancelled"], "retrying": ["open", "resolved"], "resolved": [],
              "cancelled": []}, reason_on=("cancelled",), guard=_exc_guard, filters=("status", "severity"), search=("number", "reason"),
    related=("automation", "owner"), visible=lambda ctx, qs: qs if ctx.has("ai.run.manage") else qs.filter(Q(owner=ctx.user) | Q(automation__owner=ctx.user)),
    detail=lambda ctx, e: {"run": {"id": str(e.run_id), "number": e.run.number, "steps": e.run.steps, "retries": e.run.retries}}, event=_ev)


def _tool_opts(ctx):
    from apps.workspace import ai as ai_mod

    return [(t.key, f"{t.label}{' · ' + t.permission if t.permission else ''}") for t in (*ai_mod.EXTRA_TOOLS, *ai_mod.TOOLS)]


def _agent_guard(ctx, request, ag, to, data):
    if to == "approved":
        raise DomainError("Agents are approved through the approval inbox.", code="use_approval", status_code=409)
    if to in ("review", "active"):
        if not ag.role_id or not ag.tools:
            raise DomainError("Give the agent a role and at least one tool.", code="incomplete", status_code=409)
        if ag.role.audience != "service":
            raise DomainError("An agent's role must be a service role (it never borrows a person's role).", code="bad_role", status_code=409)
    if to == "active" and ag.status != "approved" and ag.max_action not in ("read", "recommend"):
        raise DomainError("Agents that can draft, request approval or execute need an approved deployment.", code="approval_required", status_code=409)


def _agent_after(ctx, request, ag, frm, to, data):
    if to == "review":
        from apps.workflows import engine

        ag.approval = engine.submit(request, "ai.agent", title=f"Agent {ag.number}: {ag.name}"[:160], description=ag.purpose[:500], resource_type="ai.agent",
                                    resource_id=str(ag.pk), metadata={"max_action": ag.max_action, "sod_exclude": [str(request.user.pk)]})
        ag.save(update_fields=["approval", "updated_at"])
    if to == "active":
        core.agent_service_context(ag)


AGENTS = Kind(
    "agents", "AI agents", AIAgent, "ai.agent.view", "ai.agent.manage", series="ai_agent", title_field="name",
    desc="Agents act as their own service account with their own service role. When you invoke one, only what both you and the agent may do is "
         "allowed. Agents propose; changes go through tasks and approvals.",
    fields=[F("name", "Name", required=True, half=False), F("purpose", "Purpose", "textarea", required=True, half=False), USERF("owner_id", "Owner"),
            F("role_id", "Service role", "fk", options=lambda ctx: __import__("apps.access.models", fromlist=["Role"]).Role.objects.filter(
                organization=ctx.organization, audience="service", is_active=True), label_of=lambda r: r.name),
            F("tools", "Tools", "multiselect", half=False, options=_tool_opts), F("modules", "Modules", "list", half=False),
            F("max_action", "Maximum action level", "select", options=ch(AIAgent, "max_action")),
            F("requires_approval", "Changes need approval", "checkbox"), F("max_actions_per_day", "Max requests / day", "int"),
            F("monthly_budget", "Monthly budget (INR)", "money"), F("environment", "Environment", "select", options=ch(AIAgent, "environment")),
            F("risk", "Risk", "select", options=RISK)],
    columns=[("owner", "Owner", lambda x: _n(x.owner)), ("role", "Role", lambda x: x.role.name if x.role else None),
             ("level", "Max action", lambda x: x.get_max_action_display()), ("tools", "Tools", lambda x: len(x.tools or [])), ("stopped", "Stopped", lambda x: x.stopped)],
    statuses={"draft": ["review", "active", "retired"], "review": ["draft"], "approved": ["active"], "active": ["paused", "retired"], "paused": ["active", "retired"],
              "retired": []}, status_perm={"active": "ai.agent.manage"}, guard=_agent_guard, after=_agent_after, defaults=_auto_defaults,
    filters=("status", "risk", "environment"), search=("name", "purpose"), related=("owner", "role"), ordering=("name",),
    detail=lambda ctx, a: {"requests": a.requests.count(), "recommendations": a.recommendations.filter(status="proposed").count(),
                           "serviceAccount": a.service_account.name if a.service_account_id else None}, event=_ev)


RECOMMENDATIONS = Kind(
    "recommendations", "AI recommendations", AIRecommendation, "ai.recommendation.view", "ai.recommendation.manage", create_perm="ai.nobody.create",
    desc="Proposals from agents, automations and process intelligence. Accepting one creates a task or an approval request — it is never executed silently.",
    fields=[USERF("owner_id", "Owner"), F("outcome", "Outcome / note", "textarea", half=False, create=False)],
    columns=[("source", "Source", lambda x: x.get_source_display()), ("risk", "Risk", lambda x: x.get_risk_display()),
             ("conf", "Confidence", lambda x: x.get_confidence_display()), ("owner", "Owner", lambda x: _n(x.owner)), ("module", "Module", lambda x: x.module)],
    statuses={"proposed": ["rejected", "expired"], "rejected": [], "expired": [], "accepted": [], "in_approval": [], "converted": []}, reason_on=("rejected",),
    filters=("status", "source", "risk"), search=("number", "title", "rationale"), related=("owner", "agent"),
    visible=lambda ctx, qs: qs if ctx.has("ai.recommendation.manage") else qs.filter(owner=ctx.user),
    detail=lambda ctx, r: {"rationale": r.rationale, "proposed": r.proposed_action, "task": str(r.task_id) if r.task_id else None,
                           "approval": str(r.approval_id) if r.approval_id else None}, event=_ev)


PROVIDERS = Kind(
    "providers", "AI providers", AIProvider, "ai.model.view", "ai.model.manage", number_field="name", title_field="name",
    desc="Approved AI providers with where data is processed, whether they retain it, and the data-processing agreement.",
    fields=[F("name", "Provider", required=True, half=False), F("kind", "Type", "select", options=AIProvider.KINDS),
            F("data_location", "Data location"), F("contract_reference", "Data-processing agreement"), F("retains_data", "Retains prompts / outputs", "checkbox"),
            F("notes", "Notes", "textarea", half=False)],
    columns=[("kind", "Type", lambda x: x.get_kind_display()), ("loc", "Data location", lambda x: x.data_location), ("retains", "Retains data", lambda x: x.retains_data)],
    statuses={"approved": ["suspended", "retired"], "suspended": ["approved", "retired"], "retired": []}, reason_on=("suspended", "retired"),
    filters=("status", "kind"), search=("name",), ordering=("name",), event=_ev)


def _model_guard(ctx, request, m, to, data):
    if to in ("approved", "active") and not m.evaluations.filter(result__in=["pass", "conditional"], leakage_found=False).exists() and m.provider.kind != "builtin":
        raise DomainError("A passing evaluation with no data leakage is needed before approval.", code="evaluation_required", status_code=409)
    if to in ("approved", "active") and m.provider.status != "approved":
        raise DomainError("The provider isn't approved.", code="provider_not_approved", status_code=409)


def _model_after(ctx, request, m, frm, to, data):
    from django.utils import timezone

    if to == "approved":
        m.approved_by, m.approved_at = request.user, timezone.now()
        m.save(update_fields=["approved_by", "approved_at", "updated_at"])


MODELS = Kind(
    "models", "AI models", AIModel, "ai.model.view", "ai.model.manage", series="ai_model", title_field="name",
    desc="Models approved for use, the highest-risk capability each may serve, cost, evaluation and owner. External models need a passing evaluation.",
    fields=[F("provider_id", "Provider", "fk", required=True, options=lambda ctx: AIProvider.objects.filter(organization=ctx.organization), label_of=str),
            F("key", "Key", required=True), F("name", "Name", required=True), F("version", "Version"), F("max_risk", "Approved up to risk", "select", options=RISK),
            F("cost_per_1k", "Cost per 1k tokens (INR)", "number"), F("context_window", "Context window", "int"), USERF("owner_id", "Owner"),
            F("evaluation_summary", "Evaluation summary", "textarea", half=False)],
    columns=[("provider", "Provider", lambda x: x.provider.name), ("risk", "Up to risk", lambda x: x.get_max_risk_display()),
             ("cost", "Cost / 1k", lambda x: str(x.cost_per_1k)), ("approved", "Approved by", lambda x: _n(x.approved_by))],
    statuses={"evaluating": ["approved", "retired"], "approved": ["active", "suspended"], "active": ["suspended", "retired"], "suspended": ["active", "retired"],
              "retired": []}, status_perm={"approved": "ai.governance.manage", "active": "ai.governance.manage"}, reason_on=("suspended", "retired"),
    guard=_model_guard, after=_model_after, filters=("status", "provider"), search=("name", "key"), related=("provider",), ordering=("name",), event=_ev)


CAPABILITIES = Kind(
    "capabilities", "AI capabilities", AICapability, "ai.model.view", "ai.model.manage", number_field="key", title_field="name", statuses=None,
    desc="What AI may be used for, its risk level, the model that serves it and whether a person must review the output.",
    fields=[F("key", "Key", required=True), F("name", "Name", required=True), F("description", "Description", "textarea", half=False),
            F("risk", "Risk", "select", options=RISK), F("model_id", "Model", "fk", options=lambda ctx: AIModel.objects.filter(organization=ctx.organization,
                                                                                                                         status__in=["approved", "active"]), label_of=str),
            F("human_review", "Human review required", "checkbox"), F("enabled", "Enabled", "checkbox"), USERF("owner_id", "Owner")],
    columns=[("risk", "Risk", lambda x: x.get_risk_display()), ("model", "Model", lambda x: str(x.model) if x.model else None),
             ("review", "Human review", lambda x: x.human_review), ("on", "Enabled", lambda x: x.enabled)],
    filters=("risk", "enabled"), search=("name", "key"), ordering=("risk", "name"), event=_ev)


EVALUATIONS = Kind(
    "evaluations", "AI evaluations", AIEvaluation, "ai.governance.view", "ai.governance.manage", series="ai_eval", statuses=None,
    desc="Tests of a model or capability: accuracy, grounding (answers with a valid source) and whether any answer exposed data the asker couldn't see.",
    fields=[F("title", "Title", required=True, half=False), F("model_id", "Model", "fk", required=True, options=lambda ctx: AIModel.objects.filter(
        organization=ctx.organization), label_of=str), F("capability_id", "Capability", "fk", options=lambda ctx: AICapability.objects.filter(
            organization=ctx.organization), label_of=str), F("test_set", "Test set", required=True, half=False), F("cases", "Cases", "int"),
            F("accuracy_pct", "Accuracy %", "number"), F("grounded_pct", "Grounded %", "number"), F("leakage_found", "Data leakage found", "checkbox"),
            F("evaluated_on", "Evaluated on", "date", required=True), F("result", "Result", "select", options=ch(AIEvaluation, "result")),
            F("notes", "Notes", "textarea", half=False)],
    columns=[("model", "Model", lambda x: str(x.model)), ("acc", "Accuracy %", lambda x: str(x.accuracy_pct) if x.accuracy_pct is not None else None),
             ("leak", "Leakage", lambda x: x.leakage_found), ("result", "Result", lambda x: x.get_result_display()),
             ("on", "On", lambda x: x.evaluated_on.isoformat())],
    defaults=lambda ctx, request, data: {"evaluated_by": request.user}, filters=("result", "model"), search=("title", "test_set"), ordering=("-evaluated_on",),
    event=_ev)


def _incident_guard(ctx, request, i, to, data):
    if to in ("resolved", "closed") and not (data.get("resolution") or i.resolution):
        raise DomainError("Record the resolution.", code="validation_error", details={"resolution": ["Required."]})


def _incident_created(ctx, request, i, data):
    if i.severity in ("high", "critical"):
        core.notify_admins(i.organization, f"AI incident {i.number}: {i.title}", i.description[:300], f"/ai/incidents?open={i.pk}")


INCIDENTS = Kind(
    "incidents", "AI incidents", AIIncident, "ai.governance.view", "ai.governance.manage", series="ai_incident", create_perm="ai.assistant.view",
    desc="Wrong or ungrounded answers, data exposure, prompt injection, unsafe actions, bias and outages — with owner and resolution. Anyone using AI can report one.",
    fields=[F("title", "Title", required=True, half=False), F("kind", "Type", "select", required=True, options=ch(AIIncident, "kind")),
            F("severity", "Severity", "select", options=ch(AIIncident, "severity")), F("description", "What happened", "textarea", required=True, half=False),
            F("request_id", "AI request", "fk", options=lambda ctx: AIRequest.objects.filter(organization=ctx.organization, user=ctx.user)[:50],
              label_of=lambda r: r.number), USERF("owner_id", "Owner", create=False), F("resolution", "Resolution", "textarea", half=False, create=False)],
    columns=[("kind", "Type", lambda x: x.get_kind_display()), ("sev", "Severity", lambda x: x.get_severity_display()), ("owner", "Owner", lambda x: _n(x.owner)),
             ("by", "Reported by", lambda x: _n(x.reported_by))],
    statuses={"open": ["investigating", "resolved"], "investigating": ["resolved"], "resolved": ["closed", "investigating"], "closed": []},
    status_perm={"investigating": "ai.governance.manage", "resolved": "ai.governance.manage", "closed": "ai.governance.manage"}, guard=_incident_guard,
    defaults=lambda ctx, request, data: {"reported_by": request.user}, on_create=_incident_created,
    visible=lambda ctx, qs: qs if ctx.has("ai.governance.view") else qs.filter(reported_by=ctx.user), filters=("status", "kind", "severity"),
    search=("number", "title", "description"), related=("owner", "reported_by"), event=_ev)


def _req_visible(ctx, qs):
    return qs if ctx.has("ai.governance.view") else qs.filter(user=ctx.user)


REQUESTS = Kind(
    "requests", "AI requests", AIRequest, "ai.assistant.view", "ai.governance.manage", create_perm="ai.nobody.create", title_field="prompt",
    desc="Every assistant, analyst, agent and builder request: who asked, which tools ran, sources, denials, blocked attempts, cost and latency. "
         "Prompts are stored with personal details masked. You see your own; AI governance sees all.",
    fields=[F("feedback", "Feedback", "select", options=ch(AIRequest, "feedback"), create=False), F("feedback_note", "Feedback note", create=False, half=False)],
    columns=[("kind", "Type", lambda x: x.get_kind_display()), ("user", "Asked by", lambda x: _n(x.user)), ("tools", "Tools", lambda x: ", ".join(x.tools or [])),
             ("denied", "Denied", lambda x: x.denied), ("blocked", "Blocked", lambda x: x.blocked_reason or None), ("cost", "Cost", lambda x: str(x.cost)),
             ("ms", "Latency (ms)", lambda x: x.latency_ms)],
    filters=("kind", "denied", "feedback"), search=("number", "prompt"), related=("user", "agent"), visible=_req_visible,
    can_edit=lambda ctx, r: r.user_id == ctx.user.pk, detail=lambda ctx, r: {"answer": r.answer, "sources": r.sources, "provider": r.provider}, event=_ev)


STOPS = Kind(
    "stops", "Emergency stops", EmergencyStop, "ai.emergency.view", "ai.emergency.manage", create_perm="ai.nobody.create", number_field="target_label",
    title_field="reason", statuses=None, desc="Who stopped what, why, how many runs were cancelled, and the recovery when it was lifted.", fields=[],
    columns=[("scope", "Scope", lambda x: x.get_scope_display()), ("target", "Target", lambda x: x.target_label), ("by", "Stopped by", lambda x: _n(x.stopped_by)),
             ("runs", "Runs cancelled", lambda x: x.affected_runs), ("lifted", "Lifted", lambda x: x.lifted_at.isoformat() if x.lifted_at else None)],
    can_edit=lambda ctx, x: False, filters=("scope",), search=("reason", "target_label"), related=("stopped_by", "lifted_by"), event=_ev)


REGISTRY = Registry("ai", [AUTOMATIONS, TEMPLATES, RUNS, EXCEPTIONS, AGENTS, RECOMMENDATIONS, PROVIDERS, MODELS, CAPABILITIES, EVALUATIONS, INCIDENTS, REQUESTS,
                           STOPS], event_model=AIEvent)
_ = LIFECYCLE
