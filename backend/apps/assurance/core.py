"""Audit rules. Independence is enforced, not suggested: nobody reviews their own procedure, working paper or finding;
nobody audits an area they own or recently ran; management responds and remediates but never validates; a finding closes
only after an auditor validates the fix; final reports and accepted evidence are frozen. Every figure states its basis —
"audited" is never presented as "effective"."""

from __future__ import annotations

import hashlib
import json
import random
import re
from datetime import date, timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance import ledger
from apps.workflows import engine
from apps.workflows.hooks import on_decision
from apps.workspace.notify import notify

from .models import (AEvent, AuditableEntity, AuditAction, AuditEvidence, AuditFinding, AuditPlan, AuditPolicy, AuditReport, CommitteeItem,
                     DueDateExtension, Engagement, EvidenceRequest, ManagementResponse, PlanChange, Procedure, QualityReview, ScopeChange, TeamMember,
                     Validation, WorkingPaper)

SERIES = {"aud_entity": "AUE-", "aud_plan": "APL-", "aud_proc": "PRC-", "aud_sample": "SMP-", "aud_paper": "WP-", "aud_interview": "INT-",
          "aud_request": "ARQ-", "aud_evidence": "AEV-", "aud_finding": "AUF-", "aud_action": "AAC-", "aud_extension": "EXT-", "aud_validation": "VAL-",
          "aud_report": "ARP-", "aud_committee": "ACI-"}
SEV_ORDER = {"observation": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}
PRI_ORDER = {"low": 0, "medium": 1, "high": 2, "critical": 3}
CONFIDENTIAL = ("restricted", "audit_confidential")
DEFAULT_DUE = {"critical": 30, "high": 60, "medium": 90, "low": 180, "observation": 0}
DEFAULT_CONCLUSIONS = [["effective", "Effective"], ["generally_effective", "Generally effective"], ["needs_improvement", "Needs improvement"],
                       ["ineffective", "Ineffective"], ["limited_assurance", "Limited assurance"], ["no_conclusion", "No conclusion"]]
DEFAULT_FREQ = {"critical": 12, "high": 18, "medium": 24, "low": 36}
DEFAULT_WEIGHTS = {"risk_level": 20, "control_weakness": 15, "previous_findings": 15, "regulatory": 10, "financial": 10, "security": 10, "operational": 5,
                   "criticality": 5, "incidents": 5, "time_since_audit": 5}
DEFAULT_BANDS = [[70, "critical"], [50, "high"], [30, "medium"], [0, "low"]]
FACTOR_LABELS = {"risk_level": "Linked risk level", "control_weakness": "Control weakness", "previous_findings": "Previous audit findings",
                 "regulatory": "Regulatory importance", "financial": "Financial exposure", "security": "Security exposure", "operational": "Operational importance",
                 "criticality": "Business criticality", "incidents": "Incident history", "time_since_audit": "Time since last audit",
                 "management_request": "Management request"}
OPEN_FINDING = ("open", "management_response", "action_in_progress", "action_complete", "awaiting_validation", "reopened")
OPEN_REQUEST = ("requested", "acknowledged", "in_progress", "submitted", "under_review", "resubmission")
NOT_ASSURANCE = "Figures come from audit records. Audited is not the same as effective — see each engagement's conclusion."


def num(org, key):
    return ledger.next_number(org, key)


def engagement_number(org, year: int) -> str:
    """AUD-2026-0001 — a gap-free series per year."""
    from apps.finance.models import NumberSeries

    key = f"aud_eng_{year}"
    ledger.SERIES.setdefault(key, f"AUD-{year}-")
    NumberSeries.objects.get_or_create(organization=org, key=key, defaults={"prefix": f"AUD-{year}-", "padding": 4})
    return ledger.next_number(org, key)


def policy(org) -> AuditPolicy:
    p, created = AuditPolicy.objects.get_or_create(organization=org)
    if created or not p.conclusions:
        p.severity_due_days = p.severity_due_days or DEFAULT_DUE
        p.conclusions = p.conclusions or DEFAULT_CONCLUSIONS
        p.frequency_months = p.frequency_months or DEFAULT_FREQ
        p.priority_weights = p.priority_weights or DEFAULT_WEIGHTS
        p.priority_bands = p.priority_bands or DEFAULT_BANDS
        p.validation_required = p.validation_required or ["low", "medium", "high", "critical"]
        p.escalation_days = p.escalation_days or [1, 7, 21]
        p.retention_years = p.retention_years or {"default": 8, "financial": 8, "regulatory": 10, "fraud": 10}
        p.save()
    return p


def ev(obj, kind, summary="", actor=None, from_="", to="", **data):
    AEvent.objects.create(organization_id=obj.organization_id, record_type=type(obj).__name__.lower(), record_id=str(obj.pk), kind=kind, from_status=from_ or "",
                          to_status=to or "", reason=summary[:500], actor=actor if getattr(actor, "pk", None) else None, data=data)


def decider(req):
    st = req.steps.exclude(decided_by__isnull=True).order_by("-sequence").select_related("decided_by").first()
    return st.decided_by if st else None


def head_of_audit(org):
    from apps.access.models import RoleAssignment

    ra = RoleAssignment.objects.filter(role__organization=org, role__key="audit-head", role__is_active=True).select_related("user").first()
    return ra.user if ra else None


def sha(text: str) -> str:
    return hashlib.sha256((text or "").encode()).hexdigest()


def limitation_saved(ctx, request, s, data, *rest):
    """A significant scope limitation is never hidden: it goes to the head of audit and the committee list."""
    e = s.engagement
    require_team(ctx, e, "record scope limitations")
    ev(e, "limitation", f"Scope limitation: {s.requested_evidence[:200]}", request.user)
    if s.significant:
        CommitteeItem.objects.get_or_create(organization=e.organization, engagement=e, kind="limitation", title=f"Scope limitation on {e.number}"[:200], defaults={
            "number": num(e.organization, "aud_committee"), "summary": f"{s.requested_evidence}: {s.impact}"[:2000], "raised_by": request.user})
        hoa = head_of_audit(e.organization)
        if hoa:
            notify(hoa, "audit.limitation", f"Significant scope limitation: {e.number}", body=s.requested_evidence, link=f"/assurance/engagements/{e.pk}",
                   module="assurance", priority="high")


def doc_ok(ctx, doc_id):
    """A referenced document must be in this organization and openable by the person referencing it."""
    if not doc_id:
        return None
    from apps.documents import access as doc_access
    from apps.documents.models import Document

    d = Document.objects.filter(organization=ctx.organization, pk=doc_id).first()
    if d is None or not doc_access.allowed(ctx, d.resource_type, d.resource_id, "view", d):
        raise DomainError("You can't reference a document you can't open.", code="forbidden", status_code=403)
    return d


def _blank(*pairs):
    return {k: ["Required."] for k, v in pairs if not str(v or "").strip()}


# ---------------------------------------------------------------------------------------------------------------------
# Visibility — engagement team membership and classification. Confidential engagements don't exist for anyone else.
# ---------------------------------------------------------------------------------------------------------------------
def team_q(uid, prefix=""):
    return (Q(**{f"{prefix}team__user_id": uid}) | Q(**{f"{prefix}lead_id": uid}) | Q(**{f"{prefix}manager_id": uid}) | Q(**{f"{prefix}reviewer_id": uid}))


def org_wide(ctx, perm="assurance.engagement.view") -> bool:
    return ctx.has(perm) and ctx.scope(perm).org_wide


def visible_engagements(ctx):
    qs = Engagement.objects.filter(organization=ctx.organization)
    uid = ctx.user.pk
    if not org_wide(ctx):
        return qs.filter(team_q(uid)).distinct() if ctx.has("assurance.engagement.view") else qs.none()
    if ctx.has("assurance.confidential.view"):
        return qs
    return qs.filter(Q(pk__in=Engagement.objects.filter(team_q(uid)).values("pk")) | ~Q(classification__in=CONFIDENTIAL))


def is_external(ctx) -> bool:
    return ctx.has("assurance.engagement.view") and not org_wide(ctx)


def on_team(e: Engagement, user) -> bool:
    uid = getattr(user, "pk", user)
    return uid in (e.lead_id, e.manager_id, e.reviewer_id) or e.team.filter(user_id=uid).exists()


def member(e: Engagement, user) -> TeamMember | None:
    return e.team.filter(user_id=getattr(user, "pk", user)).first()


def require_team(ctx, e: Engagement, what="work on this engagement"):
    if not (on_team(e, ctx.user) or ctx.has("assurance.engagement.approve")):
        raise DomainError(f"Only the engagement team can {what}.", code="not_on_team", status_code=403)


# ---------------------------------------------------------------------------------------------------------------------
# Universe — risk-based priority, explainable
# ---------------------------------------------------------------------------------------------------------------------
def _auto_factors(ent: AuditableEntity) -> dict:
    """Factors read from the authoritative modules (1–5). Manual factors in ent.factors win where set."""
    from apps.grc.core import LEVEL_ORDER

    out = {}
    risks = list(ent.risks.exclude(status="closed").values_list("residual_level", flat=True))
    if risks:
        out["risk_level"] = (max(LEVEL_ORDER.get(x or "", 0) for x in risks) + 1, f"Highest residual level of {len(risks)} linked risk(s) — Risk & Compliance")
    ctrls = list(ent.controls.values_list("effectiveness", flat=True))
    if ctrls:
        weak = sum(1 for c in ctrls if c in ("ineffective", "partially_effective", "not_tested"))
        out["control_weakness"] = (1 + round(4 * weak / len(ctrls)), f"{weak} of {len(ctrls)} linked controls not effective or not tested — Risk & Compliance")
    since = timezone.localdate() - timedelta(days=365 * 3)
    fs = AuditFinding.objects.filter(entity=ent, issued_on__gte=since).exclude(status="draft")
    if fs.exists():
        top = max(SEV_ORDER[s] for s in fs.values_list("severity", flat=True))
        out["previous_findings"] = (min(5, 1 + top), f"{fs.count()} audit finding(s) in 3 years, worst {list(SEV_ORDER)[top]}")
    if ent.last_audited_on:
        yrs = (timezone.localdate() - ent.last_audited_on).days / 365
        out["time_since_audit"] = (min(5, 1 + int(yrs * 1.5)), f"Last audited {ent.last_audited_on}")
    else:
        out["time_since_audit"] = (5, "Never audited")
    out["criticality"] = ({"low": 1, "medium": 2, "high": 4, "critical": 5}[ent.criticality], f"Criticality {ent.get_criticality_display().lower()}")
    if ent.asset_id or ent.kind in ("security_process", "system", "application", "infrastructure"):
        from apps.grc.models import SecurityIncident

        n = SecurityIncident.objects.filter(organization_id=ent.organization_id, assets=ent.asset_id).count() if ent.asset_id else 0
        if n:
            out["incidents"] = (min(5, 1 + n), f"{n} security incident(s) on the linked asset")
    return out


