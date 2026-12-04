"""Operations API: incidents, exceptions, corrective actions, processes / SOPs, capacity, plans, improvement, analytics, settings."""

from __future__ import annotations

from datetime import date as Date
from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance.views import FinView, _page

from . import core
from .models import (CapacitySlot, ChecklistTemplate, CorrectiveAction, Improvement, Incident, Kpi, OperatingPlan, OpsException, Process, SlaRule, Sop, WorkItem)


def _name(u):
    return (u.full_name or u.email) if u else None


def inc_row(i: Incident):
    return {"id": str(i.pk), "number": i.number, "title": i.title, "category": i.category, "category_label": i.get_category_display(), "severity": i.severity,
            "status": i.status, "location": i.location.code if i.location_id else None, "owner": _name(i.owner), "commander": _name(i.commander),
            "customer_impact": i.customer_impact, "partner_impact": i.partner_impact, "detected_at": i.detected_at, "resolved_at": i.resolved_at,
            "next": sorted(Incident.FLOW.get(i.status, set()))}


class IncidentsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("operations.incident.view")
        qs = Incident.objects.filter(organization=ctx.organization).filter(ctx.scope("operations.incident.view").q(unit="org_unit", owner="owner")).select_related(
            "location", "owner", "commander")
        for f in ("status", "severity", "category"):
            if v := request.query_params.get(f):
                qs = qs.filter(**{f: v})
        if request.query_params.get("open"):
            qs = qs.exclude(status__in=["closed", "reviewed"])
        return _page(self, qs, inc_row)

    def post(self, request):
        return Response(inc_row(core.create_incident(request, self.authz, request.data)), status=status.HTTP_201_CREATED)


class IncidentDetailView(FinView):
    def _get(self, pk):
        ctx = self.authz
        ctx.require("operations.incident.view")
        return core.get(Incident.objects.filter(organization=ctx.organization).filter(ctx.scope("operations.incident.view").q(unit="org_unit", owner="owner")), pk)

    def get(self, request, pk, action=None):
        i = self._get(pk)
        return Response({**inc_row(i), "description": i.description, "impact": i.impact, "service": i.service, "partner": str(i.partner) if i.partner_id else None,
                         "reviewer": _name(i.reviewer), "teams": i.teams, "timeline": i.timeline, "resolution": i.resolution, "root_cause": i.root_cause,
                         "support_ticket": i.support_ticket, "closed_at": i.closed_at,
                         "actions": [{"id": str(c.pk), "number": c.number, "kind": c.kind, "action": c.action, "status": c.status, "due_on": c.due_on, "owner": _name(c.owner)}
                                     for c in CorrectiveAction.objects.filter(source_type="incident", source_id=str(i.pk)).select_related("owner")]})

    def post(self, request, pk, action=None):
        ctx, i, d = self.authz, self._get(pk), request.data
        if action == "step":
            return Response(inc_row(core.incident_step(request, ctx, i, str(d.get("to") or ""), d)))
        if action == "note":
            ctx.require("operations.incident.edit")
            if not str(d.get("entry") or "").strip():
                raise DomainError("Write the update.", code="validation_error")
            i.timeline = [*i.timeline, {"at": timezone.now().isoformat(), "by": str(request.user), "entry": str(d["entry"])[:1000]}]
            i.save(update_fields=["timeline", "updated_at"])
            return Response({"timeline": i.timeline})
        if action == "root_cause":
            ctx.require("operations.incident.manage")
            if d.get("method") not in ("5_whys", "fishbone", "pareto", "other") or not str(d.get("root") or "").strip():
                raise DomainError("Choose the method and record the root cause.", code="validation_error")
            i.root_cause = {k: d.get(k) for k in ("method", "problem", "immediate", "contributing", "root", "evidence") if d.get(k) not in (None, "")}
            i.save(update_fields=["root_cause", "updated_at"])
            record(request, "operations.incident.root_cause", category="data", module="operations", resource=i)
            return Response({"root_cause": i.root_cause})
        if action == "capa":
            return Response({"id": str(core.create_capa(request, ctx, {**d, "source_type": "incident", "source_id": str(i.pk), "source_label": i.number}).pk)},
                            status=status.HTTP_201_CREATED)
        raise DomainError("Unknown action.", code="not_found", status_code=404)


def exc_row(e: OpsException):
    return {"id": str(e.pk), "number": e.number, "kind": e.kind, "kind_label": e.get_kind_display(), "title": e.title, "priority": e.priority, "status": e.status,
            "cause": e.cause, "action": e.action, "resolution": e.resolution, "deadline": e.deadline, "owner": _name(e.owner), "work": e.work.number if e.work_id else None,
            "location": e.location.code if e.location_id else None, "approval_id": str(e.approval_id) if e.approval_id else None, "at": e.created_at}


class ExceptionsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("operations.exception.view")
        qs = OpsException.objects.filter(organization=ctx.organization).filter(ctx.scope("operations.exception.view").q(unit="org_unit", owner="owner")).select_related(
            "work", "location", "owner")
        if v := request.query_params.get("status"):
            qs = qs.filter(status=v)
        return _page(self, qs, exc_row)

    def post(self, request):
        ctx, d = self.authz, request.data
        ctx.require("operations.exception.manage")
        if d.get("kind") not in dict(OpsException.KINDS) or not str(d.get("title") or "").strip():
            raise DomainError("Choose the kind and give a title.", code="validation_error")
        e = core.raise_exception(request, ctx.organization, d["kind"], str(d["title"]), priority=d.get("priority") or "medium", cause=str(d.get("cause") or ""),
                                 actor=request.user, owner=None)
        return Response(exc_row(e), status=status.HTTP_201_CREATED)


class ExceptionDetailView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        e = core.get(OpsException.objects.filter(organization=ctx.organization), pk)
        if action == "resolve":
            return Response(exc_row(core.resolve_exception(request, ctx, e, str(request.data.get("resolution") or ""))))
        if action == "action":
            ctx.require("operations.exception.manage")
            e.action, e.status = str(request.data.get("action") or "")[:5000], "actioned"
            e.owner_id = request.data.get("owner_id") or e.owner_id
            e.save()
            return Response(exc_row(e))
        raise DomainError("Unknown action.", code="not_found", status_code=404)


class CapaView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("operations.quality.view")
        qs = CorrectiveAction.objects.filter(organization=ctx.organization).select_related("owner", "verified_by")
        if v := request.query_params.get("status"):
            qs = qs.filter(status=v)
        insp = WorkItem.objects.filter(organization=ctx.organization, kind="inspection").select_related("location", "assignee")[:50]
        resp = _page(self, qs, lambda c: {"id": str(c.pk), "number": c.number, "kind": c.kind, "source": f"{c.source_type} {c.source_label}", "action": c.action,
                                          "owner": _name(c.owner), "due_on": c.due_on, "status": c.status, "overdue": c.status in ("open", "in_progress") and c.due_on < timezone.localdate(),
                                          "verified_by": _name(c.verified_by), "evidence": c.evidence})
        resp.data["inspections"] = [{"id": str(w.pk), "number": w.number, "title": w.title, "location": w.location.code if w.location_id else None, "status": w.status,
                                     "quality": w.quality_result, "due_at": w.due_at, "inspector": _name(w.assignee)} for w in insp]
        return resp

    def post(self, request, pk=None, action=None):
        ctx = self.authz
        if pk is None:
            return Response({"id": str(core.create_capa(request, ctx, request.data).pk)}, status=status.HTTP_201_CREATED)
        c = core.get(CorrectiveAction.objects.filter(organization=ctx.organization), pk)
        c = core.capa_step(request, ctx, c, action, request.data)
        return Response({"id": str(c.pk), "status": c.status})


