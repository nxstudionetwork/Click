"""Audit API (/api/v1/os/assurance/*): command center, work queues (auditors and auditees), engagement workspace actions
(team, independence, scope changes, time, quality review), plan submission and changes, evidence requests and replacement,
sampling, findings (management response, repeat assessment, validation, extensions), corrective-action updates by
management, reports (submission, versions), coverage and assurance views, the audit committee dashboard, calendar,
analytics and settings. Registers are served under r/<kind>."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Count, F, Q
from django.utils import timezone
from rest_framework.response import Response

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance.views import FinView

from . import core
from .models import (AuditableEntity, AuditAction, AuditFinding, AuditPlan, AuditReport, Engagement, EvidenceRequest, ManagementResponse, Procedure,
                     QualityReview, TimeEntry, Validation)
from .regs import REGISTRY

P = "/assurance"
NAV = [
    ("overview", "Overview", [("home", "Command center", P, None), ("queue", "My audit work", f"{P}/queue", "assurance.engagement.view"),
                              ("my", "My audit items", f"{P}/my-work", None), ("calendar", "Audit calendar", f"{P}/calendar", "assurance.engagement.view")]),
    ("universe", "Audit universe", [("universe", "Auditable entities", f"{P}/universe", "assurance.universe.view"),
                                    ("coverage", "Coverage", f"{P}/coverage", "assurance.universe.view")]),
    ("planning", "Planning", [("plans", "Annual audit plans", f"{P}/plans", "assurance.plan.view"), ("resources", "Resource planning", f"{P}/resources", "assurance.auditor.view")]),
    ("engagements", "Engagements", [("engagements", "All audits", f"{P}/engagements", "assurance.engagement.view")]),
    ("fieldwork", "Fieldwork", [("procedures", "Programs & procedures", f"{P}/procedures", "assurance.fieldwork.view"),
                                ("requests", "Evidence requests", f"{P}/requests", "assurance.fieldwork.view"), ("evidence", "Evidence", f"{P}/evidence", "assurance.evidence.view"),
                                ("papers", "Working papers", f"{P}/papers", "assurance.workpaper.view"), ("samples", "Sampling", f"{P}/samples", "assurance.fieldwork.view"),
                                ("interviews", "Interviews", f"{P}/interviews", "assurance.fieldwork.view"),
                                ("limitations", "Scope limitations", f"{P}/limitations", "assurance.fieldwork.view"),
                                ("analytics-tests", "Data analytics", f"{P}/data-tests", "assurance.fieldwork.manage")]),
    ("findings", "Findings", [("findings", "Findings", f"{P}/findings", "assurance.finding.view"), ("actions", "Corrective actions", f"{P}/actions", "assurance.action.view"),
                              ("follow-up", "Follow-up & validation", f"{P}/follow-up", "assurance.action.view")]),
    ("reports", "Reports", [("reports", "Audit reports", f"{P}/reports", "assurance.report.view"), ("committee", "Audit committee", f"{P}/committee", "assurance.committee.view")]),
    ("auditors", "Auditors", [("auditors", "Auditors & independence", f"{P}/auditors", "assurance.auditor.view")]),
    ("insight", "Analytics", [("analytics", "Analytics & assurance", f"{P}/analytics", "assurance.analytics.view")]),
    ("admin", "Administration", [("methodologies", "Methodologies", f"{P}/methodologies", "assurance.settings.view"),
                                 ("templates", "Templates", f"{P}/templates", "assurance.settings.view"), ("settings", "Settings", f"{P}/settings", "assurance.settings.view")]),
]


def _allowed(ctx, perm):
    return perm is None or any(ctx.has(p) for p in perm.split("|"))


def _n(u):
    return (u.full_name or u.email) if u else None


def qs(ctx, kind):
    k = REGISTRY.kind(kind)
    return REGISTRY.qs(ctx, k) if ctx.has(k.view) else k.model.objects.none()


def card(o, link, **extra):
    return {"id": str(o.pk), "number": getattr(o, "number", ""), "title": getattr(o, "title", str(o)), "status": o.status, "status_label": o.get_status_display(),
            "link": f"{link}?open={o.pk}", **extra}


def _get(ctx, kind, pk):
    return REGISTRY.get(ctx, REGISTRY.kind(kind), pk)


def _direct(obj, to, guard, after, ctx, request, data):
    """Management's own transitions (respond, progress, complete) — the same guards, without audit permissions."""
    cur = obj.status
    with transaction.atomic():
        guard(ctx, request, obj, to, data)
        obj.status = to
        obj.save()
        if after:
            after(ctx, request, obj, cur, to, data)
        core.ev(obj, "status", str(data.get("reason") or "")[:300], request.user, cur, to)
    record(request, f"assurance.{type(obj).__name__.lower()}.status", category="data", module="assurance", resource=obj, old={"status": cur}, new={"status": to})


class NavView(FinView):
    def get(self, request):
        ctx = self.authz
        return Response({"sections": [{"key": k, "label": lbl, "items": vis} for k, lbl, items in NAV
                                      if (vis := [{"key": a, "label": b, "path": c} for a, b, c, perm in items if _allowed(ctx, perm)])]})