def prioritize(ent: AuditableEntity, save=True) -> AuditableEntity:
    pol = policy(ent.organization)
    weights = {**DEFAULT_WEIGHTS, **(pol.priority_weights or {})}
    auto = _auto_factors(ent)
    basis, total, wsum = [], 0.0, 0.0
    for key, w in weights.items():
        manual = (ent.factors or {}).get(key)
        if manual not in (None, ""):
            v, src = max(1, min(5, int(manual))), "Entered by audit"
        elif key in auto:
            v, src = auto[key]
        else:
            continue
        basis.append({"factor": key, "label": FACTOR_LABELS.get(key, key), "value": v, "weight": w, "source": src})
        total += (v / 5) * w
        wsum += w
    if (ent.factors or {}).get("management_request"):
        basis.append({"factor": "management_request", "label": FACTOR_LABELS["management_request"], "value": 5, "weight": 0, "source": "Raises priority one band"})
    score = round(100 * total / wsum) if wsum else None
    pri = ""
    if score is not None:
        for floor, p in pol.priority_bands or DEFAULT_BANDS:
            if score >= floor:
                pri = p
                break
        if (ent.factors or {}).get("management_request") and pri != "critical":
            pri = list(PRI_ORDER)[PRI_ORDER[pri] + 1]
    ent.priority_score, ent.priority, ent.priority_basis = score, pri, basis
    months = ent.frequency_months or (pol.frequency_months or DEFAULT_FREQ).get(pri or "medium", 24)
    ent.next_audit_due = (_add_months(ent.last_audited_on, months) if ent.last_audited_on else timezone.localdate())
    if save:
        AuditableEntity.objects.filter(pk=ent.pk).update(priority_score=score, priority=pri, priority_basis=basis, next_audit_due=ent.next_audit_due)
    return ent


def _add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    import calendar

    return d.replace(year=d.year + y, month=m + 1, day=min(d.day, calendar.monthrange(d.year + y, m + 1)[1]))


def coverage(org, qs=None) -> dict:
    """Universe vs audited vs never audited vs overdue — by priority. Audited is not effective."""
    today = timezone.localdate()
    ents = list((qs if qs is not None else AuditableEntity.objects.filter(organization=org)).filter(status="active"))
    rows = {}
    for p in ("critical", "high", "medium", "low", ""):
        grp = [e for e in ents if (e.priority or "") == p]
        if not grp:
            continue
        audited = [e for e in grp if e.last_audited_on]
        overdue = [e for e in grp if e.next_audit_due and e.next_audit_due < today]
        rows[p or "unrated"] = {"universe": len(grp), "audited": len(audited), "never": len(grp) - len(audited), "overdue": len(overdue),
                                "planned": sum(1 for e in grp if e.engagements.exclude(status__in=["closed", "cancelled"]).exists())}
    total = len(ents)
    hi = [e for e in ents if e.priority in ("critical", "high")]
    return {"by_priority": rows, "universe": total, "audited": sum(1 for e in ents if e.last_audited_on),
            "high_risk_audited_pct": round(100 * sum(1 for e in hi if e.last_audited_on) / len(hi)) if hi else None,
            "basis": f"{total} active auditable entities; 'audited' means an audit closed — not that the area is effective", "note": NOT_ASSURANCE}


# ---------------------------------------------------------------------------------------------------------------------
# Plans — approval through the engine; changes after approval are recorded and approved
# ---------------------------------------------------------------------------------------------------------------------
def submit_plan(request, ctx, p: AuditPlan):
    if p.status not in ("review", "planning"):
        raise DomainError("Move the plan to management review before submitting it.", code="invalid_state", status_code=409)
    if not p.engagements.exclude(status="cancelled").exists():
        raise DomainError("Add the planned engagements first.", code="empty_plan", status_code=409)
    req = engine.submit(request, "assurance.plan", title=f"Audit plan {p.year}: {p.title}", description=p.objective[:300], resource_type="assurance.plan",
                        resource_id=str(p.pk), metadata={"year": p.year, "version": p.version, "sod_exclude": [str(u) for u in {p.owner_id, request.user.pk} - {None}]})
    old = p.status
    p.approval, p.status = req, "pending_approval"
    p.save(update_fields=["approval", "status", "updated_at"])
    ev(p, "status", "Submitted for approval", request.user, old, "pending_approval")


@on_decision("assurance.plan")
def _plan_decided(req, outcome):
    if outcome in ("changes_requested", "resubmitted"):
        return
    p = AuditPlan.objects.filter(pk=req.resource_id, approval_id=req.pk).first()
    if p is None:
        return
    old = p.status
    if outcome == "approved":
        p.status, p.approved_by, p.approved_on = "approved", decider(req), timezone.localdate()
        Engagement.objects.filter(plan=p, status="proposed").update(status="approved")
    else:
        p.status = "review"
    p.save(update_fields=["status", "approved_by", "approved_on", "updated_at"])
    ev(p, "status", f"Plan {outcome}", None, old, p.status)
    if p.owner_id:
        notify(p.owner, "audit.plan", f"Audit plan {p.year} {outcome.replace('_', ' ')}", link=f"/assurance/plans?open={p.pk}", module="assurance")


def change_plan(request, ctx, p: AuditPlan, d: dict) -> PlanChange:
    kind = str(d.get("kind") or "")
    reason = str(d.get("reason") or "").strip()
    if kind not in dict(PlanChange.KIND) or not reason:
        raise DomainError("Choose the change and give the reason.", code="validation_error", details=_blank(("kind", kind), ("reason", reason)))
    e = None
    if d.get("engagement_id"):
        e = Engagement.objects.filter(organization=p.organization, pk=d["engagement_id"], plan=p).first()
        if e is None:
            raise DomainError("That engagement isn't in this plan.", code="validation_error")
    before = {}
    if e is not None:
        before = {"status": e.status, "planned_start": str(e.planned_start or ""), "planned_end": str(e.planned_end or ""), "priority": e.priority,
                  "budget_hours": e.budget_hours, "scope_in": e.scope_in}
    after = {k: d[k] for k in ("planned_start", "planned_end", "priority", "budget_hours", "scope_in", "title", "entity_id", "audit_type") if d.get(k) not in (None, "")}
    if kind == "remove" and e is None:
        raise DomainError("Pick the engagement to remove.", code="validation_error")
    c = PlanChange.objects.create(organization=p.organization, plan=p, engagement=e, kind=kind, reason=reason, before=before, after=after,
                                  requested_by=request.user)
    if p.status in ("draft", "risk_assessment", "planning", "review"):  # before approval the plan itself is still being shaped
        apply_plan_change(c, request.user)
    else:
        req = engine.submit(request, "assurance.plan_change", title=f"Plan {p.year} change: {c.get_kind_display()}" + (f" — {e.number}" if e else ""),
                            description=reason[:300], resource_type="assurance.plan_change", resource_id=str(c.pk),
                            metadata={"plan": p.number, "sod_exclude": [str(request.user.pk)]})
        c.approval = req
        c.save(update_fields=["approval", "updated_at"])
    ev(p, "change", f"{c.get_kind_display()}: {reason[:200]}", request.user, change_kind=kind)
    return c


def apply_plan_change(c: PlanChange, by):
    p, e, a = c.plan, c.engagement, c.after
    if c.kind == "add":
        org = p.organization
        Engagement.objects.create(organization=org, number=engagement_number(org, p.year), plan=p, title=a.get("title") or "Added audit",
                                  audit_type=a.get("audit_type") or "operational", entity_id=a.get("entity_id"), objective=a.get("scope_in") or "To be defined",
                                  priority=a.get("priority") or "medium", status="approved" if p.status not in ("draft", "risk_assessment", "planning", "review") else "proposed",
                                  planned_start=a.get("planned_start"), planned_end=a.get("planned_end"))
    elif e is not None:
        if c.kind == "remove":
            e.status, e.cancel_reason = "cancelled", f"Removed from plan: {c.reason}"[:300]
        for f in ("planned_start", "planned_end", "priority", "budget_hours", "scope_in"):
            if f in a:
                setattr(e, f, a[f])
        e.save()
    c.status, c.decided_by, c.decided_on = "applied", by if getattr(by, "pk", None) else None, timezone.localdate()
    c.save(update_fields=["status", "decided_by", "decided_on", "updated_at"])
    if p.status in ("approved", "active"):
        AuditPlan.objects.filter(pk=p.pk).update(version=p.version + 1, status="active" if p.status == "active" else p.status)


@on_decision("assurance.plan_change")
def _plan_change_decided(req, outcome):
    if outcome in ("changes_requested", "resubmitted"):
        return
    c = PlanChange.objects.filter(pk=req.resource_id, approval_id=req.pk).select_related("plan", "engagement").first()
    if c is None:
        return
    if outcome == "approved":
        apply_plan_change(c, decider(req))
    else:
        c.status, c.decided_by, c.decided_on = "rejected", decider(req), timezone.localdate()
        c.save(update_fields=["status", "decided_by", "decided_on", "updated_at"])
    ev(c.plan, "change", f"Change {c.get_kind_display()} {outcome}")


# ---------------------------------------------------------------------------------------------------------------------
# Team & independence
# ---------------------------------------------------------------------------------------------------------------------
def independence_conflicts(e: Engagement, user) -> list[str]:
    """Structural conflicts the system can see. Declarations cover what it can't."""
    from .models import AuditorProfile

    uid = getattr(user, "pk", user)
    out = []
    if e.entity_id and e.entity.owner_id == uid:
        out.append("Owns the auditable entity")
    if e.sponsor_id == uid:
        out.append("Sponsors the audit (auditee management)")
    if e.controls.filter(owner_id=uid).exists():
        out.append("Owns a control in scope")
    if e.risks.filter(owner_id=uid).exists():
        out.append("Owns a risk in scope")
    unit = e.org_unit_id or (e.entity.org_unit_id if e.entity_id else None)
    if unit:
        prof = AuditorProfile.objects.filter(organization_id=e.organization_id, user_id=uid).first()
        cool = policy(e.organization).cooling_off_months
        if prof and prof.managed_units.filter(pk=unit).exists() and (prof.managed_until is None or prof.managed_until >= _add_months(timezone.localdate(), -cool)):
            out.append(f"Managed or operated this area within {cool} months")
    return out


