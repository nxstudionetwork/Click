"""Risk, Compliance & Security registers (see apps.access.registers). Each declares its fields, status flow, scope and
the module rules it must respect (independent testing and verification, evidence before closure, time-boxed exceptions,
restricted classification, investigation-only fields)."""

from __future__ import annotations

from django.db.models import Q
from django.utils import timezone

from apps.access.registers import F, Kind, Registry
from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.workspace.notify import notify

from . import core
from .models import (Assessment, Awareness, Certification, Committee, ComplianceObligation, ContinuityPlan, Control, ControlTest, CorrectiveAction, Crisis,
                     CriticalService, DataAsset, Decision, Evidence, Finding, Framework, GEvent, GovMeeting, GrcException, Kri, Policy, RecoveryTest, Requirement,
                     Risk, RiskAcceptance, RiskAppetite, RiskCategory, RiskTreatment, SecurityAlert, SecurityAsset, SecurityIncident, Threat, ThirdParty,
                     Vulnerability)


def _n(u):
    return (u.full_name or u.email) if u else None


def ch(model, name):
    return model._meta.get_field(name).choices


def org(model, **kw):
    return lambda ctx: model.objects.filter(organization=ctx.organization, **kw)


def _ev(obj, kind, from_, to, actor, reason):
    GEvent.objects.create(organization_id=obj.organization_id, record_type=type(obj).__name__.lower(), record_id=str(obj.pk), kind=kind, from_status=from_ or "",
                          to_status=to or "", reason=reason or "", actor=actor if getattr(actor, "pk", None) else None)


def _imp(path, name):
    return getattr(__import__(path, fromlist=[name]), name)


def multi(model, label_of, **kw):
    return lambda ctx: [(str(x.pk), label_of(x)) for x in model.objects.filter(organization=ctx.organization, **kw)[:500]]


USERF = lambda name, label, **kw: F(name, label, "user", **kw)  # noqa: E731
UNIT = F("org_unit_id", "Business unit", "fk", options=lambda ctx: _imp("apps.organization.models", "OrgUnit").objects.filter(organization=ctx.organization),
         label_of=lambda u: u.name)
LOC = F("location_id", "Location", "fk", options=lambda ctx: _imp("apps.locations.models", "Location").objects.filter(organization=ctx.organization),
        label_of=lambda x: x.name)
EXT = lambda name, label, **kw: F(name, label, "fk", options=lambda ctx: _imp("apps.relationships.models", "ExternalOrganization").objects.filter(  # noqa: E731
    organization=ctx.organization), label_of=lambda e: e.legal_name, **kw)
CONTRACT = lambda name="contract_id", label="Contract (Legal)": F(name, label, "fk", options=lambda ctx: _imp("apps.legal.core", "visible_contracts")(ctx)  # noqa: E731
                                                                 if ctx.has("legal.contract.view") else [], label_of=lambda c: f"{c.number} · {c.title}")
FK = lambda name, label, model, lab=lambda x: f"{x.number} · {x.title}", **kw: F(name, label, "fk", options=org(model), label_of=lab, **kw)  # noqa: E731
CLASSF = F("classification", "Classification", "select", options=ch(Risk, "classification"))
EVIDENCE_LIST = lambda: F("evidence", "Evidence references (one per line)", "list", half=False, create=False)  # noqa: E731


def owned(*fields):
    """Restricted classification: visible with risk.restricted.view or to the named people."""
    return lambda ctx, qs: core.classified(ctx, qs, tuple(f"{f}_id" for f in fields))


def not_restricted_or(*fields):
    def vis(ctx, qs):
        mine = Q()
        for f in fields:
            mine |= Q(**{f"{f}_id": ctx.user.pk})
        return qs if ctx.has("risk.restricted.view") else qs.filter(~Q(classification__in=core.RESTRICTED) | mine)
    return vis


# =====================================================================================================================
# RISK
# =====================================================================================================================
def _risk_saved(ctx, request, r, data, *rest):
    core.rate(r)
    r.save()
    if r.residual_score is not None:
        core.check_appetite(r, request)
    if r.project_risk_id and r.project_id and r.project_risk.project_id != r.project_id:
        raise DomainError("The project risk belongs to another project.", code="validation_error")


def _risk_guard(ctx, request, r, to, data):
    if to in ("treatment", "mitigating") and not r.treatment:
        raise DomainError("Choose the treatment strategy (avoid, reduce, transfer, accept, share).", code="validation_error", details={"treatment": ["Required."]})
    if to == "assessed" and r.residual_score is None:
        raise DomainError("Record an assessment first.", code="not_assessed", status_code=409)
    if to == "mitigating" and r.treatment in ("reduce", "avoid", "transfer", "share") and not r.treatments.exclude(status="cancelled").exists():
        raise DomainError("Add at least one treatment action with an owner and due date.", code="no_treatment", status_code=409)
    if to == "accepted":
        raise DomainError("Acceptance goes through a risk acceptance request and approval.", code="use_acceptance", status_code=409)
    if to == "closed":
        if not str(data.get("reason") or "").strip():
            raise DomainError("Give the closure reason.", code="validation_error")
        r.closed_reason = str(data["reason"])[:300]


RISK_FLOW = {"identified": ["assessed", "closed"], "assessed": ["treatment", "closed"], "treatment": ["mitigating", "monitoring", "assessed"],
             "mitigating": ["monitoring", "treatment"], "monitoring": ["mitigating", "treatment", "closed"], "accepted": ["monitoring", "closed"], "closed": ["monitoring"]}

RISKS = Kind(
    "risks", "Risk register", Risk, "risk.risk.view", "risk.risk.edit", create_perm="risk.risk.create", series="grc_risk",
    desc="Enterprise risks with inherent (before controls), residual (after controls) and target (after treatment) ratings — never interchangeable.",
    fields=[F("title", "Risk", required=True, half=False), F("description", "Description (cause → event → consequence)", "textarea", half=False),
            F("category_id", "Category", "fk", required=True, options=org(RiskCategory, is_active=True), label_of=lambda c: c.name),
            F("business_domain", "Affected business domain", "select", required=True, options=ch(Risk, "business_domain")),
            F("ownership", "Who owns the activity", "select", options=ch(Risk, "ownership")), F("shared_with", "Shared with (partner / supplier / carrier / customer)"),
            UNIT, LOC, USERF("owner_id", "Risk owner", required=True), USERF("control_owner_id", "Control owner"), F("identified_on", "Identified", "date"),
            F("source", "Source"), F("emerging", "Emerging risk", "checkbox"), F("signal", "Signal (emerging)", "textarea"), F("monitoring_plan", "Monitoring plan", "textarea"),
            F("inherent_likelihood", "Inherent likelihood (1–5)", "int"), F("inherent_impact", "Inherent impact (1–5)", "int"),
            F("residual_likelihood", "Residual likelihood (1–5)", "int"), F("residual_impact", "Residual impact (1–5)", "int"),
            F("target_likelihood", "Target likelihood (1–5)", "int"), F("target_impact", "Target impact (1–5)", "int"),
            F("velocity", "Velocity", "select", options=ch(Risk, "velocity")), F("exposure", "Financial exposure (reference)", "money", sensitive="risk.risk.edit"),
            F("existing_controls", "Existing controls", "textarea", half=False), F("treatment", "Treatment strategy", "select", options=ch(Risk, "treatment")),
            F("treatment_plan", "Treatment plan", "textarea", half=False), F("due_on", "Treatment due", "date"), F("next_review_on", "Next review", "date"),
            CLASSF, F("process_id", "Business process (Operations)", "fk", options=lambda ctx: _imp("apps.operations.models", "Process").objects.filter(
                organization=ctx.organization), label_of=lambda p: p.name),
            F("project_id", "Project", "fk", options=lambda ctx: _imp("apps.projects.core", "visible_projects")(ctx), label_of=lambda p: f"{p.number} · {p.title}"),
            F("project_risk_id", "Project risk it escalates (Projects owns it)", "fk", options=lambda ctx: _imp("apps.projects.models", "ProjectRisk").objects.filter(
                project__in=_imp("apps.projects.core", "visible_projects")(ctx)), label_of=lambda x: f"{x.number} · {x.title}"),
            CONTRACT(), F("relationship_id", "Partner / supplier relationship", "fk", options=lambda ctx: _imp("apps.relationships.models", "Relationship").objects.filter(
                organization=ctx.organization).select_related("external"), label_of=lambda r: f"{r.external.legal_name} ({r.get_kind_display()})"),
            FK("asset_id", "Security asset", SecurityAsset), FK("incident_id", "Security incident", SecurityIncident)],
    columns=[("cat", "Category", lambda r: r.category.name), ("domain", "Domain", lambda r: r.get_business_domain_display()),
             ("inh", "Inherent", lambda r: r.get_inherent_level_display() or None), ("res", "Residual", lambda r: r.get_residual_level_display() or None),
             ("trend", "Trend", lambda r: r.get_trend_display()), ("owner", "Owner", lambda r: _n(r.owner)),
             ("app", "Appetite", lambda r: "Outside" if r.outside_appetite else None)],
    statuses=RISK_FLOW, reason_on=("closed", "treatment"), guard=_risk_guard, scope={"unit": "org_unit", "owner": "owner"},
    visible=lambda ctx, qs: core.classified(ctx, qs, ("owner_id", "control_owner_id")), on_create=_risk_saved, on_edit=_risk_saved,
    can_edit=lambda ctx, r: r.status != "closed", search=("title", "description", "source"),
    filters=("status", "category_id", "residual_level", "business_domain", "emerging", "owner_id", "org_unit_id"), related=("category", "owner"), event=_ev)

def _treat_guard(ctx, request, t, to, data):
    if to == "verified":
        if ctx.user.pk == t.owner_id:
            raise DomainError("Someone other than the treatment owner verifies it.", code="sod", status_code=403)
        t.verified_by = ctx.user
    if to == "implemented" and not t.evidence:
        raise DomainError("Add evidence that the treatment was implemented.", code="evidence_required", status_code=409)


