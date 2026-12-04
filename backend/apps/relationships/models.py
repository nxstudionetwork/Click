"""
Click Business OS — Module 8: Partners & Suppliers. External organizations and Click's relationships with them.

    one ExternalOrganization (legal entity, tax, registration, contacts, locations, risk)
    → many explicit Relationship records (marketplace partner, supplier, carrier, 3PL, contractor …), each pointing
      at the record that already runs it: partners.Partner (partner app), procurement.Supplier (purchasing),
      supplychain.Carrier (logistics). Nothing is copied: a restaurant is a partner, not a supplier, unless the same
      organization explicitly has both relationships.
    → onboarding cases (configurable checklists), verification checks (no invented results), compliance documents
      (central document store, expiry tracking), explainable risk assessments, configurable scorecards from measured
      data, SLAs and breaches, corrective actions, disputes (Finance owns money), lifecycle actions (suspension,
      restriction, reinstatement, termination, offboarding, expansion) through approvals, supplier commercial terms.

Commission and settlement terms stay in Finance (PartnerAgreement); bank details stay with the partner app
(payout changes) and Procurement (supplier bank changes) — both already approval-controlled.
"""

from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import BaseModel
from apps.organization.commercial import CommercialModel
from apps.organization.models import Organization, OrgUnit

ZERO = Decimal("0")

RISK = [("low", "Low"), ("medium", "Medium"), ("high", "High"), ("critical", "Critical")]


class ExternalOrganization(BaseModel):
    class OrgType(models.TextChoices):
        COMPANY = "company", "Private / public limited company"
        LLP = "llp", "LLP"
        PARTNERSHIP = "partnership", "Partnership firm"
        PROPRIETORSHIP = "proprietorship", "Sole proprietorship"
        TRUST = "trust", "Trust / society / NGO"
        GOVERNMENT = "government", "Government body"
        FOREIGN = "foreign", "Foreign entity"
        OTHER = "other", "Other"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    code = models.CharField(max_length=20)
    legal_name = models.CharField(max_length=200)
    trading_name = models.CharField(max_length=200, blank=True)
    org_type = models.CharField(max_length=14, choices=OrgType.choices, default=OrgType.COMPANY)
    industry = models.CharField(max_length=80, blank=True)
    business_category = models.CharField(max_length=80, blank=True)
    registration_number = models.CharField(max_length=40, blank=True, db_index=True)
    tax_id = models.CharField(max_length=20, blank=True, db_index=True, help_text="GSTIN or local tax registration.")
    pan = models.CharField(max_length=12, blank=True, db_index=True)
    country = models.CharField(max_length=2, default="IN")
    state = models.CharField(max_length=80, blank=True)
    city = models.CharField(max_length=80, blank=True)
    address = models.CharField(max_length=300, blank=True)
    postal_code = models.CharField(max_length=12, blank=True)
    website = models.CharField(max_length=200, blank=True)
    domain = models.CharField(max_length=120, blank=True, db_index=True)
    phone = models.CharField(max_length=20, blank=True, db_index=True)
    email = models.EmailField(blank=True)
    ownership = models.JSONField(default=list, blank=True, help_text="Beneficial owners where legally required (sensitive).")
    status = models.CharField(max_length=12, choices=[("prospect", "Prospect"), ("active", "Active"), ("inactive", "Inactive"), ("suspended", "Suspended"),
                                                      ("terminated", "Terminated"), ("archived", "Archived")], default="prospect")
    risk_level = models.CharField(max_length=8, choices=RISK, default="low")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                              help_text="Relationship owner inside Click.")
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="rel_org_code_unique")]
        ordering = ["legal_name"]

    def __str__(self):
        return self.trading_name or self.legal_name


