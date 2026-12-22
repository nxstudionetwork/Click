"""Legal registers (see apps.access.registers): contracts, requests, obligations, matters and the legal library, with
visibility by scope + involvement + classification and the module's rules as guards."""

from __future__ import annotations

from dataclasses import replace

from django.db.models import Q
from django.utils import timezone

from apps.access.registers import F, Kind, Registry
from apps.core.api.exceptions import DomainError
from apps.workspace.notify import notify

from . import core
from .models import (Clause, Communication, Contract, ContractType, CounselFirm, Deadline, Engagement, LegalAsset, LegalEntity, LegalHold, LegalRequest, LEvent,
                     Matter, NegotiationPoint, Obligation, Signatory, Template)


def _n(u):
    return (u.full_name or u.email) if u else None


def ch(model, name):
    return model._meta.get_field(name).choices


def org(model, **kw):
    return lambda ctx: model.objects.filter(organization=ctx.organization, **kw)


def _ev(obj, kind, from_, to, actor, reason):
    oid = getattr(obj, "organization_id", None) or obj.contract.organization_id
    LEvent.objects.create(organization_id=oid, record_type=type(obj).__name__.lower(), record_id=str(obj.pk), kind=kind, from_status=from_ or "",
                          to_status=to or "", reason=reason or "", actor=actor if getattr(actor, "pk", None) else None)


def _imp(path, name):
    return getattr(__import__(path, fromlist=[name]), name)


USERF = lambda name, label, **kw: F(name, label, "user", **kw)  # noqa: E731
EXT = lambda name="counterparty_id", label="Counterparty (organization master)", **kw: F(  # noqa: E731
    name, label, "fk", options=lambda ctx: _imp("apps.relationships.models", "ExternalOrganization").objects.filter(organization=ctx.organization),
    label_of=lambda e: e.legal_name, **kw)
UNIT = F("org_unit_id", "Business unit", "fk", options=lambda ctx: _imp("apps.organization.models", "OrgUnit").objects.filter(organization=ctx.organization),
         label_of=lambda u: u.name)
TYPEF = F("contract_type_id", "Contract type", "fk", required=True, options=org(ContractType, is_active=True), label_of=lambda t: t.name)
CONTRACT_FK = F("contract_id", "Contract", "fk", required=True, edit=False, options=lambda ctx: core.visible_contracts(ctx).exclude(status__in=["archived"]),
                label_of=lambda c: f"{c.number} · {c.title}")


def contract_of(ctx, data, manage=True):
    c = core.visible_contracts(ctx).filter(pk=data.get("contract_id")).first() if data.get("contract_id") else None
    if c is None:
        raise DomainError("Choose a contract you can see.", code="validation_error", details={"contract_id": ["Required."]})
    if manage:
        core.require_manage(ctx, c)
    return c


# --- contracts --------------------------------------------------------------------------------------------------------
def _contract_defaults(ctx, request, data):
    t = ContractType.objects.filter(organization=ctx.organization, pk=data.get("contract_type_id")).first()
    out = {"requested_by": request.user}
    if not data.get("owner_id"):
        out["owner"] = request.user
    if not data.get("org_unit_id") and ctx.employee:
        out["org_unit"] = ctx.employee.org_unit
    if t and data.get("notice_days") in (None, ""):
        out["notice_days"] = t.default_notice_days
    if not data.get("legal_entity_id"):  # one active Click entity → it's the contracting entity unless someone picks another
        ents = list(LegalEntity.objects.filter(organization=ctx.organization, status="active")[:2])
        if len(ents) == 1:
            out["legal_entity"] = ents[0]
    return out


def _contract_saved(ctx, request, c, data, *rest):
    if c.starts_on and c.ends_on and c.ends_on < c.starts_on:
        raise DomainError("The end date is before the start.", code="validation_error", details={"ends_on": ["Before start."]})
    if c.counterparty_id is None and not c.counterparty_name:
        raise DomainError("Choose the counterparty from the organization master, or name it.", code="validation_error", details={"counterparty_id": ["Required."]})
    core.assess(c)


def _contract_guard(ctx, request, c, to, data):
    if to in ("cancelled", "archived"):
        core.require_not_on_hold(c.organization, "legal.contract", c.pk)
    if to == "archived" and c.status in core.LIVE:
        raise DomainError("A live contract can't be archived.", code="invalid_state", status_code=409)


CONTRACT_FLOW = {"draft": ["review", "cancelled"], "review": ["draft", "negotiation", "cancelled"], "negotiation": ["review", "cancelled"],
                 "pending_signature": ["negotiation"], "expired": ["archived"], "terminated": ["archived"], "superseded": ["archived"], "cancelled": ["archived"]}

