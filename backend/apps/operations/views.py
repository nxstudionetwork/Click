"""Operations API (/api/v1/os/operations/*): control center, daily operations, work queue and work detail."""

from __future__ import annotations

from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance.views import FinView, _csv, _page

from . import core
from .models import ChecklistTemplate, Process, Sop, WorkItem

NAV = [
    ("overview", "Overview", [("home", "Control center", "/operations", None), ("daily", "Daily operations", "/operations/daily", "operations.overview.view"),
                              ("tower", "Control tower", "/operations/control-tower", "operations.overview.view")]),
    ("execution", "Execution", [("queue", "Work queue", "/operations/queue", "operations.task.view"), ("wo", "Work orders", "/operations/work-orders", "operations.task.view"),
                                ("field", "Field operations", "/operations/field", "operations.field.view"), ("capacity", "Capacity", "/operations/capacity", "operations.capacity.view")]),
    ("control", "Incidents & quality", [("incidents", "Incidents", "/operations/incidents", "operations.incident.view"),
                                        ("exceptions", "Exceptions", "/operations/exceptions", "operations.exception.view"),
                                        ("inspections", "Inspections & corrective actions", "/operations/inspections", "operations.quality.view")]),
    ("process", "Process", [("processes", "Processes & SOPs", "/operations/processes", "operations.process.view"),
                            ("plans", "Plans, launches & continuity", "/operations/plans", "operations.plan.view"),
                            ("improve", "Continuous improvement", "/operations/improvement", "operations.improvement.view")]),
    ("insight", "Insight", [("analytics", "Analytics & KPIs", "/operations/analytics", "operations.analytics.view")]),
    ("admin", "Administration", [("settings", "SLA rules & templates", "/operations/settings", "operations.settings.view")]),
]


def _allowed(ctx, perm):
    return perm is None or any(ctx.has(p) for p in perm.split("|"))


def _name(u):
    return (u.full_name or u.email) if u else None


def work_row(w: WorkItem):
    return {"id": str(w.pk), "number": w.number, "kind": w.kind, "kind_label": w.get_kind_display(), "operation_type": w.operation_type, "work_type": w.work_type,
            "title": w.title, "status": w.status, "status_label": w.get_status_display(), "priority": w.priority,
            "location": w.location.code if w.location_id else None, "location_name": w.location.name if w.location_id else None,
            "assignee": _name(w.assignee) or (str(w.partner) if w.partner_id else (str(w.team) if w.team_id else None)), "resource_type": w.resource_type,
            "owner": _name(w.owner), "due_at": w.due_at, "planned_start": w.planned_start, "planned_end": w.planned_end, "sla_due": w.sla_due, "sla_state": w.sla_state,
            "escalation_level": w.escalation_level, "customer_impact": w.customer_impact, "related": w.related_label or w.related_type, "created_at": w.created_at}


def work_qs(ctx):
    return core.scoped(ctx, WorkItem.objects.filter(organization=ctx.organization), "operations.task.view").select_related(
        "location", "assignee", "partner", "team", "owner")


class NavView(FinView):
    def get(self, request):
        ctx = self.authz
        return Response({"sections": [{"key": k, "label": lbl, "items": vis} for k, lbl, items in NAV
                                      if (vis := [{"key": a, "label": b, "path": c} for a, b, c, perm in items if _allowed(ctx, perm)])]})


class HomeView(FinView):
    def get(self, request):
        ctx = self.authz
        if not (ctx.has("operations.overview.view") or ctx.has("operations.task.view")):
            ctx.require("operations.overview.view")
        d = core.daily(ctx)
        w = work_qs(ctx).filter(status__in=core.OPEN)
        d["attention"] = []
        for label, qs, link in (("SLA breached", w.filter(sla_state="breached"), "/operations/queue?sla=breached"),
                                ("SLA at risk", w.filter(sla_state="at_risk"), "/operations/queue?sla=at_risk"),
                                ("Blocked", w.filter(status="blocked"), "/operations/queue?status=blocked"),
                                ("Overdue", w.filter(due_at__lt=timezone.now()), "/operations/queue?overdue=1")):
            n = qs.count()
            if n:
                d["attention"].append({"label": f"{n} {label.lower()}", "link": link, "tone": "warning"})
        if ctx.has("operations.analytics.view"):
            d["kpis"] = core.kpis(ctx.organization)
        if ctx.has("operations.capacity.view"):
            d["capacity_risks"] = [c for c in core.capacity(ctx.organization, timezone.localdate(), 3) if c["state"] in ("shortage", "warning")][:8]
        return Response(d)


class DailyView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("operations.overview.view")
        return Response(core.daily(ctx))


class TowerView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("operations.overview.view")
        return Response(core.control_tower(ctx))


