"""Legal services: who can see a contract or matter (scope, involvement, classification, privilege), explainable contract
risk, the sign-offs a contract needs, approval through the central engine (one request per required function, all must
approve), segregation of duties for high-risk contracts, signatory authority checks before anyone signs, execution that
locks the final version by hash, amendments / addenda / renewals that keep the original, termination, obligations with
evidence and recurrence, legal holds that block deletion, and the daily sweep. Nothing here gives legal advice."""

from __future__ import annotations

import hashlib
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

from .models import Contract, ContractVersion, LegalHold, LegalPolicy, LEvent, Matter, Obligation, Signatory

SERIES = {"legal_contract": "CTR-", "legal_request": "LRQ-", "legal_obligation": "OBL-", "legal_matter": "MAT-", "legal_clause": "CLS-",
          "legal_template": "TPL-", "legal_engagement": "ENG-", "legal_hold": "HLD-", "legal_asset": "IP-"}
SIGNOFFS = {"legal": ("Legal", "legal.legal_signoff.approve"), "business": ("Business", "legal.business_signoff.approve"),
            "finance": ("Finance", "legal.finance_signoff.approve"), "privacy": ("Privacy / data protection", "legal.privacy_signoff.approve"),
            "executive": ("Executive", "legal.executive_signoff.approve")}
RISK_ORDER = {"low": 0, "medium": 1, "high": 2, "critical": 3}
EDITABLE = ("draft", "review", "negotiation")
LIVE = ("executed", "active", "expiring")
HIDDEN_CLASSES = ("confidential", "highly_confidential", "privileged")
DEFAULT_REMINDERS = [180, 120, 90, 60, 30, 15, 7]


def num(org, key):
    return ledger.next_number(org, key)


def policy(org) -> LegalPolicy:
    p, _ = LegalPolicy.objects.get_or_create(organization=org, defaults={"renewal_reminder_days": DEFAULT_REMINDERS, "obligation_escalation_days": [1, 3, 7]})
    return p


def ev(obj, kind, summary="", actor=None, from_="", to="", **data):
    org = getattr(obj, "organization_id", None) or obj.contract.organization_id
    LEvent.objects.create(organization_id=org, record_type=type(obj).__name__.lower(), record_id=str(obj.pk), kind=kind, from_status=from_, to_status=to,
                          reason=summary[:500], actor=actor if getattr(actor, "pk", None) else None, data={k: str(v) for k, v in data.items()})


