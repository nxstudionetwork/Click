"""Sales & Commerce services: leads → opportunities → quotes (pricing engine, central tax, discount approval) → sales
orders (credit check → Inventory fulfillment / partner fulfilment → Finance invoice), pricing rules and promotions through
approval, subscriptions, after-sales requests handed to Finance, and commercial-risk flags.

Boundaries: money is posted by Finance only; stock by Inventory only; shipments by Supply Chain only (Inventory's dispatch
creates them); customers, products and legal entities are read from their own modules."""

from __future__ import annotations

from datetime import date as Date
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance import ledger
from apps.organization.commercial import click_is_principal
from apps.workflows import engine
from apps.workflows.hooks import on_decision
from apps.workspace.notify import notify

from .models import (Account, Activity, AfterSalesRequest, CommercialFlag, Lead, Opportunity, OrderEvent, PipelineStage, PriceRule, Promotion, Quote,
                     QuoteLine, SalesOrder, SalesOrderLine, StageChange, Subscription, SubscriptionPlan)

ZERO, HUNDRED = Decimal("0"), Decimal("100")
EVENTS: list = []  # callables(event_name, payload) — other modules subscribe to commerce events (LeadCreated, QuoteApproved, OrderConfirmed …)



def q2(v) -> Decimal:
    return Decimal(v).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def dec(v, field="amount", *, allow_negative=False) -> Decimal:
    try:
        d = Decimal(str(v if v not in (None, "") else "0"))
    except Exception:
        raise DomainError("Enter a number.", code="validation_error", details={field: ["Enter a number."]})
    if d < 0 and not allow_negative:
        raise DomainError("Must not be negative.", code="validation_error", details={field: ["Must not be negative."]})
    return d


def num(org, key):
    return ledger.next_number(org, key)


def emit(name: str, **payload):
    for fn in EVENTS:
        try:
            fn(name, payload)
        except Exception:  # a subscriber never breaks the sale
            pass


def settings_for(org) -> dict:
    from .models import SalesPolicy

    p, _ = SalesPolicy.objects.get_or_create(organization=org)
    return {"quote_discount_auto_pct": p.quote_discount_auto_pct, "quote_validity_days": p.quote_validity_days,
            "stale_opportunity_days": p.stale_opportunity_days, "lead_response_hours": p.lead_response_hours}


def get(qs, pk):
    obj = qs.filter(pk=pk).first()
    if obj is None:
        raise DomainError("Not found.", code="not_found", status_code=404)
    return obj


def scoped(ctx, qs, code, *, owner="owner", unit="org_unit"):
    return qs.filter(ctx.scope(code).q(unit=unit, owner=owner))


def _home_unit(ctx):
    return ctx.employee.org_unit if ctx.employee else None


# ---------------------------------------------------------------------------------------------------------------------
# Leads
# ---------------------------------------------------------------------------------------------------------------------
def score_lead(lead: Lead) -> tuple[int, list[str]]:
    """Explainable score: each point has a reason. A score is a prioritisation aid, not a decision."""
    pts, why = 0, []
    if lead.email or lead.phone:
        pts += 10; why.append("+10 reachable (phone or email)")
    if lead.consent_to_contact:
        pts += 10; why.append("+10 consented to be contacted")
    if lead.company:
        pts += 10; why.append("+10 business named")
    if lead.expected_value >= 500000:
        pts += 25; why.append("+25 expected value ≥ ₹5L")
    elif lead.expected_value >= 50000:
        pts += 15; why.append("+15 expected value ≥ ₹50k")
    if lead.source in ("existing_customer", "partner_referral", "business_referral"):
        pts += 20; why.append(f"+20 warm source ({lead.source.replace('_', ' ')})")
    if lead.expected_close and lead.expected_close <= timezone.localdate() + timedelta(days=60):
        pts += 10; why.append("+10 expected to close within 60 days")
    if lead.lead_type == "enterprise":
        pts += 15; why.append("+15 enterprise")
    return min(pts, 100), why


def create_lead(request, ctx, d: dict) -> Lead:
    ctx.require("sales.lead.create")
    name = str(d.get("name") or "").strip()
    if not name:
        raise DomainError("Enter the contact's name.", code="validation_error", details={"name": ["Required."]})
    if d.get("source") and d["source"] not in Lead.SOURCES:
        raise DomainError("Unknown lead source.", code="validation_error", details={"source": ["Choose a source."]})
    email, phone = str(d.get("email") or "").strip().lower(), str(d.get("phone") or "").strip()
    dup = Lead.objects.filter(organization=ctx.organization).exclude(status__in=["disqualified", "converted"]).filter(
        (Q(email__iexact=email) if email else Q(pk__in=[])) | (Q(phone=phone) if phone else Q(pk__in=[]))).first()
    if dup and not d.get("confirm_not_duplicate"):
        raise DomainError(f"An open lead with this contact already exists ({dup.number}).", code="possible_duplicate", status_code=409,
                          details={"duplicates": [{"id": str(dup.pk), "number": dup.number, "name": dup.name}]})
    lead = Lead(organization=ctx.organization, number=num(ctx.organization, "lead"), name=name[:150], company=str(d.get("company") or "")[:200],
                email=email[:254], phone=phone[:20], lead_type=d.get("lead_type") or "b2b", source=d.get("source") or "direct",
                campaign=str(d.get("campaign") or "")[:120], interest=str(d.get("interest") or "")[:300], expected_value=dec(d.get("expected_value"), "expectedValue"),
                expected_close=d.get("expected_close") or None, priority=d.get("priority") or "medium", consent_to_contact=bool(d.get("consent_to_contact")),
                next_action=str(d.get("next_action") or "")[:200], owner_id=d.get("owner_id") or request.user.pk,
                org_unit_id=d.get("org_unit_id") or (_home_unit(ctx).pk if _home_unit(ctx) else None), territory_id=d.get("territory_id") or None,
                created_by=request.user)
    lead.score, lead.score_reasons = score_lead(lead)
    lead.save()
    record(request, "sales.lead.created", category="data", module="sales", resource=lead, new={"number": lead.number, "source": lead.source})
    emit("LeadCreated", lead=str(lead.pk))
    return lead


LEAD_FIELDS = ("name", "company", "email", "phone", "lead_type", "source", "campaign", "interest", "priority", "next_action")


def update_lead(request, ctx, lead: Lead, d: dict) -> Lead:
    ctx.require("sales.lead.edit")
    if lead.status == "converted":
        raise DomainError("A converted lead is read-only; work on its opportunity.", code="invalid_state", status_code=409)
    for f in LEAD_FIELDS:
        if f in d:
            setattr(lead, f, str(d[f] or "")[:300])
    for f in ("expected_value",):
        if f in d:
            lead.expected_value = dec(d[f], "expectedValue")
    if "expected_close" in d:
        lead.expected_close = d["expected_close"] or None
    if "consent_to_contact" in d:
        lead.consent_to_contact = bool(d["consent_to_contact"])
    if "owner_id" in d:
        lead.owner_id = d["owner_id"] or None
    if "status" in d:
        st = d["status"]
        if st not in ("new", "contacted", "qualified", "nurturing", "disqualified"):
            raise DomainError("Use Convert to turn a lead into an opportunity.", code="validation_error")
        if st == "disqualified" and not str(d.get("disqualify_reason") or "").strip():
            raise DomainError("Say why the lead is disqualified.", code="validation_error", details={"disqualifyReason": ["Required."]})
        lead.status, lead.disqualify_reason = st, str(d.get("disqualify_reason") or "")[:300]
    lead.score, lead.score_reasons = score_lead(lead)
    lead.save()
    record(request, "sales.lead.changed", category="data", module="sales", resource=lead, new={k: str(v) for k, v in d.items() if k != "notes"})
    return lead


