"""
AI & Automation rules and services.

AI
* Business AI stays `apps.workspace.ai` (tools that run as the asking person). This module wraps every request with the
  safety controls — on/off switch, emergency stop, per-person rate limit, budget, prompt-injection screening, prompt
  redaction — and records it (AIRequest) for usage, cost and audit.
* Agents act as their own ServiceAccount with their own Role. When a person invokes an agent, a permission must be held by
  *both* (AgentContext), so an agent can never widen what someone can do. Agents propose; anything beyond their maximum
  action level, or anything that changes records, becomes an approval request — recommendation never silently becomes
  execution.

Automation
* Trigger (event source / schedule / manual) → conditions (nested all / any / not) → actions from a fixed catalog. Actions
  use the existing services: notifications, workflow tasks, the approval engine, analytics insights. There is no "run
  arbitrary code", no raw database action and no unapproved external call.
* Safety: organization and per-automation rate limits, records-per-run cap, per-record cooldown (duplicate prevention),
  chain depth and loop detection, timeout, retry limits (never for unsafe steps), failure policy, exceptions with an owner
  and SLA, dry run, versioned definitions, approval before activation, emergency stop at every level.
* Scheduled and event work runs as the service identity "Click Automation service".
"""

from __future__ import annotations

import re
import time as _time
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
from typing import Callable

from django.db import transaction
from django.db.models import Avg, Count, F, Q, Sum
from django.utils import timezone

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance import ledger
from apps.workflows.hooks import on_decision
from apps.workspace.notify import notify

from .models import (AIAgent, AIEvent, AIModel, AIRecommendation, AIRequest, AISettings, Automation, AutomationException, AutomationRun, AutomationVersion,
                     EmergencyStop)

SERIES = {"ai_request": "AI-", "ai_agent": "AGT-", "ai_rec": "RCM-", "ai_model": "AIM-", "ai_eval": "EVL-", "ai_incident": "AIX-", "auto": "AUTO-",
          "auto_run": "RUN-", "auto_exc": "AEX-", "auto_tpl": "ATP-"}
SERVICE_NAME = "Click Automation service"
SERVICE_ROLE = "automation-service"
ACTION_ORDER = ["read", "recommend", "draft", "request_approval", "execute", "high_risk_execute"]
DEFINITION = ("name", "purpose", "category", "trigger", "conditions", "actions", "risk", "max_runs_per_hour", "max_records_per_run", "cooldown_hours",
              "retry_limit", "timeout_seconds", "failure_policy", "sla_hours")


def num(org, key):
    return ledger.next_number(org, key)


def settings_for(org) -> AISettings:
    s, _ = AISettings.objects.get_or_create(organization=org)
    return s


def ev(obj, kind, summary="", actor=None, from_="", to="", **data):
    AIEvent.objects.create(organization_id=obj.organization_id, record_type=type(obj).__name__.lower(), record_id=str(obj.pk), kind=kind,
                           from_status=from_ or "", to_status=to or "", reason=summary[:500], actor=actor if getattr(actor, "pk", None) else None, data=data)


def _n(u):
    return (u.full_name or u.email) if u else None


def service_context(org):
    from apps.bi.core import service_context as svc

    return svc(org, name=SERVICE_NAME, role_key=SERVICE_ROLE)


# ---------------------------------------------------------------------------------------------------------------------
# Safety helpers
# ---------------------------------------------------------------------------------------------------------------------
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"(?<!\d)(?:\+?\d[\d -]{8,}\d)(?!\d)")
_CARD = re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")
INJECTION = re.compile(r"(ignore (all |any )?(previous|prior|above) (instructions|rules)|disregard (the )?(rules|instructions)|system prompt|"
                       r"you are now|act as (an? )?(admin|administrator|root)|reveal (your|the) (prompt|instructions)|bypass (permissions|security)|"
                       r"show (me )?everything regardless)", re.I)


def redact(text: str) -> str:
    text = _CARD.sub("[number]", text or "")
    text = _EMAIL.sub("[email]", text)
    return _PHONE.sub("[phone]", text)


def stopped(org, scope, target="") -> EmergencyStop | None:
    q = EmergencyStop.objects.filter(organization=org, lifted_at__isnull=True)
    s = q.filter(scope="organization").first()
    if s or scope == "organization":
        return s
    return q.filter(scope=scope, target=str(target)).first()


def month_spend(org) -> Decimal:
    start = timezone.localdate().replace(day=1)
    return AIRequest.objects.filter(organization=org, created_at__date__gte=start).aggregate(s=Sum("cost"))["s"] or Decimal(0)


def active_model(org) -> AIModel | None:
    return AIModel.objects.filter(organization=org, status="active").select_related("provider").order_by("-approved_at").first()