def add_member(request, ctx, e: Engagement, d: dict) -> TeamMember:
    from apps.users.models import User

    if not ctx.has("assurance.engagement.edit"):
        raise DomainError("You can't staff this engagement.", code="forbidden", status_code=403)
    u = User.objects.filter(pk=d.get("user_id")).first()
    role = str(d.get("role") or "auditor")
    if u is None or role not in dict(TeamMember.ROLE):
        raise DomainError("Choose the person and their role.", code="validation_error")
    from apps.access.models import OSAccount

    if not OSAccount.objects.filter(organization=e.organization, user=u).exists():
        raise DomainError("That person has no Business OS account in this organization.", code="validation_error")
    m, _ = TeamMember.objects.update_or_create(engagement=e, user=u, defaults={"organization": e.organization, "role": role,
                                                                                  "hours_planned": int(d.get("hours_planned") or 0)})
    conflicts = independence_conflicts(e, u)
    if conflicts and m.independence != "waived":
        m.independence = "conflict"
        m.declaration = {**(m.declaration or {}), "system": conflicts}
        m.save(update_fields=["independence", "declaration", "updated_at"])
    ev(e, "team", f"{u.full_name or u.email} added as {m.get_role_display()}" + (f" — conflict: {', '.join(conflicts)}" if conflicts else ""), request.user)
    record(request, "assurance.engagement.team", category="update", module="assurance", resource=e, new={"user": str(u.pk), "role": role})
    notify(u, "audit.assigned", f"Assigned to audit {e.number}", body=f"{e.title} — {m.get_role_display()}. Please complete your independence declaration.",
           link=f"/assurance/engagements/{e.pk}", module="assurance")
    return m


def declare(request, ctx, e: Engagement, d: dict) -> TeamMember:
    m = member(e, request.user)
    if m is None:
        raise DomainError("You're not on this engagement's team.", code="not_on_team", status_code=403)
    keys = ("conflict", "previous_ownership", "operational_involvement", "personal_relationship", "other")
    decl = {k: bool(d.get(k)) for k in keys}
    decl["note"] = str(d.get("note") or "")[:1000]
    if any(decl[k] for k in keys) and not decl["note"]:
        raise DomainError("Describe the potential conflict.", code="validation_error", details={"note": ["Required."]})
    system = independence_conflicts(e, request.user)
    m.declaration = {**decl, "system": system}
    m.declared_on = timezone.localdate()
    if m.independence != "waived":
        m.independence = "conflict" if (system or any(decl[k] for k in keys)) else "clear"
    m.save(update_fields=["declaration", "declared_on", "independence", "updated_at"])
    ev(e, "independence", f"{request.user.full_name or request.user.email}: {m.get_independence_display()}", request.user)
    if m.independence == "conflict":
        hoa = head_of_audit(e.organization)
        if hoa:
            notify(hoa, "audit.independence", f"Independence conflict on {e.number}", body=f"{request.user.full_name or request.user.email} — review or reassign",
                   link=f"/assurance/engagements/{e.pk}?tab=team", module="assurance", priority="high")
    return m


def waive(request, ctx, e: Engagement, d: dict) -> TeamMember:
    if not ctx.has("assurance.engagement.approve"):
        raise DomainError("Only the head of audit can waive an independence conflict.", code="forbidden", status_code=403)
    m = e.team.filter(pk=d.get("member_id")).first()
    reason = str(d.get("reason") or "").strip()
    if m is None or not reason:
        raise DomainError("Pick the team member and give the reason.", code="validation_error")
    if m.user_id == request.user.pk:
        raise DomainError("You can't waive your own conflict.", code="sod", status_code=403)
    if "Owns the auditable entity" in (m.declaration or {}).get("system", []) or "Owns a control in scope" in (m.declaration or {}).get("system", []):
        raise DomainError("Owners of the area or its controls can't audit it — reassign instead.", code="sod", status_code=403)
    m.independence, m.waived_by, m.waiver_reason = "waived", request.user, reason[:300]
    m.save(update_fields=["independence", "waived_by", "waiver_reason", "updated_at"])
    ev(e, "independence", f"Conflict waived for {m.user.full_name or m.user.email}: {reason[:200]}", request.user)
    return m


def require_independent(ctx, e: Engagement, what="perform audit work"):
    """The person doing audit work must be on the team, declared, and free of conflicts (or formally waived)."""
    m = member(e, ctx.user)
    if m is None and ctx.user.pk not in (e.lead_id, e.manager_id, e.reviewer_id):
        raise DomainError(f"Only the engagement team can {what}.", code="not_on_team", status_code=403)
    if m is not None and (m.independence in ("pending", "conflict")):
        raise DomainError("Complete your independence declaration first (or have the conflict resolved)." if m.independence == "pending"
                          else "You have an unresolved independence conflict on this engagement.", code="independence", status_code=403)
    if m is None and independence_conflicts(e, ctx.user):
        raise DomainError("You have an independence conflict on this engagement.", code="independence", status_code=403)


# ---------------------------------------------------------------------------------------------------------------------
# Engagement lifecycle
# ---------------------------------------------------------------------------------------------------------------------
ENGAGEMENT_FLOW = {"proposed": ["approved", "cancelled"], "approved": ["scheduled", "planning", "cancelled"], "scheduled": ["planning", "cancelled"],
                   "planning": ["fieldwork", "cancelled"], "fieldwork": ["review", "planning", "cancelled"], "review": ["draft_report", "fieldwork"],
                   "draft_report": ["management_response", "review"], "management_response": ["final_report", "draft_report"],
                   "final_report": ["follow_up", "closed"], "follow_up": ["closed"], "closed": [], "cancelled": []}
SCOPE_FIELDS = ("objective", "scope_in", "scope_out", "population", "period_start", "period_end", "criteria")


def engagement_guard(ctx, request, e: Engagement, to, data):
    today = timezone.localdate()
    if to == "cancelled":
        reason = str(data.get("reason") or "").strip()
        if not reason:
            raise DomainError("Say why the engagement is cancelled.", code="validation_error")
        e.cancel_reason = reason[:300]
    if to == "planning" and not e.methodology_snapshot and e.methodology_id:
        m = e.methodology
        e.methodology_snapshot = {"code": m.code, "name": m.name, "version": m.version, "phases": m.phases}
    if to == "fieldwork":
        missing = _blank(("objective", e.objective), ("scope_in", e.scope_in))
        if not e.criteria:
            missing["criteria"] = ["Say what the audit assesses against."]
        if not e.lead_id:
            missing["lead_id"] = ["Required."]
        if missing:
            raise DomainError("Objective, scope, criteria and the audit lead come first.", code="validation_error", details=missing)
        if not e.team.filter(independence__in=["clear", "waived"]).exists():
            raise DomainError("At least one team member must have a clear independence declaration.", code="independence", status_code=409)
        if not e.procedures.exists():
            raise DomainError("Build the audit program (procedures) before fieldwork.", code="no_program", status_code=409)
        e.actual_start = e.actual_start or today
    if to == "review":
        if e.procedures.filter(status__in=["planned", "in_progress", "returned"]).exists():
            raise DomainError("Every procedure must be performed (or recorded as unable to test) first.", code="procedures_open", status_code=409)
        if e.requests.filter(status__in=OPEN_REQUEST).exists():
            raise DomainError("Close outstanding evidence requests — or record a scope limitation — before review.", code="requests_open", status_code=409)
    if to == "draft_report":
        if e.procedures.exclude(status="reviewed").exists():
            raise DomainError("Every procedure needs a reviewer's sign-off.", code="unreviewed", status_code=409)
        if e.findings.filter(status="draft").exists():
            raise DomainError("Issue or withdraw draft findings first.", code="draft_findings", status_code=409)
        if e.papers.filter(status__in=["draft", "prepared", "returned"]).exists():
            raise DomainError("Working papers must be reviewed before reporting.", code="unreviewed", status_code=409)
        e.actual_end = e.actual_end or today
    if to == "management_response" and not e.reports.filter(kind="engagement").exclude(status="superseded").exists():
        raise DomainError("Prepare the draft report first.", code="no_report", status_code=409)
    if to == "final_report" and not e.reports.filter(kind="engagement", status="final").exists():
        raise DomainError("The report must be finalized (quality review and approval) first.", code="report_not_final", status_code=409)
    if to == "closed":
        if ctx.user.pk == e.lead_id:
            raise DomainError("The audit lead doesn't close their own engagement — the head of audit does.", code="sod", status_code=403)
        if e.findings.filter(status__in=[*OPEN_FINDING, "validated"]).exists() and e.status != "follow_up":
            raise DomainError("Open findings move the engagement to follow-up, not closure.", code="findings_open", status_code=409)
        if e.findings.filter(status__in=OPEN_FINDING).exists():
            raise DomainError("Findings are still open — close them after validation first.", code="findings_open", status_code=409)
        if policy(e.organization).qa_required and not e.quality_reviews.filter(stage="closure", result="pass").exists():
            raise DomainError("A closure quality review must pass first.", code="qa_required", status_code=409)


def engagement_after(ctx, request, e: Engagement, from_, to, data):
    if to in ("final_report", "closed") and e.entity_id:
        ent = e.entity
        ent.last_audited_on = e.actual_end or timezone.localdate()
        ent.save(update_fields=["last_audited_on", "updated_at"])
        prioritize(ent)
    if to == "closed":
        Engagement.objects.filter(pk=e.pk).update(actual_end=e.actual_end or timezone.localdate())
    if to == "fieldwork":
        for m in e.team.select_related("user"):
            notify(m.user, "audit.starting", f"Fieldwork started: {e.number}", body=e.title, link=f"/assurance/engagements/{e.pk}", module="assurance")
    if to in ("final_report",) and e.plan_id:
        plan = e.plan
        if plan.status == "approved":
            AuditPlan.objects.filter(pk=plan.pk).update(status="active")


def engagement_saved(ctx, request, e: Engagement, data, changed=None):
    """Scope is recorded on every change; once fieldwork has started a scope change needs approval (scope-change action)."""
    changed = changed or {}
    scoped = [f for f in SCOPE_FIELDS if f in changed]
    if not scoped:
        return
    if e.status in ("fieldwork", "review", "draft_report", "management_response", "final_report", "follow_up", "closed"):
        raise DomainError("Scope is fixed once fieldwork starts — request a scope change instead.", code="use_scope_change", status_code=409)
    for f in scoped:
        c = changed[f] if isinstance(changed[f], dict) else {"from": "", "to": getattr(e, f)}
        old, new = c.get("from"), c.get("to")
        ScopeChange.objects.create(organization=e.organization, engagement=e, field=f, before=str(old)[:4000], after=str(new)[:4000],
                                   reason=str(data.get("change_reason") or "Planning update")[:1000], requested_by=request.user, status="applied")


