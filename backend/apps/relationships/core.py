"""Organizations, relationships, onboarding, verification, documents, risk, lifecycle and supplier terms.

Every change to a live relationship goes through the approval engine (requester ≠ approver) and is applied to the
record that already runs it: partners.services.transition() for partners, the procurement Supplier for suppliers,
the supplychain Carrier for carriers. History is never deleted.
"""

from __future__ import annotations

import re
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance import ledger
from apps.workflows import engine
from apps.workflows.hooks import on_decision
from apps.workspace.notify import notify

from .models import (ComplianceDocument, ComplianceRule, ExternalOrganization, LifecycleAction, Offboarding, OnboardingCase, OnboardingTemplate,
                     Relationship, RiskAssessment, SupplierTerms, VerificationCheck)

RISK_ORDER = {"low": 0, "medium": 1, "high": 2, "critical": 3}
OFFBOARDING = ["Operational closure (no new orders / POs)", "Outstanding orders completed or cancelled", "Outstanding payments & settlements (Finance)",
               "Inventory / asset reconciliation", "Contract closure", "Access revoked (portal / partner app users)", "Documents retained per policy",
               "Final settlement confirmed by Finance", "Deactivated in all channels"]


def num(org, key):
    return ledger.next_number(org, key)


def get(qs, pk, what="Not found."):
    try:
        obj = qs.filter(pk=pk).first() if pk else None
    except Exception:  # malformed id
        obj = None
    if obj is None:
        raise DomainError(what, code="not_found", status_code=404)
    return obj


def _norm(s: str) -> str:
    s = re.sub(r"\b(pvt|private|ltd|limited|llp|inc|co|company|india|the)\b", " ", (s or "").lower())
    return re.sub(r"[^a-z0-9]", "", s)


def duplicates(org, d: dict, exclude=None) -> list[dict]:
    """Possible matches by name, tax ids, registration, phone, email, domain. Shown for review — never merged automatically."""
    out = []
    qs = ExternalOrganization.objects.filter(organization=org)
    if exclude:
        qs = qs.exclude(pk=exclude)
    name = _norm(d.get("legal_name", ""))
    q = Q(pk__in=[])
    for f in ("tax_id", "pan", "registration_number", "phone", "email", "domain"):
        v = str(d.get(f) or "").strip()
        if v:
            q |= Q(**{f"{f}__iexact": v})
    for o in qs.filter(q)[:20]:
        why = [f for f in ("tax_id", "pan", "registration_number", "phone", "email", "domain") if str(d.get(f) or "").strip() and
               str(getattr(o, f)).lower() == str(d.get(f)).strip().lower()]
        out.append({"id": str(o.pk), "code": o.code, "name": str(o), "why": why})
    if name:
        for o in qs.exclude(pk__in=[x["id"] for x in out])[:5000]:
            if _norm(o.legal_name) == name or (o.trading_name and _norm(o.trading_name) == name):
                out.append({"id": str(o.pk), "code": o.code, "name": str(o), "why": ["name"]})
    return out


ORG_FIELDS = ("legal_name", "trading_name", "org_type", "industry", "business_category", "registration_number", "tax_id", "pan", "country", "state", "city",
              "address", "postal_code", "website", "domain", "phone", "email")


def create_org(request, ctx, d: dict) -> ExternalOrganization:
    ctx.require("partners.organization.create")
    if not str(d.get("legal_name", "")).strip():
        raise DomainError("Enter the legal name.", code="validation_error", details={"legalName": ["Required."]})
    gst = str(d.get("tax_id") or "").strip().upper()
    if gst and str(d.get("country") or "IN") == "IN" and not re.fullmatch(r"\d{2}[A-Z]{5}\d{4}[A-Z][A-Z\d]Z[A-Z\d]", gst):
        raise DomainError("That doesn't look like a valid GSTIN.", code="validation_error", details={"taxId": ["Check the GSTIN."]})
    dups = duplicates(ctx.organization, d)
    if dups and not d.get("confirm_not_duplicate"):
        raise DomainError("This organization may already exist. Review the matches; one organization can hold several relationships.",
                          code="possible_duplicate", status_code=409, details={"duplicates": dups})
    vals = {f: str(d.get(f) or "").strip()[:300] for f in ORG_FIELDS if f in d}
    vals["tax_id"] = gst
    o = ExternalOrganization.objects.create(organization=ctx.organization, code=num(ctx.organization, "ext_org"), owner_id=d.get("owner_id") or request.user.pk,
                                            org_unit_id=d.get("org_unit_id") or None, created_by=request.user, **vals)
    record(request, "partners.organization.created", category="data", module="partners", resource=o,
           new={"code": o.code, "name": o.legal_name, "duplicates_acknowledged": bool(dups)})
    return o