TREATMENTS = Kind(
    "treatments", "Risk treatment", RiskTreatment, "risk.risk.view", "risk.risk.edit", series="grc_treatment",
    desc="Each treatment action has an owner, a due date, the expected outcome and its expected reduction.",
    fields=[F("risk_id", "Risk", "fk", required=True, edit=False, options=lambda ctx: RISKS_QS(ctx), label_of=lambda r: f"{r.number} · {r.title}"),
            F("strategy", "Strategy", "select", required=True, options=ch(RiskTreatment, "strategy")), F("title", "Action", required=True, half=False),
            USERF("owner_id", "Owner", required=True), F("due_on", "Due", "date", required=True), F("expected_outcome", "Expected outcome", "textarea"),
            F("cost_reference", "Cost reference", "money"), F("target_score", "Expected residual score", "int"), EVIDENCE_LIST()],
    columns=[("risk", "Risk", lambda t: t.risk.number), ("owner", "Owner", lambda t: _n(t.owner)), ("due", "Due", lambda t: t.due_on.isoformat())],
    statuses={"planned": ["in_progress", "cancelled"], "in_progress": ["implemented", "cancelled"], "overdue": ["in_progress", "implemented", "cancelled"],
              "implemented": ["verified", "in_progress"]}, reason_on=("cancelled",), guard=_treat_guard,
    visible=lambda ctx, qs: qs.filter(Q(risk__in=RISKS_QS(ctx)) | Q(owner_id=ctx.user.pk)), search=("title",), filters=("status", "risk_id"),
    related=("risk", "owner"), ordering=("due_on",), event=_ev)


def RISKS_QS(ctx):  # noqa: N802
    return RISKS_REG.qs(ctx, RISKS) if ctx.has("risk.risk.view") else Risk.objects.none()


ACCEPTANCES = Kind(
    "acceptances", "Risk acceptance", RiskAcceptance, "risk.acceptance.view", "risk.acceptance.create", create_perm="__never__", series="grc_acceptance",
    number_field="number", title_field="title", desc="Requested from a risk (Accept…). Time-boxed, justified, approved by the right authority — never permanent.",
    fields=[F("reason", "Reason", "textarea", edit=False), F("justification", "Business justification", "textarea", edit=False),
            F("compensating_controls", "Compensating controls", "textarea", edit=False), F("expires_on", "Expires / review", "date", edit=False)],
    columns=[("risk", "Risk", lambda a: a.risk.number), ("level", "Residual level", lambda a: a.get_residual_level_display()),
             ("route", "Route", lambda a: a.get_route_display()), ("exp", "Expires", lambda a: a.expires_on.isoformat()), ("by", "Approved by", lambda a: _n(a.approved_by))],
    statuses={"approved": ["revoked"]}, status_perm={"revoked": "risk.acceptance.approve"}, reason_on=("revoked",),
    visible=lambda ctx, qs: qs.filter(Q(risk__in=RISKS_QS(ctx)) | Q(requested_by_id=ctx.user.pk)), can_edit=lambda ctx, a: False,
    filters=("status", "route"), related=("risk", "approved_by"), event=_ev)


def _appetite_guard(ctx, request, a, to, data):
    if to == "approved":
        if ctx.user.pk == a.owner_id:
            raise DomainError("The appetite owner can't approve their own statement.", code="sod", status_code=403)
        if a.escalation_score < a.threshold_score:
            raise DomainError("The escalation score is at or above the threshold.", code="validation_error")
        a.approved_by = ctx.user


APPETITE = Kind(
    "appetite", "Risk appetite", RiskAppetite, "risk.appetite.view", "risk.appetite.manage", series="grc_appetite", title_field="title",
    desc="Tolerance by enterprise, business unit or category. Statements are the organization's own — nothing is pre-set as company policy.",
    fields=[F("category_id", "Risk category (blank = all)", "fk", options=org(RiskCategory), label_of=lambda c: c.name), UNIT,
            F("statement", "Appetite statement", "textarea", required=True, half=False), F("tolerance", "Tolerance (highest acceptable residual level)", "select",
                                                                                         required=True, options=ch(RiskAppetite, "tolerance")),
            F("threshold_score", "Outside appetite above score", "int", required=True), F("escalation_score", "Escalate to executive at score", "int", required=True),
            USERF("owner_id", "Owner"), F("review_on", "Review", "date")],
    columns=[("tol", "Tolerance", lambda a: a.get_tolerance_display()), ("thr", "Threshold", lambda a: a.threshold_score), ("esc", "Escalation", lambda a: a.escalation_score)],
    statuses={"draft": ["approved"], "approved": ["retired", "draft"]}, status_perm={"approved": "risk.appetite.approve"}, guard=_appetite_guard,
    can_edit=lambda ctx, a: a.status == "draft", filters=("status",), related=("category", "org_unit"), event=_ev, number_field="number")


def _kri_saved(ctx, request, k, *rest):
    if k.source != "manual" and k.source not in core.METRICS:
        raise DomainError("Unknown source metric.", code="validation_error", details={"source": list(core.METRICS)})


KRIS = Kind(
    "kris", "Key risk indicators", Kri, "risk.kri.view", "risk.kri.manage", series="grc_kri", title_field="name",
    desc="Indicators fed from source systems (or recorded by a named person), with amber / red thresholds.",
    fields=[F("name", "Indicator", required=True), F("risk_id", "Risk", "fk", options=lambda ctx: RISKS_QS(ctx), label_of=lambda r: f"{r.number} · {r.title}"),
            F("source", "Source", "select", required=True, options=[("manual", "Manual reading")] + [(k, v[0]) for k, v in core.METRICS.items()]),
            F("unit", "Unit"), F("direction", "Direction", "select", options=ch(Kri, "direction")), F("amber", "Amber at", "number", required=True),
            F("red", "Red at", "number", required=True), USERF("owner_id", "Owner"), F("is_active", "Active", "checkbox")],
    columns=[("val", "Latest", lambda k: str(k.last_value) if k.last_value is not None else None), ("on", "On", lambda k: k.last_on.isoformat() if k.last_on else None),
             ("st", "Signal", lambda k: k.get_status_display()), ("src", "Source", lambda k: k.source)],
    on_create=_kri_saved, on_edit=_kri_saved, filters=("status", "risk_id"), related=("risk",), event=_ev)

CATEGORIES = Kind(
    "categories", "Risk categories", RiskCategory, "risk.risk.view", "risk.settings.configure", title_field="name", number_field="code",
    fields=[F("code", "Code", required=True, edit=False), F("name", "Name", required=True), F("security", "Security route for acceptance", "checkbox"),
            F("is_active", "Active", "checkbox")], columns=[("sec", "Security", lambda c: c.security), ("act", "Active", lambda c: c.is_active)],
    filters=(), search=("name", "code"), ordering=("name",), event=_ev)


# =====================================================================================================================
# COMPLIANCE
# =====================================================================================================================
FRAMEWORKS = Kind(
    "frameworks", "Frameworks & regulations", Framework, "risk.compliance.view", "risk.compliance.edit", create_perm="risk.compliance.create",
    title_field="name", number_field="code", desc="Laws, regulations, standards and internal frameworks — by jurisdiction. Adding one is not a claim of certification.",
    fields=[F("code", "Code", required=True, edit=False), F("name", "Name", required=True), F("kind", "Kind", "select", required=True, options=ch(Framework, "kind")),
            F("jurisdiction", "Jurisdiction (country / state)"), F("authority", "Regulatory authority"), F("effective_on", "Effective", "date"),
            F("review_on", "Review", "date"), USERF("owner_id", "Owner"), F("note", "Notes", "textarea", half=False)],
    columns=[("kind", "Kind", lambda f: f.get_kind_display()), ("jur", "Jurisdiction", lambda f: f.jurisdiction or None),
             ("reqs", "Requirements", lambda f: f.requirements.count())],
    statuses={"draft": ["active"], "active": ["retired"], "retired": ["active"]}, reason_on=("retired",), filters=("status", "kind"), search=("name", "code", "jurisdiction"),
    ordering=("name",), event=_ev)


def _req_guard(ctx, request, r, to, data):
    pass


def _req_saved(ctx, request, r, data, changed=None):
    if "applicability" in (data or {}):
        if r.applicability != "under_review":
            if not str(r.applicability_note or "").strip():
                raise DomainError("Explain the applicability decision — a person decides it, the system never does.", code="validation_error",
                                  details={"applicability_note": ["Required."]})
            r.applicability_by = ctx.user
            r.save(update_fields=["applicability_by", "updated_at"])
            record(request, "grc.requirement.applicability", category="data", module="risk", resource=r, new={"applicability": r.applicability})
    core.requirement_status(r)


REQUIREMENTS = Kind(
    "requirements", "Requirements", Requirement, "risk.compliance.view", "risk.compliance.edit", create_perm="risk.compliance.create", series="grc_requirement",
    desc="What Click must comply with, who owns it, which controls address it and what evidence proves it. Status is calculated, never ticked.",
    fields=[F("framework_id", "Framework / regulation", "fk", required=True, options=org(Framework), label_of=lambda f: f.name),
            F("reference", "Clause / article"), F("title", "Requirement", required=True, half=False), F("description", "Description", "textarea", half=False),
            F("jurisdiction", "Jurisdiction"), F("applicability", "Applicability", "select", options=ch(Requirement, "applicability")),
            F("applicability_note", "Applicability reasoning", "textarea", half=False), USERF("owner_id", "Owner"), UNIT,
            F("effective_on", "Effective", "date"), F("review_on", "Review", "date"),
            F("risks", "Related risks", "multiselect", options=lambda ctx: [(str(r.pk), f"{r.number} · {r.title}") for r in RISKS_QS(ctx)[:400]])],
    columns=[("fw", "Framework", lambda r: r.framework.code), ("ref", "Ref", lambda r: r.reference or None), ("app", "Applicability", lambda r: r.get_applicability_display()),
             ("comp", "Compliance", lambda r: r.get_compliance_display()), ("owner", "Owner", lambda r: _n(r.owner)), ("ctl", "Controls", lambda r: r.controls.count())],
    statuses={"draft": ["active"], "active": ["retired"], "retired": ["active"]}, reason_on=("retired",), on_edit=_req_saved, on_create=_req_saved,
    detail=lambda ctx, r: {"basis": r.compliance_basis, "controls": [{"number": c.number, "title": c.title, "effectiveness": c.get_effectiveness_display()}
                                                                       for c in r.controls.all()]},
    filters=("status", "framework_id", "compliance", "applicability", "owner_id"), search=("title", "reference", "description"),
    related=("framework", "owner"), event=_ev)


