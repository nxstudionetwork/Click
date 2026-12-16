"""Inventory control: cycle counts, adjustments, quarantine / damage / expiry cases and write-offs, returns, opening
balances and ownership changes. Nothing changes stock silently: every change is a move, reasons are mandatory and
high-value changes go through the approval engine (the requester can never approve their own request)."""

from __future__ import annotations

import random
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from django.utils.dateparse import parse_date

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.workflows import engine
from apps.workflows.hooks import on_decision
from apps.workspace.notify import notify

from . import stock
from .models import (CountLine, CycleCount, InventoryItem, InventoryTask, Location, QualityCase, ReasonCode, ReturnLine, ReturnOrder, StockAdjustment,
                     StockBalance, StockMove, StockOwner, Warehouse)
from .setup import get, num, raise_exception, wh_scope_check

ZERO = Decimal("0")
CENT = Decimal("0.01")


def _reason(org, code, applies):
    rc = ReasonCode.objects.filter(organization=org, code=code, is_active=True).first()
    if rc is None or (rc.applies_to and applies not in rc.applies_to):
        raise DomainError("Choose a valid reason.", code="validation_error", details={"reasonCode": ["Choose a valid reason."]})
    return rc


def _decider(req):
    step = req.steps.filter(status="approved").order_by("-sequence").first()
    return step.decided_by if step else None


# ---------------------------------------------------------------------------------------------------------------------
# Adjustments
# ---------------------------------------------------------------------------------------------------------------------
def request_adjustment(request, ctx, d: dict, *, count=None) -> StockAdjustment:
    org = ctx.organization
    loc = get(Location.objects.filter(warehouse__organization=org).select_related("warehouse"), d.get("location_id"), "Location not found.")
    w = loc.warehouse
    wh_scope_check(ctx, "inventory.adjustment.create", w)
    item = get(InventoryItem.objects.filter(organization=org), d.get("item_id"), "Item not found.")
    owner = get(StockOwner.objects.filter(organization=org), d.get("owner_id")) if d.get("owner_id") else stock.click_owner(org)
    delta = stock.dq(d.get("delta"), "delta")
    if delta == 0:
        raise DomainError("The adjustment can't be zero.", code="validation_error")
    rc = _reason(org, d.get("reason_code"), "adjustment" if count is None else "count")
    note = str(d.get("note", "")).strip()
    if len(note) < 5:
        raise DomainError("Explain the adjustment.", code="validation_error", details={"note": ["Required."]})
    if rc.requires_evidence and not str(d.get("evidence", "")).strip():
        raise DomainError(f"“{rc.label}” needs evidence (photo, report or document reference).", code="evidence_required")
    state, batch = d.get("state") or "available", str(d.get("batch_no", ""))
    pol = stock.policy(org)
    if pol.receiver_not_adjuster and delta > 0 and count is None and StockMove.objects.filter(
            item=item, to_location=loc, kind="receipt", user=request.user, occurred_at__gte=timezone.now() - timezone.timedelta(days=2)).exists():
        raise DomainError("You received this item here in the last two days; someone else must raise a positive adjustment.", code="segregation_of_duties",
                          status_code=403)
    before = StockBalance.objects.filter(item=item, location=loc, owner=owner, batch_no=batch, state=state).values_list("quantity", flat=True).first() or ZERO
    if before + delta < 0:
        raise DomainError(f"Only {before:g} on record; the adjustment would go negative.", code="insufficient_stock", status_code=409)
    value = (abs(delta) * item.avg_cost).quantize(CENT)
    with transaction.atomic():
        adj = StockAdjustment.objects.create(organization=org, number=num(org, "adjustment"), warehouse=w, item=item, location=loc, owner=owner, batch_no=batch,
                                             state=state, delta=delta, before_qty=before, after_qty=before + delta, value=value, reason_code=rc.code,
                                             note=note[:500], evidence=str(d.get("evidence", ""))[:300], reference=str(d.get("reference", ""))[:80],
                                             status="pending_approval", requested_by=request.user, count=count)
        needs = count is None and (value >= pol.adjustment_approval_value or abs(delta) >= pol.adjustment_approval_qty or not owner.is_click)
        if needs:
            adj.approval = engine.submit(request, "inventory.adjustment", title=f"{adj.number}: {item.sku} {delta:+g} at {loc}", amount=value,
                                         description=f"{rc.label}: {note}", org_unit=w.org_unit, resource_type="inventory.adjustment", resource_id=str(adj.pk))
            adj.save(update_fields=["approval", "updated_at"])
        else:
            _post_adjustment(adj, request.user, request=request)
    record(request, "inventory.adjustment.requested", category="data", module="inventory", resource=adj,
           new={"sku": item.sku, "delta": str(delta), "before": str(before), "reason": rc.code, "status": adj.status})
    return adj


