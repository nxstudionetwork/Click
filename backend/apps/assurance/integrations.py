"""Audit in global search, Business AI, alerts and documents.

Everything reads through the same registers the screens use, so engagement membership, confidential classification and
external-auditor limits apply unchanged — a confidential engagement never appears in search for anyone outside it. AI
answers are labelled as facts, signals or suggestions from records; AI never issues opinions, closes findings, accepts
responses, approves reports, changes evidence or working papers, or marks a control effective.
"""

from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from apps.core.api.exceptions import DomainError
from apps.documents import access as doc_access
from apps.workspace import ai as ai_mod
from apps.workspace import alerts as alerts_mod
from apps.workspace import search as search_mod

from . import core
from .models import AuditAction, AuditFinding, Engagement, EvidenceRequest


def _qs(ctx, key):
    from .regs import REGISTRY

    try:
        return REGISTRY.qs(ctx, REGISTRY.kind(key))
    except DomainError:
        return None


# --- search -------------------------------------------------------------------------------------------------------------
def _provider(type_, label, key, perm, path, sub, extra=()):
    def run(ctx, q, n):
        qs = _qs(ctx, key)
        if qs is None:
            return []
        cond = Q(number__iexact=q) | Q(title__icontains=q)
        for f in extra:
            cond |= Q(**{f"{f}__icontains": q})
        return [{"id": str(o.pk), "title": f"{o.number} · {o.title}", "subtitle": sub(o), "path": path(o)} for o in qs.filter(cond)[:n]]

    return search_mod.Provider(type_, label, perm, run)


for _p in (
    _provider("audit_engagement", "Audits", "engagements", "assurance.engagement.view", lambda o: f"/assurance/engagements/{o.pk}",
              lambda o: f"Audit · {o.get_audit_type_display()} · {o.get_status_display()}", ("entity__title",)),
    _provider("audit_finding", "Audit findings", "findings", "assurance.finding.view", lambda o: f"/assurance/findings?open={o.pk}",
              lambda o: f"Audit finding · {o.get_severity_display()} · {o.get_status_display()}", ("condition",)),
    _provider("audit_entity", "Auditable entities", "universe", "assurance.universe.view", lambda o: f"/assurance/universe?open={o.pk}",
              lambda o: f"Audit universe · {o.get_priority_display() or 'unrated'}"),
    _provider("audit_action", "Audit actions", "actions", "assurance.action.view", lambda o: f"/assurance/actions?open={o.pk}",
              lambda o: f"Audit action · {o.get_status_display()}"),
):
    search_mod.PROVIDERS[_p.type] = _p


# --- Business AI ----------------------------------------------------------------------------------------------------------
NOTE = " (AI-assisted summary from audit records you can see — not an audit opinion; the auditor decides.)"


def _ai_findings(ctx, q):
    qs = _qs(ctx, "findings")
    if qs is None:
        return {"answer": "You don't have access to audit findings.", "link": "/assurance"}
    today = timezone.localdate()
    open_ = qs.exclude(status__in=["draft", "closed", "accepted_risk"])
    top = list(open_.filter(severity__in=["critical", "high"]).order_by("due_on")[:6])
    over = open_.filter(due_on__lt=today).count()
    rep = open_.filter(repeat_of__isnull=False).count()
    if not open_.exists():
        return {"answer": "Fact: no open audit findings you can see." + NOTE, "link": "/assurance/findings"}
    facts = "; ".join(f"{f.number} {f.title} ({f.get_severity_display().lower()}, due {f.due_on or '—'})" for f in top) or "none high or critical"
    sig = []
    if over:
        sig.append(f"{over} open finding(s) past due")
    if rep:
        sig.append(f"{rep} repeat finding(s) — recurring root causes")
    return {"answer": f"Fact: {open_.count()} open finding(s); high / critical: {facts}." + (f" Signal: {'; '.join(sig)}." if sig else "") + NOTE,
            "link": "/assurance/findings"}


