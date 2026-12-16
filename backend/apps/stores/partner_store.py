"""
Shop mode of Click Partner (retail shops, supermarkets, general stores and grocery stores): products with variants,
photos and stock, time-limited deals, store hours and insights. Orders use the shared store order workflow (/work).

Everything works on the same catalogue rows the Customer App reads (catalog.Product / ProductVariant / ProductImage /
ProductDeal), so price, stock and availability changes reach customers at once. Grocery listings are Products tied to
Click's shared grocery item catalogue: the shop sets price, MRP, stock and freshness; the item details are Click's.
Every manual stock change is recorded (apps.pharma.models.StockMove, shared by every store type).
"""

from __future__ import annotations

from datetime import time, timedelta
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.core.api.exceptions import ConflictError, DomainError

SHOP_TYPES = ("retail", "grocery")
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def require_shop(user, store_id=None):
    from apps.partners.services import configuration_for, require_owned_partner
    from apps.stores.models import Store

    partner = require_owned_partner(user)
    if not partner.is_onboarded:
        raise DomainError("Finish setting up your Partner profile first.", code="onboarding_incomplete", status_code=409)
    if configuration_for(partner.category)["home"].get("mode") != "store":
        raise DomainError("Shop tools are for shop and grocery partners.", code="not_shop", status_code=403)
    stores = Store.objects.filter(partner_link__partner=partner, store_type__in=SHOP_TYPES).order_by("name")
    store = stores.filter(pk=store_id).first() if store_id else stores.first()
    if store is None:
        raise DomainError("Your shop isn’t listed on Click yet. Click connects it after verification.", code="not_connected", status_code=409)
    return partner, store


def _err(field, msg):
    raise DomainError("Please check the highlighted fields.", code="validation_error", details={field: [msg]})