# ---------------------------------------------------------------------------------------------------------------------
# Command center and work queues
# ---------------------------------------------------------------------------------------------------------------------
class HomeView(FinView):
    """Each block appears only with its permission and counts only what the person may see."""

    def get(self, request):
        ctx = self.authz
        today = timezone.localdate()
        out = {"attention": [], "note": core.NOT_ASSURANCE}
        if ctx.has("assurance.engagement.view"):
            es = qs(ctx, "engagements")
            year = es.filter(Q(planned_start__year=today.year) | Q(plan__year=today.year))
            out["plan"] = {"planned": year.exclude(status="cancelled").count(), "in_progress": year.filter(status__in=["planning", "fieldwork", "review", "draft_report",
                                                                                                                        "management_response"]).count(),
                           "completed": year.filter(status__in=["final_report", "follow_up", "closed"]).count(), "cancelled": year.filter(status="cancelled").count(),
                           "delayed": es.filter(planned_end__lt=today).exclude(status__in=["final_report", "follow_up", "closed", "cancelled"]).count()}
            out["engagements"] = {s: es.filter(status=s).count() for s in ("planning", "fieldwork", "review", "draft_report", "management_response", "follow_up")}
            out["active"] = [card(e, f"{P}/engagements", type=e.get_audit_type_display(), lead=_n(e.lead), end=e.planned_end,
                                  late=bool(e.planned_end and e.planned_end < today))
                             for e in es.filter(status__in=["planning", "fieldwork", "review", "draft_report", "management_response"]).order_by("planned_end")[:8]]
            out["upcoming"] = [card(e, f"{P}/engagements", type=e.get_audit_type_display(), start=e.planned_start)
                               for e in es.filter(status__in=["proposed", "approved", "scheduled"], planned_start__gte=today).order_by("planned_start")[:6]]
            if out["plan"]["delayed"]:
                out["attention"].append({"label": f"{out['plan']['delayed']} audit(s) past their planned end date", "link": f"{P}/engagements", "tone": "warning"})
        if ctx.has("assurance.finding.view"):
            fs = qs(ctx, "findings").exclude(status="draft")
            open_ = fs.filter(status__in=core.OPEN_FINDING)
            out["findings"] = {**{s: open_.filter(severity=s).count() for s in ("critical", "high", "medium", "low", "observation")}, "open": open_.count(),
                               "overdue": open_.filter(due_on__lt=today).count(), "repeat": open_.filter(repeat_of__isnull=False).count(),
                               "disagreements": open_.filter(management_position="disagree").count()}
            out["high_risk"] = [card(f, f"{P}/findings", severity=f.get_severity_display(), owner=_n(f.owner), due=f.due_on, repeat=bool(f.repeat_of_id))
                                for f in open_.filter(severity__in=["critical", "high"]).order_by("due_on")[:8]]
            if out["findings"]["critical"]:
                out["attention"].append({"label": f"{out['findings']['critical']} critical finding(s) open", "link": f"{P}/findings?severity=critical", "tone": "danger"})
        if ctx.has("assurance.action.view"):
            acts = qs(ctx, "actions")
            out["actions"] = {"due_30": acts.filter(status__in=["planned", "in_progress"], due_on__lte=today + timedelta(days=30)).count(),
                              "overdue": acts.filter(status="overdue").count(),
                              "pending_validation": qs(ctx, "findings").filter(status="awaiting_validation").count() if ctx.has("assurance.finding.view") else None,
                              "closed": acts.filter(status="validated").count()}
            if out["actions"]["overdue"]:
                out["attention"].append({"label": f"{out['actions']['overdue']} corrective action(s) overdue", "link": f"{P}/actions?status=overdue", "tone": "danger"})
        if ctx.has("assurance.universe.view"):
            out["coverage"] = core.coverage(ctx.organization, qs(ctx, "universe"))
            hi_never = sum(v["never"] for k, v in out["coverage"]["by_priority"].items() if k in ("critical", "high"))
            if hi_never:
                out["attention"].append({"label": f"{hi_never} high-priority area(s) never audited", "link": f"{P}/coverage", "tone": "warning"})
        if ctx.has("assurance.committee.view"):
            out["committee"] = [card(c, f"{P}/committee", kind=c.get_kind_display()) for c in qs(ctx, "committee").filter(status__in=["proposed", "tabled"])[:8]]
        out["my"] = _my_counts(ctx)
        return Response(out)


def _my_counts(ctx):
    uid = ctx.user.pk
    return {"requests": EvidenceRequest.objects.filter(organization=ctx.organization, owner_id=uid, status__in=["requested", "acknowledged", "in_progress",
                                                                                                                "resubmission"]).count(),
            "findings": AuditFinding.objects.filter(organization=ctx.organization, owner_id=uid, status__in=["open", "reopened"]).count(),
            "actions": AuditAction.objects.filter(organization=ctx.organization, owner_id=uid, status__in=["planned", "in_progress", "overdue", "not_effective"]).count()}


class MyWorkView(FinView):
    """For the business: evidence requested from me, findings I must respond to, actions I own. No audit permission needed —
    only records addressed to the signed-in person, and never working papers or internal notes."""

    def get(self, request):
        ctx = self.authz
        uid, org = ctx.user.pk, ctx.organization
        today = timezone.localdate()
        reqs = EvidenceRequest.objects.filter(organization=org, owner_id=uid).exclude(status="closed").select_related("engagement").order_by("due_on")
        fs = AuditFinding.objects.filter(organization=org, owner_id=uid).exclude(status__in=["draft", "closed", "accepted_risk"]).select_related("engagement")
        acts = AuditAction.objects.filter(organization=org, owner_id=uid).exclude(status__in=["validated", "cancelled"]).select_related("finding")
        return Response({
            "requests": [{"id": str(r.pk), "number": r.number, "title": r.title, "description": r.description, "evidence_required": r.evidence_required,
                          "engagement": f"{r.engagement.number} · {r.engagement.title}", "due": r.due_on, "overdue": r.due_on < today and r.status in core.OPEN_REQUEST,
                          "status": r.status, "status_label": r.get_status_display(), "review_note": r.review_note, "priority": r.get_priority_display()} for r in reqs[:100]],
            "findings": [{"id": str(f.pk), "number": f.number, "title": f.title, "severity": f.get_severity_display(), "severity_key": f.severity,
                          "engagement": f.engagement.number, "criteria": f.criteria, "condition": f.condition, "cause": f.cause, "effect": f.effect,
                          "risk": f.risk_statement, "recommendation": f.recommendation, "due": f.due_on, "status": f.status, "status_label": f.get_status_display(),
                          "can_respond": f.status in ("open", "management_response", "reopened"), "position": f.management_position,
                          "pending_extension": f.extensions.filter(status="pending").exists()} for f in fs[:100]],
            "actions": [{"id": str(a.pk), "number": a.number, "title": a.title, "plan": a.plan, "finding": a.finding.number, "finding_id": str(a.finding_id),
                         "due": a.due_on, "overdue": a.status == "overdue", "progress": a.progress, "status": a.status, "status_label": a.get_status_display(),
                         "evidence": a.evidence.exclude(status="superseded").count()} for a in acts[:100]],
        })