def sha(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------------------------------------------------
# Visibility
# ---------------------------------------------------------------------------------------------------------------------
def involved_q(ctx, prefix=""):
    u = ctx.user.pk
    return (Q(**{f"{prefix}owner_id": u}) | Q(**{f"{prefix}business_owner_id": u}) | Q(**{f"{prefix}legal_owner_id": u}) | Q(**{f"{prefix}requested_by_id": u})
            | Q(**{f"{prefix}drafter_id": u}))


def visible_contracts(ctx):
    """Scope (unit / owner) or involvement; confidential classes need involvement or legal.confidential.view; privileged needs
    involvement or legal.privileged.view. Used for lists, details, search, export, AI and notifications alike."""
    base = Contract.objects.filter(organization=ctx.organization)
    mine = involved_q(ctx)
    cond = ((ctx.scope("legal.contract.view").q(organization=None, unit="org_unit", owner="owner") or Q(pk__isnull=False)) | mine) if ctx.has("legal.contract.view") else mine
    if not ctx.has("legal.confidential.view"):
        cond &= ~Q(classification__in=["confidential", "highly_confidential"]) | mine
    if not ctx.has("legal.privileged.view"):
        cond &= ~Q(classification="privileged") | mine
    return Contract.objects.filter(pk__in=base.filter(cond).values("pk"))


def visible_matters(ctx):
    base = Matter.objects.filter(organization=ctx.organization)
    u = ctx.user.pk
    mine = Q(owner_id=u) | Q(business_owner_id=u) | Q(team=u)
    cond = ((ctx.scope("legal.matter.view").q(organization=None, unit="org_unit", owner="owner") or Q(pk__isnull=False)) | mine) if ctx.has("legal.matter.view") else mine
    if not ctx.has("legal.privileged.view"):
        cond &= ~Q(classification="privileged") | mine
    if not ctx.has("legal.confidential.view"):
        cond &= ~Q(classification__in=["confidential", "highly_confidential"]) | mine
    return Matter.objects.filter(pk__in=base.filter(cond).values("pk"))


def get_contract(ctx, pk) -> Contract:
    c = visible_contracts(ctx).filter(pk=pk).select_related("contract_type", "legal_entity", "counterparty").first()
    if c is None:
        raise DomainError("Not found.", code="not_found", status_code=404)
    return c


def can_manage(ctx, c: Contract) -> bool:
    if ctx.user.pk in (c.owner_id, c.legal_owner_id):
        return True
    s = ctx.scope("legal.contract.edit")
    return not s.is_empty and (s.org_wide or s.covers(unit=c.org_unit_id, owner=c.owner_id))


def require_manage(ctx, c: Contract):
    ctx.require("legal.contract.edit")
    if not can_manage(ctx, c):
        raise DomainError("Only the contract manager, the legal owner or Legal for this area can do that.", code="forbidden", status_code=403)


# ---------------------------------------------------------------------------------------------------------------------
# Risk & sign-offs
# ---------------------------------------------------------------------------------------------------------------------
def assess(c: Contract, save=True) -> dict:
    """Explainable risk: each factor states its points and why. A suggestion — Legal confirms the classification."""
    pol = policy(c.organization)
    w = {"value": 20, "non_standard": 20, "data": 15, "jurisdiction": 10, "renewal": 10, "notice": 5, "counterparty": 15, "duration": 5, "liability": 15,
         **(pol.risk_weights or {})}
    f = []
    v = c.value or Decimal(0)
    if v >= pol.executive_signoff_from:
        f.append(("value", w["value"], f"Value {v:,.0f} at or above the executive threshold"))
    elif v >= pol.finance_signoff_from:
        f.append(("value", w["value"] // 2, f"Value {v:,.0f} at or above the Finance threshold"))
    if c.non_standard:
        f.append(("non_standard", w["non_standard"], "Non-standard clauses"))
    if c.data_processing:
        f.append(("data", w["data"], "Personal data is processed or shared"))
    if c.governing_law and c.governing_law.strip().lower() not in ("india", "indian law", "laws of india"):
        f.append(("jurisdiction", w["jurisdiction"], f"Governing law: {c.governing_law}"))
    if c.renewal_type == "automatic":
        f.append(("renewal", w["renewal"] if c.non_renewal_penalty else w["renewal"] // 2, "Automatic renewal" + (" with a non-renewal penalty" if c.non_renewal_penalty else "")))
    if c.notice_days > 90:
        f.append(("notice", w["notice"], f"Long notice period ({c.notice_days} days)"))
    if c.relationship_id:
        ra = c.relationship.risk_assessments.order_by("-created_at").first()
        if ra and ra.level in ("high", "critical"):
            f.append(("counterparty", w["counterparty"], f"Counterparty risk {ra.level} (Partners & Suppliers assessment)"))
    if c.starts_on and c.ends_on and (c.ends_on - c.starts_on).days > 3 * 365:
        f.append(("duration", w["duration"], "Longer than three years"))
    if (not c.liability_cap or "unlimited" in c.liability_cap.lower()) and v >= pol.finance_signoff_from:
        f.append(("liability", w["liability"], "No liability cap on a significant contract"))
    score = min(100, sum(p for _, p, _ in f))
    level = "critical" if score >= 60 else "high" if score >= 40 else "medium" if score >= 20 else "low"
    out = {"score": score, "suggested": level, "factors": [{"factor": k, "points": p, "why": why} for k, p, why in f]}
    if save:
        Contract.objects.filter(pk=c.pk).update(risk_score=score, risk_factors=out)
        c.risk_score, c.risk_factors = score, out
        if not c.risk_confirmed_by_id:  # until Legal confirms, the level follows the suggestion
            Contract.objects.filter(pk=c.pk).update(risk_level=level)
            c.risk_level = level
    return out


def required_signoffs(c: Contract) -> list[str]:
    pol = policy(c.organization)
    need = {"legal", "business", *[s for s in (c.contract_type.signoffs or []) if s in SIGNOFFS]}
    v = c.value or Decimal(0)
    if v >= pol.finance_signoff_from:
        need.add("finance")
    if c.data_processing:
        need.add("privacy")
    if v >= pol.executive_signoff_from or c.risk_level == "critical":
        need.add("executive")
    return [k for k in SIGNOFFS if k in need]


def strict(c: Contract) -> bool:
    return RISK_ORDER.get(c.risk_level, 0) >= RISK_ORDER.get(policy(c.organization).strict_sod_from_risk, 2)


def approval_gaps(c: Contract) -> list[str]:
    gaps = []
    if not c.legal_entity_id or c.legal_entity.status != "active":
        gaps.append("an active Click legal entity")
    if not (c.counterparty_id or c.counterparty_name):
        gaps.append("the counterparty")
    if not (c.owner_id and c.business_owner_id):
        gaps.append("contract manager and business owner")
    if not c.versions.exists():
        gaps.append("a contract version")
    if c.negotiation.filter(status__in=["open", "escalated"]).exists():
        gaps.append("closed negotiation points")
    open_items = [k for k in (c.contract_type.checklist or []) if not (c.checklist.get(k) or {}).get("done")]
    if open_items:
        gaps.append("review checklist: " + ", ".join(open_items[:4]))
    if RISK_ORDER.get(c.risk_level, 0) >= 2 and not c.risk_confirmed_by_id:
        gaps.append("Legal's confirmation of the risk level")
    if c.ends_on and c.starts_on and c.ends_on < c.starts_on:
        gaps.append("an end date after the start")
    return gaps


def submit(request, ctx, c: Contract) -> Contract:
    require_manage(ctx, c)
    if c.status not in EDITABLE:
        raise DomainError("Only a contract in draft, review or negotiation can be sent for approval.", code="invalid_state", status_code=409)
    assess(c)
    gaps = approval_gaps(c)
    if gaps:
        raise DomainError("Before approval: " + "; ".join(gaps) + ".", code="incomplete", status_code=409, details={"gaps": gaps})
    exclude = [str(x) for x in {c.drafter_id, c.requested_by_id} - {None}] if strict(c) else []
    with transaction.atomic():
        ids = {}
        for fn in required_signoffs(c):
            req = engine.submit(request, f"legal.contract.{fn}", title=f"{c.number} · {SIGNOFFS[fn][0]} sign-off: {c.title}", description=c.purpose[:300],
                                amount=c.value if c.value else None, currency=c.currency, org_unit=c.org_unit, resource_type="legal.contract",
                                resource_id=str(c.pk), metadata={"signoff": fn, "risk": c.risk_level, "sod_exclude": exclude})
            ids[fn] = str(req.pk)
        old, c.status, c.approvals = c.status, "pending_approval", ids
        c.save()
        ev(c, "status", "Sent for approval: " + ", ".join(ids), request.user, old, "pending_approval")
    record(request, "legal.contract.submitted", category="approval", module="legal", resource=c, new={"signoffs": list(ids), "risk": c.risk_level})
    return c


def _signoff_decided(req, outcome):
    c = Contract.objects.filter(pk=req.resource_id).first()
    if c is None or c.status != "pending_approval" or str(req.pk) not in (c.approvals or {}).values():
        return
    from apps.workflows.models import ApprovalRequest

    if outcome == "approved":
        states = list(ApprovalRequest.objects.filter(pk__in=list(c.approvals.values())).values_list("status", flat=True))
        if all(s == "approved" for s in states):
            c.status = "pending_signature"
            c.save(update_fields=["status", "updated_at"])
            ev(c, "status", "All sign-offs approved", None, "pending_approval", "pending_signature")
            for u in {c.owner, c.legal_owner} - {None}:
                notify(u, "legal.signature", f"{c.number} ready for signature", body=c.title, link=f"/legal/contracts/{c.pk}", module="legal")
        return
    # rejected / changes requested / cancelled: back to the right working stage; open sibling requests are withdrawn
    for other in ApprovalRequest.objects.filter(pk__in=list(c.approvals.values()), status="pending").exclude(pk=req.pk):
        engine.withdraw_external(other, by=other.requested_by, reason=f"Withdrawn: the {(req.metadata or {}).get('signoff', 'other')} sign-off was {outcome}")
    c.status = "negotiation" if outcome == "changes_requested" else "review"
    c.save(update_fields=["status", "updated_at"])
    ev(c, "status", f"{(req.metadata or {}).get('signoff', 'Sign-off')} {outcome}", None, "pending_approval", c.status)
    if c.owner_id:
        notify(c.owner, "legal.approval", f"{c.number}: sign-off {outcome.replace('_', ' ')}", body=c.title, link=f"/legal/contracts/{c.pk}", module="legal",
               priority="high")


for _fn in SIGNOFFS:
    on_decision(f"legal.contract.{_fn}")(_signoff_decided)


# ---------------------------------------------------------------------------------------------------------------------
# Versions, signature, execution
# ---------------------------------------------------------------------------------------------------------------------
def add_version(request, ctx, c: Contract, d: dict) -> ContractVersion:
    if not (ctx.user.pk == c.drafter_id and ctx.has("legal.contract.edit")):
        require_manage(ctx, c)
    if c.status not in EDITABLE + ("pending_signature",) or (c.status == "pending_signature" and d.get("kind") != "final"):
        raise DomainError("Versions can be added while drafting, reviewing or negotiating.", code="locked", status_code=409)
    kind = d.get("kind") or "draft"
    if kind not in ("draft", "redline", "counterparty", "final"):
        raise DomainError("Unknown version kind.", code="validation_error")
    body = str(d.get("body") or "")
    doc = None
    if d.get("document_id"):
        from apps.documents.models import Document

        doc = Document.objects.filter(organization=ctx.organization, pk=d["document_id"]).first()
        if doc is None:
            raise DomainError("Document not found.", code="validation_error")
    if not (body.strip() or doc):
        raise DomainError("Add the text or attach a document.", code="validation_error", details={"body": ["Required."]})
    digest = (doc.versions.order_by("-version").values_list("sha256", flat=True).first() if doc else None) or sha(body)
    v = (c.versions.order_by("-version").values_list("version", flat=True).first() or 0) + 1
    cv = ContractVersion.objects.create(contract=c, version=v, kind=kind, body=body, document=doc, sha256=digest, summary=str(d.get("summary") or "")[:300],
                                        author=request.user)
    if not c.drafter_id:
        c.drafter = request.user
        c.save(update_fields=["drafter", "updated_at"])
    ev(c, "version", f"v{v} {kind}", request.user)
    return cv


def signatory_for(ctx, c: Contract, user) -> Signatory | None:
    today = timezone.localdate()
    for s in Signatory.objects.filter(organization=c.organization, user=user, legal_entity_id=c.legal_entity_id, status="active", effective_from__lte=today):
        if s.review_on and s.review_on < today:
            continue
        if s.authority_limit is not None and (c.value or 0) > s.authority_limit:
            continue
        if s.contract_types and c.contract_type.code not in s.contract_types:
            continue
        return s
    return None


def sign(request, ctx, c: Contract, d: dict) -> Contract:
    """Records a signature. Click signatories must hold current authority for this entity, value and type; counterparty
    signatures are recorded by the contract manager with evidence. Signing happens in an approved e-signature provider or on
    paper — this records it; it is not itself a legally binding signature system."""
    if c.status != "pending_signature":
        raise DomainError("This contract isn't waiting for signature.", code="invalid_state", status_code=409)
    final = c.versions.filter(kind="final").order_by("-version").first()
    if final is None:
        raise DomainError("Mark the final version before signing.", code="no_final", status_code=409)
    party = d.get("party") or "click"
    entry = {"party": party, "at": timezone.now().isoformat(), "method": str(d.get("method") or "e-signature")[:40],
             "reference": str(d.get("reference") or "")[:120], "version": final.version, "sha256": final.sha256}
    if party == "click":
        s = signatory_for(ctx, c, request.user)
        if s is None:
            raise DomainError("You aren't an authorized signatory for this legal entity, value and contract type.", code="no_authority", status_code=403)
        if strict(c) and request.user.pk in (c.requested_by_id, c.drafter_id):
            raise DomainError("For a high-risk contract the requester or drafter can't also sign.", code="sod", status_code=403)
        if any(x.get("user_id") == str(request.user.pk) for x in c.signatures):
            raise DomainError("You've already signed.", code="duplicate", status_code=409)
        entry.update({"user_id": str(request.user.pk), "signatory_id": str(s.pk), "name": request.user.full_name or request.user.email, "title": s.title})
    elif party == "counterparty":
        require_manage(ctx, c)
        if not (d.get("name") and d.get("reference")):
            raise DomainError("Record who signed for the counterparty and the evidence reference.", code="validation_error")
        entry.update({"name": str(d["name"])[:120], "recorded_by": str(request.user.pk)})
    else:
        raise DomainError("Unknown party.", code="validation_error")
    c.signatures = [*c.signatures, entry]
    c.save(update_fields=["signatures", "updated_at"])
    ev(c, "signature", f"Signed by {entry.get('name')} ({party})", request.user)
    record(request, "legal.contract.signed", category="approval", module="legal", resource=c, new={"party": party, "sha256": final.sha256})
    return c


def execute(request, ctx, c: Contract) -> Contract:
    require_manage(ctx, c)
    from apps.workflows.models import ApprovalRequest

    final = c.versions.filter(kind="final").order_by("-version").first()
    fails = []
    if c.status != "pending_signature":
        fails.append("status pending signature")
    if not c.approvals or ApprovalRequest.objects.filter(pk__in=list(c.approvals.values())).exclude(status="approved").exists():
        fails.append("every sign-off approved")
    if not c.legal_entity_id or c.legal_entity.status != "active":
        fails.append("an active legal entity")
    if final is None:
        fails.append("a final version")
    click = [s for s in c.signatures if s["party"] == "click"]
    if not click or not any(s["party"] == "counterparty" for s in c.signatures):
        fails.append("signatures from Click and the counterparty")
    if final is not None and any(s.get("sha256") != final.sha256 for s in c.signatures):
        fails.append("every signature on the current final version")
    for s in click:
        sig = Signatory.objects.filter(pk=s.get("signatory_id"), status="active").first()
        if sig is None:
            fails.append(f"{s.get('name')}'s authority still valid")
    if fails:
        raise DomainError("Can't execute — needs: " + "; ".join(fails) + ".", code="controls_failed", status_code=409, details={"failed": fails})
    today = timezone.localdate()
    with transaction.atomic():
        ex = ContractVersion.objects.create(contract=c, version=final.version + 1, kind="executed", body=final.body, document=final.document, sha256=final.sha256,
                                            summary=f"Executed copy of v{final.version}", author=request.user)
        c.executed_version = ex
        c.signed_on = max(timezone.datetime.fromisoformat(s["at"]).date() for s in c.signatures)
        c.effective_on = c.effective_on or c.signed_on
        old = c.status
        c.status = "active" if c.effective_on <= today else "executed"
        c.save()
        if c.relation == "renewal" and c.parent_id:
            Contract.objects.filter(pk=c.parent_id, status__in=LIVE).update(status="superseded")
        ev(c, "status", "Executed — final version locked", request.user, old, c.status, sha256=final.sha256)
    for u in {c.owner, c.business_owner, c.legal_owner} - {None}:
        notify(u, "legal.executed", f"{c.number} executed", body=c.title, link=f"/legal/contracts/{c.pk}", module="legal")
    record(request, "legal.contract.executed", category="approval", module="legal", resource=c, new={"sha256": final.sha256})
    return c


def integrity(c: Contract) -> dict:
    """Is the executed copy unchanged? Compares the stored hash with the text / document now."""
    ex = c.executed_version
    if ex is None:
        return {"executed": False}
    now = (ex.document.versions.order_by("-version").values_list("sha256", flat=True).first() if ex.document_id else None) or sha(ex.body)
    return {"executed": True, "sha256": ex.sha256, "intact": now == ex.sha256}


def child(request, ctx, c: Contract, relation: str, d: dict) -> Contract:
    """Amendment / addendum / renewal: a new contract linked to the parent. The original is never edited."""
    require_manage(ctx, c)
    if relation not in ("amendment", "addendum", "renewal"):
        raise DomainError("Unknown relation.", code="validation_error")
    if c.status not in LIVE + ("expired",) or (relation != "renewal" and c.status == "expired"):
        raise DomainError("Only an executed or active contract can be amended, extended or renewed.", code="invalid_state", status_code=409)
    keep = ("contract_type", "legal_entity", "counterparty", "counterparty_name", "relationship", "org_unit", "owner", "business_owner", "legal_owner",
            "governing_law", "jurisdiction", "currency", "payment_terms", "liability_cap", "renewal_type", "notice_days", "data_processing", "classification",
            "procurement_contract", "partner_agreement", "account", "project")
    n = Contract(organization=c.organization, number=num(c.organization, "legal_contract"), relation=relation, parent=c, requested_by=request.user,
                 title=str(d.get("title") or f"{relation.capitalize()} to {c.number}: {c.title}")[:200], purpose=str(d.get("purpose") or "")[:2000],
                 **{k: getattr(c, k) for k in keep})
    if relation == "renewal":
        n.starts_on = (c.ends_on + timedelta(days=1)) if c.ends_on else None
        n.ends_on = (n.starts_on + (c.ends_on - c.starts_on)) if (n.starts_on and c.starts_on and c.ends_on) else None
        n.value = c.value
        c.renewal_decision = "renew"
        c.save(update_fields=["renewal_decision", "updated_at"])
    n.save()
    assess(n)
    ev(n, "created", f"{relation.capitalize()} of {c.number}", request.user)
    ev(c, relation, f"{n.number} created", request.user)
    return n


def request_termination(request, ctx, c: Contract, d: dict) -> Contract:
    require_manage(ctx, c)
    if c.status not in LIVE:
        raise DomainError("Only a live contract can be terminated.", code="invalid_state", status_code=409)
    types = c.contract_type.termination_types or ["expiry", "mutual", "convenience", "cause", "non_renewal", "regulatory", "breach"]
    t = d.get("type")
    if t not in types:
        raise DomainError("Choose a termination type allowed for this contract type.", code="validation_error", details={"type": types})
    if not str(d.get("reason") or "").strip() or not d.get("effective_on"):
        raise DomainError("Give the reason and the effective date.", code="validation_error")
    req = engine.submit(request, "legal.termination", title=f"Terminate {c.number}: {c.title}", description=str(d["reason"])[:300], org_unit=c.org_unit,
                        resource_type="legal.contract", resource_id=str(c.pk), metadata={"type": t})
    c.termination = {"type": t, "reason": str(d["reason"])[:500], "effective_on": str(d["effective_on"]), "approval": str(req.pk), "status": "pending",
                     "data_return": str(d.get("data_return") or "")[:300], "settlement_ref": str(d.get("settlement_ref") or "")[:120]}
    c.save(update_fields=["termination", "updated_at"])
    ev(c, "termination", f"Termination requested ({t})", request.user)
    return c


@on_decision("legal.termination")
def _termination_decided(req, outcome):
    c = Contract.objects.filter(pk=req.resource_id).first()
    if c is None or (c.termination or {}).get("approval") != str(req.pk):
        return
    c.termination = {**c.termination, "status": outcome}
    if outcome == "approved":
        old, c.status = c.status, "terminated"
        Obligation.objects.filter(contract=c, survives_termination=False).exclude(status__in=["completed", "waived", "cancelled", "breached"]).update(status="cancelled")
        ev(c, "status", f"Terminated ({c.termination.get('type')}), effective {c.termination.get('effective_on')}", None, old, "terminated")
    c.save()


# ---------------------------------------------------------------------------------------------------------------------
# Obligations
# ---------------------------------------------------------------------------------------------------------------------
STEP = {"monthly": 1, "quarterly": 3, "annual": 12}


def _add_months(d, m):
    y, mo = divmod(d.month - 1 + m, 12)
    import calendar

    day = min(d.day, calendar.monthrange(d.year + y, mo + 1)[1])
    return d.replace(year=d.year + y, month=mo + 1, day=day)


def obligation_guard(ctx, request, o: Obligation, to, data):
    if to == "submitted":
        if o.evidence_required and not o.evidence:
            raise DomainError("Attach evidence first (document, report, certificate, invoice or system reference).", code="evidence_required", status_code=409)
    if to == "completed":
        if o.evidence_required and not o.evidence:
            raise DomainError("Evidence is required.", code="evidence_required", status_code=409)
        if o.evidence_required and ctx.user.pk == o.owner_id:
            raise DomainError("Someone other than the owner reviews the evidence and completes the obligation.", code="self_review", status_code=403)
        o.completed_by, o.completed_at = ctx.user, timezone.now()
    if to == "waived" and not ctx.has("legal.contract.edit"):
        raise DomainError("Only Legal can waive an obligation.", code="forbidden", status_code=403)


def obligation_after(ctx, request, o: Obligation, from_, to, data):
    if to == "completed" and o.frequency in STEP and o.contract.status in LIVE and (not o.contract.ends_on or o.due_on < o.contract.ends_on):
        nxt = _add_months(o.due_on, STEP[o.frequency])
        if not o.contract.ends_on or nxt <= o.contract.ends_on:
            Obligation.objects.create(organization=o.organization, contract=o.contract, number=num(o.organization, "legal_obligation"), title=o.title, kind=o.kind,
                                      responsible_party=o.responsible_party, owner=o.owner, reviewer=o.reviewer, frequency=o.frequency, due_on=nxt,
                                      notice_on=(nxt - (o.due_on - o.notice_on)) if o.notice_on else None, evidence_required=o.evidence_required, risk=o.risk,
                                      survives_termination=o.survives_termination, next_of=o)
    if to == "breached":
        c = o.contract
        m = Matter.objects.create(organization=o.organization, number=num(o.organization, "legal_matter"), kind="contract", title=f"Breach: {o.title} ({c.number})",
                                  description=f"Obligation {o.number} breached. {data.get('reason', '')}", risk="high" if o.risk in ("high", "critical") else "medium",
                                  owner=c.legal_owner, business_owner=c.business_owner, contract=c, org_unit=c.org_unit, counterparty=c.counterparty,
                                  classification="confidential", status="intake")
        ev(m, "created", f"From breached obligation {o.number}", request.user)
        for u in {c.legal_owner, c.business_owner, c.owner} - {None}:
            notify(u, "legal.breach", f"Obligation breached: {o.number}", body=f"{o.title} — matter {m.number} opened", link=f"/legal/matters?open={m.pk}",
                   module="legal", priority="high")


# ---------------------------------------------------------------------------------------------------------------------
# Legal holds
# ---------------------------------------------------------------------------------------------------------------------
def on_hold(org, resource_type: str, resource_id) -> LegalHold | None:
    rid = str(resource_id)
    for h in LegalHold.objects.filter(organization=org, status="active"):
        if any(r.get("type") == resource_type and str(r.get("id")) == rid for r in (h.records or [])):
            return h
    return None


def require_not_on_hold(org, resource_type, resource_id):
    h = on_hold(org, resource_type, resource_id)
    if h:
        raise DomainError(f"Preserved under legal hold {h.number} — it can't be deleted, archived or cancelled.", code="legal_hold", status_code=409)


# ---------------------------------------------------------------------------------------------------------------------
# Daily sweep
# ---------------------------------------------------------------------------------------------------------------------
def notice_deadline(c: Contract):
    return (c.ends_on - timedelta(days=c.notice_days)) if c.ends_on else None


def sweep(org) -> dict:
    """Status by date, renewal reminders on the configured schedule, obligation due / overdue with escalation, deadline
    reminders. Never renews, terminates or completes anything by itself."""
    pol = policy(org)
    today = timezone.localdate()
    out = {"activated": 0, "expiring": 0, "expired": 0, "reminders": 0, "obligations_due": 0, "overdue": 0, "escalated": 0}
    out["activated"] = Contract.objects.filter(organization=org, status="executed", effective_on__lte=today).update(status="active")
    horizon = max(pol.renewal_reminder_days or DEFAULT_REMINDERS)
    for c in Contract.objects.filter(organization=org, status__in=["active", "expiring"], ends_on__isnull=False).select_related("owner", "business_owner", "legal_owner"):
        if c.ends_on < today:
            c.status = "expired"
            c.save(update_fields=["status", "updated_at"])
            ev(c, "status", "Expired" + (" — automatic renewal is not applied by the system; confirm the renewal" if c.renewal_type == "automatic" else ""), None,
               "active", "expired")
            out["expired"] += 1
            continue
        if c.status == "active" and (c.ends_on - today).days <= horizon:
            c.status = "expiring"
            c.save(update_fields=["status", "updated_at"])
            out["expiring"] += 1
        nd = notice_deadline(c)
        if nd and not c.renewal_decision and (nd - today).days in (pol.renewal_reminder_days or DEFAULT_REMINDERS):
            what = "auto-renews unless notice is given" if c.renewal_type == "automatic" else "expires"
            for u in {c.owner, c.business_owner, c.legal_owner} - {None}:
                notify(u, "legal.renewal", f"{c.number} {what} — notice by {nd:%d %b %Y}", body=c.title, link=f"/legal/contracts/{c.pk}", module="legal",
                       priority="high" if (nd - today).days <= 30 else "normal", dedupe_key=f"legal-ren-{c.pk}-{today}")
                out["reminders"] += 1
    obl = Obligation.objects.filter(organization=org, contract__status__in=LIVE).select_related("owner", "contract__legal_owner", "contract__business_owner")
    out["obligations_due"] = obl.filter(status="upcoming", due_on__lte=today + timedelta(days=7)).update(status="due")
    steps = pol.obligation_escalation_days or [1, 3, 7]
    for o in obl.filter(status__in=["upcoming", "due"], due_on__lt=today):
        o.status = "overdue"
        o.save(update_fields=["status", "updated_at"])
        out["overdue"] += 1
    for o in obl.filter(status="overdue"):
        days = (today - o.due_on).days
        level = sum(1 for s in steps if days >= s)
        if level > o.escalation_level:
            from apps.people.models import Employee

            who = [None, (Employee.objects.filter(user=o.owner).select_related("manager__user").first() or None), o.contract.legal_owner, o.contract.business_owner]
            target = who[min(level, 3)]
            target = getattr(getattr(target, "manager", None), "user", None) if level == 1 else target
            if target:
                notify(target, "legal.escalation", f"Overdue obligation {o.number} ({days} days)", body=f"{o.title} — {o.contract.number}",
                       link=f"/legal/obligations?open={o.pk}", module="legal", priority="high", dedupe_key=f"legal-esc-{o.pk}-{level}")
            o.escalation_level = level
            o.save(update_fields=["escalation_level", "updated_at"])
            out["escalated"] += 1
    return out
