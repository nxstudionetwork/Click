"""Risk, Compliance & Security rules. Every number shown is computed from records and states its basis; nothing is
declared compliant, secure or accepted without the evidence, test or human approval the rule needs."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance import ledger
from apps.workflows import engine
from apps.workflows.hooks import on_decision
from apps.workspace.notify import notify

from .models import (Control, ControlTest, CorrectiveAction, Evidence, Finding, GEvent, GrcException, GrcPolicy, Kri, KriReading, Policy, PolicyAck,
                     PolicyVersion, Requirement, Risk, RiskAcceptance, RiskAppetite, RiskAssessment, SecurityIncident, ThirdParty, Vulnerability)

SERIES = {"grc_risk": "RSK-", "grc_appetite": "RAP-", "grc_treatment": "TRT-", "grc_acceptance": "RAC-", "grc_kri": "KRI-", "grc_requirement": "REQ-",
          "grc_obligation": "COB-", "grc_policy": "POL-", "grc_control": "CTL-", "grc_test": "TST-", "grc_evidence": "EVD-", "grc_assessment": "ASM-",
          "grc_finding": "FND-", "grc_action": "ACT-", "grc_exception": "EXC-", "grc_cert": "CRT-", "grc_asset": "SEC-", "grc_data": "DAT-",
          "grc_threat": "THR-", "grc_vuln": "VUL-", "grc_alert": "ALR-", "grc_incident": "INC-", "grc_tpr": "TPR-", "grc_service": "BIA-",
          "grc_plan": "BCP-", "grc_rtest": "RTS-", "grc_crisis": "CRS-", "grc_meeting": "MTG-", "grc_decision": "DEC-", "grc_awareness": "AWR-"}
LEVELS = ["very_low", "low", "moderate", "high", "critical"]
LEVEL_ORDER = {k: i for i, k in enumerate(LEVELS)}
CRIT_ORDER = {"low": 0, "medium": 1, "high": 2, "critical": 3}
SEV_ORDER = {"informational": 0, "observation": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}
RESTRICTED = ("restricted", "highly_restricted")
DEFAULT_BANDS = [[20, "critical"], [12, "high"], [6, "moderate"], [3, "low"], [0, "very_low"]]
DEFAULT_SLA = {"critical": 7, "high": 30, "medium": 90, "low": 180, "informational": 365}
NOT_A_CERTIFICATE = "Shown from records — a posture indicator, not a certification or a guarantee of security."


def num(org, key):
    return ledger.next_number(org, key)


def policy(org) -> GrcPolicy:
    p, created = GrcPolicy.objects.get_or_create(organization=org)
    if created or not p.bands:
        p.likelihood_labels = p.likelihood_labels or ["Rare", "Unlikely", "Possible", "Likely", "Almost certain"]
        p.impact_labels = p.impact_labels or ["Insignificant", "Minor", "Moderate", "Major", "Severe"]
        p.bands = p.bands or DEFAULT_BANDS
        p.acceptance_authority = p.acceptance_authority or {"high": "executive", "critical": "executive"}
        p.vuln_sla_days = p.vuln_sla_days or DEFAULT_SLA
        p.escalation_days = p.escalation_days or [1, 7, 14]
        p.save()
    return p


def decider(req):
    """Who gave the final decision on an approval request (the last decided step)."""
    st = req.steps.exclude(decided_by__isnull=True).order_by("-sequence").select_related("decided_by").first()
    return st.decided_by if st else None


def ev(obj, kind, summary="", actor=None, from_="", to="", **data):
    GEvent.objects.create(organization_id=obj.organization_id, record_type=type(obj).__name__.lower(), record_id=str(obj.pk), kind=kind, from_status=from_ or "",
                          to_status=to or "", reason=summary[:500], actor=actor if getattr(actor, "pk", None) else None, data=data)


# ---------------------------------------------------------------------------------------------------------------------
# Scoring — the model is configuration, not code
# ---------------------------------------------------------------------------------------------------------------------
def score(pol: GrcPolicy, likelihood, impact) -> int | None:
    if not likelihood or not impact:
        return None
    l_, i_ = int(likelihood), int(impact)
    if not (1 <= l_ <= 5 and 1 <= i_ <= 5):
        raise DomainError("Likelihood and impact are 1 to 5.", code="validation_error")
    if pol.scoring == "weighted":
        w = {"likelihood": 0.5, "impact": 0.5, **(pol.weights or {})}
        return round((l_ * float(w["likelihood"]) + i_ * float(w["impact"])) * 5)  # 5–25 scale, comparable with multiply
    if pol.scoring == "max":
        return max(l_, i_) ** 2
    return l_ * i_


def level(pol: GrcPolicy, s) -> str:
    if s is None:
        return ""
    for floor, lvl in pol.bands or DEFAULT_BANDS:
        if s >= floor:
            return lvl
    return "very_low"


def rate(r: Risk):
    pol = policy(r.organization)
    for k in ("inherent", "residual", "target"):
        s = score(pol, getattr(r, f"{k}_likelihood"), getattr(r, f"{k}_impact"))
        setattr(r, f"{k}_score", s)
        setattr(r, f"{k}_level", level(pol, s))
    if r.inherent_score is not None and r.residual_score is not None and r.residual_score > r.inherent_score:
        raise DomainError("Residual risk (after controls) can't be higher than inherent risk (before controls).", code="validation_error",
                          details={"residual_likelihood": ["Above inherent."]})


def appetite_for(r: Risk) -> RiskAppetite | None:
    base = RiskAppetite.objects.filter(organization_id=r.organization_id, status="approved")
    for q in (Q(category_id=r.category_id, org_unit_id=r.org_unit_id), Q(category_id=r.category_id, org_unit__isnull=True),
              Q(category__isnull=True, org_unit_id=r.org_unit_id), Q(category__isnull=True, org_unit__isnull=True)):
        a = base.filter(q).first()
        if a:
            return a
    return None


def check_appetite(r: Risk, request=None):
    """Outside appetite → alert the owner, notify management, escalate to the executive at the escalation score."""
    a = appetite_for(r)
    was = r.outside_appetite
    r.outside_appetite = bool(a and r.residual_score is not None and r.residual_score > a.threshold_score)
    Risk.objects.filter(pk=r.pk).update(outside_appetite=r.outside_appetite)
    if r.outside_appetite and not was:
        ev(r, "appetite", f"Residual {r.residual_score} above appetite {a.threshold_score} ({a.title})")
        targets = {r.owner} | ({a.owner} if a.owner_id else set())
        if r.residual_score >= a.escalation_score:
            from apps.access.models import RoleAssignment

            targets |= {ra.user for ra in RoleAssignment.objects.filter(role__organization_id=r.organization_id, role__key="executive").select_related("user")[:5]}
        for u in targets - {None}:
            notify(u, "grc.appetite", f"{r.number} is outside risk appetite", body=f"{r.title} — residual {r.residual_score} vs tolerance {a.threshold_score}",
                   link=f"/risk/risks?open={r.pk}", module="risk", priority="high", dedupe_key=f"grc-app-{r.pk}-{r.residual_score}")
    return a


def assess(request, ctx, r: Risk, d: dict) -> RiskAssessment:
    """Record an assessment; the risk's current ratings follow it and the trend compares with the previous one."""
    if r.status == "closed":
        raise DomainError("Reopen the risk before reassessing.", code="invalid_state", status_code=409)
    pol = policy(r.organization)
    try:
        il, ii, rl, ri = (int(d.get(k) or 0) for k in ("inherent_likelihood", "inherent_impact", "residual_likelihood", "residual_impact"))
    except (TypeError, ValueError):
        raise DomainError("Likelihood and impact are 1 to 5.", code="validation_error") from None
    if not all(1 <= x <= 5 for x in (il, ii, rl, ri)):
        raise DomainError("Give inherent and residual likelihood and impact (1–5).", code="validation_error")
    ins, res = score(pol, il, ii), score(pol, rl, ri)
    if res > ins:
        raise DomainError("Residual risk can't be higher than inherent risk.", code="validation_error")
    prev = r.assessments.first()
    a = RiskAssessment.objects.create(organization=r.organization, risk=r, assessed_by=request.user, assessed_on=d.get("assessed_on") or timezone.localdate(),
                                      reason=d.get("reason") or ("initial" if prev is None else "periodic"), inherent_likelihood=il, inherent_impact=ii,
                                      residual_likelihood=rl, residual_impact=ri, inherent_score=ins, residual_score=res, residual_level=level(pol, res),
                                      control_effectiveness=str(d.get("control_effectiveness") or control_effectiveness(r))[:20],
                                      velocity=str(d.get("velocity") or "")[:10], notes=str(d.get("notes") or "")[:4000])
    r.inherent_likelihood, r.inherent_impact, r.residual_likelihood, r.residual_impact = il, ii, rl, ri
    rate(r)
    # a trend needs two comparable assessments; never inferred from one data point
    r.trend = "unknown" if prev is None else "increasing" if res > prev.residual_score else "decreasing" if res < prev.residual_score else "stable"
    old = r.status
    if r.status == "identified":
        r.status = "assessed"
    r.next_review_on = timezone.localdate() + timedelta(days={"critical": 30, "high": 60, "moderate": 90}.get(r.residual_level, 180))
    r.save()
    if old != r.status:
        ev(r, "status", "Assessed", request.user, old, r.status)
    ev(r, "assessment", f"Inherent {ins} → residual {res} ({r.residual_level}); trend {r.trend}", request.user)
    check_appetite(r, request)
    record(request, "grc.risk.assessed", category="data", module="risk", resource=r, new={"inherent": ins, "residual": res, "trend": r.trend})
    return a


