"""Network master data: nodes (referencing warehouses / suppliers / partners), carriers, vehicles, rate cards, cost estimates."""

from __future__ import annotations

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

from .models import Carrier, RateCard, ScPolicy, SupplyNode, Vehicle

ZERO = Decimal("0")
CENT = Decimal("0.01")
WH_KIND = {"fulfillment": "fulfillment", "distribution": "fulfillment", "dark_store": "dark_store", "retail": "store", "organic": "store",
           "agri": "store", "partner": "partner", "3pl": "3pl"}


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


def policy(org) -> ScPolicy:
    p, _ = ScPolicy.objects.get_or_create(organization=org)
    return p


def warehouse_node(w) -> SupplyNode:
    """The network node for an Inventory warehouse (created on first use; the warehouse stays Inventory's)."""
    node = SupplyNode.objects.filter(warehouse=w).first()
    if node:
        return node
    party = {"click_owned": "click", "leased": "click", "partner": "partner", "third_party": "third_party"}[w.ownership]
    op = {"click": "click", "partner": "partner", "third_party": "carrier"}[w.operator]
    with transaction.atomic():
        return SupplyNode.objects.create(organization=w.organization, code=w.code, name=w.name, kind=WH_KIND.get(w.type.code, "warehouse"), warehouse=w,
                                         partner=w.partner, owner_kind=party, operator_kind=op, operator_name=w.operator_name, org_unit=w.org_unit,
                                         city=w.city, state=w.state, address=w.address, capacity_per_day=w.capacity_units)


def supplier_node(s) -> SupplyNode:
    node = SupplyNode.objects.filter(organization=s.organization, supplier=s, kind__in=["supplier", "manufacturer"]).first()
    if node:
        return node
    return SupplyNode.objects.create(organization=s.organization, code=f"S-{s.code}"[:24], name=str(s), kind="manufacturer" if s.supplier_type == "manufacturer"
                                     else "supplier", supplier=s, owner_kind="supplier", operator_kind="supplier", operator_name=str(s), city=s.city or "",
                                     address=getattr(s, "address", "") or "")


def create_node(request, ctx, d: dict) -> SupplyNode:
    ctx.require("supply_chain.settings.configure")
    kind = d.get("kind")
    if kind not in SupplyNode.Kind.values or kind in ("warehouse",):
        raise DomainError("Choose a node type. Warehouses come from Inventory automatically.", code="validation_error")
    name = str(d.get("name", "")).strip()
    if not name:
        raise DomainError("Enter a name.", code="validation_error")
    owner, op = d.get("owner_kind") or "click", d.get("operator_kind") or "click"
    if op != "click" and not str(d.get("operator_name", "")).strip():
        raise DomainError("Name who operates this node.", code="validation_error")
    n = SupplyNode.objects.create(organization=ctx.organization, code=str(d.get("code") or "").strip().upper()[:24] or num(ctx.organization, "node"), name=name[:150],
                                  kind=kind, supplier_id=d.get("supplier_id") or None, partner_id=d.get("partner_id") or None, owner_kind=owner,
                                  operator_kind=op, operator_name=str(d.get("operator_name", ""))[:150], org_unit_id=d.get("org_unit_id") or None,
                                  city=str(d.get("city", ""))[:80], state=str(d.get("state", ""))[:80], address=str(d.get("address", ""))[:300],
                                  capacity_per_day=d.get("capacity_per_day") or None, services=d.get("services") or [])
    record(request, "supply_chain.node.created", category="config", module="supply_chain", resource=n, new={"code": n.code, "kind": kind, "owner": owner})
    return n


# ---------------------------------------------------------------------------------------------------------------------
# Carriers
# ---------------------------------------------------------------------------------------------------------------------
def create_carrier(request, ctx, d: dict) -> Carrier:
    ctx.require("supply_chain.carrier.manage")
    org = ctx.organization
    kind = d.get("kind")
    if kind not in Carrier.Kind.values:
        raise DomainError("Choose the carrier type.", code="validation_error")
    name = str(d.get("name", "")).strip()
    if not name:
        raise DomainError("Enter the carrier's name.", code="validation_error")
    if Carrier.objects.filter(organization=org, name__iexact=name).exists():
        raise DomainError(f"A carrier called {name} already exists.", code="duplicate", status_code=409)
    from apps.procurement.models import Supplier

    supplier = get(Supplier.objects.filter(organization=org), d["supplier_id"], "Supplier not found.") if d.get("supplier_id") else None
    if kind in ("company", "3pl") and supplier is None:
        raise DomainError("Link the procurement supplier record: Click buys this carrier's services, so bills and contracts go through Procurement.",
                          code="supplier_required")
    with transaction.atomic():
        c = Carrier.objects.create(organization=org, code=str(d.get("code") or "").strip().upper()[:24] or num(org, "carrier"), name=name[:150], kind=kind,
                                   supplier=supplier, contract_id=d.get("contract_id") or None, partner_id=d.get("partner_id") or None,
                                   modes=d.get("modes") or [], service_areas=d.get("service_areas") or [], contact_name=str(d.get("contact_name", ""))[:120],
                                   contact_phone=str(d.get("contact_phone", ""))[:30], contact_email=str(d.get("contact_email", ""))[:254],
                                   daily_capacity=d.get("daily_capacity") or None, insurance_expiry=d.get("insurance_expiry") or None, created_by=request.user)
        if kind == "own_fleet":
            c.status = "active"
            c.save(update_fields=["status"])
        else:
            c.approval = engine.submit(request, "supply_chain.carrier", title=f"Activate carrier {c.name}", description=f"{c.get_kind_display()} · {', '.join(c.modes)}",
                                       resource_type="supply_chain.carrier", resource_id=str(c.pk))
            c.save(update_fields=["approval"])
    record(request, "supply_chain.carrier.created", category="config", module="supply_chain", resource=c, new={"kind": kind, "supplier": str(supplier) if supplier else None})
    return c