def _post_adjustment(adj: StockAdjustment, user, approval=None, request=None):
    kind = StockMove.Kind.COUNT if adj.count_id else StockMove.Kind.ADJUSTMENT
    q = abs(adj.delta)
    common = dict(kind=kind, item=adj.item, quantity=q, owner=adj.owner, batch_no=adj.batch_no, reason_code=adj.reason_code, note=adj.note[:300],
                  reference=("inventory.adjustment", adj.pk, adj.number), user=user, approval=approval, idempotency_key=f"adj-{adj.pk}")
    with transaction.atomic():
        if adj.delta > 0:
            mv = stock.move(adj.organization, to_location=adj.location, to_state=adj.state, **common)
        else:
            mv = stock.move(adj.organization, from_location=adj.location, from_state=adj.state, **common)
        adj.status = "posted"
        adj.save(update_fields=["status", "updated_at"])
        if adj.owner.is_click:
            j = stock.post_value(adj.organization, kind="gain" if adj.delta > 0 else "loss", value=mv.value, source_type="inventory.adjustment",
                                 source_id=adj.pk, description=f"{adj.number} {adj.item.sku} {adj.delta:+g} ({adj.reason_code})", user=user, request=request)
            if j:
                StockMove.objects.filter(pk=mv.pk).update(journal=j)  # link only; the move itself is unchanged
    return adj


@on_decision("inventory.adjustment")
def _adjustment_decided(req, outcome):
    adj = StockAdjustment.objects.filter(pk=req.resource_id, status="pending_approval").select_related("item", "location", "owner").first()
    if adj is None:
        return
    if outcome == "approved":
        try:
            _post_adjustment(adj, _decider(req), approval=req)
        except DomainError as e:
            StockAdjustment.objects.filter(pk=adj.pk).update(status="rejected")
            notify(adj.requested_by, "approval_result", f"{adj.number} approved but couldn't post", body=str(e.detail), link="/inventory/adjustments",
                   module="inventory")
            return
        notify(adj.requested_by, "approval_result", f"{adj.number} approved and posted", link="/inventory/adjustments", module="inventory")
    elif outcome in ("rejected", "cancelled"):
        StockAdjustment.objects.filter(pk=adj.pk).update(status="rejected")


# ---------------------------------------------------------------------------------------------------------------------
# Cycle counts
# ---------------------------------------------------------------------------------------------------------------------
def create_count(request, ctx, d: dict) -> CycleCount:
    org = ctx.organization
    w = get(Warehouse.objects.filter(organization=org), d.get("warehouse_id"), "Choose a warehouse.")
    wh_scope_check(ctx, "inventory.count.create", w)
    kind = d.get("kind") or "scheduled"
    qs = StockBalance.objects.filter(warehouse=w, quantity__gt=0).exclude(state__in=["in_transit", "missing"]).select_related("item")
    if d.get("location_id"):
        loc = get(w.locations.all(), d["location_id"])
        qs = qs.filter(location__code__startswith=loc.code) if loc.kind != "bin" else qs.filter(location=loc)
    if d.get("item_ids"):
        qs = qs.filter(item_id__in=d["item_ids"])
    if kind == "abc":
        qs = qs.filter(item__abc_class=(d.get("abc_class") or "A"))
    if kind == "high_value":
        qs = qs.filter(item__avg_cost__gte=Decimal(str(d.get("min_unit_cost") or 5000)))
    rows = list(qs)
    if kind == "random":
        rows = random.sample(rows, min(len(rows), int(d.get("sample") or 20)))
    if not rows:
        raise DomainError("No stock matches — nothing to count.", code="validation_error")
    with transaction.atomic():
        c = CycleCount.objects.create(organization=org, number=num(org, "count"), warehouse=w, kind=kind, blind=d.get("blind", True) is not False,
                                      assigned_to_id=d.get("assigned_to_id") or None, created_by=request.user, due_date=parse_date(str(d.get("due_date") or "")))
        CountLine.objects.bulk_create([CountLine(count=c, item=b.item, location=b.location, owner=b.owner, batch_no=b.batch_no, system_qty=b.quantity)
                                       for b in rows])
    record(request, "inventory.count.created", category="data", module="inventory", resource=c, new={"lines": len(rows), "kind": kind, "blind": c.blind})
    if c.assigned_to_id:
        notify(c.assigned_to, "task_assigned", f"Stock count {c.number} at {w.code}", link=f"/inventory/counts?open={c.pk}", module="inventory")
    return c


def record_counts(request, ctx, c: CycleCount, rows: list[dict]):
    wh_scope_check(ctx, "inventory.count.count", c.warehouse)
    if c.status not in ("counting", "review"):
        raise DomainError("This count is closed.", code="invalid_state", status_code=409)
    lines = {str(ln.pk): ln for ln in c.lines.all()}
    with transaction.atomic():
        for r in rows:
            ln = lines.get(str(r.get("line_id")))
            if ln is None or r.get("quantity") in (None, ""):
                continue
            q = stock.dq(r["quantity"])
            if q < 0:
                raise DomainError("Counts can't be negative.", code="validation_error")
            if c.status == "review":
                ln.recount_qty = q
            else:
                ln.counted_qty = q
            ln.counted_by, ln.counted_at = request.user, timezone.now()
            ln.save()
        if not c.lines.filter(counted_qty__isnull=True).exists():
            pol = stock.policy(ctx.organization)
            need_recount = [ln for ln in c.lines.all() if ln.recount_qty is None and ln.system_qty and
                            abs(ln.counted_qty - ln.system_qty) / ln.system_qty * 100 > pol.count_recount_pct]
            c.status = "review" if need_recount and c.status == "counting" else c.status
            c.save(update_fields=["status", "updated_at"])
    return c


