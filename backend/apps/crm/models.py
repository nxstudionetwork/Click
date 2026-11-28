"""Module 10 — Customer / CRM: the relationship layer. It never copies identity (users / customers.CustomerProfile),
orders, bookings, payments, support tickets, sales records or money — it reads them for Customer 360 and adds only what a
relationship needs: interactions, segments, explainable health, lifecycle, retention and win-back, feedback, consent
history and privacy requests, duplicate review with approved merge links, and account plans for business customers."""

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import BaseModel
from apps.organization.models import Organization, OrgUnit

USER = settings.AUTH_USER_MODEL
CUSTOMER = "customers.CustomerProfile"

CHANNELS = [("call", "Call"), ("email", "Email"), ("chat", "Chat"), ("whatsapp", "WhatsApp"), ("sms", "SMS"), ("visit", "Visit"), ("app", "In-app"),
            ("meeting", "Meeting"), ("social", "Social"), ("other", "Other")]


class CrmPolicy(BaseModel):
    """Lifecycle and health thresholds (one per organization). Business configuration, not code."""
    organization = models.OneToOneField(Organization, on_delete=models.CASCADE, related_name="crm_policy")
    new_days = models.PositiveSmallIntegerField(default=30, help_text="A customer whose first order is this recent is New.")
    at_risk_days = models.PositiveSmallIntegerField(default=45, help_text="No order for this long → At risk.")
    churned_days = models.PositiveSmallIntegerField(default=120, help_text="No order for this long → Churned.")
    loyal_orders = models.PositiveSmallIntegerField(default=5, help_text="Orders in the last 180 days to count as Loyal.")
    health_weights = models.JSONField(default=dict, blank=True)
    export_max_rows = models.PositiveIntegerField(default=5000)
    privacy_due_days = models.PositiveSmallIntegerField(default=30)


class Interaction(BaseModel):
    """A conversation or touchpoint with a customer or business account. Support tickets and sales activities stay in
    their modules and appear in the 360 timeline alongside these."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    customer = models.ForeignKey(CUSTOMER, on_delete=models.CASCADE, null=True, blank=True, related_name="crm_interactions")
    account = models.ForeignKey("sales.Account", on_delete=models.CASCADE, null=True, blank=True, related_name="crm_interactions")
    channel = models.CharField(max_length=10, choices=CHANNELS)
    direction = models.CharField(max_length=8, choices=[("inbound", "Inbound"), ("outbound", "Outbound")], default="outbound")
    subject = models.CharField(max_length=200)
    summary = models.TextField(blank=True)
    outcome = models.CharField(max_length=300, blank=True)
    sentiment = models.CharField(max_length=8, choices=[("positive", "Positive"), ("neutral", "Neutral"), ("negative", "Negative")], blank=True)
    occurred_at = models.DateTimeField()
    follow_up_at = models.DateTimeField(null=True, blank=True)
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-occurred_at"]
        indexes = [models.Index(fields=["customer", "-occurred_at"], name="crm_inter_customer_idx")]


class Segment(BaseModel):
    """Static (hand-picked members) or dynamic (whitelisted rules evaluated on the database, recomputed on demand)."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=150)
    kind = models.CharField(max_length=8, choices=[("static", "Static"), ("dynamic", "Dynamic")])
    purpose = models.CharField(max_length=300, blank=True, help_text="Why this segment exists (marketing use needs consent).")
    rules = models.JSONField(default=list, blank=True, help_text="[{field, op, value}] — fields from crm.segments.FIELDS.")
    match = models.CharField(max_length=3, choices=[("all", "All rules"), ("any", "Any rule")], default="all")
    size = models.PositiveIntegerField(default=0)
    computed_at = models.DateTimeField(null=True, blank=True)
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="crm_segment_code_unique")]


class SegmentMember(BaseModel):
    segment = models.ForeignKey(Segment, on_delete=models.CASCADE, related_name="members")
    customer = models.ForeignKey(CUSTOMER, on_delete=models.CASCADE, related_name="+")
    added_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["segment", "customer"], name="crm_segment_member_unique")]


