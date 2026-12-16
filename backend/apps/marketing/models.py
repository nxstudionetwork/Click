"""Module 11 — Marketing: the demand-generation and engagement layer. Who to reach, with what, through which channel,
when — and what it produced.

Reuses, never copies: customers and consent (CRM), segments (CRM rule engine), offers / coupons / pricing (Sales
promotions), leads (Sales), sponsored placements and their auction (discover.AdCampaign / AdEvent), rewards and referrals
(their ledgers), partners (Partners & Suppliers), places (Locations), notifications (customer notification service) and
money (Finance). Marketing-attributed value is an analytical model, never accounting revenue."""

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import BaseModel
from apps.organization.models import Organization, OrgUnit

USER = settings.AUTH_USER_MODEL
CHANNELS = [("email", "Email"), ("sms", "SMS"), ("push", "Push"), ("in_app", "In-app"), ("whatsapp", "WhatsApp"), ("website", "Website"), ("social", "Social"),
            ("search", "Search"), ("display", "Display"), ("sponsored", "Sponsored placement"), ("affiliate", "Affiliate"), ("influencer", "Influencer"),
            ("partner", "Partner channel"), ("event", "Event")]


class MarketingSettings(BaseModel):
    organization = models.OneToOneField(Organization, on_delete=models.CASCADE, related_name="marketing_settings")
    weekly_frequency_cap = models.PositiveSmallIntegerField(default=3, help_text="Marketing messages per customer per week, all campaigns.")
    quiet_start = models.PositiveSmallIntegerField(default=21, help_text="Local hour after which marketing isn't sent.")
    quiet_end = models.PositiveSmallIntegerField(default=9)
    contacted_cooldown_days = models.PositiveSmallIntegerField(default=2)
    budget_approval_threshold = models.DecimalField(max_digits=14, decimal_places=2, default=100000)
    channels_enabled = models.JSONField(default=list, blank=True, help_text="Channels with a configured provider; others record 'not sent'.")
    brand_guidelines = models.JSONField(default=dict, blank=True, help_text="{voice, colours, typography, logo_rules, required_disclosures}")


class Program(BaseModel):
    """Annual / quarterly / monthly marketing plans and programmes that group campaigns."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    kind = models.CharField(max_length=10, choices=[("annual", "Annual plan"), ("quarterly", "Quarterly plan"), ("monthly", "Monthly plan"), ("program", "Programme")])
    name = models.CharField(max_length=200)
    objective = models.TextField(blank=True)
    business_objective = models.CharField(max_length=200, blank=True)
    parent = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="children")
    starts_on = models.DateField()
    ends_on = models.DateField()
    budget = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    kpis = models.JSONField(default=list, blank=True)
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=16, choices=[("draft", "Draft"), ("pending_approval", "Awaiting approval"), ("approved", "Approved"), ("closed", "Closed")],
                              default="draft")
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-starts_on"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="mkt_program_number_unique")]


class Audience(BaseModel):
    """Who to reach: a CRM segment and / or nested rules (same whitelisted fields as CRM), always minus suppressions and
    without anyone whose consent for the channel is missing or withdrawn."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    name = models.CharField(max_length=150)
    segment = models.ForeignKey("crm.Segment", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    rules = models.JSONField(default=dict, blank=True, help_text='{"op": "and"|"or"|"not", "rules": [{field, op, value} | nested]}')
    suppressions = models.JSONField(default=list, blank=True, help_text="purchased_recently | subscribed | contacted_recently | active_complaint | internal | risk_restricted")
    city = models.CharField(max_length=80, blank=True)
    estimated_size = models.PositiveIntegerField(null=True, blank=True)
    estimated_at = models.DateTimeField(null=True, blank=True)
    sensitive = models.BooleanField(default=False, help_text="Sensitive audiences need campaign approval regardless of budget.")
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="mkt_audience_number_unique")]