def update_org(request, ctx, o: ExternalOrganization, d: dict) -> ExternalOrganization:
    ctx.require("partners.organization.edit")
    old = {f: getattr(o, f) for f in ORG_FIELDS if f in d}
    for f in ORG_FIELDS:
        if f in d:
            setattr(o, f, str(d[f] or "").strip()[:300])
    if "ownership" in d:
        ctx.require("partners.ownership.view")
        o.ownership = d["ownership"] or []
    o.save()
    record(request, "partners.organization.changed", category="data", module="partners", resource=o, old={k: str(v) for k, v in old.items()},
           new={k: str(getattr(o, k)) for k in old}, sensitive="ownership" in d)
    return o


# ---------------------------------------------------------------------------------------------------------------------
# Relationships
# ---------------------------------------------------------------------------------------------------------------------
def create_relationship(request, ctx, o: ExternalOrganization, d: dict) -> Relationship:
    ctx.require("partners.organization.edit")
    kind = d.get("kind")
    if kind not in Relationship.Kind.values:
        raise DomainError("Choose the relationship type.", code="validation_error")
    from apps.partners.models import Partner
    from apps.procurement.models import Supplier
    from apps.supplychain.models import Carrier

    partner = get(Partner.objects.all(), d["partner_id"], "Partner not found.") if d.get("partner_id") else None
    supplier = get(Supplier.objects.filter(organization=ctx.organization), d["supplier_id"], "Supplier not found.") if d.get("supplier_id") else None
    carrier = get(Carrier.objects.filter(organization=ctx.organization), d["carrier_id"], "Carrier not found.") if d.get("carrier_id") else None
    if kind in Relationship.PARTNER_KINDS and (supplier or carrier):
        raise DomainError("A partner relationship links to a partner record only. Add a separate supplier relationship if Click also buys from them.",
                          code="relationship_mismatch")
    if kind in Relationship.SUPPLIER_KINDS and (partner or carrier):
        raise DomainError("A supplier relationship links to a procurement supplier only.", code="relationship_mismatch")
    if kind in Relationship.CARRIER_KINDS and (partner or supplier):
        raise DomainError("A carrier relationship links to a carrier record only.", code="relationship_mismatch")
    for field, obj in (("partner", partner), ("supplier", supplier), ("carrier", carrier)):
        if obj is not None and Relationship.objects.filter(**{field: obj}).exists():
            raise DomainError(f"That {field} already belongs to a relationship.", code="duplicate", status_code=409)
    if o.relationships.filter(kind=kind).exclude(status__in=["terminated", "offboarded", "archived"]).exists():
        raise DomainError("This organization already has an open relationship of that type.", code="duplicate", status_code=409)
    linked_active = (partner and partner.status == "active") or (supplier and supplier.status == "active") or (carrier and carrier.status == "active")
    r = Relationship.objects.create(organization=ctx.organization, number=num(ctx.organization, "relationship"), external=o, kind=kind, partner=partner,
                                    supplier=supplier, carrier=carrier, category=str(d.get("category", ""))[:80], commercial_model=d.get("commercial_model") or "",
                                    territory=d.get("territory") or [], capabilities=d.get("capabilities") or [], owner_id=d.get("owner_id") or request.user.pk,
                                    org_unit_id=d.get("org_unit_id") or o.org_unit_id, created_by=request.user,
                                    status="active" if linked_active else "application", activated_at=timezone.now() if linked_active else None)
    record(request, "partners.relationship.created", category="data", module="partners", resource=r,
           new={"org": o.code, "kind": kind, "linked": str(partner or supplier or carrier or "—"), "status": r.status})
    return r