def _cob_guard(ctx, request, o, to, data):
    if to == "submitted" and not o.evidence:
        raise DomainError("Add the evidence (filing reference, report, certificate).", code="evidence_required", status_code=409)
    if to == "completed":
        if ctx.user.pk == o.owner_id:
            raise DomainError("Someone other than the owner confirms completion.", code="sod", status_code=403)
        o.completed_by, o.completed_at = ctx.user, timezone.now()


def _cob_after(ctx, request, o, from_, to, data):
    step = {"monthly": 1, "quarterly": 3, "semiannual": 6, "annual": 12}.get(o.frequency)
    if to == "completed" and step:
        from apps.legal.core import _add_months

        ComplianceObligation.objects.create(organization=o.organization, number=core.num(o.organization, "grc_obligation"), requirement=o.requirement,
                                            framework=o.framework, kind=o.kind, title=o.title, authority=o.authority, owner=o.owner, reviewer=o.reviewer,
                                            frequency=o.frequency, due_on=_add_months(o.due_on, step), next_of=o)


OBLIGATIONS = Kind(
    "obligations", "Compliance obligations", ComplianceObligation, "risk.compliance.view", "risk.compliance.edit", series="grc_obligation",
    desc="Filings, reports, certifications, reviews, training and renewals the regulations require — with evidence and someone else confirming.",
    fields=[FK("requirement_id", "Requirement", Requirement), F("framework_id", "Framework", "fk", options=org(Framework), label_of=lambda f: f.name),
            F("kind", "Type", "select", required=True, options=ch(ComplianceObligation, "kind")), F("title", "Obligation", required=True, half=False),
            F("authority", "Authority"), USERF("owner_id", "Owner", required=True), USERF("reviewer_id", "Reviewer"),
            F("frequency", "Frequency", "select", options=ch(ComplianceObligation, "frequency")), F("due_on", "Due", "date", required=True), EVIDENCE_LIST()],
    columns=[("kind", "Type", lambda o: o.get_kind_display()), ("due", "Due", lambda o: o.due_on.isoformat()), ("owner", "Owner", lambda o: _n(o.owner))],
    statuses={"upcoming": ["due", "submitted", "cancelled"], "due": ["submitted", "overdue"], "overdue": ["submitted", "missed"], "submitted": ["completed", "due"]},
    reason_on=("missed", "cancelled", "due"), guard=_cob_guard, after=_cob_after, filters=("status", "kind"), related=("owner",), ordering=("due_on",), event=_ev)


def _pol_guard(ctx, request, p, to, data):
    if to in ("pending_approval", "published"):
        raise DomainError("Use 'Send for approval' — publishing needs the approval.", code="use_submit", status_code=409)


POLICIES = Kind(
    "policies", "Policies", Policy, "risk.policy.view", "risk.policy.edit", create_perm="risk.policy.create", series="grc_policy",
    desc="Draft → review → approval → publish → acknowledgment → review → revision → retirement. Approved versions are never overwritten.",
    fields=[F("title", "Policy", required=True, half=False), F("kind", "Type", "select", required=True, options=ch(Policy, "kind")), USERF("owner_id", "Owner", required=True),
            USERF("approver_id", "Expected approver"), F("audience", "Acknowledged by", "select", options=ch(Policy, "audience")),
            F("audience_units", "Units (if selected)", "multiselect", options=lambda ctx: [(str(u.pk), u.name) for u in _imp(
                "apps.organization.models", "OrgUnit").objects.filter(organization=ctx.organization)]), F("requires_ack", "Requires acknowledgment", "checkbox"),
            F("review_on", "Next review", "date"), F("requirements", "Requirements it addresses", "multiselect",
                                                    options=multi(Requirement, lambda r: f"{r.number} · {r.title}"))],
    columns=[("kind", "Type", lambda p: p.get_kind_display()), ("ver", "Version", lambda p: f"v{p.current_version.version}" if p.current_version_id else None),
             ("owner", "Owner", lambda p: _n(p.owner)), ("rev", "Review", lambda p: p.review_on.isoformat() if p.review_on else None)],
    statuses={"draft": ["review"], "review": ["draft"], "published": ["retired"], "revision": ["review"]}, reason_on=("retired",), guard=_pol_guard,
    filters=("status", "kind"), related=("owner", "current_version"), event=_ev)


def _ctl_saved(ctx, request, c, data, *rest):
    for r in c.requirements.all():
        core.requirement_status(r)


CONTROLS = Kind(
    "controls", "Control library", Control, "risk.control.view", "risk.control.edit", create_perm="risk.control.create", series="grc_control",
    desc="One control can address many risks, requirements and frameworks — no duplicates. Effectiveness comes only from reviewed tests.",
    fields=[F("title", "Control", required=True, half=False), F("objective", "Objective", "textarea"), F("description", "How it operates", "textarea"),
            F("domain", "Domain", "select", options=ch(Control, "domain")), USERF("owner_id", "Control owner", required=True), UNIT,
            F("control_type", "Type", "select", options=ch(Control, "control_type")), F("automation", "Automation", "select", options=ch(Control, "automation")),
            F("frequency", "Frequency", "select", options=ch(Control, "frequency")), F("key_control", "Key control (independent testing)", "checkbox"),
            F("test_method", "Testing method"), F("evidence_expected", "Evidence expected"), F("next_test_on", "Next test", "date"),
            F("requirements", "Requirements", "multiselect", options=multi(Requirement, lambda r: f"{r.number} · {r.title}")),
            F("risks", "Risks", "multiselect", options=lambda ctx: [(str(r.pk), f"{r.number} · {r.title}") for r in RISKS_QS(ctx)[:400]]),
            F("policies", "Policies", "multiselect", options=multi(Policy, lambda p: f"{p.number} · {p.title}")),
            F("assets", "Security assets", "multiselect", options=multi(SecurityAsset, lambda a: f"{a.number} · {a.title}"))],
    columns=[("type", "Type", lambda c: c.get_control_type_display()), ("freq", "Frequency", lambda c: c.get_frequency_display()),
             ("eff", "Effectiveness", lambda c: c.get_effectiveness_display()), ("last", "Last test", lambda c: c.last_tested_on.isoformat() if c.last_tested_on else None),
             ("owner", "Owner", lambda c: _n(c.owner))],
    statuses={"draft": ["active"], "active": ["retired"], "retired": ["active"]}, reason_on=("retired",), on_create=_ctl_saved, on_edit=_ctl_saved,
    filters=("status", "domain", "effectiveness", "owner_id"), search=("title", "objective"), related=("owner",), event=_ev)

TESTS = Kind(
    "tests", "Control tests", ControlTest, "risk.control_test.view", "risk.control_test.manage", create_perm="risk.control_test.create", series="grc_test",
    desc="Planned → evidence → performed → reviewed. Key controls are tested independently; a failed or partial result raises a finding.",
    fields=[FK("control_id", "Control", Control, edit=False, required=True), USERF("tester_id", "Tester"), F("planned_on", "Planned", "date", required=True),
            F("performed_on", "Performed", "date"), F("method", "Method", "select", options=ch(ControlTest, "method")), F("period", "Period covered"),
            F("sample", "Population & sample", "textarea"), F("result", "Result", "select", options=ch(ControlTest, "result")),
            F("exceptions", "Exceptions found", "textarea", half=False), F("notes", "Notes", "textarea"), F("recommendation", "Recommendation", "textarea"),
            F("retest_of_id", "Retest of", "fk", options=org(ControlTest), label_of=lambda t: t.number)],
    columns=[("ctl", "Control", lambda t: t.control.number), ("tester", "Tester", lambda t: _n(t.tester)), ("planned", "Planned", lambda t: t.planned_on.isoformat()),
             ("res", "Result", lambda t: t.get_result_display() or None)],
    statuses={"planned": ["evidence", "cancelled"], "evidence": ["performed", "planned"], "performed": ["reviewed", "evidence"]}, reason_on=("cancelled",),
    status_perm={"reviewed": "risk.control_test.approve"}, guard=core.test_guard, after=core.test_after,
    can_edit=lambda ctx, t: t.status in ("planned", "evidence", "performed"), filters=("status", "result", "control_id"), related=("control", "tester"),
    ordering=("-planned_on",), event=_ev)


def _evid_saved(ctx, request, e, data, *rest):
    if not (e.document_id or e.reference.strip()):
        raise DomainError("Link a document or give the system / report reference.", code="validation_error", details={"reference": ["Required."]})
    if not e.sha256:
        digest = None
        if e.document_id:
            digest = e.document.versions.order_by("-version").values_list("sha256", flat=True).first()
        e.sha256 = digest or core.sha(f"{e.kind}|{e.reference}|{e.collected_on}")
        e.save(update_fields=["sha256", "updated_at"])
    if e.document_id:
        from apps.documents import access as doc_access

        if not doc_access.allowed(ctx, e.document.resource_type, e.document.resource_id, "view", e.document):
            raise DomainError("You can't reference a document you can't open.", code="forbidden", status_code=403)
    record(request, "grc.evidence.added", category="data", module="risk", resource=e, new={"kind": e.kind, "sha256": e.sha256})