def count_summary(c: CycleCount):
    rows, value = [], ZERO
    for ln in c.lines.select_related("item", "location"):
        f = ln.final_qty
        var = (f - ln.system_qty) if f is not None else None
        v = (var * ln.item.avg_cost).quantize(CENT) if var else ZERO
        value += abs(v)
        rows.append((ln, var, v))
    return rows, value


def submit_count(request, ctx, c: CycleCount):
    """The counter submits; someone else approves (engine segregation). Zero variances close without approval."""
    wh_scope_check(ctx, "inventory.count.count", c.warehouse)
    if c.lines.filter(counted_qty__isnull=True).exists():
        raise DomainError("Count every line first.", code="incomplete_count")
    if c.status not in ("counting", "review"):
        raise DomainError("Already submitted.", code="invalid_state", status_code=409)
    if c.status == "review" and c.lines.filter(recount_qty__isnull=True).exists():
        pol = stock.policy(ctx.organization)
        pending = [ln for ln in c.lines.filter(recount_qty__isnull=True) if ln.system_qty and
                   abs(ln.counted_qty - ln.system_qty) / ln.system_qty * 100 > pol.count_recount_pct]
        if pending:
            raise DomainError(f"{len(pending)} line(s) are over the variance threshold and need a recount.", code="recount_required")
    pol = stock.policy(ctx.organization)
    if pol.counter_not_approver and not c.lines.filter(counted_by=request.user).exists() and c.created_by_id != request.user.pk:
        raise DomainError("Submit as one of the counters or the count owner.", code="forbidden", status_code=403)
    rows, value = count_summary(c)
    c.variance_value = value
    if not any(var for _, var, _ in rows):
        c.status, c.completed_at = "completed", timezone.now()
        c.save(update_fields=["status", "completed_at", "variance_value", "updated_at"])
        return c
    c.approval = engine.submit(request, "inventory.count", title=f"Count variance {c.number} at {c.warehouse.code}", amount=value,
                               description=f"{sum(1 for _, v, _ in rows if v)} lines with variance", org_unit=c.warehouse.org_unit,
                               resource_type="inventory.count", resource_id=str(c.pk))
    c.status = "pending_approval"
    c.save(update_fields=["approval", "status", "variance_value", "updated_at"])
    return c


@on_decision("inventory.count")
def _count_decided(req, outcome):
    c = CycleCount.objects.filter(pk=req.resource_id, status="pending_approval").first()
    if c is None:
        return
    if outcome != "approved":
        CycleCount.objects.filter(pk=c.pk).update(status="rejected" if outcome == "rejected" else "cancelled")
        return
    who = _decider(req)
    with transaction.atomic():
        for ln, var, _ in count_summary(c)[0]:
            if not var:
                continue
            adj = StockAdjustment.objects.create(
                organization=c.organization, number=num(c.organization, "adjustment"), warehouse=c.warehouse, item=ln.item, location=ln.location,
                owner=ln.owner, batch_no=ln.batch_no, delta=var, before_qty=ln.system_qty, after_qty=ln.final_qty, value=(abs(var) * ln.item.avg_cost).quantize(CENT),
                reason_code="count_error", note=f"Count {c.number}: counted {ln.final_qty:g}, system {ln.system_qty:g}", status="pending_approval",
                requested_by=c.created_by, approval=req, count=c)
            current = StockBalance.objects.filter(item=ln.item, location=ln.location, owner=ln.owner, batch_no=ln.batch_no, state="available") \
                .values_list("quantity", flat=True).first() or ZERO
            if current != ln.system_qty:  # stock moved after the count started: post the counted delta, flag for review
                raise_exception(c.organization, "count_moved", f"{c.number}: {ln.item.sku} at {ln.location} moved during the count; adjustment {adj.number} "
                                f"applied the counted difference. Review.", warehouse=c.warehouse, item=ln.item, source=("inventory.count", c.pk))
            if var < 0 and current < abs(var):
                adj.status = "rejected"
                adj.save(update_fields=["status"])
                continue
            _post_adjustment(adj, who, approval=req)
        c.status, c.completed_at = "completed", timezone.now()
        c.save(update_fields=["status", "completed_at", "updated_at"])