def link_existing(org) -> int:
    """Brings existing partners, suppliers and carriers under the organization master (one org per legal entity,
    matched on tax id / name). Idempotent; never merges two different organizations."""
    from apps.partners.models import Partner
    from apps.procurement.models import Supplier
    from apps.supplychain.models import Carrier

    made = 0

    def org_for(name, tax="", city="", email=""):
        o = (ExternalOrganization.objects.filter(organization=org, tax_id__iexact=tax).first() if tax else None) or \
            next((x for x in ExternalOrganization.objects.filter(organization=org) if _norm(x.legal_name) == _norm(name)), None)
        if o is None:
            o = ExternalOrganization.objects.create(organization=org, code=num(org, "ext_org"), legal_name=name[:200], tax_id=(tax or "")[:20], city=city[:80],
                                                    email=email or "", status="active")
        return o

    for s in Supplier.objects.filter(organization=org).exclude(pk__in=Relationship.objects.filter(supplier__isnull=False).values("supplier_id")):
        o = org_for(s.legal_name, s.tax_id, s.city, s.email)
        kind = {"manufacturer": "manufacturer", "distributor": "distributor", "contractor": "contractor", "technology": "technology_provider",
                "professional": "professional_service", "consultant": "professional_service"}.get(s.supplier_type, "supplier")
        Relationship.objects.create(organization=org, number=num(org, "relationship"), external=o, kind=kind, supplier=s,
                                    status="active" if s.status == "active" else "under_review", activated_at=timezone.now() if s.status == "active" else None,
                                    category=", ".join(c.name for c in s.categories.all())[:80])
        made += 1
    for p in Partner.objects.filter(partner_code__isnull=False).exclude(pk__in=Relationship.objects.filter(partner__isnull=False).values("partner_id")):
        o = org_for(p.business_name or str(p))
        kind = {"restaurant": "restaurant_partner", "driver": "driver_partner", "hotel": "hotel_partner", "pharmacy": "pharmacy_partner",
                "parcel": "parcel_partner", "travel": "travel_partner"}.get(p.partner_type.slug if hasattr(p.partner_type, "slug") else "", "marketplace_partner")
        status = {"active": "active", "suspended": "temporarily_suspended", "inactive": "terminated", "rejected": "under_review",
                  "verified": "approved"}.get(p.status, "under_review")
        Relationship.objects.create(organization=org, number=num(org, "relationship"), external=o, kind=kind, partner=p, status=status,
                                    category=p.category.name if p.category_id else "", activated_at=timezone.now() if status == "active" else None)
        made += 1
    for c in Carrier.objects.filter(organization=org).exclude(kind="own_fleet").exclude(pk__in=Relationship.objects.filter(carrier__isnull=False).values("carrier_id")):
        o = org_for(str(c.supplier) if c.supplier_id else c.name)
        Relationship.objects.create(organization=org, number=num(org, "relationship"), external=o, kind="3pl" if c.kind == "3pl" else "carrier", carrier=c,
                                    status="active" if c.status == "active" else "under_review")
        made += 1
    return made


# ---------------------------------------------------------------------------------------------------------------------
# Onboarding, verification, documents
# ---------------------------------------------------------------------------------------------------------------------
def start_onboarding(request, ctx, r: Relationship, template_code: str | None = None) -> OnboardingCase:
    ctx.require("partners.onboarding.manage")
    if r.status in ("active", "terminated", "offboarded", "archived"):
        raise DomainError("Onboarding is for new relationships.", code="invalid_state", status_code=409)
    if r.onboarding.filter(status__in=["open", "pending_approval"]).exists():
        raise DomainError("An onboarding case is already open.", code="duplicate", status_code=409)
    tpl = OnboardingTemplate.objects.filter(organization=ctx.organization, code=template_code).first() if template_code else \
        next((t for t in OnboardingTemplate.objects.filter(organization=ctx.organization, is_active=True) if r.kind in (t.applies_to or [])), None)
    if tpl is None:
        raise DomainError("No onboarding template applies — create one in settings.", code="no_template")
    case = OnboardingCase.objects.create(organization=ctx.organization, number=num(ctx.organization, "onboarding"), relationship=r, template=tpl,
                                         items=[{**i, "status": "pending"} for i in tpl.items], started_by=request.user)
    for chk in required_checks(r):
        VerificationCheck.objects.get_or_create(relationship=r, check_key=chk, defaults={"method": "document"})
    Relationship.objects.filter(pk=r.pk).update(status="onboarding", stage="onboarding")
    record(request, "partners.onboarding.started", category="data", module="partners", resource=case, new={"template": tpl.code})
    return case