def control_effectiveness(r: Risk) -> str:
    eff = list(r.controls.filter(status="active").values_list("effectiveness", flat=True))
    if not eff:
        return "no_controls"
    if all(e == "effective" for e in eff):
        return "effective"
    if any(e == "ineffective" for e in eff):
        return "ineffective"
    if any(e == "not_tested" for e in eff):
        return "not_tested"
    return "partially_effective"


# ---------------------------------------------------------------------------------------------------------------------
# Risk acceptance — never permanent, authority by residual level and route, owner can't approve their own
# ---------------------------------------------------------------------------------------------------------------------
def request_acceptance(request, ctx, r: Risk, d: dict) -> RiskAcceptance:
    if r.residual_score is None:
        raise DomainError("Assess the risk before accepting it.", code="not_assessed", status_code=409)
    if r.status in ("closed", "accepted"):
        raise DomainError("This risk is already closed or accepted.", code="invalid_state", status_code=409)
    pol = policy(r.organization)
    reason, just = str(d.get("reason") or "").strip(), str(d.get("justification") or "").strip()
    exp = d.get("expires_on")
    if not (reason and just and exp):
        raise DomainError("Give the reason, the business justification and an expiry / review date.", code="validation_error",
                          details={k: ["Required."] for k, v in (("reason", reason), ("justification", just), ("expires_on", exp)) if not v})
    from datetime import date

    exp = date.fromisoformat(str(exp)[:10])
    today = timezone.localdate()
    if exp <= today or (exp - today).days > pol.acceptance_max_days:
        raise DomainError(f"Expiry must be within {pol.acceptance_max_days} days — acceptance is never permanent.", code="validation_error",
                          details={"expires_on": ["Out of range."]})
    if LEVEL_ORDER.get(r.residual_level, 0) >= LEVEL_ORDER["high"] and not str(d.get("compensating_controls") or "").strip():
        raise DomainError("High and critical risks need compensating controls described before acceptance.", code="validation_error")
    route = "security" if r.category.security else "business"
    authority = (pol.acceptance_authority or {}).get(r.residual_level, "")
    key = f"grc.acceptance_{route}" + ("_exec" if authority == "executive" else "")
    with transaction.atomic():
        a = RiskAcceptance.objects.create(organization=r.organization, number=num(r.organization, "grc_acceptance"), risk=r, route=route,
                                          residual_level=r.residual_level, reason=reason, justification=just,
                                          compensating_controls=str(d.get("compensating_controls") or ""), starts_on=today, expires_on=exp,
                                          requested_by=request.user, status="pending")
        exclude = [str(x) for x in {r.owner_id, request.user.pk} - {None}]
        req = engine.submit(request, key, title=f"Accept {r.number}: {r.title} ({r.get_residual_level_display()})", description=just[:300],
                            org_unit=r.org_unit, resource_type="grc.acceptance", resource_id=str(a.pk),
                            metadata={"risk": r.number, "level": r.residual_level, "route": route, "sod_exclude": exclude})
        a.approval = req
        a.save(update_fields=["approval", "updated_at"])
    ev(r, "acceptance", f"Acceptance {a.number} requested until {exp}", request.user)
    record(request, "grc.risk.acceptance_requested", category="approval", module="risk", resource=r, new={"until": str(exp), "level": r.residual_level})
    return a


def _acceptance_decided(req, outcome):
    if outcome in ("changes_requested", "resubmitted"):  # still pending — only a final decision changes the risk
        return
    a = RiskAcceptance.objects.filter(pk=req.resource_id, approval_id=req.pk).select_related("risk").first()
    if a is None:
        return
    r = a.risk
    if outcome == "approved":
        a.status, a.approved_by = "approved", decider(req)
        a.save()
        old = r.status
        r.status, r.treatment = "accepted", "accept"
        r.next_review_on = a.expires_on
        r.save(update_fields=["status", "treatment", "next_review_on", "updated_at"])
        ev(r, "status", f"Accepted until {a.expires_on} ({a.number})", None, old, "accepted")
    else:
        a.status = "rejected"
        a.save(update_fields=["status", "updated_at"])
        ev(r, "acceptance", f"Acceptance {a.number} {outcome}")
    if r.owner_id:
        notify(r.owner, "grc.acceptance", f"Risk acceptance {outcome.replace('_', ' ')}: {r.number}", body=r.title, link=f"/risk/risks?open={r.pk}", module="risk")


