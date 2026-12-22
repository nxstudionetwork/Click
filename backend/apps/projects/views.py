"""Projects API (/api/v1/os/projects/*): command center, my work, project workspace, actions, capacity, portfolio analytics, settings.
Registers (lists, forms, status flows) are served by apps.access.registers under r/<kind>."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.utils import timezone
from rest_framework.response import Response

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance.views import FinView

from . import core, plan
from .models import Baseline, Dependency, Gate, Project, ProjectTemplate, Task, Timesheet
from .regs import REGISTRY, TASKS, tasks_visible

NAV = [
    ("overview", "Overview", [("home", "Command center", "/projects", None), ("mine", "My work", "/projects/my-work", None)]),
    ("delivery", "Delivery", [("list", "Projects", "/projects/list", "projects.project.view"), ("tasks", "Work items", "/projects/tasks", "projects.task.view"),
                              ("raid", "Risks, issues & decisions", "/projects/raid", "projects.raid.view"),
                              ("changes", "Change requests", "/projects/changes", "projects.change.view")]),
    ("strategy", "Strategy & portfolio", [("portfolio", "Portfolio", "/projects/portfolio", "projects.portfolio.view|projects.analytics.view"),
                                          ("strategy", "Objectives & programs", "/projects/strategy", "projects.portfolio.view")]),
    ("people", "Resources & time", [("capacity", "Capacity & skills", "/projects/capacity", "projects.resource.view"),
                                    ("time", "Time", "/projects/time", "projects.timesheet.submit|projects.timesheet.approve")]),
    ("learn", "Benefits & learning", [("benefits", "Benefits & lessons", "/projects/benefits", "projects.project.view")]),
    ("admin", "Administration", [("settings", "Templates & settings", "/projects/settings", "projects.settings.view")]),
]


def _allowed(ctx, perm):
    return perm is None or any(ctx.has(p) for p in perm.split("|"))


def _n(u):
    return (u.full_name or u.email) if u else None


def _any(ctx, *codes):
    if not any(ctx.has(c) for c in codes):
        ctx.require(codes[0])


def task_row(t: Task):
    return {"id": str(t.pk), "number": t.number, "title": t.title, "kind": t.kind, "kind_label": t.get_kind_display(), "status": t.status,
            "status_label": t.get_status_display(), "priority": t.priority, "project": t.project.number, "project_id": str(t.project_id),
            "project_title": t.project.title, "assignee": _n(t.assignee), "due_on": t.due_on, "starts_on": t.starts_on, "progress": t.progress,
            "deliverable_status": t.deliverable_status or None, "overdue": bool(t.due_on and t.due_on < timezone.localdate() and t.status in plan.OPEN)}


def safe_health(ctx, h: dict) -> dict:
    """Budget figures inside the health explanation are financial data: hidden without projects.budget.view."""
    if not h or ctx.has("projects.budget.view"):
        return h
    return {**h, "reasons": {k: v for k, v in (h.get("reasons") or {}).items() if k != "budget"}}


def project_card(ctx, p: Project):
    h = p.health or {}
    out = {"id": str(p.pk), "number": p.number, "title": p.title, "status": p.status, "status_label": p.get_status_display(), "type": p.get_project_type_display(),
           "priority": p.priority, "priority_score": p.priority_score, "manager": _n(p.manager), "sponsor": _n(p.sponsor), "starts_on": p.starts_on, "ends_on": p.ends_on,
           "health": h.get("overall"), "manager_health": p.health_override or None, "progress": plan.progress(p).get("pct"), "confidential": p.confidential,
           "program": p.program.title if p.program_id else None, "portfolio": p.portfolio.title if p.portfolio_id else None}
    if ctx.has("projects.budget.view") and not p.budget_not_applicable:
        out["budget"] = {"approved": p.budget_approved, "planned": p.budget_planned, "forecast": p.forecast}
    return out


class NavView(FinView):
    def get(self, request):
        ctx = self.authz
        return Response({"sections": [{"key": k, "label": lbl, "items": vis} for k, lbl, items in NAV
                                      if (vis := [{"key": a, "label": b, "path": c} for a, b, c, perm in items if _allowed(ctx, perm)])]})


class HomeView(FinView):
    """Command center: what needs attention across the projects this person can see."""

    def get(self, request):
        ctx = self.authz
        today = timezone.localdate()
        vis = core.visible_projects(ctx).select_related("manager", "sponsor", "program", "portfolio")
        active = vis.filter(status__in=core.ACTIVE)
        tasks = tasks_visible(ctx, Task.objects.filter(organization=ctx.organization)).filter(status__in=plan.OPEN).exclude(kind__in=["phase", "workstream"])
        mine = tasks.filter(assignee_id=ctx.user.pk)
        out = {"counts": {"active": active.count(), "at_risk": vis.filter(status__in=["at_risk", "blocked"]).count(),
                          "pending_approval": vis.filter(status__in=["pending_approval", "closure_pending"]).count(),
                          "my_open": mine.count(), "my_overdue": mine.filter(due_on__lt=today).count(),
                          "overdue_tasks": tasks.filter(due_on__lt=today).count()},
               "attention": [], "projects": [project_card(ctx, p) for p in active.order_by("-priority_score", "ends_on")[:12]],
               "my_tasks": [task_row(t) for t in mine.select_related("project", "assignee").order_by("due_on")[:10]],
               "milestones": [task_row(t) for t in tasks.filter(kind="milestone", due_on__lte=today + timedelta(days=21)).select_related("project", "assignee")
                              .order_by("due_on")[:10]]}
        red = [p for p in active if (p.health or {}).get("overall") == "red"]
        if red:
            out["attention"].append({"label": f"{len(red)} project(s) in red health", "link": "/projects/list?health=red", "tone": "danger"})
        if out["counts"]["my_overdue"]:
            out["attention"].append({"label": f"{out['counts']['my_overdue']} of your tasks are overdue", "link": "/projects/my-work", "tone": "warning"})
        if ctx.has("projects.change.approve"):
            n = REGISTRY.qs(ctx, REGISTRY.kind("changes")).filter(status__in=["submitted", "assessing"]).count() if ctx.has("projects.change.view") else 0
            if n:
                out["attention"].append({"label": f"{n} change request(s) awaiting assessment", "link": "/projects/changes", "tone": "warning"})
        if ctx.has("projects.timesheet.approve"):
            n = REGISTRY.qs(ctx, REGISTRY.kind("timesheets")).filter(status="submitted").exclude(user_id=ctx.user.pk).count()
            if n:
                out["attention"].append({"label": f"{n} time entries to approve", "link": "/projects/time?tab=approve", "tone": "info"})
        if ctx.has("projects.raid.view"):
            n = REGISTRY.qs(ctx, REGISTRY.kind("risks")).filter(status__in=["open", "mitigating"], score__gte=15).count()
            if n:
                out["attention"].append({"label": f"{n} high project risk(s)", "link": "/projects/raid?tab=risks", "tone": "danger"})
        return Response(out)


class MyWorkView(FinView):
    def get(self, request):
        ctx = self.authz
        today = timezone.localdate()
        base = tasks_visible(ctx, Task.objects.filter(organization=ctx.organization)).select_related("project", "assignee")
        mine = base.filter(assignee_id=ctx.user.pk, status__in=plan.OPEN)
        reviews = base.filter(reviewer_id=ctx.user.pk, kind="deliverable", deliverable_status__in=["submitted", "under_review"])
        week = today - timedelta(days=today.weekday())
        hours = Timesheet.objects.filter(organization=ctx.organization, user_id=ctx.user.pk, worked_on__gte=week).exclude(status="rejected").aggregate(s=Sum("hours"))["s"]
        return Response({"overdue": [task_row(t) for t in mine.filter(due_on__lt=today).order_by("due_on")],
                         "today": [task_row(t) for t in mine.filter(due_on=today)],
                         "upcoming": [task_row(t) for t in mine.filter(Q(due_on__gt=today) | Q(due_on__isnull=True)).order_by("due_on")[:40]],
                         "blocked": [task_row(t) for t in mine.filter(status="blocked")],
                         "reviews": [task_row(t) for t in reviews],
                         "hours_this_week": hours or Decimal(0),
                         "projects": [project_card(ctx, p) for p in core.visible_projects(ctx).filter(core.member_q(ctx), status__in=core.ACTIVE)
                                      .select_related("manager", "sponsor", "program", "portfolio").distinct()[:20]]})


class ProjectView(FinView):
    """The project workspace: overview, plan (WBS + critical path), gates, health, financials (if allowed), closure, related work in other modules."""

    def get(self, request, pk):
        ctx = self.authz
        p = core.get_project(ctx, pk)
        ext = core.is_external(ctx, p)
        tasks = tasks_visible(ctx, p.tasks.all()).select_related("assignee", "project").order_by("sort", "starts_on", "number")
        out = {"project": project_card(ctx, p), "external": ext, "can_manage": core.can_manage(ctx, p),
               "objective": p.business_objective, "problem": p.business_problem, "scope_in": p.scope_in, "scope_out": p.scope_out,
               "success_criteria": p.success_criteria, "stage_gate": p.stage_gate,
               "tasks": [{**task_row(t), "parent_id": str(t.parent_id) if t.parent_id else None, "baseline_due": t.baseline_due, "in_baseline": t.in_baseline,
                          "estimate_hours": t.estimate_hours, "actual_hours": t.actual_hours} for t in tasks],
               "dependencies": [{"id": str(d.pk), "from": d.predecessor.number, "from_id": str(d.predecessor_id), "to": d.successor.number,
                                 "to_id": str(d.successor_id), "kind": d.kind, "lag_days": d.lag_days}
                                for d in Dependency.objects.filter(successor__project=p).select_related("predecessor", "successor")],
               "progress": plan.progress(p)}
        if ext:  # external collaborators: shared tasks only — no budget, health, gates, internal notes or risks
            return Response(out)
        out.update({"health": safe_health(ctx, plan.health(p)), "critical_path": plan.critical_path(p), "members": [
            {"id": str(m.pk), "name": str(m), "role": m.get_role_display(), "allocation_pct": m.allocation_pct, "resource_type": m.get_resource_type_display()}
            for m in p.members.filter(is_active=True).select_related("user", "relationship__external")],
            "gates": [{"id": str(g.pk), "sequence": g.sequence, "name": g.name, "status": g.status, "requirements": g.requirements} for g in p.gates.order_by("sequence")],
            "baselines": [{"version": b.version, "reason": b.reason, "at": b.created_at} for b in p.baselines.order_by("-version")],
            "closure": core.closure_check(p) if p.status in ("completed", "closure_pending", "closed") else None,
            "score": core.score(p), "proposal_gaps": core.proposal_gaps(p) if p.status in ("draft", "proposed") else [],
            "approval": {"id": str(p.approval_id), "status": p.approval.status} if p.approval_id else None, "related": _related(ctx, p)})
        if ctx.has("projects.budget.view"):
            out["financials"] = {"evm": plan.evm(p), "actual": plan.actual_cost(p), "budget_lines": p.budget_lines,
                                 "cost_center": p.cost_center.code if p.cost_center_id else None}
        return Response(out)

    def post(self, request, pk, action):
        ctx = self.authz
        p = core.get_project(ctx, pk)
        d = request.data
        if action == "submit":
            core.submit(request, ctx, p)
        elif action == "cancel":
            core.request_cancel(request, ctx, p, str(d.get("reason") or ""))
        elif action == "closure":
            core.request_closure(request, ctx, p)
        elif action == "closure-item":  # manual closure confirmations (e.g. documents archived), with a note
            core.require_manage(ctx, p)
            key = str(d.get("key") or "")
            if key not in dict(core.CLOSURE):
                raise DomainError("Unknown closure item.", code="validation_error")
            p.closure = {**p.closure, key: {"done": bool(d.get("done")), "note": str(d.get("note") or "")[:300], "by": str(request.user.pk)}}
            p.save(update_fields=["closure", "updated_at"])
        elif action == "handover":
            core.require_manage(ctx, p)
            p.handover = {k: str(d.get(k) or "")[:300] for k in ("team", "owner", "transfer_on", "support", "documents", "training", "kpis")}
            p.save(update_fields=["handover", "updated_at"])
            core.ev(p, "handover", "Operational handover recorded", request.user)
        elif action == "gate":
            g = Gate.objects.filter(project=p, pk=d.get("gate_id")).first()
            if g is None:
                raise DomainError("Gate not found.", code="not_found", status_code=404)
            core.gate_update(request, ctx, p, g, d)
        elif action == "dependency":
            core.add_dependency(request, ctx, d)
        elif action == "remove-dependency":
            dep = Dependency.objects.filter(pk=d.get("id"), successor__project=p).select_related("successor").first()
            if dep is None:
                raise DomainError("Not found.", code="not_found", status_code=404)
            if not core.can_touch_task(ctx, dep.successor):
                raise DomainError("Only the task owner or the project manager can remove this.", code="forbidden", status_code=403)
            core.ev(dep.successor, "dependency", f"Removed dependency on {dep.predecessor.number}", request.user)
            dep.delete()
        elif action == "recalculate":
            plan.health(p)
        elif action == "clone":
            n = core.clone(request, ctx, p, d)
            return Response({"id": str(n.pk), "number": n.number}, status=201)
        elif action == "budget-lines":
            ctx.require("projects.budget.manage")
            core.require_manage(ctx, p)
            if p.baselines.exists():
                raise DomainError("The budget is baselined — raise a change request.", code="baselined", status_code=409)
            lines = [{"category": str(x.get("category") or "")[:40], "amount": str(Decimal(str(x.get("amount") or 0)))} for x in (d.get("lines") or [])]
            p.budget_lines = lines
            p.budget_planned = sum((Decimal(x["amount"]) for x in lines), Decimal(0))
            p.save(update_fields=["budget_lines", "budget_planned", "updated_at"])
            record(request, "projects.budget.updated", category="financial", module="projects", resource=p, new={"planned": str(p.budget_planned)})
        else:
            raise DomainError("Unknown action.", code="not_found", status_code=404)
        p.refresh_from_db()
        return Response(project_card(ctx, p))


def _related(ctx, p: Project) -> dict:
    """Work that lives in other modules and points at this project — shown, never copied."""
    out = {}
    if ctx.has("procurement.request.view"):
        from apps.procurement.models import PurchaseRequest
        out["purchase_requests"] = [{"number": r.number, "title": r.title, "status": r.get_status_display(), "amount": r.estimated_total}
                                    for r in PurchaseRequest.objects.filter(organization=p.organization, project__in=[p.number, str(p.pk)])[:20]]
    if ctx.has("operations.task.view"):
        from apps.operations.models import WorkItem
        out["operations_work"] = [{"number": w.number, "title": w.title, "status": w.get_status_display()}
                                  for w in WorkItem.objects.filter(organization=p.organization, related_type="projects.project", related_id=str(p.pk))[:20]]
    return out


class TaskActionView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        t = TASKS.visible(ctx, Task.objects.filter(organization=ctx.organization)).filter(pk=pk).select_related("project").first()
        if t is None:
            raise DomainError("Not found.", code="not_found", status_code=404)
        if action in ("submit", "start_review", "approve", "request_changes", "accept"):
            core.deliverable(request, ctx, t, action, request.data)
        elif action == "progress":
            if not core.can_touch_task(ctx, t):
                raise DomainError("Only the assignee, owner or project manager updates progress.", code="forbidden", status_code=403)
            v = int(request.data.get("progress") or 0)
            if not 0 <= v <= 100:
                raise DomainError("Progress is 0–100.", code="validation_error")
            t.progress = v
            t.save(update_fields=["progress", "updated_at"])
        else:
            raise DomainError("Unknown action.", code="not_found", status_code=404)
        t.refresh_from_db()
        return Response(task_row(t))


class TemplateUseView(FinView):
    def post(self, request, pk):
        ctx = self.authz
        tpl = ProjectTemplate.objects.filter(organization=ctx.organization, pk=pk, is_active=True).first()
        if tpl is None:
            raise DomainError("Template not found.", code="not_found", status_code=404)
        p = core.instantiate(request, ctx, tpl, request.data)
        return Response({"id": str(p.pk), "number": p.number}, status=201)


class CapacityView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("projects.resource.view")
        weeks = min(max(int(request.query_params.get("weeks") or 2), 1), 12)
        skill = (request.query_params.get("skill") or "").strip()
        return Response({"load": plan.overallocated(ctx.organization, weeks=weeks), "weeks": weeks,
                         "skills": plan.skills_search(ctx.organization, skill) if skill else [],
                         "note": "Allocation uses project assignments and approved HR leave. It is planning data, not attendance."})


class PortfolioView(FinView):
    def get(self, request):
        ctx = self.authz
        _any(ctx, "projects.portfolio.view", "projects.analytics.view")
        vis = core.visible_projects(ctx).select_related("manager", "sponsor", "program", "portfolio")
        by_status = dict(vis.values_list("status").annotate(n=Count("id")))
        rows = [project_card(ctx, p) for p in vis.exclude(status__in=["archived", "cancelled"]).order_by("-priority_score")]
        out = {"by_status": by_status, "projects": rows,
               "health": {h: sum(1 for r in rows if r["health"] == h) for h in ("green", "amber", "red")},
               "matrix": [{"id": r["id"], "number": r["number"], "title": r["title"], "value": r["priority_score"], "health": r["health"]} for r in rows],
               "by_portfolio": list(vis.values("portfolio__title").annotate(n=Count("id")).order_by("-n")),
               "weights": plan.policy(ctx.organization).scoring_weights or plan.DEFAULT_WEIGHTS}
        if ctx.has("projects.budget.view"):
            agg = vis.filter(status__in=core.ACTIVE).aggregate(approved=Sum("budget_approved"), forecast=Sum("forecast"))
            out["budget"] = {k: v or Decimal(0) for k, v in agg.items()}
        return Response(out)


SETTINGS_FIELDS = ("scoring_weights", "finance_review_amount", "budget_amber_pct", "budget_red_pct", "schedule_amber_days", "schedule_red_days", "overdue_amber", "overdue_red",
                   "capacity_hours_per_week", "require_gates", "automations")


class SettingsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("projects.settings.view")
        pol = plan.policy(ctx.organization)
        return Response({**{f: getattr(pol, f) for f in SETTINGS_FIELDS if hasattr(pol, f)}, "can_configure": ctx.has("projects.settings.configure"),
                         "gates": [{"sequence": s, "name": n, "requirements": [lbl for _, lbl in r]} for s, n, r in core.GATES],
                         "criteria": core.CRITERIA})

    def patch(self, request):
        ctx = self.authz
        ctx.require("projects.settings.configure")
        pol = plan.policy(ctx.organization)
        old, d = {}, request.data
        for f in SETTINGS_FIELDS:
            if f in d and hasattr(pol, f):
                old[f] = str(getattr(pol, f))
                v = d[f]
                if f == "scoring_weights":
                    if not isinstance(v, dict) or any(k not in core.CRITERIA or not 0 <= int(x) <= 100 for k, x in v.items()):
                        raise DomainError("Weights are 0–100 per known criterion.", code="validation_error")
                    v = {k: int(x) for k, x in v.items()}
                setattr(pol, f, v)
        if hasattr(pol, "automation_version") and "automations" in d:
            pol.automation_version = (pol.automation_version or 0) + 1
        pol.save()
        if "finance_review_amount" in old:  # keep the proposal policy's Finance level in step with the setting
            from apps.workflows.models import ApprovalLevel
            ApprovalLevel.objects.filter(policy__organization=ctx.organization, policy__key="projects.proposal",
                                         approver_permission="projects.budget.manage").update(min_amount=pol.finance_review_amount)
        record(request, "projects.settings.updated", category="config", module="projects", old=old, new={k: str(d[k]) for k in old})
        return self.get(request)


class BaselineCompareView(FinView):
    def get(self, request, pk):
        ctx = self.authz
        p = core.get_project(ctx, pk)
        if core.is_external(ctx, p):
            raise DomainError("Not found.", code="not_found", status_code=404)
        b = p.baselines.order_by("-version").first() if not request.query_params.get("version") else Baseline.objects.filter(
            project=p, version=request.query_params["version"]).first()
        if b is None:
            return Response({"baseline": None, "rows": []})
        rows = []
        for t in p.tasks.exclude(kind__in=["phase", "workstream"]).order_by("sort"):
            s = (b.snapshot.get("tasks") or {}).get(str(t.pk))
            slip = (t.due_on - t.baseline_due).days if (t.due_on and t.baseline_due) else None
            rows.append({"number": t.number, "title": t.title, "baseline_due": s["due"] if s else None, "current_due": t.due_on, "slip_days": slip,
                         "added_after_baseline": s is None, "via_change_request": bool(t.change_request_id)})
        return Response({"baseline": {"version": b.version, "reason": b.reason, "at": b.created_at, "ends_on": b.snapshot.get("ends_on"),
                                      "budget": b.snapshot.get("budget") if ctx.has("projects.budget.view") else None}, "rows": rows})