def _visible_docs(ctx):
    from apps.documents import access as doc_access
    from apps.documents.models import Document

    docs = Document.objects.filter(organization=ctx.organization, resource_type__startswith="grc.").order_by("-created_at")[:300]
    return Document.objects.filter(pk__in=[d.pk for d in docs if doc_access.allowed(ctx, d.resource_type, d.resource_id, "view", d)])


def _evid_visible(ctx, qs):
    qs = core.classified(ctx, qs, ("collected_by_id",))
    if not ctx.has("risk.investigation.view"):
        qs = qs.filter(Q(incident__isnull=True) | Q(collected_by_id=ctx.user.pk))
    return qs


def _evid_detail(ctx, e):
    """Chain of custody: every view of incident or restricted evidence is logged."""
    if e.incident_id or e.classification in core.RESTRICTED:
        record(None, "grc.evidence.viewed", category="security", module="risk", actor=ctx.user, organization=ctx.organization, resource=e, sensitive=True)
        _ev(e, "viewed", "", "", ctx.user, "")
    return {"sha256": e.sha256, "custody": [{"at": x.created_at, "by": _n(x.actor), "what": x.kind} for x in GEvent.objects.filter(
        record_type="evidence", record_id=str(e.pk)).select_related("actor")[:50]] if e.incident_id else None}


EVIDENCE = Kind(
    "evidence", "Evidence", Evidence, "risk.evidence.view", "risk.evidence.create", series="grc_evidence",
    desc="Points to a document or system record (stored once, in Documents). Reviewed by someone else; accepted and incident evidence can't be changed.",
    fields=[F("title", "Evidence", required=True, half=False), F("kind", "Kind", "select", required=True, options=ch(Evidence, "kind")),
            F("document_id", "Document (Documents)", "fk", options=lambda ctx: _visible_docs(ctx), label_of=lambda d: d.title),
            F("reference", "System / report reference"), F("source", "Source system"), F("collected_on", "Collected", "date", required=True),
            F("storage", "Storage location"), CLASSF, F("valid_until", "Valid until", "date"), FK("control_id", "Control", Control),
            FK("requirement_id", "Requirement", Requirement), F("test_id", "Control test", "fk", options=org(ControlTest), label_of=lambda t: t.number),
            FK("finding_id", "Finding", Finding), FK("action_id", "Corrective action", CorrectiveAction),
            F("incident_id", "Security incident", "fk", options=lambda ctx: core.visible_incidents(ctx), label_of=lambda i: f"{i.number} · {i.title}",
              sensitive="risk.investigation.view")],
    columns=[("kind", "Kind", lambda e: e.get_kind_display()), ("on", "Collected", lambda e: e.collected_on.isoformat()), ("by", "By", lambda e: _n(e.collected_by)),
             ("for", "For", lambda e: (e.control.number if e.control_id else e.requirement.number if e.requirement_id else e.finding.number if e.finding_id
                                       else e.incident.number if e.incident_id else None))],
    statuses={"submitted": ["accepted", "rejected"], "rejected": ["submitted"]}, status_perm={"accepted": "risk.evidence.approve", "rejected": "risk.evidence.approve"},
    reason_on=("rejected",), guard=core.evidence_guard, after=core.evidence_after,
    defaults=lambda ctx, request, data: {"collected_by": request.user}, on_create=_evid_saved, visible=_evid_visible, detail=_evid_detail,
    can_edit=lambda ctx, e: e.status in ("submitted", "rejected") and not e.incident_id and ctx.user.pk == e.collected_by_id,
    filters=("status", "kind", "control_id", "requirement_id", "finding_id", "action_id", "test_id"), search=("title", "reference"), related=("collected_by",), event=_ev)


def _asm_guard(ctx, request, a, to, data):
    if to == "authorized":
        if not a.authorization.strip():
            raise DomainError("Record the written authorization: scope, limits, window and who approved.", code="validation_error")
        if ctx.user.pk == a.lead_id:
            raise DomainError("The assessment lead can't authorize their own test.", code="sod", status_code=403)
        a.authorized_by = ctx.user
    if to == "fieldwork" and a.kind == "pentest" and a.status != "authorized":
        raise DomainError("A penetration test can't start without authorization.", code="unauthorized_test", status_code=409)
    if to == "completed" and not a.conclusion.strip():
        raise DomainError("Record the conclusion.", code="validation_error", details={"conclusion": ["Required."]})


def _asm_after(ctx, request, a, from_, to, data):
    if to == "completed" and a.third_party_id:
        core.rate_third_party(a.third_party)


ASSESSMENTS = Kind(
    "assessments", "Assessments & external audits", Assessment, "risk.assessment.view", "risk.assessment.manage", create_perm="risk.assessment.create",
    series="grc_assessment", desc="Compliance, gap and maturity assessments, external / regulatory / certification audits, security assessments, penetration tests and "
                                  "third-party assessments. Internal audit engagements live in the Audit module.",
    fields=[F("kind", "Kind", "select", required=True, options=ch(Assessment, "kind")), F("title", "Title", required=True, half=False),
            F("scope", "Scope", "textarea", required=True, half=False), F("objective", "Objective", "textarea"), F("framework_id", "Framework", "fk", options=org(Framework),
                                                                                                                   label_of=lambda f: f.name),
            USERF("lead_id", "Lead"), F("assessor", "External assessor / firm"), EXT("assessor_org_id", "Assessor (organization master)"),
            F("third_party_id", "Third party assessed", "fk", options=org(ThirdParty), label_of=lambda t: t.title), F("starts_on", "Start", "date"),
            F("ends_on", "End", "date"), F("authorization", "Authorization (pen tests: scope, limits, window, approver)", "textarea", half=False),
            F("questionnaire", "Questionnaire answers", "json", half=False, hint='{"encryption": "yes", "backup": "partial", …}'),
            F("maturity", "Maturity levels", "json", hint='{"risk": 2, "security": 3}'), F("score", "Score", "int"),
            F("conclusion", "Conclusion", "textarea", half=False), F("report_reference", "Report reference (Documents)"), CLASSF],
    columns=[("kind", "Kind", lambda a: a.get_kind_display()), ("lead", "Lead", lambda a: _n(a.lead)), ("end", "End", lambda a: a.ends_on.isoformat() if a.ends_on else None),
             ("f", "Findings", lambda a: a.findings.count())],
    statuses={"planned": ["authorized", "fieldwork", "cancelled"], "authorized": ["fieldwork", "cancelled"], "fieldwork": ["reporting"], "reporting": ["completed", "fieldwork"]},
    status_perm={"authorized": "risk.assessment.manage"}, reason_on=("cancelled",), guard=_asm_guard, after=_asm_after,
    visible=not_restricted_or("lead"), can_edit=lambda ctx, a: a.status not in ("completed", "cancelled"), filters=("status", "kind", "third_party_id"),
    related=("lead",), event=_ev)


def _finding_saved(ctx, request, f, data, *rest):
    if f.due_on is None:
        days = {"critical": 14, "high": 30, "medium": 60, "low": 90, "observation": 120}.get(f.severity, 60)
        f.due_on = timezone.localdate() + timezone.timedelta(days=days)
        f.save(update_fields=["due_on", "updated_at"])
    if f.owner_id and f.owner_id != ctx.user.pk:
        notify(f.owner, "grc.finding", f"Finding assigned: {f.number}", body=f.title, link=f"/risk/findings?open={f.pk}", module="risk",
               priority="high" if f.severity in ("high", "critical") else "normal", dedupe_key=f"grc-fnd-{f.pk}-{f.owner_id}")
    core.finding_after(ctx, request, f, "", f.status, {})


FINDINGS = Kind(
    "findings", "Findings", Finding, "risk.finding.view", "risk.finding.edit", create_perm="risk.finding.create", series="grc_finding",
    desc="From tests, assessments, audits, incidents, recovery tests and third-party reviews. Root cause → action → evidence → independent verification → closure.",
    fields=[F("title", "Finding", required=True, half=False), F("description", "Description", "textarea", required=True, half=False),
            F("source", "Source", "select", required=True, options=ch(Finding, "source")), F("severity", "Severity", "select", required=True, options=ch(Finding, "severity")),
            F("domain", "Domain", "select", options=ch(Finding, "domain")), FK("assessment_id", "Assessment", Assessment), FK("control_id", "Control", Control),
            FK("requirement_id", "Requirement", Requirement), F("risk_id", "Risk", "fk", options=lambda ctx: RISKS_QS(ctx), label_of=lambda r: f"{r.number} · {r.title}"),
            F("third_party_id", "Third party", "fk", options=org(ThirdParty), label_of=lambda t: t.title), F("external_ref", "Source record in another module"),
            USERF("owner_id", "Owner", required=True), UNIT, F("root_cause", "Root cause", "textarea", half=False),
            F("rca_method", "Root-cause method", "select", options=ch(Finding, "rca_method")), F("due_on", "Due", "date"), CLASSF],
    columns=[("sev", "Severity", lambda f: f.get_severity_display()), ("src", "Source", lambda f: f.get_source_display()), ("owner", "Owner", lambda f: _n(f.owner)),
             ("due", "Due", lambda f: f.due_on.isoformat() if f.due_on else None), ("act", "Actions", lambda f: f.actions.count())],
    statuses={"open": ["action_planned", "risk_accepted"], "reopened": ["action_planned"], "action_planned": ["remediating", "open"], "remediating": ["verification"],
              "verification": ["closed", "remediating"], "closed": ["reopened"], "risk_accepted": ["reopened"]},
    status_perm={"closed": "risk.finding.approve", "reopened": "risk.finding.approve", "risk_accepted": "risk.finding.approve"},
    reason_on=("reopened", "risk_accepted", "remediating"), guard=core.finding_guard, after=core.finding_after, on_create=_finding_saved,
    scope={"unit": "org_unit", "owner": "owner"}, visible=owned("owner"), can_edit=lambda ctx, f: f.status not in ("closed", "risk_accepted"),
    filters=("status", "severity", "source", "domain", "owner_id", "control_id", "requirement_id", "assessment_id"), search=("title", "description", "external_ref"),
    related=("owner",), event=_ev)