def request_scope_change(request, ctx, e: Engagement, d: dict) -> ScopeChange:
    require_team(ctx, e, "change the scope")
    f, reason = str(d.get("field") or ""), str(d.get("reason") or "").strip()
    if f not in SCOPE_FIELDS or not reason or "value" not in d:
        raise DomainError("Choose the scope field, the new value and the reason.", code="validation_error")
    c = ScopeChange.objects.create(organization=e.organization, engagement=e, field=f, before=json.dumps(getattr(e, f), default=str)[:4000],
                                   after=json.dumps(d["value"], default=str)[:4000], reason=reason, requested_by=request.user, status="pending")
    req = engine.submit(request, "assurance.scope_change", title=f"Scope change {e.number}: {f.replace('_', ' ')}", description=reason[:300],
                        resource_type="assurance.scope_change", resource_id=str(c.pk), metadata={"engagement": e.number, "sod_exclude": [str(request.user.pk)]})
    c.approval = req
    c.save(update_fields=["approval", "updated_at"])
    ev(e, "scope", f"Scope change requested ({f}): {reason[:200]}", request.user)
    return c


@on_decision("assurance.scope_change")
def _scope_decided(req, outcome):
    if outcome in ("changes_requested", "resubmitted"):
        return
    c = ScopeChange.objects.filter(pk=req.resource_id, approval_id=req.pk).select_related("engagement").first()
    if c is None:
        return
    if outcome == "approved":
        e = c.engagement
        v = json.loads(c.after)
        if c.field in ("period_start", "period_end"):
            v = date.fromisoformat(str(v)[:10]) if v else None
        Engagement.objects.filter(pk=e.pk).update(**{c.field: v})
        c.status = "applied"
    else:
        c.status = "rejected"
    c.save(update_fields=["status", "updated_at"])
    ev(c.engagement, "scope", f"Scope change ({c.field}) {outcome}", decider(req))


# ---------------------------------------------------------------------------------------------------------------------
# Procedures, working papers, evidence, requests
# ---------------------------------------------------------------------------------------------------------------------
def procedure_guard(ctx, request, p: Procedure, to, data):
    e = p.engagement
    if to in ("in_progress", "performed"):
        if e.status not in ("planning", "fieldwork"):
            raise DomainError("Procedures are performed during planning or fieldwork.", code="invalid_state", status_code=409)
        require_independent(ctx, e)
        if p.control_id and p.control.owner_id == ctx.user.pk:
            raise DomainError("You own this control — someone independent tests it.", code="sod", status_code=403)
    if to == "performed":
        if not p.result:
            raise DomainError("Record the result.", code="validation_error", details={"result": ["Required."]})
        if p.result in ("pass_exception", "fail", "unable") and not p.result_note.strip():
            raise DomainError("Explain the exception, failure or why it couldn't be tested.", code="validation_error", details={"result_note": ["Required."]})
        if p.result in ("pass", "pass_exception", "fail") and not (p.evidence.exclude(status__in=["rejected", "superseded"]).exists() or p.papers.exists()):
            raise DomainError("Attach the evidence or working paper the conclusion relies on.", code="evidence_required", status_code=409)
        if not p.conclusion.strip():
            raise DomainError("Write the conclusion.", code="validation_error", details={"conclusion": ["Required."]})
        p.performed_by, p.performed_on = ctx.user, timezone.localdate()
    if to in ("reviewed", "returned"):
        if ctx.user.pk == p.performed_by_id:
            raise DomainError("Someone other than the auditor who performed it reviews the procedure.", code="sod", status_code=403)
        if not (ctx.has("assurance.workpaper.review") or ctx.user.pk in (e.reviewer_id, e.manager_id, e.lead_id)):
            raise DomainError("Only a reviewer can sign off procedures.", code="forbidden", status_code=403)
        if to == "returned" and not str(data.get("reason") or "").strip():
            raise DomainError("Say what needs rework.", code="validation_error")
        p.reviewed_by, p.reviewed_on = ctx.user, timezone.localdate()
        p.review_note = str(data.get("reason") or p.review_note)[:2000]


def procedure_after(ctx, request, p: Procedure, from_, to, data):
    if to == "returned" and p.performed_by_id:
        notify(p.performed_by, "audit.review", f"Procedure returned: {p.number}", body=data.get("reason") or p.title,
               link=f"/assurance/engagements/{p.engagement_id}?tab=program", module="assurance")
    if to == "performed":
        e = p.engagement
        for u in {e.reviewer, e.manager} - {None}:
            notify(u, "audit.review", f"Ready for review: {p.number}", body=p.title, link=f"/assurance/engagements/{e.pk}?tab=program", module="assurance",
                   dedupe_key=f"aud-prc-{p.pk}-{p.performed_on}")


def paper_guard(ctx, request, w: WorkingPaper, to, data):
    e = w.engagement
    if to == "prepared":
        require_independent(ctx, e, "prepare working papers")
        if not (w.body.strip() or w.structure):
            raise DomainError("The working paper is empty.", code="validation_error")
        w.prepared_by = w.prepared_by or ctx.user
    if to in ("reviewed", "returned"):
        if ctx.user.pk == w.prepared_by_id:
            raise DomainError("You can't review your own working paper.", code="sod", status_code=403)
        if not (ctx.has("assurance.workpaper.review") or ctx.user.pk in (e.reviewer_id, e.manager_id, e.lead_id)):
            raise DomainError("Only a reviewer can sign off working papers.", code="forbidden", status_code=403)
        if to == "returned" and not str(data.get("reason") or "").strip():
            raise DomainError("Add the review comment.", code="validation_error")
        w.reviewed_by, w.reviewed_on, w.review_note = ctx.user, timezone.localdate(), str(data.get("reason") or w.review_note)[:4000]


def new_paper_version(request, ctx, w: WorkingPaper) -> WorkingPaper:
    if w.status != "reviewed":
        raise DomainError("Only a reviewed (locked) paper gets a new version — edit the draft instead.", code="invalid_state", status_code=409)
    require_independent(ctx, w.engagement, "revise working papers")
    if w.engagement.status in ("final_report", "follow_up", "closed"):
        raise DomainError("The engagement's report is final; working papers are frozen.", code="frozen", status_code=409)
    n = WorkingPaper.objects.create(organization=w.organization, number=w.number, engagement=w.engagement, procedure=w.procedure, kind=w.kind, title=w.title,
                                    body=w.body, structure=w.structure, evidence_refs=w.evidence_refs, version=w.version + 1, supersedes=w, prepared_by=request.user)
    WorkingPaper.objects.filter(pk=w.pk).update(status="superseded")
    ev(w, "version", f"Superseded by version {n.version}", request.user)
    return n


def evidence_guard(ctx, request, x: AuditEvidence, to, data):
    if to in ("accepted", "rejected"):
        if ctx.user.pk in (x.uploaded_by_id, x.provided_by_id):
            raise DomainError("Evidence is reviewed by someone other than who provided or uploaded it.", code="sod", status_code=403)
        require_independent(ctx, x.engagement, "review evidence")
        if to == "rejected" and not str(data.get("reason") or "").strip():
            raise DomainError("Say why the evidence is rejected.", code="validation_error")
        x.reviewed_by = ctx.user


def evidence_after(ctx, request, x: AuditEvidence, from_, to, data):
    r = x.request
    if r is not None and r.status in ("submitted", "under_review"):
        new = "accepted" if to == "accepted" else "resubmission"
        EvidenceRequest.objects.filter(pk=r.pk).update(status=new, review_note=str(data.get("reason") or "")[:2000])
        ev(r, "status", f"Evidence {x.number} {to}", request.user, r.status, new)
        notify(r.owner, "audit.evidence", f"Evidence {('accepted' if to == 'accepted' else 'needs resubmission')}: {r.number}", body=data.get("reason") or r.title,
               link="/assurance/my-work", module="assurance")


def replace_evidence(request, ctx, x: AuditEvidence, d: dict) -> AuditEvidence:
    """Accepted evidence is never edited — a replacement is a new version; the old one stays for the record."""
    require_independent(ctx, x.engagement, "replace evidence")
    if x.engagement.status in ("final_report", "follow_up", "closed") and not ctx.has("assurance.engagement.approve"):
        raise DomainError("The report is final — evidence is frozen.", code="frozen", status_code=409)
    reason = str(d.get("reason") or "").strip()
    if not reason or not (d.get("document_id") or d.get("reference")):
        raise DomainError("Give the replacement (document or reference) and the reason.", code="validation_error")
    n = AuditEvidence.objects.create(
        organization=x.organization, number=x.number, engagement=x.engagement, procedure=x.procedure, request=x.request, finding=x.finding, action=x.action,
        title=x.title, kind=x.kind, description=f"{x.description}\n\nReplacement: {reason}".strip(), document=doc_ok(ctx, d.get("document_id")),
        reference=str(d.get("reference") or ""), source=x.source, collected_on=timezone.localdate(), provided_by=x.provided_by, uploaded_by=request.user,
        classification=x.classification, version=x.version + 1, supersedes=x, sha256=str(d.get("sha256") or ""))
    AuditEvidence.objects.filter(pk=x.pk).update(status="superseded")
    ev(x, "replaced", f"Superseded by v{n.version}: {reason[:200]}", request.user)
    record(request, "assurance.evidence.replaced", category="update", module="assurance", resource=x, new={"version": n.version, "reason": reason[:200]})
    return n


REQUEST_FLOW = {"requested": ["acknowledged", "in_progress", "closed"], "acknowledged": ["in_progress", "closed"], "in_progress": ["closed"],
                "submitted": ["under_review"], "under_review": ["accepted", "resubmission"], "resubmission": ["closed"], "accepted": ["closed"],
                "rejected": ["closed"], "closed": []}


def request_guard(ctx, request, r: EvidenceRequest, to, data):
    if to in ("acknowledged", "in_progress") and ctx.user.pk != r.owner_id:
        raise DomainError("The request owner acknowledges it.", code="forbidden", status_code=403)
    if to in ("under_review", "accepted", "resubmission"):
        require_independent(ctx, r.engagement, "review evidence")
        if to == "resubmission" and not str(data.get("reason") or "").strip():
            raise DomainError("Say what's missing.", code="validation_error")
        r.review_note = str(data.get("reason") or r.review_note)[:2000]
    if to == "accepted" and not r.evidence.filter(status="accepted").exists():
        raise DomainError("Accept the submitted evidence item(s) first.", code="evidence_required", status_code=409)
    if to == "closed" and r.status in ("requested", "acknowledged", "in_progress", "resubmission") and not str(data.get("reason") or "").strip():
        raise DomainError("Closing without evidence needs a reason (and usually a scope limitation).", code="validation_error")