CONTRACTS = Kind(
    "contracts", "Contracts", Contract, "legal.contract.view", "legal.contract.edit", create_perm="legal.contract.create", series="legal_contract",
    desc="One record per legal agreement: parties, dates, renewal and notice, value reference, risk, classification, versions, sign-offs and signatures.",
    fields=[F("title", "Contract title", required=True, half=False), TYPEF, F("legal_entity_id", "Click legal entity", "fk", options=org(LegalEntity, status="active"),
                                                                             label_of=lambda e: e.legal_name),
            EXT(), F("counterparty_name", "…or counterparty name (not yet in the master)"),
            F("relationship_id", "Relationship (Partners & Suppliers)", "fk", options=lambda ctx: _imp("apps.relationships.models", "Relationship").objects.filter(
                organization=ctx.organization).select_related("external"), label_of=lambda r: f"{r.external.legal_name} ({r.get_kind_display()})"),
            F("purpose", "Purpose / business requirement", "textarea", half=False), UNIT, USERF("owner_id", "Contract manager"), USERF("business_owner_id", "Business owner"),
            USERF("legal_owner_id", "Legal owner"), F("effective_on", "Effective date", "date"), F("starts_on", "Start date", "date"), F("ends_on", "End / expiry date", "date"),
            F("renewal_type", "Renewal", "select", options=ch(Contract, "renewal_type")), F("notice_days", "Termination / renewal notice (days)", "int"),
            F("non_renewal_penalty", "Penalty for non-renewal", "checkbox"), F("governing_law", "Governing law"), F("jurisdiction", "Jurisdiction / courts"),
            F("currency", "Currency"), F("value", "Contract value (reference)", "money", sensitive="legal.contract.edit"), F("payment_terms", "Payment terms (reference)"),
            F("liability_cap", "Liability cap"), F("non_standard", "Contains non-standard clauses", "checkbox"),
            F("data_processing", "Personal data processed or shared", "checkbox"),
            F("classification", "Confidentiality", "select", options=ch(Contract, "classification")), F("priority", "Priority", "select", options=ch(Contract, "priority")),
            F("procurement_contract_id", "Procurement contract (commercial terms)", "fk", options=lambda ctx: _imp("apps.procurement.models", "ProcurementContract").objects.filter(
                organization=ctx.organization), label_of=lambda x: f"{x.number} · {x.title}"),
            F("account_id", "Customer account (Sales)", "fk", options=lambda ctx: _imp("apps.sales.models", "Account").objects.filter(organization=ctx.organization)
              .select_related("external"), label_of=lambda a: a.external.legal_name),
            F("project_id", "Project", "fk", options=lambda ctx: _imp("apps.projects.core", "visible_projects")(ctx), label_of=lambda p: f"{p.number} · {p.title}"),
            F("is_historical", "Historical contract (signed before this system)", "checkbox", create=True, edit=False)],
    columns=[("type", "Type", lambda c: c.contract_type.name), ("party", "Counterparty", lambda c: c.party), ("end", "Expires", lambda c: c.ends_on.isoformat() if c.ends_on else None),
             ("risk", "Risk", lambda c: c.get_risk_level_display()), ("owner", "Manager", lambda c: _n(c.owner))],
    statuses=CONTRACT_FLOW, reason_on=("cancelled", "draft", "negotiation"), guard=_contract_guard, visible=lambda ctx, qs: qs.filter(
        pk__in=core.visible_contracts(ctx).values("pk")), defaults=_contract_defaults, on_create=_contract_saved, on_edit=_contract_saved,
    can_edit=lambda ctx, c: c.status in core.EDITABLE and core.can_manage(ctx, c),
    search=("title", "counterparty_name", "counterparty__legal_name", "purpose"), filters=("status", "contract_type_id", "risk_level", "classification"),
    related=("contract_type", "counterparty", "owner"), event=_ev, ordering=("-created_at",))


# --- requests ---------------------------------------------------------------------------------------------------------
def _request_visible(ctx, qs):
    mine = Q(requester_id=ctx.user.pk) | Q(assignee_id=ctx.user.pk)
    if not ctx.has("legal.request.manage"):
        return qs.filter(mine)
    cond = (ctx.scope("legal.request.manage").q(organization=None, unit="org_unit", owner="assignee") or Q(pk__isnull=False)) | mine
    if not ctx.has("legal.privileged.view"):
        cond &= ~Q(classification="privileged") | mine
    return qs.filter(cond)


def _request_guard(ctx, request, r, to, data):
    if to in ("assigned", "in_review", "external_counsel", "resolved", "rejected", "triage", "waiting_info", "closed") and not ctx.has("legal.request.manage"):
        if not (to == "closed" and r.requester_id == ctx.user.pk and r.status == "resolved"):
            raise DomainError("Only Legal triages and progresses requests.", code="forbidden", status_code=403)
    if to == "assigned" and not r.assignee_id:
        r.assignee = ctx.user
    if to == "resolved" and not (r.resolution or data.get("reason")):
        raise DomainError("Record the outcome.", code="validation_error", details={"reason": ["Required."]})
    if to == "resolved" and not r.resolution:
        r.resolution = str(data.get("reason"))[:2000]


def _request_after(ctx, request, r, from_, to, data):
    if to in ("waiting_info", "resolved", "rejected") and r.requester_id and r.requester_id != ctx.user.pk:
        notify(r.requester, "legal.request", f"{r.number}: {r.get_status_display()}", body=data.get("reason") or r.title, link=f"/legal/requests?open={r.pk}",
               module="legal")


