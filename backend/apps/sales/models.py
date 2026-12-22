"""Module 9 — Sales & Commerce. The commercial layer only: leads, opportunities, quotes, B2B sales orders, pricing rules,
promotions (with who funds them), subscriptions, targets, territories, after-sales requests and commercial risk flags.

It reuses, never copies: customers (customers.CustomerProfile), business legal entities and contacts
(relationships.ExternalOrganization / Contact), products (catalog / inventory items by SKU), consumer orders
(orders.Order), marketplace money (finance.TransactionBreakdown), commission (finance.PartnerAgreement), invoices and
refunds (Finance), stock (Inventory) and shipments (Supply Chain)."""

from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import BaseModel
from apps.organization.commercial import CommercialModel
from apps.organization.models import Organization, OrgUnit

ZERO = Decimal("0")
MONEY = {"max_digits": 16, "decimal_places": 2, "default": ZERO}
PCT = {"max_digits": 6, "decimal_places": 3, "default": ZERO}
USER = settings.AUTH_USER_MODEL

PARTY = [("click", "Click"), ("partner", "Partner"), ("supplier", "Supplier"), ("third_party", "Third party")]
FUNDING = [("click", "Click"), ("partner", "Partner"), ("shared", "Shared Click + partner"), ("sponsor", "Campaign sponsor / brand"), ("supplier", "Supplier")]
CHANNELS = [("customer_app", "Click Customer App"), ("website", "Click Website"), ("partner_app", "Partner App"), ("enterprise", "Business / enterprise sales"),
            ("physical", "Physical location"), ("call", "Call-assisted"), ("social", "Social commerce"), ("api", "API / integration"), ("marketplace", "Marketplace channel")]


def _num(model_key):
    return models.CharField(max_length=20, help_text=f"Number from the {model_key} series.")


class Territory(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=120)
    cities = models.JSONField(default=list, blank=True)
    states = models.JSONField(default=list, blank=True)
    segments = models.JSONField(default=list, blank=True, help_text="b2b | b2c | enterprise | partner …")
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="sales_territory_code_unique")]

    def __str__(self):
        return self.name


class PipelineStage(BaseModel):
    """Configurable stages. Exactly the stages flagged won / lost close an opportunity."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    key = models.SlugField(max_length=30)
    name = models.CharField(max_length=60)
    sequence = models.PositiveSmallIntegerField()
    probability = models.PositiveSmallIntegerField(default=10)
    is_won = models.BooleanField(default=False)
    is_lost = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["sequence"]
        constraints = [models.UniqueConstraint(fields=["organization", "key"], name="sales_stage_key_unique")]


class Account(BaseModel):
    """Commercial profile of a business customer. The legal entity, contacts and locations are the Partners & Suppliers
    ExternalOrganization (one organization can be a partner, a supplier and a customer at once — never duplicated)."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = _num("sales_account")
    external = models.OneToOneField("relationships.ExternalOrganization", on_delete=models.PROTECT, related_name="sales_account")
    segment = models.CharField(max_length=14, choices=[("smb", "Small business"), ("mid", "Mid-market"), ("enterprise", "Enterprise"), ("government", "Government"),
                                                      ("partner", "Partner as customer")], default="smb")
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    territory = models.ForeignKey(Territory, on_delete=models.SET_NULL, null=True, blank=True, related_name="accounts")
    credit_limit = models.DecimalField(**MONEY)
    payment_terms_days = models.PositiveSmallIntegerField(default=30)
    purchase_limit = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True, help_text="Per order; blank = no limit.")
    billing_address = models.CharField(max_length=300, blank=True)
    shipping_locations = models.JSONField(default=list, blank=True)
    contact_roles = models.JSONField(default=dict, blank=True, help_text="{contact_id: [buyer | procurement | finance | approver | decision_maker | admin | end_user]}")
    status = models.CharField(max_length=10, choices=[("active", "Active"), ("on_hold", "On hold"), ("closed", "Closed")], default="active")
    hold_reason = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="sales_account_number_unique")]