# ---------------------------------------------------------------------------------------------------------------------
# Quality: quarantine / damage / expiry → decision → release / supplier return / dispose / write-off
# ---------------------------------------------------------------------------------------------------------------------
def open_case(request, ctx, d: dict, *, system=False) -> QualityCase:
    org = ctx.organization if ctx else d["organization"]
    loc = get(Location.objects.filter(warehouse__organization=org).select_related("warehouse"), d.get("location_id"), "Location not found.")
    if ctx:
        wh_scope_check(ctx, "inventory.quality.manage", loc.warehouse)
    kind = d.get("kind")
    if kind not in ("quarantine", "damaged", "expired"):
        raise DomainError("Choose quarantine, damaged or expired.", code="validation_error")
    item = get(InventoryItem.objects.filter(organization=org), d.get("item_id"))
    owner = get(StockOwner.objects.filter(organization=org), d.get("owner_id")) if d.get("owner_id") else stock.click_owner(org)
    rc = _reason(org, d.get("reason_code") or {"damaged": "damage", "expired": "expiry", "quarantine": "quality_hold"}[kind],
                 "damage" if kind == "damaged" else "quarantine")
    if rc.requires_evidence and not system and not str(d.get("evidence", "")).strip():
        raise DomainError(f"“{rc.label}” needs evidence.", code="evidence_required")
    qty = stock.dq(d.get("quantity"))
    from_state = d.get("from_state") or "available"
    user = request.user if request else None
    with transaction.atomic():
        case = QualityCase.objects.create(organization=org, number=num(org, "quality"), kind=kind, warehouse=loc.warehouse, item=item,
                                          location=stock.area(loc.warehouse, "quarantine") if kind == "quarantine" else loc, owner=owner,
                                          batch_no=str(d.get("batch_no", "")), quantity=qty, reason_code=rc.code, note=str(d.get("note", ""))[:500],
                                          evidence=str(d.get("evidence", ""))[:300], value=(qty * item.avg_cost).quantize(CENT), opened_by=user or loc.warehouse.manager
                                          or _system_user(org))
        stock.move(org, kind=StockMove.Kind.EXPIRY if kind == "expired" else StockMove.Kind.STATE, item=item, quantity=qty, owner=owner, from_location=loc,
                   from_state=from_state, to_location=case.location, to_state=kind, batch_no=case.batch_no, serials=d.get("serials") or [], reason_code=rc.code,
                   note=case.note, reference=("inventory.quality", case.pk, case.number), user=user, idempotency_key=f"qc-open-{case.pk}")
    if request:
        record(request, "inventory.quality.opened", category="data", module="inventory", resource=case, new={"kind": kind, "sku": item.sku, "qty": str(qty)})
    return case


def _system_user(org):
    from apps.access.models import OSAccount

    acc = OSAccount.objects.filter(organization=org, status="active").select_related("user").order_by("created_at").first()
    return acc.user if acc else None


def decide_case(request, ctx, case: QualityCase, d: dict) -> QualityCase:
    wh_scope_check(ctx, "inventory.quality.manage", case.warehouse)
    if case.status not in ("open", "rejected"):
        raise DomainError("This case is closed or awaiting approval.", code="invalid_state", status_code=409)
    decision = d.get("decision")
    if decision not in dict(QualityCase._meta.get_field("decision").choices):
        raise DomainError("Choose a decision.", code="validation_error")
    case.decision, case.inspection_notes = decision, str(d.get("inspection_notes", ""))[:4000]
    case.decided_by = request.user
    if decision in ("dispose", "write_off"):
        case.status = "pending_approval"
        case.save()
        case.approval = engine.submit(request, "inventory.writeoff", title=f"{case.get_decision_display()} {case.number}: {case.quantity:g} × {case.item.sku}",
                                      amount=case.value, description=f"{case.get_kind_display()} — {case.note}", org_unit=case.warehouse.org_unit,
                                      resource_type="inventory.quality", resource_id=str(case.pk))
        case.save(update_fields=["approval", "updated_at"])
        return case
    with transaction.atomic():
        if decision == "release":
            to = get(case.warehouse.locations.filter(kind__in=Location.STORABLE, is_active=True), d.get("location_id")) if d.get("location_id") \
                else stock.suggest_putaway(case.item, case.warehouse, case.owner, case.batch_no) or stock.area(case.warehouse, "staging")
            if case.kind == "expired":
                raise DomainError("Expired stock can't be released to sale.", code="expired_not_sellable", status_code=409)
            stock.move(ctx.organization, kind=StockMove.Kind.STATE, item=case.item, quantity=case.quantity, owner=case.owner, from_location=case.location,
                       from_state=case.kind, to_location=to, batch_no=case.batch_no, reason_code=case.reason_code, note="Released after inspection",
                       reference=("inventory.quality", case.pk, case.number), user=request.user, idempotency_key=f"qc-release-{case.pk}")
        elif decision == "supplier_return":
            ret = create_return(request, ctx, {"kind": "supplier", "warehouse_id": case.warehouse_id, "supplier_id": d.get("supplier_id"),
                                               "owner_id": case.owner_id, "reason": f"{case.number}: {case.note or case.get_kind_display()}",
                                               "lines": [{"item_id": case.item_id, "quantity": str(case.quantity), "batch_no": case.batch_no,
                                                          "from_location_id": case.location_id, "from_state": case.kind}]})
            case.inspection_notes += f"\nSupplier return {ret.number}"
        else:  # repair / rework: held as blocked until it comes back
            stock.move(ctx.organization, kind=StockMove.Kind.STATE, item=case.item, quantity=case.quantity, owner=case.owner, from_location=case.location,
                       from_state=case.kind, to_location=case.location, to_state="blocked", batch_no=case.batch_no, reason_code=case.reason_code,
                       note=case.get_decision_display(), reference=("inventory.quality", case.pk, case.number), user=request.user,
                       idempotency_key=f"qc-{decision}-{case.pk}")
        case.status, case.closed_at = "closed", timezone.now()
        case.save()
    record(request, "inventory.quality.decided", category="data", module="inventory", resource=case, new={"decision": decision})
    return case