REQUESTS = Kind(
    "requests", "Legal requests", LegalRequest, "legal.request.create", "legal.request.create", series="legal_request",
    desc="One front door for Legal: contracts, reviews, NDAs, advice, disputes, privacy, employment and regulatory questions.",
    fields=[F("kind", "What do you need?", "select", required=True, options=ch(LegalRequest, "kind")), F("title", "Summary", required=True, half=False),
            F("description", "Issue / purpose / business requirement", "textarea", half=False, required=True), replace(TYPEF, required=False),
            EXT(), F("counterparty_name", "…or counterparty name"), F("expected_value", "Expected value", "money"), F("needed_by", "Needed by", "date"),
            F("duration_months", "Duration (months)", "int"), F("key_terms", "Key terms", "textarea"), F("business_impact", "Business impact", "textarea"),
            F("requested_outcome", "Requested outcome", "textarea"), F("priority", "Urgency", "select", options=ch(LegalRequest, "priority")),
            F("classification", "Confidentiality", "select", options=ch(LegalRequest, "classification")),
            F("related_project_id", "Related project", "fk", options=lambda ctx: _imp("apps.projects.core", "visible_projects")(ctx), label_of=lambda p: f"{p.number} · {p.title}"),
            F("related_reference", "Related procurement / opportunity / partner ref."),
            USERF("assignee_id", "Assigned lawyer", create=False), F("triage", "Triage notes", "json", create=False, hint='{"standard_terms": true, "risk": "medium", …}')],
    columns=[("kind", "Type", lambda r: r.get_kind_display()), ("by", "Requester", lambda r: _n(r.requester)), ("needed", "Needed by", lambda r: r.needed_by.isoformat() if r.needed_by else None),
             ("assignee", "Lawyer", lambda r: _n(r.assignee)), ("priority", "Urgency", lambda r: r.get_priority_display())],
    statuses={"new": ["triage", "assigned", "rejected"], "triage": ["assigned", "waiting_info", "rejected"], "assigned": ["in_review", "waiting_info", "external_counsel"],
              "waiting_info": ["in_review", "triage"], "in_review": ["external_counsel", "resolved", "waiting_info"], "external_counsel": ["in_review", "resolved"],
              "resolved": ["closed"]},
    status_perm={"closed": "legal.request.create"}, reason_on=("waiting_info", "rejected", "resolved"), guard=_request_guard, after=_request_after,
    visible=_request_visible, defaults=lambda ctx, request, data: {"requester": request.user, "org_unit": ctx.employee.org_unit if ctx.employee else None},
    can_edit=lambda ctx, r: r.status not in ("closed", "rejected") and (ctx.has("legal.request.manage") or (r.requester_id == ctx.user.pk and r.status == "new")),
    search=("title", "description", "counterparty_name"), filters=("status", "kind", "priority"), related=("requester", "assignee"), event=_ev)


# --- obligations ------------------------------------------------------------------------------------------------------
def _obl_visible(ctx, qs):
    return qs.filter(Q(contract__in=core.visible_contracts(ctx)) | Q(owner_id=ctx.user.pk))


def _obl_saved(ctx, request, o, *rest):
    if o.notice_on and o.notice_on > o.due_on:
        raise DomainError("The notice date is after the due date.", code="validation_error", details={"notice_on": ["After due."]})


OBL_FLOW = {"upcoming": ["due", "submitted", "waived", "cancelled"], "due": ["submitted", "overdue", "waived"], "overdue": ["submitted", "breached", "waived"],
            "submitted": ["under_review", "completed", "due"], "under_review": ["completed", "due", "breached"], "breached": ["completed"]}

OBLIGATIONS = Kind(
    "obligations", "Obligations", Obligation, "legal.obligation.view", "legal.obligation.manage", series="legal_obligation",
    desc="Each important commitment tracked on its own, with an owner, due and notice dates, evidence and escalation. Evidence is reviewed by someone else.",
    fields=[CONTRACT_FK, F("title", "Obligation", required=True, half=False), F("kind", "Type", "select", options=ch(Obligation, "kind")),
            F("responsible_party", "Responsible party", "select", options=ch(Obligation, "responsible_party")), USERF("owner_id", "Internal owner", required=True),
            USERF("reviewer_id", "Evidence reviewer"), F("frequency", "Frequency", "select", options=ch(Obligation, "frequency")), F("due_on", "Due", "date", required=True),
            F("notice_on", "Notice / reminder date", "date"), F("evidence_required", "Evidence required", "checkbox"),
            F("evidence", "Evidence (reference per line: document no., report, certificate, invoice ref.)", "list", half=False, create=False),
            F("risk", "Risk", "select", options=ch(Obligation, "risk")), F("survives_termination", "Survives termination", "checkbox")],
    columns=[("contract", "Contract", lambda o: o.contract.number), ("kind", "Type", lambda o: o.get_kind_display()), ("owner", "Owner", lambda o: _n(o.owner)),
             ("due", "Due", lambda o: o.due_on.isoformat()), ("risk", "Risk", lambda o: o.get_risk_display())],
    statuses=OBL_FLOW, status_perm={"submitted": "legal.obligation.view", "waived": "legal.contract.edit"}, reason_on=("waived", "breached", "cancelled", "due"),
    guard=core.obligation_guard, after=core.obligation_after, visible=_obl_visible,
    defaults=lambda ctx, request, data: (contract_of(ctx, data), {})[1], on_create=_obl_saved, on_edit=_obl_saved,
    can_edit=lambda ctx, o: o.status not in ("completed", "waived", "cancelled") and (ctx.user.pk == o.owner_id or core.can_manage(ctx, o.contract)),
    search=("title",), filters=("status", "kind", "risk", "contract_id"), related=("contract", "owner"), ordering=("due_on",), event=_ev)