class CustomerHealth(BaseModel):
    """Latest explainable health score and lifecycle stage. Every point has a factor, a reason and its data source."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    customer = models.OneToOneField(CUSTOMER, on_delete=models.CASCADE, related_name="crm_health")
    score = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Blank when there is not enough data.")
    band = models.CharField(max_length=10, choices=[("healthy", "Healthy"), ("stable", "Stable"), ("attention", "Attention needed"), ("at_risk", "At risk"),
                                                    ("critical", "Critical"), ("unknown", "Not enough data")], default="unknown")
    score_version = models.CharField(max_length=10, default="v2", help_text="Scoring definition used (crm.core.SCORE_DEFINITION).")
    status = models.CharField(max_length=12, choices=[("active", "Active"), ("inactive", "Inactive"), ("suspended", "Suspended"), ("restricted", "Restricted"),
                                                      ("deactivated", "Deactivated")], default="active",
                              help_text="Relationship status (not the login account). Changed only with a reason; audited.")
    status_reason = models.CharField(max_length=300, blank=True)
    lifecycle = models.CharField(max_length=12, choices=[("prospect", "Prospect"), ("new", "New"), ("active", "Active"), ("loyal", "Loyal"), ("at_risk", "At risk"),
                                                         ("churned", "Churned"), ("reactivated", "Reactivated")], default="prospect")
    previous_lifecycle = models.CharField(max_length=12, blank=True)
    factors = models.JSONField(default=list, blank=True)
    lifetime_value = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    orders_count = models.PositiveIntegerField(default=0)
    last_activity_at = models.DateTimeField(null=True, blank=True)
    computed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["organization", "lifecycle"], name="crm_health_lifecycle_idx"),
                   models.Index(fields=["organization", "band"], name="crm_health_band_idx")]


class RetentionCase(BaseModel):
    """A save / win-back effort. An offer is referenced (Sales promotions), never invented here."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    customer = models.ForeignKey(CUSTOMER, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    account = models.ForeignKey("sales.Account", on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    kind = models.CharField(max_length=10, choices=[("save", "Save (at risk)"), ("winback", "Win-back (churned)"), ("renewal", "Renewal")])
    reason = models.CharField(max_length=300)
    status = models.CharField(max_length=10, choices=[("open", "Open"), ("contacted", "Contacted"), ("retained", "Retained / won back"), ("lost", "Lost"),
                                                      ("closed", "Closed")], default="open")
    offer = models.ForeignKey("sales.Promotion", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    outcome = models.CharField(max_length=300, blank=True)
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["organization", "customer", "kind"], condition=Q(status__in=["open", "contacted"]),
                                               name="crm_retention_open_unique")]


class Feedback(BaseModel):
    """Voice of the customer recorded by staff or surveys. App ratings and reviews are read from their own modules."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    customer = models.ForeignKey(CUSTOMER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    account = models.ForeignKey("sales.Account", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    source = models.CharField(max_length=10, choices=[("nps", "NPS survey"), ("csat", "CSAT"), ("survey", "Survey"), ("call", "Call"), ("social", "Social"),
                                                      ("email", "Email"), ("visit", "Visit"), ("other", "Other")])
    score = models.SmallIntegerField(null=True, blank=True, help_text="NPS 0–10 or CSAT 1–5.")
    comment = models.TextField(blank=True)
    topics = models.JSONField(default=list, blank=True)
    sentiment = models.CharField(max_length=8, blank=True)
    order_number = models.CharField(max_length=20, blank=True)
    status = models.CharField(max_length=10, choices=[("new", "New"), ("reviewed", "Reviewed"), ("actioned", "Actioned"), ("closed", "Closed")], default="new")
    response = models.TextField(blank=True)
    routed_ticket = models.CharField(max_length=20, blank=True, help_text="Support ticket reference when a complaint was routed to Customer Support.")
    recorded_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-created_at"]


class ConsentRecord(BaseModel):
    """Append-only consent history per purpose. The current state is the latest record per purpose."""
    PURPOSES = [("marketing_email", "Marketing email"), ("marketing_sms", "Marketing SMS"), ("marketing_whatsapp", "Marketing WhatsApp"),
                ("marketing_push", "Marketing push"), ("personalization", "Personalisation"), ("profiling", "Segmentation / profiling"),
                ("data_sharing", "Sharing with partners"), ("calls", "Sales / service calls")]
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    customer = models.ForeignKey(CUSTOMER, on_delete=models.CASCADE, related_name="crm_consents")
    purpose = models.CharField(max_length=20, choices=PURPOSES)
    granted = models.BooleanField()
    source = models.CharField(max_length=12, choices=[("app", "Customer app"), ("staff", "Recorded by staff"), ("import", "Import"), ("web", "Website")])
    evidence = models.CharField(max_length=300, blank=True, help_text="How consent was given or withdrawn (call reference, form, message).")
    recorded_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["customer", "purpose", "-created_at"], name="crm_consent_latest_idx")]


class PrivacyRequest(BaseModel):
    """Data-subject requests (access, export, correction, deletion, restriction). CRM tracks them to the deadline; the
    owning modules (Identity, Orders, Finance retention rules) execute — nothing is deleted from here."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    customer = models.ForeignKey(CUSTOMER, on_delete=models.PROTECT, related_name="+")
    kind = models.CharField(max_length=12, choices=[("access", "Access"), ("export", "Data export"), ("correction", "Correction"), ("deletion", "Deletion"),
                                                    ("restriction", "Restrict processing"), ("objection", "Objection")])
    details = models.TextField(blank=True)
    status = models.CharField(max_length=12, choices=[("received", "Received"), ("verifying", "Verifying identity"), ("in_progress", "In progress"),
                                                      ("completed", "Completed"), ("rejected", "Rejected")], default="received")
    due_on = models.DateField()
    resolution = models.TextField(blank=True)
    handled_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    received_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["due_on"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="crm_privacy_number_unique")]