@on_decision("inventory.writeoff")
def _writeoff_decided(req, outcome):
    case = QualityCase.objects.filter(pk=req.resource_id, status="pending_approval").select_related("item", "owner", "location").first()
    if case is None:
        return
    if outcome != "approved":
        QualityCase.objects.filter(pk=case.pk).update(status="rejected")
        return
    who = _decider(req)
    with transaction.atomic():
        mv = stock.move(case.organization, kind=StockMove.Kind.DISPOSAL, item=case.item, quantity=case.quantity, owner=case.owner, from_location=case.location,
                        from_state=case.kind, batch_no=case.batch_no, reason_code=case.reason_code, note=f"{case.get_decision_display()} approved",
                        reference=("inventory.quality", case.pk, case.number), user=who, approval=req, idempotency_key=f"qc-dispose-{case.pk}")
        if case.owner.is_click:
            j = stock.post_value(case.organization, kind="loss", value=mv.value, source_type="inventory.quality", source_id=case.pk,
                                 description=f"{case.get_decision_display()} {case.number} {case.item.sku} ({case.get_kind_display()})", user=who)
            if j:
                StockMove.objects.filter(pk=mv.pk).update(journal=j)
        case.status, case.closed_at = "closed", timezone.now()
        case.save(update_fields=["status", "closed_at", "updated_at"])


def expire_batches(org) -> int:
    """Daily: expired stock leaves "available" automatically (it must never be sold) and opens a case for a decision."""
    today = timezone.localdate()
    n = 0
    for b in StockBalance.objects.filter(organization=org, state="available", quantity__gt=0, expiry_date__lt=today).select_related("item", "location"):
        open_case(None, None, {"organization": org, "kind": "expired", "location_id": b.location_id, "item_id": b.item_id, "owner_id": b.owner_id,
                               "batch_no": b.batch_no, "quantity": str(b.quantity), "reason_code": "expiry",
                               "note": f"Batch {b.batch_no or '—'} expired {b.expiry_date}"}, system=True)
        n += 1
    return n


# ---------------------------------------------------------------------------------------------------------------------
# Returns
# ---------------------------------------------------------------------------------------------------------------------
def create_return(request, ctx, d: dict) -> ReturnOrder:
    org = ctx.organization
    kind = d.get("kind")
    if kind not in ("customer", "partner", "supplier"):
        raise DomainError("Choose the return type.", code="validation_error")
    w = get(Warehouse.objects.filter(organization=org), d.get("warehouse_id"), "Choose a warehouse.")
    wh_scope_check(ctx, "inventory.return.create" if kind == "supplier" else "inventory.return.receive", w)
    owner = get(StockOwner.objects.filter(organization=org), d.get("owner_id")) if d.get("owner_id") else stock.click_owner(org)
    from apps.procurement.models import PurchaseOrder, Supplier

    supplier = get(Supplier.objects.filter(organization=org), d.get("supplier_id"), "Choose the supplier.") if kind == "supplier" else None
    po = PurchaseOrder.objects.filter(organization=org, pk=d.get("purchase_order_id")).first() if d.get("purchase_order_id") else None
    order_return = None
    if d.get("order_return_id"):
        from apps.orders.models import ReturnRequest

        order_return = get(ReturnRequest.objects.all(), d["order_return_id"], "Order return not found.")
    rows = d.get("lines") or []
    if not rows:
        raise DomainError("Add the returned items.", code="validation_error")
    with transaction.atomic():
        ret = ReturnOrder.objects.create(organization=org, number=num(org, "inv_return"), kind=kind, warehouse=w, owner=owner, supplier=supplier, purchase_order=po,
                                         order_return=order_return, reason=str(d.get("reason", ""))[:300] or "Return", created_by=request.user)
        value = ZERO
        for r in rows:
            it = get(InventoryItem.objects.filter(organization=org), r.get("item_id"))
            q = stock.dq(r.get("quantity"))
            loc = get(w.locations.all(), r.get("from_location_id")) if r.get("from_location_id") else None
            ReturnLine.objects.create(ret=ret, item=it, quantity=q, batch_no=str(r.get("batch_no", ""))[:60], from_location=loc)
            value += q * it.avg_cost
        ret.value = value.quantize(CENT)
        ret.save(update_fields=["value", "updated_at"])
        if kind == "supplier":
            ret.approval = engine.submit(request, "inventory.supplier_return", title=f"Return {ret.number} to {supplier}", amount=ret.value, description=ret.reason,
                                         org_unit=w.org_unit, resource_type="inventory.return", resource_id=str(ret.pk))
            ret.status = "pending_approval"
            ret.save(update_fields=["approval", "status", "updated_at"])
            for ln, r in zip(ret.lines.all(), rows):  # hold the goods so they can't be picked meanwhile
                if ln.from_location and (r.get("from_state") or "available") == "available":
                    stock.move(org, kind=StockMove.Kind.STATE, item=ln.item, quantity=ln.quantity, owner=owner, from_location=ln.from_location,
                               to_location=ln.from_location, to_state="blocked", batch_no=ln.batch_no, reason_code="supplier_return",
                               reference=("inventory.return", ret.pk, ret.number), user=request.user, idempotency_key=f"ret-hold-{ln.pk}")
                    ln.condition = "good"
                    ln.save(update_fields=["condition"])
                elif r.get("from_state"):
                    ln.condition = {"damaged": "damaged", "expired": "expired"}.get(r["from_state"], "opened")
                    ln.save(update_fields=["condition"])
    record(request, "inventory.return.created", category="data", module="inventory", resource=ret, new={"kind": kind, "lines": len(rows)})
    return ret