for _k in ("grc.acceptance_business", "grc.acceptance_business_exec", "grc.acceptance_security", "grc.acceptance_security_exec"):
    on_decision(_k)(_acceptance_decided)


# ---------------------------------------------------------------------------------------------------------------------
# Compliance — evidence-based; uploading a file or ticking a box never makes something compliant
# ---------------------------------------------------------------------------------------------------------------------
def requirement_status(req: Requirement, save=True) -> str:
    today = timezone.localdate()
    if req.applicability == "not_applicable":
        status, basis = "not_applicable", {"why": "Assessed as not applicable", "by": str(req.applicability_by_id or "")}
    elif req.applicability == "under_review":
        status, basis = "pending_assessment", {"why": "Applicability not yet reviewed by a person"}
    else:
        ctrls = list(req.controls.filter(status="active"))
        open_f = req.findings.exclude(status__in=["closed", "risk_accepted"])
        open_f_ctrl = Finding.objects.filter(control__in=ctrls).exclude(status__in=["closed", "risk_accepted"])
        findings = (open_f | open_f_ctrl).distinct()
        exc = req.exceptions.filter(status="approved", expires_on__gte=today).count()
        ev_ok = Evidence.objects.filter(Q(requirement=req) | Q(control__in=ctrls), status="accepted").filter(
            Q(valid_until__isnull=True) | Q(valid_until__gte=today)).count()
        eff = [c.effectiveness for c in ctrls]
        basis = {"controls": len(ctrls), "effective": eff.count("effective"), "partial": eff.count("partially_effective"),
                 "ineffective": eff.count("ineffective"), "not_tested": eff.count("not_tested"), "open_findings": findings.count(),
                 "accepted_evidence": ev_ok, "active_exceptions": exc}
        if not ctrls:
            status, basis["why"] = "non_compliant", "No control addresses this requirement"
        elif findings.filter(severity__in=["high", "critical"]).exists() or "ineffective" in eff:
            in_rem = CorrectiveAction.objects.filter(finding__in=findings, status__in=["planned", "in_progress", "implemented"]).exists()
            status, basis["why"] = ("under_remediation" if in_rem else "non_compliant"), "Ineffective control or significant open finding"
        elif "not_tested" in eff and not any(e in ("effective", "partially_effective") for e in eff):
            status, basis["why"] = "pending_assessment", "Controls exist but have not been tested"
        elif all(e == "effective" for e in eff) and ev_ok and not findings.exists() and not exc:
            status, basis["why"] = "compliant", "All mapped controls tested effective with accepted evidence"
        else:
            status, basis["why"] = "partially_compliant", "Some controls untested / partially effective, findings or exceptions open"
    if save and (status != req.compliance or basis != req.compliance_basis):
        Requirement.objects.filter(pk=req.pk).update(compliance=status, compliance_basis=basis)
        req.compliance, req.compliance_basis = status, basis
    return status


def refresh_control(c: Control):
    """A control's effectiveness is the result of its latest reviewed test — never set by hand."""
    t = c.tests.filter(status="reviewed").exclude(result="").order_by("-performed_on", "-created_at").first()
    eff = {"pass": "effective", "partial": "partially_effective", "fail": "ineffective", "na": "not_applicable"}.get(t.result if t else "", "not_tested")
    nxt = None
    if t and t.performed_on:
        step = {"daily": 30, "weekly": 30, "monthly": 30, "quarterly": 91, "semiannual": 182, "annual": 365, "continuous": 91, "realtime": 91, "event": 182}
        nxt = t.performed_on + timedelta(days=step.get(c.frequency, 91))
    Control.objects.filter(pk=c.pk).update(effectiveness=eff, last_tested_on=t.performed_on if t else None, next_test_on=nxt or c.next_test_on)
    c.effectiveness = eff
    for req in c.requirements.all():
        requirement_status(req)
    return eff


def test_guard(ctx, request, t: ControlTest, to, data):
    pol = policy(t.organization)
    c = t.control
    if to in ("evidence", "performed") and pol.independent_testing and c.key_control and ctx.user.pk == c.owner_id:
        raise DomainError("Independent testing is required — the control owner can't test their own key control.", code="sod", status_code=403)
    if to == "performed":
        if not t.result:
            raise DomainError("Record the result (effective / partially / ineffective).", code="validation_error", details={"result": ["Required."]})
        if t.result in ("pass", "partial") and not t.evidence.exists():
            raise DomainError("Attach the evidence the test relied on.", code="evidence_required", status_code=409)
        if t.result in ("fail", "partial") and not t.exceptions.strip():
            raise DomainError("Describe the exceptions found.", code="validation_error", details={"exceptions": ["Required."]})
        t.tester = t.tester or ctx.user
        t.performed_on = t.performed_on or timezone.localdate()
    if to == "reviewed":
        if ctx.user.pk in (t.tester_id, c.owner_id):
            raise DomainError("Someone other than the tester and the control owner reviews the test.", code="sod", status_code=403)
        t.reviewed_by = ctx.user


def test_after(ctx, request, t: ControlTest, from_, to, data):
    if to != "reviewed":
        return
    c = t.control
    refresh_control(c)
    ev(c, "test", f"{t.number}: {t.get_result_display()}", request.user)
    if t.result in ("fail", "partial") and not t.finding_id:
        req = c.requirements.first()
        f = Finding.objects.create(organization=t.organization, number=num(t.organization, "grc_finding"), title=f"Control {c.number} {t.get_result_display().lower()}",
                                   description=t.exceptions or t.notes, source="control_test", severity="high" if t.result == "fail" else "medium",
                                   domain=c.domain if c.domain in ("risk", "compliance", "security") else "compliance", control=c, requirement=req,
                                   owner=c.owner, org_unit=c.org_unit, due_on=timezone.localdate() + timedelta(days=30 if t.result == "fail" else 60))
        ControlTest.objects.filter(pk=t.pk).update(finding=f)
        ev(f, "created", f"From control test {t.number}", request.user)
        if c.owner_id:
            notify(c.owner, "grc.control_failed", f"Control {c.number} {t.get_result_display().lower()}", body=f"Finding {f.number} raised",
                   link=f"/risk/findings?open={f.pk}", module="risk", priority="high")
        for r in c.risks.exclude(status="closed"):  # a control failure is a reassessment trigger
            ev(r, "trigger", f"Control {c.number} failed — reassess", None)
            if r.owner_id:
                notify(r.owner, "grc.reassess", f"Reassess {r.number}: control {c.number} failed", link=f"/risk/risks?open={r.pk}", module="risk",
                       dedupe_key=f"grc-reassess-{r.pk}-{t.pk}")


