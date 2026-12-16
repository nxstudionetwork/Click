"""
The partner's account in the Partner App: business profile (edits go to Click inspection), payout account,
wallet (from the Business OS finance records), settings, and the combined status & activity feed in the header.

Inspection: an edit never changes the live record. It becomes a PartnerChangeRequest and an approval request in the
Business OS (Approvals inbox, policy partners.profile_change / partners.payout_change, approved by Partner Managers).
On approval the hook below applies it in the approval's transaction and tells the partner; on rejection the partner
sees Click's reason and the live profile stays as it was.
"""

from __future__ import annotations

import re
import uuid
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.core.api.exceptions import ConflictError, DomainError

from .models import (Partner, PartnerAddress, PartnerAvailabilityEvent, PartnerChangeRequest, PartnerNotification,
                     PartnerPayoutAccount, PartnerSettings, PartnerStatusEvent)
from .schema import validate_details
from .services import configuration_for, primary_address

PROFILE_FIELDS = {"business_name": "Business name", "contact_name": "Contact person", "email": "Business email",
                  "business_phone": "Business phone", "website": "Website", "description": "About the business",
                  "logo_url": "Logo", "cover_url": "Cover photo"}
ADDRESS_FIELDS = {"line1": "Address line 1", "line2": "Address line 2", "landmark": "Landmark", "city": "City", "state": "State",
                  "postal_code": "PIN code", "latitude": "Latitude", "longitude": "Longitude", "service_area": "Service area",
                  "service_radius_km": "Service radius (km)"}
POLICY = {PartnerChangeRequest.Kind.PROFILE: "partners.profile_change", PartnerChangeRequest.Kind.PAYOUT: "partners.payout_change"}
IFSC = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")
UPI = re.compile(r"^[a-zA-Z0-9.\-_]{2,256}@[a-zA-Z]{2,64}$")
NOTIFY_CATEGORIES = [(c.value, c.label) for c in PartnerNotification.Category]


# --- profile -----------------------------------------------------------------------------------------------------

def _live_profile(partner: Partner) -> dict:
    p, a = partner.profile, primary_address(partner)
    out = {"business_name": partner.business_name, "contact_name": p.contact_name, "email": p.email, "business_phone": p.business_phone,
           "website": p.website, "description": p.description, "logo_url": p.logo_url, "cover_url": p.cover_url,
           "details": p.details or {}, "address": {}}
    if a:
        out["address"] = {k: (str(getattr(a, k)) if getattr(a, k) is not None else "") for k in ADDRESS_FIELDS}
    return out


def completion(partner: Partner) -> dict:
    """What the partner still needs to set up so customers see a complete profile."""
    live = _live_profile(partner)
    config = configuration_for(partner.category)
    _, detail_errors = validate_details(config["fields"], live["details"])
    checks = [("logo", "Add your logo", bool(live["logo_url"])),
              ("description", "Describe your business", bool(live["description"])),
              ("email", "Add a business email", bool(live["email"])),
              ("details", "Complete your business details", not detail_errors),
              ("address", "Add your address", bool(live["address"]))]
    if not config["identity"]["individual"]:
        checks.append(("cover", "Add a cover photo", bool(live["cover_url"])))
    done = sum(1 for *_, ok in checks if ok)
    return {"percent": round(done * 100 / len(checks)), "missing": [{"key": k, "label": label} for k, label, ok in checks if not ok]}


def _pending(partner: Partner, kind: str) -> PartnerChangeRequest | None:
    return partner.change_requests.filter(kind=kind, status=PartnerChangeRequest.Status.PENDING).first()


def change_dict(c: PartnerChangeRequest | None) -> dict | None:
    if c is None:
        return None
    return {"id": str(c.id), "kind": c.kind, "status": c.status, "status_label": c.get_status_display(), "review_note": c.review_note,
            "submitted_at": c.created_at.isoformat(), "decided_at": c.decided_at.isoformat() if c.decided_at else None,
            "reference": c.approval.reference if c.approval_id else "",
            "changes": [{"field": f, "label": v["label"], "old": v["old"], "new": v["new"]} for f, v in c.changes.items()]}