def receive_return(request, ctx, ret: ReturnOrder, d: dict):
    """Customer / partner return arrives: into the returns area as "awaiting inspection" (never straight to available)."""
    wh_scope_check(ctx, "inventory.return.receive", ret.warehouse)
    if ret.kind == "supplier" or ret.status != "authorized":
        raise DomainError("Nothing to receive on this return.", code="invalid_state", status_code=409)
    area = stock.area(ret.warehouse, "returns")
    rows = {str(r.get("line_id")): r for r in d.get("lines") or []}
    with transaction.atomic():
        for ln in ret.lines.select_related("item"):
            r = rows.get(str(ln.pk)) or {}
            got = stock.dq(r.get("received_qty", ln.quantity))
            if got <= 0:
                continue
            stock.move(ctx.organization, kind=StockMove.Kind.RETURN_IN, item=ln.item, quantity=got, owner=ret.owner, to_location=area, to_state="returned",
                       batch_no=ln.batch_no, serials=r.get("serials") or [], reference=("inventory.return", ret.pk, ret.number), user=request.user,
                       idempotency_key=f"ret-in-{ln.pk}")
            ln.received_qty = got
            ln.save(update_fields=["received_qty", "updated_at"])
        ret.status = "received"
        ret.save(update_fields=["status", "updated_at"])
    return ret


def inspect_return(request, ctx, ret: ReturnOrder, d: dict):
    wh_scope_check(ctx, "inventory.return.receive", ret.warehouse)
    if ret.status != "received":
        raise DomainError("Receive the return before inspecting.", code="invalid_state", status_code=409)
    area = stock.area(ret.warehouse, "returns")
    rows = {str(r.get("line_id")): r for r in d.get("lines") or []}
    with transaction.atomic():
        for ln in ret.lines.select_related("item").filter(received_qty__gt=0):
            r = rows.get(str(ln.pk))
            if not r or r.get("decision") not in ("restock", "quarantine", "damaged", "dispose"):
                raise DomainError("Give a decision for every returned line.", code="validation_error")
            ln.condition, ln.decision = r.get("condition") or "", r["decision"]
            ln.save(update_fields=["condition", "decision", "updated_at"])
            ref = ("inventory.return", ret.pk, ret.number)
            if ln.decision == "restock":
                stock.move(ctx.organization, kind=StockMove.Kind.STATE, item=ln.item, quantity=ln.received_qty, owner=ret.owner, from_location=area,
                           from_state="returned", to_location=area, batch_no=ln.batch_no, reason_code="customer_return", reference=ref, user=request.user,
                           idempotency_key=f"ret-restock-{ln.pk}")
                InventoryTask.objects.create(organization=ret.organization, kind="putaway", warehouse=ret.warehouse, item=ln.item, owner=ret.owner,
                                             quantity=ln.received_qty, batch_no=ln.batch_no, from_location=area,
                                             suggested_location=stock.suggest_putaway(ln.item, ret.warehouse, ret.owner, ln.batch_no),
                                             reference_type="inventory.return", reference_id=str(ret.pk), reference_label=ret.number)
            else:
                case = open_case(request, ctx, {"kind": "damaged" if ln.decision in ("damaged", "dispose") else "quarantine", "location_id": area.pk,
                                                "item_id": ln.item_id, "owner_id": ret.owner_id, "batch_no": ln.batch_no, "quantity": str(ln.received_qty),
                                                "from_state": "returned", "reason_code": "customer_return" if ln.decision != "damaged" else "damage",
                                                "note": f"From return {ret.number}: {r.get('note', '')}", "evidence": r.get("evidence") or ret.number},
                                 system=True)
                if ln.decision == "dispose":
                    decide_case(request, ctx, case, {"decision": "dispose", "inspection_notes": f"Return {ret.number} inspection"})
        ret.status, ret.closed_at = "closed", timezone.now()
        ret.save(update_fields=["status", "closed_at", "updated_at"])
    record(request, "inventory.return.inspected", category="data", module="inventory", resource=ret)
    return ret


