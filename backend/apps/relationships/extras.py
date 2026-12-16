"""Partners & Suppliers — the relationship graph (one organization → its relationships → the operational records each one
runs, read from the modules that own them) and a controlled CSV import of organizations (validated, dry-run first,
duplicates never merged)."""

from __future__ import annotations

import csv
import io
import re

from django.db.models import Count, Sum

from apps.audit.services import record
from apps.core.api.exceptions import DomainError

from . import core
from .models import ExternalOrganization

IMPORT_MAX_ROWS = 2000


def _count_sum(qs, field):
    a = qs.aggregate(n=Count("pk"), v=Sum(field))
    return {"count": a["n"] or 0, "value": a["v"] or 0}


def graph(ctx, o: ExternalOrganization) -> dict:
    """Per relationship: linked records summarized, each block shown only to people who may see that module's records.
    The records stay in their own modules (orders, Procurement, Supply Chain, Finance) — nothing is copied here."""
    from apps.finance.models import SettlementLine, TransactionBreakdown
    from apps.orders.models import Order
    from apps.procurement.models import PurchaseOrder
    from apps.supplychain.models import Shipment

    org = ctx.organization
    out = []
    for r in o.relationships.select_related("partner", "supplier", "carrier"):
        node = {"relationship": r.number, "id": str(r.pk), "kind": r.kind, "status": r.status, "links": []}
        if r.partner_id:
            node["links"].append({"type": "partner", "label": str(r.partner), "id": str(r.partner_id)})
            if ctx.has("operations.order.view") or ctx.has("sales.customer.view"):
                node["links"].append({"type": "orders", "label": "Customer orders (stores this partner runs)",
                                      **_count_sum(Order.objects.filter(store__partner_link__partner_id=r.partner_id), "total")})
            if ctx.has("finance.settlement.view"):
                node["links"].append({"type": "settlements", "label": "Settlement lines",
                                      **_count_sum(SettlementLine.objects.filter(partner_id=r.partner_id, batch__organization=org), "partner_share")})
                node["links"].append({"type": "breakdowns", "label": "Marketplace transactions (gross)",
                                      **_count_sum(TransactionBreakdown.objects.filter(organization=org, partner_id=r.partner_id), "gross")})
        if r.supplier_id:
            node["links"].append({"type": "supplier", "label": str(r.supplier), "id": str(r.supplier_id)})
            if ctx.has("procurement.order.view"):
                node["links"].append({"type": "purchase_orders", "label": "Purchase orders",
                                      **_count_sum(PurchaseOrder.objects.filter(organization=org, supplier_id=r.supplier_id), "total")})
        if r.carrier_id:
            node["links"].append({"type": "carrier", "label": str(r.carrier), "id": str(r.carrier_id)})
            if ctx.has("supply_chain.shipment.view"):
                node["links"].append({"type": "shipments", "label": "Shipments", **_count_sum(Shipment.objects.filter(organization=org, carrier_id=r.carrier_id),
                                                                                             "declared_value")})
        node["documents"] = r.documents.count()
        node["open_cases"] = r.corrective_actions.exclude(status="closed").count() + r.disputes.exclude(status__in=["resolved", "closed"]).count()
        out.append(node)
    return {"organization": {"id": str(o.pk), "code": o.code, "name": o.legal_name}, "relationships": out}


def import_organizations(request, ctx, file, *, dry_run: bool) -> dict:
    """CSV columns: any of core.ORG_FIELDS (legal_name required). Each row is validated the same way as the form; possible
    duplicates are reported and skipped (create them by hand after review). Nothing is written on a dry run."""
    ctx.require("partners.organization.create")
    if file is None:
        raise DomainError("Attach a CSV file.", code="validation_error")
    try:
        text = file.read().decode("utf-8-sig")
    except UnicodeDecodeError:
        raise DomainError("The file must be UTF-8 CSV.", code="validation_error")
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows:
        raise DomainError("The file has no rows.", code="validation_error")
    if len(rows) > IMPORT_MAX_ROWS:
        raise DomainError(f"Import at most {IMPORT_MAX_ROWS} rows at a time.", code="too_many_rows")
    unknown = sorted(set(rows[0].keys()) - set(core.ORG_FIELDS))
    result = {"dry_run": dry_run, "rows": len(rows), "created": 0, "valid": 0, "errors": [], "duplicates": [], "ignored_columns": unknown}
    seen = set()
    for i, raw in enumerate(rows, start=2):  # row 1 is the header
        d = {k: (v or "").strip() for k, v in raw.items() if k in core.ORG_FIELDS}
        key = (d.get("legal_name", "").lower(), d.get("tax_id", "").upper())
        if key in seen:
            result["errors"].append({"row": i, "error": "Repeated in this file."})
            continue
        seen.add(key)
        if not d.get("legal_name"):
            result["errors"].append({"row": i, "error": "legal_name is required."})
            continue
        dups = core.duplicates(ctx.organization, d)
        if dups:
            result["duplicates"].append({"row": i, "name": d["legal_name"], "matches": [m.get("code") or m.get("name") for m in dups][:5]})
            continue
        if dry_run:
            gst = d.get("tax_id", "").upper()
            if gst and (d.get("country") or "IN") == "IN" and not re.fullmatch(r"\d{2}[A-Z]{5}\d{4}[A-Z][A-Z\d]Z[A-Z\d]", gst):
                result["errors"].append({"row": i, "error": "Invalid GSTIN."})
                continue
            result["valid"] += 1
            continue
        try:
            core.create_org(request, ctx, d)
        except DomainError as e:
            result["errors"].append({"row": i, "error": str(e.detail if hasattr(e, "detail") else e)})
            continue
        result["created"] += 1
        result["valid"] += 1
    if not dry_run:
        record(request, "partners.organizations.imported", category="data", module="partners",
               new={"rows": len(rows), "created": result["created"], "duplicates": len(result["duplicates"]), "errors": len(result["errors"])})
    return result


def missing_documents(org) -> list[dict]:
    """Active relationships that are missing a document their compliance rules require (rules can change after activation)."""
    from .models import Relationship
    out = []
    for r in Relationship.objects.filter(organization=org, status__in=["active", "restricted"]).select_related("external").prefetch_related("documents")[:2000]:
        have = {d.doc_type for d in r.documents.all() if d.status == "verified"}
        miss = [d for d in core.required_documents(r) if d not in have]
        if miss:
            out.append({"relationship": r.number, "id": str(r.pk), "name": str(r.external), "missing": miss})
    return out