def evidence_guard(ctx, request, e: Evidence, to, data):
    if to in ("accepted", "rejected"):
        if ctx.user.pk == e.collected_by_id:
            raise DomainError("Evidence is reviewed by someone other than the person who collected it.", code="sod", status_code=403)
        if to == "rejected" and not str(data.get("reason") or "").strip():
            raise DomainError("Say why the evidence is rejected.", code="validation_error")
        e.reviewed_by = ctx.user


def evidence_after(ctx, request, e: Evidence, from_, to, data):
    for req in {x for x in [e.requirement, *(e.control.requirements.all() if e.control_id else [])] if x}:
        requirement_status(req)


# ---------------------------------------------------------------------------------------------------------------------
# Findings and corrective actions — closed only after independent verification
# ---------------------------------------------------------------------------------------------------------------------
def finding_guard(ctx, request, f: Finding, to, data):
    if to == "action_planned" and not f.actions.exclude(status="cancelled").exists():
        raise DomainError("Add a corrective action (owner, plan, due date) first.", code="no_action", status_code=409)
    if to in ("action_planned", "remediating") and SEV_ORDER.get(f.severity, 0) >= 2 and not f.root_cause.strip():
        raise DomainError("Record the root cause for medium and above findings.", code="validation_error", details={"root_cause": ["Required."]})
    if to == "verification" and f.actions.exclude(status__in=["implemented", "verified", "cancelled"]).exists():
        raise DomainError("All corrective actions must be implemented first.", code="actions_open", status_code=409)
    if to == "closed":
        if ctx.user.pk == f.owner_id or f.actions.filter(owner_id=ctx.user.pk).exists():
            raise DomainError("Closure is verified by someone independent of the finding and action owners.", code="sod", status_code=403)
        if f.actions.exclude(status__in=["verified", "cancelled"]).exists():
            raise DomainError("Every corrective action must be verified before the finding closes.", code="actions_unverified", status_code=409)
        if SEV_ORDER.get(f.severity, 0) >= 2 and not (f.evidence.filter(status="accepted").exists()
                                                       or Evidence.objects.filter(action__finding=f, status="accepted").exists()):
            raise DomainError("Closing a medium+ finding needs accepted evidence of the fix.", code="evidence_required", status_code=409)
        f.verified_by, f.verified_on = ctx.user, timezone.localdate()
    if to == "risk_accepted":
        cover = Q(pk__in=[])
        if f.control_id:
            cover |= Q(control_id=f.control_id)
        if f.requirement_id:
            cover |= Q(requirement_id=f.requirement_id)
        if not GrcException.objects.filter(cover, status="approved", expires_on__gte=timezone.localdate()).exists():
            raise DomainError("Risk-accepting a finding needs an approved, unexpired exception for its control / requirement.", code="no_exception", status_code=409)


def finding_after(ctx, request, f: Finding, from_, to, data):
    for req in {x for x in (f.requirement, *(f.control.requirements.all() if f.control_id else [])) if x}:
        requirement_status(req)
    if to == "closed" and f.control_id and f.source == "control_test":
        ev(f.control, "retest", f"Finding {f.number} closed — retest the control to restore effectiveness", request.user)


def action_guard(ctx, request, a: CorrectiveAction, to, data):
    if to == "implemented":
        if not (a.evidence.exists() or a.remediation_ref.strip()):
            raise DomainError("Attach evidence or the remediation reference (ticket / change).", code="evidence_required", status_code=409)
        a.implemented_on = timezone.localdate()
    if to in ("verified", "rejected"):
        if ctx.user.pk in (a.owner_id, a.finding.owner_id):
            raise DomainError("Someone other than the action and finding owners verifies.", code="sod", status_code=403)
        a.verified_by = ctx.user
        a.verification_note = str(data.get("reason") or a.verification_note)[:2000]


def action_after(ctx, request, a: CorrectiveAction, from_, to, data):
    f = a.finding
    if to == "in_progress" and f.status in ("open", "action_planned", "reopened"):
        Finding.objects.filter(pk=f.pk).update(status="remediating")
    if to == "rejected" and a.owner_id:
        notify(a.owner, "grc.action", f"Verification failed: {a.number}", body=data.get("reason") or a.title, link=f"/risk/actions?open={a.pk}", module="risk",
               priority="high")


# ---------------------------------------------------------------------------------------------------------------------
# Exceptions — temporary, approved by someone else, expire unless explicitly renewed
# ---------------------------------------------------------------------------------------------------------------------
def submit_exception(request, ctx, x: GrcException):
    pol = policy(x.organization)
    if x.status != "draft":
        raise DomainError("Only a draft exception can be submitted.", code="invalid_state", status_code=409)
    if (x.expires_on - x.starts_on).days > pol.exception_max_days or x.expires_on <= x.starts_on:
        raise DomainError(f"An exception lasts at most {pol.exception_max_days} days.", code="validation_error", details={"expires_on": ["Too long."]})
    key = {"security": "grc.exception_security", "bcp": "grc.exception_bcp"}.get(x.kind, "grc.exception")
    exclude = [str(u) for u in {x.owner_id, x.requested_by_id, request.user.pk} - {None}]
    req = engine.submit(request, key, title=f"{x.get_kind_display()}: {x.title}", description=x.justification[:300], resource_type="grc.exception",
                        resource_id=str(x.pk), metadata={"risk": x.risk_level, "sod_exclude": exclude})
    x.approval, x.status = req, "pending"
    x.save(update_fields=["approval", "status", "updated_at"])
    ev(x, "status", "Submitted for approval", request.user, "draft", "pending")


@on_decision("grc.exception")
@on_decision("grc.exception_security")
@on_decision("grc.exception_bcp")
def _exception_decided(req, outcome):
    if outcome in ("changes_requested", "resubmitted"):
        return
    x = GrcException.objects.filter(pk=req.resource_id, approval_id=req.pk).first()
    if x is None:
        return
    old = x.status
    x.status = {"approved": "approved", "cancelled": "draft"}.get(outcome, "rejected")
    x.approved_by = decider(req) if x.status == "approved" else None
    x.save(update_fields=["status", "approved_by", "updated_at"])
    if x.status == "approved" and x.renewal_of_id:
        GrcException.objects.filter(pk=x.renewal_of_id, status="approved").update(status="closed")
    if x.status == "approved" and x.vulnerability_id:
        Vulnerability.objects.filter(pk=x.vulnerability_id).exclude(status="closed").update(status="exception")
    ev(x, "status", f"Exception {outcome}", None, old, x.status)
    for r in {x.requirement, *(x.control.requirements.all() if x.control_id else [])} - {None}:
        requirement_status(r)


