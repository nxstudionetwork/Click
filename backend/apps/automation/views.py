"""AI & Automation API (/api/v1/os/ai/*): overview, assistant and AI analyst (with safety controls and usage logging),
agents, recommendations (accept → task / approval), the automation catalog, AI-assisted builder, dry run, manual run,
rollback, exception retry, emergency stop and lift, process intelligence, usage and cost, settings and jobs.
Registers are served under r/<kind>."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.db.models import Count
from django.utils import timezone
from rest_framework.response import Response

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance.views import FinView

from . import core
from .models import AIAgent, AIRecommendation, AIRequest, Automation, AutomationRun, AutomationTemplate, EmergencyStop
from .regs import REGISTRY

P = "/ai"
NAV = [
    ("assist", "Assistant", [("home", "Overview", P, None), ("assistant", "Ask Business OS", f"{P}/assistant", "ai.assistant.view"),
                             ("analyst", "AI analyst", f"{P}/analyst", "ai.assistant.view"), ("agents", "Agents", f"{P}/agents", "ai.agent.view"),
                             ("recommendations", "Recommendations", f"{P}/recommendations", "ai.recommendation.view")]),
    ("automate", "Automation", [("automations", "Automations", f"{P}/automations", "ai.automation.view"),
                                ("builder", "Builder", f"{P}/builder", "ai.automation.create"), ("templates", "Templates", f"{P}/templates", "ai.automation.view"),
                                ("runs", "Runs", f"{P}/runs", "ai.run.view"), ("exceptions", "Exceptions", f"{P}/exceptions", "ai.run.view"),
                                ("process", "Process intelligence", f"{P}/process", "ai.automation.view")]),
    ("govern", "Governance", [("governance", "Control center", f"{P}/governance", "ai.governance.view|ai.emergency.view"),
                              ("models", "Models & providers", f"{P}/models", "ai.model.view"), ("evaluations", "Evaluations", f"{P}/evaluations",
                                                                                                  "ai.governance.view"),
                              ("incidents", "Incidents", f"{P}/incidents", "ai.assistant.view"), ("requests", "Request log", f"{P}/requests", "ai.assistant.view"),
                              ("usage", "Usage & cost", f"{P}/usage", "ai.usage.view"), ("settings", "Settings", f"{P}/settings", "ai.settings.view")]),
]
SETTINGS_FIELDS = ("ai_enabled", "automation_enabled", "max_runs_per_hour", "max_chain_depth", "monthly_budget", "redact_prompts", "request_retention_days",
                   "assistant_rate_per_hour", "disabled_tools")
LIMITS = {"max_runs_per_hour": (1, 10000), "max_chain_depth": (0, 10), "request_retention_days": (7, 3650), "assistant_rate_per_hour": (1, 1000)}


def _allowed(ctx, perm):
    return perm is None or any(ctx.has(p) for p in perm.split("|"))


def _any(ctx, *perms):
    if not any(ctx.has(p) for p in perms):
        raise DomainError("You don't have access to this.", code="permission_denied", status_code=403)


def _get(ctx, kind, pk):
    return REGISTRY.get(ctx, REGISTRY.kind(kind), pk)


def _n(u):
    return (u.full_name or u.email) if u else None


def _run_json(r: AutomationRun):
    return {"id": str(r.pk), "number": r.number, "status": r.status, "statusLabel": r.get_status_display(), "record": r.record_label, "steps": r.steps,
            "error": r.error, "dryRun": r.dry_run, "affected": r.affected}


class NavView(FinView):
    def get(self, request):
        ctx = self.authz
        return Response({"sections": [{"key": k, "label": lbl, "items": vis} for k, lbl, items in NAV
                                      if (vis := [{"key": a, "label": b, "path": c} for a, b, c, perm in items if _allowed(ctx, perm)])]})


class HomeView(FinView):
    def get(self, request):
        ctx = self.authz
        org = ctx.organization
        s = core.settings_for(org)
        out = {"aiEnabled": s.ai_enabled, "automationEnabled": s.automation_enabled, "emergency": bool(core.stopped(org, "organization")),
               "model": str(core.active_model(org) or "Built-in")}
        if ctx.has("ai.automation.view"):
            out["automations"] = dict(Automation.objects.filter(organization=org).values_list("status").annotate(n=Count("id")))
        if ctx.has("ai.run.view"):
            day = timezone.now() - timedelta(days=1)
            runs = REGISTRY.qs(ctx, REGISTRY.kind("runs")).filter(created_at__gte=day, dry_run=False)
            out["runs24h"] = dict(runs.values_list("status").annotate(n=Count("id")))
            out["openExceptions"] = REGISTRY.qs(ctx, REGISTRY.kind("exceptions")).filter(status__in=["open", "escalated"]).count()
        if ctx.has("ai.recommendation.view"):
            out["recommendations"] = REGISTRY.qs(ctx, REGISTRY.kind("recommendations")).filter(status="proposed").count()
        if ctx.has("ai.usage.view"):
            u = core.usage(org, 30)
            out["usage"] = {"requests": u["requests"], "cost": str(u["cost"]), "budget": str(u["budget"]), "monthSpend": str(u["month_spend"]),
                            "blocked": u["blocked"], "denied": u["denied"]}
        mine = AIRequest.objects.filter(organization=org, user=request.user)[:5]
        out["myRecent"] = [{"id": str(r.pk), "number": r.number, "prompt": r.prompt[:120], "kind": r.get_kind_display(), "at": r.created_at.isoformat()} for r in mine]
        out["principles"] = ["Answers use your access — nothing you can't see.", "Agents act with their own role, limited to what you may do too.",
                             "AI proposes; people decide. Recommendations become tasks or approvals.", "Every request and run is logged.",
                             "Anything can be stopped immediately."]
        return Response(out)


class AssistantView(FinView):
    def post(self, request):
        ctx = self.authz
        out = core.assistant(ctx, str(request.data.get("question") or ""))
        record(request, "ai.query", category="data", module="ai", outcome="denied" if out.get("denied") or out.get("blocked") else "success",
               new={"request": out.get("number"), "tool": out.get("tool", "")})
        return Response(out)


class AnalystView(FinView):
    def post(self, request):
        ctx = self.authz
        ctx.require("ai.assistant.view")
        out = core.analyst(ctx, str(request.data.get("question") or ""))
        return Response(out)


class AgentRunView(FinView):
    def post(self, request, pk):
        ctx = self.authz
        ctx.require("ai.agent.use")
        ag = _get(ctx, "agents", pk)
        out = core.run_agent(ctx, ag, str(request.data.get("goal") or ""))
        record(request, "ai.agent.invoked", category="data", module="ai", resource=ag, new={"request": out.get("request")})
        return Response(out)


class RecommendationAcceptView(FinView):
    def post(self, request, pk):
        ctx = self.authz
        ctx.require("ai.recommendation.view")
        rec = _get(ctx, "recommendations", pk)
        rec = core.accept_recommendation(request, ctx, rec, str(request.data.get("note") or ""))
        return Response({"status": rec.status, "task": str(rec.task_id) if rec.task_id else None,
                         "approval": str(rec.approval_id) if rec.approval_id else None})


class CatalogView(FinView):
    """What automations may be built from: trigger sources (only those you can see), actions and condition operators."""

    def get(self, request):
        ctx = self.authz
        ctx.require("ai.automation.view")
        return Response({"sources": [{"key": s.key, "label": s.label, "module": s.module, "fields": list(s.fields), "params": s.params}
                                     for s in core.SOURCES.values() if ctx.has(s.permission)],
                         "schedules": ["hourly", "daily", "weekly"],
                         "actions": [{"key": a.key, "label": a.label, "risk": a.risk, "retrySafe": a.retry_safe, "params": list(a.params)} for a in core.ACTIONS.values()],
                         "operators": list(core.OPS), "recipients": ["owner", "automation_owner", "role:<role key>", "<user id>"],
                         "placeholders": ["{record}", "{days_left}"]})


class BuilderView(FinView):
    def post(self, request):
        ctx = self.authz
        ctx.require("ai.automation.create")
        return Response(core.builder_suggest(ctx, str(request.data.get("text") or "")[:300]))


class FromTemplateView(FinView):
    def post(self, request, pk):
        ctx = self.authz
        ctx.require("ai.automation.create")
        t = AutomationTemplate.objects.filter(organization=ctx.organization, pk=pk, status="active").first()
        if t is None:
            raise DomainError("Template not found.", code="not_found", status_code=404)
        a = Automation(organization=ctx.organization, number=core.num(ctx.organization, "auto"), name=str(request.data.get("name") or t.name)[:200],
                       purpose=t.description or t.name, category=t.category, owner=request.user, template=t, trigger=t.trigger, conditions=t.conditions,
                       actions=t.actions, risk=t.risk)
        core.validate_definition(a, ctx)
        a.save()
        core.AutomationVersion.objects.create(automation=a, version=1, snapshot=core.snapshot(a), change_summary=f"Created from template {t.number}",
                                              author=request.user)
        record(request, "ai.automation.created", category="config", module="ai", resource=a, new={"template": t.number})
        return Response({"id": str(a.pk), "number": a.number, "status": a.status}, status=201)


class AutomationActionView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        a = _get(ctx, "automations", pk)
        if action == "dry-run":
            _any(ctx, "ai.automation.create", "ai.automation.edit")
            return Response(core.dry_run(a, request.user))
        if action == "run":
            ctx.require("ai.automation.view")
            if not (a.owner_id == request.user.pk or ctx.has("ai.automation.configure")):
                raise DomainError("Only the owner or an automation administrator can run it now.", code="forbidden", status_code=403)
            if a.status != "active":
                raise DomainError("Only active automations run. Use a dry run to test a draft.", code="invalid_state", status_code=409)
            recs = core.records_for(a) or ([{"record_type": "manual", "id": timezone.now().strftime("%Y%m%d%H%M%S"), "label": "Manual run", "fields": {}}]
                                           if (a.trigger or {}).get("type") != "event" else [])
            runs = [core.execute(a, r, started_by=request.user, trigger={"type": "manual", "by": _n(request.user)}) for r in recs]
            record(request, "ai.automation.run", category="data", module="ai", resource=a, new={"runs": len(runs)})
            return Response({"runs": [_run_json(r) for r in runs], "matched": len(recs)})
        if action == "rollback":
            ctx.require("ai.automation.edit")
            try:
                version = int(request.data.get("version"))
            except (TypeError, ValueError):
                raise DomainError("Choose a version.", code="validation_error", details={"version": ["Required."]})
            a = core.rollback(request, a, version)
            return Response({"version": a.version, "status": a.status})
        raise DomainError("Unknown action.", code="not_found", status_code=404)


class ExceptionRetryView(FinView):
    def post(self, request, pk):
        ctx = self.authz
        exc = _get(ctx, "exceptions", pk)
        if not (exc.owner_id == request.user.pk or ctx.has("ai.run.manage")):
            raise DomainError("Only the exception owner or a run manager can retry.", code="forbidden", status_code=403)
        return Response(_run_json(core.retry(request, exc)))


class EmergencyView(FinView):
    def get(self, request):
        ctx = self.authz
        _any(ctx, "ai.emergency.view", "ai.governance.view")
        org = ctx.organization
        active = EmergencyStop.objects.filter(organization=org, lifted_at__isnull=True)
        return Response({"organizationStopped": active.filter(scope="organization").exists(),
                         "active": [{"id": str(s.pk), "scope": s.scope, "scopeLabel": s.get_scope_display(), "target": s.target_label, "reason": s.reason,
                                     "by": _n(s.stopped_by), "at": s.created_at.isoformat(), "runs": s.affected_runs} for s in active],
                         "automations": [{"id": str(a.pk), "label": f"{a.number} · {a.name}"} for a in Automation.objects.filter(organization=org).exclude(
                             status="retired")[:200]],
                         "agents": [{"id": str(a.pk), "label": f"{a.number} · {a.name}"} for a in AIAgent.objects.filter(organization=org).exclude(status="retired")],
                         "categories": sorted(set(Automation.objects.filter(organization=org).values_list("category", flat=True))),
                         "models": [{"id": str(m.pk), "label": str(m)} for m in core.AIModel.objects.filter(organization=org).exclude(status="retired")]})

    def post(self, request):
        ctx = self.authz
        ctx.require("ai.emergency.manage")
        d = request.data
        s = core.emergency_stop(request, ctx, str(d.get("scope") or ""), str(d.get("target") or ""), str(d.get("reason") or ""))
        return Response({"id": str(s.pk), "runsCancelled": s.affected_runs, "target": s.target_label}, status=201)


class LiftStopView(FinView):
    def post(self, request, pk):
        ctx = self.authz
        ctx.require("ai.emergency.manage")
        s = EmergencyStop.objects.filter(organization=ctx.organization, pk=pk).first()
        if s is None:
            raise DomainError("Not found.", code="not_found", status_code=404)
        core.lift_stop(request, s, str(request.data.get("recovery") or ""))
        return Response({"lifted": True})


class ProcessView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("ai.automation.view")
        return Response(core.process_intelligence(ctx))

    def post(self, request):
        ctx = self.authz
        ctx.require("ai.automation.configure")
        return Response({"created": core.suggest_automations(ctx.organization)})


class UsageView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("ai.usage.view")
        try:
            days = max(1, min(365, int(request.query_params.get("days") or 30)))
        except ValueError:
            days = 30
        u = core.usage(ctx.organization, days)
        u = {**u, "cost": str(u["cost"]), "month_spend": str(u["month_spend"]), "budget": str(u["budget"]),
             "by_kind": [{**r, "cost": str(r["cost"] or 0)} for r in u["by_kind"]]}
        if not ctx.has("ai.governance.view"):
            u.pop("by_user")  # who asked what is governance information
        return Response(u)


class SettingsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("ai.settings.view")
        s = core.settings_for(ctx.organization)
        from apps.workspace import ai as ai_mod

        return Response({**{f: (str(getattr(s, f)) if f == "monthly_budget" else getattr(s, f)) for f in SETTINGS_FIELDS},
                         "tools": [{"key": t.key, "label": t.label, "permission": t.permission} for t in (*ai_mod.EXTRA_TOOLS, *ai_mod.TOOLS)]})

    def patch(self, request):
        ctx = self.authz
        ctx.require("ai.settings.configure")
        s = core.settings_for(ctx.organization)
        old = {}
        for f in SETTINGS_FIELDS:
            if f not in request.data:
                continue
            v = request.data[f]
            try:
                if f in ("ai_enabled", "automation_enabled", "redact_prompts"):
                    v = v in (True, "true", 1, "1")
                elif f in LIMITS:
                    v = int(v)
                    assert LIMITS[f][0] <= v <= LIMITS[f][1]
                elif f == "monthly_budget":
                    v = Decimal(str(v))
                    assert Decimal(0) <= v <= Decimal(10 ** 9)
                elif f == "disabled_tools":
                    assert isinstance(v, list) and all(isinstance(x, str) for x in v)
            except (AssertionError, ValueError, TypeError, InvalidOperation):
                raise DomainError("Invalid value.", code="validation_error", details={f: ["Invalid value."]})
            old[f] = str(getattr(s, f))
            setattr(s, f, v)
        s.save()
        record(request, "ai.settings.updated", category="config", module="ai", old=old, new={k: str(getattr(s, k)) for k in old})
        return self.get(request)


class JobsView(FinView):
    def post(self, request):
        ctx = self.authz
        ctx.require("ai.settings.configure")
        out = run_jobs(ctx.organization)
        record(request, "ai.jobs.run", category="config", module="ai", new={k: str(v)[:100] for k, v in out.items()})
        return Response(out)


def run_jobs(org) -> dict:
    expired = AIRecommendation.objects.filter(organization=org, status="proposed", created_at__lt=timezone.now() - timedelta(days=30)).update(status="expired")
    return {"sweep": core.sweep(org), "suggestions": core.suggest_automations(org), "expired": expired}
