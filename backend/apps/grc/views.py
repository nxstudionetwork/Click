"""Risk, Compliance & Security API (/api/v1/os/risk/*): command center, my work queue, risk actions (assess, accept,
heatmap), policy lifecycle and acknowledgment, exceptions, incident escalation and Legal referral, third-party rating and
concentration, access security (read from Identity & Access), the governance calendar, analytics / executive report and
settings. Registers are served under r/<kind>."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, Q
from django.utils import timezone
from rest_framework.response import Response

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance.views import FinView

from . import core
from .models import (Assessment, Certification, Control, CorrectiveAction, Finding, Policy, PolicyAck, RecoveryTest, Requirement, Risk,
                     SecurityAlert, SecurityIncident, ThirdParty, Vulnerability)
from .regs import ALERTS, EXCEPTIONS, INCIDENTS, POLICIES, REGISTRY, RISKS, THIRD_PARTIES

NAV = [
    ("overview", "Overview", [("home", "Command center", "/risk", None), ("my", "My work", "/risk/my-work", None), ("policies-me", "My policies", "/risk/my-policies", None)]),
    ("risk", "Risk", [("risks", "Risk register", "/risk/risks", "risk.risk.view"), ("heatmap", "Heatmap", "/risk/heatmap", "risk.risk.view"),
                      ("treatments", "Treatment", "/risk/treatments", "risk.risk.view"), ("acceptances", "Risk acceptance", "/risk/acceptances", "risk.acceptance.view"),
                      ("appetite", "Risk appetite", "/risk/appetite", "risk.appetite.view"), ("kris", "Key risk indicators", "/risk/kris", "risk.kri.view")]),
    ("compliance", "Compliance", [("frameworks", "Frameworks & regulations", "/risk/frameworks", "risk.compliance.view"),
                                  ("requirements", "Requirements", "/risk/requirements", "risk.compliance.view"),
                                  ("obligations", "Obligations", "/risk/obligations", "risk.compliance.view"), ("policies", "Policies", "/risk/policies", "risk.policy.view"),
                                  ("controls", "Control library", "/risk/controls", "risk.control.view"), ("tests", "Control testing", "/risk/tests", "risk.control_test.view"),
                                  ("evidence", "Evidence", "/risk/evidence", "risk.evidence.view"), ("assessments", "Assessments & audits", "/risk/assessments", "risk.assessment.view"),
                                  ("findings", "Findings", "/risk/findings", "risk.finding.view"), ("actions", "Corrective actions", "/risk/actions", "risk.action.view"),
                                  ("exceptions", "Exceptions", "/risk/exceptions", "risk.exception.view"),
                                  ("certifications", "Certifications", "/risk/certifications", "risk.compliance.view")]),
    ("security", "Security", [("assets", "Assets", "/risk/assets", "risk.security.view"), ("data", "Data", "/risk/data", "risk.security.view"),
                              ("vulnerabilities", "Vulnerabilities", "/risk/vulnerabilities", "risk.vulnerability.view"),
                              ("threats", "Threats", "/risk/threats", "risk.security.view"), ("alerts", "Security monitoring", "/risk/alerts", "risk.alert.view"),
                              ("incidents", "Security incidents", "/risk/incidents", "risk.incident.view"), ("access", "Access security", "/risk/access", "risk.security.view")]),
    ("third", "Third-party risk", [("third-parties", "Third parties", "/risk/third-parties", "risk.third_party.view")]),
    ("bc", "Business continuity", [("services", "Critical services & BIA", "/risk/services", "risk.continuity.view"),
                                   ("plans", "Continuity & DR plans", "/risk/plans", "risk.continuity.view"),
                                   ("recovery-tests", "Recovery testing", "/risk/recovery-tests", "risk.continuity.view"),
                                   ("crises", "Crisis management", "/risk/crises", "risk.crisis.view")]),
    ("governance", "Governance", [("calendar", "Governance calendar", "/risk/calendar", "risk.governance.view|risk.compliance.view"),
                                  ("committees", "Committees & decisions", "/risk/committees", "risk.governance.view"),
                                  ("awareness", "Security awareness", "/risk/awareness", "risk.governance.view")]),
    ("insight", "Analytics", [("analytics", "Analytics & executive report", "/risk/analytics", "risk.analytics.view")]),
    ("admin", "Administration", [("settings", "Settings", "/risk/settings", "risk.settings.view")]),
]


def _allowed(ctx, perm):
    return perm is None or any(ctx.has(p) for p in perm.split("|"))


def _n(u):
    return (u.full_name or u.email) if u else None


def qs(ctx, kind):
    k = REGISTRY.kind(kind)
    return REGISTRY.qs(ctx, k) if ctx.has(k.view) else k.model.objects.none()


def card(o, link, **extra):
    return {"id": str(o.pk), "number": getattr(o, "number", ""), "title": getattr(o, "title", str(o)), "status": o.status,
            "status_label": o.get_status_display(), "link": f"{link}?open={o.pk}", **extra}


class NavView(FinView):
    def get(self, request):
        ctx = self.authz
        return Response({"sections": [{"key": k, "label": lbl, "items": vis} for k, lbl, items in NAV
                                      if (vis := [{"key": a, "label": b, "path": c} for a, b, c, perm in items if _allowed(ctx, perm)])]})


class HomeView(FinView):
    """Command center — each block appears only with the permission for it and counts only records the person can see."""

    def get(self, request):
        ctx = self.authz
        today = timezone.localdate()
        out = {"attention": [], "note": core.NOT_A_CERTIFICATE}
        if ctx.has("risk.risk.view"):
            rs = qs(ctx, "risks").exclude(status="closed")
            out["risk"] = {"critical": rs.filter(residual_level="critical").count(), "high": rs.filter(residual_level="high").count(),
                           "increasing": rs.filter(trend="increasing").count(), "accepted": rs.filter(status="accepted").count(),
                           "overdue_mitigation": rs.filter(due_on__lt=today, status__in=["treatment", "mitigating"]).count(),
                           "emerging": rs.filter(emerging=True).count(), "outside_appetite": rs.filter(outside_appetite=True).count(),
                           "not_assessed": rs.filter(residual_score__isnull=True).count()}
            out["top_risks"] = [card(r, "/risk/risks", residual=r.get_residual_level_display() or None, inherent=r.get_inherent_level_display() or None,
                                     trend=r.trend, owner=_n(r.owner), outside=r.outside_appetite)
                                for r in rs.exclude(residual_score__isnull=True).order_by("-residual_score", "-inherent_score")[:10]]
            if out["risk"]["outside_appetite"]:
                out["attention"].append({"label": f"{out['risk']['outside_appetite']} risk(s) outside appetite", "link": "/risk/risks", "tone": "danger"})
        if ctx.has("risk.compliance.view"):
            reqs = qs(ctx, "requirements").filter(status="active").exclude(applicability="not_applicable")
            comp = dict(reqs.values_list("compliance").annotate(n=Count("id")))
            assessed = sum(v for k, v in comp.items() if k != "pending_assessment")
            out["compliance"] = {"requirements": reqs.count(), "by_status": comp, "compliant_pct": round(100 * comp.get("compliant", 0) / assessed) if assessed else None,
                                 "open_requirements": reqs.exclude(compliance__in=["compliant"]).count(),
                                 "overdue_obligations": qs(ctx, "obligations").filter(status__in=["overdue", "missed"]).count(),
                                 "pending_assessments": qs(ctx, "assessments").exclude(status__in=["completed", "cancelled"]).count() if ctx.has("risk.assessment.view") else None}
        if ctx.has("risk.control.view"):
            cs = qs(ctx, "controls").filter(status="active")
            eff = dict(cs.values_list("effectiveness").annotate(n=Count("id")))
            out["controls"] = {"effective": eff.get("effective", 0), "partially_effective": eff.get("partially_effective", 0), "ineffective": eff.get("ineffective", 0),
                               "not_tested": eff.get("not_tested", 0), "overdue_testing": cs.filter(next_test_on__lt=today).count()}
            if out["controls"]["ineffective"]:
                out["attention"].append({"label": f"{out['controls']['ineffective']} ineffective control(s)", "link": "/risk/controls?effectiveness=ineffective", "tone": "danger"})
        if ctx.has("risk.finding.view"):
            fs = qs(ctx, "findings").exclude(status__in=["closed", "risk_accepted"])
            out["findings"] = {"open": fs.count(), "critical": fs.filter(severity__in=["critical", "high"]).count(), "overdue": fs.filter(due_on__lt=today).count()}
        if ctx.has("risk.incident.view"):
            inc = qs(ctx, "incidents").exclude(status__in=["closed", "lessons"])
            out["security"] = {"open_incidents": inc.count(), "critical_incidents": inc.filter(severity__in=["critical", "high"]).count()}
            if out["security"]["critical_incidents"]:
                out["attention"].append({"label": f"{out['security']['critical_incidents']} high / critical security incident(s) open", "link": "/risk/incidents", "tone": "danger"})
        if ctx.has("risk.vulnerability.view"):
            vs = qs(ctx, "vulnerabilities").exclude(status__in=["closed", "false_positive"])
            out.setdefault("security", {}).update({"critical_vulnerabilities": vs.filter(severity="critical").count(), "overdue_vulnerabilities": vs.filter(due_on__lt=today).count(),
                                                   "high_risk_assets": qs(ctx, "assets").filter(security_status="at_risk").count() if ctx.has("risk.security.view") else None})
        if ctx.has("risk.alert.view"):
            out.setdefault("security", {})["open_alerts"] = qs(ctx, "alerts").filter(status__in=["new", "investigating"]).count()
        if ctx.has("risk.exception.view"):
            out["exceptions"] = {"active": qs(ctx, "exceptions").filter(status="approved").count(),
                                 "expiring_30": qs(ctx, "exceptions").filter(status="approved", expires_on__lte=today + timedelta(days=30)).count()}
        if ctx.has("risk.governance.view"):
            out["decisions_required"] = [card(d, "/risk/committees", on=d.decided_on) for d in qs(ctx, "decisions").filter(status="proposed")[:8]]
        out["my"] = my_counts(ctx)
        return Response(out)


def my_counts(ctx):
    u = ctx.user.pk
    today = timezone.localdate()
    return {"risks": Risk.objects.filter(organization=ctx.organization, owner_id=u).exclude(status="closed").count(),
            "controls": Control.objects.filter(organization=ctx.organization, owner_id=u, status="active").count(),
            "actions": CorrectiveAction.objects.filter(organization=ctx.organization, owner_id=u, status__in=["planned", "in_progress", "overdue", "rejected"]).count(),
            "overdue_actions": CorrectiveAction.objects.filter(organization=ctx.organization, owner_id=u, status="overdue").count(),
            "requirements": Requirement.objects.filter(organization=ctx.organization, owner_id=u, status="active").count(),
            "vulnerabilities": Vulnerability.objects.filter(organization=ctx.organization, owner_id=u).exclude(status__in=["closed", "false_positive"]).count(),
            "policies_to_ack": PolicyAck.objects.filter(organization=ctx.organization, user_id=u, acknowledged_at__isnull=True, version__status="approved").count(),
            "reviews": Assessment.objects.filter(organization=ctx.organization, lead_id=u).exclude(status__in=["completed", "cancelled"]).count()
            + Control.objects.filter(organization=ctx.organization, owner_id=u, next_test_on__lte=today + timedelta(days=14)).count()}


class MyWorkView(FinView):
    """My risks, controls, actions, compliance, security work and reviews — only records the person owns or is assigned."""

    def get(self, request):
        ctx = self.authz
        u, org = ctx.user.pk, ctx.organization
        today = timezone.localdate()
        return Response({
            "risks": [card(r, "/risk/risks", residual=r.get_residual_level_display() or None, review=r.next_review_on)
                      for r in Risk.objects.filter(organization=org, owner_id=u).exclude(status="closed").order_by("-residual_score")[:20]],
            "controls": [card(c, "/risk/controls", effectiveness=c.get_effectiveness_display(), next_test=c.next_test_on)
                         for c in Control.objects.filter(organization=org, owner_id=u, status="active")[:20]],
            "actions": [card(a, "/risk/actions", due=a.due_on, overdue=a.due_on < today, finding=a.finding.number)
                        for a in CorrectiveAction.objects.filter(organization=org, owner_id=u, status__in=["planned", "in_progress", "overdue", "rejected"])
                        .select_related("finding").order_by("due_on")[:30]],
            "requirements": [card(r, "/risk/requirements", compliance=r.get_compliance_display())
                             for r in Requirement.objects.filter(organization=org, owner_id=u, status="active")[:20]],
            "security": [card(v, "/risk/vulnerabilities", severity=v.severity, due=v.due_on) for v in Vulnerability.objects.filter(
                organization=org, owner_id=u).exclude(status__in=["closed", "false_positive"]).order_by("due_on")[:20]]
            + [card(i, "/risk/incidents", severity=i.severity) for i in core.visible_incidents(ctx).filter(
                Q(commander_id=u) | Q(response_team__contains=[{"user_id": str(u)}])).exclude(status__in=["closed", "lessons"])[:10]],
            "reviews": [card(a, "/risk/assessments", kind=a.get_kind_display()) for a in Assessment.objects.filter(
                organization=org, lead_id=u).exclude(status__in=["completed", "cancelled"])[:10]]
            + [card(t, "/risk/tests", control=t.control.number) for t in __import__("apps.grc.models", fromlist=["ControlTest"]).ControlTest.objects.filter(
                organization=org, tester_id=u, status__in=["planned", "evidence"]).select_related("control")[:10]],
        })


# ---------------------------------------------------------------------------------------------------------------------
class RiskActionView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        r = REGISTRY.get(ctx, RISKS, pk)
        if action == "assess":
            if not (ctx.has("risk.risk.edit") or ctx.user.pk == r.owner_id):
                raise DomainError("Only the risk owner or Risk can assess.", code="forbidden", status_code=403)
            core.assess(request, ctx, r, request.data)
        elif action == "accept":
            ctx.require("risk.acceptance.create")
            a = core.request_acceptance(request, ctx, r, request.data)
            return Response({"id": str(a.pk), "number": a.number, "approval": str(a.approval_id)}, status=201)
        else:
            raise DomainError("Unknown action.", code="not_found", status_code=404)
        r.refresh_from_db()
        return Response(REGISTRY.row(ctx, RISKS, r))

    def get(self, request, pk, action):
        ctx = self.authz
        r = REGISTRY.get(ctx, RISKS, pk)
        if action != "assessments":
            raise DomainError("Not found.", code="not_found", status_code=404)
        return Response({"rows": [{"id": str(a.pk), "on": a.assessed_on, "by": _n(a.assessed_by), "reason": a.get_reason_display(), "inherent": a.inherent_score,
                                   "residual": a.residual_score, "level": a.get_residual_level_display(), "controls": a.control_effectiveness, "notes": a.notes}
                                  for a in r.assessments.select_related("assessed_by")[:50]],
                         "controls": [{"number": c.number, "title": c.title, "effectiveness": c.get_effectiveness_display()} for c in r.controls.all()],
                         "requirements": [{"number": q.number, "title": q.title, "compliance": q.get_compliance_display()} for q in r.requirements.all()],
                         "appetite": (lambda a: {"title": a.title, "threshold": a.threshold_score, "escalation": a.escalation_score, "tolerance": a.get_tolerance_display()}
                                      if a else None)(core.appetite_for(r)),
                         "trend_note": "A trend needs at least two assessments." if r.trend == "unknown" else None})


class HeatmapView(FinView):
    """Likelihood × impact counts (residual by default), filterable. Labels come from the organization's matrix."""

    def get(self, request):
        ctx = self.authz
        ctx.require("risk.risk.view")
        p = request.query_params
        basis = "inherent" if p.get("basis") == "inherent" else "residual"
        rs = qs(ctx, "risks").exclude(status="closed").filter(**{f"{basis}_likelihood__isnull": False})
        for f in ("category_id", "org_unit_id", "owner_id", "status", "business_domain"):
            if p.get(f):
                rs = rs.filter(**{f: p[f]})
        cells = {}
        for li, im, n in rs.values_list(f"{basis}_likelihood", f"{basis}_impact").annotate(n=Count("id")):
            cells[f"{li}-{im}"] = n
        pol = core.policy(ctx.organization)
        return Response({"basis": basis, "cells": cells, "likelihood": pol.likelihood_labels, "impact": pol.impact_labels,
                         "levels": {f"{l_}-{i_}": core.level(pol, core.score(pol, l_, i_)) for l_ in range(1, 6) for i_ in range(1, 6)},
                         "total": rs.count(), "unrated": qs(ctx, "risks").exclude(status="closed").filter(**{f"{basis}_likelihood__isnull": True}).count()})