class ProcessesView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("operations.process.view")
        org = ctx.organization
        procs = Process.objects.filter(organization=org).select_related("owner")
        compliance = {r["process_id"]: r for r in WorkItem.objects.filter(organization=org, process__isnull=False, completed_at__isnull=False).values("process_id").annotate(
            n=Count("pk"), late=Count("pk", filter=Q(sla_state="breached")), failed=Count("pk", filter=Q(status="failed")))}
        return Response({"processes": [{"id": str(p.pk), "code": p.code, "version": p.version, "name": p.name, "status": p.status, "maturity": p.maturity, "steps": p.steps,
                                        "trigger": p.trigger, "owner": _name(p.owner), "effective_from": p.effective_from, "review_on": p.review_on,
                                        "change_reason": p.change_reason, "executions": compliance.get(p.pk, {}).get("n", 0),
                                        "late": compliance.get(p.pk, {}).get("late", 0), "failed": compliance.get(p.pk, {}).get("failed", 0)} for p in procs],
                         "sops": [{"id": str(s.pk), "code": s.code, "version": s.version, "name": s.name, "status": s.status, "steps": s.steps, "safety_notes": s.safety_notes,
                                   "review_on": s.review_on, "overdue_review": bool(s.review_on and s.review_on < timezone.localdate() and s.status == "approved"),
                                   "process": s.process.code if s.process_id else None} for s in Sop.objects.filter(organization=org).select_related("process")],
                         "checklists": [{"id": str(c.pk), "code": c.code, "name": c.name, "kind": c.kind, "items": c.items} for c in ChecklistTemplate.objects.filter(organization=org)]})

    def post(self, request):
        ctx, d = self.authz, request.data
        what = d.get("what") or "process"
        if what == "checklist":
            ctx.require("operations.process.manage")
            if not d.get("code") or not d.get("items") or d.get("kind") not in dict(ChecklistTemplate.KINDS):
                raise DomainError("Code, kind and items are required.", code="validation_error")
            c, _ = ChecklistTemplate.objects.update_or_create(organization=ctx.organization, code=str(d["code"]).upper()[:30], defaults={
                "name": str(d.get("name") or d["code"])[:150], "kind": d["kind"], "items": d["items"]})
            record(request, "operations.checklist.saved", category="config", module="operations", resource=c)
            return Response({"id": str(c.pk)}, status=status.HTTP_201_CREATED)
        model = Process if what == "process" else Sop
        if not str(d.get("code") or "").strip():
            raise DomainError("Give a code.", code="validation_error", details={"code": ["Required."]})
        obj = core.new_version(request, ctx, model, str(d["code"]), d)
        return Response({"id": str(obj.pk), "version": obj.version, "status": obj.status}, status=status.HTTP_201_CREATED)


class CapacityView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("operations.capacity.view")
        start = Date.fromisoformat(request.query_params.get("from") or timezone.localdate().isoformat())
        rows = core.capacity(ctx.organization, start, int(request.query_params.get("days") or 7))
        return Response({"results": rows, "summary": {s: sum(1 for r in rows if r["state"] == s) for s in ("shortage", "warning", "underused", "ok")},
                         "note": "Partner and employee capacity are kept separate. Workforce availability comes from HR / Operations; stock capacity from Inventory."})

    def post(self, request):
        ctx, d = self.authz, request.data
        ctx.require("operations.capacity.manage")
        from apps.locations.models import Location

        loc = core.get(Location.objects.filter(organization=ctx.organization), d.get("location_id"))
        try:
            avail = int(d.get("available"))
        except (TypeError, ValueError):
            raise DomainError("Enter the available capacity.", code="validation_error", details={"available": ["Required."]})
        c, _ = CapacitySlot.objects.update_or_create(organization=ctx.organization, location=loc, service=str(d.get("service") or "")[:30],
                                                     resource_type=d.get("resource_type") or "employee", date=d.get("date") or timezone.localdate(),
                                                     defaults={"unit": str(d.get("unit") or "orders")[:20], "available": max(avail, 0), "reserved": int(d.get("reserved") or 0),
                                                               "used": int(d.get("used") or 0),
                                                               "expected_demand": int(d["expected_demand"]) if d.get("expected_demand") not in (None, "") else None,
                                                               "source": "planner"})
        return Response({"id": str(c.pk)}, status=status.HTTP_201_CREATED)


def plan_row(p: OperatingPlan):
    return {"id": str(p.pk), "number": p.number, "kind": p.kind, "title": p.title, "objective": p.objective, "starts_on": p.starts_on, "ends_on": p.ends_on,
            "status": p.status, "kpis": p.kpis, "risks": p.risks, "readiness": p.readiness, "owner": _name(p.owner), "locations": [x.code for x in p.locations.all()],
            "work": p.work.count(), "work_done": p.work.filter(status="completed").count(), "review": p.review}