# ---------------------------------------------------------------------------------------------------------------------
# Policies — versions are never overwritten; publishing needs approval; acknowledgments per version
# ---------------------------------------------------------------------------------------------------------------------
def sha(text: str) -> str:
    import hashlib

    return hashlib.sha256((text or "").encode()).hexdigest()


def policy_version(request, ctx, p: Policy, d: dict) -> PolicyVersion:
    if p.status not in ("draft", "review", "revision", "published"):
        raise DomainError("This policy can't take a new version now.", code="invalid_state", status_code=409)
    body = str(d.get("body") or "").strip()
    if not body:
        raise DomainError("Write the policy text.", code="validation_error", details={"body": ["Required."]})
    open_draft = p.versions.filter(status="draft").first()
    if open_draft:  # the unapproved draft is edited; approved versions never are
        open_draft.body, open_draft.sha256, open_draft.summary = body, sha(body), str(d.get("summary") or "")[:300]
        open_draft.save()
        v = open_draft
    else:
        n = (p.versions.order_by("-version").values_list("version", flat=True).first() or 0) + 1
        v = PolicyVersion.objects.create(policy=p, version=n, body=body, sha256=sha(body), summary=str(d.get("summary") or "")[:300], author=request.user)
    if p.status == "published":
        p.status = "revision"
        p.save(update_fields=["status", "updated_at"])
    ev(p, "version", f"v{v.version} drafted", request.user)
    return v


def submit_policy(request, ctx, p: Policy):
    if p.status not in ("draft", "review", "revision"):
        raise DomainError("Only a draft or revised policy is submitted.", code="invalid_state", status_code=409)
    draft = p.versions.filter(status="draft").first()
    if draft is None:
        raise DomainError("Write the new version first.", code="no_version", status_code=409)
    if not p.owner_id or not p.review_on:
        raise DomainError("Set the policy owner and the next review date.", code="validation_error")
    req = engine.submit(request, "grc.policy", title=f"Approve {p.number} v{draft.version}: {p.title}", description=draft.summary or p.title,
                        resource_type="grc.policy", resource_id=str(p.pk), metadata={"version": draft.version, "sod_exclude": [str(draft.author_id or "")]})
    old, p.status, p.approval = p.status, "pending_approval", req
    p.save(update_fields=["status", "approval", "updated_at"])
    ev(p, "status", f"v{draft.version} sent for approval", request.user, old, "pending_approval")


@on_decision("grc.policy")
def _policy_decided(req, outcome):
    if outcome == "resubmitted":
        return
    p = Policy.objects.filter(pk=req.resource_id, approval_id=req.pk).first()
    if p is None:
        return
    draft = p.versions.filter(status="draft").first()
    if outcome != "approved" or draft is None:
        p.status = "review"
        p.save(update_fields=["status", "updated_at"])
        ev(p, "status", f"Approval {outcome}", None, "pending_approval", "review")
        return
    today = timezone.localdate()
    with transaction.atomic():
        p.versions.filter(status="approved").update(status="superseded", retired_on=today)
        draft.status, draft.effective_on = "approved", draft.effective_on or today
        draft.approved_by = decider(req)
        draft.save()
        p.current_version, p.status = draft, "published"
        p.save(update_fields=["current_version", "status", "updated_at"])
    ev(p, "status", f"v{draft.version} published", None, "pending_approval", "published")
    if p.requires_ack and p.audience != "none":
        for u in ack_audience(p)[:2000]:
            PolicyAck.objects.get_or_create(organization=p.organization, version=draft, user=u)
            notify(u, "grc.policy_ack", f"Please read and acknowledge: {p.title}", link=f"/risk/my-policies", module="risk", dedupe_key=f"grc-ack-{draft.pk}-{u.pk}")


def ack_audience(p: Policy):
    from apps.access.models import OSAccount
    from apps.users.models import User

    accts = OSAccount.objects.filter(organization=p.organization, kind="employee", user__is_active=True)
    if p.audience == "department" and p.audience_units.exists():
        from apps.people.models import Employee

        uids = Employee.objects.filter(org_unit__in=p.audience_units.all()).values_list("user_id", flat=True)
        accts = accts.filter(user_id__in=uids)
    return list(User.objects.filter(pk__in=accts.values("user_id")))


# ---------------------------------------------------------------------------------------------------------------------
# Security
# ---------------------------------------------------------------------------------------------------------------------
def vuln_defaults(org, severity, discovered_on):
    days = (policy(org).vuln_sla_days or DEFAULT_SLA).get(severity, 90)
    return discovered_on + timedelta(days=int(days))


def vuln_guard(ctx, request, v: Vulnerability, to, data):
    if to == "assigned" and not v.owner_id:
        raise DomainError("Assign a technology owner first.", code="validation_error", details={"owner_id": ["Required."]})
    if to == "verification":
        if not (v.remediation_ref.strip() or v.remediation.strip()):
            raise DomainError("Record what was done (change / ticket reference).", code="validation_error")
        v.fixed_by = v.fixed_by or ctx.user
    if to == "closed":
        if v.status != "verification":
            raise DomainError("A vulnerability is verified before it closes.", code="invalid_state", status_code=409)
        if ctx.user.pk in (v.fixed_by_id, v.owner_id):
            raise DomainError("Someone other than the remediator verifies the fix.", code="sod", status_code=403)
        if v.severity in ("high", "critical") and not ctx.has("risk.vulnerability.approve"):
            raise DomainError("Closing a high or critical vulnerability needs security sign-off.", code="forbidden", status_code=403)
        v.verified_by, v.closed_on = ctx.user, timezone.localdate()
    if to == "false_positive" and not ctx.has("risk.vulnerability.approve"):
        raise DomainError("Only Security can mark a false positive.", code="forbidden", status_code=403)
    if to == "exception":
        raise DomainError("Raise a security exception — it moves here once approved.", code="use_exception", status_code=409)


INCIDENT_FLOW = {"detected": ["triage"], "triage": ["classified", "closed"], "classified": ["contained", "investigating"], "contained": ["investigating", "eradicated"],
                 "investigating": ["contained", "eradicated"], "eradicated": ["recovering"], "recovering": ["verifying"], "verifying": ["closed", "recovering"],
                 "closed": ["lessons"]}