def _ai_coverage(ctx, q):
    if not ctx.has("assurance.universe.view"):
        return {"answer": "You don't have access to the audit universe.", "link": "/assurance"}
    c = core.coverage(ctx.organization, _qs(ctx, "universe"))
    hi = {k: v for k, v in c["by_priority"].items() if k in ("critical", "high")}
    never = sum(v["never"] for v in hi.values())
    overdue = sum(v["overdue"] for v in hi.values())
    pct = f"{c['high_risk_audited_pct']}%" if c["high_risk_audited_pct"] is not None else "not measurable yet"
    sug = f" Suggestion: consider {never} never-audited and {overdue} overdue high-priority area(s) for the next plan." if (never or overdue) else ""
    return {"answer": f"Fact: {c['universe']} auditable entities; high-priority areas audited {pct} ({c['basis']}).{sug}" + NOTE, "link": "/assurance/coverage"}


def _ai_actions(ctx, q):
    qs = _qs(ctx, "actions")
    if qs is None:
        return {"answer": "You don't have access to audit actions.", "link": "/assurance"}
    over = list(qs.filter(status="overdue").select_related("finding", "owner").order_by("due_on")[:8])
    if not over:
        return {"answer": "Fact: no overdue audit actions you can see." + NOTE, "link": "/assurance/actions"}
    today = timezone.localdate()
    return {"answer": "Fact — overdue audit actions: " + "; ".join(f"{a.number} for {a.finding.number} ({(today - a.due_on).days} days late)" for a in over) + "." + NOTE,
            "link": "/assurance/actions?status=overdue"}


def _ai_plan(ctx, q):
    qs = _qs(ctx, "engagements")
    if qs is None:
        return {"answer": "You don't have access to audit engagements.", "link": "/assurance"}
    today = timezone.localdate()
    yr = qs.filter(Q(plan__year=today.year) | Q(planned_start__year=today.year)).exclude(status="cancelled")
    done = yr.filter(status__in=["final_report", "follow_up", "closed"]).count()
    late = qs.filter(planned_end__lt=today).exclude(status__in=["final_report", "follow_up", "closed", "cancelled"]).count()
    return {"answer": f"Fact: {yr.count()} audit(s) planned for {today.year}, {done} completed; {late} past the planned end date." + NOTE,
            "link": "/assurance/engagements"}


ai_mod.EXTRA_TOOLS += [
    ai_mod.Tool("audit_findings", "Open audit findings", "assurance.finding.view", ("audit finding", "auf-", "repeat finding", "audit issue"), _ai_findings),
    ai_mod.Tool("audit_coverage", "Audit coverage", "assurance.universe.view", ("audit coverage", "audit universe", "never audited", "audit plan suggestion"), _ai_coverage),
    ai_mod.Tool("audit_actions", "Overdue audit actions", "assurance.action.view", ("audit action", "overdue remediation", "audit follow-up"), _ai_actions),
    ai_mod.Tool("audit_plan", "Audit plan progress", "assurance.engagement.view", ("audit plan", "audits this year", "aud-"), _ai_plan),
]


# --- alerts (org-wide counts only; confidential engagements are never described) ------------------------------------------
@alerts_mod.detector("audit.findings", category="security", source="Audit", permission="assurance.finding.view")
def _findings(org):
    n = AuditFinding.objects.filter(organization=org, severity="critical", status__in=core.OPEN_FINDING).exclude(
        engagement__classification__in=core.CONFIDENTIAL).count()
    if not n:
        return []
    return [alerts_mod.Found("findings", "critical", f"{n} critical audit finding(s) open", link="/assurance/findings?severity=critical", metric=Decimal(n))]


@alerts_mod.detector("audit.actions", category="security", source="Audit", permission="assurance.action.view")
def _actions(org):
    n = AuditAction.objects.filter(organization=org, status="overdue").exclude(finding__engagement__classification__in=core.CONFIDENTIAL).count()
    if not n:
        return []
    return [alerts_mod.Found("actions", "high" if n >= 5 else "medium", f"{n} audit corrective action(s) overdue", link="/assurance/actions?status=overdue",
                             metric=Decimal(n))]