class ExceptionActionView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        x = REGISTRY.get(ctx, EXCEPTIONS, pk)
        if action != "submit":
            raise DomainError("Unknown action.", code="not_found", status_code=404)
        if ctx.user.pk not in (x.owner_id, x.requested_by_id) and not ctx.has("risk.exception.create"):
            raise DomainError("Only the requester or owner submits.", code="forbidden", status_code=403)
        core.submit_exception(request, ctx, x)
        return Response(REGISTRY.row(ctx, EXCEPTIONS, x))


class PolicyActionView(FinView):
    def get(self, request, pk, action):
        ctx = self.authz
        p = REGISTRY.get(ctx, POLICIES, pk)
        if action != "versions":
            raise DomainError("Not found.", code="not_found", status_code=404)
        acks = PolicyAck.objects.filter(version=p.current_version) if p.current_version_id else PolicyAck.objects.none()
        return Response({"versions": [{"id": str(v.pk), "version": v.version, "status": v.get_status_display(), "summary": v.summary, "body": v.body,
                                       "sha256": v.sha256[:16], "author": _n(v.author), "approved_by": _n(v.approved_by), "effective_on": v.effective_on,
                                       "retired_on": v.retired_on} for v in p.versions.select_related("author", "approved_by")],
                         "acknowledgment": {"required": acks.count(), "done": acks.filter(acknowledged_at__isnull=False).count(),
                                            "questions": [{"question": a.question, "answer": a.answer, "by": _n(a.user)} for a in acks.exclude(question="")[:20]]
                                            if ctx.has("risk.policy.edit") else []}})

    def post(self, request, pk, action):
        ctx = self.authz
        if action == "acknowledge" or action == "ask":
            return self._ack(request, ctx, pk, action)
        p = REGISTRY.get(ctx, POLICIES, pk)
        ctx.require("risk.policy.edit")
        if action == "version":
            core.policy_version(request, ctx, p, request.data)
        elif action == "submit":
            core.submit_policy(request, ctx, p)
        else:
            raise DomainError("Unknown action.", code="not_found", status_code=404)
        p.refresh_from_db()
        return Response(REGISTRY.row(ctx, POLICIES, p))

    def _ack(self, request, ctx, pk, action):
        """Anyone in the audience acknowledges the published version (no policy permission needed)."""
        a = PolicyAck.objects.filter(organization=ctx.organization, user=ctx.user, version__policy_id=pk, version__status="approved").select_related("version__policy").first()
        if a is None:
            raise DomainError("Nothing to acknowledge.", code="not_found", status_code=404)
        if action == "ask":
            q = str(request.data.get("question") or "").strip()
            if not q:
                raise DomainError("Write your question.", code="validation_error")
            a.question = q[:2000]
            a.save(update_fields=["question", "updated_at"])
            p = a.version.policy
            if p.owner_id:
                from apps.workspace.notify import notify

                notify(p.owner, "grc.policy_question", f"Question on {p.title}", body=q[:200], link=f"/risk/policies?open={p.pk}", module="risk")
        else:
            a.acknowledged_at = a.acknowledged_at or timezone.now()
            a.save(update_fields=["acknowledged_at", "updated_at"])
            record(request, "grc.policy.acknowledged", category="data", module="risk", resource=a.version.policy, new={"version": a.version.version})
        return Response({"ok": True})


