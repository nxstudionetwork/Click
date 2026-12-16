"""Projects in global search, Business AI, alerts and documents. AI summarises and suggests; it never approves, re-plans,
re-baselines, reassigns or closes anything."""

from datetime import timedelta
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from apps.documents import access as doc_access
from apps.workspace import ai as ai_mod
from apps.workspace import alerts as alerts_mod
from apps.workspace import search as search_mod

from . import core, plan
from .models import ChangeRequest, Project, ProjectRisk, Task


def _s_projects(ctx, q, n):
    qs = core.visible_projects(ctx).filter(Q(number__iexact=q) | Q(title__icontains=q))
    return [{"id": str(p.pk), "title": f"{p.number} · {p.title}", "subtitle": f"Project · {p.get_status_display()}", "path": f"/projects/p/{p.pk}"} for p in qs[:n]]


def _s_tasks(ctx, q, n):
    from .regs import tasks_visible

    qs = tasks_visible(ctx, Task.objects.filter(organization=ctx.organization)).filter(Q(number__iexact=q) | Q(title__icontains=q)).select_related("project")
    return [{"id": str(t.pk), "title": f"{t.number} · {t.title}", "subtitle": f"{t.get_kind_display()} · {t.project.number}",
             "path": f"/projects/p/{t.project_id}?task={t.pk}"} for t in qs[:n]]


for _p in (search_mod.Provider("prj_project", "Projects", "projects.project.view", _s_projects),
           search_mod.Provider("prj_task", "Project work", "projects.task.view", _s_tasks)):
    search_mod.PROVIDERS[_p.type] = _p


def _ai_health(ctx, q):
    act = core.visible_projects(ctx).filter(status__in=core.ACTIVE)
    red = [p for p in act if (p.health or {}).get("overall") == "red"]
    amber = [p for p in act if (p.health or {}).get("overall") == "amber"]
    if not act:
        return {"answer": "No active projects you can see.", "link": "/projects"}
    worst = "; ".join(f"{p.number} {p.title} — {', '.join(k for k in ('schedule', 'scope', 'resources', 'risk') if (p.health or {}).get(k) == 'red')}" for p in red[:5])
    return {"answer": f"{len(act)} active projects: {len(red)} red, {len(amber)} amber. " + (f"Red: {worst}. " if red else "")
            + "Health is calculated from schedule, scope, resources, risk and budget; the manager's own assessment is shown alongside.", "link": "/projects/portfolio"}


def _ai_overdue(ctx, q):
    from .regs import tasks_visible

    late = tasks_visible(ctx, Task.objects.filter(organization=ctx.organization)).filter(status__in=plan.OPEN, due_on__lt=timezone.localdate()).select_related(
        "project", "assignee").order_by("due_on")[:8]
    if not late:
        return {"answer": "Nothing overdue in the projects you can see.", "link": "/projects/my-work"}
    return {"answer": "Overdue: " + "; ".join(f"{t.number} {t.title} ({t.project.number}, {(t.assignee.full_name if t.assignee_id else 'unassigned')})" for t in late)
            + ".", "link": "/projects/tasks?status=in_progress"}


def _ai_capacity(ctx, q):
    over = plan.overallocated(ctx.organization)
    if not over:
        return {"answer": "No one is over-allocated in the next two weeks (assignments vs capacity, approved leave included).", "link": "/projects/capacity"}
    return {"answer": "Over-allocated: " + "; ".join(f"{o['name']} {o['assigned_hours']}h of {o['available_hours']}h" for o in over[:6]) + ". Rebalancing is a person's decision.",
            "link": "/projects/capacity"}


def _ai_changes(ctx, q):
    pend = ChangeRequest.objects.filter(project__in=core.visible_projects(ctx), status__in=["submitted", "assessing", "pending_approval"]).select_related("project")[:8]
    if not pend:
        return {"answer": "No change requests are waiting.", "link": "/projects/changes"}
    return {"answer": "Pending changes: " + "; ".join(f"{c.number} {c.title} ({c.project.number}, {c.get_status_display().lower()})" for c in pend) + ".",
            "link": "/projects/changes"}


ai_mod.EXTRA_TOOLS += [
    ai_mod.Tool("prj_health", "Project health", "projects.project.view", ("project health", "projects at risk", "red projects", "portfolio status"), _ai_health),
    ai_mod.Tool("prj_overdue", "Overdue project work", "projects.task.view", ("overdue tasks", "late tasks", "project overdue", "what is late"), _ai_overdue),
    ai_mod.Tool("prj_capacity", "Team capacity", "projects.resource.view", ("over-allocated", "overallocated", "capacity", "who is free"), _ai_capacity),
    ai_mod.Tool("prj_changes", "Change requests", "projects.change.view", ("change request", "scope change", "pending changes"), _ai_changes),
]


@alerts_mod.detector("projects.health", category="projects", source="Projects", permission="projects.project.view")
def _health(org):
    red = [p for p in Project.objects.filter(organization=org, status__in=core.ACTIVE, confidential=False) if (p.health or {}).get("overall") == "red"]
    if not red:
        return []
    return [alerts_mod.Found("red", "high", f"{len(red)} active project(s) in red health", link="/projects/portfolio", metric=Decimal(len(red)))]


@alerts_mod.detector("projects.risks", category="projects", source="Projects", permission="projects.raid.view")
def _risks(org):
    n = ProjectRisk.objects.filter(organization=org, status__in=["open", "mitigating"], score__gte=15, project__confidential=False).count()
    if not n:
        return []
    return [alerts_mod.Found("risks", "medium", f"{n} high project risk(s) open", link="/projects/raid?tab=risks", metric=Decimal(n))]


@alerts_mod.detector("projects.milestones", category="projects", source="Projects", permission="projects.task.view")
def _milestones(org):
    soon = timezone.localdate() + timedelta(days=7)
    n = Task.objects.filter(organization=org, kind="milestone", status__in=plan.OPEN, due_on__lt=timezone.localdate(), project__status__in=core.ACTIVE,
                            project__confidential=False).count()
    if not n:
        return []
    return [alerts_mod.Found("milestones", "medium", f"{n} milestone(s) past due", link="/projects/tasks?kind=milestone", metric=Decimal(n),
                             action=f"Review before {soon:%d %b}.")]


# --- documents: project files follow project visibility; externals see only documents on tasks shared with them -------
@doc_access.register("projects.project")
def _doc_project(ctx, resource_id, action, document=None):
    p = core.visible_projects(ctx).filter(pk=resource_id).first() if resource_id else None
    if p is None or core.is_external(ctx, p):
        return False
    return action == "view" or core.can_manage(ctx, p) or (action == "upload" and p.members.filter(user_id=ctx.user.pk, is_active=True).exists())


@doc_access.register("projects.task")
def _doc_task(ctx, resource_id, action, document=None):
    from .regs import tasks_visible

    t = tasks_visible(ctx, Task.objects.filter(organization=ctx.organization)).filter(pk=resource_id).select_related("project").first() if resource_id else None
    if t is None:
        return False
    return action in ("view", "upload") and (action == "view" or core.can_touch_task(ctx, t)) or (action in ("verify", "archive") and core.can_manage(ctx, t.project))