def find_or_create_external(request, org, name: str, d: dict):
    """Business customers reuse the Partners & Suppliers organization master: link to an existing (possibly duplicate)
    organization when it matches, otherwise create it once."""
    from apps.relationships import core as rel
    from apps.relationships.models import ExternalOrganization

    if d.get("external_id"):
        return get(ExternalOrganization.objects.filter(organization=org), d["external_id"])
    matches = rel.duplicates(org, {"legal_name": name, "email": d.get("email") or "", "phone": d.get("phone") or "", "tax_id": d.get("tax_id") or ""})
    if matches:
        return ExternalOrganization.objects.get(pk=matches[0]["id"])
    o = ExternalOrganization.objects.create(organization=org, code=num(org, "ext_org"), legal_name=name[:200], email=str(d.get("email") or "")[:254],
                                            phone=str(d.get("phone") or "")[:20], city=str(d.get("city") or "")[:80], tax_id=str(d.get("tax_id") or "")[:20].upper(),
                                            owner=request.user, created_by=request.user)
    record(request, "partners.organization.created", category="data", module="sales", resource=o, new={"code": o.code, "name": o.legal_name, "via": "sales"})
    return o


def ensure_account(request, org, external, *, owner=None, org_unit=None, territory=None) -> Account:
    acc = Account.objects.filter(external=external).first()
    if acc:
        return acc
    acc = Account.objects.create(organization=org, number=num(org, "sales_account"), external=external, owner=owner or request.user,
                                 org_unit=org_unit, territory=territory, billing_address=external.address)
    record(request, "sales.account.created", category="data", module="sales", resource=acc, new={"number": acc.number, "organization": external.code})
    return acc


def first_stage(org) -> PipelineStage:
    st = PipelineStage.objects.filter(organization=org, is_active=True, is_won=False, is_lost=False).order_by("sequence").first()
    if st is None:
        raise DomainError("No pipeline stages are configured.", code="not_configured", status_code=409)
    return st


def convert_lead(request, ctx, lead: Lead, d: dict) -> Opportunity:
    ctx.require("sales.opportunity.create")
    if lead.status in ("converted", "disqualified"):
        raise DomainError("This lead is already closed.", code="invalid_state", status_code=409)
    with transaction.atomic():
        account = None
        if lead.lead_type != "b2c" and (lead.company or d.get("external_id")):
            ext = find_or_create_external(request, ctx.organization, lead.company or lead.name, {"email": lead.email, "phone": lead.phone, **d})
            account = ensure_account(request, ctx.organization, ext, owner=lead.owner, org_unit=lead.org_unit, territory=lead.territory)
            lead.external = ext
        st = first_stage(ctx.organization)
        opp = Opportunity.objects.create(organization=ctx.organization, number=num(ctx.organization, "opportunity"),
                                         name=str(d.get("name") or f"{lead.company or lead.name} — {lead.interest or 'opportunity'}")[:200], account=account,
                                         customer=lead.customer, lead=lead, stage=st, probability=st.probability,
                                         amount=dec(d.get("amount") if d.get("amount") not in (None, "") else lead.expected_value, "amount"),
                                         expected_close=d.get("expected_close") or lead.expected_close, source=lead.source, owner=lead.owner or request.user,
                                         org_unit=lead.org_unit, territory=lead.territory, stage_changed_at=timezone.now(),
                                         commercial_model=d.get("commercial_model") or "click_operated")
        StageChange.objects.create(opportunity=opp, to_stage=st.key, amount=opp.amount, actor=request.user, note=f"Converted from {lead.number}")
        lead.status = "converted"
        lead.save(update_fields=["status", "external", "updated_at"])
    record(request, "sales.lead.converted", category="data", module="sales", resource=lead, new={"opportunity": opp.number})
    emit("OpportunityCreated", opportunity=str(opp.pk))
    return opp


# ---------------------------------------------------------------------------------------------------------------------
# Opportunities & activities
# ---------------------------------------------------------------------------------------------------------------------
def create_opportunity(request, ctx, d: dict) -> Opportunity:
    ctx.require("sales.opportunity.create")
    if not str(d.get("name") or "").strip():
        raise DomainError("Name the opportunity.", code="validation_error", details={"name": ["Required."]})
    account = get(Account.objects.filter(organization=ctx.organization), d["account_id"]) if d.get("account_id") else None
    st = first_stage(ctx.organization)
    opp = Opportunity.objects.create(organization=ctx.organization, number=num(ctx.organization, "opportunity"), name=str(d["name"])[:200], account=account,
                                     stage=st, probability=st.probability, amount=dec(d.get("amount")), expected_close=d.get("expected_close") or None,
                                     products=d.get("products") or [], commercial_model=d.get("commercial_model") or "click_operated",
                                     source=str(d.get("source") or "")[:20], competitor=str(d.get("competitor") or "")[:120],
                                     next_action=str(d.get("next_action") or "")[:200], owner_id=d.get("owner_id") or request.user.pk,
                                     org_unit=(account.org_unit if account and account.org_unit else _home_unit(ctx)),
                                     territory=account.territory if account else None, stage_changed_at=timezone.now())
    StageChange.objects.create(opportunity=opp, to_stage=st.key, amount=opp.amount, actor=request.user)
    record(request, "sales.opportunity.created", category="data", module="sales", resource=opp, new={"number": opp.number, "amount": opp.amount})
    emit("OpportunityCreated", opportunity=str(opp.pk))
    return opp


def move_stage(request, ctx, opp: Opportunity, stage_key: str, *, note="", lost_reason="", amount=None) -> Opportunity:
    ctx.require("sales.opportunity.edit")
    if opp.status != "open":
        raise DomainError("This opportunity is closed.", code="invalid_state", status_code=409)
    st = PipelineStage.objects.filter(organization=opp.organization, key=stage_key, is_active=True).first()
    if st is None:
        raise DomainError("Unknown stage.", code="validation_error")
    if st.is_lost and not lost_reason.strip():
        raise DomainError("Say why the opportunity was lost.", code="validation_error", details={"lostReason": ["Required."]})
    if amount not in (None, ""):
        opp.amount = dec(amount)
    old = opp.stage.key
    opp.stage, opp.probability, opp.stage_changed_at = st, st.probability, timezone.now()
    if st.is_won or st.is_lost:
        opp.status, opp.closed_at = ("won" if st.is_won else "lost"), timezone.now()
        opp.lost_reason = lost_reason[:300]
    opp.save()
    StageChange.objects.create(opportunity=opp, from_stage=old, to_stage=st.key, amount=opp.amount, actor=request.user, note=(note or lost_reason)[:300])
    record(request, "sales.opportunity.stage", category="data", module="sales", resource=opp, old={"stage": old}, new={"stage": st.key, "amount": opp.amount})
    if st.is_won:
        emit("OpportunityWon", opportunity=str(opp.pk))
    return opp