OBLIGATIONS.view = "legal.obligation.view"


def _neg_visible(ctx, qs):
    return qs.filter(contract__in=core.visible_contracts(ctx))


NEGOTIATION = Kind(
    "negotiation", "Negotiation points", NegotiationPoint, "legal.contract.view", "legal.contract.edit", org_field="contract__organization", title_field="topic",
    number_field="status",
    fields=[CONTRACT_FK, F("topic", "Topic / clause", required=True), F("clause_id", "Library clause", "fk", options=org(Clause, status="approved"),
                                                                       label_of=lambda c: f"{c.number} {c.title}"),
            F("our_position", "Our position", "textarea"), F("their_position", "Their position", "textarea"), F("agreed_text", "Agreed text", "textarea", half=False),
            F("deviation", "Agreed text departs from the approved clause / fallback", "checkbox"), USERF("owner_id", "Owner")],
    columns=[("contract", "Contract", lambda n: n.contract.number), ("deviation", "Deviation", lambda n: n.deviation)],
    statuses={"open": ["agreed", "escalated", "conceded"], "escalated": ["agreed", "conceded", "open"], "agreed": ["open"], "conceded": ["open"]},
    reason_on=("escalated", "conceded"), visible=_neg_visible, defaults=lambda ctx, request, data: (contract_of(ctx, data), {})[1],
    on_edit=lambda ctx, request, n, data, changed: Contract.objects.filter(pk=n.contract_id).update(non_standard=True) if n.deviation else None,
    can_edit=lambda ctx, n: n.contract.status in core.EDITABLE, related=("contract",), event=_ev, filters=("status", "contract_id"), search=("topic",))


# --- matters ----------------------------------------------------------------------------------------------------------
def _matter_defaults(ctx, request, data):
    out = {}
    if not data.get("owner_id"):
        out["owner"] = request.user
    if not data.get("org_unit_id") and ctx.employee:
        out["org_unit"] = ctx.employee.org_unit
    return out


def _matter_created(ctx, request, m, data):
    m.team.add(request.user)
    if m.owner_id:
        m.team.add(m.owner_id)


def _matter_guard(ctx, request, m, to, data):
    if to == "closed":
        if m.deadlines.filter(status="open").exists():
            raise DomainError("Open deadlines must be met, missed or vacated before closure.", code="open_deadlines", status_code=409)
        if m.holds.filter(status="active").exists():
            raise DomainError("Release the legal hold before closing (or keep the matter open).", code="legal_hold", status_code=409)
        if not (m.outcome or data.get("reason")):
            raise DomainError("Record the outcome.", code="validation_error", details={"reason": ["Required."]})
        m.outcome = m.outcome or str(data.get("reason"))[:2000]
        m.closed_on = timezone.localdate()
    if to == "lessons" and not m.lessons:
        raise DomainError("Write the lessons learned first.", code="validation_error", details={"lessons": ["Required."]})


MATTER_FLOW = {"intake": ["triage", "closed"], "triage": ["assigned", "closed"], "assigned": ["investigation", "strategy"], "investigation": ["strategy", "action", "resolution"],
               "strategy": ["action", "resolution"], "action": ["resolution", "strategy"], "resolution": ["closed", "action"], "closed": ["lessons", "action"]}