def _act_visible(ctx, qs):
    return qs.filter(Q(finding__in=FINDINGS_REG.qs(ctx, FINDINGS)) | Q(owner_id=ctx.user.pk)) if ctx.has("risk.finding.view") else qs.filter(owner_id=ctx.user.pk)


def _act_saved(ctx, request, a, data, *rest):
    f = a.finding
    if not ctx.has("risk.finding.edit") and ctx.user.pk != f.owner_id:
        raise DomainError("Only the finding owner or GRC adds corrective actions.", code="forbidden", status_code=403)
    if a.owner_id and a.owner_id != ctx.user.pk:
        notify(a.owner, "grc.action", f"Corrective action assigned: {a.number}", body=a.title, link=f"/risk/actions?open={a.pk}", module="risk")


ACTIONS = Kind(
    "actions", "Corrective actions", CorrectiveAction, "risk.action.view", "risk.action.manage", series="grc_action",
    desc="Who fixes what by when. Implemented with evidence or a remediation reference; verified by someone other than the owners.",
    fields=[F("finding_id", "Finding", "fk", required=True, edit=False, options=lambda ctx: FINDINGS_REG.qs(ctx, FINDINGS).exclude(status__in=["closed"]),
              label_of=lambda f: f"{f.number} · {f.title}"), F("title", "Action", required=True, half=False), F("plan", "Plan", "textarea", half=False),
            USERF("owner_id", "Owner", required=True), F("due_on", "Due", "date", required=True), F("remediation_ref", "Remediation reference (ticket / change / task)")],
    columns=[("f", "Finding", lambda a: a.finding.number), ("owner", "Owner", lambda a: _n(a.owner)), ("due", "Due", lambda a: a.due_on.isoformat())],
    statuses={"planned": ["in_progress", "cancelled"], "in_progress": ["implemented"], "overdue": ["in_progress", "implemented"], "implemented": ["verified", "rejected"],
              "rejected": ["in_progress"]}, status_perm={"verified": "risk.action.approve", "rejected": "risk.action.approve", "in_progress": "risk.action.view",
                                                         "implemented": "risk.action.view"},
    reason_on=("rejected", "cancelled"), guard=core.action_guard, after=core.action_after, visible=_act_visible, on_create=_act_saved,
    can_edit=lambda ctx, a: a.status in ("planned", "in_progress", "overdue", "rejected"), filters=("status", "finding_id", "owner_id"), search=("title",),
    related=("finding", "owner"), ordering=("due_on",), event=_ev)


def _exc_saved(ctx, request, x, data, *rest):
    if x.expires_on <= x.starts_on:
        raise DomainError("The expiry is after the start.", code="validation_error", details={"expires_on": ["Before start."]})
    if not (x.requirement_id or x.control_id or x.policy_id or x.asset_id or x.vulnerability_id):
        raise DomainError("Say what the exception is from: requirement, control, policy, asset or vulnerability.", code="validation_error")


def _exc_guard(ctx, request, x, to, data):
    if to == "pending":
        raise DomainError("Use 'Submit for approval'.", code="use_submit", status_code=409)


EXCEPTIONS = Kind(
    "exceptions", "Exceptions", GrcException, "risk.exception.view", "risk.exception.create", series="grc_exception",
    desc="Temporary, justified exceptions with a compensating control — approved by someone else, and they expire unless explicitly renewed.",
    fields=[F("kind", "Kind", "select", required=True, options=ch(GrcException, "kind")), F("category", "Category", "select", options=ch(GrcException, "category")),
            F("title", "Exception", required=True, half=False), FK("requirement_id", "Requirement", Requirement), FK("control_id", "Control", Control),
            FK("policy_id", "Policy", Policy), FK("asset_id", "Security asset", SecurityAsset), FK("vulnerability_id", "Vulnerability", Vulnerability),
            F("reason", "Reason", "textarea", required=True), F("justification", "Business justification", "textarea", required=True),
            F("risk_level", "Risk", "select", required=True, options=ch(GrcException, "risk_level")),
            F("compensating_control", "Compensating control", "textarea", required=True, half=False), USERF("owner_id", "Owner", required=True),
            F("starts_on", "From", "date", required=True), F("expires_on", "Expires", "date", required=True),
            F("renewal_of_id", "Renews exception", "fk", options=org(GrcException, status__in=["approved", "expired"]), label_of=lambda x: f"{x.number} · {x.title}")],
    columns=[("kind", "Kind", lambda x: x.get_kind_display()), ("risk", "Risk", lambda x: x.get_risk_level_display()), ("exp", "Expires", lambda x: x.expires_on.isoformat()),
             ("by", "Approved by", lambda x: _n(x.approved_by))],
    statuses={"draft": ["pending"], "approved": ["revoked", "closed"], "expired": ["closed"]}, status_perm={"revoked": "risk.exception.approve"},
    reason_on=("revoked", "closed"), guard=_exc_guard, defaults=lambda ctx, request, data: {"requested_by": request.user},
    on_create=_exc_saved, on_edit=_exc_saved, can_edit=lambda ctx, x: x.status == "draft", filters=("status", "kind", "risk_level"), related=("owner",), event=_ev)


def _cert_guard(ctx, request, c, to, data):
    if to == "valid":
        if not (c.evidence_id and c.evidence.status == "accepted"):
            raise DomainError("A certification is 'valid' only with the accepted certificate / report as evidence.", code="evidence_required", status_code=409)
        if not (c.issued_on and c.expires_on) or c.expires_on < timezone.localdate():
            raise DomainError("Give the issue and a future expiry date.", code="validation_error")


CERTIFICATIONS = Kind(
    "certifications", "Certifications", Certification, "risk.compliance.view", "risk.compliance.edit", series="grc_cert",
    desc="Never shown as certified without a real, current certificate accepted as evidence.",
    fields=[F("title", "Certification", required=True), F("framework_id", "Standard / framework", "fk", required=True, options=org(Framework), label_of=lambda f: f.name),
            F("scope", "Scope", "textarea", required=True, half=False), F("issuer", "Issuer", required=True), F("certificate_number", "Certificate no."),
            F("issued_on", "Issued", "date"), F("expires_on", "Expires", "date"), FK("assessment_id", "Certification audit", Assessment),
            FK("evidence_id", "Certificate (evidence)", Evidence), USERF("owner_id", "Owner")],
    columns=[("fw", "Framework", lambda c: c.framework.code), ("issuer", "Issuer", lambda c: c.issuer), ("exp", "Expires", lambda c: c.expires_on.isoformat() if c.expires_on else None)],
    statuses={"planned": ["in_progress"], "in_progress": ["valid", "planned"], "valid": ["suspended", "expired", "withdrawn"], "suspended": ["valid", "withdrawn"],
              "expired": ["in_progress"]}, reason_on=("suspended", "withdrawn"), guard=_cert_guard, filters=("status", "framework_id"), related=("framework",), event=_ev)


# =====================================================================================================================
# SECURITY
# =====================================================================================================================
def _asset_saved(ctx, request, a, data, *rest):
    for s in a.secret_refs or []:
        if not isinstance(s, dict) or set(s) - {"name", "store", "rotated_on", "status", "owner"}:
            raise DomainError("Secret references hold only name, store, rotation date, status and owner — never the value.", code="validation_error",
                              details={"secret_refs": ["Values not allowed."]})
    crit_basis = {"data": a.data_classification, "internet_exposed": a.internet_exposed, "environment": a.environment,
                  "services": list(a.services.values_list("number", flat=True)) if a.pk else []}
    cfg = a.config or {}
    gaps = [k for k in ("mfa", "encryption", "backup", "logging") if cfg.get(k) in ("none", "partial")]
    a.security_status = "unknown" if not cfg else "at_risk" if (gaps and a.criticality in ("high", "critical")) or a.vulnerabilities.filter(
        severity="critical").exclude(status__in=["closed", "false_positive"]).exists() else "attention" if gaps else "ok"
    a.criticality_basis = crit_basis
    a.save(update_fields=["security_status", "criticality_basis", "updated_at"])


ASSETS = Kind(
    "assets", "Security assets", SecurityAsset, "risk.security.view", "risk.security.manage", series="grc_asset",
    desc="Computers, servers, applications, databases, APIs, cloud resources, networks, storage and domains — referencing the IT asset system. Secrets are "
         "recorded by name and rotation only.",
    fields=[F("title", "Asset", required=True), F("asset_type", "Type", "select", required=True, options=ch(SecurityAsset, "asset_type")),
            USERF("owner_id", "Business owner"), USERF("technical_owner_id", "Technical owner"), UNIT, LOC,
            F("environment", "Environment", "select", options=ch(SecurityAsset, "environment")), EXT("provider_id", "Provider (cloud / SaaS)"),
            F("external_ref", "IT / cloud inventory id"), F("criticality", "Criticality", "select", options=ch(SecurityAsset, "criticality")),
            F("data_classification", "Data classification", "select", options=ch(SecurityAsset, "data_classification")),
            F("internet_exposed", "Internet-exposed", "checkbox"), F("baseline", "Security baseline"),
            F("config", "Security configuration", "json", half=False, hint='{"mfa": "enforced", "encryption": "enforced", "backup": "tested", "logging": "enabled", "agent": "installed"}',
              sensitive="risk.security.manage"),
            F("config_source", "Configuration evidence source"), F("config_checked_on", "Configuration checked", "date"),
            F("secret_refs", "Secret references (no values)", "json", half=False, hint='[{"name": "payments-api-key", "store": "vault", "rotated_on": "2026-09-01"}]',
              sensitive="risk.investigation.view"),
            F("api", "API governance", "json", hint='{"auth": "oauth2", "rate_limited": true, "versioned": true, "logging": true}'),
            F("dependencies", "Depends on", "multiselect", options=multi(SecurityAsset, lambda a: f"{a.number} · {a.title}")),
            F("lifecycle", "Lifecycle", "select", options=ch(SecurityAsset, "lifecycle"))],
    columns=[("type", "Type", lambda a: a.get_asset_type_display()), ("env", "Env", lambda a: a.get_environment_display()), ("crit", "Criticality", lambda a: a.get_criticality_display()),
             ("data", "Data", lambda a: a.get_data_classification_display()), ("sec", "Security", lambda a: a.get_security_status_display()),
             ("vul", "Open vulns", lambda a: a.vulnerabilities.exclude(status__in=["closed", "false_positive"]).count())],
    on_create=_asset_saved, on_edit=_asset_saved, filters=("asset_type", "criticality", "environment", "security_status", "lifecycle"), search=("title", "external_ref"),
    related=("owner",), number_field="number", event=_ev, statuses=None)

