"""Daily project automation. Each rule is switchable in settings (ProjectsPolicy.automations) and only notifies or
recalculates — it never approves, reassigns, re-baselines or closes anything."""

from datetime import timedelta

from django.utils import timezone

from apps.workspace.notify import notify

from . import core, plan
from .models import Project, Task


def sweep(org) -> dict:
    pol = plan.policy(org)
    on = {**plan.DEFAULT_AUTOMATIONS, **(pol.automations or {})}
    today = timezone.localdate()
    out = {"health": 0, "reminders": 0, "escalations": 0, "warnings": 0}
    for p in Project.objects.filter(organization=org, status__in=core.ACTIVE).select_related("manager", "sponsor"):
        before = (p.health or {}).get("overall")
        h = plan.health(p)
        out["health"] += 1
        if on.get("health_warning") and h.get("overall") == "red" and before != "red" and p.manager_id:
            notify(p.manager, "projects.health", f"{p.number} health is red", body="; ".join(list((h.get("reasons") or {}).values())[:3]), link=f"/projects/p/{p.pk}",
                   module="projects", priority="high", dedupe_key=f"prj-red-{p.pk}-{today}")
            out["warnings"] += 1
    open_tasks = Task.objects.filter(organization=org, status__in=plan.OPEN, project__status__in=core.ACTIVE).select_related("assignee", "project__manager")
    if on.get("deadline_reminder"):
        for t in open_tasks.filter(due_on=today + timedelta(days=1), assignee__isnull=False):
            notify(t.assignee, "projects.due", f"Due tomorrow: {t.number}", body=t.title, link=f"/projects/p/{t.project_id}?task={t.pk}", module="projects",
                   dedupe_key=f"prj-due-{t.pk}-{today}")
            out["reminders"] += 1
    if on.get("overdue_escalation"):
        for t in open_tasks.filter(due_on__lte=today - timedelta(days=3)):
            if t.project.manager_id and t.project.manager_id != t.assignee_id:
                notify(t.project.manager, "projects.overdue", f"Overdue 3+ days: {t.number}", body=f"{t.title} — {(t.assignee.full_name if t.assignee_id else 'unassigned')}",
                       link=f"/projects/p/{t.project_id}?task={t.pk}", module="projects", dedupe_key=f"prj-over-{t.pk}-{today}")
                out["escalations"] += 1
    return out