class MyPoliciesView(FinView):
    def get(self, request):
        ctx = self.authz
        rows = PolicyAck.objects.filter(organization=ctx.organization, user=ctx.user, version__status="approved").select_related("version__policy")
        return Response({"rows": [{"policy_id": str(a.version.policy_id), "number": a.version.policy.number, "title": a.version.policy.title,
                                   "version": a.version.version, "effective_on": a.version.effective_on, "body": a.version.body,
                                   "acknowledged_at": a.acknowledged_at, "question": a.question, "answer": a.answer} for a in rows]})


class IncidentActionView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        if action == "from-alert":
            return self._from_alert(request, ctx, pk)
        i = REGISTRY.get(ctx, INCIDENTS, pk)
        if action == "legal-matter":
            m = core.open_legal_matter(request, ctx, i)
            return Response({"id": str(m.pk), "number": m.number}, status=201)
        if action == "finding":
            ctx.require("risk.finding.create")
            f = Finding.objects.create(organization=i.organization, number=core.num(i.organization, "grc_finding"), title=f"From incident {i.number}: {request.data.get('title') or i.title}"[:200],
                                       description=str(request.data.get("description") or i.root_cause or i.impact or i.title), source="incident",
                                       severity=request.data.get("severity") or ("high" if i.severity in ("high", "critical") else "medium"), domain="security",
                                       incident=i, owner=ctx.user, classification="restricted")
            core.ev(f, "created", f"From security incident {i.number}", request.user)
            return Response({"id": str(f.pk), "number": f.number}, status=201)
        raise DomainError("Unknown action.", code="not_found", status_code=404)

    def _from_alert(self, request, ctx, alert_pk):
        """An analyst escalates an alert: link it to an existing incident or open a new one. Never automatic."""
        ctx.require("risk.alert.manage")
        a = REGISTRY.get(ctx, ALERTS, alert_pk)
        if a.status not in ("new", "investigating"):
            raise DomainError("Only an open alert can be escalated.", code="invalid_state", status_code=409)
        inc_id = request.data.get("incident_id")
        if inc_id:
            i = REGISTRY.get(ctx, INCIDENTS, inc_id)
        else:
            ctx.require("risk.incident.create")
            i = SecurityIncident.objects.create(organization=a.organization, number=core.num(a.organization, "grc_incident"), title=a.title, incident_type=request.data.get(
                "incident_type") or "suspicious_activity", detected_at=a.detected_at, detection_source=f"Alert {a.number} ({a.source})", severity=a.severity)
            if a.asset_id:
                i.assets.add(a.asset)
            core.incident_saved(ctx, request, i, {})
            core.ev(i, "created", f"Escalated from alert {a.number}", request.user)
        old = a.status
        a.status, a.incident = "escalated", i
        a.save(update_fields=["status", "incident", "updated_at"])
        core.ev(a, "status", f"Escalated to {i.number}", request.user, old, "escalated")
        return Response({"id": str(i.pk), "number": i.number}, status=201)