def profile_view(partner: Partner) -> dict:
    from .serializers import _client_configuration

    config = configuration_for(partner.category)
    last = partner.change_requests.filter(kind="profile").exclude(status="pending").first()
    return {
        "live": _live_profile(partner),
        "pending": change_dict(_pending(partner, "profile")),
        "last_decision": change_dict(last) if last and last.decided_at and last.decided_at > timezone.now() - timedelta(days=14) else None,
        "completion": completion(partner),
        "fields": _client_configuration(config)["fields"], "identity": config["identity"], "location": config["location"],
        "category": {"slug": partner.category.slug, "name": partner.category.name, "type": partner.partner_type.name},
    }


def _clean_profile(partner: Partner, data: dict) -> dict:
    """Validate a full edit with the onboarding rules. Returns {field: value} for the live-record fields."""
    from .serializers import LocationSerializer, ProfileSerializer

    live = _live_profile(partner)
    config = configuration_for(partner.category)
    merged = {**{k: live[k] for k in PROFILE_FIELDS}, **{k: data[k] for k in PROFILE_FIELDS if k in data}}
    errors: dict = {}
    ps = ProfileSerializer(data={k: merged[k] for k in ("business_name", "contact_name", "email", "description")})
    if not ps.is_valid():
        errors.update(ps.errors)
    if config["identity"]["individual"]:
        merged["contact_name"] = merged["business_name"]
    elif not (merged.get("contact_name") or "").strip():
        errors["contact_name"] = ["Enter the contact person's name."]
    phone = re.sub(r"[\s-]", "", str(merged.get("business_phone") or ""))
    if phone and not re.fullmatch(r"\+?\d{8,15}", phone):
        errors["business_phone"] = ["Enter a valid phone number."]
    merged["business_phone"] = phone
    for k in ("logo_url", "cover_url"):
        v = str(merged.get(k) or "")
        if v and not (v.startswith("/media/") or v.startswith("https://")):
            errors[k] = ["Upload an image."]
    website = str(merged.get("website") or "").strip()
    if website and not website.startswith(("https://", "http://")):
        website = f"https://{website}"
    merged["website"] = website
    details = live["details"]
    if "details" in data:
        details, derrors = validate_details(config["fields"], data.get("details") or {})
        if derrors:
            errors["details"] = derrors
    address = live["address"]
    if "address" in data:
        merged_addr = {**live["address"], **(data.get("address") or {})}
        ls = LocationSerializer(data={k: v for k, v in merged_addr.items() if v not in ("", None)})
        if ls.is_valid():
            address = {k: ("" if ls.validated_data.get(k) is None else str(ls.validated_data.get(k))) for k in ADDRESS_FIELDS}
        else:
            errors["address"] = ls.errors
    if errors:
        raise DomainError("Please check the highlighted fields.", code="validation_error", details=errors)
    if ps.validated_data:
        merged.update({k: ps.validated_data.get(k, merged[k]) for k in ("business_name", "description")})
        merged["email"] = ps.validated_data.get("email", merged["email"])
    return {**{k: merged[k] or "" for k in PROFILE_FIELDS}, "details": details, "address": address}


def _diff(live: dict, new: dict, fields: list[dict] | None = None) -> dict:
    labels = {f["key"]: f["label"] for f in fields or []}
    out = {}
    for k, label in PROFILE_FIELDS.items():
        if (live[k] or "") != (new[k] or ""):
            out[k] = {"label": label, "old": live[k] or "", "new": new[k] or ""}
    for k in sorted(set(live["details"]) | set(new["details"])):
        if live["details"].get(k) != new["details"].get(k):
            out[f"details.{k}"] = {"label": labels.get(k, k.replace("_", " ").capitalize()), "old": live["details"].get(k, ""),
                                   "new": new["details"].get(k, "")}
    for k, label in ADDRESS_FIELDS.items():
        if (live["address"].get(k) or "") != (new["address"].get(k) or ""):
            out[f"address.{k}"] = {"label": label, "old": live["address"].get(k, ""), "new": new["address"].get(k, "")}
    return out