def request_saved(ctx, request, r: EvidenceRequest, data, *rest):
    if r.owner_id and not rest:
        notify(r.owner, "audit.request", f"Evidence requested: {r.number}", body=f"{r.title} — due {r.due_on}", link="/assurance/my-work", module="assurance",
               priority="high" if r.priority in ("high", "critical") else "normal")


def respond_request(request, ctx, r: EvidenceRequest, d: dict) -> AuditEvidence:
    """The business owner submits evidence. It goes into the index as submitted; an auditor reviews it."""
    if request.user.pk != r.owner_id:
        raise DomainError("Only the person the request was sent to can respond.", code="forbidden", status_code=403)
    if r.status not in ("requested", "acknowledged", "in_progress", "resubmission"):
        raise DomainError("This request isn't waiting for evidence.", code="invalid_state", status_code=409)
    if r.engagement.status in ("final_report", "follow_up", "closed", "cancelled"):
        raise DomainError("The audit's fieldwork is over.", code="invalid_state", status_code=409)
    title = str(d.get("title") or r.title).strip()
    if not (d.get("document_id") or str(d.get("reference") or "").strip()):
        raise DomainError("Attach a document or give the system reference.", code="validation_error", details={"reference": ["Required."]})
    doc = doc_ok(ctx, d.get("document_id"))
    with transaction.atomic():
        x = AuditEvidence.objects.create(organization=r.organization, number=num(r.organization, "aud_evidence"), engagement=r.engagement, procedure=r.procedure,
                                         request=r, title=title[:200], kind=str(d.get("kind") or "document"), description=str(d.get("note") or "")[:4000],
                                         document=doc, reference=str(d.get("reference") or "")[:200], source="Business owner",
                                         sha256=(doc.versions.order_by("-version").values_list("sha256", flat=True).first() or "") if doc else "",
                                         collected_on=timezone.localdate(), provided_by=request.user, uploaded_by=request.user,
                                         classification=r.engagement.classification if r.engagement.classification in CONFIDENTIAL else "internal")
        old = r.status
        r.status, r.response = "submitted", str(d.get("note") or r.response)[:4000]
        r.save(update_fields=["status", "response", "updated_at"])
    ev(r, "status", f"Evidence {x.number} submitted", request.user, old, "submitted")
    if r.requested_by_id:
        notify(r.requested_by, "audit.evidence", f"Evidence submitted: {r.number}", body=r.title, link=f"/assurance/engagements/{r.engagement_id}?tab=requests",
               module="assurance")
    return x


# ---------------------------------------------------------------------------------------------------------------------
# Findings — structured, independently reviewed before issue, repeat-aware
# ---------------------------------------------------------------------------------------------------------------------
_WORD = re.compile(r"[a-z0-9]{3,}")
_STOP = {"the", "and", "for", "not", "are", "was", "with", "without", "from", "that", "this", "have", "has", "been", "all", "any", "per"}


def _tokens(text):
    return {w for w in _WORD.findall((text or "").lower()) if w not in _STOP}


def similar(f: AuditFinding, n=5) -> list[dict]:
    """Earlier findings on the same entity, control or org unit with similar wording. A suggestion for an auditor — never
    an automatic repeat."""
    pol = policy(f.organization)
    since = timezone.localdate() - timedelta(days=365 * pol.repeat_lookback_years)
    near = Q(pk__in=[])
    for fld in ("entity_id", "control_id", "org_unit_id", "risk_id"):
        v = getattr(f, fld)
        if v:
            near |= Q(**{fld: v})
    base = AuditFinding.objects.filter(near, organization_id=f.organization_id, created_at__date__gte=since).exclude(pk=f.pk).exclude(engagement_id=f.engagement_id)
    mine = _tokens(f"{f.title} {f.condition} {f.criteria}")
    out = []
    for o in base.exclude(status="draft")[:200]:
        theirs = _tokens(f"{o.title} {o.condition} {o.criteria}")
        if not mine or not theirs:
            continue
        sim = len(mine & theirs) / len(mine | theirs)
        same_control = bool(f.control_id and f.control_id == o.control_id)
        if sim >= 0.25 or (same_control and sim >= 0.1):
            out.append({"id": str(o.pk), "number": o.number, "title": o.title, "engagement": o.engagement.number, "similarity": round(sim, 2),
                        "same_control": same_control, "status": o.status})
    return sorted(out, key=lambda x: -x["similarity"])[:n]


def finding_saved(ctx, request, f: AuditFinding, data, *rest):
    if not rest:  # created
        e = f.engagement
        require_independent(ctx, e, "raise findings")
        f.raised_by = f.raised_by or ctx.user
        f.entity = f.entity or e.entity
        f.org_unit = f.org_unit or e.org_unit or (e.entity.org_unit if e.entity_id else None)
        f.save()
    if f.status == "draft":
        AuditFinding.objects.filter(pk=f.pk).update(repeat_candidates=similar(f))


def finding_guard(ctx, request, f: AuditFinding, to, data):
    pol = policy(f.organization)
    today = timezone.localdate()
    e = f.engagement
    if to == "open":  # issue
        need = [("criteria", f.criteria), ("condition", f.condition)]
        if SEV_ORDER[f.severity] >= 1:
            need += [("cause", f.cause), ("effect", f.effect), ("recommendation", f.recommendation)]
        missing = _blank(*need)
        if not f.owner_id:
            missing["owner_id"] = ["The management owner who will respond."]
        if missing:
            raise DomainError("Criteria, condition, cause, effect and recommendation are kept separate and all needed.", code="validation_error", details=missing)
        if ctx.user.pk == f.raised_by_id:
            raise DomainError("A reviewer — not the auditor who raised it — issues a finding.", code="sod", status_code=403)
        if not (ctx.has("assurance.finding.approve") or ctx.user.pk in (e.reviewer_id, e.manager_id)):
            raise DomainError("Only an audit reviewer issues findings.", code="forbidden", status_code=403)
        if f.owner_id and on_team(e, f.owner):
            raise DomainError("The management owner can't be on the audit team.", code="sod", status_code=403)
        if f.repeat_candidates and not data.get("repeat_reviewed") and not f.repeat_of_id:
            raise DomainError("Similar earlier findings exist — confirm or dismiss the repeat before issuing.", code="repeat_check", status_code=409,
                              details={"candidates": f.repeat_candidates})
        f.reviewed_by, f.issued_on = ctx.user, today
        if not f.due_on:
            days = (pol.severity_due_days or DEFAULT_DUE).get(f.severity, 90)
            f.due_on = today + timedelta(days=days) if days else None
            f.due_basis = "standard"
        f.original_due_on = f.original_due_on or f.due_on
    if to == "validated":
        raise DomainError("Validation is recorded with a validation test.", code="use_validation", status_code=409)
    if to == "awaiting_validation":
        if f.actions.exclude(status__in=["complete", "validated", "cancelled"]).exists():
            raise DomainError("Management must complete every corrective action first.", code="actions_open", status_code=409)
        if not f.actions.exclude(status="cancelled").exists():
            raise DomainError("There are no corrective actions to validate.", code="no_action", status_code=409)
    if to == "closed":
        if ctx.user.pk in (f.owner_id, f.raised_by_id) or f.actions.filter(owner_id=ctx.user.pk).exists():
            raise DomainError("Closure is by an auditor independent of the finding's author and its owners.", code="sod", status_code=403)
        if not (ctx.has("assurance.action.validate") and (ctx.has("assurance.finding.approve") or ctx.user.pk in (e.lead_id, e.manager_id))):
            raise DomainError("Only audit leadership closes findings.", code="forbidden", status_code=403)
        needs_val = f.severity in (pol.validation_required or [])
        if needs_val and f.status != "validated":
            raise DomainError("This finding needs an auditor's validation of the fix before it closes.", code="validation_required", status_code=409)
        if not needs_val and f.status not in ("validated", "action_complete", "management_response", "awaiting_validation"):
            raise DomainError("Management must respond first.", code="invalid_state", status_code=409)
        f.closed_on, f.closed_by = today, ctx.user
    if to == "accepted_risk":
        from apps.grc.models import Risk

        if not f.risk_id or not Risk.objects.filter(pk=f.risk_id, status="accepted").exists():
            raise DomainError("Accepting the risk is decided in Risk & Compliance — link the finding to a risk with an approved acceptance.",
                              code="no_acceptance", status_code=409)
        f.closed_on, f.closed_by = today, ctx.user
    if to == "reopened":
        if not str(data.get("reason") or "").strip():
            raise DomainError("Say why the finding is reopened.", code="validation_error")
        require_independent(ctx, e, "reopen findings")
        f.reopen_count += 1
        f.closed_on = None


def finding_after(ctx, request, f: AuditFinding, from_, to, data):
    e = f.engagement
    if to == "open":
        if f.owner_id:
            notify(f.owner, "audit.finding", f"Audit finding issued: {f.number}", body=f"{f.title} — your response is required",
                   link=f"/assurance/my-work?finding={f.pk}", module="assurance", priority="high" if SEV_ORDER[f.severity] >= 3 else "normal")
        if f.severity == "critical" or f.repeat_of_id:
            escalate_finding(f, "Critical finding" if f.severity == "critical" else f"Repeat of {f.repeat_of.number}", request.user)
    if to == "reopened":
        for u in {f.owner} | {a.owner for a in f.actions.all()} - {None}:
            notify(u, "audit.reopened", f"Finding reopened: {f.number}", body=data.get("reason") or f.title, link=f"/assurance/my-work?finding={f.pk}",
                   module="assurance", priority="high")
    if to in ("closed", "accepted_risk") and e.status == "follow_up" and not e.findings.filter(status__in=OPEN_FINDING).exists():
        hoa = head_of_audit(e.organization)
        if hoa:
            notify(hoa, "audit.follow_up", f"All findings closed on {e.number}", body="Ready for closure review", link=f"/assurance/engagements/{e.pk}", module="assurance")


def confirm_repeat(request, ctx, f: AuditFinding, d: dict):
    require_independent(ctx, f.engagement, "assess repeat findings")
    if f.status != "draft":
        raise DomainError("Repeat assessment happens before the finding is issued.", code="invalid_state", status_code=409)
    target = d.get("repeat_of")
    if target:
        prev = AuditFinding.objects.filter(organization=f.organization, pk=target).exclude(pk=f.pk).first()
        if prev is None:
            raise DomainError("That earlier finding wasn't found.", code="validation_error")
        f.repeat_of = prev
        if SEV_ORDER[f.severity] < SEV_ORDER[prev.severity]:
            f.severity = prev.severity  # a repeat is never rated lower than the original without a fresh rating
        f.save(update_fields=["repeat_of", "severity", "updated_at"])
        ev(f, "repeat", f"Confirmed repeat of {prev.number}", request.user)
    else:
        f.repeat_candidates = []
        f.save(update_fields=["repeat_candidates", "updated_at"])
        ev(f, "repeat", f"Repeat candidates dismissed: {str(d.get('reason') or '')[:200]}", request.user)