def required_checks(r: Relationship) -> list[str]:
    out = []
    for rule in ComplianceRule.objects.filter(organization=r.organization, is_active=True):
        if rule.kinds and r.kind not in rule.kinds:
            continue
        if rule.country and rule.country != r.external.country:
            continue
        if rule.category and rule.category.lower() not in (r.category or "").lower():
            continue
        if rule.min_risk and RISK_ORDER[r.risk_level] < RISK_ORDER[rule.min_risk]:
            continue
        out += [c for c in rule.required_checks if c not in out]
    return out


def required_documents(r: Relationship) -> list[str]:
    out = []
    for rule in ComplianceRule.objects.filter(organization=r.organization, is_active=True):
        if (not rule.kinds or r.kind in rule.kinds) and (not rule.country or rule.country == r.external.country):
            out += [d for d in rule.required_documents if d not in out]
    return out


def update_item(request, ctx, case: OnboardingCase, key: str, status: str, note="", evidence=""):
    ctx.require("partners.onboarding.manage")
    if case.status not in ("open", "rejected"):
        raise DomainError("This case is closed or awaiting approval.", code="invalid_state", status_code=409)
    if status not in ("pending", "done", "waived", "na"):
        raise DomainError("Choose done, waived, not applicable or pending.", code="validation_error")
    items = case.items
    it = next((i for i in items if i["key"] == key), None)
    if it is None:
        raise DomainError("Unknown checklist item.", code="not_found", status_code=404)
    if status == "waived" and it.get("required") and not note.strip():
        raise DomainError("Waiving a required item needs a reason.", code="reason_required")
    it.update({"status": status, "by": request.user.full_name, "at": timezone.now().isoformat(), "note": note[:300], "evidence": evidence[:300]})
    case.items = items
    case.status = "open"
    case.save(update_fields=["items", "status", "updated_at"])
    return case


def record_check(request, ctx, r: Relationship, d: dict) -> VerificationCheck:
    """A person records what they verified and how. Provider results only arrive through a real provider integration."""
    ctx.require("partners.compliance.manage")
    check = d.get("check")
    if check not in VerificationCheck.CHECKS:
        raise DomainError("Choose what was verified.", code="validation_error")
    status, method = d.get("status"), d.get("method") or "document"
    if status not in ("passed", "failed", "pending") or method not in ("document", "callback"):
        raise DomainError("Record a document review or call-back with passed / failed.", code="validation_error")
    if status != "pending" and not str(d.get("evidence", "")).strip():
        raise DomainError("Say what evidence was checked.", code="evidence_required")
    v, _ = VerificationCheck.objects.update_or_create(relationship=r, check_key=check, defaults={
        "method": method, "status": status, "evidence": str(d.get("evidence", ""))[:300], "note": str(d.get("note", ""))[:300], "checked_by": request.user,
        "checked_at": timezone.now(), "provider": "", "provider_reference": ""})
    record(request, "partners.verification.recorded", category="data", module="partners", resource=r, new={"check": check, "status": status, "method": method})
    return v


def add_document(request, ctx, r: Relationship, d: dict) -> ComplianceDocument:
    ctx.require("partners.compliance.manage")
    if not str(d.get("doc_type", "")).strip():
        raise DomainError("Choose the document type.", code="validation_error")
    doc = ComplianceDocument.objects.create(relationship=r, doc_type=str(d["doc_type"])[:40], number=str(d.get("number", ""))[:60],
                                            document_id=d.get("document_id") or None, issued_on=d.get("issued_on") or None, expires_on=d.get("expires_on") or None,
                                            uploaded_by=request.user, note=str(d.get("note", ""))[:300])
    record(request, "partners.document.added", category="data", module="partners", resource=r, new={"type": doc.doc_type, "expires": str(doc.expires_on)})
    return doc


def verify_document(request, ctx, doc: ComplianceDocument, status: str, note=""):
    ctx.require("partners.compliance.manage")
    if doc.uploaded_by_id == request.user.pk:
        raise DomainError("Someone other than the uploader verifies a document.", code="segregation_of_duties", status_code=403)
    if status not in ("verified", "rejected"):
        raise DomainError("Verify or reject.", code="validation_error")
    if status == "verified" and doc.expires_on and doc.expires_on < timezone.localdate():
        raise DomainError("This document has expired.", code="expired", status_code=409)
    doc.status, doc.verified_by, doc.verified_at, doc.note = status, request.user, timezone.now(), note[:300] or doc.note
    doc.save()
    record(request, "partners.document.verified", category="data", module="partners", resource=doc.relationship, new={"type": doc.doc_type, "status": status})
    return doc