def _org():
    from apps.organization.models import Organization

    return Organization.objects.order_by("created_at").first()


def _submit_for_inspection(partner: Partner, user, kind: str, changes: dict, payload: dict, title: str) -> PartnerChangeRequest:
    from apps.workflows import engine

    if _pending(partner, kind):
        raise ConflictError("Your last change is still in inspection. Withdraw it to make a new one.", code="change_pending")
    with transaction.atomic():
        change = PartnerChangeRequest.objects.create(partner=partner, kind=kind, changes=changes, payload=payload, submitted_by=user)
        org = _org()
        if org is not None:
            lines = "\n".join(f"• {v['label']}: {v['old'] or '—'} → {v['new'] or '—'}" for v in changes.values())
            change.approval = engine.submit_external(
                org, POLICY[kind], requested_by=user, title=f"{title}: {partner.business_name} ({partner.partner_code})",
                description=f"{partner.category.name} · {partner.partner_code}\n{lines}", resource_type="partners.partnerchangerequest",
                resource_id=str(change.pk), metadata={"partner_code": partner.partner_code, "kind": kind,
                                                      "changes": {k: {"old": v["old"], "new": v["new"]} for k, v in changes.items()}})
            change.save(update_fields=["approval", "updated_at"])
    return change


def submit_profile_change(partner: Partner, user, data: dict) -> PartnerChangeRequest:
    if not partner.is_onboarded:
        raise ConflictError("Finish setting up your Partner profile first.", code="onboarding_incomplete")
    new = _clean_profile(partner, data)
    changes = _diff(_live_profile(partner), new, configuration_for(partner.category)["fields"])
    if not changes:
        raise DomainError("Nothing has changed.", code="no_changes")
    return _submit_for_inspection(partner, user, "profile", changes, new, "Partner profile change")


def withdraw(partner: Partner, user, change_id) -> None:
    from apps.workflows import engine

    with transaction.atomic():
        change = PartnerChangeRequest.objects.select_for_update().filter(partner=partner, pk=change_id).first()
        if change is None:
            raise DomainError("That change wasn't found.", code="not_found", status_code=404)
        if change.status != PartnerChangeRequest.Status.PENDING:
            raise ConflictError("Click has already decided this change.", code="already_decided")
        change.status, change.decided_at = PartnerChangeRequest.Status.WITHDRAWN, timezone.now()
        change.save(update_fields=["status", "decided_at", "updated_at"])
        if change.approval_id:
            engine.withdraw_external(change.approval, by=user, reason="Withdrawn by the partner")


def _apply_profile(partner: Partner, payload: dict) -> None:
    profile = partner.profile
    old_name = partner.business_name
    partner.business_name = payload["business_name"]
    partner.save(update_fields=["business_name", "updated_at"])
    for k in ("contact_name", "email", "business_phone", "website", "description", "logo_url", "cover_url"):
        setattr(profile, k, payload.get(k, "") or "")
    profile.details = payload.get("details") or {}
    profile.save()
    addr = payload.get("address") or {}
    if addr:
        a = primary_address(partner) or PartnerAddress(partner=partner, is_primary=True)
        for k in ADDRESS_FIELDS:
            v = addr.get(k, "")
            if k in ("latitude", "longitude"):
                v = Decimal(v) if v not in ("", None) else None
            elif k == "service_radius_km":
                v = int(v) if v not in ("", None) else None
            setattr(a, k, v)
        a.save()
    # What customers see: a single-storefront partner's store follows the approved name and cover photo.
    links = list(partner.store_links.select_related("store"))
    if len(links) == 1:
        store, fields = links[0].store, []
        if store.name == old_name and payload["business_name"] != old_name:
            store.name, fields = payload["business_name"], [*fields, "name"]
        if payload.get("cover_url") and payload["cover_url"] != store.image_url and hasattr(store, "image_url"):
            store.image_url, fields = payload["cover_url"], [*fields, "image_url"]
        if fields:
            store.save(update_fields=[*fields, "updated_at"])