class ThirdPartyView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("risk.third_party.view")
        tps = qs(ctx, "third-parties").exclude(status="offboarded")
        return Response({"by_rating": dict(tps.values_list("rating").annotate(n=Count("id"))), "by_profile": dict(tps.values_list("profile").annotate(n=Count("id"))),
                         "concentration": core.concentration(ctx.organization), "reviews_due": tps.filter(review_on__lte=timezone.localdate() + timedelta(days=30)).count(),
                         "note": "Ratings are explainable indicators. Restriction or exit is a Legal / Procurement / business decision — never automatic."})

    def post(self, request, pk=None):
        ctx = self.authz
        ctx.require("risk.third_party.manage")
        t = REGISTRY.get(ctx, THIRD_PARTIES, pk)
        core.rate_third_party(t)
        return Response(REGISTRY.row(ctx, THIRD_PARTIES, t))


class AccessSecurityView(FinView):
    """Access governance read from Identity & Access (the source of truth): privileged, dormant, temporary and break-glass
    access, failed sign-ins, live SoD exceptions and open reviews. Names only for people allowed to analyse access."""

    def get(self, request):
        ctx = self.authz
        ctx.require("risk.security.view")
        from apps.access.models import AccessReview, EmergencyAccess, OSAccount, RoleAssignment, SoDException
        from apps.audit.models import AuditEvent

        org, now = ctx.organization, timezone.now()
        names = ctx.has("access.analysis.view")
        active = OSAccount.objects.filter(organization=org, status="active")
        live = RoleAssignment.objects.filter(role__organization=org, is_active=True).filter(Q(valid_until__isnull=True) | Q(valid_until__gt=now))
        priv = live.filter(Q(role__requires_mfa=True) | Q(role__key__in=["os-admin", "executive"]) | Q(role__emergency_eligible=True)).select_related("user", "role")
        dormant = active.filter(Q(last_login_at__lt=now - timedelta(days=90)) | Q(last_login_at__isnull=True, created_at__lt=now - timedelta(days=30))).select_related("user")
        temp = live.filter(valid_until__isnull=False).select_related("user", "role")
        brk = EmergencyAccess.objects.filter(organization=org, status="active").select_related("user", "role")
        failed = AuditEvent.objects.filter(organization=org, category="auth", outcome="failure", created_at__gte=now - timedelta(days=7)).count()
        sod = [x for x in SoDException.objects.filter(organization=org).select_related("user", "rule") if x.is_live]
        reviews = AccessReview.objects.filter(organization=org, status="open")
        emp = active.filter(kind="employee")
        mfa = emp.filter(mfa_enabled_at__isnull=False).count()
        nm = lambda u: (u.full_name or u.email) if names else None  # noqa: E731
        return Response({
            "mfa": {"enabled": mfa, "accounts": emp.count(), "pct": round(100 * mfa / emp.count()) if emp.count() else None, "source": "Identity & Access"},
            "privileged": {"count": priv.count(), "without_mfa": sum(1 for a in priv if not getattr(getattr(a.user, "os_account", None), "mfa_enabled_at", None)),
                           "rows": [{"user": nm(a.user), "role": a.role.name, "until": a.valid_until} for a in priv[:50]] if names else []},
            "dormant": {"count": dormant.count(), "rows": [{"user": nm(a.user), "last_login": a.last_login_at} for a in dormant[:50]] if names else []},
            "temporary": {"count": temp.count(), "rows": [{"user": nm(a.user), "role": a.role.name, "until": a.valid_until} for a in temp[:50]] if names else []},
            "break_glass": {"count": brk.count(), "rows": [{"user": nm(e.user), "role": e.role.name, "until": e.ends_at, "reason": e.reason[:120]} for e in brk] if names else []},
            "failed_signins_7d": failed, "sod_exceptions": len(sod), "open_reviews": reviews.count(),
            "overdue_reviews": reviews.filter(due_on__lt=timezone.localdate()).count(),
            "names_visible": names, "note": "Identity & Access remains the source of truth; changes are made there, not here."})