def readiness(r: Relationship) -> dict:
    """What still blocks activation: open required checklist items, checks not passed, required documents missing."""
    case = r.onboarding.order_by("-created_at").first()
    items = [i for i in (case.items if case else []) if i.get("required") and i.get("status") not in ("done", "waived", "na")]
    checks = {c.check_key: c.status for c in r.checks.all()}
    missing_checks = [c for c in required_checks(r) if checks.get(c) != "passed"]
    docs = {d.doc_type for d in r.documents.filter(status="verified")}
    missing_docs = [d for d in required_documents(r) if d not in docs]
    return {"ready": bool(case) and not items and not missing_checks and not missing_docs, "case": case.number if case else None,
            "open_items": [i["label"] for i in items], "checks": missing_checks, "documents": missing_docs}


def submit_activation(request, ctx, r: Relationship) -> OnboardingCase:
    ctx.require("partners.onboarding.manage")
    case = r.onboarding.filter(status__in=["open", "rejected"]).order_by("-created_at").first()
    if case is None:
        raise DomainError("Start onboarding first.", code="invalid_state", status_code=409)
    rd = readiness(r)
    if not rd["ready"]:
        raise DomainError("Onboarding isn't complete.", code="onboarding_incomplete", status_code=409, details=rd)
    case.approval = engine.submit(request, "partners.activation", title=f"Activate {r.get_kind_display().lower()}: {r.external}",
                                  description=f"{r.number} · onboarding {case.number} complete", org_unit=r.org_unit, resource_type="partners.relationship",
                                  resource_id=str(r.pk))
    case.status = "pending_approval"
    case.save(update_fields=["approval", "status", "updated_at"])
    return case


def _decider(req):
    step = req.steps.filter(status="approved").order_by("-sequence").first()
    return step.decided_by if step else None


@on_decision("partners.activation")
def _activation_decided(req, outcome):
    r = Relationship.objects.filter(pk=req.resource_id).select_related("partner", "supplier", "carrier", "external").first()
    case = r.onboarding.filter(status="pending_approval").first() if r else None
    if case is None:
        return
    if outcome != "approved":
        OnboardingCase.objects.filter(pk=case.pk).update(status="rejected")
        return
    who = _decider(req)
    with transaction.atomic():
        _apply_status(r, "activate", who, "Onboarding complete — activation approved")
        case.status, case.completed_at = "completed", timezone.now()
        case.save(update_fields=["status", "completed_at", "updated_at"])
        LifecycleAction.objects.create(organization=r.organization, relationship=r, action="activate", reason="Onboarding complete", status="applied",
                                       previous_status=r.status, requested_by=req.requested_by, approval=req, applied_at=timezone.now())
        Relationship.objects.filter(pk=r.pk).update(status="active", stage="operations", activated_at=timezone.now())
        ExternalOrganization.objects.filter(pk=r.external_id, status="prospect").update(status="active")
    if case.started_by:
        notify(case.started_by, "approval_result", f"{r.external} is active", link=f"/partners/relationships?open={r.pk}", module="partners")


# ---------------------------------------------------------------------------------------------------------------------
# Lifecycle: suspend / restrict / investigate / reinstate / terminate / expand — applied to the real record
# ---------------------------------------------------------------------------------------------------------------------
def _apply_status(r: Relationship, action: str, who, note: str, details: dict | None = None):
    """Apply to the operational record. Partner status follows the partner app's own transition rules."""
    from apps.partners import services as partner_svc

    details = details or {}
    if r.partner_id:
        p = r.partner
        target = {"activate": "active", "reinstate": "active", "suspend": "suspended", "investigate": "suspended", "terminate": "inactive"}.get(action)
        if action == "activate" and p.status == "verification_pending":
            partner_svc.review_verification(p, approve=True, reviewer=who, note=note)
            p.refresh_from_db()
        if action == "restrict" and details.get("no_new_orders"):
            from apps.partners.listing import close_for_customers

            close_for_customers(p)  # stores stop accepting orders too, not just the partner flag
        if target and p.status != target:
            if target == "inactive" and p.status == "suspended":
                partner_svc.transition(p, "inactive", actor=who, note=note)
            elif target in partner_svc.TRANSITIONS.get(p.status, set()):
                partner_svc.transition(p, target, actor=who, note=note)
            else:
                raise DomainError(f"The partner record is {p.status}; it can't become {target} from here.", code="invalid_partner_state", status_code=409)
            if target != "active":
                from apps.partners.listing import close_for_customers

                close_for_customers(p)
    if r.supplier_id:
        from apps.procurement.models import SupplierStatusEvent

        s = r.supplier
        before = (s.status, s.preference)
        if action in ("activate", "reinstate"):
            s.status, s.preference, s.restriction_reason = "active", "approved" if s.preference in ("restricted", "blocked", "conditional") else s.preference, ""
        elif action in ("suspend", "investigate"):
            s.preference, s.restriction_reason = "blocked", note[:300]
        elif action == "restrict":
            s.preference, s.restriction_reason = "restricted", note[:300]
        elif action == "terminate":
            s.status, s.preference, s.restriction_reason = "inactive", "blocked", note[:300]
        s.save(update_fields=["status", "preference", "restriction_reason", "updated_at"])
        SupplierStatusEvent.objects.create(supplier=s, from_value=before[1][:20], to_value=s.preference[:20],
                                           reason_category="fraud_investigation" if action == "investigate" else "other_approved",
                                           note=f"[{action}: status {before[0]} → {s.status}] {note}"[:300], by=who)
    if r.carrier_id:
        c = r.carrier
        c.status = {"activate": "active", "reinstate": "active", "suspend": "suspended", "investigate": "suspended", "terminate": "inactive"}.get(action, c.status)
        c.save(update_fields=["status", "updated_at"])