def _apply_payout(partner: Partner, payload: dict) -> None:
    partner.payout_accounts.filter(is_active=True).update(is_active=False)
    PartnerPayoutAccount.objects.create(partner=partner, method=payload["method"], holder_name=payload["holder_name"],
                                        bank_name=payload.get("bank_name", ""), account_number_enc=payload.get("account_number_enc", ""),
                                        last4=payload.get("last4", ""), ifsc=payload.get("ifsc", ""), upi_id=payload.get("upi_id", ""),
                                        verified_at=timezone.now())


def decide_change(change: PartnerChangeRequest, approve: bool, note: str = "") -> None:
    """Called by the Business OS approval hook (and the Django admin fallback)."""
    from .notifications import notify_partner

    change = PartnerChangeRequest.objects.select_for_update(of=("self",)).select_related("partner__profile").get(pk=change.pk)
    if change.status != PartnerChangeRequest.Status.PENDING:
        return
    if approve:
        (_apply_profile if change.kind == "profile" else _apply_payout)(change.partner, change.payload)
    change.status = PartnerChangeRequest.Status.APPROVED if approve else PartnerChangeRequest.Status.REJECTED
    change.review_note, change.decided_at = note[:500], timezone.now()
    change.save(update_fields=["status", "review_note", "decided_at", "updated_at"])
    what = "profile changes" if change.kind == "profile" else "new payout account"
    link = "/profile" if change.kind == "profile" else "/payments"
    if approve:
        notify_partner(change.partner, "account", f"Your {what} are live" if change.kind == "profile" else "Payout account approved",
                       "Click inspected and approved them." if change.kind == "profile" else "Click will pay your next settlement into it.", link)
    else:
        notify_partner(change.partner, "account", f"Your {what} weren’t approved" if change.kind == "profile" else "Payout account not approved",
                       note or "Open it to see Click’s reason.", link)


# --- media -------------------------------------------------------------------------------------------------------

def upload_image(partner: Partner, upload, kind: str) -> str:
    from django.core.files.storage import default_storage

    from apps.catalog.images import encode_renditions

    if upload is None:
        raise DomainError("Choose an image.", code="file_required")
    widths = (256, 512) if kind == "logo" else (640, 1280)
    renditions, _w, _h = encode_renditions(upload, f"partners/{partner.id}/{kind}-{uuid.uuid4().hex}", widths=widths)
    return default_storage.url(renditions[str(max(int(k) for k in renditions))])


# --- payouts and wallet ------------------------------------------------------------------------------------------

def _payout_dict(a: PartnerPayoutAccount | None) -> dict | None:
    if a is None:
        return None
    return {"id": str(a.id), "method": a.method, "method_label": a.get_method_display(), "holder_name": a.holder_name,
            "bank_name": a.bank_name, "masked": a.masked(), "ifsc": a.ifsc, "verified_at": a.verified_at.isoformat() if a.verified_at else None}