def add_activity(request, ctx, d: dict, **links) -> Activity:
    ctx.require("sales.lead.create")
    if d.get("kind") not in dict(Activity.KINDS):
        raise DomainError("Choose the kind of activity.", code="validation_error", details={"kind": ["Required."]})
    if not str(d.get("subject") or "").strip():
        raise DomainError("Add a subject.", code="validation_error", details={"subject": ["Required."]})
    a = Activity.objects.create(organization=ctx.organization, kind=d["kind"], subject=str(d["subject"])[:200], notes=str(d.get("notes") or "")[:5000],
                                due_at=d.get("due_at") or None, done_at=timezone.now() if d.get("done") else None, outcome=str(d.get("outcome") or "")[:300],
                                next_action=str(d.get("next_action") or "")[:200], owner=request.user, org_unit=_home_unit(ctx), **links)
    target = links.get("lead") or links.get("opportunity")
    if target is not None and d.get("next_action"):
        target.next_action = str(d["next_action"])[:200]
        target.save(update_fields=["next_action", "updated_at"])
    if links.get("lead") is not None and links["lead"].status == "new" and a.done_at:
        links["lead"].status = "contacted"
        links["lead"].save(update_fields=["status", "updated_at"])
    return a


# ---------------------------------------------------------------------------------------------------------------------
# Pricing engine
# ---------------------------------------------------------------------------------------------------------------------
def price_for(org, *, sku: str, list_price: Decimal, quantity: Decimal, account: Account | None = None, channel: str = "", city: str = "",
              on: Date | None = None) -> tuple[Decimal, str, str]:
    """Best applicable ACTIVE rule (lowest priority number, then lowest price). Returns (unit price, rule code, why)."""
    on = on or timezone.localdate()
    qs = PriceRule.objects.filter(organization=org, status="active", effective_from__lte=on).filter(Q(effective_to__isnull=True) | Q(effective_to__gte=on))
    qs = qs.filter(Q(sku="") | Q(sku__iexact=sku)).filter(min_quantity__lte=quantity)
    qs = qs.filter(Q(account__isnull=True) | Q(account=account)) if account else qs.filter(account__isnull=True)
    qs = qs.filter(Q(channel="") | Q(channel=channel)).filter(Q(city="") | Q(city__iexact=city))
    best = None
    for r in qs.order_by("priority", "-min_quantity"):
        if r.method == "fixed":
            p = r.value
        elif r.method == "pct_off":
            p = list_price * (HUNDRED - r.value) / HUNDRED
        else:
            p = list_price - r.value
        p = max(q2(p), ZERO)
        if best is None or r.priority < best[0].priority or (r.priority == best[0].priority and p < best[1]):
            best = (r, p)
    if best is None:
        return q2(list_price), "", "List price"
    r, p = best
    return p, r.code, f"{r.name} ({r.get_kind_display().lower()})"


def submit_price_rule(request, ctx, d: dict) -> PriceRule:
    ctx.require("sales.pricing.configure")
    if d.get("kind") not in dict(PriceRule.KINDS) or d.get("method") not in ("fixed", "pct_off", "amount_off"):
        raise DomainError("Choose the rule kind and method.", code="validation_error")
    value = dec(d.get("value"), "value")
    if d["method"] == "pct_off" and value > 100:
        raise DomainError("A percentage can't exceed 100.", code="validation_error", details={"value": ["≤ 100"]})
    account = get(Account.objects.filter(organization=ctx.organization), d["account_id"]) if d.get("account_id") else None
    with transaction.atomic():
        r = PriceRule.objects.create(organization=ctx.organization, code=str(d.get("code") or num(ctx.organization, "price_rule"))[:20], name=str(d.get("name") or "Price rule")[:150],
                                     kind=d["kind"], sku=str(d.get("sku") or "")[:40], category=str(d.get("category") or "")[:80], account=account,
                                     channel=d.get("channel") or "", city=str(d.get("city") or "")[:80], min_quantity=dec(d.get("min_quantity"), "minQuantity"),
                                     method=d["method"], value=value, priority=int(d.get("priority") or 100),
                                     effective_from=d.get("effective_from") or timezone.localdate(), effective_to=d.get("effective_to") or None,
                                     created_by=request.user, status="pending_approval")
        r.approval = engine.submit(request, "sales.pricing", title=f"Price rule {r.code}: {r.name}", description=f"{r.get_kind_display()} · {r.method} {r.value}",
                                   org_unit=_home_unit(ctx), resource_type="sales.price_rule", resource_id=str(r.pk))
        r.save(update_fields=["approval", "updated_at"])
    record(request, "sales.price_rule.submitted", category="data", module="sales", resource=r, new={"code": r.code, "method": r.method, "value": r.value})
    return r


@on_decision("sales.pricing")
def _price_decided(req, outcome):
    r = PriceRule.objects.filter(pk=req.resource_id).first()
    if r and r.status == "pending_approval":
        r.status = "active" if outcome == "approved" else "declined"
        r.save(update_fields=["status", "updated_at"])


# ---------------------------------------------------------------------------------------------------------------------
# Quotes
# ---------------------------------------------------------------------------------------------------------------------
def _tax_rule(org, rid):
    from apps.finance.models import TaxRule

    return TaxRule.objects.filter(organization=org, pk=rid, is_active=True).first() if rid else None


def _build_lines(org, d: dict, account) -> list[dict]:
    lines = d.get("lines") or []
    if not lines:
        raise DomainError("Add at least one line.", code="validation_error", details={"lines": ["Required."]})
    out = []
    for i, ln in enumerate(lines):
        qty = dec(ln.get("quantity") or 1, f"lines.{i}.quantity")
        if qty <= 0:
            raise DomainError("Quantity must be more than zero.", code="validation_error", details={f"lines.{i}.quantity": ["> 0"]})
        lp = dec(ln.get("list_price") if ln.get("list_price") not in (None, "") else ln.get("unit_price"), f"lines.{i}.listPrice")
        unit, rule, why = price_for(org, sku=str(ln.get("sku") or ""), list_price=lp, quantity=qty, account=account,
                                    channel=d.get("channel") or "enterprise", city=d.get("city") or "")
        if ln.get("unit_price") not in (None, "") and ln.get("list_price") not in (None, ""):
            unit = min(unit, q2(dec(ln["unit_price"])))  # a manual lower price counts as a discount against list (approval rules apply)
        disc = dec(ln.get("discount_pct"), f"lines.{i}.discountPct")
        if disc > 100:
            raise DomainError("A discount can't exceed 100%.", code="validation_error")
        net = q2(qty * unit * (HUNDRED - disc) / HUNDRED)
        rule_obj = _tax_rule(org, ln.get("tax_rule_id"))
        rate = rule_obj.rate if rule_obj else ZERO
        out.append({"sku": str(ln.get("sku") or "")[:40], "description": str(ln.get("description") or ln.get("sku") or "Item")[:300], "quantity": qty,
                    "list_price": lp, "unit_price": unit, "price_rule": rule, "why": why, "discount_pct": disc, "tax_rule": rule_obj, "tax_rate": rate,
                    "tax_amount": q2(net * rate / HUNDRED), "line_total": net})
    return out