class CalendarView(FinView):
    """Governance calendar: risk reviews, control tests, compliance deadlines, policy reviews, assessments, certifications,
    access reviews, BCP / DR tests — only items the person can see."""

    def get(self, request):
        ctx = self.authz
        if not (ctx.has("risk.governance.view") or ctx.has("risk.compliance.view")):
            ctx.require("risk.governance.view")
        today = timezone.localdate()
        days = min(max(int(request.query_params.get("days") or 90), 7), 365)
        end = today + timedelta(days=days)
        items = []

        def add(kind, title, on, link, number=""):
            if on and today - timedelta(days=30) <= on <= end:
                items.append({"kind": kind, "title": title, "on": on, "link": link, "number": number, "overdue": on < today})
        for r in qs(ctx, "risks").filter(next_review_on__lte=end).exclude(status="closed")[:200]:
            add("Risk review", r.title, r.next_review_on, f"/risk/risks?open={r.pk}", r.number)
        for c in qs(ctx, "controls").filter(next_test_on__lte=end, status="active")[:200]:
            add("Control test", c.title, c.next_test_on, f"/risk/controls?open={c.pk}", c.number)
        for o in qs(ctx, "obligations").filter(due_on__lte=end).exclude(status__in=["completed", "cancelled"])[:200]:
            add("Compliance deadline", o.title, o.due_on, f"/risk/obligations?open={o.pk}", o.number)
        for p in qs(ctx, "policies").filter(review_on__lte=end).exclude(status="retired")[:100]:
            add("Policy review", p.title, p.review_on, f"/risk/policies?open={p.pk}", p.number)
        for a in qs(ctx, "assessments").filter(starts_on__lte=end).exclude(status__in=["completed", "cancelled"])[:100]:
            add(a.get_kind_display(), a.title, a.starts_on, f"/risk/assessments?open={a.pk}", a.number)
        for c in qs(ctx, "certifications").filter(expires_on__lte=end)[:100]:
            add("Certification expiry", c.title, c.expires_on, f"/risk/certifications?open={c.pk}", c.number)
        for t in qs(ctx, "recovery-tests").filter(planned_on__lte=end, status="planned")[:100]:
            add("BCP / DR test", t.title, t.planned_on, f"/risk/recovery-tests?open={t.pk}", t.number)
        for x in qs(ctx, "exceptions").filter(status="approved", expires_on__lte=end)[:100]:
            add("Exception expiry", x.title, x.expires_on, f"/risk/exceptions?open={x.pk}", x.number)
        if ctx.has("access.review.view"):
            from apps.access.models import AccessReview

            for a in AccessReview.objects.filter(organization=ctx.organization, status="open", due_on__lte=end):
                add("Access review", a.name, a.due_on, "/access/reviews")
        items.sort(key=lambda x: x["on"])
        return Response({"items": items, "days": days})