class Relationship(BaseModel):
    class Kind(models.TextChoices):
        MARKETPLACE_PARTNER = "marketplace_partner", "Marketplace partner"
        SERVICE_PARTNER = "service_partner", "Service partner"
        MERCHANT_PARTNER = "merchant_partner", "Merchant partner"
        RESTAURANT_PARTNER = "restaurant_partner", "Restaurant partner"
        DRIVER_PARTNER = "driver_partner", "Driver / transport partner"
        LOGISTICS_PARTNER = "logistics_partner", "Logistics partner"
        HOTEL_PARTNER = "hotel_partner", "Hotel partner"
        PHARMACY_PARTNER = "pharmacy_partner", "Pharmacy partner"
        TRAVEL_PARTNER = "travel_partner", "Travel partner"
        SHOW_PARTNER = "show_partner", "Show / cinema partner"
        PARCEL_PARTNER = "parcel_partner", "Parcel partner"
        SUPPLIER = "supplier", "Supplier"
        MANUFACTURER = "manufacturer", "Manufacturer"
        DISTRIBUTOR = "distributor", "Distributor"
        CARRIER = "carrier", "Carrier"
        THREE_PL = "3pl", "3PL"
        CONTRACTOR = "contractor", "Contractor"
        TECHNOLOGY = "technology_provider", "Technology provider"
        PROFESSIONAL = "professional_service", "Professional service provider"
        FACILITY = "facility_provider", "Facility provider"
        STRATEGIC = "strategic_partner", "Strategic partner"

    class Status(models.TextChoices):
        APPLICATION = "application", "Application"
        UNDER_REVIEW = "under_review", "Under review"
        APPROVED = "approved", "Approved"
        ONBOARDING = "onboarding", "Onboarding"
        ACTIVE = "active", "Active"
        SUSPENDED = "temporarily_suspended", "Temporarily suspended"
        RESTRICTED = "restricted", "Restricted"
        INVESTIGATION = "under_investigation", "Under investigation"
        TERMINATED = "terminated", "Terminated"
        OFFBOARDED = "offboarded", "Offboarded"
        ARCHIVED = "archived", "Archived"

    PARTNER_KINDS = ("marketplace_partner", "service_partner", "merchant_partner", "restaurant_partner", "driver_partner", "logistics_partner",
                     "hotel_partner", "pharmacy_partner", "travel_partner", "show_partner", "parcel_partner", "strategic_partner")
    SUPPLIER_KINDS = ("supplier", "manufacturer", "distributor", "contractor", "technology_provider", "professional_service", "facility_provider")
    CARRIER_KINDS = ("carrier", "3pl")

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    external = models.ForeignKey(ExternalOrganization, on_delete=models.PROTECT, related_name="relationships")
    kind = models.CharField(max_length=22, choices=Kind.choices)
    partner = models.ForeignKey("partners.Partner", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    supplier = models.ForeignKey("procurement.Supplier", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    carrier = models.ForeignKey("supplychain.Carrier", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=22, choices=Status.choices, default=Status.APPLICATION)
    stage = models.CharField(max_length=40, blank=True, help_text="Lifecycle stage within the status (screening, due diligence, training …).")
    category = models.CharField(max_length=80, blank=True)
    commercial_model = models.CharField(max_length=30, choices=CommercialModel.choices, blank=True)
    effective_from = models.DateField(null=True, blank=True)
    effective_to = models.DateField(null=True, blank=True)
    territory = models.JSONField(default=list, blank=True)
    capabilities = models.JSONField(default=list, blank=True)
    restrictions = models.JSONField(default=dict, blank=True, help_text="e.g. {no_new_orders: true, blocked_cities: [...], no_new_pos: true}")
    responsibilities = models.TextField(blank=True)
    liability = models.TextField(blank=True)
    termination_terms = models.TextField(blank=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    risk_level = models.CharField(max_length=8, choices=RISK, default="low")
    activated_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["partner"], condition=Q(partner__isnull=False), name="rel_one_per_partner"),
            models.UniqueConstraint(fields=["supplier"], condition=Q(supplier__isnull=False), name="rel_one_per_supplier"),
            models.UniqueConstraint(fields=["carrier"], condition=Q(carrier__isnull=False), name="rel_one_per_carrier"),
        ]
        ordering = ["-created_at"]

    @property
    def side(self) -> str:
        return "partner" if self.kind in self.PARTNER_KINDS else "supplier" if self.kind in self.SUPPLIER_KINDS else "carrier"


class Contact(BaseModel):
    external = models.ForeignKey(ExternalOrganization, on_delete=models.CASCADE, related_name="contacts")
    name = models.CharField(max_length=150)
    designation = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    responsibilities = models.JSONField(default=list, blank=True, help_text="owner | authorized_rep | sales | operations | finance | ap | technical | support | compliance | emergency")
    preferred_channel = models.CharField(max_length=10, choices=[("email", "Email"), ("phone", "Phone"), ("whatsapp", "WhatsApp")], default="email")
    is_active = models.BooleanField(default=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                             help_text="Only when this person actually needs access to Click systems.")


class Location(BaseModel):
    external = models.ForeignKey(ExternalOrganization, on_delete=models.CASCADE, related_name="locations")
    name = models.CharField(max_length=150)
    kind = models.CharField(max_length=12, choices=[("head_office", "Head office"), ("branch", "Branch"), ("outlet", "Outlet / store"),
                                                    ("warehouse", "Warehouse"), ("site", "Site / plant")], default="branch")
    address = models.CharField(max_length=300, blank=True)
    city = models.CharField(max_length=80, blank=True)
    state = models.CharField(max_length=80, blank=True)
    postal_code = models.CharField(max_length=12, blank=True)
    country = models.CharField(max_length=2, default="IN")
    service_area = models.JSONField(default=list, blank=True, help_text="Cities / PIN prefixes / radius the location serves.")
    operating_hours = models.JSONField(default=dict, blank=True)
    capacity = models.JSONField(default=dict, blank=True, help_text="daily orders, appointments, rooms, vehicles, manpower …")
    is_active = models.BooleanField(default=True)


class ExternalUser(BaseModel):
    """A person who signs in to a Click portal for an organization. Identity & Access owns the account; this record
    only says which organization / relationship they act for (data isolation is enforced on this link)."""

    external = models.ForeignKey(ExternalOrganization, on_delete=models.CASCADE, related_name="users")
    relationship = models.ForeignKey(Relationship, on_delete=models.CASCADE, related_name="users")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="external_links")
    role = models.CharField(max_length=14, choices=[("owner", "Owner"), ("manager", "Manager"), ("finance", "Finance"), ("operations", "Operations"),
                                                    ("catalog", "Catalog"), ("support", "Support"), ("sales", "Sales")], default="operations")
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["relationship", "user"], name="rel_external_user_unique")]