def escalate_finding(f: AuditFinding, why, by=None):
    AuditFinding.objects.filter(pk=f.pk).update(escalated=True)
    CommitteeItem.objects.get_or_create(organization=f.organization, finding=f, kind="finding", defaults={
        "number": num(f.organization, "aud_committee"), "title": f"{f.number}: {f.title}", "summary": why, "engagement": f.engagement,
        "raised_by": by if getattr(by, "pk", None) else None})
    hoa = head_of_audit(f.organization)
    if hoa:
        notify(hoa, "audit.escalation", f"{why}: {f.number}", body=f.title, link=f"/assurance/findings?open={f.pk}", module="assurance", priority="high",
               dedupe_key=f"aud-esc-{f.pk}-{why[:20]}")
    ev(f, "escalated", why, by)


def respond(request, ctx, f: AuditFinding, d: dict) -> ManagementResponse:
    """Management's response — only the finding owner (management), never the audit team."""
    if request.user.pk != f.owner_id:
        raise DomainError("Only the finding's management owner responds.", code="forbidden", status_code=403)
    if on_team(f.engagement, request.user):
        raise DomainError("Audit team members can't respond on management's behalf.", code="sod", status_code=403)
    if f.status not in ("open", "management_response", "reopened"):
        raise DomainError("This finding isn't waiting for a response.", code="invalid_state", status_code=409)
    pos = str(d.get("position") or "")
    expl = str(d.get("explanation") or "").strip()
    if pos not in ("agree", "partial", "disagree") or not expl:
        raise DomainError("Give your position and explanation.", code="validation_error", details=_blank(("position", pos), ("explanation", expl)))
    plan = str(d.get("action_plan") or "").strip()
    target = d.get("target_date")
    if pos in ("agree", "partial") and f.severity != "observation" and not (plan and target):
        raise DomainError("Agreeing means committing to an action plan with a target date.", code="validation_error",
                          details=_blank(("action_plan", plan), ("target_date", target)))
    from apps.users.models import User

    owner = User.objects.filter(pk=d.get("action_owner_id")).first() if d.get("action_owner_id") else request.user
    with transaction.atomic():
        r = ManagementResponse.objects.create(organization=f.organization, finding=f, position=pos, disputes=[x for x in (d.get("disputes") or [])
                                                                                                              if x in ("finding", "severity", "recommendation")],
                                              explanation=expl, action_plan=plan, action_owner=owner, target_date=target or None, responded_by=request.user)
        f.management_position = pos
        if pos == "disagree" or r.disputes:
            f.disagreement = {**(f.disagreement or {}), "management": expl, "disputes": r.disputes, "recorded_on": str(timezone.localdate())}
        old = f.status
        f.status = "management_response"
        if plan and target:
            due = date.fromisoformat(str(target)[:10])
            AuditAction.objects.create(organization=f.organization, number=num(f.organization, "aud_action"), finding=f, title=f"Action for {f.number}",
                                       plan=plan, owner=owner or request.user, due_on=due, original_due_on=due,
                                       priority={"critical": "critical", "high": "high"}.get(f.severity, "medium"))
            if f.due_on and due > f.due_on:
                f.disagreement = {**(f.disagreement or {}), "target_after_due": f"Proposed {due} is after the audit due date {f.due_on} — needs an extension"}
        f.save()
    ev(f, "response", f"Management {r.get_position_display().lower()}: {expl[:200]}", request.user, old, f.status)
    record(request, "assurance.finding.response", category="update", module="assurance", resource=f, new={"position": pos})
    e = f.engagement
    for u in {e.lead, e.manager} - {None}:
        notify(u, "audit.response", f"Management response on {f.number}: {r.get_position_display()}", body=expl[:200], link=f"/assurance/findings?open={f.pk}",
               module="assurance", priority="high" if pos == "disagree" else "normal")
    if pos == "disagree":
        CommitteeItem.objects.get_or_create(organization=f.organization, finding=f, kind="disagreement", defaults={
            "number": num(f.organization, "aud_committee"), "title": f"Management disagrees: {f.number}", "summary": expl[:1000], "engagement": e,
            "raised_by": request.user})
    return r


def audit_position(request, ctx, r: ManagementResponse, d: dict):
    """The auditor records their position on a response; a reviewer settles disagreements. Nothing is erased."""
    f = r.finding
    require_independent(ctx, f.engagement, "answer management responses")
    st = str(d.get("status") or "")
    if st not in ("accepted", "challenged", "escalated"):
        raise DomainError("Accept, challenge or escalate the response.", code="validation_error")
    r.auditor_position = str(d.get("auditor_position") or r.auditor_position)[:4000]
    if st != "accepted" and not r.auditor_position.strip():
        raise DomainError("Record the audit position.", code="validation_error")
    if d.get("reviewer_decision"):
        if ctx.user.pk == f.raised_by_id or not ctx.has("assurance.finding.approve"):
            raise DomainError("A reviewer independent of the finding's author decides disagreements.", code="sod", status_code=403)
        r.reviewer_decision, r.reviewer = str(d["reviewer_decision"])[:4000], request.user
    r.status = st
    r.save()
    if r.position == "disagree" or r.disputes:
        f.disagreement = {**(f.disagreement or {}), "auditor": r.auditor_position, "reviewer_decision": r.reviewer_decision, "escalated": st == "escalated",
                          "report_treatment": str(d.get("report_treatment") or f.disagreement.get("report_treatment") or "Both positions reported")}
        f.save(update_fields=["disagreement", "updated_at"])
    if st == "escalated":
        escalate_finding(f, "Management disagreement", request.user)
    ev(f, "audit_position", f"Response {st}", request.user)


ACTION_FLOW = {"planned": ["in_progress", "cancelled"], "in_progress": ["complete", "cancelled"], "overdue": ["in_progress", "complete", "cancelled"],
               "complete": ["in_progress"], "not_effective": ["in_progress"], "validated": [], "cancelled": []}


def action_guard(ctx, request, a: AuditAction, to, data):
    f = a.finding
    if to in ("in_progress", "complete") and ctx.user.pk not in (a.owner_id, f.owner_id):
        raise DomainError("Management (the action or finding owner) updates the action.", code="forbidden", status_code=403)
    if to == "complete":
        if not (a.implementation_note.strip() or str(data.get("reason") or "").strip()):
            raise DomainError("Describe what was implemented.", code="validation_error", details={"implementation_note": ["Required."]})
        if not a.evidence.exclude(status__in=["rejected", "superseded"]).exists():
            raise DomainError("Attach evidence of the implementation for audit to validate.", code="evidence_required", status_code=409)
        a.implementation_note = a.implementation_note or str(data.get("reason"))[:4000]
        a.completed_on, a.progress = timezone.localdate(), 100
    if to == "cancelled":
        if not ctx.has("assurance.action.validate") or ctx.user.pk in (a.owner_id, f.owner_id):
            raise DomainError("Audit (not management) agrees to cancel an action.", code="forbidden", status_code=403)
        if not str(data.get("reason") or "").strip():
            raise DomainError("Give the reason.", code="validation_error")


def action_after(ctx, request, a: AuditAction, from_, to, data):
    f = a.finding
    if to == "in_progress" and f.status in ("open", "management_response", "reopened"):
        AuditFinding.objects.filter(pk=f.pk).update(status="action_in_progress")
    if to == "complete":
        if not f.actions.exclude(status__in=["complete", "validated", "cancelled"]).exists():
            AuditFinding.objects.filter(pk=f.pk).update(status="awaiting_validation")  # management says done; audit decides
            ev(f, "status", "All actions complete — awaiting audit validation", request.user, f.status, "awaiting_validation")
            for u in {f.engagement.lead, f.engagement.manager} - {None}:
                notify(u, "audit.validation", f"Validation required: {f.number}", body=f.title, link=f"/assurance/findings?open={f.pk}", module="assurance")


def add_action_evidence(request, ctx, a: AuditAction, d: dict) -> AuditEvidence:
    if request.user.pk not in (a.owner_id, a.finding.owner_id):
        raise DomainError("The action owner submits implementation evidence.", code="forbidden", status_code=403)
    if not (d.get("document_id") or str(d.get("reference") or "").strip()):
        raise DomainError("Attach a document or give the reference.", code="validation_error")
    doc = doc_ok(ctx, d.get("document_id"))
    x = AuditEvidence.objects.create(organization=a.organization, number=num(a.organization, "aud_evidence"), engagement=a.finding.engagement, finding=a.finding,
                                     action=a, title=str(d.get("title") or f"Implementation evidence for {a.number}")[:200], kind=str(d.get("kind") or "document"),
                                     description=str(d.get("note") or "")[:4000], document=doc, reference=str(d.get("reference") or "")[:200],
                                     source="Management", collected_on=timezone.localdate(), provided_by=request.user, uploaded_by=request.user)
    ev(a, "evidence", f"{x.number} submitted", request.user)
    return x


def validate(request, ctx, f: AuditFinding, d: dict) -> Validation:
    """The auditor's independent test of the fix. Effective → validated; not effective → reopened with more action."""
    if not ctx.has("assurance.action.validate"):
        raise DomainError("Only auditors validate remediation.", code="forbidden", status_code=403)
    if request.user.pk in (f.owner_id,) or f.actions.filter(owner_id=request.user.pk).exists():
        raise DomainError("Management can't validate its own remediation.", code="sod", status_code=403)
    require_independent(ctx, f.engagement, "validate remediation")
    if f.status not in ("awaiting_validation", "action_complete"):
        raise DomainError("Validation happens once management has completed the actions.", code="invalid_state", status_code=409)
    test, result, concl = str(d.get("test_performed") or "").strip(), str(d.get("result") or ""), str(d.get("conclusion") or "").strip()
    if result not in ("effective", "partially", "not_effective") or not test or not concl:
        raise DomainError("Describe the test, the result and the conclusion.", code="validation_error",
                          details=_blank(("test_performed", test), ("result", result), ("conclusion", concl)))
    ids = [str(x) for x in (d.get("evidence") or [])]
    evid = list(AuditEvidence.objects.filter(organization=f.organization, pk__in=ids)) if ids else []
    if not evid:
        raise DomainError("Reference the evidence the validation relied on.", code="evidence_required", status_code=409)
    with transaction.atomic():
        v = Validation.objects.create(organization=f.organization, number=num(f.organization, "aud_validation"), finding=f, test_performed=test, result=result,
                                      conclusion=concl, auditor=request.user, performed_on=timezone.localdate())
        v.evidence.set(evid)
        old = f.status
        if result == "effective":
            f.status = "validated"
            f.actions.filter(status="complete").update(status="validated")
        else:
            f.status, f.reopen_count = "reopened", f.reopen_count + 1
            f.actions.filter(status="complete").update(status="not_effective")
        f.save(update_fields=["status", "reopen_count", "updated_at"])
    ev(f, "validation", f"{v.number}: {v.get_result_display()}", request.user, old, f.status)
    record(request, "assurance.finding.validated", category="update", module="assurance", resource=f, new={"result": result})
    if result != "effective":
        for u in {f.owner} | {a.owner for a in f.actions.all()} - {None}:
            notify(u, "audit.reopened", f"Remediation not effective: {f.number}", body=concl[:200], link=f"/assurance/my-work?finding={f.pk}", module="assurance",
                   priority="high")
    return v