def incident_guard(ctx, request, i: SecurityIncident, to, data):
    if to == "classified" and not (i.severity and i.incident_type):
        raise DomainError("Set the type and severity.", code="validation_error")
    if to in ("contained", "investigating") and not i.commander_id:
        raise DomainError("Name the incident commander.", code="validation_error", details={"commander_id": ["Required."]})
    if to == "contained":
        i.contained_at = i.contained_at or timezone.now()
    if to == "closed":
        if i.status == "triage" and not str(data.get("reason") or "").strip():
            raise DomainError("Say why it is closed at triage (e.g. not a security incident).", code="validation_error")
        if i.status != "triage":
            if not i.root_cause.strip() or not i.recovery.strip():
                raise DomainError("Record the root cause and the recovery before closing.", code="validation_error")
            if i.personal_data_possible and not (i.privacy_assessment or {}).get("outcome"):
                raise DomainError("Possible personal data: the privacy assessment must be recorded by a person first.", code="privacy_review", status_code=409)
            if i.legal_impact and not (i.legal_review or {}).get("outcome"):
                raise DomainError("Potential legal impact: Legal's review must be recorded first.", code="legal_review", status_code=409)
            if i.severity in ("high", "critical") and not ctx.has("risk.incident.approve"):
                raise DomainError("Closing a high or critical incident needs the security lead.", code="forbidden", status_code=403)
        i.closed_at = timezone.now()
    if to == "lessons" and not i.lessons.strip():
        raise DomainError("Write the lessons learned.", code="validation_error", details={"lessons": ["Required."]})


def incident_after(ctx, request, i: SecurityIncident, from_, to, data):
    record(request, f"grc.incident.{to}", category="security", module="risk", resource=i, old={"status": from_}, new={"status": to})


def incident_saved(ctx, request, i: SecurityIncident, data, changed=None):
    """Severity changes are audited; critical incidents escalate to the configured people (not everyone)."""
    if changed is not None and "severity" in (changed or {}):
        record(request, "grc.incident.severity", category="security", module="risk", resource=i, new={"severity": i.severity})
        ev(i, "severity", f"Severity → {i.severity}", request.user)
    if i.severity == "critical" and not i.escalated:
        from apps.access.models import RoleAssignment

        people = {ra.user for ra in RoleAssignment.objects.filter(role__organization_id=i.organization_id, role__key__in=["security-lead", "risk-head"]).select_related("user")}
        for u in people | ({i.commander} if i.commander_id else set()):
            notify(u, "grc.incident", f"Critical security incident {i.number}", body=i.title, link=f"/risk/incidents?open={i.pk}", module="risk", priority="high",
                   dedupe_key=f"grc-inc-{i.pk}")
        SecurityIncident.objects.filter(pk=i.pk).update(escalated=True)


def open_legal_matter(request, ctx, i: SecurityIncident):
    """Security → Legal review: opens a linked Legal matter (separate source record) when Legal decides one is needed."""
    ctx.require("legal.matter.create")
    if i.legal_matter_id:
        raise DomainError("A legal matter is already linked.", code="duplicate", status_code=409)
    from apps.legal import core as lcore
    from apps.legal.models import Matter

    m = Matter.objects.create(organization=i.organization, number=lcore.num(i.organization, "legal_matter"), kind="data_privacy" if i.personal_data_possible else "regulatory",
                              title=f"Security incident {i.number}: {i.title}"[:200], description=f"Opened from security incident {i.number} for legal / notification assessment.",
                              risk="high" if i.severity in ("high", "critical") else "medium", classification="privileged", owner=request.user, status="intake")
    m.team.add(request.user)
    i.legal_matter, i.legal_impact = m, True
    i.save(update_fields=["legal_matter", "legal_impact", "updated_at"])
    ev(i, "legal", f"Legal matter {m.number} opened", request.user)
    return m


# ---------------------------------------------------------------------------------------------------------------------
# Third-party rating — category-specific criteria, assessment answers and the Partners & Suppliers risk assessment
# ---------------------------------------------------------------------------------------------------------------------
PROFILE_CRITERIA = {
    "driver": ["identity_verified", "licence_valid", "vehicle_inspected", "insurance", "safety_training", "data_access_limited"],
    "restaurant": ["food_safety_licence", "hygiene_inspection", "insurance", "contract_compliance", "data_access_limited"],
    "hotel": ["trade_licence", "fire_safety", "insurance", "customer_protection"],
    "pharmacy": ["drug_licence", "pharmacist_registered", "prescription_controls", "cold_chain", "data_protection"],
    "payment": ["pci_dss", "encryption", "incident_response", "availability_sla", "regulatory_licence", "business_continuity"],
    "cloud": ["iso27001_or_soc2", "encryption", "backup", "availability_sla", "data_location", "incident_response", "subprocessors"],
    "saas": ["iso27001_or_soc2", "access_management", "encryption", "backup", "incident_response", "data_location"],
    "logistics": ["insurance", "safety", "tracking", "business_continuity", "data_access_limited"],
}
DEFAULT_CRITERIA = ["information_security", "privacy", "access_management", "encryption", "backup", "incident_response", "business_continuity",
                    "subprocessors", "certifications", "vulnerability_management"]


def criteria(profile):
    return PROFILE_CRITERIA.get(profile, DEFAULT_CRITERIA)


def rate_third_party(t: ThirdParty, save=True) -> dict:
    """Inherent (what they touch) + control gaps from the latest completed assessment + open findings + the Partners &
    Suppliers counterparty assessment. Explainable; a rating, not an accusation, and never an automatic exit."""
    points, why = 0, []
    inh = CRIT_ORDER.get(t.criticality, 1)
    points += inh * 10
    why.append(f"Criticality {t.criticality} (+{inh * 10})")
    if t.data_access in RESTRICTED or t.personal_data:
        points += 15
        why.append("Accesses restricted or personal data (+15)")
    if t.system_access:
        points += 10
        why.append("Has access to Click systems (+10)")
    a = t.assessments.filter(status="completed").order_by("-ends_on", "-created_at").first()
    if a is None:
        points += 15
        why.append("No completed assessment (+15)")
    else:
        crit = criteria(t.profile)
        ans = a.questionnaire or {}
        gaps = [k for k in crit if ans.get(k) not in ("yes", True)]
        if gaps:
            points += min(30, len(gaps) * 5)
            why.append(f"Control gaps: {', '.join(gaps[:6])} (+{min(30, len(gaps) * 5)})")
    open_f = t.findings.exclude(status__in=["closed", "risk_accepted"])
    if open_f.exists():
        worst = max(SEV_ORDER.get(s, 0) for s in open_f.values_list("severity", flat=True))
        points += worst * 5
        why.append(f"{open_f.count()} open finding(s) (+{worst * 5})")
    terms = t.contract_terms or {}
    missing = [k for k in ("security_clauses", "audit_rights", "sla") if terms.get(k) is False]
    if t.personal_data and not t.dpa_id:
        missing.append("data processing agreement")
    if missing:
        points += 5 * len(missing)
        why.append(f"Contract gaps: {', '.join(missing)} (+{5 * len(missing)})")
    if t.relationship_id:
        ra = t.relationship.risk_assessments.order_by("-created_at").first()
        if ra and ra.level in ("high", "critical"):
            points += 10
            why.append(f"Partners & Suppliers risk assessment: {ra.level} (+10)")
    rating = "critical" if points >= 70 else "high" if points >= 50 else "medium" if points >= 30 else "low"
    out = {"points": points, "factors": why, "assessment": a.number if a else None}
    if save:
        rec = "none" if rating == "low" else "remediate" if rating == "medium" else (t.recommendation or "remediate")
        ThirdParty.objects.filter(pk=t.pk).update(rating=rating, rating_basis=out, recommendation=rec)
        t.rating, t.rating_basis, t.recommendation = rating, out, rec
    return out