class QueueView(FinView):
    """For auditors: my audits, my procedures, requests I raised, findings I raised or review, follow-ups to validate."""

    def get(self, request):
        ctx = self.authz
        ctx.require("assurance.engagement.view")
        uid = ctx.user.pk
        es = qs(ctx, "engagements").filter(core.team_q(uid)).exclude(status__in=["closed", "cancelled"]).distinct()
        procs = qs(ctx, "procedures").filter(assigned_to_id=uid).exclude(status="reviewed") if ctx.has("assurance.fieldwork.view") else Procedure.objects.none()
        to_review = qs(ctx, "procedures").filter(status="performed", engagement__in=es).exclude(performed_by_id=uid) if ctx.has("assurance.fieldwork.view") else Procedure.objects.none()
        reqs = qs(ctx, "requests").filter(requested_by_id=uid, status__in=core.OPEN_REQUEST) if ctx.has("assurance.fieldwork.view") else EvidenceRequest.objects.none()
        fs = qs(ctx, "findings").filter(Q(raised_by_id=uid) | Q(engagement__in=es)).exclude(status__in=["closed", "accepted_risk"]) if ctx.has(
            "assurance.finding.view") else AuditFinding.objects.none()
        return Response({
            "audits": [card(e, f"{P}/engagements", type=e.get_audit_type_display(), end=e.planned_end,
                            role=next((m.get_role_display() for m in e.team.filter(user_id=uid)), "Lead" if e.lead_id == uid else "Reviewer")) for e in es[:50]],
            "procedures": [card(p, f"{P}/procedures", engagement=p.engagement.number, type=p.get_procedure_type_display()) for p in procs.select_related("engagement")[:50]],
            "to_review": [card(p, f"{P}/procedures", engagement=p.engagement.number, by=_n(p.performed_by)) for p in to_review.select_related("engagement", "performed_by")[:50]],
            "requests": [card(r, f"{P}/requests", owner=_n(r.owner), due=r.due_on, overdue=r.due_on < timezone.localdate()) for r in reqs.select_related("owner")[:50]],
            "findings": [card(f, f"{P}/findings", severity=f.get_severity_display(), engagement=f.engagement.number) for f in fs.select_related("engagement")[:50]],
            "follow_ups": [card(f, f"{P}/findings", severity=f.get_severity_display(), owner=_n(f.owner)) for f in fs.filter(status="awaiting_validation")[:50]],
        })


# ---------------------------------------------------------------------------------------------------------------------
# Engagement workspace actions
# ---------------------------------------------------------------------------------------------------------------------
class EngagementActionView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        e = _get(ctx, "engagements", pk)
        d = request.data
        if action == "team":
            m = core.add_member(request, ctx, e, d)
            return Response({"id": str(m.pk), "independence": m.independence})
        if action == "remove-member":
            if not ctx.has("assurance.engagement.edit"):
                raise DomainError("You can't staff this engagement.", code="forbidden", status_code=403)
            m = e.team.filter(pk=d.get("member_id")).first()
            if m is None:
                raise DomainError("Not on the team.", code="not_found", status_code=404)
            if m.role == "lead" and e.lead_id == m.user_id:
                raise DomainError("Change the audit lead first.", code="invalid_state", status_code=409)
            core.ev(e, "team", f"{_n(m.user)} removed: {str(d.get('reason') or '')[:200]}", request.user)
            m.delete()
            return Response({"ok": True})
        if action == "declare":
            m = core.declare(request, ctx, e, d)
            return Response({"independence": m.independence, "label": m.get_independence_display()})
        if action == "waive":
            m = core.waive(request, ctx, e, d)
            return Response({"independence": m.independence})
        if action == "scope-change":
            c = core.request_scope_change(request, ctx, e, d)
            return Response({"id": str(c.pk), "approval": str(c.approval_id)})
        if action == "time":
            core.require_team(ctx, e, "log time")
            try:
                hours = Decimal(str(d.get("hours")))
            except (InvalidOperation, TypeError):
                raise DomainError("Enter the hours.", code="validation_error") from None
            if hours <= 0 or hours > 24:
                raise DomainError("Between 0 and 24 hours.", code="validation_error")
            t = TimeEntry.objects.create(organization=e.organization, engagement=e, user=request.user, on=d.get("on") or timezone.localdate(), hours=hours,
                                         activity=str(d.get("activity") or "fieldwork"), note=str(d.get("note") or "")[:200])
            return Response({"id": str(t.pk)})
        if action == "quality-review":
            q = core.quality_review(request, ctx, e, d)
            return Response({"id": str(q.pk), "result": q.result})
        if action == "from-template":
            core.require_team(ctx, e, "build the program")
            from .models import AuditTemplate
            from .regs import from_template

            t = AuditTemplate.objects.filter(organization=e.organization, pk=d.get("template_id"), is_active=True).first()
            if t is None:
                raise DomainError("Choose a template.", code="validation_error")
            e.template = t
            e.save(update_fields=["template", "updated_at"])
            from_template(ctx, e)
            return Response({"procedures": e.procedures.count()})
        raise DomainError("Unknown action.", code="not_found", status_code=404)

    def get(self, request, pk, action):
        ctx = self.authz
        e = _get(ctx, "engagements", pk)
        if action == "time":
            core.require_team(ctx, e, "see time")
            rows = e.time.select_related("user").order_by("-on")[:200]
            return Response({"rows": [{"on": t.on, "who": _n(t.user), "hours": t.hours, "activity": t.get_activity_display(), "note": t.note} for t in rows],
                             "total": sum(t.hours for t in e.time.all()), "budget": e.budget_hours})
        if action == "conflicts":
            from apps.users.models import User

            u = User.objects.filter(pk=request.query_params.get("user_id")).first()
            return Response({"conflicts": core.independence_conflicts(e, u) if u else []})
        if action == "staffing":
            from .models import AuditorProfile

            need = {"it": ["it", "cybersecurity"], "security": ["cybersecurity", "it"], "financial": ["finance"], "procurement": ["procurement"],
                    "hr": ["hr"], "legal": ["legal"], "supply_chain": ["supply_chain", "operations"], "fraud": ["fraud", "finance", "data"],
                    "compliance": ["compliance"], "project": ["project_management"]}.get(e.audit_type, ["operations"])
            out = []
            for a in AuditorProfile.objects.filter(organization=e.organization, is_active=True).select_related("user"):
                match = [s for s in need if s in (a.skills or [])]
                conflicts = core.independence_conflicts(e, a.user)
                out.append({"user_id": str(a.user_id), "name": _n(a.user), "kind": a.get_kind_display(), "skills": a.skills, "match": match,
                            "conflicts": conflicts, "active": Engagement.objects.filter(core.team_q(a.user_id), organization=e.organization).exclude(
                                status__in=["closed", "cancelled"]).distinct().count()})
            out.sort(key=lambda x: (bool(x["conflicts"]), -len(x["match"]), x["active"]))
            return Response({"needed": need, "candidates": out[:20], "note": "A suggestion from skills, workload and independence — the audit manager decides."})
        raise DomainError("Unknown action.", code="not_found", status_code=404)