MATTERS = Kind(
    "matters", "Legal matters", Matter, "legal.matter.view", "legal.matter.manage", create_perm="legal.matter.create", series="legal_matter",
    desc="Advisory, disputes, claims, litigation, regulatory, investigations and more. A management record — not a substitute for counsel.",
    fields=[F("title", "Matter", required=True, half=False), F("kind", "Type", "select", required=True, options=ch(Matter, "kind")),
            F("description", "Description", "textarea", half=False), F("priority", "Priority", "select", options=ch(Matter, "priority")),
            F("risk", "Risk", "select", options=ch(Matter, "risk")), F("classification", "Confidentiality", "select", options=ch(Matter, "classification"),
                                                                        hint="Privileged: only the matter team and privileged-access holders see it."),
            USERF("owner_id", "Legal owner"), USERF("business_owner_id", "Business owner"),
            F("team", "Matter team (explicit access)", "multiselect", options=lambda ctx: [(str(u.pk), u.full_name or u.email) for u in _imp(
                "apps.users.models", "User").objects.filter(os_account__organization=ctx.organization, is_active=True).order_by("full_name")[:400]]),
            UNIT, F("counsel_id", "External counsel", "fk", options=org(CounselFirm, status="active"), label_of=lambda f: str(f)),
            F("contract_id", "Related contract", "fk", options=lambda ctx: core.visible_contracts(ctx), label_of=lambda c: f"{c.number} · {c.title}"),
            F("project_id", "Related project", "fk", options=lambda ctx: _imp("apps.projects.core", "visible_projects")(ctx), label_of=lambda p: f"{p.number} · {p.title}"),
            EXT(), F("counterparty_name", "…or other party name"), F("our_role", "Our role", "select", options=ch(Matter, "our_role")),
            F("forum", "Court / authority / arbitration"), F("case_number", "Case number"), F("jurisdiction", "Jurisdiction"), F("filed_on", "Filed on", "date"),
            F("stage", "Stage"), F("amount_reference", "Amount (reference)", "money", sensitive="legal.spend.view"),
            F("spend_reference", "External spend (reference)", "money", sensitive="legal.spend.view"), F("strategy", "Strategy", "textarea", half=False, create=False),
            F("outcome", "Outcome", "textarea", create=False), F("settlement_reference", "Settlement reference", create=False),
            F("lessons", "Lessons learned", "textarea", half=False, create=False)],
    columns=[("kind", "Type", lambda m: m.get_kind_display()), ("owner", "Owner", lambda m: _n(m.owner)), ("risk", "Risk", lambda m: m.get_risk_display()),
             ("forum", "Forum", lambda m: m.forum or None)],
    statuses=MATTER_FLOW, reason_on=("closed",), guard=_matter_guard, visible=lambda ctx, qs: qs.filter(pk__in=core.visible_matters(ctx).values("pk")),
    defaults=_matter_defaults, on_create=_matter_created, can_edit=lambda ctx, m: m.status != "lessons" and (ctx.user.pk == m.owner_id or ctx.has("legal.matter.manage")),
    search=("title", "description", "case_number", "counterparty_name"), filters=("status", "kind", "risk", "classification"), related=("owner",), event=_ev)


def _in_matter_or_contract(ctx, qs):
    return qs.filter(Q(matter__in=core.visible_matters(ctx)) | Q(contract__in=core.visible_contracts(ctx)))


def _link_defaults(ctx, request, data):
    if data.get("matter_id"):
        if not core.visible_matters(ctx).filter(pk=data["matter_id"]).exists():
            raise DomainError("Choose a matter you can see.", code="validation_error")
    elif data.get("contract_id"):
        contract_of(ctx, data)
    else:
        raise DomainError("Link it to a matter or a contract.", code="validation_error", details={"matter_id": ["Required."]})
    return {}


MATTER_FK = F("matter_id", "Matter", "fk", edit=False, options=lambda ctx: core.visible_matters(ctx), label_of=lambda m: f"{m.number} · {m.title}")
CONTRACT_OPT = F("contract_id", "…or contract", "fk", edit=False, options=lambda ctx: core.visible_contracts(ctx), label_of=lambda c: f"{c.number} · {c.title}")

DEADLINES = Kind(
    "deadlines", "Legal deadlines", Deadline, "legal.matter.view", "legal.matter.manage",
    desc="Court, filing, response, regulatory, notice and signature dates in one calendar.",
    fields=[MATTER_FK, CONTRACT_OPT, F("kind", "Type", "select", options=ch(Deadline, "kind")), F("title", "Deadline", required=True), F("due_on", "Due", "date", required=True),
            USERF("owner_id", "Owner", required=True), F("authority", "Court / regulator"), F("note", "Note", half=False)],
    columns=[("kind", "Type", lambda d: d.get_kind_display()), ("due", "Due", lambda d: d.due_on.isoformat()), ("owner", "Owner", lambda d: _n(d.owner)),
             ("of", "For", lambda d: d.matter.number if d.matter_id else d.contract.number if d.contract_id else None)],
    statuses={"open": ["met", "missed", "vacated"], "missed": ["met"]}, reason_on=("missed", "vacated"), visible=_in_matter_or_contract, defaults=_link_defaults,
    related=("matter", "contract", "owner"), ordering=("due_on",), filters=("status", "kind", "matter_id", "contract_id"), event=_ev, number_field="kind")
COMMUNICATIONS = Kind(
    "communications", "Notices & communications", Communication, "legal.matter.view", "legal.matter.manage", title_field="subject", number_field="kind",
    desc="Legal notices and material communications sent and received. Content lives in the document store.",
    fields=[MATTER_FK, CONTRACT_OPT, F("direction", "Direction", "select", options=ch(Communication, "direction")), F("kind", "Kind", "select", options=ch(Communication, "kind")),
            F("party", "Other party", required=True), F("subject", "Subject", required=True), F("on", "Date", "date", required=True), F("summary", "Summary", "textarea", half=False),
            F("document_reference", "Document reference"), F("privileged", "Privileged", "checkbox"), F("response_due", "Response due", "date")],
    columns=[("dir", "Direction", lambda c: c.get_direction_display()), ("party", "Party", lambda c: c.party), ("on", "Date", lambda c: c.on.isoformat())],
    visible=lambda ctx, qs: _in_matter_or_contract(ctx, qs).filter(Q(privileged=False) | Q(author_id=ctx.user.pk) | Q(pk__in=Communication.objects.filter(
        matter__team=ctx.user.pk).values("pk")) if not ctx.has("legal.privileged.view") else Q()),
    defaults=lambda ctx, request, data: {**_link_defaults(ctx, request, data), "author": request.user},
    on_create=lambda ctx, request, c, data: Deadline.objects.create(organization=c.organization, matter=c.matter, contract=c.contract, kind="response",
                                                                    title=f"Respond: {c.subject}"[:200], due_on=c.response_due, owner=request.user) if c.response_due else None,
    related=("matter", "contract"), ordering=("-on",), filters=("direction", "kind", "matter_id"), search=("subject", "party", "summary"), event=_ev)