DATA_ASSETS = Kind(
    "data", "Data assets", DataAsset, "risk.security.view", "risk.security.manage", series="grc_data",
    desc="What data Click holds, how it is classified and where. Discovery tools run only where authorized; nothing is scanned or exposed here.",
    fields=[F("title", "Data set", required=True), F("classification", "Classification", "select", required=True, options=ch(DataAsset, "classification")),
            F("personal_data", "Personal data", "checkbox"), F("financial_data", "Financial data", "checkbox"), F("credentials", "Credentials / secrets", "checkbox"),
            USERF("owner_id", "Data owner"), F("systems", "Systems", "multiselect", options=multi(SecurityAsset, lambda a: f"{a.number} · {a.title}")),
            F("location", "Storage location / region"), F("retention", "Retention"), F("handling", "Handling requirements", "textarea", half=False),
            F("discovered_by", "Identified by")],
    columns=[("cls", "Classification", lambda d: d.get_classification_display()), ("pd", "Personal", lambda d: d.personal_data), ("owner", "Owner", lambda d: _n(d.owner))],
    statuses={"active": ["retired"]}, reason_on=("retired",), filters=("classification", "personal_data", "status"), event=_ev)

THREATS = Kind(
    "threats", "Threats", Threat, "risk.security.view", "risk.security.manage", series="grc_threat",
    desc="Threat intelligence and observed threats. A signal is not an incident.",
    fields=[F("title", "Threat", required=True, half=False), F("source", "Source", required=True), F("actor", "Actor"), F("tactics", "Tactics / techniques"),
            F("targets", "Targets", "multiselect", options=multi(SecurityAsset, lambda a: f"{a.number} · {a.title}")),
            F("potential_impact", "Potential impact", "textarea"), F("likelihood", "Likelihood (1–5)", "int"),
            F("controls", "Mitigating controls", "multiselect", options=multi(Control, lambda c: f"{c.number} · {c.title}", domain="security")),
            F("detection", "Detection", "textarea"), F("response", "Response", "textarea"),
            F("risk_id", "Risk", "fk", options=lambda ctx: RISKS_QS(ctx), label_of=lambda r: f"{r.number} · {r.title}"), USERF("owner_id", "Owner")],
    columns=[("src", "Source", lambda t: t.source), ("lik", "Likelihood", lambda t: t.likelihood)],
    statuses={"monitoring": ["active", "retired"], "active": ["mitigated", "monitoring"], "mitigated": ["active", "retired"]}, reason_on=("retired",),
    filters=("status",), event=_ev)


def _vuln_saved(ctx, request, v, data, *rest):
    if v.due_on is None:
        v.due_on = core.vuln_defaults(v.organization, v.severity, v.discovered_on)
        v.save(update_fields=["due_on", "updated_at"])
    if v.severity == "critical" and v.owner_id:
        notify(v.owner, "grc.vulnerability", f"Critical vulnerability {v.number}", body=f"{v.title} on {v.asset.title}", link=f"/risk/vulnerabilities?open={v.pk}",
               module="risk", priority="high", dedupe_key=f"grc-vulc-{v.pk}")
    _asset_saved(ctx, request, v.asset, {})


VULNS = Kind(
    "vulnerabilities", "Vulnerabilities", Vulnerability, "risk.vulnerability.view", "risk.vulnerability.manage", create_perm="risk.vulnerability.create", series="grc_vuln",
    desc="Discovery → validation → prioritization → assignment → remediation → verification → closure. Technology executes the fix; Security governs the risk.",
    fields=[F("title", "Vulnerability", required=True, half=False), FK("asset_id", "Asset", SecurityAsset, required=True),
            F("severity", "Severity", "select", required=True, options=ch(Vulnerability, "severity")), F("cvss", "CVSS", "number"),
            F("priority", "Organizational priority", "select", options=ch(Vulnerability, "priority")), F("source", "Discovered by", "select", required=True,
                                                                                                      options=ch(Vulnerability, "source")),
            F("reference", "CVE / advisory"), F("component", "Affected component"), F("technical_details", "Technical details", "textarea", half=False,
                                                                                       sensitive="risk.vulnerability.manage"),
            F("remediation", "Remediation", "textarea", half=False), USERF("owner_id", "Remediation owner"), F("remediation_ref", "Change / ticket reference"),
            FK("assessment_id", "From assessment", Assessment), F("discovered_on", "Discovered", "date", required=True), F("due_on", "Due (blank = SLA)", "date")],
    columns=[("asset", "Asset", lambda v: v.asset.title), ("sev", "Severity", lambda v: v.get_severity_display()), ("ref", "CVE", lambda v: v.reference or None),
             ("owner", "Owner", lambda v: _n(v.owner)), ("due", "Due", lambda v: v.due_on.isoformat() if v.due_on else None)],
    statuses={"discovered": ["validated", "false_positive"], "validated": ["prioritized", "false_positive"], "prioritized": ["assigned"], "assigned": ["remediating"],
              "remediating": ["verification"], "verification": ["closed", "remediating"], "closed": ["remediating"], "exception": ["remediating"]},
    reason_on=("false_positive", "remediating"), guard=core.vuln_guard, on_create=_vuln_saved, on_edit=_vuln_saved,
    status_perm={"remediating": "risk.vulnerability.view", "verification": "risk.vulnerability.view"},
    visible=lambda ctx, qs: qs if ctx.has("risk.vulnerability.view") else qs.filter(owner_id=ctx.user.pk),
    can_edit=lambda ctx, v: v.status not in ("closed", "false_positive"), filters=("status", "severity", "asset_id", "owner_id", "source"),
    search=("title", "reference", "component"), related=("asset", "owner"), event=_ev)


def _alert_guard(ctx, request, a, to, data):
    if to == "escalated":
        raise DomainError("Use 'Open incident' — it links the alert to a new or existing incident.", code="use_escalate", status_code=409)


ALERTS = Kind(
    "alerts", "Security alerts", SecurityAlert, "risk.alert.view", "risk.alert.manage", series="grc_alert",
    desc="Signals from SIEM, endpoint, scanners, identity, cloud and application monitoring. Not every alert is an incident.",
    fields=[F("title", "Alert", required=True, half=False), F("source", "Source", required=True), F("external_id", "Source alert id"),
            F("severity", "Severity", "select", required=True, options=ch(SecurityAlert, "severity")), FK("asset_id", "Asset", SecurityAsset),
            F("detected_at", "Detected", "datetime", required=True), USERF("owner_id", "Analyst"), F("investigation", "Investigation notes", "textarea", half=False,
                                                                                                    sensitive="risk.investigation.view")],
    columns=[("src", "Source", lambda a: a.source), ("sev", "Severity", lambda a: a.get_severity_display()), ("at", "Detected", lambda a: a.detected_at.isoformat()),
             ("inc", "Incident", lambda a: a.incident.number if a.incident_id else None)],
    statuses={"new": ["investigating", "benign"], "investigating": ["benign", "closed", "escalated"], "benign": ["investigating"]}, reason_on=("benign", "closed"),
    guard=_alert_guard, filters=("status", "severity", "source"), related=("asset", "incident"), ordering=("-detected_at",), event=_ev)


def _inc_visible(ctx, qs):
    return qs.filter(pk__in=core.visible_incidents(ctx).values("pk"))


INCIDENTS = Kind(
    "incidents", "Security incidents", SecurityIncident, "risk.incident.view", "risk.incident.manage", create_perm="risk.incident.create", series="grc_incident",
    desc="Detection → triage → classification → containment → investigation → eradication → recovery → verification → closure → lessons learned.",
    fields=[F("title", "Incident", required=True, half=False), F("incident_type", "Type", "select", required=True, options=ch(SecurityIncident, "incident_type")),
            F("detected_at", "Detected", "datetime", required=True), F("detection_source", "Detection source", required=True),
            F("severity", "Severity", "select", required=True, options=ch(SecurityIncident, "severity")), F("impact", "Impact", "textarea", half=False),
            F("assets", "Affected assets", "multiselect", options=multi(SecurityAsset, lambda a: f"{a.number} · {a.title}")), F("affected_systems", "Affected systems"),
            USERF("commander_id", "Incident commander"), F("response_team", "Response team (roles needed)", "json", half=False,
                                                           hint='[{"role": "security_lead", "user_id": "…"}, {"role": "privacy", "user_id": "…"}]'),
            F("indicators", "Indicators (IOCs)", "textarea", half=False, sensitive="risk.investigation.view"),
            F("investigation_notes", "Investigation notes", "textarea", half=False, sensitive="risk.investigation.view"),
            F("root_cause", "Root cause", "textarea", half=False, create=False), F("recovery", "Recovery", "textarea", half=False, create=False),
            F("lessons", "Lessons learned", "textarea", half=False, create=False), F("personal_data_possible", "Personal data may be involved", "checkbox"),
            F("privacy_assessment", "Privacy assessment (human decision)", "json", create=False, hint='{"by": "…", "outcome": "not_reportable|assess_further|notify", "note": "…"}'),
            F("legal_impact", "Potential legal impact", "checkbox"), F("legal_review", "Legal review", "json", create=False, hint='{"by": "…", "outcome": "…", "note": "…"}'),
            CLASSF],
    columns=[("type", "Type", lambda i: i.get_incident_type_display()), ("sev", "Severity", lambda i: i.get_severity_display()),
             ("at", "Detected", lambda i: i.detected_at.isoformat()), ("cmd", "Commander", lambda i: _n(i.commander))],
    statuses=core.INCIDENT_FLOW, reason_on=("closed",), status_perm={"closed": "risk.incident.manage"}, guard=core.incident_guard, after=core.incident_after,
    on_create=core.incident_saved, on_edit=core.incident_saved, visible=_inc_visible,
    can_edit=lambda ctx, i: i.status not in ("lessons",) and (ctx.has("risk.incident.manage") or ctx.user.pk == i.commander_id),
    filters=("status", "severity", "incident_type"), search=("title", "detection_source"), related=("commander",), ordering=("-detected_at",), event=_ev)