TARGET = {"suspend": "temporarily_suspended", "restrict": "restricted", "investigate": "under_investigation", "reinstate": "active", "terminate": "terminated",
          "expand": None}
ALLOWED_FROM = {"suspend": ("active", "restricted"), "restrict": ("active",), "investigate": ("active", "restricted", "temporarily_suspended"),
                "reinstate": ("temporarily_suspended", "restricted", "under_investigation"), "terminate": ("active", "restricted", "temporarily_suspended",
                                                                                                          "under_investigation", "onboarding", "approved"),
                "expand": ("active",)}


def request_action(request, ctx, r: Relationship, d: dict) -> LifecycleAction:
    ctx.require("partners.lifecycle.request")
    action = d.get("action")
    if action not in TARGET:
        raise DomainError("Choose the action.", code="validation_error")
    if r.status not in ALLOWED_FROM[action]:
        raise DomainError(f"A {r.get_status_display().lower()} relationship can't be {action}d.", code="invalid_state", status_code=409)
    reason = str(d.get("reason", "")).strip()
    if len(reason) < 10:
        raise DomainError("Give the reason and evidence (it is kept with the relationship's history).", code="reason_required")
    if r.actions.filter(status="pending_approval").exists():
        raise DomainError("Another change is already awaiting approval.", code="duplicate", status_code=409)
    if action == "reinstate" and r.corrective_actions.exclude(status="closed").exists():
        raise DomainError("Close the open corrective actions before reinstating.", code="corrective_actions_open", status_code=409)
    details = d.get("details") or {}
    if action == "restrict" and not any(details.get(k) for k in ("no_new_orders", "blocked_cities", "no_new_pos", "capabilities_removed")):
        raise DomainError("Say what is restricted (new orders, cities, new POs, capabilities).", code="validation_error")
    with transaction.atomic():
        a = LifecycleAction.objects.create(organization=r.organization, relationship=r, action=action, reason=reason, details=details,
                                           effective_date=d.get("effective_date") or timezone.localdate(), previous_status=r.status, requested_by=request.user)
        a.approval = engine.submit(request, "partners.lifecycle", title=f"{a.get_action_display()}: {r.external} ({r.get_kind_display()})", description=reason,
                                   org_unit=r.org_unit, resource_type="partners.lifecycle", resource_id=str(a.pk), priority="high" if action in ("suspend", "terminate") else "normal")
        a.save(update_fields=["approval", "updated_at"])
    record(request, "partners.lifecycle.requested", category="data", module="partners", resource=r, new={"action": action, "reason": reason[:200]})
    return a


