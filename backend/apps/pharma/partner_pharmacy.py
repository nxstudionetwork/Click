"""
Pharmacy mode of Click Partner: the prescription queue (the pharmacy's own pharmacist decides; nothing is automatic),
medicines and stock (with a history of every manual change, batch and expiry), compliance (pharmacist on record,
licences) and insights from real orders.

Rules enforced here and at checkout: prescription-only medicines are ordered only with a prescription this pharmacy
verified (apps.pharma.views.usable); they are never promoted in Click Buzz.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone

from apps.core.api.exceptions import ConflictError, DomainError

from .models import PharmacySettings, Prescription, StockMove


def require_pharmacy(user):
    from apps.partners.services import configuration_for, require_owned_partner
    from apps.stores.models import Store, StoreType

    partner = require_owned_partner(user)
    if not partner.is_onboarded:
        raise DomainError("Finish setting up your Partner profile first.", code="onboarding_incomplete", status_code=409)
    if configuration_for(partner.category)["home"].get("mode") != "pharmacy":
        raise DomainError("Pharmacy tools are for pharmacy partners.", code="not_pharmacy", status_code=403)
    store = Store.objects.filter(partner_link__partner=partner, store_type=StoreType.PHARMACY).first()
    if store is None:
        raise DomainError("Your pharmacy isn’t listed on Click yet. Click connects it after verification.", code="not_connected", status_code=409)
    return partner, store


def settings_of(store) -> PharmacySettings:
    obj, _ = PharmacySettings.objects.get_or_create(store=store)
    return obj


def _err(field, msg):
    raise DomainError("Please check the highlighted fields.", code="validation_error", details={field: [msg]})


# --- prescriptions -----------------------------------------------------------------------------------------------

RX_VIEWS = {"review": ("Needs review", [Prescription.Status.UNDER_REVIEW]),
            "clarification": ("Waiting for customer", [Prescription.Status.CLARIFICATION]),
            "verified": ("Verified", [Prescription.Status.VERIFIED, Prescription.Status.PARTIAL]),
            "used": ("Used for orders", [Prescription.Status.USED]),
            "closed": ("Rejected & expired", [Prescription.Status.REJECTED, Prescription.Status.EXPIRED, Prescription.Status.CANCELLED])}


def _rx_dict(r: Prescription) -> dict:
    name = (r.customer.user.full_name or "Customer").split()[0]
    return {"id": str(r.id), "reference": r.reference, "status": r.status, "status_label": r.get_status_display(), "customer": name,
            "note": r.note, "pharmacist_note": r.pharmacist_note, "alternative_note": r.alternative_note, "file_name": r.file_name,
            "file_type": r.file_type, "file_url": f"/api/v1/pharma/prescriptions/{r.id}/file", "uploaded_at": r.created_at.isoformat(),
            "reviewed_at": r.reviewed_at.isoformat() if r.reviewed_at else None, "valid_until": r.valid_until.isoformat() if r.valid_until else None,
            "approved_items": [{"id": str(p.id), "name": p.name} for p in r.approved_items.all()],
            "order": {"id": str(r.order_id), "number": r.order.number} if r.order_id else None,
            "can_review": r.status in (Prescription.Status.UNDER_REVIEW, Prescription.Status.CLARIFICATION)}


def prescriptions(store, view: str = "review", q: str = "") -> dict:
    base = Prescription.objects.filter(pharmacy=store).select_related("customer__user", "order").prefetch_related("approved_items")
    counts = {k: base.filter(status__in=v[1]).count() for k, v in RX_VIEWS.items()}
    qs = base.filter(status__in=RX_VIEWS.get(view, RX_VIEWS["review"])[1])
    if q.strip():
        qs = base.filter(Q(reference__icontains=q.strip()) | Q(customer__user__full_name__icontains=q.strip()))
    rx_products = store.products.filter(is_active=True, requires_prescription=True).order_by("name")
    return {"views": [{"key": k, "label": v[0], "count": counts[k]} for k, v in RX_VIEWS.items()],
            "results": [_rx_dict(r) for r in qs.order_by("created_at" if view in ("review", "clarification") else "-created_at")[:100]],
            "rx_products": [{"id": str(p.id), "name": p.name, "unit": p.unit_label} for p in rx_products],
            "default_valid_days": settings_of(store).rx_valid_days}


@transaction.atomic
def review(store, user, pk, data: dict) -> dict:
    from apps.notifications.models import NotificationCategory
    from apps.notifications.services import notify

    r = Prescription.objects.select_for_update(of=("self",)).select_related("customer__user").filter(pharmacy=store, pk=pk).first()
    if r is None:
        raise DomainError("That prescription wasn't found.", code="not_found", status_code=404)
    if r.status not in (Prescription.Status.UNDER_REVIEW, Prescription.Status.CLARIFICATION):
        raise ConflictError("This prescription has already been reviewed.", code="rx_reviewed")
    outcome = data.get("outcome")
    if outcome not in ("verified", "partial", "clarification", "rejected"):
        _err("outcome", "Choose an outcome.")
    note = str(data.get("note") or "").strip()[:500]
    if outcome in ("clarification", "rejected") and len(note) < 5:
        _err("note", "Tell the customer what’s needed or why, in a sentence.")
    ids = data.get("approved_product_ids") or []
    items = list(store.products.filter(is_active=True, pk__in=ids)) if ids else []
    if outcome == "partial" and not items:
        _err("approvedProductIds", "Tick the medicines this prescription covers.")
    try:
        valid_days = int(data.get("valid_days") or settings_of(store).rx_valid_days)
    except (TypeError, ValueError):
        valid_days = 30
    if not 1 <= valid_days <= 365:
        _err("validDays", "Choose 1–365 days.")
    r.status, r.pharmacist_note, r.alternative_note = outcome, note, str(data.get("alternative_note") or "")[:300]
    r.reviewed_at, r.reviewed_by = timezone.now(), user
    if outcome in ("verified", "partial"):
        r.valid_until = timezone.localdate() + timedelta(days=valid_days)
    r.save()
    if items:
        r.approved_items.set(items)
    msg = {"verified": "Verified — you can order the prescribed medicines now.", "partial": "Partly accepted — see which medicines you can order.",
           "clarification": "The pharmacist needs more information.", "rejected": "The pharmacist couldn’t accept it."}[outcome]
    notify(r.customer, NotificationCategory.ORDERS, f"Prescription {r.reference}: {r.get_status_display()}",
           f"{msg}{' ' + note if note else ''}", "/pharma/prescriptions")
    return _rx_dict(r)


# --- medicines & stock -------------------------------------------------------------------------------------------

def _med_dict(p, threshold: int) -> dict:
    stock = p.stock_quantity
    state = ("hidden" if not p.is_active else "off" if not p.is_available else "untracked" if stock is None
             else "out" if stock == 0 else "low" if stock <= threshold else "ok")
    return {"id": str(p.id), "name": p.name, "brand": p.brand, "unit": p.unit_label, "price": f"{p.price:.2f}",
            "mrp": f"{p.compare_at_price:.2f}" if p.compare_at_price else None, "requires_prescription": p.requires_prescription,
            "stock": stock, "is_available": p.is_available, "is_active": p.is_active, "barcode": p.barcode, "description": p.description,
            "units_sold": p.units_sold, "state": state}


def medicines(store, q: str = "", view: str = "all") -> dict:
    t = settings_of(store).low_stock_threshold
    qs = store.products.all().order_by("name")
    counts = {"all": qs.filter(is_active=True).count(), "rx": qs.filter(is_active=True, requires_prescription=True).count(),
              "low": qs.filter(is_active=True, stock_quantity__isnull=False, stock_quantity__gt=0, stock_quantity__lte=t).count(),
              "out": qs.filter(is_active=True, stock_quantity=0).count(), "hidden": qs.filter(is_active=False).count()}
    filt = {"rx": Q(is_active=True, requires_prescription=True), "low": Q(is_active=True, stock_quantity__gt=0, stock_quantity__lte=t),
            "out": Q(is_active=True, stock_quantity=0), "hidden": Q(is_active=False)}.get(view, Q(is_active=True))
    qs = qs.filter(filt)
    if q.strip():
        qs = qs.filter(Q(name__icontains=q.strip()) | Q(brand__icontains=q.strip()) | Q(barcode=q.strip()))
    return {"views": [{"key": k, "label": label, "count": counts[k]} for k, label in
                      (("all", "All"), ("rx", "Prescription only"), ("low", "Low stock"), ("out", "Out of stock"), ("hidden", "Hidden"))],
            "results": [_med_dict(p, t) for p in qs[:300]], "low_stock_threshold": t,
            "reasons": [{"value": v, "label": label} for v, label in StockMove.Reason.choices]}


def _money(data, key, required=False):
    v = data.get(key)
    if v in (None, ""):
        if required:
            _err(key, "Enter a price.")
        return None
    try:
        v = Decimal(str(v)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        _err(key, "Enter an amount.")
    if v <= 0 or v > Decimal("1000000"):
        _err(key, "Enter an amount above ₹0.")
    return v


@transaction.atomic
def save_medicine(store, data: dict, user, pk=None) -> dict:
    from apps.catalog.models import Product

    p = store.products.select_for_update().filter(pk=pk).first() if pk else None
    if pk and p is None:
        raise DomainError("That medicine wasn't found.", code="not_found", status_code=404)
    if p is None or "name" in data:
        name = " ".join(str(data.get("name", "")).split())
        if len(name) < 2:
            _err("name", "Enter the medicine name and strength, e.g. Paracetamol 500 mg.")
        dup = store.products.filter(name__iexact=name)
        if (dup.exclude(pk=p.pk) if p else dup).exists():
            raise ConflictError("You already list a medicine with that name.", code="duplicate")
    price = _money(data, "price", required=p is None) if (p is None or "price" in data) else p.price
    mrp = _money(data, "mrp") if "mrp" in data else (p.compare_at_price if p else None)
    if mrp is not None and price is not None and price > mrp:
        _err("price", "The selling price can’t be above the MRP.")
    fields = {}
    if p is None or "name" in data:
        fields["name"] = name[:150]
    if price is not None:
        fields["price"] = price
    if "mrp" in data:
        fields["compare_at_price"] = mrp
    for k, n in (("brand", 80), ("unit", 40), ("description", 2000), ("barcode", 14)):
        if k in data:
            fields["unit_label" if k == "unit" else k] = str(data.get(k) or "").strip()[:n]
    for k in ("requires_prescription", "is_available", "is_active"):
        if k in data:
            fields[k] = bool(data[k])
    if p is None:
        stock = data.get("stock")
        try:
            stock = int(stock) if stock not in (None, "") else None
        except (TypeError, ValueError):
            _err("stock", "Enter a whole number.")
        if stock is not None and stock < 0:
            _err("stock", "Stock can’t be negative.")
        p = Product.objects.create(store=store, stock_quantity=stock, **fields)
        if stock:
            StockMove.objects.create(product=p, change=stock, stock_after=stock, reason=StockMove.Reason.RECEIVED, note="Opening stock", by=user)
    else:
        for k, v in fields.items():
            setattr(p, k, v)
        p.save()
    return _med_dict(p, settings_of(store).low_stock_threshold)


@transaction.atomic
def adjust_stock(store, pk, data: dict, user) -> dict:
    p = store.products.select_for_update().filter(pk=pk).first()
    if p is None:
        raise DomainError("That medicine wasn't found.", code="not_found", status_code=404)
    try:
        change = int(data.get("change"))
    except (TypeError, ValueError):
        _err("change", "Enter how many units to add (or remove, with a minus).")
    if change == 0:
        _err("change", "Enter a change other than zero.")
    reason = data.get("reason")
    if reason not in StockMove.Reason.values:
        _err("reason", "Choose a reason.")
    if change > 0 and reason in (StockMove.Reason.DAMAGED, StockMove.Reason.EXPIRED):
        _err("change", "Damaged or expired stock is removed: use a minus.")
    current = p.stock_quantity or 0
    if current + change < 0:
        _err("change", f"Only {current} in stock.")
    expires = None
    if data.get("expires_on"):
        try:
            expires = date.fromisoformat(str(data["expires_on"]))
        except ValueError:
            _err("expiresOn", "Choose a valid date.")
        if change > 0 and expires <= timezone.localdate():
            _err("expiresOn", "You can’t add stock that has already expired.")
    p.stock_quantity = current + change
    p.save(update_fields=["stock_quantity", "updated_at"])
    StockMove.objects.create(product=p, change=change, stock_after=p.stock_quantity, reason=reason, note=str(data.get("note") or "")[:200],
                             batch=str(data.get("batch") or "")[:40], expires_on=expires, by=user)
    return _med_dict(p, settings_of(store).low_stock_threshold)


def stock_history(store, pk=None) -> dict:
    qs = StockMove.objects.filter(product__store=store).select_related("product", "by")
    if pk:
        qs = qs.filter(product_id=pk)
    soon = timezone.localdate() + timedelta(days=60)
    expiring = (StockMove.objects.filter(product__store=store, change__gt=0, expires_on__isnull=False, expires_on__lte=soon)
                .select_related("product").order_by("expires_on"))
    return {"moves": [{"id": str(m.id), "medicine": m.product.name, "change": m.change, "stock_after": m.stock_after, "reason": m.get_reason_display(),
                       "note": m.note, "batch": m.batch, "expires_on": m.expires_on.isoformat() if m.expires_on else None,
                       "by": (m.by.full_name or "") if m.by_id else "", "at": m.created_at.isoformat()} for m in qs[:100]],
            "expiring": [{"medicine": m.product.name, "batch": m.batch, "expires_on": m.expires_on.isoformat(), "units": m.change,
                          "expired": m.expires_on < timezone.localdate()} for m in expiring[:50]]}


# --- compliance & settings ---------------------------------------------------------------------------------------

def compliance(partner, store) -> dict:
    from apps.partners.documents import documents_state

    s = settings_of(store)
    docs = documents_state(partner)
    rx = Prescription.objects.filter(pharmacy=store)
    return {"pharmacist_name": s.pharmacist_name, "pharmacist_registration": s.pharmacist_registration,
            "low_stock_threshold": s.low_stock_threshold, "rx_valid_days": s.rx_valid_days,
            "documents": docs, "rx_only_listed": store.products.filter(is_active=True, requires_prescription=True).count(),
            "awaiting_review": rx.filter(status=Prescription.Status.UNDER_REVIEW).count(),
            "rules": ["Prescription-only medicines can be ordered only with a prescription your pharmacist verified on Click.",
                      "Your pharmacist reviews every prescription; Click never approves one automatically.",
                      "Prescription-only medicines can’t be promoted in Click Buzz or offers.",
                      "Keep your drug licence and pharmacist registration current in Documents."],
            "ready": bool(s.pharmacist_name and s.pharmacist_registration)}


def update_settings(store, data: dict) -> None:
    s = settings_of(store)
    for k, n in (("pharmacist_name", 120), ("pharmacist_registration", 40)):
        if k in data:
            setattr(s, k, " ".join(str(data[k] or "").split())[:n])
    for k, lo, hi in (("low_stock_threshold", 1, 1000), ("rx_valid_days", 1, 365)):
        if k in data:
            try:
                v = int(data[k])
            except (TypeError, ValueError):
                _err(k, "Enter a whole number.")
            if not lo <= v <= hi:
                _err(k, f"Enter {lo}–{hi}.")
            setattr(s, k, v)
    s.save()


# --- insights ----------------------------------------------------------------------------------------------------

def insights(store, days: int = 30) -> dict:
    from apps.orders.models import Order, OrderItem

    days = days if days in (7, 30, 90) else 30
    since = timezone.now() - timedelta(days=days)
    orders = Order.objects.filter(store=store, created_at__gte=since).exclude(status__in=["cancelled", "awaiting_payment"])
    agg = orders.aggregate(n=Count("id"), sales=Sum("total"))
    rx = Prescription.objects.filter(pharmacy=store, created_at__gte=since)
    reviewed = [r for r in rx.filter(reviewed_at__isnull=False) if r.reviewed_at]
    turnaround = [(r.reviewed_at - r.created_at).total_seconds() / 3600 for r in reviewed]
    approved = sum(1 for r in reviewed if r.status in ("verified", "partial", "used"))
    top = OrderItem.objects.filter(order__in=orders).values("product_name").annotate(units=Sum("quantity")).order_by("-units")[:8]
    t = settings_of(store).low_stock_threshold
    return {"days": days, "orders": agg["n"] or 0, "sales": f"{(agg['sales'] or 0):.2f}",
            "avg_order": f"{((agg['sales'] or 0) / agg['n']):.2f}" if agg["n"] else None,
            "prescriptions": rx.count(), "reviewed": len(reviewed),
            "approval_rate": round(approved * 100 / len(reviewed), 1) if reviewed else None,
            "avg_review_hours": round(sum(turnaround) / len(turnaround), 1) if turnaround else None,
            "low_stock": store.products.filter(is_active=True, stock_quantity__gt=0, stock_quantity__lte=t).count(),
            "out_of_stock": store.products.filter(is_active=True, stock_quantity=0).count(),
            "top": [{"name": x["product_name"], "units": x["units"]} for x in top],
            "note": "Sales are the value of orders placed (cancelled excluded). Commission and payouts are in Payments."}