class DuplicateCandidate(BaseModel):
    """Two customer profiles that may be the same person. Merging needs approval and creates a link — identities, orders
    and payments are never rewritten or deleted."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    primary = models.ForeignKey(CUSTOMER, on_delete=models.CASCADE, related_name="+")
    secondary = models.ForeignKey(CUSTOMER, on_delete=models.CASCADE, related_name="+")
    reasons = models.JSONField(default=list)
    confidence = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=16, choices=[("open", "Open"), ("pending_approval", "Merge awaiting approval"), ("merged", "Merged (linked)"),
                                                      ("not_duplicate", "Not a duplicate"), ("declined", "Merge declined")], default="open")
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    reviewed_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-confidence"]
        constraints = [models.UniqueConstraint(fields=["primary", "secondary"], name="crm_duplicate_pair_unique")]


class CustomerLink(BaseModel):
    """Result of an approved merge: the secondary profile is shown under the primary in CRM. Reversible."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    primary = models.ForeignKey(CUSTOMER, on_delete=models.CASCADE, related_name="crm_linked")
    secondary = models.OneToOneField(CUSTOMER, on_delete=models.CASCADE, related_name="crm_merged_into")
    candidate = models.ForeignKey(DuplicateCandidate, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    is_active = models.BooleanField(default=True)


class AccountPlan(BaseModel):
    """Customer success / account plan for a business account."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    account = models.ForeignKey("sales.Account", on_delete=models.CASCADE, related_name="crm_plans")
    title = models.CharField(max_length=200)
    objectives = models.JSONField(default=list, blank=True, help_text="[{text, status, due}]")
    stakeholders = models.JSONField(default=list, blank=True, help_text="Contact ids from the organization record.")
    risks = models.TextField(blank=True)
    health = models.CharField(max_length=10, choices=[("green", "On track"), ("amber", "Needs attention"), ("red", "At risk")], default="green")
    renewal_on = models.DateField(null=True, blank=True)
    next_review_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=[("active", "Active"), ("closed", "Closed")], default="active")
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["next_review_on"]


class CrmTask(BaseModel):
    """Follow-ups, reviews, renewals, risk reviews and service-recovery tasks owned by a person."""
    KINDS = [("follow_up", "Follow-up"), ("review", "Customer review"), ("renewal", "Renewal reminder"), ("risk_review", "Risk review"),
             ("account_review", "Account review"), ("feedback", "Feedback follow-up"), ("recovery", "Service recovery"), ("onboarding", "Onboarding")]
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=14, choices=KINDS)
    title = models.CharField(max_length=200)
    customer = models.ForeignKey(CUSTOMER, on_delete=models.CASCADE, null=True, blank=True, related_name="crm_tasks")
    account = models.ForeignKey("sales.Account", on_delete=models.CASCADE, null=True, blank=True, related_name="crm_tasks")
    related_type = models.CharField(max_length=40, blank=True)
    related_id = models.CharField(max_length=64, blank=True)
    due_at = models.DateTimeField()
    priority = models.CharField(max_length=6, choices=[("low", "Low"), ("medium", "Medium"), ("high", "High")], default="medium")
    status = models.CharField(max_length=10, choices=[("open", "Open"), ("done", "Done"), ("cancelled", "Cancelled")], default="open")
    outcome = models.CharField(max_length=300, blank=True)
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    done_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["due_at"]
        indexes = [models.Index(fields=["organization", "status", "due_at"], name="crm_task_due_idx")]


class CrmNote(BaseModel):
    """Notes. Confidential notes are visible only to their author and people with crm.note_confidential.view."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    customer = models.ForeignKey(CUSTOMER, on_delete=models.CASCADE, null=True, blank=True, related_name="crm_notes")
    account = models.ForeignKey("sales.Account", on_delete=models.CASCADE, null=True, blank=True, related_name="crm_notes")
    body = models.TextField()
    category = models.CharField(max_length=20, blank=True)
    confidentiality = models.CharField(max_length=12, choices=[("normal", "Normal"), ("confidential", "Confidential")], default="normal")
    related_type = models.CharField(max_length=40, blank=True)
    related_id = models.CharField(max_length=64, blank=True)
    author = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-created_at"]


class AccountOwner(BaseModel):
    """Who owns a managed relationship. A change ends the old assignment (history kept), never overwrites it."""
    ROLES = [("primary", "Primary owner"), ("backup", "Backup owner"), ("sales", "Sales owner"), ("success", "Customer success owner"), ("support", "Support owner")]
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    account = models.ForeignKey("sales.Account", on_delete=models.CASCADE, null=True, blank=True, related_name="crm_owners")
    customer = models.ForeignKey(CUSTOMER, on_delete=models.CASCADE, null=True, blank=True, related_name="crm_owners")
    role = models.CharField(max_length=8, choices=ROLES)
    user = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    starts_on = models.DateField()
    ends_on = models.DateField(null=True, blank=True)
    assigned_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    reason = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-starts_on"]