@on_decision("partners.lifecycle")
def _lifecycle_decided(req, outcome):
    a = LifecycleAction.objects.filter(pk=req.resource_id, status="pending_approval").select_related("relationship", "relationship__partner",
                                                                                                     "relationship__supplier", "relationship__carrier").first()
    if a is None:
        return
    if outcome != "approved":
        LifecycleAction.objects.filter(pk=a.pk).update(status="rejected")
        return
    r, who = a.relationship, _decider(req)
    with transaction.atomic():
        _apply_status(r, a.action, who, a.reason, a.details)
        upd = {"updated_at": timezone.now()}
        if TARGET[a.action]:
            upd["status"] = TARGET[a.action]
        if a.action == "restrict":
            upd["restrictions"] = {**(r.restrictions or {}), **a.details}
        if a.action == "reinstate":
            upd["restrictions"] = {}
        if a.action == "expand":
            upd["territory"] = sorted(set((r.territory or []) + list(a.details.get("cities") or [])))
            upd["capabilities"] = sorted(set((r.capabilities or []) + list(a.details.get("capabilities") or [])))
        Relationship.objects.filter(pk=r.pk).update(**upd)
        a.status, a.applied_at = "applied", timezone.now()
        a.save(update_fields=["status", "applied_at", "updated_at"])
        if a.action == "terminate":
            Offboarding.objects.get_or_create(relationship=r, defaults={"organization": r.organization, "started_by": who,
                                                                        "checklist": [{"label": x, "done": False} for x in OFFBOARDING]})
    notify(a.requested_by, "approval_result", f"{a.get_action_display()} applied: {r.external}", link=f"/partners/relationships?open={r.pk}", module="partners")


def restrictions_for(partner=None, supplier=None) -> dict:
    """Integration point for order intake / purchasing: the active restrictions on a partner or supplier."""
    r = Relationship.objects.filter(Q(partner=partner) if partner else Q(supplier=supplier)).first() if (partner or supplier) else None
    return (r.restrictions or {}) if r else {}


def offboarding_step(request, ctx, ob: Offboarding, index: int, done: bool, note=""):
    ctx.require("partners.lifecycle.request")
    items = ob.checklist
    if not 0 <= index < len(items):
        raise DomainError("Unknown step.", code="not_found", status_code=404)
    items[index].update({"done": bool(done), "by": request.user.full_name, "at": timezone.now().isoformat(), "note": note[:300]})
    ob.checklist = items
    if all(i["done"] for i in items):
        ob.status, ob.completed_at = "completed", timezone.now()
        Relationship.objects.filter(pk=ob.relationship_id).update(status="offboarded")
    ob.save()
    record(request, "partners.offboarding.step", category="data", module="partners", resource=ob.relationship, new={"step": items[index]["label"], "done": done})
    return ob


# ---------------------------------------------------------------------------------------------------------------------
# Risk (explainable) & supplier terms
# ---------------------------------------------------------------------------------------------------------------------
def assess_risk(request, ctx, r: Relationship, extra_factors: list | None = None, mitigation="") -> RiskAssessment:
    """Rule-based factors from recorded data + reviewer factors. Each factor says why. Triggers review, not punishment."""
    from .quality import measured

    ctx.require("partners.risk.manage") if ctx else None
    today = timezone.localdate()
    f = []
    expired = r.documents.filter(expires_on__lt=today).exclude(status="rejected").count()
    if expired:
        f.append({"factor": "compliance", "level": "high", "reason": f"{expired} document(s) expired", "source": "documents"})
    failed = r.checks.filter(status="failed").count()
    if failed:
        f.append({"factor": "compliance", "level": "high", "reason": f"{failed} verification check(s) failed", "source": "verification"})
    m = measured(r, 90)
    if m.get("cancellation_pct") is not None and m["cancellation_pct"] > 10:
        f.append({"factor": "operational", "level": "medium", "reason": f"Cancellation rate {m['cancellation_pct']}% (90 days)", "source": "orders"})
    if m.get("on_time_pct") is not None and m["on_time_pct"] < 85:
        f.append({"factor": "delivery_performance", "level": "medium", "reason": f"On-time {m['on_time_pct']}% (90 days)", "source": m.get("on_time_source", "")})
    if m.get("rejection_pct") is not None and m["rejection_pct"] > 5:
        f.append({"factor": "service_quality", "level": "medium", "reason": f"Goods rejected {m['rejection_pct']}%", "source": "goods receipts"})
    if r.disputes.exclude(status__in=["resolved", "closed"]).count() >= 2:
        f.append({"factor": "dependency", "level": "medium", "reason": "Two or more open disputes", "source": "disputes"})
    if r.flags.filter(status__in=["open", "investigating"]).exists():
        f.append({"factor": "fraud_indicators", "level": "high", "reason": "Open anomaly flag under review (not a finding)", "source": "flags"})
    for x in extra_factors or []:
        if x.get("factor") and x.get("level") in RISK_ORDER and x.get("reason"):
            f.append({**x, "source": "reviewer"})
    score = min(100, sum({"low": 5, "medium": 15, "high": 30, "critical": 50}[x["level"]] for x in f))
    level = "critical" if score >= 70 else "high" if score >= 40 else "medium" if score >= 15 else "low"
    ra = RiskAssessment.objects.create(relationship=r, factors=f, score=score, level=level, mitigation=mitigation, assessed_by=request.user if request else None,
                                       review_requested=level in ("high", "critical"))
    Relationship.objects.filter(pk=r.pk).update(risk_level=level)
    if RISK_ORDER[level] > RISK_ORDER[r.external.risk_level]:
        ExternalOrganization.objects.filter(pk=r.external_id).update(risk_level=level)
    if request:
        record(request, "partners.risk.assessed", category="data", module="partners", resource=r, new={"score": score, "level": level})
    return ra