# --- counsel, holds, IP -----------------------------------------------------------------------------------------------
COUNSEL = Kind(
    "counsel", "External counsel", CounselFirm, "legal.counsel.view", "legal.counsel.manage", title_field="_", number_field="status",
    desc="Law firms come from the organization master (Partners & Suppliers) — never a second address book.",
    fields=[EXT("external_id", "Firm (organization master)", required=True), F("specialization", "Specializations", "list"), F("jurisdictions", "Jurisdictions", "list"),
            F("lawyers", "Lawyers (name — role, one per line)", "list"), F("rate_terms", "Rates / reference terms"), F("rating", "Rating (1–5)", "int", create=False)],
    columns=[("firm", "Firm", lambda f: f.external.legal_name), ("spec", "Specialization", lambda f: ", ".join(f.specialization or [])),
             ("matters", "Matters", lambda f: f.matters.count()), ("rating", "Rating", lambda f: f.rating)],
    statuses={"active": ["on_hold", "inactive"], "on_hold": ["active", "inactive"], "inactive": ["active"]}, reason_on=("on_hold", "inactive"),
    related=("external",), search=("external__legal_name",), filters=("status",), event=_ev, ordering=("external__legal_name",))


def _eng_guard(ctx, request, e, to, data):
    if to == "pending_approval":
        if e.conflict_check in ("required", "conflict"):
            raise DomainError("The conflict check must be cleared (or marked not required) before approval.", code="conflict_check", status_code=409)
        from apps.workflows import engine

        e.approval = engine.submit(request, "legal.engagement", title=f"{e.number}: {e.firm} — {e.title}", description=e.scope[:300],
                                   amount=e.budget_reference or None, resource_type="legal.engagement", resource_id=str(e.pk))


ENGAGEMENTS = Kind(
    "engagements", "Counsel engagements", Engagement, "legal.counsel.view", "legal.counsel.manage", series="legal_engagement",
    fields=[F("firm_id", "Firm", "fk", required=True, options=org(CounselFirm, status="active"), label_of=str),
            F("matter_id", "Matter", "fk", options=lambda ctx: core.visible_matters(ctx), label_of=lambda m: f"{m.number} · {m.title}"),
            F("title", "Engagement", required=True), F("scope", "Scope", "textarea", required=True, half=False),
            F("fee_arrangement", "Fee arrangement", "select", options=ch(Engagement, "fee_arrangement")),
            F("budget_reference", "Budget (reference)", "money", sensitive="legal.spend.view"), F("spend_reference", "Spend to date (reference)", "money", create=False,
                                                                                                   sensitive="legal.spend.view"),
            F("starts_on", "Start", "date"), F("ends_on", "End", "date"), F("conflict_check", "Conflict check", "select", options=ch(Engagement, "conflict_check")),
            F("conflict_note", "Conflict confirmation (from the firm)"), F("performance", "Performance (1–5)", "int", create=False)],
    columns=[("firm", "Firm", lambda e: str(e.firm)), ("matter", "Matter", lambda e: e.matter.number if e.matter_id else None),
             ("fee", "Fees", lambda e: e.get_fee_arrangement_display()), ("conflict", "Conflict check", lambda e: e.get_conflict_check_display())],
    statuses={"requested": ["pending_approval", "rejected"], "active": ["closed"]}, reason_on=("rejected",), guard=_eng_guard,
    visible=lambda ctx, qs: qs.filter(Q(matter__isnull=True) | Q(matter__in=core.visible_matters(ctx))),
    defaults=lambda ctx, request, data: {"requested_by": request.user}, can_edit=lambda ctx, e: e.status in ("requested", "active"),
    related=("firm__external", "matter"), filters=("status",), event=_ev)


def _hold_guard(ctx, request, h, to, data):
    if to == "active":
        if not (h.records or h.custodians.exists()):
            raise DomainError("Name the custodians or the records in scope.", code="validation_error")
        for u in h.custodians.all():
            notify(u, "legal.hold", f"Legal hold {h.number}: preserve records", body=h.instructions[:200] or h.scope[:200], link="/legal/holds", module="legal",
                   priority="high")
    if to == "released":
        if not str(data.get("reason") or "").strip():
            raise DomainError("Give the release reason.", code="validation_error")
        h.released_on, h.release_reason = timezone.localdate(), str(data["reason"])[:300]