def submit_payout_account(partner: Partner, user, data: dict) -> PartnerChangeRequest:
    from apps.access.security import encrypt

    if not partner.is_onboarded:
        raise ConflictError("Finish setting up your Partner profile first.", code="onboarding_incomplete")
    method = data.get("method")
    holder = " ".join(str(data.get("holder_name", "")).split())
    errors: dict = {}
    if method not in PartnerPayoutAccount.Method.values:
        errors["method"] = ["Choose bank account or UPI."]
    if len(holder) < 3:
        errors["holder_name"] = ["Enter the name exactly as on the account."]
    payload = {"method": method, "holder_name": holder}
    changes = {"method": {"label": "Method", "old": "", "new": dict(PartnerPayoutAccount.Method.choices).get(method, "")},
               "holder_name": {"label": "Account holder", "old": "", "new": holder}}
    if method == "bank":
        number = re.sub(r"\s", "", str(data.get("account_number", "")))
        ifsc = str(data.get("ifsc", "")).strip().upper()
        bank = " ".join(str(data.get("bank_name", "")).split())
        if not re.fullmatch(r"\d{9,18}", number):
            errors["account_number"] = ["Enter the 9–18 digit account number."]
        if str(data.get("confirm_account_number", "")).replace(" ", "") != number:
            errors["confirm_account_number"] = ["The account numbers don’t match."]
        if not IFSC.fullmatch(ifsc):
            errors["ifsc"] = ["Enter a valid 11-character IFSC, e.g. HDFC0001234."]
        if len(bank) < 2:
            errors["bank_name"] = ["Enter the bank name."]
        if not errors:
            payload |= {"bank_name": bank, "account_number_enc": encrypt(number), "last4": number[-4:], "ifsc": ifsc}
            changes |= {"account": {"label": "Account", "old": "", "new": f"{bank} ····{number[-4:]} · {ifsc}"}}
    elif method == "upi":
        upi = str(data.get("upi_id", "")).strip()
        if not UPI.fullmatch(upi):
            errors["upi_id"] = ["Enter a valid UPI ID, e.g. name@okbank."]
        payload |= {"upi_id": upi}
        changes |= {"upi_id": {"label": "UPI ID", "old": "", "new": upi}}
    if errors:
        raise DomainError("Please check the highlighted fields.", code="validation_error", details=errors)
    current = partner.payout_accounts.filter(is_active=True).first()
    if current:
        changes["method"]["old"] = current.get_method_display()
        changes["holder_name"]["old"] = current.holder_name
    return _submit_for_inspection(partner, user, "payout", changes, payload, "Partner payout account")


def _agreement(partner: Partner):
    from apps.finance.models import PartnerAgreement

    today = timezone.localdate()
    qs = PartnerAgreement.objects.filter(status="active", effective_from__lte=today).exclude(effective_to__lt=today)
    return qs.filter(partner=partner).first() or qs.filter(partner__isnull=True).first()


def payments_view(partner: Partner) -> dict:
    from apps.finance.models import SettlementLine

    a = _agreement(partner)
    lines = SettlementLine.objects.filter(partner=partner).select_related("batch").order_by("-batch__period_to")[:12]
    return {
        "payout_account": _payout_dict(partner.payout_accounts.filter(is_active=True).first()),
        "pending": change_dict(_pending(partner, "payout")),
        "agreement": {"commission_pct": str(a.commission_pct), "platform_fee_pct": str(a.platform_fee_pct), "fixed_fee": f"{a.fixed_fee:.2f}",
                      "tax_on_fees_pct": str(a.tax_on_fees_pct), "settlement_frequency": a.get_settlement_frequency_display(),
                      "payment_terms_days": a.payment_terms_days, "model": a.get_commercial_model_display(),
                      "own_agreement": a.partner_id == partner.id} if a else None,
        "settlements": [{"id": str(s.id), "number": s.batch.number, "period_to": s.batch.period_to.isoformat(), "status": s.batch.status,
                         "status_label": s.batch.get_status_display(), "transactions": s.transactions, "gross": f"{s.gross:.2f}",
                         "commission": f"{s.commission:.2f}", "fees": f"{(s.platform_fee + s.fee_tax):.2f}", "refunds": f"{s.refunds:.2f}",
                         "adjustments": f"{s.adjustments:.2f}", "net_payable": f"{s.net_payable:.2f}",
                         "paid_at": s.batch.paid_at.isoformat() if s.batch.paid_at else None} for s in lines],
        "currency": "INR",
    }