class Campaign(BaseModel):
    TYPES = [("awareness", "Brand awareness"), ("launch", "Product / service launch"), ("acquisition", "Customer acquisition"), ("lead_gen", "Lead generation"),
             ("conversion", "Conversion"), ("retention", "Retention"), ("reactivation", "Reactivation"), ("referral", "Referral"), ("subscription", "Subscription"),
             ("cross_sell", "Cross-selling"), ("upsell", "Upselling"), ("seasonal", "Seasonal / festival"), ("local", "Local marketing"), ("partner", "Partner marketing"),
             ("co_marketing", "Co-marketing"), ("sponsored", "Sponsored marketplace"), ("content", "Content marketing"), ("event", "Event marketing"),
             ("influencer", "Influencer"), ("affiliate", "Affiliate"), ("b2b", "Corporate / B2B")]
    FLOW = {"draft": {"planning", "cancelled"}, "planning": {"pending_approval", "draft", "cancelled"}, "pending_approval": set(),
            "approved": {"scheduled", "active", "planning"}, "scheduled": {"active", "paused", "cancelled"}, "active": {"paused", "completed"},
            "paused": {"active", "completed"}, "completed": {"archived"}, "archived": set(), "cancelled": set(), "rejected": {"planning"}}

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    name = models.CharField(max_length=200)
    kind = models.CharField(max_length=14, choices=TYPES)
    objective = models.CharField(max_length=300)
    program = models.ForeignKey(Program, on_delete=models.SET_NULL, null=True, blank=True, related_name="campaigns")
    brief = models.JSONField(default=dict, blank=True, help_text="business_problem, insight, key_message, cta, creative_requirements, legal_requirements, tracking")
    audience = models.ForeignKey(Audience, on_delete=models.PROTECT, null=True, blank=True, related_name="campaigns")
    channels = models.JSONField(default=list)
    service = models.CharField(max_length=40, blank=True, help_text="Click service / product line promoted.")
    partner = models.ForeignKey("partners.Partner", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    promotion = models.ForeignKey("sales.Promotion", on_delete=models.PROTECT, null=True, blank=True, related_name="+",
                                  help_text="Approved Sales promotion the campaign carries (pricing stays in Sales).")
    ad_campaign = models.ForeignKey("discover.AdCampaign", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    location = models.ForeignKey("locations.Location", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    cities = models.JSONField(default=list, blank=True)
    budget = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    click_contribution = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    partner_contribution = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    committed = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    spent = models.DecimalField(max_digits=14, decimal_places=2, default=0, help_text="Reported spend; Finance is the accounting authority.")
    finance_reference = models.CharField(max_length=60, blank=True)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    kpis = models.JSONField(default=list, blank=True)
    utm = models.JSONField(default=dict, blank=True)
    message = models.JSONField(default=dict, blank=True, help_text="{title, body, link_path} for owned channels.")
    content = models.ForeignKey("marketing.Content", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=16, choices=[(k, k.replace("_", " ").capitalize()) for k in FLOW], default="draft")
    emergency_stopped = models.BooleanField(default=False)
    stop_reason = models.CharField(max_length=300, blank=True)
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    launched_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-starts_at"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="mkt_campaign_number_unique")]


class Content(BaseModel):
    """Copy, creatives, brand assets, templates and landing pages. Files live in the central document store. Draft →
    internal review → brand review → legal review (when required) → approved → published; reviewers aren't the author."""
    KINDS = [("copy", "Copy"), ("image", "Image"), ("video", "Video"), ("banner", "Banner"), ("email", "Email"), ("push", "Push"), ("sms", "SMS"),
             ("social", "Social post"), ("landing", "Landing page"), ("template", "Template"), ("logo", "Logo / brand asset")]
    FLOW = {"draft": {"internal_review"}, "internal_review": {"brand_review", "draft"}, "brand_review": {"legal_review", "approved", "draft"},
            "legal_review": {"approved", "draft"}, "approved": {"published", "draft", "retired"}, "published": {"retired"}, "retired": set()}
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=10, choices=KINDS)
    title = models.CharField(max_length=200)
    body = models.TextField(blank=True)
    document_id = models.UUIDField(null=True, blank=True)
    campaign = models.ForeignKey(Campaign, on_delete=models.SET_NULL, null=True, blank=True, related_name="contents")
    is_brand_asset = models.BooleanField(default=False)
    version = models.PositiveSmallIntegerField(default=1)
    tags = models.JSONField(default=list, blank=True)
    usage_rights = models.CharField(max_length=200, blank=True)
    expires_on = models.DateField(null=True, blank=True)
    needs_legal = models.BooleanField(default=False)
    status = models.CharField(max_length=16, choices=[(k, k.replace("_", " ").capitalize()) for k in FLOW], default="draft")
    reviews = models.JSONField(default=list, blank=True, help_text="[{stage, by, decision, note, at}]")
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    publish_on = models.DateTimeField(null=True, blank=True)
    channel = models.CharField(max_length=12, choices=CHANNELS, blank=True)

    class Meta:
        ordering = ["-created_at"]


class Journey(BaseModel):
    """Event-driven journeys: trigger → conditions / waits / sends → goal / exit. Versioned; runs are idempotent."""
    TRIGGERS = [("customer_registered", "Customer registered"), ("first_order", "First order"), ("order_completed", "Order completed"),
                ("customer_inactive", "Customer inactive (days)"), ("cart_abandoned", "Cart abandoned"), ("subscription_started", "Subscription started"),
                ("subscription_expiring", "Subscription expiring"), ("review_submitted", "Review submitted"), ("referral_completed", "Referral completed")]
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    name = models.CharField(max_length=150)
    trigger = models.CharField(max_length=24, choices=TRIGGERS)
    trigger_config = models.JSONField(default=dict, blank=True, help_text="{days: 30} for inactivity, {hours: 2} for cart abandonment …")
    steps = models.JSONField(default=list, help_text="[{type: wait|condition|send|goal|exit, hours, field/op/value, channel, title, body, link_path}]")
    goal = models.CharField(max_length=120, blank=True, help_text="e.g. 'order placed' — reaching it exits the journey.")
    campaign = models.ForeignKey(Campaign, on_delete=models.SET_NULL, null=True, blank=True, related_name="journeys")
    version = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(max_length=10, choices=[("draft", "Draft"), ("active", "Active"), ("paused", "Paused"), ("retired", "Retired")], default="draft")
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")


class JourneyRun(BaseModel):
    journey = models.ForeignKey(Journey, on_delete=models.CASCADE, related_name="runs")
    customer = models.ForeignKey("customers.CustomerProfile", on_delete=models.CASCADE, related_name="+")
    step = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=10, choices=[("running", "Running"), ("waiting", "Waiting"), ("goal", "Goal reached"), ("exited", "Exited"),
                                                      ("failed", "Failed")], default="running")
    next_at = models.DateTimeField(null=True, blank=True)
    history = models.JSONField(default=list, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["journey", "customer"], condition=Q(status__in=["running", "waiting"]), name="mkt_run_once_active")]