def _totals(lines, fees=ZERO, delivery=ZERO):
    list_total = sum((q2(x["quantity"] * x["list_price"]) for x in lines), ZERO)
    sub = sum((x["line_total"] for x in lines), ZERO)
    tax = sum((x["tax_amount"] for x in lines), ZERO)
    disc = max(list_total - sub, ZERO)
    pct = q2(disc * HUNDRED / list_total) if list_total else ZERO
    return {"list_total": list_total, "subtotal": sub, "tax_total": tax, "discount_total": disc, "max_discount_pct": pct,
            "total": sub + tax + fees + delivery}


def create_quote(request, ctx, d: dict) -> Quote:
    ctx.require("sales.quote.create")
    opp = get(scoped(ctx, Opportunity.objects.filter(organization=ctx.organization), "sales.opportunity.view"), d["opportunity_id"]) if d.get("opportunity_id") else None
    account = get(Account.objects.filter(organization=ctx.organization), d["account_id"]) if d.get("account_id") else (opp.account if opp else None)
    name = account.external.legal_name if account else str(d.get("customer_name") or "").strip()
    if not name:
        raise DomainError("Who is the quote for?", code="validation_error", details={"customerName": ["Required."]})
    model = d.get("commercial_model") or (opp.commercial_model if opp else "click_operated")
    seller = d.get("seller_kind") or ("click" if click_is_principal(model) else "partner")
    if seller == "partner" and not d.get("seller_partner_id"):
        raise DomainError("Name the partner who sells (Click is not automatically the seller).", code="validation_error", details={"sellerPartnerId": ["Required."]})
    if seller == "click" and not click_is_principal(model):
        raise DomainError("Under this commercial model Click is not the seller of record.", code="commercial_model_mismatch", status_code=409)
    lines = _build_lines(ctx.organization, d, account)
    fees, delivery = dec(d.get("fees"), "fees"), dec(d.get("delivery_charge"), "deliveryCharge")
    t = _totals(lines, fees, delivery)
    st = settings_for(ctx.organization)
    with transaction.atomic():
        qt = Quote.objects.create(organization=ctx.organization, number=num(ctx.organization, "quote"), opportunity=opp, account=account, customer_name=name[:200],
                                  valid_until=d.get("valid_until") or (timezone.localdate() + timedelta(days=int(st["quote_validity_days"]))),
                                  commercial_model=model, seller_kind=seller, seller_partner_id=d.get("seller_partner_id") or None,
                                  fulfilment_by=d.get("fulfilment_by") or seller, payment_terms_days=int(d.get("payment_terms_days") or (account.payment_terms_days if account else 30)),
                                  delivery_terms=str(d.get("delivery_terms") or "")[:200], terms=str(d.get("terms") or "")[:5000], fees=fees, delivery_charge=delivery,
                                  discount_funding=d.get("discount_funding") or ("click" if seller == "click" else "partner"),
                                  owner=request.user, org_unit=(opp.org_unit if opp else None) or _home_unit(ctx), **t)
        for x in lines:
            QuoteLine.objects.create(quote=qt, **{k: v for k, v in x.items() if k != "why"})
    record(request, "sales.quote.created", category="data", module="sales", resource=qt, new={"number": qt.number, "total": qt.total, "discount_pct": qt.max_discount_pct})
    emit("QuoteCreated", quote=str(qt.pk))
    return qt


def submit_quote(request, ctx, qt: Quote) -> Quote:
    ctx.require("sales.quote.create")
    if qt.status not in ("draft", "declined"):
        raise DomainError("Only a draft quote can be submitted.", code="invalid_state", status_code=409)
    if qt.valid_until < timezone.localdate():
        raise DomainError("The quote has expired; change its validity first.", code="expired", status_code=409)
    auto = Decimal(str(settings_for(qt.organization)["quote_discount_auto_pct"]))
    if qt.max_discount_pct <= auto:
        qt.status = "approved"
        qt.save(update_fields=["status", "updated_at"])
        record(request, "sales.quote.approved", category="data", module="sales", resource=qt, new={"auto": True, "discount_pct": qt.max_discount_pct})
        emit("QuoteApproved", quote=str(qt.pk))
        return qt
    qt.approval = engine.submit(request, "sales.quote", title=f"Quote {qt.number}: {qt.customer_name}", amount=qt.discount_total,
                                description=f"Discount {qt.max_discount_pct}% (₹{qt.discount_total}) · funded by {qt.get_discount_funding_display()} · total ₹{qt.total}",
                                org_unit=qt.org_unit, resource_type="sales.quote", resource_id=str(qt.pk))
    qt.status = "pending_approval"
    qt.save(update_fields=["approval", "status", "updated_at"])
    if qt.max_discount_pct >= 30:
        flag(qt.organization, "quote_discount", "sales.quote", qt.pk, qt.number, f"Quote discount {qt.max_discount_pct}% is unusually high.",
             {"discount_pct": str(qt.max_discount_pct), "owner": str(qt.owner)}, severity="medium")
    return qt


@on_decision("sales.quote")
def _quote_decided(req, outcome):
    qt = Quote.objects.filter(pk=req.resource_id).first()
    if qt and qt.status == "pending_approval":
        qt.status = "approved" if outcome == "approved" else "declined"
        qt.save(update_fields=["status", "updated_at"])
        if qt.owner:
            notify(qt.owner, "sales.quote", f"Quote {qt.number} {qt.get_status_display().lower()}", link=f"/sales/quotes?open={qt.pk}", module="sales")
        if outcome == "approved":
            emit("QuoteApproved", quote=str(qt.pk))


def quote_customer_step(request, ctx, qt: Quote, action: str, note: str = "") -> Quote:
    ctx.require("sales.quote.edit")
    allowed = {"send": ("approved",), "accept": ("sent",), "reject": ("sent",), "cancel": ("draft", "approved", "sent", "declined")}
    if qt.status not in allowed.get(action, ()):
        raise DomainError(f"Can't {action} a quote that is {qt.get_status_display().lower()}.", code="invalid_state", status_code=409)
    if action in ("send", "accept") and qt.valid_until < timezone.localdate():
        qt.status = "expired"
        qt.save(update_fields=["status", "updated_at"])
        raise DomainError("The quote has expired.", code="expired", status_code=409)
    qt.status = {"send": "sent", "accept": "accepted", "reject": "rejected", "cancel": "cancelled"}[action]
    if action == "send":
        qt.sent_at = timezone.now()
    else:
        qt.decided_at = timezone.now()
    qt.customer_note = note[:300] or qt.customer_note
    qt.save()
    record(request, f"sales.quote.{action}", category="data", module="sales", resource=qt, new={"status": qt.status})
    if action == "accept":
        emit("QuoteAccepted", quote=str(qt.pk))
    return qt