class OnboardingTemplate(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=120)
    applies_to = models.JSONField(default=list, help_text="Relationship kinds.")
    items = models.JSONField(default=list, help_text="[{key, label, section, required}]")
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="rel_template_unique")]


class OnboardingCase(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    relationship = models.ForeignKey(Relationship, on_delete=models.CASCADE, related_name="onboarding")
    template = models.ForeignKey(OnboardingTemplate, on_delete=models.PROTECT, related_name="+")
    items = models.JSONField(default=list, help_text="Template items with status pending | done | waived | na, by, at, note, evidence.")
    status = models.CharField(max_length=18, choices=[("open", "In progress"), ("pending_approval", "Awaiting activation approval"), ("completed", "Completed"),
                                                      ("rejected", "Activation rejected")], default="open")
    started_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    completed_at = models.DateTimeField(null=True, blank=True)


class ComplianceRule(BaseModel):
    """What a relationship must prove — by kind, country, category and risk. Requirements are data, not code."""

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    name = models.CharField(max_length=120)
    kinds = models.JSONField(default=list, help_text="Relationship kinds (empty = all).")
    country = models.CharField(max_length=2, blank=True)
    category = models.CharField(max_length=80, blank=True)
    min_risk = models.CharField(max_length=8, choices=RISK, blank=True)
    required_checks = models.JSONField(default=list)
    required_documents = models.JSONField(default=list)
    note = models.CharField(max_length=300, blank=True, help_text="Business configuration, to be reviewed by legal / compliance.")
    is_active = models.BooleanField(default=True)


class VerificationCheck(BaseModel):
    CHECKS = ["business_identity", "legal_entity", "address", "tax_registration", "bank_account", "licence", "certification", "insurance",
              "authorized_representative", "beneficial_ownership"]
    relationship = models.ForeignKey(Relationship, on_delete=models.CASCADE, related_name="checks")
    check_key = models.CharField(max_length=30)
    method = models.CharField(max_length=10, choices=[("document", "Document review"), ("provider", "Verification provider"), ("callback", "Independent call-back")])
    provider = models.CharField(max_length=60, blank=True, help_text="Set only when a real provider integration returned the result.")
    provider_reference = models.CharField(max_length=120, blank=True)
    status = models.CharField(max_length=8, choices=[("pending", "Pending"), ("passed", "Passed"), ("failed", "Failed")], default="pending")
    evidence = models.CharField(max_length=300, blank=True)
    note = models.CharField(max_length=300, blank=True)
    checked_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    checked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["relationship", "check_key"], name="rel_check_unique")]