@alerts_mod.detector("audit.requests", category="security", source="Audit", permission="assurance.fieldwork.view")
def _requests(org):
    n = EvidenceRequest.objects.filter(organization=org, status__in=["requested", "acknowledged", "in_progress", "resubmission"],
                                       due_on__lt=timezone.localdate()).exclude(engagement__classification__in=core.CONFIDENTIAL).count()
    if not n:
        return []
    return [alerts_mod.Found("requests", "medium", f"{n} audit evidence request(s) overdue", link="/assurance/requests", metric=Decimal(n))]


@alerts_mod.detector("audit.delayed", category="security", source="Audit", permission="assurance.engagement.view")
def _delayed(org):
    n = Engagement.objects.filter(organization=org, planned_end__lt=timezone.localdate()).exclude(
        status__in=["final_report", "follow_up", "closed", "cancelled"]).exclude(classification__in=core.CONFIDENTIAL).count()
    if not n:
        return []
    return [alerts_mod.Found("delayed", "low", f"{n} audit(s) past their planned end date", link="/assurance/engagements", metric=Decimal(n))]


# --- documents: files follow the owning record's visibility; nothing is archived from final or accepted records ------------
def _doc(key, manage_perm, frozen=()):
    def check(ctx, resource_id, action, document=None):
        qs = _qs(ctx, key)
        o = qs.filter(pk=resource_id).first() if qs is not None and resource_id else None
        if o is None:
            return False
        if action == "view":
            return True
        if action == "archive" and getattr(o, "status", "") in frozen:
            return False
        e = getattr(o, "engagement", None) if key != "engagements" else o
        return ctx.has(manage_perm) and (e is None or core.on_team(e, ctx.user) or ctx.has("assurance.engagement.approve"))

    return check


for _t, _k, _perm, _frozen in (
    ("assurance.engagement", "engagements", "assurance.engagement.edit", ("final_report", "follow_up", "closed")),
    ("assurance.evidence", "evidence", "assurance.fieldwork.manage", ("accepted", "superseded")),
    ("assurance.paper", "papers", "assurance.workpaper.manage", ("reviewed", "superseded")),
    ("assurance.report", "reports", "assurance.report.create", ("final", "superseded")),
    ("assurance.plan", "plans", "assurance.plan.edit", ("approved", "active", "closed")),
):
    doc_access.register(_t)(_doc(_k, _perm, _frozen))


@doc_access.register("assurance.request")
def _request_docs(ctx, resource_id, action, document=None):
    """The business owner uploads evidence onto the request; the audit team sees it. Nobody archives submitted evidence."""
    r = EvidenceRequest.objects.filter(organization=ctx.organization, pk=resource_id).select_related("engagement").first() if resource_id else None
    if r is None:
        return False
    team = core.on_team(r.engagement, ctx.user) or (ctx.has("assurance.fieldwork.view") and r.engagement in core.visible_engagements(ctx))
    if action == "view":
        return team or ctx.user.pk == r.owner_id
    if action == "archive":
        return False
    return ctx.user.pk == r.owner_id and r.status in ("requested", "acknowledged", "in_progress", "resubmission")


@doc_access.register("assurance.action")
def _action_docs(ctx, resource_id, action, document=None):
    a = AuditAction.objects.filter(organization=ctx.organization, pk=resource_id).select_related("finding__engagement").first() if resource_id else None
    if a is None:
        return False
    owner = ctx.user.pk in (a.owner_id, a.finding.owner_id)
    if action == "view":
        return owner or (ctx.has("assurance.action.view") and a.finding.engagement in core.visible_engagements(ctx))
    if action == "archive":
        return False
    return owner and a.status in ("planned", "in_progress", "overdue", "not_effective")