@on_decision("inventory.supplier_return")
def _supplier_return_decided(req, outcome):
    ret = ReturnOrder.objects.filter(pk=req.resource_id, status="pending_approval").select_related("supplier").first()
    if ret is None:
        return
    if outcome == "approved":
        ReturnOrder.objects.filter(pk=ret.pk).update(status="authorized")
        notify(ret.created_by, "approval_result", f"{ret.number} approved — dispatch it to {ret.supplier}", link="/inventory/returns", module="inventory")
    else:  # release the hold
        for ln in ret.lines.filter(condition="good", from_location__isnull=False).select_related("item", "from_location"):
            stock.move(ret.organization, kind=StockMove.Kind.STATE, item=ln.item, quantity=ln.quantity, owner=ret.owner, from_location=ln.from_location,
                       from_state="blocked", to_location=ln.from_location, batch_no=ln.batch_no, reason_code="supplier_return_rejected",
                       reference=("inventory.return", ret.pk, ret.number), idempotency_key=f"ret-unhold-{ln.pk}")
        ReturnOrder.objects.filter(pk=ret.pk).update(status="cancelled")


def dispatch_supplier_return(request, ctx, ret: ReturnOrder, d: dict):
    """Goods leave for the supplier. The credit / debit note is Finance's: an exception reminds Finance to raise it."""
    wh_scope_check(ctx, "inventory.return.create", ret.warehouse)
    if ret.kind != "supplier" or ret.status != "authorized":
        raise DomainError("Dispatch approved supplier returns only.", code="invalid_state", status_code=409)
    with transaction.atomic():
        for ln in ret.lines.select_related("item", "from_location"):
            state = {"good": "blocked", "damaged": "damaged", "expired": "expired"}.get(ln.condition, "quarantine")
            stock.move(ctx.organization, kind=StockMove.Kind.SUPPLIER_RETURN, item=ln.item, quantity=ln.quantity, owner=ret.owner, from_location=ln.from_location,
                       from_state=state, batch_no=ln.batch_no, reference=("inventory.return", ret.pk, ret.number), user=request.user,
                       idempotency_key=f"ret-out-{ln.pk}")
        ret.status, ret.closed_at = "dispatched", timezone.now()
        ret.save(update_fields=["status", "closed_at", "updated_at"])
        raise_exception(ctx.organization, "supplier_credit_due", f"{ret.number}: goods worth ₹{ret.value:,.2f} returned to {ret.supplier}. Finance to raise the "
                        f"debit note / claim credit against the supplier's bill{(' ' + ret.purchase_order.number) if ret.purchase_order_id else ''}.",
                        severity="medium", warehouse=ret.warehouse, source=("inventory.return", ret.pk), dedupe=f"ret-credit-{ret.pk}")
    record(request, "inventory.return.dispatched", category="data", module="inventory", resource=ret)
    return ret