HOLDS = Kind(
    "holds", "Legal holds", LegalHold, "legal.hold.view", "legal.hold.manage", series="legal_hold",
    desc="Records under preservation can't be deleted, archived or cancelled until the hold is released.",
    fields=[F("matter_id", "Matter", "fk", required=True, options=lambda ctx: core.visible_matters(ctx), label_of=lambda m: f"{m.number} · {m.title}"),
            F("title", "Hold", required=True), F("scope", "Scope", "textarea", required=True, half=False),
            F("custodians", "Custodians", "multiselect", options=lambda ctx: [(str(u.pk), u.full_name or u.email) for u in _imp(
                "apps.users.models", "User").objects.filter(os_account__organization=ctx.organization, is_active=True).order_by("full_name")[:400]]),
            F("records", "Records in scope (JSON list)", "json", half=False, hint='[{"type": "legal.contract", "id": "…"}]'),
            F("instructions", "Instructions to custodians", "textarea", half=False), F("starts_on", "From", "date", required=True)],
    columns=[("matter", "Matter", lambda h: h.matter.number), ("from", "From", lambda h: h.starts_on.isoformat()), ("records", "Records", lambda h: len(h.records or []))],
    statuses={"draft": ["active"], "active": ["released"]}, reason_on=("released",), guard=_hold_guard,
    visible=lambda ctx, qs: qs.filter(matter__in=core.visible_matters(ctx)), can_edit=lambda ctx, h: h.status != "released", related=("matter",), event=_ev)

ASSETS = Kind(
    "assets", "IP & registrations", LegalAsset, "legal.ip.view", "legal.ip.manage", series="legal_asset",
    desc="Trademarks, copyrights, patents, domains, licences and business licences — with renewal and expiry dates.",
    fields=[F("kind", "Kind", "select", required=True, options=ch(LegalAsset, "kind")), F("title", "Name / mark", required=True),
            F("owner_entity_id", "Owner (legal entity)", "fk", options=org(LegalEntity), label_of=lambda e: e.legal_name), USERF("responsible_id", "Responsible"),
            F("jurisdiction", "Jurisdiction"), F("authority", "Registry / authority"), F("registration_number", "Registration / application no."), F("classes", "Classes"),
            F("filed_on", "Filed", "date"), F("registered_on", "Registered", "date"), F("renewal_on", "Renewal due", "date"), F("expires_on", "Expires", "date"),
            F("contract_id", "Related contract (licence / assignment)", "fk", options=lambda ctx: core.visible_contracts(ctx), label_of=lambda c: f"{c.number} · {c.title}")],
    columns=[("kind", "Kind", lambda a: a.get_kind_display()), ("jur", "Jurisdiction", lambda a: a.jurisdiction or None),
             ("renewal", "Renewal", lambda a: a.renewal_on.isoformat() if a.renewal_on else None), ("exp", "Expires", lambda a: a.expires_on.isoformat() if a.expires_on else None)],
    statuses={"planned": ["filed", "abandoned"], "filed": ["registered", "opposed", "abandoned"], "opposed": ["registered", "abandoned"], "registered": ["lapsed"],
              "lapsed": ["filed"]}, reason_on=("abandoned", "lapsed"), filters=("status", "kind"), search=("title", "registration_number"), event=_ev)


# --- library & entities -----------------------------------------------------------------------------------------------
def _library_guard(ctx, request, x, to, data):
    if to == "approved":
        if x.author_id == ctx.user.pk:
            raise DomainError("Someone other than the author approves library text.", code="self_approval", status_code=403)
        x.approved_by = ctx.user
        model = type(x)
        key = {"title": x.title} if model is Clause else {"name": x.name}
        model.objects.filter(organization=x.organization, status="approved", **key).exclude(pk=x.pk).update(status="retired")


def _library_edited(ctx, request, x, data, changed):
    if changed and x.status == "approved":
        raise DomainError("Approved text is locked — create a new version.", code="locked", status_code=409)


CLAUSES = Kind(
    "clauses", "Clause library", Clause, "legal.template.view", "legal.template.manage", series="legal_clause",
    desc="Approved standard clauses with fallback positions. Approval is by someone other than the author; a new approval retires the previous version.",
    fields=[F("title", "Clause", required=True), F("category", "Category", "select", options=ch(Clause, "category")), F("text", "Standard text", "textarea", required=True, half=False),
            F("fallback_text", "Fallback position", "textarea", half=False), F("guidance", "Guidance for negotiators", "textarea", half=False), F("risk", "Risk", "select", options=ch(Clause, "risk"))],
    columns=[("cat", "Category", lambda c: c.get_category_display()), ("v", "Version", lambda c: c.version), ("risk", "Risk", lambda c: c.get_risk_display())],
    statuses={"draft": ["in_review"], "in_review": ["approved", "draft"], "approved": ["retired"]}, status_perm={"approved": "legal.template.approve"},
    reason_on=("draft",), guard=_library_guard, on_edit=_library_edited, defaults=lambda ctx, request, data: {"author": request.user},
    can_edit=lambda ctx, c: c.status in ("draft", "in_review"), search=("title", "text"), filters=("status", "category"), event=_ev)