@on_decision("supply_chain.carrier")
def _carrier_decided(req, outcome):
    c = Carrier.objects.filter(pk=req.resource_id, status="pending").first()
    if c is None:
        return
    c.status = "active" if outcome == "approved" else "inactive"
    c.save(update_fields=["status", "updated_at"])
    if c.created_by:
        notify(c.created_by, "approval_result", f"Carrier {c.name} {'activated' if outcome == 'approved' else 'not activated'}", link="/supply-chain/carriers",
               module="supply_chain")


def set_carrier_status(request, ctx, c: Carrier, status: str, reason: str):
    ctx.require("supply_chain.carrier.configure")
    if status not in ("active", "suspended", "inactive") or (status == "active" and c.status == "pending"):
        raise DomainError("Choose active, suspended or inactive (pending carriers are activated by approval).", code="validation_error")
    if len(reason.strip()) < 5:
        raise DomainError("Give a reason.", code="validation_error")
    old = c.status
    c.status = status
    c.save(update_fields=["status", "updated_at"])
    record(request, "supply_chain.carrier.status", category="config", module="supply_chain", resource=c, old={"status": old}, new={"status": status, "reason": reason})
    return c


def add_rate_card(request, ctx, c: Carrier, d: dict) -> RateCard:
    ctx.require("supply_chain.carrier.manage")
    vals = {k: Decimal(str(d.get(k) or 0)) for k in ("base", "per_km", "per_kg", "per_package", "minimum", "fuel_surcharge_pct")}
    if any(v < 0 for v in vals.values()):
        raise DomainError("Rates can't be negative.", code="validation_error")
    rc = RateCard.objects.create(carrier=c, name=str(d.get("name") or "Rate card")[:80], mode=str(d.get("mode", ""))[:20], zone=str(d.get("zone", ""))[:60],
                                 valid_from=d.get("valid_from") or timezone.localdate(), valid_to=d.get("valid_to") or None, **vals)
    record(request, "supply_chain.rate_card.created", category="config", module="supply_chain", resource=c, new={k: str(v) for k, v in vals.items()})
    return rc


def estimate_cost(carrier: Carrier | None, *, km=None, kg=None, packages=1, zone="", mode="") -> tuple[Decimal | None, str]:
    """Rate-card estimate (labelled as an estimate). None when no active card applies."""
    if carrier is None:
        return None, "No carrier"
    today = timezone.localdate()
    cards = carrier.rate_cards.filter(is_active=True, valid_from__lte=today).filter(Q(valid_to__isnull=True) | Q(valid_to__gte=today))
    if mode:
        cards = cards.filter(Q(mode="") | Q(mode=mode))
    card = (cards.filter(zone__iexact=zone).first() if zone else None) or cards.filter(zone="").first()
    if card is None:
        return None, "No active rate card"
    cost = card.base + card.per_km * Decimal(str(km or 0)) + card.per_kg * Decimal(str(kg or 0)) + card.per_package * Decimal(packages or 1)
    cost = max(cost, card.minimum) * (1 + card.fuel_surcharge_pct / 100)
    return cost.quantize(CENT), f"Estimate from rate card “{card.name}”"


def create_vehicle(request, ctx, d: dict) -> Vehicle:
    ctx.require("supply_chain.carrier.manage")
    reg = str(d.get("registration", "")).strip().upper().replace(" ", "")
    if not reg:
        raise DomainError("Enter the registration number.", code="validation_error")
    if Vehicle.objects.filter(organization=ctx.organization, registration=reg).exists():
        raise DomainError(f"{reg} is already registered.", code="duplicate", status_code=409)
    v = Vehicle.objects.create(organization=ctx.organization, registration=reg[:20], kind=str(d.get("kind") or "van")[:20], capacity_kg=d.get("capacity_kg") or None,
                               capacity_packages=d.get("capacity_packages") or None, owner_kind=d.get("owner_kind") or "click", carrier_id=d.get("carrier_id") or None,
                               insurance_expiry=d.get("insurance_expiry") or None, fitness_expiry=d.get("fitness_expiry") or None,
                               temperature_controlled=bool(d.get("temperature_controlled")))
    record(request, "supply_chain.vehicle.created", category="config", module="supply_chain", resource=v, new={"registration": reg})
    return v