def revise_quote(request, ctx, qt: Quote) -> Quote:
    """A new version (same number) — the old one is kept, unchanged."""
    ctx.require("sales.quote.create")
    if qt.status in ("converted",):
        raise DomainError("A converted quote can't be revised.", code="invalid_state", status_code=409)
    with transaction.atomic():
        lines = list(qt.lines.all())
        old_pk = qt.pk
        Quote.objects.filter(pk=old_pk).exclude(status__in=["rejected", "expired", "declined"]).update(status="cancelled")
        qt.pk, qt.id, qt.version, qt.status, qt.approval, qt.sent_at, qt.decided_at = None, None, qt.version + 1, "draft", None, None, None
        qt._state.adding = True
        qt.save()
        for ln in lines:
            ln.pk = ln.id = None
            ln._state.adding = True
            ln.quote = qt
            ln.save()
    record(request, "sales.quote.revised", category="data", module="sales", resource=qt, new={"version": qt.version})
    return qt


# ---------------------------------------------------------------------------------------------------------------------
# Sales orders
# ---------------------------------------------------------------------------------------------------------------------
def receivables(account: Account) -> Decimal:
    from apps.finance.models import Invoice

    invs = Invoice.objects.filter(organization=account.organization, kind="customer_invoice", party_id=str(account.pk)).exclude(status__in=["void", "draft", "rejected", "paid"])
    return sum((i.outstanding for i in invs), ZERO)


def credit_check(account: Account, amount: Decimal) -> dict:
    out = receivables(account)
    ok = account.status == "active" and (account.credit_limit <= 0 or out + amount <= account.credit_limit) and (
        account.purchase_limit is None or amount <= account.purchase_limit)
    reasons = []
    if account.status != "active":
        reasons.append(f"Account is {account.get_status_display().lower()}.")
    if account.credit_limit > 0 and out + amount > account.credit_limit:
        reasons.append(f"Outstanding ₹{out} + this order ₹{amount} exceeds the credit limit ₹{account.credit_limit}.")
    if account.purchase_limit is not None and amount > account.purchase_limit:
        reasons.append(f"Order exceeds the per-order purchase limit ₹{account.purchase_limit}.")
    return {"ok": ok, "outstanding": str(out), "credit_limit": str(account.credit_limit), "reasons": reasons, "at": timezone.now().isoformat()}


def _event(o: SalesOrder, frm, to, user, note=""):
    OrderEvent.objects.create(order=o, from_status=frm, to_status=to, actor=user, note=note[:300])


def create_order(request, ctx, d: dict, quote: Quote | None = None) -> SalesOrder:
    ctx.require("sales.order.create")
    if quote is not None:
        if quote.status != "accepted":
            raise DomainError("Only an accepted quote becomes an order.", code="invalid_state", status_code=409)
        if quote.account is None:
            raise DomainError("Link the quote to a business account first.", code="validation_error")
        account = quote.account
        src = [{"sku": ln.sku, "description": ln.description, "quantity": ln.quantity, "unit_price": ln.unit_price, "discount_pct": ln.discount_pct,
                "tax_rule": ln.tax_rule, "tax_amount": ln.tax_amount, "line_total": ln.line_total} for ln in quote.lines.all()]
        model, seller, partner, fulfil = quote.commercial_model, quote.seller_kind, quote.seller_partner_id, quote.fulfilment_by
        fees, funding = quote.fees + quote.delivery_charge, quote.discount_funding
        disc = quote.discount_total
    else:
        account = get(Account.objects.filter(organization=ctx.organization), d.get("account_id"))
        model = d.get("commercial_model") or "click_owned_inventory"
        seller = d.get("seller_kind") or ("click" if click_is_principal(model) else "partner")
        partner, fulfil = d.get("seller_partner_id") or None, d.get("fulfilment_by") or seller
        if seller == "partner" and not partner:
            raise DomainError("Name the partner who sells.", code="validation_error", details={"sellerPartnerId": ["Required."]})
        built = _build_lines(ctx.organization, d, account)
        src = [{k: v for k, v in x.items() if k in ("sku", "description", "quantity", "unit_price", "discount_pct", "tax_rule", "tax_amount", "line_total")} for x in built]
        fees, funding = dec(d.get("fees"), "fees"), d.get("discount_funding") or ("click" if seller == "click" else "partner")
        disc = _totals(built)["discount_total"]
    sub = sum((x["line_total"] for x in src), ZERO)
    tax = sum((x["tax_amount"] for x in src), ZERO)
    inv_owner = d.get("inventory_owner") or ("click" if model == "click_owned_inventory" else seller)
    if inv_owner == "click" and model != "click_owned_inventory" and seller != "click":
        raise DomainError("Stock is only Click's under the Click-owned inventory model.", code="commercial_model_mismatch", status_code=409)
    from apps.inventory.models import Warehouse

    wh = get(Warehouse.objects.filter(organization=ctx.organization), d["warehouse_id"]) if d.get("warehouse_id") else None
    with transaction.atomic():
        o = SalesOrder.objects.create(organization=ctx.organization, number=num(ctx.organization, "sales_order"), quote=quote, account=account,
                                      channel=d.get("channel") or "enterprise", commercial_model=model, seller_kind=seller, seller_partner_id=partner,
                                      fulfilment_by=fulfil, inventory_owner=inv_owner, warehouse=wh, currency=quote.currency if quote else "INR",
                                      subtotal=sub, discount_total=disc, discount_funding=funding, tax_total=tax, fees=fees, total=sub + tax + fees,
                                      payment_terms_days=quote.payment_terms_days if quote else account.payment_terms_days,
                                      shipping_address=str(d.get("shipping_address") or account.billing_address)[:300], owner=request.user,
                                      org_unit=account.org_unit or _home_unit(ctx), territory=account.territory)
        for x in src:
            SalesOrderLine.objects.create(order=o, **x)
        _event(o, "", "created", request.user)
        if quote is not None:
            quote.status = "converted"
            quote.save(update_fields=["status", "updated_at"])
    record(request, "sales.order.created", category="data", module="sales", resource=o, new={"number": o.number, "total": o.total, "model": model, "seller": seller})
    emit("OrderCreated", sales_order=str(o.pk))
    return o


def confirm_order(request, ctx, o: SalesOrder) -> SalesOrder:
    """Credit check → demand to Inventory when Click holds the stock; otherwise the seller / partner fulfils (recorded)."""
    ctx.require("sales.order.edit")
    if o.status not in ("created", "on_hold"):
        raise DomainError("Only a new or held order can be confirmed.", code="invalid_state", status_code=409)
    chk = credit_check(o.account, o.total)
    o.credit_check = chk
    if not chk["ok"]:
        frm, o.status = o.status, "on_hold"
        o.save(update_fields=["credit_check", "status", "updated_at"])
        if frm != "on_hold":
            _event(o, frm, "on_hold", request.user, "; ".join(chk["reasons"]))
        raise DomainError("Credit check failed: " + " ".join(chk["reasons"]), code="credit_check_failed", status_code=409, details=chk)
    with transaction.atomic():
        frm = o.status
        o.status = "confirmed"
        if o.fulfilment_by == "click" and o.inventory_owner == "click":
            if o.warehouse is None:
                raise DomainError("Choose the warehouse that fulfils this order.", code="validation_error", details={"warehouseId": ["Required."]})
            from apps.inventory import operations, stock
            from apps.inventory.models import InventoryItem

            lines = []
            for ln in o.lines.all():
                item = InventoryItem.objects.filter(organization=o.organization, sku__iexact=ln.sku).first() if ln.sku else None
                if item is None:
                    raise DomainError(f"“{ln.description}” has no inventory item (SKU {ln.sku or '—'}).", code="unknown_sku", status_code=409)
                lines.append((item, ln.quantity))
            o.fulfillment = operations.create_fulfillment(o.organization, warehouse=o.warehouse, owner=stock.click_owner(o.organization), lines=lines,
                                                          reference=("sales.order", str(o.pk), o.number), destination=o.shipping_address, user=request.user)
            o.status = "processing"
        o.save()
        _event(o, frm, o.status, request.user, f"Fulfillment {o.fulfillment.number}" if o.fulfillment else f"Fulfilled by {o.get_fulfilment_by_display()}")
    record(request, "sales.order.confirmed", category="data", module="sales", resource=o, new={"status": o.status, "credit": chk})
    emit("OrderConfirmed", sales_order=str(o.pk))
    return o