# =====================================================================================================================
# THIRD PARTIES
# =====================================================================================================================
def _tp_saved(ctx, request, t, data, *rest):
    if t.relationship_id and t.relationship.external_id != t.external_id:
        raise DomainError("The relationship belongs to another organization.", code="validation_error")
    core.rate_third_party(t)


def _tp_guard(ctx, request, t, to, data):
    if to in ("approved", "conditional"):
        if not t.assessments.filter(status="completed").exists() and t.criticality in ("high", "critical"):
            raise DomainError("A high or critical third party needs a completed assessment before approval.", code="assessment_required", status_code=409)
        if t.rating in ("high", "critical") and not ctx.has("risk.third_party.approve"):
            raise DomainError("Approving a high-risk third party needs the risk approver.", code="forbidden", status_code=403)
        if ctx.user.pk == t.owner_id and t.rating in ("high", "critical"):
            raise DomainError("The relationship owner can't approve their own high-risk third party.", code="sod", status_code=403)
    if to == "restricted":
        if not str(data.get("reason") or "").strip():
            raise DomainError("Record the Legal / Procurement / business decision behind the restriction.", code="validation_error")


THIRD_PARTIES = Kind(
    "third-parties", "Third-party risk", ThirdParty, "risk.third_party.view", "risk.third_party.manage", series="grc_tpr",
    desc="Risk profiles for partners, suppliers, vendors, cloud and payment providers — by category. Partners & Suppliers owns the relationship; Legal owns the "
         "contract; this never ends a relationship automatically.",
    fields=[EXT("external_id", "Organization", required=True, edit=False), F("relationship_id", "Relationship (Partners & Suppliers)", "fk",
                                                                                options=lambda ctx: _imp("apps.relationships.models", "Relationship").objects.filter(
                                                                                    organization=ctx.organization).select_related("external"),
                                                                                label_of=lambda r: f"{r.external.legal_name} ({r.get_kind_display()})"),
            F("profile", "Risk profile", "select", required=True, options=ch(ThirdParty, "profile")), F("service_type", "Service type (for concentration)"),
            F("services", "Services", "textarea"), F("criticality", "Criticality", "select", options=ch(ThirdParty, "criticality")),
            F("data_access", "Most sensitive data accessed", "select", options=ch(ThirdParty, "data_access")), F("personal_data", "Personal data", "checkbox"),
            F("system_access", "Access to Click systems", "checkbox"), F("geography", "Geographic exposure"), F("share_pct", "Share of service type (%)", "int"),
            CONTRACT(), CONTRACT("dpa_id", "Data processing agreement (Legal)"),
            F("contract_terms", "Contract terms check", "json", hint='{"sla": true, "security_clauses": true, "audit_rights": false, "insurance": true}'),
            F("requirements", "Compliance requirements", "multiselect", options=multi(Requirement, lambda r: f"{r.number} · {r.title}")),
            USERF("owner_id", "Relationship risk owner"), F("review_on", "Next review", "date")],
    columns=[("prof", "Profile", lambda t: t.get_profile_display()), ("crit", "Criticality", lambda t: t.get_criticality_display()),
             ("rating", "Rating", lambda t: t.get_rating_display() or None), ("rec", "Recommendation", lambda t: t.get_recommendation_display() or None),
             ("rev", "Review", lambda t: t.review_on.isoformat() if t.review_on else None)],
    statuses={"due_diligence": ["assessment"], "assessment": ["approved", "conditional", "remediation"], "remediation": ["assessment", "conditional", "restricted"],
              "conditional": ["approved", "remediation", "review", "restricted"], "approved": ["review"], "review": ["approved", "conditional", "remediation", "restricted"],
              "restricted": ["review", "offboarded"]},
    reason_on=("restricted", "offboarded", "conditional"), guard=_tp_guard, on_create=_tp_saved, on_edit=_tp_saved,
    detail=lambda ctx, t: {"rating": t.rating_basis, "criteria": core.criteria(t.profile)},
    filters=("status", "profile", "rating", "criticality"), search=("external__legal_name", "services", "service_type"), related=("external",), event=_ev)


# =====================================================================================================================
# BUSINESS CONTINUITY
# =====================================================================================================================
def _svc_guard(ctx, request, s, to, data):
    if to == "approved":
        missing = [k for k, v in (("owner", s.owner_id), ("RTO", s.rto_hours), ("RPO", s.rpo_hours), ("impact ratings", s.impact)) if not v]
        if missing:
            raise DomainError("Complete the BIA: " + ", ".join(missing) + ".", code="incomplete", status_code=409)
        if ctx.user.pk == s.owner_id:
            raise DomainError("Someone other than the service owner approves the BIA.", code="sod", status_code=403)


SERVICES = Kind(
    "services", "Critical services & BIA", CriticalService, "risk.continuity.view", "risk.continuity.manage", series="grc_service",
    desc="Critical processes and services with owners, impacts, recovery objectives (RTO / RPO / MTD), dependencies and alternate procedures.",
    fields=[F("title", "Service / process", required=True), USERF("owner_id", "Owner"), UNIT, F("criticality", "Criticality", "select", options=ch(CriticalService, "criticality")),
            F("impact", "Impact (1–5 each)", "json", hint='{"financial": 4, "operational": 5, "customer": 5, "regulatory": 3, "reputation": 4}'),
            F("rto_hours", "RTO (hours)", "number"), F("rpo_hours", "RPO (hours)", "number"), F("mtd_hours", "Maximum tolerable downtime (hours)", "number"),
            F("systems", "Systems", "multiselect", options=multi(SecurityAsset, lambda a: f"{a.number} · {a.title}")),
            F("third_parties", "Third parties", "multiselect", options=multi(ThirdParty, lambda t: t.title)),
            F("process_id", "Process (Operations)", "fk", options=lambda ctx: _imp("apps.operations.models", "Process").objects.filter(organization=ctx.organization),
              label_of=lambda p: p.name), F("alternate", "Alternate procedures", "textarea", half=False), F("bia_on", "BIA date", "date"), F("review_on", "Review", "date")],
    columns=[("crit", "Criticality", lambda s: s.get_criticality_display()), ("rto", "RTO h", lambda s: str(s.rto_hours) if s.rto_hours is not None else None),
             ("rpo", "RPO h", lambda s: str(s.rpo_hours) if s.rpo_hours is not None else None), ("plans", "Plans", lambda s: s.plans.count())],
    statuses={"draft": ["approved"], "approved": ["draft", "retired"]}, status_perm={"approved": "risk.continuity.approve"}, guard=_svc_guard,
    filters=("status", "criticality"), event=_ev)


def _plan_guard(ctx, request, p, to, data):
    if to == "approved":
        if not p.steps or not p.owner_id:
            raise DomainError("A plan needs an owner and recovery steps.", code="incomplete", status_code=409)
        if ctx.user.pk == p.owner_id:
            raise DomainError("Someone other than the plan owner approves it.", code="sod", status_code=403)
        p.approved_by = ctx.user


PLANS = Kind(
    "plans", "Continuity & DR plans", ContinuityPlan, "risk.continuity.view", "risk.continuity.manage", series="grc_plan",
    desc="Scenario, response, team, contacts, systems, communication and recovery steps. Technology executes technical recovery; this governs readiness.",
    fields=[F("kind", "Kind", "select", required=True, options=ch(ContinuityPlan, "kind")), F("title", "Plan", required=True),
            FK("service_id", "Critical service", CriticalService), FK("system_id", "System (DR)", SecurityAsset), F("scenario", "Scenario", "textarea", required=True, half=False),
            F("response", "Response", "textarea", half=False), F("team", "Team", "json", hint='[{"role": "lead", "name": "…"}]'), F("contacts", "Contacts", "json"),
            F("communication", "Communication plan", "textarea"), F("steps", "Recovery steps (one per line)", "list", half=False), F("backup", "Backup (DR)"),
            F("rto_hours", "RTO (hours)", "number"), F("rpo_hours", "RPO (hours)", "number"), USERF("owner_id", "Owner"), F("review_on", "Review", "date")],
    columns=[("kind", "Kind", lambda p: p.get_kind_display()), ("svc", "Service", lambda p: p.service.title if p.service_id else None),
             ("tested", "Last test", lambda p: p.last_tested_on.isoformat() if p.last_tested_on else None), ("res", "Result", lambda p: p.last_result or None)],
    statuses={"draft": ["review"], "review": ["approved", "draft"], "approved": ["draft", "retired"]}, status_perm={"approved": "risk.continuity.approve"},
    guard=_plan_guard, filters=("status", "kind"), event=_ev)


def _rt_guard(ctx, request, t, to, data):
    if to == "performed":
        if not t.result:
            raise DomainError("Record the result.", code="validation_error", details={"result": ["Required."]})
        if t.result != "pass" and not t.failures.strip():
            raise DomainError("Describe what failed.", code="validation_error", details={"failures": ["Required."]})
        t.performed_on = t.performed_on or timezone.localdate()
    if to == "closed" and t.findings.exclude(status__in=["closed", "risk_accepted"]).exists():
        raise DomainError("Close the findings from this test (and retest) first.", code="findings_open", status_code=409)