def request_extension(request, ctx, f: AuditFinding, d: dict) -> DueDateExtension:
    a = f.actions.filter(pk=d.get("action_id")).first() if d.get("action_id") else None
    if request.user.pk not in {f.owner_id, getattr(a, "owner_id", None)}:
        raise DomainError("Management (the owner) requests extensions.", code="forbidden", status_code=403)
    reason, risk = str(d.get("reason") or "").strip(), str(d.get("risk") or "").strip()
    new = d.get("new_due_on")
    if not (reason and risk and new):
        raise DomainError("Give the new date, the reason and the risk of waiting.", code="validation_error",
                          details=_blank(("new_due_on", new), ("reason", reason), ("risk", risk)))
    new = date.fromisoformat(str(new)[:10])
    orig = (a.due_on if a else f.due_on) or timezone.localdate()
    if new <= orig:
        raise DomainError("The new date must be after the current due date.", code="validation_error")
    if f.extensions.filter(status="pending").exists():
        raise DomainError("An extension request is already waiting.", code="duplicate", status_code=409)
    x = DueDateExtension.objects.create(organization=f.organization, number=num(f.organization, "aud_extension"), finding=f, action=a, original_due_on=orig,
                                        new_due_on=new, reason=reason, risk=risk, requested_by=request.user)
    req = engine.submit(request, "assurance.extension", title=f"Extend {f.number} to {new}", description=reason[:300], resource_type="assurance.extension",
                        resource_id=str(x.pk), metadata={"finding": f.number, "severity": f.severity,
                                                         "sod_exclude": [str(u) for u in {f.owner_id, request.user.pk, getattr(a, 'owner_id', None)} - {None}]})
    x.approval = req
    x.save(update_fields=["approval", "updated_at"])
    ev(f, "extension", f"{x.number}: {orig} → {new} requested", request.user)
    return x


@on_decision("assurance.extension")
def _extension_decided(req, outcome):
    if outcome in ("changes_requested", "resubmitted"):
        return
    x = DueDateExtension.objects.filter(pk=req.resource_id, approval_id=req.pk).select_related("finding", "action").first()
    if x is None:
        return
    x.decided_by = decider(req)
    if outcome == "approved":
        x.status = "approved"
        f = x.finding
        if x.action_id:
            AuditAction.objects.filter(pk=x.action_id).update(due_on=x.new_due_on, status="in_progress", escalation_level=0)
            if f.due_on and x.new_due_on > f.due_on:
                AuditFinding.objects.filter(pk=f.pk).update(due_on=x.new_due_on, due_basis="agreed")
        else:
            AuditFinding.objects.filter(pk=f.pk).update(due_on=x.new_due_on, due_basis="agreed")
            f.actions.filter(status="overdue").update(status="in_progress", escalation_level=0)
    else:
        x.status = "rejected" if outcome == "rejected" else "cancelled"
    x.save(update_fields=["status", "decided_by", "updated_at"])
    ev(x.finding, "extension", f"{x.number} {outcome}: {x.original_due_on} → {x.new_due_on}", x.decided_by)
    if x.requested_by_id:
        notify(x.requested_by, "audit.extension", f"Extension {outcome}: {x.finding.number}", link="/assurance/my-work", module="assurance")


# ---------------------------------------------------------------------------------------------------------------------
# Quality review and reporting
# ---------------------------------------------------------------------------------------------------------------------
def quality_checks(e: Engagement) -> list[dict]:
    """System checks with their basis; the reviewer adds judgement."""
    procs = e.procedures.all()
    n = procs.count()
    fs = e.findings.exclude(status="draft")
    unsupported = [f.number for f in fs if not (f.evidence.exists() or (f.procedure_id and (f.procedure.evidence.exists() or f.procedure.papers.exists())))]
    rep = e.reports.filter(kind="engagement").exclude(status="superseded").first()
    checks = [
        ("objective", "Objective defined", bool(e.objective.strip()), ""),
        ("scope", "Scope defined", bool(e.scope_in.strip()), ""),
        ("criteria", "Criteria defined", bool(e.criteria), f"{len(e.criteria or [])} criteria"),
        ("risks", "Risks documented", e.risks.exists() or bool(e.entity_id and e.entity.risks.exists()), ""),
        ("independence", "Independence declared by the whole team", not e.team.filter(independence__in=["pending", "conflict"]).exists(),
         f"{e.team.filter(independence__in=['pending', 'conflict']).count()} open declaration(s)"),
        ("procedures", "Procedures completed and reviewed", n > 0 and not procs.exclude(status="reviewed").exists(),
         f"{procs.filter(status='reviewed').count()} of {n} reviewed"),
        ("evidence", "Evidence attached to performed procedures", not procs.filter(result__in=["pass", "pass_exception", "fail"], evidence__isnull=True, papers__isnull=True).exists(), ""),
        ("findings", "Findings supported by evidence", not unsupported, ", ".join(unsupported[:5])),
        ("conclusions", "Conclusions recorded", not procs.filter(conclusion="").exclude(status="planned").exists(), ""),
        ("responses", "Management responses captured", not fs.filter(responses__isnull=True).exclude(severity="observation").exists(),
         f"{fs.filter(responses__isnull=True).exclude(severity='observation').count()} awaiting response"),
        ("limitations", "Scope limitations recorded in the report", not e.limitations.exists() or bool(rep and rep.limitations.strip()), ""),
        ("report", "Report prepared", rep is not None, ""),
    ]
    return [{"key": k, "label": lbl, "ok": ok, "basis": basis} for k, lbl, ok, basis in checks]


def quality_review(request, ctx, e: Engagement, d: dict) -> QualityReview:
    if not ctx.has("assurance.quality.review"):
        raise DomainError("You can't perform quality reviews.", code="forbidden", status_code=403)
    if request.user.pk == e.lead_id or e.team.filter(user_id=request.user.pk, role__in=["lead", "auditor", "specialist"]).exists():
        raise DomainError("Quality review is independent of the people who did the fieldwork.", code="sod", status_code=403)
    stage = str(d.get("stage") or "")
    result = str(d.get("result") or "")
    if stage not in dict(QualityReview.STAGE) or result not in ("pass", "needs_work"):
        raise DomainError("Choose the stage and the result.", code="validation_error")
    checks = quality_checks(e)
    if result == "pass" and stage in ("report", "closure") and any(not c["ok"] for c in checks if c["key"] in ("procedures", "findings", "independence")):
        raise DomainError("Procedures, evidence support and independence checks must pass first.", code="qa_failed", status_code=409, details={"checks": checks})
    q = QualityReview.objects.create(organization=e.organization, engagement=e, stage=stage, checklist=checks + list(d.get("extra") or []), result=result,
                                     notes=str(d.get("notes") or "")[:4000], reviewer=request.user, reviewed_on=timezone.localdate())
    ev(e, "quality", f"{q.get_stage_display()} review: {q.get_result_display()}", request.user)
    return q


def report_snapshot(e: Engagement, rep: AuditReport) -> dict:
    fs = e.findings.exclude(status="draft").select_related("owner").order_by("-severity", "number")
    return {
        "engagement": e.number, "title": e.title, "type": e.get_audit_type_display(), "objective": e.objective, "scope_in": e.scope_in, "scope_out": e.scope_out,
        "period": [str(e.period_start or ""), str(e.period_end or "")], "criteria": e.criteria, "methodology": e.methodology_snapshot or rep.methodology,
        "conclusion": rep.overall_conclusion, "rationale": rep.conclusion_rationale, "executive_summary": rep.executive_summary,
        "findings": [{"number": f.number, "title": f.title, "severity": f.severity, "criteria": f.criteria, "condition": f.condition, "cause": f.cause,
                      "effect": f.effect, "risk": f.risk_statement, "recommendation": f.recommendation, "owner": (f.owner.full_name if f.owner_id else ""),
                      "management_position": f.management_position, "disagreement": f.disagreement, "repeat_of": f.repeat_of.number if f.repeat_of_id else None,
                      "responses": [{"position": r.position, "explanation": r.explanation, "action_plan": r.action_plan, "target": str(r.target_date or ""),
                                     "audit": r.auditor_position} for r in f.responses.all()],
                      "actions": [{"number": a.number, "plan": a.plan, "owner": a.owner.full_name, "due": str(a.due_on)} for a in f.actions.select_related("owner")]}
                     for f in fs],
        "positive_observations": rep.positive_observations, "limitations": rep.limitations,
        "scope_limitations": [{"evidence": s.requested_evidence, "reason": s.reason, "impact": s.impact, "effect": s.conclusion_impact} for s in e.limitations.all()],
    }


REPORT_FLOW = {"draft": ["qa_review"], "qa_review": ["management_review", "draft"], "management_review": ["draft"], "pending_approval": [], "final": [],
               "superseded": []}


def report_guard(ctx, request, rep: AuditReport, to, data):
    e = rep.engagement
    if to == "qa_review":
        if ctx.user.pk != rep.prepared_by_id and not (e and on_team(e, ctx.user)):
            raise DomainError("The engagement team sends the report to quality review.", code="forbidden", status_code=403)
        if e and not rep.overall_conclusion:
            raise DomainError("Choose the overall conclusion (or 'no conclusion').", code="validation_error", details={"overall_conclusion": ["Required."]})
        if e and e.limitations.filter(significant=True).exists() and not rep.limitations.strip():
            raise DomainError("Significant scope limitations must be disclosed in the report.", code="validation_error", details={"limitations": ["Required."]})
    if to == "management_review" and e and policy(e.organization).qa_required:
        if not e.quality_reviews.filter(stage="report", result="pass", created_at__gte=rep.updated_at).exists():
            raise DomainError("A report quality review must pass after the latest edit.", code="qa_required", status_code=409)