class PlanActionView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        p = _get(ctx, "plans", pk)
        ctx.require("assurance.plan.edit")
        if action == "submit":
            core.submit_plan(request, ctx, p)
            return Response({"status": p.status, "approval": str(p.approval_id)})
        if action == "change":
            c = core.change_plan(request, ctx, p, request.data)
            return Response({"id": str(c.pk), "status": c.status})
        raise DomainError("Unknown action.", code="not_found", status_code=404)


class RecordActionView(FinView):
    """Actions on fieldwork records: new working-paper version, evidence replacement, sample selection, report submission / version."""

    def post(self, request, kind, pk, action):
        ctx = self.authz
        d = request.data
        if kind == "papers" and action == "version":
            n = core.new_paper_version(request, ctx, _get(ctx, "papers", pk))
            return Response({"id": str(n.pk), "version": n.version})
        if kind == "evidence" and action == "replace":
            ctx.require("assurance.fieldwork.manage")
            n = core.replace_evidence(request, ctx, _get(ctx, "evidence", pk), d)
            return Response({"id": str(n.pk), "version": n.version})
        if kind == "samples" and action == "select":
            ctx.require("assurance.fieldwork.manage")
            s = core.select_sample(request, ctx, _get(ctx, "samples", pk), d)
            return Response({"selected": s.selected, "seed": s.seed})
        if kind == "reports" and action == "submit":
            ctx.require("assurance.report.create")
            rep = _get(ctx, "reports", pk)
            core.submit_report(request, ctx, rep)
            return Response({"status": rep.status, "approval": str(rep.approval_id)})
        if kind == "reports" and action == "version":
            n = core.new_report_version(request, ctx, _get(ctx, "reports", pk))
            return Response({"id": str(n.pk), "version": n.version})
        raise DomainError("Unknown action.", code="not_found", status_code=404)


# ---------------------------------------------------------------------------------------------------------------------
# Auditees: requests, responses, actions, extensions
# ---------------------------------------------------------------------------------------------------------------------
class RequestRespondView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        r = EvidenceRequest.objects.filter(organization=ctx.organization, pk=pk, owner_id=ctx.user.pk).select_related("engagement").first()
        if r is None:  # only the person the request was sent to acts on it here
            raise DomainError("Not found.", code="not_found", status_code=404)
        if action == "acknowledge":
            if r.status != "requested":
                raise DomainError("Already acknowledged.", code="invalid_state", status_code=409)
            _direct(r, "acknowledged", core.request_guard, None, ctx, request, {})
            return Response({"status": r.status})
        if action == "respond":
            x = core.respond_request(request, ctx, r, request.data)
            return Response({"evidence": x.number, "status": r.status})
        raise DomainError("Unknown action.", code="not_found", status_code=404)


def _finding_for(ctx, pk, owner_ok=True):
    f = AuditFinding.objects.filter(organization=ctx.organization, pk=pk).exclude(status="draft").select_related("engagement").first()
    if f is None:
        raise DomainError("Not found.", code="not_found", status_code=404)
    if owner_ok and (f.owner_id == ctx.user.pk or f.actions.filter(owner_id=ctx.user.pk).exists()):
        return f
    return _get(ctx, "findings", pk)