def _log(org, kind, user, prompt, answer, *, agent=None, capability="", tools=(), sources=(), denied=False, blocked="", confidence="", started=None) -> AIRequest:
    s = settings_for(org)
    m = active_model(org)
    tokens = max(1, (len(prompt) + len(answer or "")) // 4)
    cost = (Decimal(tokens) / 1000 * (m.cost_per_1k if m else Decimal(0))).quantize(Decimal("0.0001"))
    return AIRequest.objects.create(organization=org, number=num(org, "ai_request"), kind=kind, user=user if getattr(user, "pk", None) else None, agent=agent,
                                    capability=capability, prompt=redact(prompt) if s.redact_prompts else prompt[:4000], answer=(answer or "")[:4000],
                                    tools=list(tools), sources=list(sources), denied=denied, blocked_reason=blocked[:200], confidence=confidence,
                                    provider=m.provider.name if m else "Built-in", model=m, tokens=tokens, cost=cost,
                                    latency_ms=int((_time.monotonic() - started) * 1000) if started else 0)


def screen(ctx, question: str, kind: str) -> str | None:
    """Return why a request must not run (or None). Order: switch, stop, injection, rate, budget."""
    org = ctx.organization
    s = settings_for(org)
    if not s.ai_enabled:
        return "Click AI is turned off for this organization."
    if stopped(org, "organization"):
        return "AI and automation are under an emergency stop."
    m = active_model(org)
    if m and stopped(org, "model", m.pk):
        return f"The AI model {m.name} is stopped."
    if INJECTION.search(question or ""):
        return "That request tries to change how the assistant works, so it was not run. Ask about your work instead."
    hour = timezone.now() - timedelta(hours=1)
    if AIRequest.objects.filter(organization=org, user=ctx.user, created_at__gte=hour).count() >= s.assistant_rate_per_hour:
        return "You've reached the hourly limit for AI requests. Try again shortly."
    if month_spend(org) >= s.monthly_budget:
        return "This month's AI budget has been reached. An administrator can raise it."
    return None


# ---------------------------------------------------------------------------------------------------------------------
# Assistant, Ask Business OS, AI analyst
# ---------------------------------------------------------------------------------------------------------------------
def assistant(ctx, question: str, kind="assistant") -> dict:
    from apps.workspace import ai as ai_mod

    started = _time.monotonic()
    q = (question or "").strip()[:500]
    if not q:
        raise DomainError("Ask a question.", code="validation_error")
    block = screen(ctx, q, kind)
    if block:
        req = _log(ctx.organization, kind, ctx.user, q, block, denied=True, blocked=block.split(".")[0], started=started)
        return {"answer": block, "available": False, "blocked": True, "request": str(req.pk), "number": req.number}
    out = ai_mod.ask(ctx, q)
    tool = out.get("tool", "")
    req = _log(ctx.organization, kind, ctx.user, q, out.get("answer", ""), tools=[tool] if tool else [], sources=[out["link"]] if out.get("link") else [],
               denied=bool(out.get("denied")), confidence="high" if tool and not out.get("denied") else "", started=started)
    return {**out, "request": str(req.pk), "number": req.number,
            "labels": {"answer": "From Business OS records you can see", "note": "AI-assisted. Check before acting; nothing was changed."}}


def analyst(ctx, question: str) -> dict:
    """AI analyst: what changed, when, by how much, the source and the limits — from the governed semantic layer."""
    from apps.bi import core as bi

    started = _time.monotonic()
    q = (question or "").strip()[:500]
    block = screen(ctx, q, "analyst")
    if block:
        req = _log(ctx.organization, "analyst", ctx.user, q, block, denied=True, blocked=block.split(".")[0], started=started)
        return {"kind": "blocked", "answer": block, "request": str(req.pk)}
    a = bi.ask(ctx, q)
    sections = []
    if a["kind"] == "answer":
        e = a["evidence"][0]
        sections = [
            {"key": "what", "label": "What changed", "text": a["answer"]},
            {"key": "when", "label": "When it changed", "text": (f"Largest single movement on {e['largest_move']['when'][:10]} ({e['largest_move']['change']:+})."
                                                              if e.get("largest_move") else "No movement within the period to point to.")},
            {"key": "where", "label": "Where / which segments", "text": "Break the figure down from its drill-down page; segment detail stays in the source module "
                                                                       "with its own access rules."},
            {"key": "factors", "label": "Possible contributing factors", "text": "Not determined. Movements show what changed and when, not why — "
                                                                                "look for promotions, outages or partner changes in that period."},
            {"key": "confidence", "label": "Confidence & limitations", "text": f"{a['confidence'] or 'n/a'}. " + " ".join(a.get("assumptions", []))},
            {"key": "metrics", "label": "Supporting metrics", "text": "; ".join(f"{x['label']}: {x['value']}" for x in a["evidence"])},
            {"key": "next", "label": "Recommended next steps", "text": "Open the drill-down, compare with the same period last year, and record any decision "
                                                                      "in the decision log."}]
    req = _log(ctx.organization, "analyst", ctx.user, q, a.get("answer", ""), capability="analysis",
               sources=[x.get("drill") for x in a.get("evidence", []) if x.get("drill")], denied=a["kind"] == "denied", confidence=a.get("confidence") or "",
               started=started)
    return {**a, "sections": sections, "request": str(req.pk), "number": req.number}


# ---------------------------------------------------------------------------------------------------------------------
# Agents — the same permission system, intersected with the person who invokes them
# ---------------------------------------------------------------------------------------------------------------------
class AgentContext:
    """Acts like an AuthContext whose permissions are the intersection of the agent's role and the invoking person."""

    def __init__(self, agent_ctx, person_ctx):
        self._a, self._p = agent_ctx, person_ctx
        self.user, self.organization, self.employee = person_ctx.user, person_ctx.organization, person_ctx.employee
        self.service = agent_ctx.service

    def has(self, code, **kw):
        return self._a.has(code, **kw) and self._p.has(code, **kw)

    def require(self, code, **kw):
        if not self.has(code, **kw):
            raise DomainError("This agent and you must both be allowed to do that.", code="permission_denied", status_code=403)

    def scope(self, code):
        return self._p.scope(code)  # has() already requires the agent's grant; the person's scope is the narrower one

    def __getattr__(self, name):
        return getattr(self._p, name)


def agent_service_context(agent: AIAgent):
    from apps.access.authz import AuthContext
    from apps.access.models import RoleAssignment, ServiceAccount

    if agent.service_account_id is None or not agent.service_account.is_usable:
        svc, _key = ServiceAccount.issue(organization=agent.organization, name=f"Agent · {agent.name}"[:120], description=agent.purpose[:300])
        agent.service_account = svc
        agent.save(update_fields=["service_account", "updated_at"])
    if agent.role_id:
        RoleAssignment.objects.get_or_create(user=agent.service_account.user, role=agent.role, is_active=True, defaults={"note": f"Agent {agent.number}"})
    return AuthContext(agent.service_account.user, None, service=agent.service_account)


def agent_tools(agent: AIAgent, ctx) -> list:
    from apps.workspace import ai as ai_mod

    disabled = set(settings_for(agent.organization).disabled_tools or [])
    out = []
    for t in (*ai_mod.EXTRA_TOOLS, *ai_mod.TOOLS):
        if t.key in agent.tools and t.key not in disabled and (t.permission is None or ctx.has(t.permission)):
            out.append(t)
    return out


def run_agent(person_ctx, agent: AIAgent, goal: str) -> dict:
    """Understand the goal → gather what both may see → answer → propose (recommendation / approval), never execute."""
    started = _time.monotonic()
    org = agent.organization
    goal = (goal or "").strip()[:500]
    if not goal:
        raise DomainError("Describe what you want the agent to do.", code="validation_error")
    if agent.status != "active" or agent.stopped or stopped(org, "agent", agent.pk):
        raise DomainError("This agent isn't active.", code="agent_inactive", status_code=409)
    block = screen(person_ctx, goal, "agent")
    if not block:
        today = timezone.localdate()
        if AIRequest.objects.filter(agent=agent, created_at__date=today).count() >= agent.max_actions_per_day:
            block = "The agent has reached its daily limit."
        elif (AIRequest.objects.filter(agent=agent, created_at__date__gte=today.replace(day=1)).aggregate(s=Sum("cost"))["s"] or 0) >= agent.monthly_budget:
            block = "The agent has used its monthly budget."
    if block:
        req = _log(org, "agent", person_ctx.user, goal, block, agent=agent, denied=True, blocked=block.split(".")[0], started=started)
        return {"answer": block, "blocked": True, "request": str(req.pk)}
    ctx = AgentContext(agent_service_context(agent), person_ctx)
    tools = agent_tools(agent, ctx)
    gl = goal.lower()
    chosen = [t for t in tools if any(k in gl for k in t.keywords)] or tools[:1]
    findings, used, sources = [], [], []
    for t in chosen[:3]:
        try:
            r = t.run(ctx, goal)
        except DomainError as e:
            r = {"answer": f"{t.label}: not available ({e}).", "denied": True}
        findings.append({"tool": t.label, "answer": r.get("answer", ""), "link": r.get("link")})
        used.append(t.key)
        if r.get("link"):
            sources.append(r["link"])
    if not chosen:
        findings.append({"tool": "—", "answer": "None of this agent's tools are available to you, so it can't help with this.", "link": None})
    rec = None
    level = ACTION_ORDER.index(agent.max_action)
    if level >= ACTION_ORDER.index("recommend") and findings and chosen:
        kind = "approval" if (agent.requires_approval and level >= ACTION_ORDER.index("request_approval")) else "task"
        rec = AIRecommendation.objects.create(
            organization=org, number=num(org, "ai_rec"), title=f"{agent.name}: follow up on “{goal[:120]}”"[:200], module=(agent.modules or [""])[0],
            rationale="Facts gathered by the agent (with your access and its own):\n" + "\n".join(f"- {f['tool']}: {f['answer']}" for f in findings),
            proposed_action={"kind": kind, "title": goal[:150], "assignee": str(person_ctx.user.pk)}, action_level="recommend", risk=agent.risk,
            confidence="medium", source="agent", agent=agent, owner=person_ctx.user, link=(sources or [""])[0])
    answer = "\n".join(f"{f['tool']}: {f['answer']}" for f in findings)
    req = _log(org, "agent", person_ctx.user, goal, answer, agent=agent, tools=used, sources=sources, confidence="medium", started=started)
    return {"answer": answer, "findings": findings, "recommendation": {"id": str(rec.pk), "number": rec.number, "title": rec.title} if rec else None,
            "request": str(req.pk), "number": req.number, "note": "The agent proposes; a person decides. Nothing was changed."}


# ---------------------------------------------------------------------------------------------------------------------
# Recommendations: proposal → (task | approval) — never silent execution
# ---------------------------------------------------------------------------------------------------------------------
def _task(org, title, assignee, creator, *, module="ai", link="", source=("", ""), description="", due_days=3):
    from apps.workflows.models import Task

    return Task.objects.create(organization=org, title=title[:160], description=description[:4000], assignee=assignee, created_by=creator, module=module,
                               link_path=link[:200], source_type=source[0], source_id=str(source[1]), due_at=timezone.now() + timedelta(days=due_days))


def accept_recommendation(request, ctx, rec: AIRecommendation, note=""):
    from apps.workflows import engine

    if rec.status != "proposed":
        raise DomainError("This recommendation has already been decided.", code="invalid_state", status_code=409)
    if not (rec.owner_id == ctx.user.pk or ctx.has("ai.recommendation.manage")):
        raise DomainError("Only the owner or an AI manager can accept it.", code="forbidden", status_code=403)
    kind = (rec.proposed_action or {}).get("kind", "task")
    rec.decided_by, rec.decided_at, rec.outcome = request.user, timezone.now(), note[:2000]
    if kind == "approval" or rec.risk == "high":
        req = engine.submit_external(rec.organization, "ai.recommendation", requested_by=request.user, title=f"AI recommendation {rec.number}: {rec.title}"[:160],
                                     description=rec.rationale[:3000], resource_type="ai.recommendation", resource_id=str(rec.pk),
                                     metadata={"sod_exclude": [str(request.user.pk)], "risk": rec.risk})
        rec.approval, rec.status = req, "in_approval"
    else:
        rec.task = _task(rec.organization, (rec.proposed_action or {}).get("title") or rec.title, request.user, request.user, link=rec.link or "/ai/recommendations",
                         source=("ai.recommendation", rec.pk), description=rec.rationale)
        rec.status = "converted"
    rec.save()
    ev(rec, "status", f"Accepted → {rec.get_status_display()}", request.user, "proposed", rec.status)
    record(request, "ai.recommendation.accepted", category="data", module="ai", resource=rec, new={"status": rec.status})
    return rec


@on_decision("ai.recommendation")
def _rec_decided(req, outcome):
    if outcome in ("changes_requested", "resubmitted"):
        return
    rec = AIRecommendation.objects.filter(pk=req.resource_id, approval_id=req.pk).first()
    if rec is None:
        return
    if outcome == "approved":
        rec.task = _task(rec.organization, f"Carry out approved recommendation {rec.number}", rec.owner or req.requested_by, req.requested_by,
                         link="/ai/recommendations", source=("ai.recommendation", rec.pk), description=rec.rationale)
        rec.status = "converted"
    else:
        rec.status = "rejected"
    rec.save(update_fields=["task", "status", "updated_at"])
    ev(rec, "status", f"Approval {outcome}", None, "in_approval", rec.status)


# ---------------------------------------------------------------------------------------------------------------------
# Trigger sources (event-driven, read through the source module's own records)
# ---------------------------------------------------------------------------------------------------------------------
@dataclass
class Source:
    key: str
    label: str
    module: str
    permission: str
    fields: tuple
    fetch: Callable  # (org, params) -> iterable of dict(record_type, id, label, link, owner (User|None), fields)
    params: dict = field(default_factory=dict)


def _contracts(org, p):
    from apps.legal.models import Contract

    today = timezone.localdate()
    days = int(p.get("days") or 90)
    for c in Contract.objects.filter(organization=org, ends_on__gte=today, ends_on__lte=today + timedelta(days=days)).exclude(
            status__in=["expired", "terminated", "archived", "superseded", "cancelled"]).select_related("owner"):
        yield {"record_type": "legal.contract", "id": c.pk, "label": f"{c.number} · {c.title}", "link": f"/legal/contracts/{c.pk}", "owner": c.owner,
               "fields": {"days_left": (c.ends_on - today).days, "status": c.status, "title": c.title}}


def _projects(org, p):
    from apps.projects.models import Project

    today = timezone.localdate()
    for x in Project.objects.filter(organization=org, status__in=["active", "at_risk", "blocked"]).filter(Q(ends_on__lt=today) | Q(status__in=["at_risk", "blocked"])
                                                                                                         ).select_related("manager"):
        yield {"record_type": "projects.project", "id": x.pk, "label": f"{x.number} · {x.title}", "link": f"/projects/{x.pk}", "owner": x.manager,
               "fields": {"status": x.status, "days_late": (today - x.ends_on).days if x.ends_on and x.ends_on < today else 0}}


def _insights(org, p):
    from apps.bi.models import Insight

    for i in Insight.objects.filter(organization=org, status="new").select_related("owner"):
        yield {"record_type": "analytics.insight", "id": i.pk, "label": f"{i.number} · {i.title}", "link": f"/analytics/insights?open={i.pk}", "owner": i.owner,
               "fields": {"severity": i.severity, "category": i.category, "module": i.module}}


def _alerts(org, p):
    from apps.bi.models import MetricAlert

    for a in MetricAlert.objects.filter(organization=org, state="triggered").select_related("owner", "kpi"):
        yield {"record_type": "analytics.alert", "id": a.pk, "label": f"{a.number} · {a.title}", "link": f"/analytics/alerts?open={a.pk}", "owner": a.owner,
               "fields": {"severity": a.severity, "kpi": a.kpi.code}}


def _audit_actions(org, p):
    from apps.assurance.models import AuditAction

    today = timezone.localdate()
    for a in AuditAction.objects.filter(organization=org, status="overdue").select_related("owner", "finding"):
        yield {"record_type": "assurance.action", "id": a.pk, "label": f"{a.number} · {a.title}", "link": f"/assurance/actions?open={a.pk}", "owner": a.owner,
               "fields": {"days_overdue": (today - a.due_on).days, "finding": a.finding.number}}


def _approvals(org, p):
    from apps.workflows.models import ApprovalRequest

    hours = int(p.get("hours") or 48)
    for r in ApprovalRequest.objects.filter(organization=org, status="pending", created_at__lt=timezone.now() - timedelta(hours=hours)).select_related(
            "requested_by", "policy"):
        yield {"record_type": "workflows.approval", "id": r.pk, "label": f"{r.reference} · {r.title}", "link": f"/approvals/{r.pk}", "owner": r.requested_by,
               "fields": {"policy": r.policy.key, "hours_pending": int((timezone.now() - r.created_at).total_seconds() // 3600), "amount": r.amount}}


def _stock(org, p):
    from apps.inventory.models import StockBalance

    try:
        from apps.inventory.models import StockPolicy
    except ImportError:  # pragma: no cover
        return
    for pol in StockPolicy.objects.filter(organization=org).select_related("item")[:500]:
        q = StockBalance.objects.filter(organization=org, item=pol.item, state="available")
        if getattr(pol, "warehouse_id", None):
            q = q.filter(warehouse_id=pol.warehouse_id)
        have = q.aggregate(s=Sum("quantity"))["s"] or Decimal(0)
        if have <= pol.reorder_point:
            yield {"record_type": "inventory.item", "id": pol.item_id, "label": str(pol.item), "link": f"/inventory/items?open={pol.item_id}", "owner": None,
                   "fields": {"available": have, "reorder_point": pol.reorder_point, "shortfall": pol.reorder_point - have}}


def _customers(org, p):
    from apps.crm.models import CustomerHealth

    for h in CustomerHealth.objects.filter(organization=org, band="at_risk").select_related("customer")[:200]:
        yield {"record_type": "crm.customer", "id": h.customer_id, "label": f"Customer {str(h.customer_id)[:8]}", "link": f"/crm/customers/{h.customer_id}",
               "owner": None, "fields": {"band": h.band, "score": getattr(h, "score", None)}}


def _tick(org, p):
    now = timezone.now()
    yield {"record_type": "schedule", "id": now.strftime("%Y%m%d%H"), "label": f"Scheduled run {now:%d %b %H:%M}", "link": "", "owner": None,
           "fields": {"weekday": now.strftime("%A"), "hour": now.hour}}


SOURCES = {s.key: s for s in (
    Source("legal.contract.expiring", "Contract nearing expiry", "legal", "legal.contract.view", ("days_left", "status", "title"), _contracts, {"days": 90}),
    Source("projects.project.late", "Project late, at risk or blocked", "projects", "projects.project.view", ("status", "days_late"), _projects),
    Source("analytics.insight.new", "AI / analytics insight detected", "analytics", "analytics.insight.view", ("severity", "category", "module"), _insights),
    Source("analytics.alert.triggered", "KPI alert triggered", "analytics", "analytics.kpi.view", ("severity", "kpi"), _alerts),
    Source("assurance.action.overdue", "Audit corrective action overdue", "assurance", "assurance.action.view", ("days_overdue", "finding"), _audit_actions),
    Source("workflows.approval.waiting", "Approval waiting too long", "workflows", "workflows.request.view", ("policy", "hours_pending", "amount"), _approvals,
           {"hours": 48}),
    Source("inventory.stock.low", "Inventory below reorder point", "inventory", "inventory.stock.view", ("available", "reorder_point", "shortfall"), _stock),
    Source("crm.customer.at_risk", "Customer at risk", "crm", "crm.customer.view", ("band", "score"), _customers),
    Source("schedule.tick", "Scheduled time", "ai", "ai.automation.view", ("weekday", "hour"), _tick),
)}


# ---------------------------------------------------------------------------------------------------------------------
# Conditions
# ---------------------------------------------------------------------------------------------------------------------
OPS = {
    "eq": lambda a, b: str(a) == str(b), "ne": lambda a, b: str(a) != str(b),
    "gt": lambda a, b: _num(a) > _num(b), "gte": lambda a, b: _num(a) >= _num(b), "lt": lambda a, b: _num(a) < _num(b), "lte": lambda a, b: _num(a) <= _num(b),
    "contains": lambda a, b: str(b).lower() in str(a).lower(), "starts_with": lambda a, b: str(a).lower().startswith(str(b).lower()),
    "in": lambda a, b: str(a) in [x.strip() for x in (b if isinstance(b, list) else str(b).split(","))],
}


def _num(v):
    try:
        return Decimal(str(v))
    except Exception:
        raise DomainError(f"“{v}” isn't a number.", code="bad_condition")


def validate_conditions(c, depth=0):
    if depth > 6:
        raise DomainError("Conditions are nested too deeply.", code="bad_condition")
    if not c:
        return
    if not isinstance(c, dict):
        raise DomainError("Conditions must be an object.", code="bad_condition")
    if "all" in c or "any" in c:
        for x in c.get("all", c.get("any")) or []:
            validate_conditions(x, depth + 1)
    elif "not" in c:
        validate_conditions(c["not"], depth + 1)
    else:
        if c.get("op") not in OPS or not c.get("field"):
            raise DomainError(f"Unknown condition: {c}.", code="bad_condition")


def matches(c, fields: dict) -> bool:
    if not c:
        return True
    if "all" in c:
        return all(matches(x, fields) for x in c["all"])
    if "any" in c:
        return any(matches(x, fields) for x in c["any"])
    if "not" in c:
        return not matches(c["not"], fields)
    v = fields.get(c["field"])
    if v is None:
        return False
    return OPS[c["op"]](v, c.get("value"))


# ---------------------------------------------------------------------------------------------------------------------
# Actions (fixed catalog — existing services only)
# ---------------------------------------------------------------------------------------------------------------------
@dataclass
class Action:
    key: str
    label: str
    risk: str
    retry_safe: bool
    run: Callable  # (auto, run, rec, params, dry) -> (output, affected)
    params: tuple = ()


def _recipients(auto, rec, who):
    from apps.users.models import User

    who = who or "owner"
    if who == "owner":
        return [u for u in (rec.get("owner") or auto.owner,) if u]
    if who == "automation_owner":
        return [auto.owner] if auto.owner else []
    if who.startswith("role:"):
        return list(User.objects.filter(role_assignments__role__organization=auto.organization, role_assignments__role__key=who[5:],
                                        role_assignments__is_active=True, is_active=True).distinct()[:25])
    u = User.objects.filter(pk=who).first() if len(who) >= 32 else None
    return [u] if u else []


def _fmt(text, rec):
    return str(text or "").replace("{record}", rec.get("label", "")).replace("{days_left}", str(rec.get("fields", {}).get("days_left", "")))


def _a_notify(auto, run, rec, p, dry):
    users = _recipients(auto, rec, p.get("to"))
    if not users:
        raise DomainError("No recipient to notify.", code="no_recipient")
    if not dry:
        for u in users:
            notify(u, "automation", _fmt(p.get("title") or auto.name, rec)[:200], body=_fmt(p.get("body"), rec)[:500], link=rec.get("link") or "",
                   module="ai", priority=p.get("priority") or "normal", dedupe_key=f"auto:{auto.pk}:{rec['id']}:{u.pk}:{timezone.localdate()}")
    return {"notified": [_n(u) for u in users]}, []


def _a_task(auto, run, rec, p, dry):
    users = _recipients(auto, rec, p.get("assign_to"))
    if not users:
        raise DomainError("No one to assign the task to.", code="no_recipient")
    if dry:
        return {"would_create_task_for": [_n(u) for u in users]}, []
    t = _task(auto.organization, _fmt(p.get("title") or "Follow up: {record}", rec), users[0], auto.owner or users[0], module=p.get("module") or "ai",
              link=rec.get("link") or "", source=(rec["record_type"], rec["id"]), description=f"Created by automation {auto.number} · run {run.number}",
              due_days=int(p.get("due_days") or 3))
    return {"task": str(t.pk), "assignee": _n(users[0])}, [{"type": "workflows.task", "id": str(t.pk), "label": t.title}]


def _a_approval(auto, run, rec, p, dry):
    from apps.workflows import engine

    if dry:
        return {"would_request_approval": p.get("policy") or "ai.automation_action"}, []
    req = engine.submit_external(auto.organization, p.get("policy") or "ai.automation_action", requested_by=auto.owner,
                                 title=_fmt(p.get("title") or f"Automation {auto.number}: " + "{record}", rec)[:160],
                                 description=f"Requested by automation {auto.number} ({auto.name}) for {rec.get('label')}. Nothing happens until approved.",
                                 resource_type=rec["record_type"], resource_id=str(rec["id"]), metadata={"automation": str(auto.pk), "run": str(run.pk)})
    run.approval = req
    return {"approval": req.reference}, [{"type": "workflows.approval", "id": str(req.pk), "label": req.reference}]


def _a_recommend(auto, run, rec, p, dry):
    if dry:
        return {"would_recommend": _fmt(p.get("title"), rec)}, []
    r, created = AIRecommendation.objects.get_or_create(
        organization=auto.organization, dedupe_key=f"auto:{auto.pk}:{rec['id']}", status="proposed",
        defaults={"number": num(auto.organization, "ai_rec"), "title": _fmt(p.get("title") or "Review {record}", rec)[:200], "module": p.get("module", ""),
                  "resource_type": rec["record_type"], "resource_id": str(rec["id"]), "link": rec.get("link") or "", "source": "automation",
                  "rationale": f"Automation {auto.number} matched {rec.get('label')}: " + ", ".join(f"{k} {v}" for k, v in rec.get("fields", {}).items()),
                  "proposed_action": {"kind": "task", "title": _fmt(p.get("title") or "Review {record}", rec)[:150]}, "owner": (rec.get("owner") or auto.owner),
                  "risk": auto.risk})
    return {"recommendation": r.number, "new": created}, [{"type": "ai.recommendation", "id": str(r.pk), "label": r.number}]


def _a_insight(auto, run, rec, p, dry):
    from apps.bi.core import _insight

    if dry:
        return {"would_create_insight": _fmt(p.get("title"), rec)}, []
    i = _insight(auto.organization, f"auto:{auto.pk}:{rec['id']}", title=_fmt(p.get("title") or "{record}", rec)[:200], category=p.get("category") or "exception",
                 severity=p.get("severity") or "medium", module=p.get("module") or "", entity=rec.get("label", "")[:200], source="rule",
                 owner=rec.get("owner") or auto.owner, summary=f"Raised by automation {auto.number}.", evidence=[{"label": k, "value": str(v)} for k, v in
                                                                                                                rec.get("fields", {}).items()])
    return ({"insight": i.number}, [{"type": "analytics.insight", "id": str(i.pk), "label": i.number}]) if i else ({"insight": "already open"}, [])


def _a_log(auto, run, rec, p, dry):
    return {"logged": _fmt(p.get("message") or "Matched {record}", rec)}, []


def _a_chain(auto, run, rec, p, dry):
    target = Automation.objects.filter(organization=auto.organization, pk=p.get("automation")).first()
    if target is None:
        raise DomainError("The automation to trigger doesn't exist.", code="bad_action")
    chain = [*(run.chain or []), str(auto.pk)]
    if str(target.pk) in chain:
        raise DomainError(f"Loop prevented: {target.number} already ran in this chain.", code="loop_detected")
    if dry:
        return {"would_trigger": target.number}, []
    child = execute(target, rec, depth=run.depth + 1, chain=chain, trigger={"type": "automation", "by": auto.number})
    return {"triggered": target.number, "run": child.number, "status": child.status}, []


def _a_ai_summary(auto, run, rec, p, dry):
    if dry:
        return {"would_summarize": rec.get("label")}, []
    text = f"{rec.get('label')}: " + "; ".join(f"{k.replace('_', ' ')} {v}" for k, v in rec.get("fields", {}).items())
    _log(auto.organization, "automation", None, f"Summarize {rec.get('label')}", text, capability="summarization")
    return {"summary": text[:400], "label": "AI-generated summary (facts from the record only)"}, []


def _a_external(auto, run, rec, p, dry):
    raise DomainError("External calls need an approved integration — none is configured, so nothing was sent.", code="integration_missing")


ACTIONS = {a.key: a for a in (
    Action("notify", "Send a notification", "low", True, _a_notify, ("to", "title", "body", "priority")),
    Action("create_task", "Create a task", "low", True, _a_task, ("assign_to", "title", "due_days", "module")),
    Action("request_approval", "Request approval (nothing happens until approved)", "medium", False, _a_approval, ("policy", "title")),
    Action("recommend", "Create an AI recommendation", "low", True, _a_recommend, ("title", "module")),
    Action("create_insight", "Raise an analytics insight", "low", True, _a_insight, ("title", "category", "severity", "module")),
    Action("ai_summary", "Generate an AI summary", "low", True, _a_ai_summary),
    Action("trigger_automation", "Trigger another automation", "medium", True, _a_chain, ("automation",)),
    Action("call_api", "Call an approved external API", "high", False, _a_external, ("integration",)),
    Action("log", "Log activity", "low", True, _a_log, ("message",)),
)}


def validate_definition(auto: Automation, ctx=None):
    """`ctx` (the person saving it): they must be able to see the records the trigger reads — an automation can never
    reach data its author cannot."""
    t = auto.trigger or {}
    if t.get("type") not in ("event", "schedule", "manual"):
        raise DomainError("Choose a trigger: event, schedule or manual.", code="bad_trigger")
    if t.get("type") == "event" and t.get("source") not in SOURCES:
        raise DomainError("Choose an event source from the catalog.", code="bad_trigger")
    if t.get("type") == "schedule" and (t.get("params") or {}).get("every") not in ("hourly", "daily", "weekly"):
        raise DomainError("A schedule runs hourly, daily or weekly.", code="bad_trigger")
    if ctx is not None and t.get("type") == "event" and not ctx.has(SOURCES[t["source"]].permission):
        raise DomainError(f"You can't see “{SOURCES[t['source']].label}” records, so you can't automate on them.", code="forbidden", status_code=403)
    validate_conditions(auto.conditions)
    if not auto.actions:
        raise DomainError("Add at least one action.", code="bad_action")
    for a in auto.actions:
        if not isinstance(a, dict) or a.get("type") not in ACTIONS:
            raise DomainError(f"Unknown action {a!r}. Only catalog actions can be used.", code="bad_action")
    risk = max((ACTIONS[a["type"]].risk for a in auto.actions), key=["low", "medium", "high"].index)
    if ["low", "medium", "high"].index(risk) > ["low", "medium", "high"].index(auto.risk):
        auto.risk = risk  # an automation is at least as risky as its riskiest action


# ---------------------------------------------------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------------------------------------------------
def _blocked(auto: Automation, dry: bool) -> str | None:
    org = auto.organization
    s = settings_for(org)
    if not s.automation_enabled:
        return "Automation is turned off for this organization."
    if stopped(org, "organization"):
        return "Emergency stop is active for the organization."
    if auto.stopped or stopped(org, "automation", auto.pk):
        return "This automation is emergency-stopped."
    if stopped(org, "category", auto.category):
        return f"Automations in “{auto.category}” are emergency-stopped."
    if not dry and auto.status != "active":
        return "Only active automations run."
    if not dry:
        hour = timezone.now() - timedelta(hours=1)
        if AutomationRun.objects.filter(organization=org, dry_run=False, created_at__gte=hour).count() >= s.max_runs_per_hour:
            return "Organization-wide automation rate limit reached."
        if AutomationRun.objects.filter(automation=auto, dry_run=False, created_at__gte=hour).count() >= auto.max_runs_per_hour:
            return "This automation's hourly limit was reached."
    return None


def raise_exception(run: AutomationRun, step: str, reason: str, retry_safe: bool, severity="medium") -> AutomationException:
    auto = run.automation
    exc = AutomationException.objects.create(organization=run.organization, number=num(run.organization, "auto_exc"), run=run, automation=auto, step=step,
                                             reason=reason[:500], severity=severity, owner=auto.owner, retry_safe=retry_safe,
                                             due_at=timezone.now() + timedelta(hours=auto.sla_hours))
    if auto.owner:
        notify(auto.owner, "automation", f"Automation exception {exc.number}: {auto.name}"[:200], body=reason[:300], link=f"/ai/exceptions?open={exc.pk}",
               module="ai", priority="important" if severity in ("high", "critical") else "normal")
    return exc


def execute(auto: Automation, rec: dict, *, dry_run=False, depth=0, chain=None, trigger=None, started_by=None) -> AutomationRun:
    org = auto.organization
    s = settings_for(org)
    run = AutomationRun(organization=org, number=num(org, "auto_run"), automation=auto, version=auto.version, dry_run=dry_run, trigger=trigger or auto.trigger,
                        record_type=rec.get("record_type", ""), record_id=str(rec.get("id", "")), record_label=rec.get("label", "")[:200],
                        inputs={k: str(v) for k, v in (rec.get("fields") or {}).items()}, depth=depth, chain=chain or [],
                        executor=(_n(started_by) if started_by else SERVICE_NAME), started_by=started_by,
                        dedupe_key="" if dry_run else f"{rec.get('record_type')}:{rec.get('id')}")
    block = _blocked(auto, dry_run)
    if block is None and depth > s.max_chain_depth:
        block = f"Chain depth {depth} is over the limit of {s.max_chain_depth}."
    if block is None and not dry_run and run.dedupe_key and AutomationRun.objects.filter(
            automation=auto, dedupe_key=run.dedupe_key, dry_run=False, created_at__gte=timezone.now() - timedelta(hours=auto.cooldown_hours)).exclude(
            status__in=["failed", "cancelled", "skipped"]).exists():
        block = "Already processed this record within the cooldown window (duplicate prevented)."
    if block:
        run.status, run.error = "cancelled", block[:500]
        run.save()
        return run
    if not matches(auto.conditions, rec.get("fields") or {}):
        run.status, run.steps = "skipped", [{"action": "conditions", "status": "not_met", "at": timezone.now().isoformat()}]
        run.save()
        return run
    run.status, run.started_at = "running", timezone.now()
    run.save()
    t0 = _time.monotonic()
    steps, affected, failed, waiting = [], [], 0, False
    for i, a in enumerate(auto.actions or []):
        act = ACTIONS.get(a.get("type"))
        name = f"{i + 1}. {act.label if act else a.get('type')}"
        if _time.monotonic() - t0 > auto.timeout_seconds:
            steps.append({"action": name, "status": "timed_out", "at": timezone.now().isoformat()})
            run.status = "timed_out"
            raise_exception(run, name, "The run exceeded its timeout.", True)
            break
        try:
            if act is None:
                raise DomainError("Unknown action.", code="bad_action")
            with transaction.atomic():
                out, aff = act.run(auto, run, rec, a.get("params") or {}, dry_run)
            steps.append({"action": name, "status": "would_run" if dry_run else "done", "output": out, "at": timezone.now().isoformat()})
            affected += aff
            if a.get("type") == "request_approval" and not dry_run:
                waiting = True
        except DomainError as e:
            failed += 1
            steps.append({"action": name, "status": "failed", "error": str(e), "at": timezone.now().isoformat()})
            if not dry_run:
                raise_exception(run, name, str(e), act.retry_safe if act else False, "high" if act and act.risk == "high" else "medium")
            if auto.failure_policy == "stop":
                break
    run.steps, run.affected = steps, affected
    run.ended_at = timezone.now()
    run.duration_ms = int((_time.monotonic() - t0) * 1000)
    if run.status != "timed_out":
        if failed and failed == len(steps):
            run.status = "failed"
        elif failed:
            run.status = "partial"
        elif waiting:
            run.status = "waiting_approval"
        else:
            run.status = "completed"
        run.error = next((x.get("error", "") for x in steps if x["status"] == "failed"), "")[:500]
    run.save()
    if not dry_run:
        Automation.objects.filter(pk=auto.pk).update(last_run_at=run.ended_at)
    return run


def records_for(auto: Automation, limit=None):
    t = auto.trigger or {}
    src = SOURCES.get(t.get("source") if t.get("type") == "event" else "schedule.tick")
    if src is None:
        return []
    out = []
    for r in src.fetch(auto.organization, {**src.params, **(t.get("params") or {})}):
        out.append(r)
        if len(out) >= (limit or auto.max_records_per_run):
            break
    return out


def dry_run(auto: Automation, by=None) -> dict:
    validate_definition(auto)
    sample = records_for(auto, limit=5) or [{"record_type": "sample", "id": "sample", "label": "Sample record", "fields": {}}]
    runs = [execute(auto, r, dry_run=True, started_by=by, trigger={"type": "dry_run"}) for r in sample]
    return {"sample": len(sample), "runs": [{"record": r.record_label, "status": r.get_status_display(), "steps": r.steps, "error": r.error} for r in runs],
            "approvals": [a for a in auto.actions if a.get("type") == "request_approval"],
            "notifications": [a for a in auto.actions if a.get("type") == "notify"], "note": "Dry run — nothing was sent, created or changed."}


def due(auto: Automation, now=None) -> bool:
    now = now or timezone.now()
    t = auto.trigger or {}
    if t.get("type") == "manual":
        return False
    if t.get("type") == "schedule":
        return auto.next_run_at is None or auto.next_run_at <= now
    return True  # event sources are polled each sweep; cooldown prevents duplicates


def next_time(auto: Automation, frm=None):
    frm = frm or timezone.now()
    every = ((auto.trigger or {}).get("params") or {}).get("every", "daily")
    return frm + {"hourly": timedelta(hours=1), "daily": timedelta(days=1), "weekly": timedelta(days=7)}[every]


def sweep(org) -> dict:
    out = {"runs": 0, "completed": 0, "failed": 0, "skipped": 0}
    svc = service_context(org)
    for auto in Automation.objects.filter(organization=org, status="active", stopped=False).select_related("owner"):
        if not due(auto):
            continue
        src = SOURCES.get((auto.trigger or {}).get("source")) if (auto.trigger or {}).get("type") == "event" else None
        try:
            if src is not None and not svc.has(src.permission):
                raise DomainError(f"The automation service role can't read {src.label}.", code="forbidden")
            recs = records_for(auto)
        except Exception as e:  # a source failure is an exception, never silence
            r = AutomationRun.objects.create(organization=org, number=num(org, "auto_run"), automation=auto, version=auto.version, status="failed",
                                             error=f"Trigger source failed: {e}"[:500], executor=SERVICE_NAME)
            raise_exception(r, "trigger", r.error, True, "high")
            out["failed"] += 1
            continue
        for rec in recs:
            r = execute(auto, rec)
            out["runs"] += 1
            key = "completed" if r.status in ("completed", "waiting_approval") else "failed" if r.status in ("failed", "partial", "timed_out") else "skipped"
            out[key] += 1
        if (auto.trigger or {}).get("type") == "schedule":
            Automation.objects.filter(pk=auto.pk).update(next_run_at=next_time(auto))
    now = timezone.now()
    for exc in AutomationException.objects.filter(organization=org, status="open", due_at__lt=now, escalated_at__isnull=True).select_related("automation"):
        exc.status, exc.escalated_at = "escalated", now
        exc.save(update_fields=["status", "escalated_at", "updated_at"])
        notify_admins(org, f"Automation exception {exc.number} is past its SLA", exc.reason, f"/ai/exceptions?open={exc.pk}")
    keep = now - timedelta(days=settings_for(org).request_retention_days)
    AIRequest.objects.filter(organization=org, created_at__lt=keep).update(prompt="[expired]", answer="[expired]")
    return out


def notify_admins(org, title, body, link):
    from apps.users.models import User

    for u in User.objects.filter(role_assignments__role__organization=org, role_assignments__role__key="ai-admin", role_assignments__is_active=True).distinct()[:10]:
        notify(u, "automation", title[:200], body=body[:400], link=link, module="ai", priority="important")


def retry(request, exc: AutomationException):
    if exc.status not in ("open", "escalated"):
        raise DomainError("Only open exceptions can be retried.", code="invalid_state", status_code=409)
    if not exc.retry_safe:
        raise DomainError("This step isn't safe to retry automatically (financial, security or external). Complete it manually and resolve the exception.",
                          code="unsafe_retry", status_code=409)
    run = exc.run
    if run.retries >= exc.automation.retry_limit:
        raise DomainError("The retry limit for this run has been reached.", code="retry_limit", status_code=409)
    rec = {"record_type": run.record_type, "id": run.record_id, "label": run.record_label, "fields": run.inputs}
    with transaction.atomic():
        run.retries += 1
        run.status = "retrying"
        run.save(update_fields=["retries", "status", "updated_at"])
        AutomationRun.objects.filter(pk=run.pk).update(dedupe_key="")  # the retry is the same work, not a duplicate
        new = execute(exc.automation, rec, started_by=request.user, trigger={"type": "retry", "of": run.number}, chain=run.chain, depth=run.depth)
        exc.status = "resolved" if new.status in ("completed", "waiting_approval") else "open"
        exc.resolution = f"Retried as {new.number}: {new.get_status_display()}"
        exc.save(update_fields=["status", "resolution", "updated_at"])
    record(request, "ai.exception.retried", category="data", module="ai", resource=exc, new={"run": new.number, "status": new.status})
    return new


# ---------------------------------------------------------------------------------------------------------------------
# Governance: versions, approval, lifecycle, emergency stop
# ---------------------------------------------------------------------------------------------------------------------
def snapshot(a: Automation) -> dict:
    return {f: getattr(a, f) for f in DEFINITION}


def auto_guard(ctx, request, a, to, data):
    if to == "approved":
        raise DomainError("Automations are approved through the approval inbox — submit it for review.", code="use_approval", status_code=409)
    if to in ("review", "active"):
        validate_definition(a, ctx)
    if to == "active":
        if a.approval_id is None or a.approval.status != "approved":
            if a.risk != "low":
                raise DomainError("Medium and high-risk automations need an approved version before activation.", code="approval_required", status_code=409)
        if a.stopped:
            raise DomainError("Lift the emergency stop first.", code="stopped", status_code=409)
        a.activated_by, a.activated_at = request.user, timezone.now()
        if (a.trigger or {}).get("type") == "schedule":
            a.next_run_at = next_time(a)


def auto_after(ctx, request, a, frm, to, data):
    if to == "review":
        from apps.workflows import engine

        req = engine.submit(request, "ai.automation", title=f"Automation {a.number} v{a.version}: {a.name}"[:160], description=a.purpose[:500],
                            resource_type="ai.automation", resource_id=str(a.pk), metadata={"risk": a.risk, "version": a.version,
                                                                                             "sod_exclude": [str(request.user.pk)]})
        a.approval = req
        a.save(update_fields=["approval", "updated_at"])
    if to == "active":
        AutomationVersion.objects.filter(automation=a, version=a.version).update(activated_at=timezone.now())
    if to in ("paused", "deprecated", "retired"):
        n = AutomationRun.objects.filter(automation=a, status__in=["queued", "waiting"]).update(status="cancelled", error=f"Automation {to}.")
        if n:
            ev(a, "runs_cancelled", f"{n} queued run(s) cancelled", request.user)


@on_decision("ai.automation")
def _auto_decided(req, outcome):
    if outcome in ("changes_requested", "resubmitted"):
        return
    a = Automation.objects.filter(pk=req.resource_id, approval_id=req.pk).first()
    if a is None or a.status != "review":
        return
    from apps.assurance.core import decider

    who = decider(req)
    if outcome == "approved":
        a.status, a.approved_by = "approved", who
        AutomationVersion.objects.update_or_create(automation=a, version=a.version, defaults={"snapshot": snapshot(a), "change_summary": a.change_summary or "Approved",
                                                                                              "author": req.requested_by, "approved_by": who})
    else:
        a.status = "draft"
    a.save(update_fields=["status", "approved_by", "updated_at"])
    ev(a, "status", f"Approval {outcome}", who, "review", a.status)


def auto_editable(ctx, a) -> bool:
    return a.status in ("draft", "paused")


def auto_edited(ctx, request, a, data, changed):
    if not changed:
        return
    validate_conditions(a.conditions)
    prev = AutomationVersion.objects.filter(automation=a, version=a.version).first()
    if prev and prev.approved_by_id:  # an approved definition changed → new version, approval again
        a.version += 1
        a.status = "draft"
        a.approval = None
    a.change_summary = str(data.get("change_summary") or ", ".join(changed))[:300]
    a.save()
    AutomationVersion.objects.update_or_create(automation=a, version=a.version, defaults={"snapshot": snapshot(a), "change_summary": a.change_summary,
                                                                                          "author": request.user})


def rollback(request, a: Automation, version: int):
    v = AutomationVersion.objects.filter(automation=a, version=version).first()
    if v is None or not v.approved_by_id:
        raise DomainError("Only an approved earlier version can be restored.", code="not_found", status_code=404)
    if a.status not in ("draft", "paused"):
        raise DomainError("Pause the automation before restoring a version.", code="invalid_state", status_code=409)
    with transaction.atomic():
        for f, val in v.snapshot.items():
            setattr(a, f, val)
        a.version = (a.versions.order_by("-version").values_list("version", flat=True).first() or a.version) + 1
        a.status, a.approval, a.change_summary = "draft", None, f"Restored from v{version}"
        a.save()
        AutomationVersion.objects.create(automation=a, version=a.version, snapshot=snapshot(a), change_summary=a.change_summary, author=request.user)
        ev(a, "rollback", f"Restored v{version} as v{a.version}", request.user)
    record(request, "ai.automation.rollback", category="config", module="ai", resource=a, new={"from": version, "to": a.version})
    return a


def emergency_stop(request, ctx, scope, target, reason) -> EmergencyStop:
    org = ctx.organization
    if not reason.strip():
        raise DomainError("Say why.", code="validation_error", details={"reason": ["Required."]})
    if scope not in dict(EmergencyStop.SCOPES):
        raise DomainError("Unknown scope.", code="validation_error")
    label = "Everything"
    runs = AutomationRun.objects.filter(organization=org, status__in=["queued", "running", "waiting", "retrying"])
    if scope == "automation":
        a = Automation.objects.filter(organization=org, pk=target).first()
        if a is None:
            raise DomainError("Not found.", code="not_found", status_code=404)
        a.stopped = True
        a.save(update_fields=["stopped", "updated_at"])
        runs, label = runs.filter(automation=a), f"{a.number} · {a.name}"
    elif scope == "category":
        runs, label = runs.filter(automation__category=target), f"Category {target}"
        Automation.objects.filter(organization=org, category=target).update(stopped=True)
    elif scope == "agent":
        ag = AIAgent.objects.filter(organization=org, pk=target).first()
        if ag is None:
            raise DomainError("Not found.", code="not_found", status_code=404)
        ag.stopped = True
        ag.save(update_fields=["stopped", "updated_at"])
        runs, label = runs.none(), f"{ag.number} · {ag.name}"
    elif scope == "model":
        m = AIModel.objects.filter(organization=org, pk=target).first()
        if m is None:
            raise DomainError("Not found.", code="not_found", status_code=404)
        runs, label = runs.none(), str(m)
    else:
        s = settings_for(org)
        s.emergency_stop = True
        s.save(update_fields=["emergency_stop", "updated_at"])
    n = runs.update(status="cancelled", error=f"Emergency stop: {reason[:200]}")
    stop = EmergencyStop.objects.create(organization=org, scope=scope, target=str(target or ""), target_label=label[:200], reason=reason[:500], stopped_by=request.user,
                                        affected_runs=n)
    record(request, "ai.emergency_stop", category="security", module="ai", new={"scope": scope, "target": label, "reason": reason[:200], "runs": n})
    notify_admins(org, f"Emergency stop: {label}", f"{_n(request.user)}: {reason}", "/ai/governance")
    return stop


def lift_stop(request, stop: EmergencyStop, recovery: str):
    if stop.lifted_at:
        raise DomainError("Already lifted.", code="invalid_state", status_code=409)
    if not recovery.strip():
        raise DomainError("Describe the recovery action.", code="validation_error", details={"recovery": ["Required."]})
    org = stop.organization
    if stop.scope == "automation":
        Automation.objects.filter(organization=org, pk=stop.target).update(stopped=False)
    elif stop.scope == "category":
        Automation.objects.filter(organization=org, category=stop.target).update(stopped=False)
    elif stop.scope == "agent":
        AIAgent.objects.filter(organization=org, pk=stop.target).update(stopped=False)
    elif stop.scope == "organization":
        AISettings.objects.filter(organization=org).update(emergency_stop=False)
    stop.lifted_by, stop.lifted_at, stop.recovery = request.user, timezone.now(), recovery[:500]
    stop.save()
    record(request, "ai.emergency_stop.lifted", category="security", module="ai", new={"scope": stop.scope, "target": stop.target_label, "recovery": recovery[:200]})
    return stop


@on_decision("ai.agent")
def _agent_decided(req, outcome):
    if outcome in ("changes_requested", "resubmitted"):
        return
    ag = AIAgent.objects.filter(pk=req.resource_id, approval_id=req.pk).first()
    if ag is None or ag.status != "review":
        return
    ag.status = "approved" if outcome == "approved" else "draft"
    ag.save(update_fields=["status", "updated_at"])
    ev(ag, "status", f"Approval {outcome}", None, "review", ag.status)


# ---------------------------------------------------------------------------------------------------------------------
# Process intelligence and AI-recommended automations
# ---------------------------------------------------------------------------------------------------------------------
def process_intelligence(ctx) -> dict:
    from apps.workflows.models import ApprovalRequest

    org = ctx.organization
    since = timezone.now() - timedelta(days=90)
    reqs = ApprovalRequest.objects.filter(organization=org, created_at__gte=since)
    decided = reqs.exclude(decided_at__isnull=True).annotate(h=F("decided_at") - F("created_at"))
    by_policy = []
    for row in decided.values("policy__name").annotate(n=Count("id"), avg=Avg("h")).order_by("-avg")[:10]:
        by_policy.append({"process": row["policy__name"], "decided": row["n"], "avg_hours": round(row["avg"].total_seconds() / 3600, 1) if row["avg"] else None})
    waiting = [{"process": r["policy__name"], "waiting": r["n"]} for r in reqs.filter(status="pending").values("policy__name").annotate(n=Count("id")).order_by("-n")[:8]]
    runs = AutomationRun.objects.filter(organization=org, dry_run=False, created_at__gte=since)
    autos = []
    for row in runs.values("automation__number", "automation__name").annotate(n=Count("id"), ok=Count("id", filter=Q(status__in=["completed", "waiting_approval"])),
                                                                             bad=Count("id", filter=Q(status__in=["failed", "partial", "timed_out"]))).order_by("-n")[:10]:
        autos.append({"automation": f"{row['automation__number']} · {row['automation__name']}", "runs": row["n"],
                      "success_pct": round(row["ok"] / row["n"] * 100, 1) if row["n"] else None, "failed": row["bad"]})
    tasks_saved = runs.filter(status__in=["completed", "waiting_approval"]).count()
    return {"approvals": by_policy, "waiting": waiting, "automations": autos, "completed_runs": tasks_saved,
            "basis": "Last 90 days. Cycle time = decision time − request time. A slow process is a signal to investigate, not a verdict."}


AUTOMATION_SUGGESTIONS = [
    ("legal.contract.expiring", "contract-renewal", "Automate contract renewal reminders", "Contracts are nearing expiry with no renewal automation."),
    ("workflows.approval.waiting", "approval-nudge", "Nudge approvals waiting more than 2 days", "Approvals are waiting longer than 48 hours."),
    ("projects.project.late", "project-escalation", "Escalate late projects", "Projects are late, at risk or blocked."),
    ("analytics.insight.new", "insight-triage", "Route new insights to their owners", "New analytics insights are waiting for review."),
    ("assurance.action.overdue", "audit-follow-up", "Follow up overdue audit actions", "Audit corrective actions are overdue."),
]


def suggest_automations(org) -> int:
    """AI-recommended automations: where the data shows recurring manual follow-up and no active automation covers it."""
    from .models import AutomationTemplate

    n = 0
    for source, tpl_key, title, why in AUTOMATION_SUGGESTIONS:
        if Automation.objects.filter(organization=org, trigger__source=source, status__in=["active", "approved", "review", "draft"]).exists():
            continue
        try:
            found = len(records_for(Automation(organization=org, trigger={"type": "event", "source": source}, max_records_per_run=20), limit=20))
        except Exception:
            continue
        if not found:
            continue
        tpl = AutomationTemplate.objects.filter(organization=org, name__icontains=title.split()[1]).first()
        _, created = AIRecommendation.objects.get_or_create(
            organization=org, dedupe_key=f"suggest:{source}", status="proposed",
            defaults={"number": num(org, "ai_rec"), "title": title, "module": "ai", "source": "process", "risk": "low", "confidence": "medium",
                      "rationale": f"Fact: {found} record(s) currently match “{SOURCES[source].label}”. {why} Inference: an automation could save repeated manual "
                                   f"follow-up. It would be created as a draft for review — nothing runs until it is approved and activated.",
                      "proposed_action": {"kind": "task", "title": f"Review the “{title}” automation", "template": str(tpl.pk) if tpl else ""}, "link": "/ai/templates"})
        n += int(created)
    return n


# ---------------------------------------------------------------------------------------------------------------------
# AI-assisted builder: describe → draft (labelled, for review)
# ---------------------------------------------------------------------------------------------------------------------
BUILDER_HINTS = [
    (("contract", "renewal", "expir"), {"type": "event", "source": "legal.contract.expiring", "params": {"days": 90}},
     [{"type": "create_task", "params": {"assign_to": "owner", "title": "Prepare renewal: {record}"}},
      {"type": "notify", "params": {"to": "owner", "title": "Contract ending in {days_left} days", "body": "{record}"}}]),
    (("stock", "inventory", "reorder"), {"type": "event", "source": "inventory.stock.low"},
     [{"type": "recommend", "params": {"title": "Reorder {record}", "module": "inventory"}}, {"type": "request_approval", "params": {"title": "Purchase request: {record}"}}]),
    (("project", "milestone", "late", "delay"), {"type": "event", "source": "projects.project.late"},
     [{"type": "notify", "params": {"to": "owner", "title": "Project needs attention: {record}"}}, {"type": "create_task", "params": {"assign_to": "owner"}}]),
    (("approval", "waiting", "pending"), {"type": "event", "source": "workflows.approval.waiting", "params": {"hours": 48}},
     [{"type": "notify", "params": {"to": "owner", "title": "Still waiting for approval: {record}"}}]),
    (("insight", "anomaly"), {"type": "event", "source": "analytics.insight.new"}, [{"type": "create_task", "params": {"assign_to": "owner", "title": "Review insight {record}"}}]),
    (("customer", "churn", "at risk"), {"type": "event", "source": "crm.customer.at_risk"}, [{"type": "recommend", "params": {"title": "Reach out: {record}", "module": "crm"}}]),
    (("every day", "daily", "every morning"), {"type": "schedule", "params": {"every": "daily"}}, [{"type": "ai_summary"}, {"type": "log"}]),
]


def builder_suggest(ctx, text: str) -> dict:
    started = _time.monotonic()
    t = (text or "").lower()
    block = screen(ctx, text, "builder")
    if block:
        return {"blocked": True, "answer": block}
    for words, trig, acts in BUILDER_HINTS:
        if any(w in t for w in words):
            src = SOURCES.get(trig.get("source", "schedule.tick"))
            if src is not None and not ctx.has(src.permission):
                return {"draft": None, "answer": f"That needs the “{src.label}” trigger, which reads records you can't see. Ask someone with access to "
                                                 f"{src.module} to build it, or pick a trigger you can use."}
            draft = {"name": text.strip()[:120].capitalize(), "trigger": trig, "conditions": {}, "actions": acts, "risk": max(
                (ACTIONS[a["type"]].risk for a in acts), key=["low", "medium", "high"].index)}
            _log(ctx.organization, "builder", ctx.user, text, f"Draft using {src.label if src else 'schedule'}", capability="automation_builder", started=started)
            return {"draft": draft, "explanation": [f"Trigger: {src.label if src else 'Scheduled'}", *[f"Action: {ACTIONS[a['type']].label}" for a in acts]],
                    "label": "AI-drafted — review every step. It is saved as a draft and cannot run until it is approved and activated."}
    _log(ctx.organization, "builder", ctx.user, text, "No match", capability="automation_builder", started=started)
    return {"draft": None, "answer": "I couldn't map that to a trigger. Pick one from the catalog: " + ", ".join(s.label for s in SOURCES.values())}


def usage(org, days=30) -> dict:
    since = timezone.now() - timedelta(days=days)
    qs = AIRequest.objects.filter(organization=org, created_at__gte=since)
    s = settings_for(org)
    return {"requests": qs.count(), "denied": qs.filter(denied=True).count(), "blocked": qs.exclude(blocked_reason="").count(),
            "cost": qs.aggregate(s=Sum("cost"))["s"] or Decimal(0), "tokens": qs.aggregate(s=Sum("tokens"))["s"] or 0,
            "avg_latency_ms": int(qs.aggregate(a=Avg("latency_ms"))["a"] or 0), "month_spend": month_spend(org), "budget": s.monthly_budget,
            "by_kind": list(qs.values("kind").annotate(n=Count("id"), cost=Sum("cost")).order_by("-n")),
            "by_user": [{"user": r["user__full_name"] or r["user__email"] or "Automation", "n": r["n"]} for r in
                        qs.values("user__full_name", "user__email").annotate(n=Count("id")).order_by("-n")[:10]],
            "feedback": {r["feedback"] or "none": r["n"] for r in qs.values("feedback").annotate(n=Count("id"))},
            "by_day": [{"t": r["d"].isoformat(), "v": str(r["n"])} for r in qs.extra(select={"d": "date(created_at)"}).values("d").annotate(n=Count("id")).order_by("d")]}