def wallet_view(partner: Partner, page: int = 1) -> dict:
    """Money Click holds for the partner: sales paid through Click not yet settled, adjustments, settlement payouts."""
    from apps.finance.models import PartnerAdjustment, SettlementLine, TransactionBreakdown

    bd = TransactionBreakdown.objects.filter(partner=partner)
    unsettled = bd.filter(settlement_status__in=["unsettled", "in_batch"])
    pending_share = unsettled.aggregate(v=Sum("partner_share"))["v"] or Decimal("0")
    adj = PartnerAdjustment.objects.filter(partner=partner, settlement_line__isnull=True).aggregate(v=Sum("amount"))["v"] or Decimal("0")
    paid = SettlementLine.objects.filter(partner=partner, batch__status__in=["paid", "reconciled"])
    last = paid.select_related("batch").order_by("-batch__paid_at").first()
    rows = [{"id": f"bd:{b.id}", "kind": b.kind, "label": f"{'Refund' if b.kind == 'refund' else 'Sale'}{f' · {b.store_name}' if b.store_name else ''}",
             "at": b.occurred_at.isoformat(), "gross": f"{b.gross:.2f}", "commission": f"{(b.commission + b.platform_fee + b.fee_tax):.2f}",
             "amount": f"{b.partner_share:.2f}", "status": b.get_settlement_status_display()} for b in bd.order_by("-occurred_at")[:60]]
    rows += [{"id": f"adj:{x.id}", "kind": x.kind, "label": f"{x.get_kind_display()} · {x.reason}", "at": x.created_at.isoformat(),
              "gross": "", "commission": "", "amount": f"{x.amount:.2f}", "status": "Settled" if x.settlement_line_id else "Next settlement"}
             for x in PartnerAdjustment.objects.filter(partner=partner)[:30]]
    rows += [{"id": f"set:{s.id}", "kind": "payout", "label": f"Payout · {s.batch.number}", "at": (s.batch.paid_at or s.created_at).isoformat(),
              "gross": "", "commission": "", "amount": f"-{s.net_payable:.2f}", "status": s.batch.get_status_display()}
             for s in SettlementLine.objects.filter(partner=partner).select_related("batch")[:30]]
    rows.sort(key=lambda r: r["at"], reverse=True)
    size = 20
    start = (max(page, 1) - 1) * size
    a = _agreement(partner)
    return {
        "balance": f"{(pending_share + adj):.2f}", "pending_sales": f"{pending_share:.2f}", "adjustments": f"{adj:.2f}",
        "paid_total": f"{(paid.aggregate(v=Sum('net_payable'))['v'] or Decimal('0')):.2f}",
        "last_payout": {"amount": f"{last.net_payable:.2f}", "at": last.batch.paid_at.isoformat()} if last and last.batch.paid_at else None,
        "settlement_frequency": a.get_settlement_frequency_display() if a else None,
        "payout_account": _payout_dict(partner.payout_accounts.filter(is_active=True).first()),
        "transactions": rows[start:start + size], "page": page, "has_more": len(rows) > start + size, "currency": "INR",
    }


# --- settings ----------------------------------------------------------------------------------------------------

def settings_of(partner: Partner) -> PartnerSettings:
    s, _ = PartnerSettings.objects.get_or_create(partner=partner)
    return s