def report_saved(ctx, request, rep: AuditReport, data, *rest):
    if not rest:
        rep.prepared_by = rep.prepared_by or ctx.user
        rep.save(update_fields=["prepared_by", "updated_at"])
    valid = {c for c, _ in policy(rep.organization).conclusions}
    if rep.overall_conclusion and rep.overall_conclusion not in valid:
        raise DomainError("Use one of the configured conclusions.", code="validation_error", details={"overall_conclusion": ["Not configured."]})


def submit_report(request, ctx, rep: AuditReport):
    e = rep.engagement
    if rep.status != "management_review":
        raise DomainError("Management review comes before final approval.", code="invalid_state", status_code=409)
    if e and e.findings.filter(status="open").exclude(severity="observation").exists():
        raise DomainError("Management responses are still awaited on issued findings.", code="responses_pending", status_code=409)
    exclude = {rep.prepared_by_id, request.user.pk} | ({e.lead_id} if e else set())
    req = engine.submit(request, "assurance.report", title=f"Final audit report: {rep.title}", description=(rep.executive_summary or "")[:300],
                        resource_type="assurance.report", resource_id=str(rep.pk),
                        metadata={"engagement": e.number if e else "", "sod_exclude": [str(u) for u in exclude - {None}]})
    rep.approval, rep.status = req, "pending_approval"
    rep.save(update_fields=["approval", "status", "updated_at"])
    ev(rep, "status", "Submitted for final approval", request.user, "management_review", "pending_approval")


@on_decision("assurance.report")
def _report_decided(req, outcome):
    if outcome in ("changes_requested", "resubmitted"):
        return
    rep = AuditReport.objects.filter(pk=req.resource_id, approval_id=req.pk).select_related("engagement").first()
    if rep is None:
        return
    if outcome == "approved":
        finalize(rep, decider(req))
    else:
        rep.status = "draft"
        rep.save(update_fields=["status", "updated_at"])
        ev(rep, "status", f"Final approval {outcome}", decider(req), "pending_approval", "draft")


def finalize(rep: AuditReport, by):
    e = rep.engagement
    snap = report_snapshot(e, rep) if e else {"title": rep.title, "summary": rep.executive_summary}
    rep.snapshot = snap
    rep.sha256 = hashlib.sha256(json.dumps(snap, sort_keys=True, default=str).encode()).hexdigest()
    rep.status, rep.finalized_by, rep.finalized_on = "final", by, timezone.localdate()
    rep.save()
    if e and e.status == "management_response":
        Engagement.objects.filter(pk=e.pk).update(status="final_report", conclusion=rep.overall_conclusion, conclusion_note=rep.conclusion_rationale,
                                                  conclusion_by=by)
        ev(e, "status", f"Report {rep.number} final", by, "management_response", "final_report")
        engagement_after(None, None, e, "management_response", "final_report", {})
    elif e:
        Engagement.objects.filter(pk=e.pk).update(conclusion=rep.overall_conclusion, conclusion_note=rep.conclusion_rationale, conclusion_by=by)
    ev(rep, "status", f"Final (sha256 {rep.sha256[:12]})", by, "pending_approval", "final")
    if e:
        for u in {e.sponsor, e.entity.owner if e.entity_id else None} | {f.owner for f in e.findings.exclude(status="draft")} - {None}:
            notify(u, "audit.report", f"Audit report final: {e.number}", body=rep.title, link=f"/assurance/reports?open={rep.pk}", module="assurance")
        if e.findings.filter(severity__in=["high", "critical"]).exclude(status="draft").exists():
            CommitteeItem.objects.get_or_create(organization=rep.organization, report=rep, kind="report", defaults={
                "number": num(rep.organization, "aud_committee"), "title": f"Report {rep.number}: {rep.title}", "engagement": e,
                "summary": f"Conclusion: {rep.overall_conclusion or '—'}; {e.findings.filter(severity__in=['high', 'critical']).count()} high / critical finding(s)"})


def new_report_version(request, ctx, rep: AuditReport) -> AuditReport:
    if rep.status != "final":
        raise DomainError("Only a final report is corrected by a new version.", code="invalid_state", status_code=409)
    if not ctx.has("assurance.report.create"):
        raise DomainError("You can't prepare reports.", code="forbidden", status_code=403)
    n = AuditReport.objects.create(organization=rep.organization, number=rep.number, engagement=rep.engagement, kind=rep.kind, title=rep.title,
                                   version=rep.version + 1, executive_summary=rep.executive_summary, methodology=rep.methodology,
                                   overall_conclusion=rep.overall_conclusion, conclusion_rationale=rep.conclusion_rationale,
                                   positive_observations=rep.positive_observations, limitations=rep.limitations, distribution=rep.distribution, supersedes=rep,
                                   prepared_by=request.user)
    AuditReport.objects.filter(pk=rep.pk).update(status="superseded")
    ev(rep, "version", f"Superseded by version {n.version}", request.user)
    return n


# ---------------------------------------------------------------------------------------------------------------------
# Sampling — reproducible selection
# ---------------------------------------------------------------------------------------------------------------------
def select_sample(request, ctx, s, d: dict):
    require_independent(ctx, s.engagement, "select samples")
    items = [str(x) for x in (d.get("population_items") or s.population_items or [])]
    size = int(d.get("sample_size") or s.sample_size or 0)
    if s.method in ("judgmental",):
        chosen = [str(x) for x in (d.get("selected") or [])]
        if not chosen or not str(d.get("selection") or s.selection).strip():
            raise DomainError("Judgmental samples list the items and the reasoning.", code="validation_error")
    else:
        if not items or size <= 0:
            raise DomainError("Provide the population items and the sample size.", code="validation_error")
        size = min(size, len(items))
        if s.method == "systematic":
            step = max(1, len(items) // size)
            start = (s.seed or random.SystemRandom().randrange(step)) % step
            chosen = items[start::step][:size]
        else:
            seed = s.seed or random.SystemRandom().randrange(1, 10 ** 9)
            s.seed = seed
            chosen = random.Random(seed).sample(items, size)
    s.population_items, s.population_size = items or s.population_items, len(items) or s.population_size
    s.sample_size, s.selected, s.status = len(chosen), chosen, "selected"
    s.selection = str(d.get("selection") or s.selection or f"{s.get_method_display()} selection, seed {s.seed}")[:4000]
    s.save()
    ev(s, "selected", f"{len(chosen)} of {s.population_size} items ({s.get_method_display()})", request.user, seed=s.seed)
    return s


# ---------------------------------------------------------------------------------------------------------------------
# Daily sweep — reminders, overdue escalation, due audits. Never marks a finding, closes, validates or approves anything.
# ---------------------------------------------------------------------------------------------------------------------
def _manager_of(user):
    from apps.people.models import Employee

    e = Employee.objects.filter(user=user).select_related("manager__user").first() if user else None
    return e.manager.user if e and e.manager_id else None


def sweep(org) -> dict:
    today = timezone.localdate()
    pol = policy(org)
    steps = pol.escalation_days or [1, 7, 21]
    out = {"requests_overdue": 0, "requests_escalated": 0, "actions_overdue": 0, "actions_escalated": 0, "audits_due": 0, "reminders": 0}
    for r in EvidenceRequest.objects.filter(organization=org, status__in=["requested", "acknowledged", "in_progress", "resubmission"]).select_related(
            "owner", "engagement__lead"):
        days = (today - r.due_on).days
        if days == -pol.request_reminder_days:
            notify(r.owner, "audit.request", f"Evidence due in {pol.request_reminder_days} days: {r.number}", body=r.title, link="/assurance/my-work",
                   module="assurance", dedupe_key=f"aud-req-rem-{r.pk}")
            out["reminders"] += 1
        if days <= 0:
            continue
        out["requests_overdue"] += 1
        lvl = sum(1 for s in steps if days >= s)
        if lvl > r.escalation_level:
            targets = {r.owner} | ({_manager_of(r.owner)} if lvl >= 2 else set()) | ({r.engagement.lead} if lvl >= 1 else set())
            for u in targets - {None}:
                notify(u, "audit.overdue", f"Evidence overdue ({days} days): {r.number}", body=r.title, link=f"/assurance/engagements/{r.engagement_id}?tab=requests",
                       module="assurance", priority="high", dedupe_key=f"aud-req-esc-{r.pk}-{lvl}")
            EvidenceRequest.objects.filter(pk=r.pk).update(escalation_level=lvl)
            out["requests_escalated"] += 1
    out["actions_overdue"] = AuditAction.objects.filter(organization=org, status__in=["planned", "in_progress"], due_on__lt=today).update(status="overdue")
    for a in AuditAction.objects.filter(organization=org, status="overdue").select_related("owner", "finding__engagement"):
        days = (today - a.due_on).days
        lvl = sum(1 for s in steps if days >= s)
        if lvl > a.escalation_level:
            f = a.finding
            target = {1: _manager_of(a.owner), 2: f.engagement.lead}.get(lvl) if lvl < 3 else head_of_audit(org)
            for u in {a.owner, target} - {None}:
                notify(u, "audit.overdue", f"Overdue audit action {a.number} ({days} days)", body=a.title, link=f"/assurance/my-work?finding={f.pk}",
                       module="assurance", priority="high", dedupe_key=f"aud-act-{a.pk}-{lvl}")
            if lvl >= 3 and SEV_ORDER[f.severity] >= 3 and not f.escalated:
                escalate_finding(f, f"Overdue high-risk remediation ({days} days)")
            a.escalation_level = lvl
            a.save(update_fields=["escalation_level", "updated_at"])
            out["actions_escalated"] += 1
    hoa = head_of_audit(org)
    for ent in AuditableEntity.objects.filter(organization=org, status="active", priority__in=["critical", "high"], next_audit_due__lte=today):
        if not ent.engagements.exclude(status__in=["closed", "cancelled"]).exists() and hoa:
            notify(hoa, "audit.coverage", f"Audit due: {ent.title}", body=f"{ent.get_priority_display()} priority — not in an active engagement",
                   link=f"/assurance/universe?open={ent.pk}", module="assurance", dedupe_key=f"aud-due-{ent.pk}-{ent.next_audit_due}")
            out["audits_due"] += 1
    for e in Engagement.objects.filter(organization=org, status__in=["approved", "scheduled"], planned_start__lte=today + timedelta(days=7)).select_related("lead"):
        if e.lead_id:
            notify(e.lead, "audit.starting", f"Audit starting soon: {e.number}", body=f"{e.title} — planned {e.planned_start}", link=f"/assurance/engagements/{e.pk}",
                   module="assurance", dedupe_key=f"aud-start-{e.pk}-{e.planned_start}")
    return out