def advance_order(request, ctx, o: SalesOrder, to: str, note="") -> SalesOrder:
    ctx.require("sales.order.edit")
    if to not in SalesOrder.FLOW.get(o.status, set()) or to in ("confirmed", "cancelled"):
        raise DomainError(f"Can't move an order from {o.status} to {to}.", code="invalid_transition", status_code=409)
    if to in ("ready", "dispatched", "delivered") and o.fulfillment_id and o.fulfillment.status != "dispatched" and to != "ready":
        raise DomainError(f"Inventory hasn't dispatched {o.fulfillment.number} yet.", code="not_dispatched", status_code=409)
    frm, o.status = o.status, to
    o.save(update_fields=["status", "updated_at"])
    _event(o, frm, to, request.user, note)
    record(request, "sales.order.status", category="data", module="sales", resource=o, old={"status": frm}, new={"status": to})
    return o


def invoice_order(request, ctx, o: SalesOrder) -> SalesOrder:
    """Finance raises the customer invoice. When a partner is the seller of record, the partner invoices the customer and
    Click's commission reaches Finance through the partner agreement — Click does not invoice the full value."""
    ctx.require("sales.order.edit")
    if o.invoice_id:
        raise DomainError("Already invoiced.", code="invalid_state", status_code=409)
    if o.status in ("created", "on_hold", "cancelled"):
        raise DomainError("Confirm the order first.", code="invalid_state", status_code=409)
    if o.seller_kind != "click":
        raise DomainError("The partner is the seller of record and invoices the customer; Click's commission is settled by Finance.",
                          code="not_seller_of_record", status_code=409)
    from apps.finance import services as fin

    lines = [{"description": f"{ln.description}" + (f" · {ln.sku}" if ln.sku else ""), "quantity": str(ln.quantity),
              "unit_price": str(q2(ln.unit_price * (HUNDRED - ln.discount_pct) / HUNDRED)), "account_key": "principal_revenue",
              "tax_rule_id": ln.tax_rule_id, "source_line_id": str(ln.pk)} for ln in o.lines.all()]
    if o.fees:
        lines.append({"description": "Fees & delivery", "quantity": "1", "unit_price": str(o.fees), "account_key": "principal_revenue"})
    inv = fin.create_invoice(request, None, {"organization": o.organization, "party_type": "customer", "party_id": str(o.account_id),
                                             "party_name": o.account.external.legal_name, "terms_days": o.payment_terms_days, "lines": lines,
                                             "revenue_type": "principal", "terms": f"Sales order {o.number}"},
                             kind="customer_invoice", created_by=request.user, source={"module": "sales", "type": "sales.order", "id": o.pk, "label": o.number})
    o.invoice = inv
    o.save(update_fields=["invoice", "updated_at"])
    _event(o, o.status, o.status, request.user, f"Finance invoice draft created ({inv.pk.hex[:8]})")
    return o


def cancel_order(request, ctx, o: SalesOrder, reason: str) -> SalesOrder:
    ctx.require("sales.order.cancel")
    if not reason.strip():
        raise DomainError("Say why the order is cancelled.", code="validation_error", details={"reason": ["Required."]})
    if "cancelled" not in SalesOrder.FLOW.get(o.status, set()):
        raise DomainError("This order can't be cancelled at this stage — raise a return instead.", code="invalid_state", status_code=409)
    if o.invoice_id and o.invoice.status not in ("draft", "void"):
        raise DomainError("The invoice is issued; Finance raises a credit note through a refund request.", code="invoiced", status_code=409)
    with transaction.atomic():
        if o.fulfillment_id:
            fo = o.fulfillment
            if fo.status not in ("open", "reserved", "backordered", "cancelled"):
                raise DomainError(f"The warehouse has started {fo.number}; ask Inventory to cancel it first.", code="fulfillment_started", status_code=409)
            if fo.status != "cancelled":
                from apps.inventory import stock

                stock.release("inventory.fulfillment", str(fo.pk))
                fo.status = "cancelled"
                fo.save(update_fields=["status", "updated_at"])
        frm, o.status, o.cancel_reason = o.status, "cancelled", reason[:300]
        o.save(update_fields=["status", "cancel_reason", "updated_at"])
        _event(o, frm, "cancelled", request.user, reason)
    record(request, "sales.order.cancelled", category="data", module="sales", resource=o, new={"reason": reason[:200]})
    emit("OrderCancelled", sales_order=str(o.pk))
    return o


# ---------------------------------------------------------------------------------------------------------------------
# Promotions
# ---------------------------------------------------------------------------------------------------------------------
def submit_promotion(request, ctx, d: dict) -> Promotion:
    ctx.require("sales.promotion.configure")
    if d.get("kind") not in dict(Promotion.KINDS) or d.get("method") not in ("pct", "amount"):
        raise DomainError("Choose the promotion kind and discount method.", code="validation_error")
    if d.get("funding") not in ("click", "partner", "shared", "sponsor", "supplier"):
        raise DomainError("Say who funds the discount — it isn't automatically a Click expense.", code="validation_error", details={"funding": ["Required."]})
    value = dec(d.get("value"), "value")
    if d["method"] == "pct" and value > 100:
        raise DomainError("A percentage can't exceed 100.", code="validation_error")
    share = dec(d.get("click_share_pct"), "clickSharePct")
    if d["funding"] == "shared" and not (0 < share < 100):
        raise DomainError("For shared funding, enter Click's share (between 0 and 100%).", code="validation_error", details={"clickSharePct": ["Required."]})
    if d["funding"] == "partner" and not d.get("partner_id"):
        raise DomainError("Which partner funds it?", code="validation_error", details={"partnerId": ["Required."]})
    starts, ends = d.get("starts_at"), d.get("ends_at")
    if not starts or not ends or str(ends) <= str(starts):
        raise DomainError("Set a start and an end after it.", code="validation_error", details={"endsAt": ["After the start."]})
    budget = dec(d.get("budget"), "budget")
    with transaction.atomic():
        p = Promotion.objects.create(organization=ctx.organization, number=num(ctx.organization, "promotion"), name=str(d.get("name") or "Promotion")[:150],
                                     kind=d["kind"], code=str(d.get("code") or "").upper()[:30], method=d["method"], value=value,
                                     max_discount=dec(d["max_discount"]) if d.get("max_discount") not in (None, "") else None, min_order=dec(d.get("min_order")),
                                     funding=d["funding"], click_share_pct=share if d["funding"] == "shared" else (HUNDRED if d["funding"] == "click" else ZERO),
                                     sponsor_name=str(d.get("sponsor_name") or "")[:150], partner_id=d.get("partner_id") or None, eligibility=d.get("eligibility") or {},
                                     usage_limit=d.get("usage_limit") or None, per_customer_limit=int(d.get("per_customer_limit") or 1), budget=budget,
                                     stackable=bool(d.get("stackable")), starts_at=starts, ends_at=ends, terms=str(d.get("terms") or "")[:5000],
                                     created_by=request.user, status="pending_approval")
        click_cost = q2(budget * p.click_share_pct / HUNDRED)
        p.approval = engine.submit(request, "sales.promotion", title=f"Promotion {p.number}: {p.name}", amount=click_cost,
                                   description=f"{p.get_kind_display()} · {p.value}{'%' if p.method == 'pct' else ' ₹'} · funded by {p.get_funding_display()} · "
                                               f"budget ₹{budget} (Click's share ₹{click_cost})",
                                   org_unit=_home_unit(ctx), resource_type="sales.promotion", resource_id=str(p.pk))
        p.save(update_fields=["approval", "updated_at"])
    record(request, "sales.promotion.submitted", category="data", module="sales", resource=p, new={"number": p.number, "funding": p.funding, "budget": budget})
    return p