class LookupsView(FinView):
    def get(self, request):
        ctx = self.authz
        if not any(ctx.has(c) for c in ("operations.task.view", "operations.overview.view", "operations.incident.view")):
            ctx.require("operations.task.view")
        from apps.access.models import OSAccount
        from apps.locations.models import Location
        from apps.organization.models import Team
        from apps.partners.models import Partner

        org = ctx.organization
        return Response({
            "locations": [{"id": str(x.pk), "name": f"{x.code} · {x.name}"} for x in Location.objects.filter(organization=org).exclude(
                status__in=["closed", "decommissioned", "archived"])[:1000]],
            "people": [{"id": str(a.user_id), "name": a.user.full_name or a.user.email} for a in OSAccount.objects.filter(
                organization=org, kind="employee", user__is_active=True).select_related("user")[:500]] if ctx.has("operations.task.assign") else [],
            "teams": [{"id": str(t.pk), "name": t.name} for t in Team.objects.filter(department__organization=org)[:300]] if hasattr(Team, "department") else [],
            "partners": [{"id": str(p.pk), "name": p.business_name} for p in Partner.objects.filter(status="active").order_by("business_name")[:300]]
            if ctx.has("operations.task.assign") else [],
            "processes": [{"id": str(p.pk), "name": f"{p.code} v{p.version} · {p.name}"} for p in Process.objects.filter(organization=org, status="approved")],
            "sops": [{"id": str(s.pk), "name": f"{s.code} v{s.version} · {s.name}"} for s in Sop.objects.filter(organization=org, status="approved")],
            "checklists": [{"id": str(c.pk), "name": f"{c.name} ({c.get_kind_display()})"} for c in ChecklistTemplate.objects.filter(organization=org, is_active=True)],
            "operation_types": [{"value": t, "label": t.replace("_", " ").capitalize()} for t in core.OP_TYPES]})


class WorkView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("operations.task.view")
        p = request.query_params
        qs = work_qs(ctx)
        for f in ("status", "priority", "kind", "operation_type", "service"):
            if v := p.get(f):
                qs = qs.filter(**{f: v})
        if v := p.get("sla"):
            qs = qs.filter(sla_state=v, status__in=core.OPEN)
        if v := p.get("location"):
            qs = qs.filter(location_id=v)
        if p.get("overdue"):
            qs = qs.filter(status__in=core.OPEN, due_at__lt=timezone.now())
        if p.get("mine"):
            qs = qs.filter(Q(assignee=ctx.user) | Q(owner=ctx.user))
        if p.get("open"):
            qs = qs.filter(status__in=core.OPEN)
        if q := p.get("q", "").strip():
            qs = qs.filter(Q(number__iexact=q) | Q(title__icontains=q) | Q(related_label__icontains=q))
        if p.get("export") == "csv":
            ctx.require("operations.task.export")
            record(request, "operations.work.export", category="export", module="operations")
            return _csv([work_row(w) for w in qs[:20000]], "operations-work")
        return _page(self, qs, work_row)

    def post(self, request):
        return Response(work_row(core.create_work(request, self.authz, request.data)), status=status.HTTP_201_CREATED)


class WorkDetailView(FinView):
    def _get(self, pk):
        ctx = self.authz
        ctx.require("operations.task.view")
        return core.get(work_qs(ctx), pk)

    def get(self, request, pk, action=None):
        w = self._get(pk)
        return Response({**work_row(w), "instructions": w.instructions, "service": w.service, "branch": w.branch.code if w.branch_id else None,
                         "process": f"{w.process.code} v{w.process_version}" if w.process_id else None, "sop": f"{w.sop.code} v{w.sop.version}" if w.sop_id else None,
                         "sop_steps": w.sop.steps if w.sop_id else None, "checklist": w.checklist, "evidence": w.evidence, "evidence_intact": core.evidence_intact(w),
                         "quality_result": w.quality_result, "result": w.result, "blocked_reason": w.blocked_reason, "breach_reason": w.breach_reason,
                         "started_at": w.started_at, "completed_at": w.completed_at, "cost_reference": w.cost_reference, "materials_reference": w.materials_reference,
                         "asset_reference": w.asset_reference, "related_type": w.related_type, "related_id": w.related_id,
                         "depends_on": [{"id": str(x.pk), "number": x.number, "status": x.status} for x in w.depends_on.all()],
                         "next": sorted(WorkItem.FLOW.get(w.status, set())),
                         "events": [{"at": e.created_at, "kind": e.kind, "summary": e.summary, "by": _name(e.actor)} for e in w.events.select_related("actor")],
                         "exceptions": [{"number": e.number, "kind": e.kind, "status": e.status} for e in w.exceptions.all()]})

    def post(self, request, pk, action=None):
        ctx, w, d = self.authz, self._get(pk), request.data
        if action == "assign":
            return Response(work_row(core.assign(request, ctx, w, d)))
        if action == "status":
            return Response(work_row(core.transition(request, ctx, w, str(d.get("to") or ""), str(d.get("note") or ""))))
        if action == "checklist":
            return Response({"checklist": core.check_item(request, ctx, w, str(d.get("key")), str(d.get("status")), str(d.get("note") or ""),
                                                          str(d.get("evidence_ref") or "")).checklist})
        if action == "evidence":
            return Response(core.add_evidence(request, ctx, w, d), status=status.HTTP_201_CREATED)
        if action == "quality":
            ctx.require("operations.quality.manage")
            if d.get("result") not in ("pass", "fail", "rework"):
                raise DomainError("Choose pass, fail or rework.", code="validation_error")
            w.quality_result = d["result"]
            w.save(update_fields=["quality_result", "updated_at"])
            core.log(w, "quality", f"Quality: {w.quality_result}", request.user)
            if d["result"] != "pass":
                core.raise_exception(request, ctx.organization, "quality", f"{w.number}: quality {d['result']}", work=w, priority=w.priority, actor=request.user,
                                     cause=str(d.get("note") or ""))
            return Response(work_row(w))
        raise DomainError("Unknown action.", code="not_found", status_code=404)