def concentration(org) -> list[dict]:
    """Dependence on one provider per service type, from declared shares — flagged above the configured threshold."""
    pct = policy(org).concentration_pct
    out = []
    for st in ThirdParty.objects.filter(organization=org).exclude(status="offboarded").exclude(service_type="").values_list("service_type", flat=True).distinct():
        rows = ThirdParty.objects.filter(organization=org, service_type=st).exclude(status="offboarded").select_related("external")
        top = max(rows, key=lambda r: r.share_pct or 0)
        known = [r for r in rows if r.share_pct is not None]
        out.append({"service_type": st, "providers": rows.count(), "top": top.external.legal_name if known else None, "top_share": top.share_pct if known else None,
                    "flag": bool(known) and (top.share_pct or 0) >= pct, "basis": "declared shares" if known else "shares not recorded"})
    return out


# ---------------------------------------------------------------------------------------------------------------------
# KRIs — values come from connected sources or a named person, and are stored as readings
# ---------------------------------------------------------------------------------------------------------------------
def _m_vulns(org):
    return Decimal(Vulnerability.objects.filter(organization=org, severity="critical").exclude(status__in=["closed", "false_positive"]).count())


def _m_incidents(org):
    return Decimal(SecurityIncident.objects.filter(organization=org, detected_at__gte=timezone.now() - timedelta(days=30)).count())


def _m_breaches(org):
    from apps.legal.models import Obligation

    return Decimal(Obligation.objects.filter(organization=org, status="breached").count())


def _m_high_tp(org):
    return Decimal(ThirdParty.objects.filter(organization=org, rating__in=["high", "critical"]).exclude(status="offboarded").count())


def _m_overdue_actions(org):
    return Decimal(CorrectiveAction.objects.filter(organization=org, status="overdue").count())


def _m_ops_incidents(org):
    from apps.operations.models import Incident

    return Decimal(Incident.objects.filter(organization=org, created_at__gte=timezone.now() - timedelta(days=30)).count())


METRICS = {"security.critical_vulnerabilities": ("Open critical vulnerabilities", _m_vulns), "security.incidents_30d": ("Security incidents (30 days)", _m_incidents),
           "legal.breached_obligations": ("Breached contract obligations", _m_breaches), "third_party.high_risk": ("High / critical third parties", _m_high_tp),
           "grc.overdue_actions": ("Overdue corrective actions", _m_overdue_actions), "operations.incidents_30d": ("Operational incidents (30 days)", _m_ops_incidents)}


def kri_status(k: Kri, v: Decimal) -> str:
    worse = (lambda x, t: x >= t) if k.direction == "up" else (lambda x, t: x <= t)
    return "red" if worse(v, k.red) else "amber" if worse(v, k.amber) else "green"


def kri_reading(k: Kri, value: Decimal, source: str, by=None):
    today = timezone.localdate()
    KriReading.objects.create(kri=k, on=today, value=value, source=source, by=by)
    old = k.status
    k.status, k.last_value, k.last_on = kri_status(k, value), value, today
    k.save(update_fields=["status", "last_value", "last_on", "updated_at"])
    if k.status == "red" and old != "red":
        for u in {k.owner, k.risk.owner if k.risk_id else None} - {None}:
            notify(u, "grc.kri", f"KRI breached: {k.name}", body=f"{value} {k.unit} (red at {k.red})", link=f"/risk/kris?open={k.pk}", module="risk", priority="high",
                   dedupe_key=f"grc-kri-{k.pk}-{today}")
        if k.risk_id:
            ev(k.risk, "trigger", f"KRI {k.number} breached — reassess", None)


# ---------------------------------------------------------------------------------------------------------------------
# Visibility
# ---------------------------------------------------------------------------------------------------------------------
def classified(ctx, qs, owner_fields=("owner_id",)):
    """Restricted / highly restricted records need risk.restricted.view or ownership."""
    if ctx.has("risk.restricted.view"):
        return qs
    mine = Q()
    for f in owner_fields:
        mine |= Q(**{f: ctx.user.pk})
    return qs.filter(~Q(classification__in=RESTRICTED) | mine)


def visible_incidents(ctx):
    qs = SecurityIncident.objects.filter(organization=ctx.organization)
    if ctx.has("risk.incident.view"):
        return classified(ctx, qs, ("commander_id",)) if not ctx.has("risk.investigation.view") else qs
    return qs.filter(Q(commander_id=ctx.user.pk) | Q(response_team__contains=[{"user_id": str(ctx.user.pk)}]))