@on_decision("sales.promotion")
def _promo_decided(req, outcome):
    p = Promotion.objects.filter(pk=req.resource_id).first()
    if p and p.status == "pending_approval":
        p.status = ("active" if p.starts_at <= timezone.now() < p.ends_at else "scheduled") if outcome == "approved" else "declined"
        p.save(update_fields=["status", "updated_at"])


def discount_split(amount: Decimal, funding: str, click_share_pct: Decimal) -> dict:
    """Who bears a discount: e.g. ₹100 shared 40% → Click ₹40, partner ₹60."""
    pct = {"click": HUNDRED, "shared": click_share_pct}.get(funding, ZERO)
    click = q2(amount * pct / HUNDRED)
    return {"click": click, "other": amount - click, "other_party": {"partner": "partner", "shared": "partner", "sponsor": "sponsor", "supplier": "supplier"}.get(funding, "")}


# ---------------------------------------------------------------------------------------------------------------------
# Subscriptions
# ---------------------------------------------------------------------------------------------------------------------
INTERVAL_DAYS = {"monthly": 30, "quarterly": 91, "annual": 365}


def create_subscription(request, ctx, d: dict) -> Subscription:
    ctx.require("sales.subscription.manage")
    plan = get(SubscriptionPlan.objects.filter(organization=ctx.organization, is_active=True), d.get("plan_id"))
    account = get(Account.objects.filter(organization=ctx.organization), d["account_id"]) if d.get("account_id") else None
    customer = None
    if d.get("customer_code"):
        from apps.customers.models import CustomerProfile

        customer = CustomerProfile.objects.filter(customer_code=d["customer_code"]).select_related("user").first()
        if customer is None:
            raise DomainError("No customer with that code.", code="validation_error", details={"customerCode": ["Not found."]})
    if not (account or customer):
        raise DomainError("Choose the customer or business account.", code="validation_error")
    start = Date.fromisoformat(str(d.get("started_on") or timezone.localdate().isoformat()))
    trial = plan.trial_days and not d.get("skip_trial")
    s = Subscription.objects.create(organization=ctx.organization, number=num(ctx.organization, "subscription"), plan=plan, customer=customer, account=account,
                                    subscriber_name=(account.external.legal_name if account else (customer.user.full_name or customer.customer_code))[:200],
                                    price=plan.price, discount=dec(d.get("discount")), status="trial" if trial else "active",
                                    payment_status="na" if trial else "due", started_on=start,
                                    renews_on=start + timedelta(days=plan.trial_days if trial else INTERVAL_DAYS[plan.interval]),
                                    auto_renew=d.get("auto_renew", True) is not False, owner=request.user,
                                    history=[{"at": timezone.now().isoformat(), "event": "created", "by": str(request.user)}])
    record(request, "sales.subscription.created", category="data", module="sales", resource=s, new={"number": s.number, "plan": plan.code})
    emit("SubscriptionCreated", subscription=str(s.pk))
    return s


def subscription_step(request, ctx, s: Subscription, action: str, note="") -> Subscription:
    ctx.require("sales.subscription.manage")
    to = {"pause": "paused", "resume": "active", "cancel": "cancelled", "renew": "active", "mark_past_due": "past_due"}.get(action)
    if to is None or (to not in Subscription.FLOW.get(s.status, set()) and not (action == "renew" and s.status == "active")):
        raise DomainError(f"Can't {action.replace('_', ' ')} a {s.status} subscription.", code="invalid_transition", status_code=409)
    if action == "cancel" and not note.strip():
        raise DomainError("Say why it is cancelled.", code="validation_error", details={"note": ["Required."]})
    if action == "renew":
        s.renews_on = (s.renews_on or timezone.localdate()) + timedelta(days=INTERVAL_DAYS[s.plan.interval])
        s.payment_status = "due"
    if action == "cancel":
        s.cancel_reason, s.auto_renew = note[:300], False
    s.status = to
    s.history = [*s.history, {"at": timezone.now().isoformat(), "event": action, "by": str(request.user), "note": note[:200]}]
    s.save()
    record(request, f"sales.subscription.{action}", category="data", module="sales", resource=s, new={"status": s.status})
    emit({"renew": "SubscriptionRenewed", "cancel": "SubscriptionCancelled"}.get(action, "SubscriptionChanged"), subscription=str(s.pk))
    return s


# ---------------------------------------------------------------------------------------------------------------------
# After-sales (cancellations / returns / refunds) — requested here, executed by Finance
# ---------------------------------------------------------------------------------------------------------------------
def responsibility_for_order(order) -> tuple[str, Decimal]:
    """The partner agreement in force decides who bears a refund by default (Finance's record, not a guess)."""
    from apps.finance.models import TransactionBreakdown

    b = TransactionBreakdown.objects.filter(order=order, kind="sale").first()
    snap = (b.agreement_snapshot or {}) if b else {}
    if b and click_is_principal(b.commercial_model):
        return "click", HUNDRED
    resp = snap.get("refund_responsibility") or "partner"
    return resp, Decimal(str(snap.get("refund_click_share_pct") or 0)) if resp == "shared" else (HUNDRED if resp == "click" else ZERO)