# ---------------------------------------------------------------------------------------------------------------------
# Opening balances & ownership
# ---------------------------------------------------------------------------------------------------------------------
def request_opening(request, ctx, d: dict):
    """Controlled opening balance: validated lines → approval (inventory + finance) → posted as opening moves."""
    org = ctx.organization
    w = get(Warehouse.objects.filter(organization=org), d.get("warehouse_id"), "Choose a warehouse.")
    wh_scope_check(ctx, "inventory.adjustment.create", w)
    errors, clean = [], []
    for i, r in enumerate(d.get("lines") or [], start=1):
        it = InventoryItem.objects.filter(organization=org, sku__iexact=str(r.get("sku", "")).strip()).first()
        loc = w.locations.filter(code__iexact=str(r.get("location", "")).strip()).first()
        try:
            q = stock.dq(r.get("quantity"))
        except DomainError:
            q = None
        if it is None:
            errors.append(f"Row {i}: unknown SKU {r.get('sku')!r}")
        if loc is None or (loc and loc.kind not in Location.STORABLE):
            errors.append(f"Row {i}: unknown storage location {r.get('location')!r}")
        if q is None or q <= 0:
            errors.append(f"Row {i}: invalid quantity")
        if it and it.track_batch and not r.get("batch_no"):
            errors.append(f"Row {i}: {it.sku} needs a batch")
        if it and it.track_serial and q and len(r.get("serials") or []) != q:
            errors.append(f"Row {i}: {it.sku} needs {q:g} serials")
        if not errors:
            clean.append({"item_id": str(it.pk), "location_id": str(loc.pk), "quantity": str(q), "batch_no": str(r.get("batch_no", "")),
                          "expiry_date": r.get("expiry_date") or None, "serials": r.get("serials") or [], "unit_cost": str(r.get("unit_cost") or 0),
                          "owner_id": r.get("owner_id")})
    if errors:
        raise DomainError("The opening balance has errors; nothing was loaded.", code="validation_error", details={"rows": errors[:50]})
    if not clean:
        raise DomainError("Add at least one line.", code="validation_error")
    value = sum(Decimal(x["quantity"]) * Decimal(x["unit_cost"]) for x in clean).quantize(CENT)
    ref = num(org, "opening")
    appr = engine.submit(request, "inventory.opening", title=f"Opening inventory {ref} — {w.code} ({len(clean)} lines)", amount=value,
                         description=str(d.get("note", ""))[:2000] or "Opening balance", org_unit=w.org_unit, resource_type="inventory.opening",
                         resource_id=ref, metadata={"warehouse_id": str(w.pk), "lines": clean})
    record(request, "inventory.opening.requested", category="data", module="inventory", resource_type="inventory.opening", resource_id=ref,
           new={"lines": len(clean), "value": str(value)})
    return {"reference": ref, "approval_id": str(appr.pk), "lines": len(clean), "value": value}


@on_decision("inventory.opening")
def _opening_decided(req, outcome):
    if outcome != "approved":
        return
    org, who = req.organization, _decider(req)
    for i, x in enumerate((req.metadata or {}).get("lines", [])):
        it = InventoryItem.objects.get(pk=x["item_id"])
        owner = StockOwner.objects.filter(organization=org, pk=x.get("owner_id")).first() if x.get("owner_id") else stock.click_owner(org)
        stock.move(org, kind=StockMove.Kind.OPENING, item=it, quantity=x["quantity"], owner=owner, to_location=Location.objects.get(pk=x["location_id"]),
                   batch_no=x["batch_no"], expiry_date=parse_date(x["expiry_date"]) if x.get("expiry_date") else None, serials=x["serials"],
                   unit_cost=x["unit_cost"], reason_code="opening_balance", reference=("inventory.opening", req.resource_id, req.resource_id), user=who,
                   approval=req, idempotency_key=f"open-{req.resource_id}-{i}")
        if owner.is_click:
            stock.update_avg_cost(it, Decimal(x["quantity"]), Decimal(x["unit_cost"]))


def request_ownership_change(request, ctx, d: dict):
    org = ctx.organization
    bal = get(StockBalance.objects.filter(organization=org).select_related("warehouse", "item", "owner"), d.get("balance_id"), "Stock not found.")
    wh_scope_check(ctx, "inventory.adjustment.create", bal.warehouse)
    to = get(StockOwner.objects.filter(organization=org), d.get("to_owner_id"), "Choose the new owner.")
    if to.pk == bal.owner_id:
        raise DomainError("Already owned by them.", code="validation_error")
    q = stock.dq(d.get("quantity"))
    if q <= 0 or q > bal.quantity:
        raise DomainError(f"Transfer between 1 and {bal.quantity:g}.", code="validation_error")
    reason = str(d.get("reason", "")).strip()
    if not reason:
        raise DomainError("Reference the commercial event (e.g. consignment sale, purchase invoice).", code="validation_error")
    appr = engine.submit(request, "inventory.ownership", title=f"Ownership: {q:g} × {bal.item.sku} {bal.owner} → {to}", description=reason,
                         org_unit=bal.warehouse.org_unit, resource_type="inventory.ownership", resource_id=str(bal.pk),
                         metadata={"balance_id": str(bal.pk), "to_owner_id": str(to.pk), "quantity": str(q), "reason": reason[:300]})
    return appr


@on_decision("inventory.ownership")
def _ownership_decided(req, outcome):
    if outcome != "approved":
        return
    m = req.metadata or {}
    bal = StockBalance.objects.filter(pk=m.get("balance_id")).select_related("item", "location", "owner").first()
    to = StockOwner.objects.filter(pk=m.get("to_owner_id")).first()
    if bal is None or to is None:
        return
    stock.move(req.organization, kind=StockMove.Kind.OWNERSHIP, item=bal.item, quantity=m["quantity"], owner=bal.owner, from_location=bal.location,
               from_state=bal.state, to_location=bal.location, to_state=bal.state, to_owner=to, batch_no=bal.batch_no, note=m.get("reason", ""),
               reference=("inventory.ownership", req.pk, req.reference), user=_decider(req), approval=req, idempotency_key=f"own-{req.pk}")


def totals_by_owner(org):
    return list(StockBalance.objects.filter(organization=org, quantity__gt=0).values("owner__kind").annotate(units=Sum("quantity")))
