"""Schedule and control maths for projects: critical path (CPM with FS / SS / FF / SF and lag), progress models,
health from configurable rules (kept next to the manager's own assessment), earned value only when the data exists,
capacity from assigned work, allocations and approved leave. Nothing here changes a project's status."""

from __future__ import annotations

from collections import defaultdict, deque
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Q, Sum
from django.utils import timezone

from .models import Dependency, Project, ProjectIssue, ProjectMember, ProjectRisk, ProjectsPolicy, Task

OPEN = ("backlog", "ready", "assigned", "in_progress", "blocked", "in_review", "rework")
WORK_KINDS = ("deliverable", "milestone", "task", "subtask", "action", "approval", "decision", "review", "meeting", "research", "incident_follow_up",
              "change_request")
ORDER = {"green": 0, "amber": 1, "red": 2}


def policy(org) -> ProjectsPolicy:
    p, _ = ProjectsPolicy.objects.get_or_create(organization=org, defaults={"scoring_weights": DEFAULT_WEIGHTS, "automations": DEFAULT_AUTOMATIONS})
    return p


DEFAULT_WEIGHTS = {"strategic": 20, "customer": 15, "revenue": 15, "cost": 10, "operational": 10, "risk_reduction": 10, "compliance": 10, "urgency": 10,
                   "complexity": -5, "resource": -5}
DEFAULT_AUTOMATIONS = {"deadline_reminder": True, "overdue_escalation": True, "dependency_done": True, "health_warning": True, "milestone_review": True,
                       "closure_checklist": True}


def _dur(t: Task) -> int:
    if t.kind == "milestone":
        return 0
    if t.starts_on and t.due_on:
        return max((t.due_on - t.starts_on).days, 1)
    if t.estimate_hours:
        return max(int((t.estimate_hours / 8).to_integral_value()), 1)
    return 1


def critical_path(project: Project) -> dict:
    tasks = {t.pk: t for t in project.tasks.filter(kind__in=WORK_KINDS).exclude(status="cancelled")}
    if not tasks:
        return {"tasks": [], "end": None, "critical": [], "note": "No scheduled work yet."}
    deps = [d for d in Dependency.objects.filter(predecessor_id__in=tasks, successor_id__in=tasks)]
    start = project.starts_on or min((t.starts_on for t in tasks.values() if t.starts_on), default=timezone.localdate())
    succ, indeg = defaultdict(list), {k: 0 for k in tasks}
    for d in deps:
        succ[d.predecessor_id].append(d)
        indeg[d.successor_id] += 1
    es = {k: max(((t.starts_on - start).days if t.starts_on else 0), 0) for k, t in tasks.items()}
    ef = {}
    order, q = [], deque(k for k, n in indeg.items() if n == 0)
    while q:
        k = q.popleft()
        order.append(k)
        ef[k] = es[k] + _dur(tasks[k])
        for d in succ[k]:
            s, dur_s = d.successor_id, _dur(tasks[d.successor_id])
            need = {"fs": ef[k] + d.lag_days, "ss": es[k] + d.lag_days, "ff": ef[k] + d.lag_days - dur_s, "sf": es[k] + d.lag_days - dur_s}[d.kind]
            es[s] = max(es[s], need)
            indeg[s] -= 1
            if indeg[s] == 0:
                q.append(s)
    if len(order) != len(tasks):
        return {"tasks": [], "end": None, "critical": [], "note": "Dependencies form a loop; fix them to calculate the critical path."}
    end = max(ef.values())
    lf = {k: end for k in tasks}
    ls = {}
    for k in reversed(order):
        for d in succ[k]:
            s = d.successor_id
            lim = {"fs": ls[s] - d.lag_days, "ss": ls[s] - d.lag_days + _dur(tasks[k]), "ff": lf[s] - d.lag_days,
                   "sf": lf[s] - d.lag_days + _dur(tasks[k])}[d.kind]
            lf[k] = min(lf[k], lim)
        ls[k] = lf[k] - _dur(tasks[k])
    rows = []
    for k in order:
        t = tasks[k]
        slack = ls[k] - es[k]
        rows.append({"id": str(k), "number": t.number, "title": t.title, "kind": t.kind, "status": t.status, "early_start": start + timedelta(days=es[k]),
                     "early_finish": start + timedelta(days=ef[k]), "late_finish": start + timedelta(days=lf[k]), "slack_days": slack, "critical": slack <= 0,
                     "due_on": t.due_on, "baseline_due": t.baseline_due})
    crit = [r for r in rows if r["critical"]]
    return {"tasks": rows, "end": start + timedelta(days=end), "critical": [r["id"] for r in crit],
            "note": "A one-day delay on any critical task moves the calculated finish by one day; other tasks can slip by their slack without moving it."}