def _money(data, key, required=False, allow_zero=False):
    v = data.get(key)
    if v in (None, ""):
        if required:
            _err(key, "Enter a price.")
        return None
    try:
        v = Decimal(str(v)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        _err(key, "Enter an amount.")
    if v < 0 or (v == 0 and not allow_zero) or v > Decimal("10000000"):
        _err(key, "Enter an amount above ₹0.")
    return v


LOW = 5


def _state(p) -> str:
    if not p.is_active:
        return "hidden"
    if not p.is_available:
        return "off"
    s = p.stock_quantity
    if s is None:
        return "untracked"
    return "out" if s == 0 else "low" if s <= LOW else "ok"


def _image(p) -> str:
    from apps.catalog.images import image_urls

    img = next(iter(p.images.all()), None)
    if img is not None:
        return image_urls(img)["src"]
    if getattr(p, "grocery_item_id", None) and p.grocery_item.image_url:
        return p.grocery_item.image_url
    return p.image_url


def _deal(p):
    now = timezone.now()
    return next((d for d in p.deals.all() if d.is_active and d.starts_at <= now < d.ends_at), None)


def product_dict(p, detail=False) -> dict:
    d = _deal(p)
    out = {"id": str(p.id), "name": p.name, "brand": p.brand, "unit": p.unit_label, "price": f"{p.price:.2f}",
           "mrp": f"{p.compare_at_price:.2f}" if p.compare_at_price else None, "stock": p.stock_quantity, "is_available": p.is_available,
           "is_active": p.is_active, "barcode": p.barcode, "image": _image(p), "state": _state(p), "units_sold": p.units_sold,
           "grocery": bool(getattr(p, "grocery_item_id", None)), "variants": p.variants.count() if not detail else None,
           "deal": {"id": str(d.id), "percent_off": d.percent_off, "ends_at": d.ends_at.isoformat(), "kind": d.get_kind_display()} if d else None,
           "category": p.category.name if p.category_id else (p.grocery_item.category.name if getattr(p, "grocery_item_id", None) else "")}
    if detail:
        from apps.catalog.images import image_urls

        out |= {"description": p.description, "return_days": p.return_days, "warranty": p.warranty, "is_cod_available": p.is_cod_available,
                "max_per_order": getattr(p, "max_per_order", None), "category_id": str(p.category_id) if p.category_id else None,
                "images": [{"id": str(i.id), **image_urls(i)} for i in p.images.order_by("position")],
                "variants": [{"id": str(v.id), "options": [{"name": k, "value": val} for k, val in (v.options or {}).items()], "sku": v.sku, "price": f"{v.price:.2f}",
                              "mrp": f"{v.compare_at_price:.2f}" if v.compare_at_price else None, "stock": v.stock_quantity, "is_active": v.is_active}
                             for v in p.variants.order_by("position")],
                "deals": [{"id": str(x.id), "kind": x.kind, "kind_label": x.get_kind_display(), "percent_off": x.percent_off,
                           "starts_at": x.starts_at.isoformat(), "ends_at": x.ends_at.isoformat(), "is_active": x.is_active,
                           "quantity_limit": x.quantity_limit, "units_sold": x.units_sold} for x in p.deals.order_by("-starts_at")[:10]]}
    return out


def products(store, view: str = "all", q: str = "", page: int = 1) -> dict:
    from apps.catalog.models import Product

    base = Product.objects.filter(store=store).select_related("category", "grocery_item__category").prefetch_related("images", "deals")
    now = timezone.now()
    counts = {"all": base.filter(is_active=True).count(),
              "low": base.filter(is_active=True, stock_quantity__gt=0, stock_quantity__lte=LOW).count(),
              "out": base.filter(is_active=True, stock_quantity=0).count(),
              "off": base.filter(is_active=True, is_available=False).count(), "hidden": base.filter(is_active=False).count(),
              "deals": base.filter(deals__is_active=True, deals__starts_at__lte=now, deals__ends_at__gt=now).distinct().count()}
    filt = {"low": Q(is_active=True, stock_quantity__gt=0, stock_quantity__lte=LOW), "out": Q(is_active=True, stock_quantity=0),
            "off": Q(is_active=True, is_available=False), "hidden": Q(is_active=False),
            "deals": Q(deals__is_active=True, deals__starts_at__lte=now, deals__ends_at__gt=now)}.get(view, Q(is_active=True))
    qs = base.filter(filt).distinct()
    if q.strip():
        qs = qs.filter(Q(name__icontains=q.strip()) | Q(brand__icontains=q.strip()) | Q(barcode=q.strip()))
    size, page = 30, max(1, page)
    total = qs.count()
    rows = qs.order_by("name")[(page - 1) * size: page * size]
    return {"views": [{"key": k, "label": label, "count": counts[k]} for k, label in
                      (("all", "All"), ("low", "Low stock"), ("out", "Out of stock"), ("off", "Unavailable"), ("deals", "On deal"), ("hidden", "Hidden"))],
            "results": [product_dict(p) for p in rows], "page": page, "total": total, "has_more": page * size < total,
            "store": {"id": str(store.id), "name": store.name, "type": store.store_type, "is_open": store.is_open},
            "categories": [{"id": str(c.id), "name": c.name} for c in store.menu_categories.filter(is_active=True).order_by("position")]
            if hasattr(store, "menu_categories") else []}


def product(store, pk) -> dict:
    p = store.products.filter(pk=pk).select_related("category", "grocery_item__category").first()
    if p is None:
        raise DomainError("That product wasn't found.", code="not_found", status_code=404)
    return product_dict(p, detail=True)


@transaction.atomic
def save_product(store, data: dict, user, pk=None) -> dict:
    from apps.catalog.models import MenuCategory, Product
    from apps.pharma.models import StockMove

    p = store.products.select_for_update().filter(pk=pk).first() if pk else None
    if pk and p is None:
        raise DomainError("That product wasn't found.", code="not_found", status_code=404)
    grocery = p is not None and p.grocery_item_id is not None
    fields: dict = {}
    if not grocery and (p is None or "name" in data):
        name = " ".join(str(data.get("name", "")).split())
        if len(name) < 2:
            _err("name", "Enter the product name.")
        dup = store.products.filter(name__iexact=name)
        if (dup.exclude(pk=p.pk) if p else dup).exists():
            raise ConflictError("You already sell a product with that name. Add a variant instead.", code="duplicate")
        fields["name"] = name[:150]
    price = _money(data, "price", required=p is None) if (p is None or "price" in data) else p.price
    mrp = _money(data, "mrp") if "mrp" in data else (p.compare_at_price if p else None)
    if mrp is not None and price is not None and mrp <= price:
        _err("mrp", "MRP must be above the selling price (or empty).")
    if price is not None:
        fields["price"] = price
    if "mrp" in data:
        fields["compare_at_price"] = mrp
    if not grocery:
        for k, n in (("brand", 80), ("unit", 40), ("description", 4000), ("barcode", 14), ("warranty", 120)):
            if k in data:
                fields["unit_label" if k == "unit" else k] = str(data.get(k) or "").strip()[:n]
        if "barcode" in fields and fields["barcode"] and not (fields["barcode"].isdigit() and 8 <= len(fields["barcode"]) <= 14):
            _err("barcode", "Barcodes are 8–14 digits.")
        if "return_days" in data:
            v = data.get("return_days")
            fields["return_days"] = int(v) if v not in (None, "") else None
            if fields["return_days"] is not None and not 0 <= fields["return_days"] <= 90:
                _err("returnDays", "Choose 0–90 days, or leave empty for no returns.")
        if "category_id" in data:
            cat = MenuCategory.objects.filter(store=store, pk=data["category_id"]).first() if data["category_id"] else None
            fields["category"] = cat
    for k in ("is_available", "is_active", "is_cod_available"):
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
            StockMove.objects.create(product=p, change=stock, stock_after=stock, reason="received", note="Opening stock", by=user)
    else:
        for k, v in fields.items():
            setattr(p, k, v)
        p.save()
    return product_dict(p, detail=True)


@transaction.atomic
def adjust_stock(store, pk, data: dict, user) -> dict:
    from apps.pharma.models import StockMove

    p = store.products.select_for_update().filter(pk=pk).first()
    if p is None:
        raise DomainError("That product wasn't found.", code="not_found", status_code=404)
    try:
        change = int(data.get("change"))
    except (TypeError, ValueError):
        _err("change", "Enter how many units to add (or remove, with a minus).")
    if change == 0:
        _err("change", "Enter a change other than zero.")
    reason = data.get("reason")
    if reason not in StockMove.Reason.values:
        _err("reason", "Choose a reason.")
    if change > 0 and reason in ("damaged", "expired"):
        _err("change", "Damaged or expired stock is removed: use a minus.")
    current = p.stock_quantity or 0
    if current + change < 0:
        _err("change", f"Only {current} in stock.")
    p.stock_quantity = current + change
    fields = ["stock_quantity", "updated_at"]
    if change > 0 and getattr(p, "grocery_item_id", None) and hasattr(p, "received_on"):
        p.received_on = timezone.localdate()  # groceries show "received today" freshness
        fields.append("received_on")
    p.save(update_fields=fields)
    StockMove.objects.create(product=p, change=change, stock_after=p.stock_quantity, reason=reason, note=str(data.get("note") or "")[:200],
                             batch=str(data.get("batch") or "")[:40], by=user)
    return product_dict(p, detail=True)


def stock_history(store) -> dict:
    from apps.pharma.models import StockMove

    moves = StockMove.objects.filter(product__store=store).select_related("product", "by")[:100]
    return {"moves": [{"id": str(m.id), "product": m.product.name, "change": m.change, "stock_after": m.stock_after, "reason": m.get_reason_display(),
                       "note": m.note, "by": (m.by.full_name or "") if m.by_id else "", "at": m.created_at.isoformat()} for m in moves],
            "reasons": [{"value": v, "label": label} for v, label in StockMove.Reason.choices]}


# --- variants, photos, deals -----------------------------------------------------------------------------------

@transaction.atomic
def save_variant(store, product_id, data: dict, pk=None) -> dict:
    from apps.catalog.models import ProductVariant

    p = store.products.filter(pk=product_id, grocery_item__isnull=True).first()
    if p is None:
        raise DomainError("That product wasn't found.", code="not_found", status_code=404)
    v = ProductVariant.objects.filter(product=p, pk=pk).first() if pk else None
    if pk and v is None:
        raise DomainError("That variant wasn't found.", code="not_found", status_code=404)
    if v is None or "options" in data:
        raw = data.get("options") or []
        # A list of {name, value}: option names are data, so they mustn't go through the API's key-case conversion.
        pairs = [(x.get("name"), x.get("value")) for x in raw if isinstance(x, dict)] if isinstance(raw, list) else list(raw.items()) if isinstance(raw, dict) else []
        opts = {str(k).strip()[:30]: str(val).strip()[:40] for k, val in pairs if str(k or "").strip() and str(val or "").strip()}
        if not opts:
            _err("options", "Add at least one option, e.g. Size: M.")
        key = ProductVariant.key_for(opts)
        clash = ProductVariant.objects.filter(product=p, options_key=key)
        if (clash.exclude(pk=v.pk) if v else clash).exists():
            raise ConflictError("That variant already exists.", code="duplicate")
    price = _money(data, "price", required=v is None) if (v is None or "price" in data) else v.price
    mrp = _money(data, "mrp") if "mrp" in data else (v.compare_at_price if v else None)
    if mrp is not None and mrp <= price:
        _err("mrp", "MRP must be above the price (or empty).")
    if v is None:
        v = ProductVariant(product=p, position=p.variants.count())
    if "options" in data or not v.pk:
        v.options = opts  # options_key is derived on save
    v.price, v.compare_at_price = price, mrp
    if "sku" in data:
        v.sku = str(data.get("sku") or "")[:60]
    if "stock" in data:
        s = data.get("stock")
        v.stock_quantity = int(s) if s not in (None, "") else None
        if v.stock_quantity is not None and v.stock_quantity < 0:
            _err("stock", "Stock can’t be negative.")
    if "is_active" in data:
        v.is_active = bool(data["is_active"])
    v.save()
    return product_dict(p, detail=True)


def add_photo(store, product_id, upload) -> dict:
    from apps.catalog import images
    from apps.catalog.models import ProductImage

    p = store.products.filter(pk=product_id, grocery_item__isnull=True).first()
    if p is None:
        raise DomainError("That product wasn't found.", code="not_found", status_code=404)
    if upload is None:
        raise DomainError("Choose a photo.", code="file_required")
    if p.images.count() >= 8:
        raise ConflictError("Up to 8 photos per product.", code="too_many")
    img = ProductImage(product=p, position=p.images.count(), alt=p.name[:160])
    images.store_upload(img, upload)
    img.save()
    return product_dict(p, detail=True)


def remove_photo(store, product_id, image_id) -> dict:
    from apps.catalog import images
    from apps.catalog.models import ProductImage

    img = ProductImage.objects.filter(product__store=store, product_id=product_id, pk=image_id).first()
    if img is not None:
        images.delete_files(img)
        img.delete()
    return product(store, product_id)


def save_deal(store, product_id, data: dict) -> dict:
    from apps.catalog.models import ProductDeal

    p = store.products.filter(pk=product_id).first()
    if p is None:
        raise DomainError("That product wasn't found.", code="not_found", status_code=404)
    if data.get("deal_id"):  # end a deal early
        ProductDeal.objects.filter(product=p, pk=data["deal_id"]).update(is_active=False)
        return product_dict(p, detail=True)
    try:
        pct = int(data.get("percent_off"))
    except (TypeError, ValueError):
        _err("percentOff", "Enter the discount.")
    if not 5 <= pct <= 60:
        _err("percentOff", "Choose 5–60% off.")
    start = parse_datetime(str(data.get("starts_at") or "")) or timezone.now()
    end = parse_datetime(str(data.get("ends_at") or ""))
    if end is None:
        _err("endsAt", "Choose when the deal ends.")
    start = start if timezone.is_aware(start) else timezone.make_aware(start)
    end = end if timezone.is_aware(end) else timezone.make_aware(end)
    if end <= max(start, timezone.now()) or end - start > timedelta(days=30):
        _err("endsAt", "End it after it starts, within 30 days.")
    if ProductDeal.objects.filter(product=p, is_active=True, ends_at__gt=start, starts_at__lt=end).exists():
        raise ConflictError("This product already has a deal at that time.", code="deal_overlap")
    kind = data.get("kind") if data.get("kind") in ProductDeal.Kind.values else ProductDeal.Kind.LIMITED
    limit = data.get("quantity_limit")
    ProductDeal.objects.create(product=p, kind=kind, percent_off=pct, starts_at=start, ends_at=end,
                               quantity_limit=int(limit) if limit not in (None, "") else None)
    return product_dict(p, detail=True)


# --- store hours & status ----------------------------------------------------------------------------------------

def hours_view(store) -> dict:
    from apps.groceries.models import StoreHours

    rows = list(StoreHours.objects.filter(store=store))
    return {"store": {"id": str(store.id), "name": store.name, "is_open": store.is_open, "accepting": store.is_accepting_orders},
            "hours": [{"weekday": i, "day": WEEKDAYS[i], "slots": [{"opens_at": h.opens_at.strftime("%H:%M"), "closes_at": h.closes_at.strftime("%H:%M")}
                                                                  for h in rows if h.weekday == i]} for i in range(7)]}


@transaction.atomic
def set_hours(store, data: dict) -> dict:
    from apps.groceries.models import StoreHours

    rows = []
    for d in data.get("hours") or []:
        wd = int(d.get("weekday", -1))
        if not 0 <= wd <= 6:
            _err("hours", "Unknown day.")
        seen = []
        for s in d.get("slots") or []:
            try:
                a = time(*map(int, str(s.get("opens_at")).split(":")[:2]))
                b = time(*map(int, str(s.get("closes_at")).split(":")[:2]))
            except (TypeError, ValueError):
                _err("hours", "Use times like 09:00.")
            if b <= a:
                _err("hours", f"{WEEKDAYS[wd]}: closing must be after opening.")
            if any(a < y and b > x for x, y in seen):
                _err("hours", f"{WEEKDAYS[wd]}: times overlap.")
            seen.append((a, b))
            rows.append(StoreHours(store=store, weekday=wd, opens_at=a, closes_at=b))
    StoreHours.objects.filter(store=store).delete()
    StoreHours.objects.bulk_create(rows)
    return hours_view(store)


# --- insights ----------------------------------------------------------------------------------------------------

def insights(store, days: int = 30) -> dict:
    from apps.orders.models import Order, OrderItem

    days = days if days in (7, 30, 90) else 30
    since = timezone.now() - timedelta(days=days)
    orders = Order.objects.filter(store=store, created_at__gte=since).exclude(status__in=["cancelled", "awaiting_payment"])
    all_orders = Order.objects.filter(store=store, created_at__gte=since).exclude(status="awaiting_payment")
    agg = orders.aggregate(n=Count("id"), sales=Sum("total"))
    cancelled = all_orders.filter(status="cancelled").count()
    repeat = orders.values("customer").annotate(n=Count("id")).filter(n__gt=1).count()
    customers = orders.values("customer").distinct().count()
    top = OrderItem.objects.filter(order__in=orders).values("product_name").annotate(units=Sum("quantity"), value=Sum("line_total")).order_by("-value")[:8]
    by_hour = {h: 0 for h in range(24)}
    for o in orders.only("created_at"):
        by_hour[timezone.localtime(o.created_at).hour] += 1
    return {"days": days, "orders": agg["n"] or 0, "sales": f"{(agg['sales'] or 0):.2f}",
            "avg_order": f"{((agg['sales'] or 0) / agg['n']):.2f}" if agg["n"] else None,
            "cancellation_rate": round(cancelled * 100 / all_orders.count(), 1) if all_orders.exists() else None,
            "customers": customers, "repeat_customers": repeat,
            "top": [{"name": t["product_name"], "units": t["units"], "value": f"{(t['value'] or 0):.2f}"} for t in top],
            "peak_hours": sorted([{"hour": h, "orders": n} for h, n in by_hour.items() if n], key=lambda x: -x["orders"])[:3],
            "low_stock": store.products.filter(is_active=True, stock_quantity__gt=0, stock_quantity__lte=LOW).count(),
            "out_of_stock": store.products.filter(is_active=True, stock_quantity=0).count(),
            "note": "Sales are the value of orders placed (cancelled excluded). Commission and payouts are in Payments."}