class ComplianceDocument(BaseModel):
    relationship = models.ForeignKey(Relationship, on_delete=models.CASCADE, related_name="documents")
    doc_type = models.CharField(max_length=40)
    number = models.CharField(max_length=60, blank=True)
    document = models.ForeignKey("documents.Document", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    issued_on = models.DateField(null=True, blank=True)
    expires_on = models.DateField(null=True, blank=True, help_text="Blank when the document doesn't expire.")
    status = models.CharField(max_length=10, choices=[("pending", "Pending review"), ("verified", "Verified"), ("rejected", "Rejected"), ("expired", "Expired")],
                              default="pending")
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    verified_at = models.DateTimeField(null=True, blank=True)
    note = models.CharField(max_length=300, blank=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")


class RiskAssessment(BaseModel):
    """Explainable: every factor carries its level, the reason and the data it came from. Not an accusation."""

    relationship = models.ForeignKey(Relationship, on_delete=models.CASCADE, related_name="risk_assessments")
    factors = models.JSONField(default=list, help_text="[{factor, level, reason, source}]")
    score = models.PositiveSmallIntegerField(default=0)
    level = models.CharField(max_length=8, choices=RISK)
    mitigation = models.TextField(blank=True)
    assessed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    review_requested = models.BooleanField(default=False)


class ScorecardTemplate(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    side = models.CharField(max_length=10, choices=[("partner", "Partner"), ("supplier", "Supplier"), ("carrier", "Carrier")])
    weights = models.JSONField(default=dict, help_text="{dimension: weight %} — must total 100.")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "side"], name="rel_scorecard_side_unique")]


class Scorecard(BaseModel):
    relationship = models.ForeignKey(Relationship, on_delete=models.CASCADE, related_name="scorecards")
    period_start = models.DateField()
    period_end = models.DateField()
    scores = models.JSONField(default=dict, help_text="{dimension: 0-100 | null when there is no data}")
    basis = models.JSONField(default=dict, help_text="{dimension: how it was measured}")
    overall = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)


class Sla(BaseModel):
    relationship = models.ForeignKey(Relationship, on_delete=models.CASCADE, related_name="slas")
    metric = models.CharField(max_length=30)
    target = models.DecimalField(max_digits=10, decimal_places=2)
    unit = models.CharField(max_length=12, choices=[("minutes", "Minutes"), ("hours", "Hours"), ("percent", "Percent"), ("days", "Days")])
    direction = models.CharField(max_length=4, choices=[("max", "At most"), ("min", "At least")], default="max")
    is_active = models.BooleanField(default=True)
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=18, choices=[("pending_approval", "Awaiting approval"), ("active", "Active"), ("retired", "Retired")], default="active")