def progress(p: Project) -> dict:
    qs = p.tasks.exclude(status="cancelled")
    if p.progress_model == "manual":
        return {"pct": p.manual_progress, "model": "manual", "basis": "Set by the project manager"}
    if p.progress_model == "milestone":
        ms = qs.filter(kind="milestone")
        n = ms.count()
        return {"pct": round(ms.filter(status="completed").count() * 100 / n) if n else None, "model": "milestone", "basis": f"{n} milestones"}
    if p.progress_model == "deliverable":
        dl = qs.filter(kind="deliverable")
        n = dl.count()
        return {"pct": round(dl.filter(deliverable_status="accepted").count() * 100 / n) if n else None, "model": "deliverable", "basis": f"{n} deliverables (accepted)"}
    work = qs.filter(kind__in=WORK_KINDS).exclude(kind="milestone")
    if p.progress_model == "task":
        n = work.count()
        return {"pct": round(work.filter(status="completed").count() * 100 / n) if n else None, "model": "task", "basis": f"{n} tasks"}
    tot = Decimal(0)
    done = Decimal(0)
    for t in work:
        w = (t.estimate_hours or Decimal(1)) * (t.weight or Decimal(1))
        tot += w
        done += w * (Decimal(100) if t.status == "completed" else Decimal(min(t.progress, 99))) / 100
    return {"pct": round(done * 100 / tot) if tot else None, "model": "weighted", "basis": "Estimate-weighted task progress",
            "note": "Work completed is not the same as the business outcome — see benefits."}


def actual_cost(p: Project):
    """Posted Finance journals on the project's cost center (debits − credits). None when no cost center is linked."""
    if not p.cost_center_id:
        return None
    from apps.finance.models import JournalLine

    agg = JournalLine.objects.filter(cost_center_id=p.cost_center_id, journal__status="posted").aggregate(d=Sum("debit"), c=Sum("credit"))
    return (agg["d"] or Decimal(0)) - (agg["c"] or Decimal(0))


def evm(p: Project) -> dict:
    bac = p.budget_approved or Decimal(0)
    pr = progress(p)["pct"]
    if not bac or pr is None or not (p.starts_on and p.ends_on) or p.ends_on <= p.starts_on:
        return {"available": False, "reason": "Needs an approved budget, baseline dates and measurable progress."}
    today = timezone.localdate()
    planned_pct = Decimal(min(max((today - p.starts_on).days, 0), (p.ends_on - p.starts_on).days)) / Decimal((p.ends_on - p.starts_on).days)
    pv = (bac * planned_pct).quantize(Decimal("0.01"))
    ev = (bac * Decimal(pr) / 100).quantize(Decimal("0.01"))
    ac = actual_cost(p)
    out = {"available": True, "bac": bac, "pv": pv, "ev": ev, "ac": ac, "sv": ev - pv, "spi": round(ev / pv, 2) if pv else None,
           "basis": "Planned value assumes even spend between baseline start and end."}
    if ac is None:
        out.update({"cv": None, "cpi": None, "cost_note": "No Finance cost center linked — cost variance can't be calculated."})
    else:
        out.update({"cv": ev - ac, "cpi": round(ev / ac, 2) if ac else None})
    return out


def _band(value, amber, red):
    return "red" if value >= red else "amber" if value >= amber else "green"