class Send(BaseModel):
    """One message to one customer on one channel. Unique per campaign / journey step, so duplicate events never resend.
    Suppressed sends keep their reason (consent, cap, quiet hours, suppression rule)."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    campaign = models.ForeignKey(Campaign, on_delete=models.CASCADE, null=True, blank=True, related_name="sends")
    journey = models.ForeignKey(Journey, on_delete=models.CASCADE, null=True, blank=True, related_name="sends")
    step_key = models.CharField(max_length=20, blank=True)
    variant = models.CharField(max_length=10, blank=True)
    customer = models.ForeignKey("customers.CustomerProfile", on_delete=models.CASCADE, related_name="+")
    channel = models.CharField(max_length=12, choices=CHANNELS)
    status = models.CharField(max_length=12, choices=[("sent", "Sent"), ("suppressed", "Suppressed"), ("not_sent", "Not sent (channel not configured)"),
                                                      ("failed", "Failed")])
    reason = models.CharField(max_length=120, blank=True)
    notification_id = models.UUIDField(null=True, blank=True)
    clicked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["campaign", "customer", "channel"], condition=Q(campaign__isnull=False), name="mkt_send_once_campaign"),
                       models.UniqueConstraint(fields=["journey", "step_key", "customer"], condition=Q(journey__isnull=False), name="mkt_send_once_journey")]
        indexes = [models.Index(fields=["customer", "-created_at"], name="mkt_send_customer_idx")]


class Touchpoint(BaseModel):
    """Marketing touch for attribution (impression / click / lead / conversion). Conversions reference the order — the
    value is the order's transaction value, never Click revenue."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    campaign = models.ForeignKey(Campaign, on_delete=models.CASCADE, related_name="touchpoints")
    customer = models.ForeignKey("customers.CustomerProfile", on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    kind = models.CharField(max_length=10, choices=[("impression", "Impression"), ("click", "Click"), ("lead", "Lead"), ("signup", "Registration"),
                                                    ("conversion", "Conversion")])
    channel = models.CharField(max_length=12, choices=CHANNELS, blank=True)
    collaborator = models.ForeignKey("marketing.Collaborator", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    order = models.ForeignKey("orders.Order", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    value = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    occurred_at = models.DateTimeField()
    dedupe_key = models.CharField(max_length=80, blank=True)

    class Meta:
        ordering = ["occurred_at"]
        constraints = [models.UniqueConstraint(fields=["campaign", "dedupe_key"], condition=~Q(dedupe_key=""), name="mkt_touch_dedupe")]
        indexes = [models.Index(fields=["customer", "occurred_at"], name="mkt_touch_customer_idx")]


class Experiment(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    campaign = models.ForeignKey(Campaign, on_delete=models.CASCADE, related_name="experiments")
    name = models.CharField(max_length=150)
    tests = models.CharField(max_length=20, choices=[("creative", "Creative"), ("copy", "Copy"), ("offer", "Offer"), ("subject", "Subject line"), ("cta", "CTA"),
                                                     ("landing", "Landing page"), ("push", "Push message")])
    variants = models.JSONField(default=list, help_text="[{key: A, title, body, weight}]")
    metric = models.CharField(max_length=12, choices=[("click", "Click rate"), ("conversion", "Conversion rate")], default="conversion")
    status = models.CharField(max_length=16, choices=[("draft", "Draft"), ("running", "Running"), ("concluded", "Concluded"), ("winner_pending", "Winner awaiting approval"),
                                                      ("deployed", "Winner deployed")], default="draft")
    winner = models.CharField(max_length=10, blank=True)
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")


class Collaborator(BaseModel):
    """Affiliates and influencers. Contracts stay in Legal, payouts in Finance — this holds tracking and deliverables."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=10, choices=[("affiliate", "Affiliate"), ("influencer", "Influencer")])
    name = models.CharField(max_length=150)
    platform = models.CharField(max_length=60, blank=True)
    code = models.CharField(max_length=30, help_text="Tracking code / affiliate ID.")
    contract_reference = models.CharField(max_length=80, blank=True)
    commission_rule = models.CharField(max_length=200, blank=True, help_text="Description; Finance calculates and pays.")
    deliverables = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=10, choices=[("active", "Active"), ("paused", "Paused"), ("ended", "Ended")], default="active")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="mkt_collab_code_unique")]


class LeadForm(BaseModel):
    """Lead capture for a campaign. Submissions become Sales leads (Sales owns progression; Marketing owns attribution)."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    slug = models.SlugField(max_length=60)
    title = models.CharField(max_length=150)
    campaign = models.ForeignKey(Campaign, on_delete=models.CASCADE, related_name="forms")
    consent_text = models.CharField(max_length=300)
    lead_type = models.CharField(max_length=10, default="b2b")
    is_active = models.BooleanField(default=True)
    submissions = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "slug"], name="mkt_form_slug_unique")]


class MarketingEvent(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    name = models.CharField(max_length=150)
    kind = models.CharField(max_length=12, choices=[("launch", "Launch"), ("community", "Community"), ("business", "Business"), ("partner", "Partner"), ("webinar", "Webinar"),
                                                    ("workshop", "Workshop"), ("promotion", "Promotion")])
    campaign = models.ForeignKey(Campaign, on_delete=models.SET_NULL, null=True, blank=True, related_name="events")
    location = models.ForeignKey("locations.Location", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    starts_at = models.DateTimeField()
    registrations = models.PositiveIntegerField(default=0)
    attendance = models.PositiveIntegerField(null=True, blank=True)
    leads = models.PositiveIntegerField(default=0)
    cost_reference = models.CharField(max_length=80, blank=True)


class AbuseFlag(BaseModel):
    """Fake leads, click manipulation, referral / coupon abuse, artificial conversions, affiliate anomalies, spend spikes.
    A flag opens an investigation; it never accuses anyone by itself."""
    KINDS = [("fake_leads", "Fake leads"), ("click_fraud", "Click manipulation"), ("referral_abuse", "Referral abuse"), ("coupon_abuse", "Coupon abuse"),
             ("artificial_conversions", "Artificial conversions"), ("affiliate", "Suspicious affiliate activity"), ("spend_spike", "Unusual advertising spend"),
             ("fake_engagement", "Fake engagement")]
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=22, choices=KINDS)
    subject = models.CharField(max_length=200)
    evidence = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=14, choices=[("open", "Open"), ("investigating", "Investigating"), ("dismissed", "Dismissed"), ("confirmed", "Confirmed")],
                              default="open")
    resolution = models.CharField(max_length=300, blank=True)
    campaign = models.ForeignKey(Campaign, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "kind", "subject"], condition=Q(status__in=["open", "investigating"]), name="mkt_flag_open_unique")]