class AnalyticsView(FinView):
    """Risk, compliance, security, audit-finding and control analytics plus the executive report — from authorized records."""

    def get(self, request):
        ctx = self.authz
        ctx.require("risk.analytics.view")
        today = timezone.localdate()
        rs = qs(ctx, "risks").exclude(status="closed")
        out = {"note": core.NOT_A_CERTIFICATE}
        if ctx.has("risk.risk.view"):
            out["risk"] = {"by_residual": dict(rs.values_list("residual_level").annotate(n=Count("id"))), "by_category": list(rs.values("category__name").annotate(n=Count("id")).order_by("-n")),
                           "by_domain": dict(rs.values_list("business_domain").annotate(n=Count("id"))), "trend": dict(rs.values_list("trend").annotate(n=Count("id"))),
                           "outside_appetite": rs.filter(outside_appetite=True).count(),
                           "treatment_progress": {"planned": qs(ctx, "treatments").filter(status="planned").count(), "in_progress": qs(ctx, "treatments").filter(status="in_progress").count(),
                                                  "done": qs(ctx, "treatments").filter(status__in=["implemented", "verified"]).count(),
                                                  "overdue": qs(ctx, "treatments").filter(due_on__lt=today).exclude(status__in=["implemented", "verified", "cancelled"]).count()}}
            out["top_risks"] = [card(r, "/risk/risks", residual=r.get_residual_level_display() or None, trend=r.trend, outside=r.outside_appetite, owner=_n(r.owner))
                                for r in rs.exclude(residual_score__isnull=True).order_by("-residual_score")[:10]]
        if ctx.has("risk.compliance.view"):
            fw = []
            for f in qs(ctx, "frameworks").filter(status="active"):
                reqs = f.requirements.filter(status="active").exclude(applicability="not_applicable")
                comp = dict(reqs.values_list("compliance").annotate(n=Count("id")))
                ctrl = Control.objects.filter(requirements__in=reqs, status="active").distinct()
                fw.append({"framework": f.name, "requirements": reqs.count(), "compliance": comp, "controls": ctrl.count(),
                           "effective": ctrl.filter(effectiveness="effective").count(), "open_findings": Finding.objects.filter(
                               Q(requirement__in=reqs) | Q(control__in=ctrl)).exclude(status__in=["closed", "risk_accepted"]).distinct().count(),
                           "certified": Certification.objects.filter(framework=f, status="valid", expires_on__gte=today).exists()})
            out["compliance_heatmap"] = fw
        if ctx.has("risk.control.view"):
            cs = qs(ctx, "controls").filter(status="active")
            out["controls"] = {"by_effectiveness": dict(cs.values_list("effectiveness").annotate(n=Count("id"))),
                               "tests_90d": dict(qs(ctx, "tests").filter(performed_on__gte=today - timedelta(days=90)).values_list("result").annotate(n=Count("id")))
                               if ctx.has("risk.control_test.view") else None}
        if ctx.has("risk.finding.view"):
            fs = qs(ctx, "findings")
            out["findings"] = {"open_by_severity": dict(fs.exclude(status__in=["closed", "risk_accepted"]).values_list("severity").annotate(n=Count("id"))),
                               "by_source": dict(fs.values_list("source").annotate(n=Count("id"))), "overdue": fs.exclude(status__in=["closed", "risk_accepted"]).filter(due_on__lt=today).count(),
                               "closed_90d": fs.filter(status="closed", verified_on__gte=today - timedelta(days=90)).count()}
        if ctx.has("risk.vulnerability.view") or ctx.has("risk.incident.view"):
            sec = {}
            if ctx.has("risk.vulnerability.view"):
                vs = qs(ctx, "vulnerabilities").exclude(status__in=["closed", "false_positive"])
                sec["vulnerabilities"] = dict(vs.values_list("severity").annotate(n=Count("id")))
                sec["overdue_vulnerabilities"] = vs.filter(due_on__lt=today).count()
                if ctx.has("risk.security.view"):
                    sec["heatmap"] = [{"asset": a.title, "criticality": a.criticality, "exposed": a.internet_exposed, "critical": a.c, "high": a.h,
                                       "incidents": a.i} for a in qs(ctx, "assets").annotate(
                        c=Count("vulnerabilities", filter=Q(vulnerabilities__severity="critical") & ~Q(vulnerabilities__status__in=["closed", "false_positive"])),
                        h=Count("vulnerabilities", filter=Q(vulnerabilities__severity="high") & ~Q(vulnerabilities__status__in=["closed", "false_positive"])),
                        i=Count("incidents", distinct=True)).order_by("-c", "-h")[:20]]
            if ctx.has("risk.incident.view"):
                inc = qs(ctx, "incidents")
                sec["incidents_by_month"] = [{"month": f"{m:%b %Y}", "count": inc.filter(detected_at__year=m.year, detected_at__month=m.month).count()}
                                             for m in (__import__("apps.legal.core", fromlist=["_add_months"])._add_months(today.replace(day=1), -k) for k in range(5, -1, -1))]
                sec["incidents_open"] = inc.exclude(status__in=["closed", "lessons"]).count()
            if ctx.has("risk.security.view"):
                p = core.posture(ctx.organization)["security"]
                sec["mfa_coverage_pct"], sec["mfa_basis"] = p["mfa_coverage_pct"], p["mfa_basis"]
                sec["backup_tested"], sec["backup_basis"] = p["backup_tested"], p["backup_basis"]
            out["security"] = sec
        if ctx.has("risk.third_party.view"):
            tps = qs(ctx, "third-parties").exclude(status="offboarded")
            out["third_party"] = {"by_rating": dict(tps.values_list("rating").annotate(n=Count("id"))), "critical": [t.title for t in tps.filter(rating="critical")[:10]],
                                  "concentration": [c for c in core.concentration(ctx.organization) if c["flag"]]}
        if ctx.has("risk.continuity.view"):
            svc = qs(ctx, "services").filter(status="approved")
            tested = svc.filter(plans__last_tested_on__gte=today - timedelta(days=365), plans__last_result="pass").distinct().count()
            out["continuity"] = {"critical_services": svc.count(), "with_plan": svc.filter(plans__status="approved").distinct().count(),
                                 "tested_pass_12m": tested, "failed_tests_open": RecoveryTest.objects.filter(organization=ctx.organization, result="fail").exclude(status="closed").count()}
        if ctx.has("risk.exception.view"):
            out["major_exceptions"] = [card(x, "/risk/exceptions", risk=x.risk_level, expires=x.expires_on) for x in qs(ctx, "exceptions").filter(
                status="approved", risk_level__in=["high", "critical"])[:10]]
        if ctx.has("risk.governance.view"):
            out["decisions_required"] = [card(d, "/risk/committees") for d in qs(ctx, "decisions").filter(status="proposed")[:10]]
        return Response(out)