def health(p: Project, save=True) -> dict:
    pol = policy(p.organization)
    today = timezone.localdate()
    reasons = {}
    tasks = p.tasks.exclude(status__in=["completed", "cancelled"])
    overdue = tasks.filter(due_on__lt=today).count()
    slips = [(t.due_on - t.baseline_due).days for t in p.tasks.filter(kind="milestone", baseline_due__isnull=False, due_on__isnull=False).exclude(status="cancelled")]
    late_ms = p.tasks.filter(kind="milestone", due_on__lt=today).exclude(status__in=["completed", "cancelled"]).count()
    slip = max(slips + [0])
    if not p.tasks.exists():
        sched = "unknown"
        reasons["schedule"] = "No plan yet"
    else:
        sched = max(_band(overdue, pol.overdue_amber, pol.overdue_red), _band(slip, pol.schedule_amber_days, pol.schedule_red_days), "red" if late_ms else "green",
                    key=ORDER.get)
        reasons["schedule"] = f"{overdue} overdue tasks, {late_ms} late milestones, worst milestone slip {slip} days vs baseline"
    fc = p.forecast if p.forecast is not None else actual_cost(p)
    if not p.budget_approved or fc is None:
        bud = "unknown"
        reasons["budget"] = "No approved budget or forecast" if not p.budget_not_applicable else "Budget not applicable"
    else:
        var = (fc - p.budget_approved) * 100 / p.budget_approved
        bud = _band(var, pol.budget_amber_pct, pol.budget_red_pct)
        reasons["budget"] = f"Forecast {fc} vs approved {p.budget_approved} ({var:.1f}%)"
    if not p.baselines.exists():
        scope = "unknown"
        reasons["scope"] = "No baseline yet"
    else:
        creep = p.tasks.filter(in_baseline=False, change_request__isnull=True).exclude(kind__in=["phase", "workstream"]).exclude(status="cancelled").count()
        pending = p.change_requests.filter(status__in=["submitted", "assessing", "pending_approval"]).count()
        scope = "red" if creep >= 5 else "amber" if creep or pending else "green"
        reasons["scope"] = f"{creep} items added without an approved change request, {pending} change requests pending"
    over = overallocated(p.organization, users=[m.user_id for m in p.members.filter(is_active=True, user__isnull=False)])
    open_rr = p.resource_requests.filter(status__in=["requested", "approved"]).count()
    res = "red" if len(over) >= 2 else "amber" if over or open_rr else "green"
    reasons["resources"] = f"{len(over)} over-allocated team members, {open_rr} open resource requests"
    hi = ProjectRisk.objects.filter(project=p, status__in=["open", "mitigating"])
    crit_issues = ProjectIssue.objects.filter(project=p, severity__in=["high", "critical"]).exclude(status__in=["resolved", "verified", "closed"]).count()
    risk = "red" if hi.filter(score__gte=15).exists() or crit_issues else "amber" if hi.filter(score__gte=10).exists() else "green"
    reasons["risk"] = f"{hi.filter(score__gte=15).count()} high risks, {crit_issues} high / critical issues open"
    dims = {"schedule": sched, "budget": bud, "scope": scope, "resources": res, "risk": risk}
    known = [v for v in dims.values() if v != "unknown"]
    overall = max(known, key=ORDER.get) if known else "unknown"
    h = {**dims, "overall": overall, "reasons": reasons, "computed_at": timezone.now().isoformat(),
         "assessed": p.health_override or None, "assessed_note": p.health_note or None}
    if save:
        Project.objects.filter(pk=p.pk).update(health=h)
        p.health = h
    return h


def overallocated(org, users=None, weeks=2) -> list[dict]:
    """People whose open assigned work in the next weeks exceeds capacity, or whose allocations across active projects pass 100%."""
    pol = policy(org)
    today = timezone.localdate()
    horizon = today + timedelta(weeks=weeks)
    cap = Decimal(pol.capacity_hours_per_week * weeks)
    q = Task.objects.filter(organization=org, status__in=OPEN, assignee__isnull=False).filter(Q(due_on__isnull=True) | Q(due_on__lte=horizon))
    if users is not None:
        q = q.filter(assignee_id__in=users)
    load = defaultdict(Decimal)
    names = {}
    for t in q.select_related("assignee"):
        load[t.assignee_id] += max((t.estimate_hours or 0) - (t.actual_hours or 0), Decimal(0))
        names[t.assignee_id] = t.assignee.full_name or t.assignee.email
    alloc = defaultdict(int)
    ms = ProjectMember.objects.filter(project__organization=org, is_active=True, user__isnull=False, project__status__in=["planned", "active", "at_risk", "blocked"])
    if users is not None:
        ms = ms.filter(user_id__in=users)
    for m in ms.select_related("user"):
        alloc[m.user_id] += m.allocation_pct
        names[m.user_id] = m.user.full_name or m.user.email
    leave = _leave_days(org, set(load) | set(alloc), today, horizon)
    out = []
    for uid in set(load) | set(alloc):
        avail = max(cap - Decimal(leave.get(uid, 0)) * 8, Decimal(0))
        if load[uid] > avail or alloc[uid] > 100:
            out.append({"user_id": str(uid), "name": names.get(uid), "assigned_hours": load[uid], "available_hours": avail, "allocation_pct": alloc[uid],
                        "leave_days": leave.get(uid, 0)})
    return sorted(out, key=lambda r: -(r["assigned_hours"] - r["available_hours"]))


def _leave_days(org, user_ids, start: date, end: date) -> dict:
    """Approved leave from HR (the source of truth for availability)."""
    try:
        from apps.people.models import LeaveRequest
    except Exception:
        return {}
    out = defaultdict(float)
    for lr in LeaveRequest.objects.filter(employee__user_id__in=user_ids, status="approved", start_date__lte=end, end_date__gte=start).select_related("employee"):
        out[lr.employee.user_id] += float(lr.days)
    return out


def skills_search(org, skill: str, limit=20) -> list[dict]:
    """Eligible people for a skill (HR data); returns only skill, proficiency, current load — no other HR fields."""
    try:
        from apps.people.models import EmployeeSkill
    except Exception:
        return []
    rows = []
    over = {r["user_id"]: r for r in overallocated(org)}
    for es in EmployeeSkill.objects.filter(skill__organization=org, skill__name__icontains=skill, employee__user__isnull=False).select_related("employee__user",
                                                                                                                                             "skill")[:limit]:
        u = es.employee.user
        rows.append({"user_id": str(u.pk), "name": u.full_name or u.email, "skill": es.skill.name, "proficiency": es.proficiency,
                     "overallocated": str(u.pk) in over})
    return rows