class FindingActionView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        d = request.data
        if action == "respond":
            f = _finding_for(ctx, pk)
            r = core.respond(request, ctx, f, d)
            return Response({"id": str(r.pk), "status": f.status})
        if action == "extension":
            f = _finding_for(ctx, pk)
            x = core.request_extension(request, ctx, f, d)
            return Response({"id": str(x.pk), "number": x.number, "approval": str(x.approval_id)})
        if action == "repeat":
            f = AuditFinding.objects.filter(pk=pk, engagement__in=core.visible_engagements(ctx), organization=ctx.organization).first()
            if f is None or not ctx.has("assurance.finding.create"):
                raise DomainError("Not found.", code="not_found", status_code=404)
            core.confirm_repeat(request, ctx, f, d)
            return Response({"repeat_of": str(f.repeat_of_id) if f.repeat_of_id else None})
        if action == "validate":
            f = _get(ctx, "findings", pk)
            v = core.validate(request, ctx, f, d)
            return Response({"id": str(v.pk), "number": v.number, "status": f.status})
        if action == "audit-position":
            f = _get(ctx, "findings", pk)
            r = f.responses.filter(pk=d.get("response_id")).first()
            if r is None:
                raise DomainError("Choose the response.", code="validation_error")
            core.audit_position(request, ctx, r, d)
            return Response({"status": r.status})
        if action == "link-grc-action":
            f = _get(ctx, "findings", pk)
            ctx.require("assurance.finding.edit")
            from apps.grc.models import CorrectiveAction

            if not ctx.has("risk.action.view"):
                raise DomainError("You can't see Risk & Compliance actions.", code="forbidden", status_code=403)
            a = CorrectiveAction.objects.filter(organization=ctx.organization, pk=d.get("grc_action_id")).first()
            if a is None:
                raise DomainError("Choose the corrective action.", code="validation_error")
            AuditFinding.objects.filter(pk=f.pk).update(grc_action=a)
            core.ev(f, "linked", f"Remediation governed in Risk & Compliance: {a.number}", request.user)
            return Response({"grc_action": a.number})
        raise DomainError("Unknown action.", code="not_found", status_code=404)


class ActionUpdateView(FinView):
    """Management updates its own actions: progress, completion (with evidence). Audit validates separately."""

    def post(self, request, pk, action):
        ctx = self.authz
        a = AuditAction.objects.filter(organization=ctx.organization, pk=pk).select_related("finding__engagement").first()
        if a is None or ctx.user.pk not in (a.owner_id, a.finding.owner_id):
            raise DomainError("Not found.", code="not_found", status_code=404)
        d = request.data
        if action == "progress":
            if a.status in ("validated", "cancelled", "complete"):
                raise DomainError("This action is closed or awaiting validation.", code="invalid_state", status_code=409)
            try:
                pct = max(0, min(99, int(d.get("progress") or a.progress)))
            except (TypeError, ValueError):
                raise DomainError("Progress is a percentage.", code="validation_error") from None
            a.progress, a.implementation_note = pct, str(d.get("note") or a.implementation_note)[:4000]
            if a.status in ("planned", "not_effective"):
                _direct(a, "in_progress", core.action_guard, core.action_after, ctx, request, d)
            else:
                a.save(update_fields=["progress", "implementation_note", "updated_at"])
                core.ev(a, "progress", f"{pct}%: {str(d.get('note') or '')[:200]}", request.user)
            return Response({"status": a.status, "progress": a.progress})
        if action == "complete":
            if a.status not in ("in_progress", "overdue"):
                raise DomainError("Start the action before completing it.", code="invalid_state", status_code=409)
            a.implementation_note = str(d.get("note") or a.implementation_note)[:4000]
            _direct(a, "complete", core.action_guard, core.action_after, ctx, request, {"reason": a.implementation_note})
            return Response({"status": a.status, "finding_status": AuditFinding.objects.get(pk=a.finding_id).status})
        if action == "evidence":
            x = core.add_action_evidence(request, ctx, a, d)
            return Response({"id": str(x.pk), "number": x.number})
        raise DomainError("Unknown action.", code="not_found", status_code=404)


# ---------------------------------------------------------------------------------------------------------------------
# Coverage, assurance, committee, calendar, analytics, data tests, settings
# ---------------------------------------------------------------------------------------------------------------------
class CoverageView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("assurance.universe.view")
        today = timezone.localdate()
        ents = qs(ctx, "universe").filter(status="active")
        rows = [{"id": str(e.pk), "number": e.number, "title": e.title, "kind": e.get_kind_display(), "priority": e.priority or None,
                 "score": e.priority_score, "last": e.last_audited_on, "next": e.next_audit_due, "overdue": bool(e.next_audit_due and e.next_audit_due < today),
                 "in_plan": e.engagements.exclude(status__in=["closed", "cancelled"]).exists(),
                 "open_findings": e.findings.filter(status__in=core.OPEN_FINDING).count(),
                 "last_conclusion": next((x.conclusion for x in e.engagements.filter(status__in=["final_report", "follow_up", "closed"]).order_by("-actual_end")[:1]), None)}
                for e in ents.order_by("-priority_score")[:500]]
        return Response({"summary": core.coverage(ctx.organization, ents), "rows": rows})