def propose_terms(request, ctx, r: Relationship, d: dict) -> SupplierTerms:
    ctx.require("partners.terms.manage")
    if r.supplier_id is None:
        raise DomainError("Supplier terms apply to supplier relationships.", code="relationship_mismatch")
    days = int(d.get("payment_terms_days") or 30)
    if not 0 <= days <= 180:
        raise DomainError("Payment terms between 0 and 180 days.", code="validation_error")
    with transaction.atomic():
        t = SupplierTerms.objects.create(relationship=r, payment_terms_days=days, credit_limit=d.get("credit_limit") or None, lead_time_days=d.get("lead_time_days") or None,
                                         moq=str(d.get("moq", ""))[:80], delivery_terms=str(d.get("delivery_terms", ""))[:80], discounts=str(d.get("discounts", ""))[:200],
                                         rebates=str(d.get("rebates", ""))[:200], service_fees=str(d.get("service_fees", ""))[:200], contract_id=d.get("contract_id") or None,
                                         valid_from=d.get("valid_from") or timezone.localdate(), valid_to=d.get("valid_to") or None, created_by=request.user)
        t.approval = engine.submit(request, "partners.commercial", title=f"Supplier terms: {r.external}", description=f"Payment {days} days; lead time {t.lead_time_days or '—'} d",
                                   org_unit=r.org_unit, resource_type="partners.terms", resource_id=str(t.pk))
        t.save(update_fields=["approval", "updated_at"])
    record(request, "partners.terms.proposed", category="data", module="partners", resource=r, new={"payment_terms_days": days})
    return t


@on_decision("partners.commercial")
def _commercial_decided(req, outcome):
    if req.resource_type == "partners.terms":
        t = SupplierTerms.objects.filter(pk=req.resource_id, status="pending_approval").select_related("relationship__supplier").first()
        if t is None:
            return
        if outcome != "approved":
            SupplierTerms.objects.filter(pk=t.pk).update(status="rejected")
            return
        with transaction.atomic():
            SupplierTerms.objects.filter(relationship=t.relationship, status="active").update(status="superseded")
            t.status = "active"
            t.save(update_fields=["status", "updated_at"])
            s = t.relationship.supplier
            s.payment_terms_days = t.payment_terms_days  # Procurement uses it on new POs; Finance on AP
            s.save(update_fields=["payment_terms_days", "updated_at"])
            from apps.inventory.models import ItemSupplier

            if t.lead_time_days:
                ItemSupplier.objects.filter(supplier=s).update(lead_time_days=t.lead_time_days)
    elif req.resource_type == "partners.sla":
        from .models import Sla

        Sla.objects.filter(pk=req.resource_id, status="pending_approval").update(status="active" if outcome == "approved" else "retired")


def document_expiry(org, days=(90, 60, 30, 7)) -> list[dict]:
    today = timezone.localdate()
    out = []
    for d in ComplianceDocument.objects.filter(relationship__organization=org, expires_on__isnull=False, expires_on__lte=today + timedelta(days=max(days))) \
            .exclude(status="rejected").select_related("relationship__external"):
        left = (d.expires_on - today).days
        out.append({"id": str(d.pk), "relationship_id": str(d.relationship_id), "organization": str(d.relationship.external), "type": d.doc_type, "number": d.number,
                    "expires": d.expires_on, "days_left": left, "bucket": "expired" if left < 0 else next(f"≤{x}" for x in sorted(days) if left <= x)})
    return sorted(out, key=lambda x: x["days_left"])