def _rt_after(ctx, request, t, from_, to, data):
    if to != "performed":
        return
    p = t.plan
    ContinuityPlan.objects.filter(pk=p.pk).update(last_tested_on=t.performed_on, last_result=t.result)
    if t.result in ("fail", "partial"):
        f = Finding.objects.create(organization=t.organization, number=core.num(t.organization, "grc_finding"), title=f"Recovery test {t.number} {t.get_result_display().lower()}",
                                   description=t.failures, source="recovery_test", severity="high" if t.result == "fail" else "medium", domain="continuity",
                                   recovery_test=t, owner=p.owner, due_on=timezone.localdate() + timezone.timedelta(days=30))
        _ev(f, "created", "", "open", request.user, f"From recovery test {t.number}")


RTESTS = Kind(
    "recovery-tests", "Recovery tests", RecoveryTest, "risk.continuity.view", "risk.continuity.manage", series="grc_rtest", title_field="title",
    desc="Planned tests with scenario, scope and participants. Failures raise findings with corrective actions; a retest closes the loop.",
    fields=[FK("plan_id", "Plan", ContinuityPlan, required=True, edit=False), F("kind", "Kind", "select", options=ch(RecoveryTest, "kind")),
            F("planned_on", "Planned", "date", required=True), F("scenario", "Scenario", "textarea", required=True, half=False), F("scope", "Scope", "textarea"),
            F("participants", "Participants", "list"), F("achieved_rto_hours", "Achieved RTO (h)", "number"), F("achieved_rpo_hours", "Achieved RPO (h)", "number"),
            F("result", "Result", "select", options=ch(RecoveryTest, "result")), F("failures", "Failures", "textarea", half=False), USERF("lead_id", "Lead"),
            F("retest_of_id", "Retest of", "fk", options=org(RecoveryTest), label_of=lambda t: t.number)],
    columns=[("plan", "Plan", lambda t: t.plan.number), ("on", "Planned", lambda t: t.planned_on.isoformat()), ("res", "Result", lambda t: t.get_result_display() or None)],
    statuses={"planned": ["performed", "cancelled"], "performed": ["closed"]}, reason_on=("cancelled",), guard=_rt_guard, after=_rt_after,
    filters=("status", "result", "plan_id"), related=("plan",), event=_ev)

def _crisis_guard(c, to):
    if to == "closed" and not c.lessons.strip():
        raise DomainError("Record the lessons learned before closing.", code="validation_error")
    if to == "closed":
        c.ended_at = c.ended_at or timezone.now()


CRISES = Kind(
    "crises", "Crisis management", Crisis, "risk.crisis.view", "risk.crisis.manage", series="grc_crisis",
    desc="Crisis records: event, commander, team, communications, decisions, actions, recovery and lessons learned.",
    fields=[F("title", "Crisis", required=True, half=False), F("event", "Event", "textarea", required=True, half=False),
            F("severity", "Severity", "select", required=True, options=ch(Crisis, "severity")), USERF("commander_id", "Commander", required=True),
            F("team", "Team", "json"), F("communications", "Communications", "json"), F("decisions", "Decisions", "json"), F("actions", "Actions", "json"),
            F("services", "Services affected", "multiselect", options=multi(CriticalService, lambda s: f"{s.number} · {s.title}")),
            F("incident_id", "Security incident", "fk", options=lambda ctx: core.visible_incidents(ctx), label_of=lambda i: f"{i.number} · {i.title}"),
            F("started_at", "Started", "datetime", required=True), F("recovery", "Recovery", "textarea"), F("lessons", "Lessons learned", "textarea")],
    columns=[("sev", "Severity", lambda c: c.get_severity_display()), ("cmd", "Commander", lambda c: _n(c.commander)), ("at", "Started", lambda c: c.started_at.isoformat())],
    statuses={"active": ["stabilized"], "stabilized": ["recovered", "active"], "recovered": ["closed"]}, guard=lambda ctx, request, c, to, data: _crisis_guard(c, to),
    filters=("status", "severity"), event=_ev)


# =====================================================================================================================
# GOVERNANCE
# =====================================================================================================================
COMMITTEES = Kind(
    "committees", "Committees", Committee, "risk.governance.view", "risk.governance.manage", title_field="name", number_field="code",
    fields=[F("code", "Code", required=True, edit=False), F("name", "Name", required=True), F("kind", "Kind", "select", required=True, options=ch(Committee, "kind")),
            USERF("chair_id", "Chair"), F("members", "Members", "multiselect", options=lambda ctx: [(str(a.user_id), a.user.full_name or a.user.email) for a in _imp(
                "apps.access.models", "OSAccount").objects.filter(organization=ctx.organization, kind="employee").select_related("user")[:400]]),
            F("charter", "Charter", "textarea", half=False), F("cadence", "Cadence"), F("is_active", "Active", "checkbox")],
    columns=[("kind", "Kind", lambda c: c.get_kind_display()), ("chair", "Chair", lambda c: _n(c.chair)), ("cad", "Cadence", lambda c: c.cadence or None)],
    filters=(), search=("name", "code"), ordering=("name",), event=_ev)

MEETINGS = Kind(
    "meetings", "Committee meetings", GovMeeting, "risk.governance.view", "risk.governance.manage", series="grc_meeting", title_field="title",
    fields=[F("committee_id", "Committee", "fk", required=True, options=org(Committee, is_active=True), label_of=lambda c: c.name), F("held_on", "Date", "date", required=True),
            F("agenda", "Agenda", "list", half=False), F("minutes", "Minutes", "textarea", half=False),
            F("actions", "Actions", "json", half=False, hint='[{"action": "…", "owner": "…", "due": "2027-01-31"}]')],
    columns=[("c", "Committee", lambda m: m.committee.name), ("on", "Date", lambda m: m.held_on.isoformat())],
    statuses={"planned": ["held"], "held": ["approved"]}, filters=("status", "committee_id"), related=("committee",), ordering=("-held_on",), event=_ev)


def _dec_guard(ctx, request, d, to, data):
    if to == "decided":
        if not d.decision.strip() or not d.decision_maker_id:
            raise DomainError("Record the decision and who made it.", code="validation_error")


DECISIONS = Kind(
    "decisions", "Decision register", Decision, "risk.governance.view", "risk.governance.manage", series="grc_decision",
    desc="Important governance decisions: context, options, decision, decision maker, approval and actions.",
    fields=[F("title", "Decision", required=True, half=False), F("decided_on", "Date", "date", required=True), F("context", "Context", "textarea", required=True, half=False),
            F("options", "Options considered", "list", half=False), F("decision", "Decision", "textarea", half=False), USERF("decision_maker_id", "Decision maker"),
            F("committee_id", "Committee", "fk", options=org(Committee), label_of=lambda c: c.name), F("meeting_id", "Meeting", "fk", options=org(GovMeeting),
                                                                                                   label_of=lambda m: m.title),
            F("risk_id", "Risk", "fk", options=lambda ctx: RISKS_QS(ctx), label_of=lambda r: f"{r.number} · {r.title}"), FK("policy_id", "Policy", Policy),
            F("actions", "Actions", "json", half=False)],
    columns=[("on", "Date", lambda d: d.decided_on.isoformat()), ("by", "Decision maker", lambda d: _n(d.decision_maker))],
    statuses={"proposed": ["decided"], "decided": ["superseded"]}, reason_on=("superseded",), guard=_dec_guard, filters=("status",), event=_ev)


def _aw_guard(ctx, request, a, to, data):
    if to == "authorized":
        if a.kind != "phishing":
            raise DomainError("Only phishing simulations need authorization.", code="invalid_state", status_code=409)
        if not a.authorization.strip() or ctx.user.pk == a.owner_id:
            raise DomainError("Record the written authorization; someone other than the campaign owner authorizes.", code="sod", status_code=403)
        a.authorized_by = ctx.user
    if to == "running" and a.kind == "phishing" and a.status != "authorized":
        raise DomainError("A phishing simulation needs authorization first.", code="unauthorized_test", status_code=409)


AWARENESS = Kind(
    "awareness", "Security awareness", Awareness, "risk.governance.view", "risk.governance.manage", series="grc_awareness",
    desc="Security and privacy training (People & HR learning), authorized phishing simulations and policy acknowledgment campaigns. Results are aggregate.",
    fields=[F("title", "Campaign", required=True), F("kind", "Kind", "select", required=True, options=ch(Awareness, "kind")), F("audience", "Audience"),
            FK("policy_id", "Policy", Policy), F("learning_ref", "Course (People & HR learning)"), F("authorization", "Authorization (phishing)", "textarea", half=False),
            F("starts_on", "Starts", "date", required=True), F("ends_on", "Ends", "date"), F("targeted", "People targeted", "int"), F("completed", "Completed", "int"),
            F("failed", "Clicked (simulations)", "int"), F("exceptions", "Exceptions", "textarea"), USERF("owner_id", "Owner")],
    columns=[("kind", "Kind", lambda a: a.get_kind_display()), ("done", "Completion", lambda a: f"{round(100 * a.completed / a.targeted)}%" if a.targeted else None)],
    statuses={"planned": ["authorized", "running", "cancelled"], "authorized": ["running", "cancelled"], "running": ["completed"]}, reason_on=("cancelled",),
    guard=_aw_guard, filters=("status", "kind"), event=_ev)


REGISTRY = Registry("risk", [RISKS, TREATMENTS, ACCEPTANCES, APPETITE, KRIS, CATEGORIES, FRAMEWORKS, REQUIREMENTS, OBLIGATIONS, POLICIES, CONTROLS, TESTS,
                             EVIDENCE, ASSESSMENTS, FINDINGS, ACTIONS, EXCEPTIONS, CERTIFICATIONS, ASSETS, DATA_ASSETS, THREATS, VULNS, ALERTS, INCIDENTS,
                             THIRD_PARTIES, SERVICES, PLANS, RTESTS, CRISES, COMMITTEES, MEETINGS, DECISIONS, AWARENESS], event_model=GEvent)
RISKS_REG = FINDINGS_REG = REGISTRY