class AssuranceView(FinView):
    """Controls → audited → passed / exceptions / failed → remediation; risks covered; requirements tested. Links to Risk &
    Compliance — it never changes their ratings."""

    def get(self, request):
        ctx = self.authz
        ctx.require("assurance.analytics.view")
        org = ctx.organization
        procs = Procedure.objects.filter(engagement__in=core.visible_engagements(ctx), status__in=["performed", "reviewed"])
        ctl = procs.filter(control__isnull=False)
        from apps.grc.models import Control, Requirement, Risk

        total_ctl = Control.objects.filter(organization=org, status="active").count()
        res = dict(ctl.values_list("result").annotate(n=Count("id")))
        fs = AuditFinding.objects.filter(engagement__in=core.visible_engagements(ctx)).exclude(status="draft")
        risks = Risk.objects.filter(organization=org).exclude(status="closed")
        covered = risks.filter(Q(audit_engagements__isnull=False) | Q(audit_procedures__isnull=False)).distinct()
        reqs = Requirement.objects.filter(organization=org, status="active").exclude(applicability="not_applicable")
        tested = reqs.filter(Q(audit_procedures__status__in=["performed", "reviewed"]) | Q(audit_engagements__isnull=False)).distinct()
        return Response({
            "controls": {"in_library": total_ctl, "audited": ctl.values("control").distinct().count(), "pass": res.get("pass", 0),
                         "exceptions": res.get("pass_exception", 0), "failed": res.get("fail", 0), "unable": res.get("unable", 0),
                         "with_open_findings": fs.filter(control__isnull=False, status__in=core.OPEN_FINDING).values("control").distinct().count(),
                         "design_deficient": ctl.filter(design_assessment="deficient").count()},
            "risks": {"open": risks.count(), "covered": covered.count(), "with_findings": fs.filter(risk__isnull=False).values("risk").distinct().count(),
                      "high_uncovered": risks.filter(residual_level__in=["high", "critical"]).exclude(pk__in=covered.values("pk")).count(),
                      "remediating": fs.filter(risk__isnull=False, status__in=core.OPEN_FINDING).count()},
            "compliance": {"requirements": reqs.count(), "audit_tested": tested.count(), "with_findings": fs.filter(requirement__isnull=False).values("requirement").distinct().count(),
                           "remediating": fs.filter(requirement__isnull=False, status__in=core.OPEN_FINDING).count()} if ctx.has("risk.compliance.view") else None,
            "note": "Control testing by audit is independent of Risk & Compliance self-assessment; control ratings there are not changed by audit. " + core.NOT_ASSURANCE,
        })


class CommitteeDashboardView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("assurance.committee.view")
        today = timezone.localdate()
        es = core.visible_engagements(ctx)
        fs = AuditFinding.objects.filter(engagement__in=es).exclude(status="draft")
        open_ = fs.filter(status__in=core.OPEN_FINDING)
        plan = AuditPlan.objects.filter(organization=ctx.organization, year=today.year).exclude(status="draft").first()
        out = {
            "plan": {"year": today.year, "status": plan.get_status_display() if plan else "No approved plan", "planned": es.filter(plan=plan).exclude(status="cancelled").count() if plan else 0,
                     "completed": es.filter(plan=plan, status__in=["final_report", "follow_up", "closed"]).count() if plan else 0},
            "findings": {"critical": open_.filter(severity="critical").count(), "high": open_.filter(severity="high").count(), "repeat": open_.filter(repeat_of__isnull=False).count(),
                         "overdue_actions": AuditAction.objects.filter(finding__in=fs, status="overdue").count(),
                         "disagreements": open_.filter(management_position="disagree").count(),
                         "awaiting_response": open_.filter(status="open").count()},
            "coverage": core.coverage(ctx.organization) if ctx.has("assurance.universe.view") else None,
            "items": [card(c, f"{P}/committee", kind=c.get_kind_display(), summary=c.summary, meeting=c.meeting.number if c.meeting_id else None)
                      for c in qs(ctx, "committee").exclude(status__in=["noted"]).select_related("meeting")[:30]],
            "reports": [card(r, f"{P}/reports", conclusion=r.overall_conclusion, finalized=r.finalized_on) for r in qs(ctx, "reports").filter(status="final").order_by("-finalized_on")[:10]],
            "note": core.NOT_ASSURANCE,
        }
        if ctx.has("risk.incident.view"):
            from apps.grc.models import SecurityIncident

            out["major_incidents"] = SecurityIncident.objects.filter(organization=ctx.organization, severity__in=["critical", "high"],
                                                                     detected_at__date__gte=today - timedelta(days=90)).count()
        return Response(out)


class CalendarView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("assurance.engagement.view")
        today = timezone.localdate()
        start = today - timedelta(days=30)
        end = today + timedelta(days=180)
        ev = []
        for e in core.visible_engagements(ctx).exclude(status="cancelled").filter(Q(planned_start__range=(start, end)) | Q(planned_end__range=(start, end))):
            kind = "external" if e.audit_type in ("external", "certification", "regulatory") else "audit"
            if e.planned_start:
                ev.append({"date": e.planned_start, "kind": kind, "label": f"{e.number} starts — {e.title}", "link": f"{P}/engagements/{e.pk}"})
            if e.planned_end:
                ev.append({"date": e.planned_end, "kind": "report", "label": f"{e.number} planned end — {e.title}", "link": f"{P}/engagements/{e.pk}"})
        for a in qs(ctx, "actions").filter(due_on__range=(start, end)).exclude(status__in=["validated", "cancelled"]).select_related("finding")[:200]:
            ev.append({"date": a.due_on, "kind": "follow_up", "label": f"{a.number} due — {a.finding.number}", "link": f"{P}/actions?open={a.pk}"})
        for r in qs(ctx, "requests").filter(due_on__range=(start, end), status__in=core.OPEN_REQUEST)[:200] if ctx.has("assurance.fieldwork.view") else []:
            ev.append({"date": r.due_on, "kind": "request", "label": f"{r.number} evidence due — {r.title}", "link": f"{P}/requests?open={r.pk}"})
        if ctx.has("risk.control_test.view"):
            from apps.grc.models import ControlTest

            for t in ControlTest.objects.filter(organization=ctx.organization, planned_on__range=(start, end)).select_related("control")[:100]:
                ev.append({"date": t.planned_on, "kind": "control_test", "label": f"Control test {t.number} ({t.control.number}) — Risk & Compliance", "link": f"/risk/tests?open={t.pk}"})
        return Response({"events": sorted(ev, key=lambda x: x["date"])})


class AnalyticsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("assurance.analytics.view")
        today = timezone.localdate()
        es = core.visible_engagements(ctx)
        done = es.filter(status__in=["final_report", "follow_up", "closed"], actual_start__isnull=False, actual_end__isnull=False)
        fs = AuditFinding.objects.filter(engagement__in=es).exclude(status="draft")
        open_ = fs.filter(status__in=core.OPEN_FINDING)
        closed = fs.filter(status="closed", closed_on__isnull=False, due_on__isnull=False)
        reports = AuditReport.objects.filter(engagement__in=done, status="final", finalized_on__isnull=False).select_related("engagement")

        def days(a, b):
            return (b - a).days if a and b else None

        cycle = [days(e.actual_start, e.actual_end) for e in done]
        report_t = [days(r.engagement.actual_end, r.finalized_on) for r in reports]
        resp_t = []
        for f in fs.filter(issued_on__isnull=False).prefetch_related("responses"):
            first = min((r.created_at.date() for r in f.responses.all()), default=None)
            if first:
                resp_t.append((first - f.issued_on).days)
        val_t = []
        for v in Validation.objects.filter(finding__in=fs).select_related("finding"):
            done_on = v.finding.actions.exclude(completed_on__isnull=True).order_by("-completed_on").values_list("completed_on", flat=True).first()
            val_t.append(days(done_on, v.performed_on))
        avg = lambda xs: round(sum(x for x in xs if x is not None) / len([x for x in xs if x is not None]), 1) if [x for x in xs if x is not None] else None  # noqa: E731
        planned = es.filter(plan__year=today.year).exclude(status="cancelled")
        hi = AuditableEntity.objects.filter(organization=ctx.organization, status="active", priority__in=["critical", "high"])
        by = lambda q, f: list(q.values(f).annotate(n=Count("id")).order_by("-n"))  # noqa: E731
        age = {"0_30": 0, "31_90": 0, "91_180": 0, "180_plus": 0}
        for f in open_.filter(issued_on__isnull=False).only("issued_on"):
            d = (today - f.issued_on).days
            age["0_30" if d <= 30 else "31_90" if d <= 90 else "91_180" if d <= 180 else "180_plus"] += 1
        qa = QualityReview.objects.filter(engagement__in=es)
        kpis = {
            "plan_completion_pct": round(100 * planned.filter(status__in=["final_report", "follow_up", "closed"]).count() / planned.count()) if planned.count() else None,
            "avg_cycle_days": avg(cycle), "avg_report_days": avg(report_t), "avg_response_days": avg(resp_t), "avg_validation_days": avg(val_t),
            "closure_rate_pct": round(100 * fs.filter(status__in=["closed", "accepted_risk"]).count() / fs.count()) if fs.count() else None,
            "overdue_action_pct": round(100 * AuditAction.objects.filter(finding__in=fs, status="overdue").count() / max(1, AuditAction.objects.filter(finding__in=fs).exclude(
                status="cancelled").count())),
            "repeat_rate_pct": round(100 * fs.filter(repeat_of__isnull=False).count() / fs.count()) if fs.count() else None,
            "high_risk_coverage_pct": round(100 * hi.filter(last_audited_on__isnull=False).count() / hi.count()) if hi.count() else None,
            "qa_pass_rate_pct": round(100 * qa.filter(result="pass").count() / qa.count()) if qa.count() else None,
        }
        return Response({
            "kpis": kpis,
            "performance": {"planned": planned.count(), "completed": planned.filter(status__in=["final_report", "follow_up", "closed"]).count(), "avg_cycle_days": kpis["avg_cycle_days"],
                            "avg_reporting_days": kpis["avg_report_days"],
                            "on_time": sum(1 for e in done if e.planned_end and e.actual_end and e.actual_end <= e.planned_end), "done": done.count()},
            "findings": {"by_severity": by(fs, "severity"), "by_unit": [{"unit": x["org_unit__name"] or "—", "n": x["n"]} for x in fs.values("org_unit__name").annotate(
                n=Count("id")).order_by("-n")[:12]], "by_category": by(fs.exclude(category=""), "category")[:12], "by_root_cause": by(fs.exclude(root_cause_category=""), "root_cause_category"),
                         "by_age": age, "new_90d": fs.filter(issued_on__gte=today - timedelta(days=90)).count(),
                         "closed_90d": fs.filter(closed_on__gte=today - timedelta(days=90)).count(), "repeat": fs.filter(repeat_of__isnull=False).count()},
            "remediation": {"closed_on_time": closed.filter(closed_on__lte=F("due_on")).count(), "closed_late": closed.filter(closed_on__gt=F("due_on")).count(),
                            "reopened": fs.filter(reopen_count__gt=0).count(), "open_overdue": open_.filter(due_on__lt=today).count(), "open": open_.count()},
            "auditor_quality": {"basis": "Quality, timeliness and evidence — not just counts of audits or findings.",
                                "qa_pass_rate_pct": kpis["qa_pass_rate_pct"],
                                "procedures_returned": Procedure.objects.filter(engagement__in=es, review_note__gt="").count(),
                                "findings_with_evidence_pct": round(100 * fs.filter(Q(evidence__isnull=False) | Q(procedure__evidence__isnull=False)).distinct().count()
                                                                    / fs.count()) if fs.count() else None},
            "responses": ManagementResponse.objects.filter(finding__in=fs).count(),
            "note": core.NOT_ASSURANCE,
        })