def request_after_sales(request, ctx, d: dict) -> AfterSalesRequest:
    ctx.require("sales.aftersales.request")
    kind = d.get("kind")
    if kind not in AfterSalesRequest.Kind.values:
        raise DomainError("Choose the request type.", code="validation_error")
    reason = str(d.get("reason") or "").strip()
    if not reason:
        raise DomainError("Give the reason.", code="validation_error", details={"reason": ["Required."]})
    order = so = None
    if d.get("order_number"):
        from apps.orders.models import Order

        order = Order.objects.filter(number=str(d["order_number"]).strip()).first()
        if order is None:
            raise DomainError("No order with that number.", code="validation_error", details={"orderNumber": ["Not found."]})
        cap = order.total
    elif d.get("sales_order_id"):
        so = get(SalesOrder.objects.filter(organization=ctx.organization), d["sales_order_id"])
        cap = so.total
    else:
        raise DomainError("Which order is this for?", code="validation_error")
    amount = dec(d.get("amount"), "amount")
    if amount > cap:
        raise DomainError(f"More than the order total (₹{cap}).", code="validation_error", details={"amount": [f"≤ {cap}"]})
    already = AfterSalesRequest.objects.filter(organization=ctx.organization, order=order, sales_order=so).exclude(status="rejected").aggregate(s=Sum("amount"))["s"] or ZERO
    if already + amount > cap:
        raise DomainError(f"Requests for this order would exceed its total (₹{already} already requested).", code="over_refund", status_code=409)
    if d.get("responsibility"):
        resp, share = d["responsibility"], dec(d.get("click_share_pct"), "clickSharePct")
    elif order is not None:
        resp, share = responsibility_for_order(order)
    else:
        resp, share = ("click", HUNDRED) if so.seller_kind == "click" else ("partner", ZERO)
    with transaction.atomic():
        r = AfterSalesRequest.objects.create(organization=ctx.organization, number=num(ctx.organization, "after_sales"), kind=kind, order=order, sales_order=so,
                                             amount=amount, reason=reason[:300], responsibility=resp, click_share_pct=share, requested_by=request.user,
                                             support_ticket=str(d.get("support_ticket") or "")[:40], status="pending_approval")
        r.approval = engine.submit(request, "sales.refund", title=f"{r.get_kind_display()} {r.number}: ₹{amount}", amount=amount,
                                   description=f"{order.number if order else so.number} · {reason[:120]} · cost borne by {r.get_responsibility_display()}"
                                               + (f" (Click {share}%)" if resp == "shared" else ""),
                                   org_unit=_home_unit(ctx), resource_type="sales.after_sales", resource_id=str(r.pk))
        r.save(update_fields=["approval", "updated_at"])
    record(request, "sales.after_sales.requested", category="financial", module="sales", resource=r,
           new={"number": r.number, "amount": amount, "responsibility": resp})
    emit("RefundRequested" if kind != "cancellation" else "CancellationRequested", request=str(r.pk))
    _refund_pattern(r)
    return r


@on_decision("sales.refund")
def _refund_decided(req, outcome):
    r = AfterSalesRequest.objects.filter(pk=req.resource_id).first()
    if r is None or r.status != "pending_approval":
        return
    r.status = "approved" if outcome == "approved" else "rejected"
    r.save(update_fields=["status", "updated_at"])
    if outcome == "approved":
        from apps.access.authz import holders_of

        # Finance executes: notify the people who handle refunds in Finance (never a silent money movement here).
        for u in holders_of("finance.refund.create", r.organization)[:20]:
            notify(u, "sales.refund", f"Refund request {r.number} approved — ₹{r.amount}", body=f"Cost borne by {r.get_responsibility_display()}.",
                   link=f"/sales/after-sales?open={r.pk}", module="sales")
    if r.requested_by:
        notify(r.requested_by, "sales.refund", f"{r.number} {r.get_status_display().lower()}", link=f"/sales/after-sales?open={r.pk}", module="sales")


def complete_after_sales(request, ctx, r: AfterSalesRequest, reference: str) -> AfterSalesRequest:
    """Finance marks it done once the money moved (wallet refund, gateway refund or credit note) and gives the reference."""
    ctx.require("finance.refund.create")
    if r.status != "approved":
        raise DomainError("Only an approved request can be completed.", code="invalid_state", status_code=409)
    if not reference.strip():
        raise DomainError("Give the Finance reference (refund / credit note).", code="validation_error", details={"reference": ["Required."]})
    if r.requested_by_id == request.user.pk:
        raise DomainError("The requester doesn't complete their own refund.", code="segregation_of_duties", status_code=403)
    r.status, r.finance_reference = "completed", reference[:60]
    r.save(update_fields=["status", "finance_reference", "updated_at"])
    record(request, "sales.after_sales.completed", category="financial", module="sales", resource=r, new={"reference": r.finance_reference})
    emit("RefundCompleted", request=str(r.pk))
    return r


# ---------------------------------------------------------------------------------------------------------------------
# Commercial risk
# ---------------------------------------------------------------------------------------------------------------------
def flag(org, kind, subject_type, subject_id, label, description, evidence=None, severity="medium"):
    obj, _ = CommercialFlag.objects.get_or_create(organization=org, kind=kind, subject_type=subject_type, subject_id=str(subject_id),
                                                  status__in=["open", "investigating"],
                                                  defaults={"subject_label": str(label)[:200], "description": description[:500], "evidence": evidence or {},
                                                            "severity": severity, "status": "open"})
    return obj


def _refund_pattern(r: AfterSalesRequest):
    if r.order_id is None:
        return
    since = timezone.now() - timedelta(days=30)
    n = AfterSalesRequest.objects.filter(organization=r.organization, order__customer_id=r.order.customer_id, created_at__gte=since).count()
    if n >= 3:
        flag(r.organization, "refund_abuse", "customers.customer", r.order.customer_id, r.order.customer.customer_code,
             f"{n} refund / return requests in 30 days for one customer.", {"requests_30d": n}, severity="medium")


def detect_flags(org) -> int:
    """Nightly / on demand. Patterns only — each flag starts an investigation."""
    from apps.orders.models import Order

    made = 0
    since = timezone.now() - timedelta(days=30)
    for row in (Order.objects.filter(store__partner_link__isnull=False, created_at__gte=since).values("customer_id", "customer__customer_code")
                .annotate(n=models_count("pk"), c=models_count("pk", filter=Q(status="cancelled")))):
        if row["n"] >= 5 and row["c"] * 2 >= row["n"]:
            flag(org, "excess_cancellations", "customers.customer", row["customer_id"], row["customer__customer_code"],
                 f"{row['c']} of {row['n']} orders cancelled in 30 days.", {"orders": row["n"], "cancelled": row["c"]})
            made += 1
    for p in Promotion.objects.filter(organization=org, status="active"):
        if p.budget and p.spent > p.budget:
            flag(org, "discount_abuse", "sales.promotion", p.pk, p.number, f"Promotion spend ₹{p.spent} is over its budget ₹{p.budget}.",
                 {"spent": str(p.spent), "budget": str(p.budget)}, severity="high")
            made += 1
    return made


def models_count(*a, **kw):
    from django.db.models import Count

    return Count(*a, **kw)


def expire_quotes(org) -> int:
    return Quote.objects.filter(organization=org, status__in=["draft", "approved", "sent"], valid_until__lt=timezone.localdate()).update(status="expired")


def roll_promotions(org) -> int:
    now = timezone.now()
    a = Promotion.objects.filter(organization=org, status="scheduled", starts_at__lte=now, ends_at__gt=now).update(status="active")
    b = Promotion.objects.filter(organization=org, status__in=["active", "scheduled", "paused"], ends_at__lte=now).update(status="ended")
    return a + b