class SlaBreach(BaseModel):
    sla = models.ForeignKey(Sla, on_delete=models.CASCADE, related_name="breaches")
    actual = models.DecimalField(max_digits=10, decimal_places=2)
    occurred_at = models.DateTimeField()
    reference = models.CharField(max_length=80, blank=True)
    reason = models.CharField(max_length=300, blank=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    corrective_action = models.ForeignKey("CorrectiveAction", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")


class CorrectiveAction(BaseModel):
    """Issue → investigation → root cause → action → owner → due → verification → closure. Evidence kept."""

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    relationship = models.ForeignKey(Relationship, on_delete=models.CASCADE, related_name="corrective_actions")
    issue = models.TextField()
    source = models.CharField(max_length=40, blank=True, help_text="sla_breach | complaint | quality | audit | risk | other")
    investigation = models.TextField(blank=True)
    root_cause = models.TextField(blank=True)
    action = models.TextField(blank=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    due_date = models.DateField(null=True, blank=True)
    verification = models.TextField(blank=True)
    status = models.CharField(max_length=14, choices=[("open", "Open"), ("investigating", "Investigating"), ("action", "Action in progress"),
                                                      ("verifying", "Verifying"), ("closed", "Closed")], default="open")
    history = models.JSONField(default=list, blank=True)
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")


class Dispute(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    relationship = models.ForeignKey(Relationship, on_delete=models.PROTECT, related_name="disputes")
    parties = models.CharField(max_length=22, choices=[("click_partner", "Click ↔ partner"), ("click_supplier", "Click ↔ supplier"),
                                                       ("partner_customer", "Partner ↔ customer"), ("partner_carrier", "Partner ↔ carrier"),
                                                       ("supplier_procurement", "Supplier ↔ procurement")])
    issue = models.TextField()
    amount = models.DecimalField(max_digits=16, decimal_places=2, default=ZERO)
    evidence = models.JSONField(default=list, blank=True)
    communications = models.JSONField(default=list, blank=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=14, choices=[("open", "Open"), ("investigating", "Investigating"), ("proposed", "Resolution proposed"),
                                                      ("resolved", "Resolved"), ("closed", "Closed")], default="open")
    resolution = models.TextField(blank=True)
    financial_impact = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True)
    finance_dispute = models.ForeignKey("finance.FinancialDispute", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")


class LifecycleAction(BaseModel):
    """Activation, suspension, restriction, reinstatement, termination, offboarding, expansion — requested, approved
    by someone else, applied, and kept forever."""

    class Action(models.TextChoices):
        ACTIVATE = "activate", "Activate"
        SUSPEND = "suspend", "Suspend temporarily"
        RESTRICT = "restrict", "Restrict"
        INVESTIGATE = "investigate", "Place under investigation"
        REINSTATE = "reinstate", "Reinstate"
        TERMINATE = "terminate", "Terminate"
        EXPAND = "expand", "Expand scope"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    relationship = models.ForeignKey(Relationship, on_delete=models.CASCADE, related_name="actions")
    action = models.CharField(max_length=12, choices=Action.choices)
    reason = models.TextField()
    details = models.JSONField(default=dict, blank=True, help_text="restrictions, cities, capabilities, effective date …")
    effective_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=18, choices=[("pending_approval", "Awaiting approval"), ("applied", "Applied"), ("rejected", "Rejected")],
                              default="pending_approval")
    previous_status = models.CharField(max_length=22, blank=True)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    applied_at = models.DateTimeField(null=True, blank=True)


class Offboarding(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    relationship = models.OneToOneField(Relationship, on_delete=models.CASCADE, related_name="offboarding")
    checklist = models.JSONField(default=list)
    status = models.CharField(max_length=10, choices=[("open", "In progress"), ("completed", "Completed")], default="open")
    started_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    completed_at = models.DateTimeField(null=True, blank=True)


class SupplierTerms(BaseModel):
    """Supplier commercial terms Procurement uses when buying and Finance uses for AP (approved before they apply)."""

    relationship = models.ForeignKey(Relationship, on_delete=models.CASCADE, related_name="supplier_terms")
    payment_terms_days = models.PositiveSmallIntegerField(default=30)
    credit_limit = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True)
    lead_time_days = models.PositiveSmallIntegerField(null=True, blank=True)
    moq = models.CharField(max_length=80, blank=True)
    delivery_terms = models.CharField(max_length=80, blank=True)
    discounts = models.CharField(max_length=200, blank=True)
    rebates = models.CharField(max_length=200, blank=True)
    service_fees = models.CharField(max_length=200, blank=True)
    contract = models.ForeignKey("procurement.ProcurementContract", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    valid_from = models.DateField()
    valid_to = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=18, choices=[("pending_approval", "Awaiting approval"), ("active", "Active"), ("superseded", "Superseded"),
                                                      ("rejected", "Rejected")], default="pending_approval")
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")


class RelationshipFlag(BaseModel):
    """Anomaly / fraud-indicator flags: patterns to investigate, never a finding."""

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=40)
    severity = models.CharField(max_length=8, choices=RISK, default="medium")
    relationship = models.ForeignKey(Relationship, on_delete=models.SET_NULL, null=True, blank=True, related_name="flags")
    external = models.ForeignKey(ExternalOrganization, on_delete=models.SET_NULL, null=True, blank=True, related_name="flags")
    description = models.CharField(max_length=500)
    dedupe_key = models.CharField(max_length=160, blank=True)
    status = models.CharField(max_length=14, choices=[("open", "Open"), ("investigating", "Investigating"), ("resolved", "Resolved"), ("dismissed", "Dismissed")],
                              default="open")
    resolution = models.CharField(max_length=500, blank=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "dedupe_key"], condition=Q(status__in=["open", "investigating"]) & ~Q(dedupe_key=""),
                                               name="rel_flag_open_dedupe")]