SETTINGS_FIELDS = ("likelihood_labels", "impact_labels", "scoring", "weights", "bands", "acceptance_authority", "acceptance_max_days", "exception_max_days",
                   "independent_testing", "vuln_sla_days", "escalation_days", "concentration_pct", "retention", "test_overdue_grace_days")


class SettingsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("risk.settings.view")
        p = core.policy(ctx.organization)
        return Response({**{f: getattr(p, f) for f in SETTINGS_FIELDS}, "can_configure": ctx.has("risk.settings.configure"),
                         "metrics": [{"key": k, "label": v[0]} for k, v in core.METRICS.items()]})

    def patch(self, request):
        ctx = self.authz
        ctx.require("risk.settings.configure")
        p = core.policy(ctx.organization)
        d, old = request.data, {}
        for f in SETTINGS_FIELDS:
            if f not in d:
                continue
            v = d[f]
            if f in ("likelihood_labels", "impact_labels") and (not isinstance(v, list) or len(v) != 5 or not all(str(x).strip() for x in v)):
                raise DomainError("Give exactly five labels.", code="validation_error", details={f: ["Five labels."]})
            if f == "bands":
                try:
                    v = sorted([[int(a), str(b)] for a, b in v], key=lambda x: -x[0])
                except (TypeError, ValueError):
                    raise DomainError('Bands look like [[20, "critical"], [12, "high"], …].', code="validation_error") from None
                if any(b not in core.LEVELS for _, b in v) or v[-1][0] != 0:
                    raise DomainError("Bands use the five levels and the lowest starts at 0.", code="validation_error")
            if f == "scoring" and v not in ("multiply", "weighted", "max"):
                raise DomainError("Unknown scoring model.", code="validation_error")
            if f in ("acceptance_max_days", "exception_max_days", "concentration_pct", "test_overdue_grace_days"):
                try:
                    v = int(v)
                except (TypeError, ValueError):
                    raise DomainError("Whole numbers only.", code="validation_error", details={f: ["Number."]}) from None
                if v <= 0 or (f.endswith("_days") and v > 1095) or (f == "concentration_pct" and v > 100):
                    raise DomainError("Out of range.", code="validation_error", details={f: ["Out of range."]})
            if f == "escalation_days":
                try:
                    v = sorted({int(x) for x in (v if isinstance(v, list) else str(v).replace(",", " ").split())})
                except ValueError:
                    raise DomainError("Use whole numbers of days.", code="validation_error") from None
            old[f] = getattr(p, f)
            setattr(p, f, v)
        p.save()
        record(request, "grc.settings.updated", category="config", module="risk", old={k: str(v) for k, v in old.items()}, new={k: str(getattr(p, k)) for k in old})
        return self.get(request)