class DataTestsView(FinView):
    """Audit data analytics over records the auditor can already see. Results are leads for an auditor to examine —
    never findings, and never a conclusion about a person."""

    TESTS = {
        "approval_sod": "Approvals decided by the person who requested them",
        "approval_overdue": "Approval requests waiting longer than 7 days",
        "duplicate_titles": "Approval requests with identical titles and amounts in 30 days",
    }

    def get(self, request):
        ctx = self.authz
        ctx.require("assurance.fieldwork.manage")
        test = request.query_params.get("test")
        if not test:
            return Response({"tests": [{"key": k, "label": v} for k, v in self.TESTS.items()]})
        if test not in self.TESTS:
            raise DomainError("Unknown test.", code="not_found", status_code=404)
        if not ctx.has("workflows.request.view") and not ctx.has("assurance.engagement.approve"):
            raise DomainError("This test reads approvals; you need access to them.", code="forbidden", status_code=403)
        from apps.workflows.models import ApprovalRequest, ApprovalStep

        base = ApprovalRequest.objects.filter(organization=ctx.organization)
        rows = []
        if test == "approval_sod":
            for st in ApprovalStep.objects.filter(request__in=base, decided_by_id=F("request__requested_by_id")).select_related("request")[:200]:
                rows.append({"ref": st.request.reference, "title": st.request.title, "detail": f"Step {st.sequence} decided by the requester"})
        elif test == "approval_overdue":
            for r in base.filter(status="pending", created_at__lt=timezone.now() - timedelta(days=7)).order_by("created_at")[:200]:
                rows.append({"ref": r.reference, "title": r.title, "detail": f"Waiting since {r.created_at.date()}"})
        else:
            dup = base.filter(created_at__gte=timezone.now() - timedelta(days=30)).values("title", "amount").annotate(n=Count("id")).filter(n__gt=1)[:100]
            rows = [{"ref": "—", "title": d["title"], "detail": f"{d['n']} requests, amount {d['amount']}"} for d in dup]
        record(request, "assurance.data_test.run", category="access", module="assurance", new={"test": test, "rows": len(rows)})
        return Response({"test": test, "label": self.TESTS[test], "rows": rows,
                         "note": "Leads for an auditor to examine — not findings, and not a conclusion about any person."})


SETTINGS_FIELDS = ("severity_due_days", "conclusions", "frequency_months", "priority_weights", "priority_bands", "cooling_off_months", "validation_required",
                   "qa_required", "escalation_days", "request_reminder_days", "retention_years", "repeat_lookback_years")


class SettingsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("assurance.settings.view")
        p = core.policy(ctx.organization)
        return Response({**{f: getattr(p, f) for f in SETTINGS_FIELDS}, "can_configure": ctx.has("assurance.settings.configure"),
                         "factors": [{"key": k, "label": v} for k, v in core.FACTOR_LABELS.items()]})

    def patch(self, request):
        ctx = self.authz
        ctx.require("assurance.settings.configure")
        p = core.policy(ctx.organization)
        d, old = request.data, {}
        sev = set(core.SEV_ORDER)
        for f in SETTINGS_FIELDS:
            if f not in d:
                continue
            v = d[f]
            try:
                if f == "severity_due_days":
                    v = {str(k): int(x) for k, x in dict(v).items() if k in sev}
                    if any(x < 0 or x > 730 for x in v.values()):
                        raise ValueError
                elif f == "frequency_months":
                    v = {str(k): int(x) for k, x in dict(v).items() if k in core.PRI_ORDER}
                    if any(x < 1 or x > 120 for x in v.values()):
                        raise ValueError
                elif f == "priority_weights":
                    v = {str(k): int(x) for k, x in dict(v).items() if k in core.FACTOR_LABELS}
                    if any(x < 0 or x > 100 for x in v.values()) or not any(v.values()):
                        raise ValueError
                elif f == "priority_bands":
                    v = sorted([[int(a), str(b)] for a, b in v], key=lambda x: -x[0])
                    if any(b not in core.PRI_ORDER for _, b in v) or v[-1][0] != 0:
                        raise ValueError
                elif f == "conclusions":
                    v = [[str(a).strip(), str(b).strip()] for a, b in v if str(a).strip() and str(b).strip()]
                    if not v:
                        raise ValueError
                elif f == "validation_required":
                    v = [x for x in v if x in sev]
                elif f == "escalation_days":
                    v = sorted({int(x) for x in (v if isinstance(v, list) else str(v).replace(",", " ").split())})
                elif f in ("cooling_off_months", "request_reminder_days", "repeat_lookback_years"):
                    v = int(v)
                    if v < 0 or v > 60:
                        raise ValueError
                elif f == "qa_required":
                    v = bool(v)
                elif f == "retention_years":
                    v = {str(k): int(x) for k, x in dict(v).items()}
            except (TypeError, ValueError, AttributeError):
                raise DomainError("That value isn't valid.", code="validation_error", details={f: ["Invalid."]}) from None
            old[f] = getattr(p, f)
            setattr(p, f, v)
        p.save()
        record(request, "assurance.settings.updated", category="config", module="assurance", old={k: str(v)[:200] for k, v in old.items()},
               new={k: str(getattr(p, k))[:200] for k in old})
        return self.get(request)


class EngagementHistoryView(FinView):
    """Audit trail of an engagement and everything in it (tamper-resistant: append-only events plus the platform audit log)."""

    def get(self, request, pk):
        ctx = self.authz
        e = _get(ctx, "engagements", pk)
        if core.is_external(ctx):
            raise DomainError("Not available to external auditors.", code="forbidden", status_code=403)
        from .models import AEvent

        ids = [str(e.pk)] + [str(x) for x in e.procedures.values_list("pk", flat=True)] + [str(x) for x in e.findings.values_list("pk", flat=True)] + [
            str(x) for x in e.evidence.values_list("pk", flat=True)] + [str(x) for x in e.reports.values_list("pk", flat=True)] + [
            str(x) for x in e.requests.values_list("pk", flat=True)] + [str(x) for x in e.papers.values_list("pk", flat=True)]
        rows = AEvent.objects.filter(organization=ctx.organization, record_id__in=ids).select_related("actor").order_by("-created_at")[:300]
        return Response({"rows": [{"at": r.created_at, "record": r.record_type, "kind": r.kind, "from": r.from_status, "to": r.to_status, "reason": r.reason,
                                   "by": _n(r.actor) or "System"} for r in rows]})