TEMPLATES = Kind(
    "templates", "Contract templates", Template, "legal.template.view", "legal.template.manage", series="legal_template", title_field="name",
    fields=[F("name", "Template", required=True), TYPEF, F("body", "Template text ({{placeholders}})", "textarea", required=True, half=False),
            F("clauses", "Library clauses", "multiselect", options=lambda ctx: [(str(c.pk), f"{c.number} {c.title}") for c in Clause.objects.filter(
                organization=ctx.organization, status="approved")])],
    columns=[("type", "Type", lambda t: t.contract_type.name), ("v", "Version", lambda t: t.version)],
    statuses={"draft": ["in_review"], "in_review": ["approved", "draft"], "approved": ["retired"]}, status_perm={"approved": "legal.template.approve"},
    reason_on=("draft",), guard=_library_guard, on_edit=_library_edited, defaults=lambda ctx, request, data: {"author": request.user},
    can_edit=lambda ctx, t: t.status in ("draft", "in_review"), related=("contract_type",), search=("name",), filters=("status",), event=_ev)
TYPES = Kind(
    "types", "Contract types", ContractType, "legal.template.view", "legal.settings.configure", number_field="code", title_field="name",
    fields=[F("code", "Code", required=True), F("name", "Name", required=True),
            F("signoffs", "Always-required sign-offs", "multiselect", options=[(k, v[0]) for k, v in core.SIGNOFFS.items()]),
            F("checklist", "Review checklist", "list", half=False), F("termination_types", "Allowed termination types", "list"),
            F("default_notice_days", "Default notice (days)", "int"), F("retention_years", "Retention after end (years)", "int"), F("is_active", "Active", "checkbox")],
    columns=[("signoffs", "Sign-offs", lambda t: ", ".join(t.signoffs or [])), ("checklist", "Checklist items", lambda t: len(t.checklist or [])),
             ("retention", "Retention (y)", lambda t: t.retention_years)],
    filters=(), search=("name", "code"), ordering=("name",), event=_ev)
ENTITIES = Kind(
    "entities", "Legal entities", LegalEntity, "legal.entity.view", "legal.entity.manage", number_field="code", title_field="legal_name",
    fields=[F("code", "Code", required=True), F("legal_name", "Legal name", required=True), F("trading_name", "Trading name"), F("registration_number", "Registration (CIN etc.)"),
            F("jurisdiction", "Jurisdiction"), F("registered_address", "Registered address", "textarea", half=False), F("tax_reference", "Tax reference"),
            F("effective_from", "Effective from", "date"), F("effective_to", "Effective to", "date")],
    columns=[("jur", "Jurisdiction", lambda e: e.jurisdiction), ("sig", "Signatories", lambda e: e.signatories.filter(status="active").count())],
    statuses={"active": ["dormant", "closed"], "dormant": ["active", "closed"]}, reason_on=("dormant", "closed"), search=("legal_name", "code"), event=_ev)


def _sig_saved(ctx, request, s, *rest):
    if s.user_id == ctx.user.pk:
        raise DomainError("You can't grant or change your own signing authority.", code="self_grant", status_code=403)
    if s.review_on and s.review_on < s.effective_from:
        raise DomainError("The review date is before the effective date.", code="validation_error")


SIGNATORIES = Kind(
    "signatories", "Authorized signatories", Signatory, "legal.entity.view", "legal.entity.manage", title_field="title", number_field="status",
    desc="Only an active signatory, within their value limit and contract types, for the right legal entity, can sign. Nobody grants authority to themselves.",
    fields=[USERF("user_id", "Person", required=True), F("legal_entity_id", "Legal entity", "fk", required=True, options=org(LegalEntity, status="active"),
                                                              label_of=lambda e: e.legal_name),
            F("title", "Designation on signature block"), F("authority_limit", "Value limit (blank = none)", "money"),
            F("contract_types", "Contract types (blank = all)", "multiselect", options=lambda ctx: [(t.code, t.name) for t in ContractType.objects.filter(organization=ctx.organization)]),
            F("effective_from", "Effective from", "date", required=True), F("review_on", "Review / expiry", "date"), F("basis", "Basis (board resolution / PoA)")],
    columns=[("who", "Person", lambda s: _n(s.user)), ("entity", "Entity", lambda s: s.legal_entity.legal_name),
             ("limit", "Limit", lambda s: str(s.authority_limit) if s.authority_limit is not None else "No limit"), ("review", "Review", lambda s: s.review_on.isoformat() if s.review_on else None)],
    statuses={"active": ["suspended", "revoked"], "suspended": ["active", "revoked"]}, reason_on=("suspended", "revoked"), on_create=_sig_saved, on_edit=_sig_saved,
    related=("user", "legal_entity"), filters=("status",), search=("title", "user__full_name"), event=_ev)

REGISTRY = Registry("legal", [CONTRACTS, REQUESTS, OBLIGATIONS, NEGOTIATION, MATTERS, DEADLINES, COMMUNICATIONS, COUNSEL, ENGAGEMENTS, HOLDS, ASSETS, CLAUSES,
                              TEMPLATES, TYPES, ENTITIES, SIGNATORIES], event_model=LEvent)