class KriReadingView(FinView):
    def post(self, request, pk):
        ctx = self.authz
        k = REGISTRY.get(ctx, REGISTRY.kind("kris"), pk)
        if k.source != "manual":
            raise DomainError("This KRI is fed from its source system.", code="invalid_state", status_code=409)
        if not (ctx.has("risk.kri.manage") or ctx.user.pk == k.owner_id):
            raise DomainError("Only the KRI owner or Risk records readings.", code="forbidden", status_code=403)
        try:
            v = Decimal(str(request.data.get("value")))
        except Exception:  # noqa: BLE001
            raise DomainError("Give a number.", code="validation_error") from None
        core.kri_reading(k, v, "manual", ctx.user)
        return Response(REGISTRY.row(ctx, REGISTRY.kind("kris"), k))


class FindingsSummaryView(FinView):
    """Traceability for one requirement: requirement → controls → evidence → tests → findings → actions → verification."""

    def get(self, request, pk):
        ctx = self.authz
        r = REGISTRY.get(ctx, REGISTRY.kind("requirements"), pk)
        core.requirement_status(r)
        ctrls = list(r.controls.all())
        return Response({"requirement": {"number": r.number, "title": r.title, "compliance": r.get_compliance_display(), "basis": r.compliance_basis},
                         "controls": [{"number": c.number, "title": c.title, "effectiveness": c.get_effectiveness_display(), "owner": _n(c.owner),
                                       "tests": [{"number": t.number, "result": t.get_result_display() or None, "status": t.get_status_display(), "on": t.performed_on,
                                                  "evidence": [e.number for e in t.evidence.all()]} for t in c.tests.order_by("-planned_on")[:5]],
                                       "evidence": [{"number": e.number, "title": e.title, "status": e.get_status_display()} for e in c.evidence.all()[:10]]}
                                      for c in ctrls],
                         "findings": [{"number": f.number, "title": f.title, "severity": f.get_severity_display(), "status": f.get_status_display(),
                                       "actions": [{"number": a.number, "title": a.title, "status": a.get_status_display(), "verified_by": _n(a.verified_by)} for a in f.actions.all()],
                                       "verified_by": _n(f.verified_by)}
                                      for f in Finding.objects.filter(Q(requirement=r) | Q(control__in=ctrls)).distinct()[:30]],
                         "exceptions": [{"number": x.number, "title": x.title, "status": x.get_status_display(), "expires": x.expires_on} for x in r.exceptions.all()]})