# ---------------------------------------------------------------------------------------------------------------------
# Posture — measurable indicators with their basis; never "100% secure"
# ---------------------------------------------------------------------------------------------------------------------
def posture(org) -> dict:
    today = timezone.localdate()
    risks = Risk.objects.filter(organization=org).exclude(status="closed")
    reqs = Requirement.objects.filter(organization=org, status="active").exclude(applicability="not_applicable")
    ctrls = Control.objects.filter(organization=org, status="active")
    by = lambda qs, f: dict(qs.values_list(f).annotate(n=__import__("django.db.models", fromlist=["Count"]).Count("id")))  # noqa: E731
    comp = by(reqs, "compliance")
    assessed = sum(v for k, v in comp.items() if k not in ("pending_assessment",))
    eff = by(ctrls, "effectiveness")
    tested = sum(v for k, v in eff.items() if k not in ("not_tested", "not_applicable"))
    vul_open = Vulnerability.objects.filter(organization=org).exclude(status__in=["closed", "false_positive"])
    overdue_v = vul_open.filter(due_on__lt=today).count()
    assets = SecurityAsset_qs(org)
    mfa_known = [a for a in assets if (a.config or {}).get("mfa") in ("enforced", "partial", "none")]
    mfa_cov = round(100 * sum(1 for a in mfa_known if a.config["mfa"] == "enforced") / len(mfa_known)) if mfa_known else None
    backup_known = [a for a in assets if (a.config or {}).get("backup") in ("tested", "configured", "none")]
    return {
        "risk": {"open": risks.count(), "by_residual": by(risks, "residual_level"), "outside_appetite": risks.filter(outside_appetite=True).count(),
                 "increasing": risks.filter(trend="increasing").count(), "not_assessed": risks.filter(residual_score__isnull=True).count(),
                 "accepted": risks.filter(status="accepted").count(), "emerging": risks.filter(emerging=True).count()},
        "compliance": {"requirements": reqs.count(), "by_status": comp,
                       "compliant_pct": round(100 * comp.get("compliant", 0) / assessed) if assessed else None,
                       "basis": f"{assessed} of {reqs.count()} applicable requirements assessed with controls, tests, evidence and findings"},
        "controls": {"total": ctrls.count(), "by_effectiveness": eff, "tested_pct": round(100 * tested / ctrls.count()) if ctrls.count() else None,
                     "overdue_tests": ctrls.filter(next_test_on__lt=today - timedelta(days=policy(org).test_overdue_grace_days)).count()},
        "security": {"open_vulnerabilities": vul_open.count(), "critical_vulnerabilities": vul_open.filter(severity="critical").count(),
                     "overdue_vulnerabilities": overdue_v, "open_incidents": SecurityIncident.objects.filter(organization=org).exclude(status__in=["closed", "lessons"]).count(),
                     "mfa_coverage_pct": mfa_cov, "mfa_basis": f"{len(mfa_known)} of {len(assets)} assets report MFA status",
                     "backup_tested": sum(1 for a in backup_known if a.config["backup"] == "tested"), "backup_basis": f"{len(backup_known)} assets report backup status"},
        "note": NOT_A_CERTIFICATE,
    }


def SecurityAsset_qs(org):  # noqa: N802
    from .models import SecurityAsset

    return list(SecurityAsset.objects.filter(organization=org, lifecycle="active").only("config"))


# ---------------------------------------------------------------------------------------------------------------------
# Daily sweep — expiry, overdue, escalation, reminders. Never accepts, closes, approves or changes a control.
# ---------------------------------------------------------------------------------------------------------------------
def sweep(org) -> dict:
    today = timezone.localdate()
    pol = policy(org)
    out = {"acceptances_expired": 0, "exceptions_expired": 0, "actions_overdue": 0, "escalated": 0, "reviews_due": 0, "kris": 0, "evidence_expired": 0}
    for a in RiskAcceptance.objects.filter(organization=org, status="approved", expires_on__lt=today).select_related("risk"):
        a.status = "expired"
        a.save(update_fields=["status", "updated_at"])
        r = a.risk
        if r.status == "accepted":
            Risk.objects.filter(pk=r.pk).update(status="monitoring")
            ev(r, "status", f"Acceptance {a.number} expired — reassess or renew", None, "accepted", "monitoring")
            if r.owner_id:
                notify(r.owner, "grc.acceptance", f"Risk acceptance expired: {r.number}", link=f"/risk/risks?open={r.pk}", module="risk", priority="high")
        out["acceptances_expired"] += 1
    for x in GrcException.objects.filter(organization=org, status="approved", expires_on__lt=today):
        x.status = "expired"
        x.save(update_fields=["status", "updated_at"])
        ev(x, "status", "Expired — renew explicitly or close", None, "approved", "expired")
        if x.vulnerability_id:
            Vulnerability.objects.filter(pk=x.vulnerability_id, status="exception").update(status="assigned")
        for u in {x.owner, x.requested_by} - {None}:
            notify(u, "grc.exception", f"Exception expired: {x.number}", body=x.title, link=f"/risk/exceptions?open={x.pk}", module="risk", priority="high")
        for r in {x.requirement, *(x.control.requirements.all() if x.control_id else [])} - {None}:
            requirement_status(r)
        out["exceptions_expired"] += 1
    out["evidence_expired"] = Evidence.objects.filter(organization=org, status="accepted", valid_until__lt=today).update(status="expired")
    out["actions_overdue"] = CorrectiveAction.objects.filter(organization=org, status__in=["planned", "in_progress"], due_on__lt=today).update(status="overdue")
    steps = pol.escalation_days or [1, 7, 14]
    from apps.people.models import Employee

    for a in CorrectiveAction.objects.filter(organization=org, status="overdue").select_related("owner", "finding"):
        days = (today - a.due_on).days
        lvl = sum(1 for s in steps if days >= s)
        if lvl > a.escalation_level:
            if lvl == 1:
                e = Employee.objects.filter(user=a.owner).select_related("manager__user").first() if a.owner_id else None
                target = e.manager.user if e and e.manager_id else None
            else:
                target = a.finding.owner if lvl == 2 else None
            if lvl >= 3:
                from apps.access.models import RoleAssignment

                ra = RoleAssignment.objects.filter(role__organization=org, role__key="risk-head").select_related("user").first()
                target = ra.user if ra else None
            if target:
                notify(target, "grc.escalation", f"Overdue corrective action {a.number} ({days} days)", body=a.title, link=f"/risk/actions?open={a.pk}", module="risk",
                       priority="high", dedupe_key=f"grc-esc-{a.pk}-{lvl}")
            a.escalation_level = lvl
            a.save(update_fields=["escalation_level", "updated_at"])
            out["escalated"] += 1
    for r in Risk.objects.filter(organization=org, next_review_on__lte=today).exclude(status="closed").select_related("owner"):
        if r.owner_id:
            notify(r.owner, "grc.review", f"Risk review due: {r.number}", body=r.title, link=f"/risk/risks?open={r.pk}", module="risk", dedupe_key=f"grc-rev-{r.pk}-{today}")
        out["reviews_due"] += 1
    for k in Kri.objects.filter(organization=org, is_active=True).exclude(source="manual"):
        fn = METRICS.get(k.source)
        if fn and k.last_on != today:
            kri_reading(k, fn[1](org), k.source)
            out["kris"] += 1
    for v in Vulnerability.objects.filter(organization=org, severity__in=["critical", "high"], due_on__lt=today).exclude(status__in=["closed", "false_positive", "exception"]):
        if v.owner_id:
            notify(v.owner, "grc.vulnerability", f"{v.number} past its remediation deadline", body=v.title, link=f"/risk/vulnerabilities?open={v.pk}", module="risk",
                   priority="high", dedupe_key=f"grc-vul-{v.pk}-{today}")
    for c in Control.objects.filter(organization=org, status="active", next_test_on__lte=today + timedelta(days=7)).select_related("owner"):
        if c.owner_id:
            notify(c.owner, "grc.test_due", f"Control test due: {c.number}", body=c.title, link=f"/risk/controls?open={c.pk}", module="risk",
                   dedupe_key=f"grc-test-{c.pk}-{c.next_test_on}")
    for t in ThirdParty.objects.filter(organization=org).exclude(status="offboarded"):
        rate_third_party(t)
    return out