class Lead(BaseModel):
    class Status(models.TextChoices):
        NEW = "new", "New"
        CONTACTED = "contacted", "Contacted"
        QUALIFIED = "qualified", "Qualified"
        NURTURING = "nurturing", "Nurturing"
        DISQUALIFIED = "disqualified", "Disqualified"
        CONVERTED = "converted", "Converted"

    SOURCES = ["website", "customer_app", "partner_referral", "campaign", "social", "event", "direct", "existing_customer", "marketplace", "business_referral", "api"]

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = _num("lead")
    name = models.CharField(max_length=150, help_text="Person's name.")
    company = models.CharField(max_length=200, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    lead_type = models.CharField(max_length=10, choices=[("b2b", "Business"), ("b2c", "Consumer"), ("partner", "Partner"), ("enterprise", "Enterprise")], default="b2b")
    source = models.CharField(max_length=20, default="direct")
    campaign = models.CharField(max_length=120, blank=True, help_text="Marketing campaign reference, if any.")
    interest = models.CharField(max_length=300, blank=True)
    expected_value = models.DecimalField(**MONEY)
    expected_close = models.DateField(null=True, blank=True)
    priority = models.CharField(max_length=6, choices=[("low", "Low"), ("medium", "Medium"), ("high", "High")], default="medium")
    status = models.CharField(max_length=14, choices=Status.choices, default=Status.NEW)
    score = models.PositiveSmallIntegerField(default=0)
    score_reasons = models.JSONField(default=list, blank=True)
    consent_to_contact = models.BooleanField(default=False)
    disqualify_reason = models.CharField(max_length=300, blank=True)
    next_action = models.CharField(max_length=200, blank=True)
    next_action_at = models.DateTimeField(null=True, blank=True)
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    territory = models.ForeignKey(Territory, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    external = models.ForeignKey("relationships.ExternalOrganization", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    customer = models.ForeignKey("customers.CustomerProfile", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="sales_lead_number_unique")]
        indexes = [models.Index(fields=["organization", "status"], name="sales_lead_status_idx")]


class Opportunity(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = _num("opportunity")
    name = models.CharField(max_length=200)
    account = models.ForeignKey(Account, on_delete=models.PROTECT, null=True, blank=True, related_name="opportunities")
    customer = models.ForeignKey("customers.CustomerProfile", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    contact = models.ForeignKey("relationships.Contact", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    lead = models.ForeignKey(Lead, on_delete=models.SET_NULL, null=True, blank=True, related_name="opportunities")
    stage = models.ForeignKey(PipelineStage, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=6, choices=[("open", "Open"), ("won", "Won"), ("lost", "Lost")], default="open")
    amount = models.DecimalField(**MONEY)
    currency = models.CharField(max_length=3, default="INR")
    probability = models.PositiveSmallIntegerField(default=10)
    expected_close = models.DateField(null=True, blank=True)
    products = models.JSONField(default=list, blank=True, help_text="[{sku, name, quantity, unit_price}]")
    commercial_model = models.CharField(max_length=30, choices=CommercialModel.choices, default=CommercialModel.CLICK_OPERATED)
    source = models.CharField(max_length=20, blank=True)
    competitor = models.CharField(max_length=120, blank=True)
    risk = models.CharField(max_length=300, blank=True)
    next_action = models.CharField(max_length=200, blank=True)
    next_action_at = models.DateTimeField(null=True, blank=True)
    lost_reason = models.CharField(max_length=300, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    stage_changed_at = models.DateTimeField(null=True, blank=True)
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    territory = models.ForeignKey(Territory, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="sales_opp_number_unique")]
        indexes = [models.Index(fields=["organization", "status", "expected_close"], name="sales_opp_pipeline_idx")]


class StageChange(BaseModel):
    """Append-only history of an opportunity's stages (pipeline timeline, cycle time)."""
    opportunity = models.ForeignKey(Opportunity, on_delete=models.CASCADE, related_name="stage_history")
    from_stage = models.CharField(max_length=30, blank=True)
    to_stage = models.CharField(max_length=30)
    amount = models.DecimalField(**MONEY)
    actor = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["created_at"]


class Activity(BaseModel):
    KINDS = [("call", "Call"), ("meeting", "Meeting"), ("email", "Email"), ("message", "Message"), ("follow_up", "Follow-up"), ("demo", "Demonstration"),
             ("visit", "Site visit"), ("proposal", "Proposal"), ("task", "Task"), ("note", "Note")]
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=10, choices=KINDS)
    subject = models.CharField(max_length=200)
    notes = models.TextField(blank=True)
    due_at = models.DateTimeField(null=True, blank=True)
    done_at = models.DateTimeField(null=True, blank=True)
    outcome = models.CharField(max_length=300, blank=True)
    next_action = models.CharField(max_length=200, blank=True)
    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, null=True, blank=True, related_name="activities")
    opportunity = models.ForeignKey(Opportunity, on_delete=models.CASCADE, null=True, blank=True, related_name="activities")
    account = models.ForeignKey(Account, on_delete=models.CASCADE, null=True, blank=True, related_name="activities")
    customer = models.ForeignKey("customers.CustomerProfile", on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    documents = models.JSONField(default=list, blank=True, help_text="Central document ids.")
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-created_at"]


class Quote(BaseModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PENDING = "pending_approval", "Awaiting approval"
        APPROVED = "approved", "Approved"
        SENT = "sent", "Sent"
        ACCEPTED = "accepted", "Accepted"
        REJECTED = "rejected", "Rejected by customer"
        DECLINED = "declined", "Approval declined"
        EXPIRED = "expired", "Expired"
        CONVERTED = "converted", "Converted to order"
        CANCELLED = "cancelled", "Cancelled"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = _num("quote")
    version = models.PositiveSmallIntegerField(default=1)
    opportunity = models.ForeignKey(Opportunity, on_delete=models.SET_NULL, null=True, blank=True, related_name="quotes")
    account = models.ForeignKey(Account, on_delete=models.PROTECT, null=True, blank=True, related_name="quotes")
    customer_name = models.CharField(max_length=200)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT)
    valid_until = models.DateField()
    currency = models.CharField(max_length=3, default="INR")
    commercial_model = models.CharField(max_length=30, choices=CommercialModel.choices, default=CommercialModel.CLICK_OPERATED)
    seller_kind = models.CharField(max_length=12, choices=PARTY, default="click", help_text="Seller of record.")
    seller_partner = models.ForeignKey("partners.Partner", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    fulfilment_by = models.CharField(max_length=12, choices=PARTY, default="click")
    payment_terms_days = models.PositiveSmallIntegerField(default=30)
    delivery_terms = models.CharField(max_length=200, blank=True)
    terms = models.TextField(blank=True)
    list_total = models.DecimalField(**MONEY, help_text="At list price, before discounts.")
    discount_total = models.DecimalField(**MONEY)
    discount_funding = models.CharField(max_length=10, choices=FUNDING, default="click")
    fees = models.DecimalField(**MONEY)
    delivery_charge = models.DecimalField(**MONEY)
    subtotal = models.DecimalField(**MONEY)
    tax_total = models.DecimalField(**MONEY)
    total = models.DecimalField(**MONEY)
    max_discount_pct = models.DecimalField(**PCT)
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    sent_at = models.DateTimeField(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    customer_note = models.CharField(max_length=300, blank=True)
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["organization", "number", "version"], name="sales_quote_version_unique")]


class QuoteLine(BaseModel):
    quote = models.ForeignKey(Quote, on_delete=models.CASCADE, related_name="lines")
    sku = models.CharField(max_length=40, blank=True)
    description = models.CharField(max_length=300)
    quantity = models.DecimalField(max_digits=14, decimal_places=3)
    list_price = models.DecimalField(max_digits=14, decimal_places=2)
    unit_price = models.DecimalField(max_digits=14, decimal_places=2, help_text="After price rules, before line discount.")
    price_rule = models.CharField(max_length=20, blank=True, help_text="Code of the price rule that set the unit price.")
    discount_pct = models.DecimalField(**PCT)
    tax_rule = models.ForeignKey("finance.TaxRule", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    tax_rate = models.DecimalField(max_digits=7, decimal_places=4, default=ZERO)
    tax_amount = models.DecimalField(**MONEY)
    line_total = models.DecimalField(**MONEY, help_text="Net of discount, before tax.")

    class Meta:
        ordering = ["created_at"]


class SalesOrder(BaseModel):
    """A B2B / assisted sale accepted by the customer. Consumer app orders stay in orders.Order and are only read here."""

    FLOW = {"created": {"confirmed", "cancelled", "on_hold"}, "on_hold": {"created", "confirmed", "cancelled"},
            "confirmed": {"processing", "cancelled", "on_hold"}, "processing": {"ready", "cancelled"}, "ready": {"dispatched", "delivered"},
            "dispatched": {"delivered"}, "delivered": {"closed"}, "closed": set(), "cancelled": set()}
    STATUSES = [(k, k.replace("_", " ").capitalize()) for k in FLOW]

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = _num("sales_order")
    quote = models.ForeignKey(Quote, on_delete=models.PROTECT, null=True, blank=True, related_name="orders")
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="orders")
    status = models.CharField(max_length=12, choices=STATUSES, default="created")
    channel = models.CharField(max_length=14, choices=CHANNELS, default="enterprise")
    commercial_model = models.CharField(max_length=30, choices=CommercialModel.choices)
    seller_kind = models.CharField(max_length=12, choices=PARTY)
    seller_partner = models.ForeignKey("partners.Partner", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    fulfilment_by = models.CharField(max_length=12, choices=PARTY)
    inventory_owner = models.CharField(max_length=12, choices=PARTY)
    warehouse = models.ForeignKey("inventory.Warehouse", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    fulfillment = models.ForeignKey("inventory.FulfillmentOrder", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    invoice = models.ForeignKey("finance.Invoice", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    currency = models.CharField(max_length=3, default="INR")
    subtotal = models.DecimalField(**MONEY)
    discount_total = models.DecimalField(**MONEY)
    discount_funding = models.CharField(max_length=10, choices=FUNDING, default="click")
    tax_total = models.DecimalField(**MONEY)
    fees = models.DecimalField(**MONEY)
    total = models.DecimalField(**MONEY)
    payment_terms_days = models.PositiveSmallIntegerField(default=30)
    shipping_address = models.CharField(max_length=300, blank=True)
    credit_check = models.JSONField(default=dict, blank=True)
    cancel_reason = models.CharField(max_length=300, blank=True)
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    territory = models.ForeignKey(Territory, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="sales_order_number_unique")]


class SalesOrderLine(BaseModel):
    order = models.ForeignKey(SalesOrder, on_delete=models.CASCADE, related_name="lines")
    sku = models.CharField(max_length=40, blank=True)
    description = models.CharField(max_length=300)
    quantity = models.DecimalField(max_digits=14, decimal_places=3)
    unit_price = models.DecimalField(max_digits=14, decimal_places=2)
    discount_pct = models.DecimalField(**PCT)
    tax_rule = models.ForeignKey("finance.TaxRule", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    tax_amount = models.DecimalField(**MONEY)
    line_total = models.DecimalField(**MONEY)


class OrderEvent(BaseModel):
    """Append-only status timeline of a sales order."""
    order = models.ForeignKey(SalesOrder, on_delete=models.CASCADE, related_name="events")
    from_status = models.CharField(max_length=12, blank=True)
    to_status = models.CharField(max_length=12)
    actor = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["created_at"]


class PriceRule(BaseModel):
    """Commercial price rules evaluated by the pricing engine. A rule only applies once approved by someone else."""
    KINDS = [("base", "Base / list"), ("customer", "Customer-specific"), ("business", "Business"), ("partner", "Partner"), ("location", "Location"),
             ("channel", "Channel"), ("time", "Time-based"), ("volume", "Volume / tier"), ("promotional", "Promotional"), ("subscription", "Subscription"),
             ("contract", "Contract")]
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=150)
    kind = models.CharField(max_length=14, choices=KINDS)
    sku = models.CharField(max_length=40, blank=True, help_text="Blank = any SKU in scope.")
    category = models.CharField(max_length=80, blank=True)
    account = models.ForeignKey(Account, on_delete=models.CASCADE, null=True, blank=True, related_name="price_rules")
    channel = models.CharField(max_length=14, choices=CHANNELS, blank=True)
    city = models.CharField(max_length=80, blank=True)
    min_quantity = models.DecimalField(max_digits=14, decimal_places=3, default=ZERO)
    method = models.CharField(max_length=10, choices=[("fixed", "Fixed price"), ("pct_off", "% off list"), ("amount_off", "Amount off list")])
    value = models.DecimalField(max_digits=14, decimal_places=3)
    priority = models.PositiveSmallIntegerField(default=100, help_text="Lower wins.")
    effective_from = models.DateField()
    effective_to = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=[("draft", "Draft"), ("pending_approval", "Awaiting approval"), ("active", "Active"), ("declined", "Declined"),
                                                      ("retired", "Retired")], default="draft")
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    version = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ["priority", "code"]
        constraints = [models.UniqueConstraint(fields=["organization", "code", "version"], name="sales_price_rule_version_unique")]


class Promotion(BaseModel):
    """Coupons, promo codes, campaign / first-order / segment / location / time offers, BOGO, bundles — always with who
    funds the discount. Partner offers stay in stores.StoreOffer (shown alongside, never copied)."""
    KINDS = [("coupon", "Coupon / promo code"), ("campaign", "Campaign offer"), ("bogo", "Buy X get Y"), ("bundle", "Bundle"), ("first_order", "First order"),
             ("referral", "Referral"), ("seasonal", "Seasonal"), ("location", "Location-based"), ("time", "Time-based"), ("segment", "Customer segment"),
             ("subscription", "Subscription offer"), ("free_delivery", "Free delivery")]
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = _num("promotion")
    name = models.CharField(max_length=150)
    kind = models.CharField(max_length=14, choices=KINDS)
    code = models.CharField(max_length=30, blank=True, help_text="Promo code customers enter (coupons).")
    method = models.CharField(max_length=10, choices=[("pct", "Percentage"), ("amount", "Fixed amount")])
    value = models.DecimalField(max_digits=12, decimal_places=2)
    max_discount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    min_order = models.DecimalField(**MONEY)
    funding = models.CharField(max_length=10, choices=FUNDING)
    click_share_pct = models.DecimalField(**PCT, help_text="For shared funding: Click's share.")
    sponsor_name = models.CharField(max_length=150, blank=True)
    partner = models.ForeignKey("partners.Partner", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    eligibility = models.JSONField(default=dict, blank=True, help_text="{segments, cities, channels, first_order_only, skus, categories}")
    usage_limit = models.PositiveIntegerField(null=True, blank=True)
    per_customer_limit = models.PositiveSmallIntegerField(default=1)
    budget = models.DecimalField(**MONEY)
    spent = models.DecimalField(**MONEY)
    uses = models.PositiveIntegerField(default=0)
    stackable = models.BooleanField(default=False)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    terms = models.TextField(blank=True)
    status = models.CharField(max_length=16, choices=[("draft", "Draft"), ("pending_approval", "Awaiting approval"), ("scheduled", "Approved / scheduled"),
                                                      ("active", "Active"), ("paused", "Paused"), ("ended", "Ended"), ("declined", "Declined")], default="draft")
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-starts_at"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="sales_promo_number_unique"),
                       models.UniqueConstraint(fields=["organization", "code"], condition=~Q(code=""), name="sales_promo_code_unique")]


class Fee(BaseModel):
    """Definitions of Click's commercial fees (platform, convenience, service, booking, transaction, subscription). Rates
    agreed with a partner live in finance.PartnerAgreement; these are the customer-facing fee definitions."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    key = models.SlugField(max_length=30)
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=14, choices=[("platform", "Platform fee"), ("convenience", "Convenience fee"), ("service", "Service fee"),
                                                    ("booking", "Booking fee"), ("transaction", "Transaction fee"), ("subscription", "Subscription fee"),
                                                    ("other", "Other approved fee")])
    definition = models.CharField(max_length=300)
    method = models.CharField(max_length=10, choices=[("fixed", "Fixed"), ("pct", "Percentage")])
    value = models.DecimalField(max_digits=12, decimal_places=3)
    paid_by = models.CharField(max_length=10, choices=[("customer", "Customer"), ("partner", "Partner")], default="customer")
    services = models.JSONField(default=list, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "key"], name="sales_fee_key_unique")]


class SubscriptionPlan(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=14, choices=[("membership", "Click membership"), ("business", "Business subscription"), ("partner", "Partner subscription"),
                                                    ("service", "Service subscription"), ("recurring", "Recurring delivery / product")])
    price = models.DecimalField(max_digits=12, decimal_places=2)
    interval = models.CharField(max_length=10, choices=[("monthly", "Monthly"), ("quarterly", "Quarterly"), ("annual", "Annual")])
    trial_days = models.PositiveSmallIntegerField(default=0)
    benefits = models.JSONField(default=list, blank=True)
    provider = models.CharField(max_length=12, choices=PARTY, default="click")
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="sales_plan_code_unique")]


class Subscription(BaseModel):
    FLOW = {"trial": {"active", "cancelled"}, "active": {"paused", "past_due", "cancelled", "expired"}, "past_due": {"active", "cancelled"},
            "paused": {"active", "cancelled"}, "cancelled": set(), "expired": {"active"}}
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = _num("subscription")
    plan = models.ForeignKey(SubscriptionPlan, on_delete=models.PROTECT, related_name="subscriptions")
    customer = models.ForeignKey("customers.CustomerProfile", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    account = models.ForeignKey(Account, on_delete=models.PROTECT, null=True, blank=True, related_name="subscriptions")
    partner = models.ForeignKey("partners.Partner", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    subscriber_name = models.CharField(max_length=200)
    price = models.DecimalField(max_digits=12, decimal_places=2)
    discount = models.DecimalField(**MONEY)
    status = models.CharField(max_length=10, choices=[(k, k.replace("_", " ").capitalize()) for k in FLOW], default="active")
    payment_status = models.CharField(max_length=10, choices=[("paid", "Paid"), ("due", "Due"), ("failed", "Failed"), ("na", "Not applicable")], default="due")
    started_on = models.DateField()
    renews_on = models.DateField(null=True, blank=True)
    auto_renew = models.BooleanField(default=True)
    cancel_reason = models.CharField(max_length=300, blank=True)
    history = models.JSONField(default=list, blank=True, help_text="[{at, event, by, note}] — renewals, pauses, resumes, cancellations.")
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="sales_subscription_number_unique")]


class Target(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    name = models.CharField(max_length=150)
    metric = models.CharField(max_length=14, choices=[("bookings", "Won deals value"), ("orders", "Sales orders value"), ("new_accounts", "New accounts"),
                                                      ("gtv", "Marketplace GTV"), ("click_revenue", "Click revenue")])
    period_start = models.DateField()
    period_end = models.DateField()
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", help_text="Salesperson (blank = team / territory).")
    territory = models.ForeignKey(Territory, on_delete=models.SET_NULL, null=True, blank=True, related_name="targets")
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    amount = models.DecimalField(max_digits=16, decimal_places=2)

    class Meta:
        ordering = ["-period_start"]


class AfterSalesRequest(BaseModel):
    """A cancellation / return / refund / goodwill request raised by Sales or Commerce. It says who is responsible for the
    cost; Finance executes the money (orders.returns / payments / Finance notes) — this record never moves money."""
    class Kind(models.TextChoices):
        CANCELLATION = "cancellation", "Cancellation"
        RETURN = "return", "Return"
        REFUND = "refund", "Refund"
        PARTIAL = "partial_refund", "Partial refund"
        GOODWILL = "goodwill", "Goodwill credit"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = _num("after_sales")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    order = models.ForeignKey("orders.Order", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    sales_order = models.ForeignKey(SalesOrder, on_delete=models.PROTECT, null=True, blank=True, related_name="after_sales")
    return_request = models.ForeignKey("orders.ReturnRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    amount = models.DecimalField(**MONEY)
    reason = models.CharField(max_length=300)
    responsibility = models.CharField(max_length=10, choices=FUNDING, help_text="Who bears the cost.")
    click_share_pct = models.DecimalField(**PCT)
    status = models.CharField(max_length=16, choices=[("requested", "Requested"), ("pending_approval", "Awaiting approval"), ("approved", "Approved · with Finance"),
                                                      ("completed", "Completed"), ("rejected", "Rejected")], default="requested")
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    finance_reference = models.CharField(max_length=60, blank=True)
    requested_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    support_ticket = models.CharField(max_length=40, blank=True, help_text="Customer Support ticket number, when it came from a complaint.")

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="sales_aftersales_number_unique")]


class CommercialFlag(BaseModel):
    """Fraud / commercial-risk pattern to investigate. A flag is a signal, never a finding."""
    KINDS = [("discount_abuse", "Discount abuse"), ("coupon_abuse", "Coupon abuse"), ("refund_abuse", "Refund abuse"), ("fake_orders", "Fake / test orders"),
             ("price_manipulation", "Price manipulation"), ("excess_cancellations", "Excessive cancellations"), ("self_approval", "Self-dealing attempt"),
             ("commission_change", "Commission manipulation"), ("quote_discount", "Unusual quote discount")]
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=22, choices=KINDS)
    severity = models.CharField(max_length=6, choices=[("low", "Low"), ("medium", "Medium"), ("high", "High")], default="medium")
    subject_type = models.CharField(max_length=40)
    subject_id = models.CharField(max_length=64)
    subject_label = models.CharField(max_length=200)
    description = models.CharField(max_length=500)
    evidence = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=14, choices=[("open", "Open"), ("investigating", "Investigating"), ("dismissed", "Dismissed"), ("confirmed", "Confirmed"),
                                                      ("resolved", "Resolved")], default="open")
    resolution = models.CharField(max_length=500, blank=True)
    reviewed_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["organization", "kind", "subject_type", "subject_id"], condition=Q(status__in=["open", "investigating"]),
                                               name="sales_flag_open_unique")]


class SalesPolicy(BaseModel):
    """Configurable sales rules (one per organization). Thresholds are data, not code."""
    organization = models.OneToOneField(Organization, on_delete=models.CASCADE, related_name="sales_policy")
    quote_discount_auto_pct = models.DecimalField(max_digits=6, decimal_places=3, default=Decimal("10"),
                                                  help_text="Quote discounts up to this % need no approval.")
    quote_validity_days = models.PositiveSmallIntegerField(default=30)
    stale_opportunity_days = models.PositiveSmallIntegerField(default=21)
    lead_response_hours = models.PositiveSmallIntegerField(default=24)
    channels = models.JSONField(default=list, blank=True, help_text="Channels in use (keys of CHANNELS).")