class PlansView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("operations.plan.view")
        qs = OperatingPlan.objects.filter(organization=ctx.organization).select_related("owner").prefetch_related("locations")
        if v := request.query_params.get("kind"):
            qs = qs.filter(kind=v)
        return _page(self, qs, plan_row)

    def post(self, request, pk=None, action=None):
        ctx, d = self.authz, request.data
        ctx.require("operations.plan.manage")
        if pk is None:
            if d.get("kind") not in dict(OperatingPlan._meta.get_field("kind").choices) or not d.get("title") or not d.get("starts_on") or not d.get("ends_on"):
                raise DomainError("Kind, title and dates are required.", code="validation_error")
            if str(d["ends_on"]) < str(d["starts_on"]):
                raise DomainError("End must be after start.", code="validation_error")
            readiness = d.get("readiness") or ([{"area": a, "owner_module": m, "status": "pending", "note": ""} for a, m in (
                ("People", "people"), ("Partner capacity", "partners"), ("Inventory", "inventory"), ("Logistics", "supply_chain"), ("Technology", "technology"),
                ("Customer support", "cx"), ("Marketing", "marketing"), ("Finance", "finance"), ("Compliance", "risk"), ("SOPs", "operations"),
                ("Emergency process", "operations"))] if d["kind"] in ("launch", "emergency", "event") else [])
            p = OperatingPlan.objects.create(organization=ctx.organization, number=core.num(ctx.organization, "ops_plan"), kind=d["kind"], title=str(d["title"])[:200],
                                             objective=str(d.get("objective") or "")[:5000], scope=str(d.get("scope") or "")[:5000], starts_on=d["starts_on"],
                                             ends_on=d["ends_on"], kpis=d.get("kpis") or [], risks=str(d.get("risks") or "")[:5000], readiness=readiness,
                                             owner=request.user)
            if d.get("location_ids"):
                from apps.locations.models import Location

                p.locations.set(Location.objects.filter(organization=ctx.organization, pk__in=d["location_ids"]))
            return Response(plan_row(p), status=status.HTTP_201_CREATED)
        p = core.get(OperatingPlan.objects.filter(organization=ctx.organization), pk)
        if action == "submit":
            return Response(plan_row(core.submit_for_approval(request, ctx, p, f"{p.get_kind_display()} plan {p.number}: {p.title}")))
        if action == "readiness":
            area = str(d.get("area"))
            item = next((x for x in p.readiness if x["area"] == area), None)
            if item is None or d.get("status") not in ("pending", "ready", "at_risk", "na"):
                raise DomainError("Unknown area or status.", code="validation_error")
            item.update(status=d["status"], note=str(d.get("note") or "")[:300])
            p.save(update_fields=["readiness", "updated_at"])
            return Response(plan_row(p))
        if action in ("activate", "complete"):
            need = "approved" if action == "activate" else "active"
            if p.status != need:
                raise DomainError(f"The plan must be {need} first.", code="invalid_state", status_code=409)
            if action == "activate" and p.kind in ("launch",) and any(x["status"] not in ("ready", "na") for x in p.readiness):
                raise DomainError("Launch readiness isn't complete (go-live needs every area ready).", code="not_ready", status_code=409)
            p.status = "active" if action == "activate" else "completed"
            if action == "complete":
                p.review = str(d.get("review") or "")[:5000]
            p.save()
            return Response(plan_row(p))
        raise DomainError("Unknown action.", code="not_found", status_code=404)


class ImprovementView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("operations.improvement.view")
        qs = Improvement.objects.filter(organization=ctx.organization).select_related("owner", "process")
        return _page(self, qs, lambda i: {"id": str(i.pk), "number": i.number, "title": i.title, "problem": i.problem, "status": i.status,
                                          "expected_benefit": i.expected_benefit, "realized_benefit": i.realized_benefit, "owner": _name(i.owner),
                                          "process": i.process.code if i.process_id else None, "result": i.result})

    def post(self, request, pk=None, action=None):
        ctx, d = self.authz, request.data
        ctx.require("operations.improvement.manage")
        if pk is None:
            if not str(d.get("title") or "").strip() or not str(d.get("problem") or "").strip():
                raise DomainError("Title and problem are required.", code="validation_error")
            i = Improvement.objects.create(organization=ctx.organization, number=core.num(ctx.organization, "ops_improvement"), title=str(d["title"])[:200],
                                           problem=str(d["problem"])[:5000], current_state=str(d.get("current_state") or "")[:5000],
                                           proposed_state=str(d.get("proposed_state") or "")[:5000], expected_benefit=d.get("expected_benefit") or {},
                                           cost_reference=str(d.get("cost_reference") or "")[:120], process_id=d.get("process_id") or None, owner=request.user)
            return Response({"id": str(i.pk), "number": i.number}, status=status.HTTP_201_CREATED)
        i = core.get(Improvement.objects.filter(organization=ctx.organization), pk)
        if action == "submit":
            core.submit_for_approval(request, ctx, i, f"Improvement {i.number}: {i.title}")
        elif action == "start" and i.status == "approved":
            i.status = "implementing"
            i.save(update_fields=["status", "updated_at"])
        elif action == "done" and i.status == "implementing":
            i.status, i.result, i.realized_benefit = "done", str(d.get("result") or "")[:5000], d.get("realized_benefit") or {}
            i.save()
        else:
            raise DomainError("Not possible in this state.", code="invalid_state", status_code=409)
        return Response({"id": str(i.pk), "status": i.status})


class AnalyticsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("operations.analytics.view")
        org = ctx.organization
        days = int(request.query_params.get("days") or 30)
        since = timezone.now() - timedelta(days=days)
        w = WorkItem.objects.filter(organization=org, created_at__gte=since)
        return Response({"kpis": core.kpis(org, days), "bottlenecks": core.bottlenecks(org),
                         "by_status": list(w.values("status").annotate(n=Count("pk")).order_by("-n")),
                         "by_location": list(w.values("location__code").annotate(n=Count("pk"), done=Count("pk", filter=Q(status="completed")),
                                                                                  breached=Count("pk", filter=Q(sla_state="breached"))).order_by("-n")[:15]),
                         "by_assignee": [{"who": r["assignee__full_name"] or "Unassigned", "done": r["done"], "open": r["open"]} for r in w.values("assignee__full_name").annotate(
                             done=Count("pk", filter=Q(status="completed")), open=Count("pk", filter=Q(status__in=core.OPEN))).order_by("-done")[:15]],
                         "incidents_by_category": list(Incident.objects.filter(organization=org, detected_at__gte=since).values("category").annotate(n=Count("pk")).order_by("-n")),
                         "exceptions_by_kind": list(OpsException.objects.filter(organization=org, created_at__gte=since).values("kind").annotate(n=Count("pk")).order_by("-n")),
                         "process_maturity": list(Process.objects.filter(organization=org, status="approved").values("maturity").annotate(n=Count("pk"))),
                         "note": "Computed from operational records; financial cost comes from Finance."})


class SettingsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("operations.settings.view")
        pol = core.policy(ctx.organization)
        return Response({"policy": {"sla_warn_pct": pol.sla_warn_pct, "escalation_levels": pol.escalation_levels, "require_checklist_to_complete": pol.require_checklist_to_complete,
                                    "require_review_to_close_critical": pol.require_review_to_close_critical, "capacity_warn_pct": pol.capacity_warn_pct,
                                    "capacity_low_pct": pol.capacity_low_pct},
                         "slas": [{"id": str(s.pk), "key": s.key, "name": s.name, "work_type": s.work_type, "priority": s.priority, "response_minutes": s.response_minutes,
                                   "completion_minutes": s.completion_minutes, "active": s.is_active} for s in SlaRule.objects.filter(organization=ctx.organization)],
                         "kpis": [{"id": str(k.pk), "key": k.key, "name": k.name, "formula": k.formula, "target": k.target, "threshold": k.threshold, "active": k.is_active}
                                  for k in Kpi.objects.filter(organization=ctx.organization)],
                         "formulas": [{"key": k, "label": v[0]} for k, v in core.KPI_FORMULAS.items()]})

    def post(self, request):
        ctx, d = self.authz, request.data
        ctx.require("operations.settings.configure")
        what = d.get("what")
        if what == "sla":
            if not d.get("key") or not d.get("completion_minutes"):
                raise DomainError("Key and completion time are required.", code="validation_error")
            SlaRule.objects.update_or_create(organization=ctx.organization, key=str(d["key"])[:40], defaults={
                "name": str(d.get("name") or d["key"])[:120], "work_type": str(d.get("work_type") or "")[:40], "priority": d.get("priority") or "",
                "response_minutes": d.get("response_minutes") or None, "completion_minutes": int(d["completion_minutes"]), "is_active": d.get("active", True) is not False})
        elif what == "kpi":
            if d.get("formula") not in core.KPI_FORMULAS or not d.get("key"):
                raise DomainError("Choose a formula from the list.", code="validation_error")
            Kpi.objects.update_or_create(organization=ctx.organization, key=str(d["key"])[:40], defaults={
                "name": str(d.get("name") or d["key"])[:120], "definition": str(d.get("definition") or "")[:300], "formula": d["formula"],
                "target": d.get("target") or None, "threshold": d.get("threshold") or None, "higher_is_better": d.get("higher_is_better", True) is not False})
        elif what == "policy":
            pol = core.policy(ctx.organization)
            for f in ("sla_warn_pct", "capacity_warn_pct", "capacity_low_pct"):
                if f in d:
                    setattr(pol, f, max(1, min(100, int(d[f]))))
            for f in ("require_checklist_to_complete", "require_review_to_close_critical"):
                if f in d:
                    setattr(pol, f, bool(d[f]))
            if "escalation_levels" in d:
                pol.escalation_levels = d["escalation_levels"] or []
            pol.save()
        else:
            raise DomainError("Unknown setting.", code="validation_error")
        record(request, "operations.settings.changed", category="config", module="operations", new={k: str(v) for k, v in d.items()})
        return self.get(request)