def settings_view(partner: Partner) -> dict:
    s = settings_of(partner)
    return {"notify": [{"key": k, "label": label, "on": s.notify.get(k, True), "locked": k in ("account", "payment")} for k, label in NOTIFY_CATEGORIES],
            "email_summary": s.email_summary, "sound": s.sound, "language": s.language,
            "languages": [{"value": "en", "label": "English"}, {"value": "hi", "label": "हिन्दी"}, {"value": "te", "label": "తెలుగు"},
                          {"value": "kn", "label": "ಕನ್ನಡ"}, {"value": "ta", "label": "தமிழ்"}],
            "account": {"partner_code": partner.partner_code, "status": partner.get_status_display(), "phone": _owner_phone(partner)}}


def _owner_phone(partner: Partner) -> str:
    m = partner.memberships.filter(role="owner").select_related("user").first()
    return (m.user.phone or "") if m else ""


def update_settings(partner: Partner, data: dict) -> dict:
    s = settings_of(partner)
    if isinstance(data.get("notify"), dict):
        allowed = {k for k, _ in NOTIFY_CATEGORIES}
        s.notify = {**s.notify, **{k: bool(v) for k, v in data["notify"].items() if k in allowed and k not in ("account", "payment")}}
    for k in ("email_summary", "sound"):
        if k in data:
            setattr(s, k, bool(data[k]))
    if data.get("language") in {"en", "hi", "te", "kn", "ta"}:
        s.language = data["language"]
    s.save()
    return settings_view(partner)


# --- status & activity (header) ----------------------------------------------------------------------------------

def activity(partner: Partner) -> dict:
    """Status of the work at the top (from Partner Home), then recent activity, newest first."""
    from . import workspace

    try:
        home = workspace.build_home(partner)
    except Exception:  # noqa: BLE001 — the panel must open even if a section fails
        home = {}
    avail = home.get("availability") or {}
    action = (home.get("action_required") or {}).get("data") or []
    active = (home.get("active") or {}).get("data") or []
    pending_profile = _pending(partner, "profile")
    status = {
        "availability": {"on": bool(avail.get("is_on")), "label": avail.get("label", ""), "hint": avail.get("hint", ""),
                         "blocked_reason": avail.get("blocked_reason", "")} if avail else None,
        "verification": {"verified": partner.status in (Partner.Status.VERIFIED, Partner.Status.ACTIVE), "label": partner.get_status_display()},
        "action_required": len(action), "active": len(active),
        "work_noun": (home.get("workspace") or {}).get("work_noun", "work"),
        "profile_in_inspection": bool(pending_profile), "payout_in_inspection": bool(_pending(partner, "payout")),
        "profile_percent": completion(partner)["percent"],
    }
    items = []
    for e in PartnerAvailabilityEvent.objects.filter(partner=partner).order_by("-created_at")[:10]:
        items.append({"kind": "availability", "icon": "clock", "title": f"You went {'online / open' if e.is_available else 'offline / closed'}",
                      "body": e.note, "at": e.created_at.isoformat(), "link": "/home"})
    for e in PartnerStatusEvent.objects.filter(partner=partner).order_by("-created_at")[:5]:
        items.append({"kind": "account", "icon": "shield", "title": f"Account: {dict(Partner.Status.choices).get(e.to_status, e.to_status)}",
                      "body": e.note, "at": e.created_at.isoformat(), "link": "/card"})
    for c in partner.change_requests.order_by("-created_at")[:6]:
        what = "Profile change" if c.kind == "profile" else "Payout account"
        items.append({"kind": "inspection", "icon": "eye", "title": f"{what}: {c.get_status_display().lower()}", "body": c.review_note,
                      "at": (c.decided_at or c.created_at).isoformat(), "link": "/profile" if c.kind == "profile" else "/payments"})
    for n in partner.notifications.filter(category__in=["work", "update"]).order_by("-created_at")[:15]:
        items.append({"kind": n.category, "icon": "receipt" if n.category == "work" else "history", "title": n.title, "body": n.body,
                      "at": n.created_at.isoformat(), "link": n.link_path})
    items.sort(key=lambda x: x["at"], reverse=True)
    return {"status": status, "activity": items[:25]}
