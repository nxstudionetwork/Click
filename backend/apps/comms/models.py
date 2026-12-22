"""
Communications records (Module 21). Communications owns conversations, messages, meetings, formal correspondence,
communication templates, broadcasts, channel configuration and delivery tracking. It does *not* own:

  notifications        system alerts stay `workspace.WorkNotification` via `notify()` (in-app delivery uses it)
  announcements        the announcement itself stays `workspace.Announcement` / `AnnouncementAck`; this module adds the
                       governed lifecycle (draft → approval → published), levels, emergency handling and delivery stats
  marketing & consent  campaigns and marketing consent stay in Marketing / CRM (`crm.ConsentRecord`); bulk sending here is
                       for operational, service, internal and emergency communication only
  support cases, CRM   cases and customer history stay there; conversations reference those records
  documents            authoritative documents stay in Documents & Knowledge; messages and meetings reference them

  CommsSettings       rate limits, bulk thresholds, edit window, retention, quiet hours
  ChannelProvider     configurable delivery channels (in-app, email, SMS, WhatsApp, push, webhook) — no provider hard-coded
  Conversation / Participant / Message / Reaction / MessageReport   direct, group and team-channel messaging with threads,
                      internal notes, participant-level access, moderation and legal hold
  Meeting             meetings with agenda, notes, decisions and action items (→ tasks), notes filed to Documents
  Correspondence      formal letters and notices with approval before sending
  CommTemplate        versioned, approved templates with safe declared variables
  Broadcast           controlled bulk communication (audience, purpose, approval, rate limits)
  Delivery            per-recipient delivery with normalized status, failure reason and retries (never claims delivery a
                      provider didn't confirm)
  AnnouncementControl lifecycle, level and approval for a workspace.Announcement
  CommPreference      a person's channel preferences, digest and quiet hours (preference ≠ consent ≠ mandatory)
  CommsEvent          register history
"""

from django.conf import settings
from django.db import models

from apps.core.models import BaseModel
from apps.organization.models import Organization

USER = settings.AUTH_USER_MODEL
CHANNELS = [("in_app", "In-app"), ("email", "Email"), ("sms", "SMS"), ("whatsapp", "WhatsApp"), ("push", "Push"), ("webhook", "Webhook")]
COMM_TYPES = [("internal", "Internal update"), ("operational", "Operational notice"), ("service", "Service / transactional"), ("emergency", "Emergency"),
              ("security", "Security")]
DELIVERY = [("queued", "Queued"), ("sent", "Sent (submitted)"), ("delivered", "Delivered"), ("read", "Read"), ("failed", "Failed"), ("bounced", "Bounced"),
            ("rejected", "Rejected"), ("expired", "Expired"), ("cancelled", "Cancelled")]
FAILURES = [("invalid_address", "Invalid address"), ("blocked_recipient", "Blocked recipient"), ("provider_failure", "Provider failure"),
            ("rate_limit", "Rate limit"), ("network_error", "Network error"), ("invalid_template", "Invalid template"), ("missing_variable", "Missing variable"),
            ("policy_restriction", "Policy restriction"), ("provider_not_configured", "Channel not configured"), ("no_consent", "No consent")]


def _org():
    return models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")


def _user(**kw):
    return models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", **kw)


def _approval():
    return models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")


class CommsSettings(BaseModel):
    organization = models.OneToOneField(Organization, on_delete=models.CASCADE, related_name="comms_settings")
    messages_per_minute = models.PositiveSmallIntegerField(default=30, help_text="Per person, across conversations.")
    bulk_approval_threshold = models.PositiveIntegerField(default=50, help_text="Broadcasts to more people than this need approval.")
    max_broadcast_recipients = models.PositiveIntegerField(default=5000)
    org_sends_per_hour = models.PositiveIntegerField(default=20000, help_text="Organization-wide delivery ceiling.")
    edit_window_minutes = models.PositiveSmallIntegerField(default=15)
    message_retention_days = models.PositiveIntegerField(null=True, blank=True, help_text="Blank = keep. Set to your policy; legal holds override.")
    quiet_start = models.TimeField(null=True, blank=True)
    quiet_end = models.TimeField(null=True, blank=True)
    allow_external_participants = models.BooleanField(default=True)
    retry_limit = models.PositiveSmallIntegerField(default=3)


class ChannelProvider(BaseModel):
    organization = _org()
    channel = models.CharField(max_length=10, choices=CHANNELS)
    name = models.CharField(max_length=80)
    provider = models.CharField(max_length=60, blank=True, help_text="e.g. Django email backend, an SMS gateway, WhatsApp Business.")
    credentials_ref = models.CharField(max_length=80, blank=True, help_text="Name of the server setting / secret holding credentials. Never the secret.")
    status = models.CharField(max_length=16, default="not_configured", choices=[("not_configured", "Not configured"), ("active", "Active"),
                                                                                ("degraded", "Degraded"), ("down", "Down"), ("disabled", "Disabled")])
    delivery_receipts = models.BooleanField(default=False, help_text="Provider confirms delivery (otherwise only submission).")
    read_receipts = models.BooleanField(default=False)
    rate_per_minute = models.PositiveIntegerField(default=600)
    external = models.BooleanField(default=False, help_text="Reaches people outside Business OS.")
    priority = models.PositiveSmallIntegerField(default=10, help_text="Lower = preferred when several providers serve a channel.")
    notes = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["channel", "priority"]

    def __str__(self):
        return f"{self.get_channel_display()} · {self.name}"


class Conversation(BaseModel):
    KINDS = [("direct", "Direct message"), ("group", "Group conversation"), ("channel", "Team channel")]
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    kind = models.CharField(max_length=10, choices=KINDS, default="group")
    name = models.CharField(max_length=120, blank=True)
    topic = models.CharField(max_length=300, blank=True)
    visibility = models.CharField(max_length=12, default="private", choices=[("open", "Open to the organization"), ("private", "Members only"),
                                                                             ("restricted", "Restricted (confidential)")])
    department = models.ForeignKey("organization.Department", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    context = models.JSONField(default=dict, blank=True, help_text='Business record this conversation is about: {"type", "id", "label"}.')
    owner = _user()
    posting = models.CharField(max_length=12, default="members", choices=[("members", "All members"), ("moderators", "Owners & moderators only")])
    has_external = models.BooleanField(default=False)
    legal_hold = models.BooleanField(default=False)
    legal_hold_reason = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=10, default="active", choices=[("active", "Active"), ("archived", "Archived")])
    last_message_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-last_message_at", "-created_at"]

    def __str__(self):
        return self.name or self.number


class Participant(BaseModel):
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="participants")
    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    role = models.CharField(max_length=10, default="member", choices=[("owner", "Owner"), ("moderator", "Moderator"), ("member", "Member"),
                                                                      ("external", "External participant")])
    added_by = _user()
    left_at = models.DateTimeField(null=True, blank=True)
    removed_by = _user()
    muted = models.BooleanField(default=False)
    last_read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["conversation", "user"], name="comms_participant_unique")]


class Message(BaseModel):
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    author = _user()
    kind = models.CharField(max_length=10, default="message", choices=[("message", "Message"), ("note", "Internal note"), ("system", "System")])
    body = models.TextField(max_length=8000)
    parent = models.ForeignKey("self", on_delete=models.CASCADE, null=True, blank=True, related_name="replies")
    mentions = models.JSONField(default=list, blank=True)
    document = models.ForeignKey("knowledge.LibraryDocument", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                                 help_text="Reference to an authoritative document (it stays in Documents & Knowledge).")
    edited_at = models.DateTimeField(null=True, blank=True)
    edits = models.JSONField(default=list, blank=True, help_text="Earlier versions — edits never silently replace history.")
    retracted_at = models.DateTimeField(null=True, blank=True)
    retracted_by = _user()
    hidden = models.BooleanField(default=False, help_text="Hidden by a moderator (kept for audit).")
    flags = models.JSONField(default=list, blank=True, help_text="Safety flags: suspicious link, sensitive data …")
    ai_assisted = models.BooleanField(default=False)

    class Meta:
        ordering = ["created_at"]
        indexes = [models.Index(fields=["conversation", "created_at"], name="comms_msg_conv")]


class Reaction(BaseModel):
    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="reactions")
    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    emoji = models.CharField(max_length=8)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["message", "user", "emoji"], name="comms_reaction_unique")]


class MessageReport(BaseModel):
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="reports")
    reporter = _user()
    reason = models.CharField(max_length=16, choices=[("spam", "Spam"), ("harassment", "Harassment"), ("phishing", "Phishing / malicious link"),
                                                      ("sensitive", "Sensitive data shared"), ("other", "Other")])
    comment = models.TextField(blank=True)
    status = models.CharField(max_length=10, default="open", choices=[("open", "Open"), ("actioned", "Actioned"), ("dismissed", "Dismissed")])
    handled_by = _user()
    resolution = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]


class Meeting(BaseModel):
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    title = models.CharField(max_length=200)
    organizer = _user()
    participants = models.ManyToManyField(USER, blank=True, related_name="+")
    external_participants = models.CharField(max_length=500, blank=True, help_text="Names / organizations of external attendees.")
    agenda = models.TextField(blank=True)
    location = models.CharField(max_length=160, blank=True)
    virtual_link = models.URLField(blank=True)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField(null=True, blank=True)
    recurrence = models.CharField(max_length=10, default="none", choices=[("none", "Does not repeat"), ("daily", "Daily"), ("weekly", "Weekly"),
                                                                          ("monthly", "Monthly")])
    status = models.CharField(max_length=12, default="scheduled", choices=[("scheduled", "Scheduled"), ("in_progress", "In progress"),
                                                                           ("completed", "Completed"), ("cancelled", "Cancelled")])
    context = models.JSONField(default=dict, blank=True)
    notes = models.TextField(blank=True)
    decisions = models.TextField(blank=True)
    risks = models.TextField(blank=True)
    action_items = models.JSONField(default=list, blank=True, help_text='[{"text", "owner_id", "due", "task_id"}]')
    follow_up_on = models.DateField(null=True, blank=True)
    ai_summary = models.TextField(blank=True)
    ai_summary_reviewed = models.BooleanField(default=False)
    conversation = models.ForeignKey(Conversation, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    notes_document = models.ForeignKey("knowledge.LibraryDocument", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    reminder_sent = models.BooleanField(default=False)

    class Meta:
        ordering = ["-starts_at"]


class CommTemplate(BaseModel):
    PURPOSES = [(p, p.replace("_", " ").capitalize()) for p in ("welcome", "onboarding", "appointment", "order_update", "payment_confirmation",
                                                                 "support_response", "partner_onboarding", "supplier", "meeting_invitation",
                                                                 "project_update", "policy_announcement", "emergency", "other")]
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    name = models.CharField(max_length=120)
    purpose = models.CharField(max_length=24, choices=PURPOSES, default="other")
    channel = models.CharField(max_length=10, choices=CHANNELS, default="in_app")
    language = models.CharField(max_length=10, default="en")
    translation_of = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="translations")
    subject = models.CharField(max_length=200, blank=True)
    body = models.TextField()
    variables = models.JSONField(default=list, blank=True, help_text="Declared variables from the safe list.")
    owner = _user()
    version = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(max_length=10, default="draft", choices=[("draft", "Draft"), ("review", "In review"), ("approved", "Approved"),
                                                                       ("retired", "Retired")])
    approval = _approval()

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.get_channel_display()}, {self.language})"


class Correspondence(BaseModel):
    KINDS = [("customer_letter", "Customer letter"), ("supplier", "Supplier communication"), ("partner_notice", "Partner notice"),
             ("legal", "Legal correspondence"), ("business_letter", "Business letter"), ("official_response", "Official response"),
             ("internal_notice", "Internal notice")]
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    kind = models.CharField(max_length=20, choices=KINDS, default="business_letter")
    direction = models.CharField(max_length=10, default="outgoing", choices=[("outgoing", "Outgoing"), ("incoming", "Incoming")])
    subject = models.CharField(max_length=200)
    body = models.TextField(blank=True)
    recipient_name = models.CharField(max_length=160, blank=True)
    recipient_address = models.CharField(max_length=200, blank=True, help_text="Email or postal address of the external party.")
    channel = models.CharField(max_length=10, choices=CHANNELS, default="email")
    related = models.JSONField(default=dict, blank=True)
    owner = _user()
    classification = models.CharField(max_length=20, default="internal", choices=[("internal", "Internal"), ("confidential", "Confidential"),
                                                                                  ("restricted", "Restricted")])
    response_required = models.BooleanField(default=False)
    due_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=12, default="draft", choices=[("draft", "Draft"), ("review", "In review"), ("approved", "Approved"),
                                                                       ("sent", "Sent"), ("received", "Received"), ("responded", "Responded"),
                                                                       ("closed", "Closed"), ("cancelled", "Cancelled")])
    approval = _approval()
    template = models.ForeignKey(CommTemplate, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    document = models.ForeignKey("knowledge.LibraryDocument", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    sent_at = models.DateTimeField(null=True, blank=True)
    responded_at = models.DateTimeField(null=True, blank=True)
    in_reply_to = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-created_at"]


class Broadcast(BaseModel):
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    title = models.CharField(max_length=200)
    purpose = models.CharField(max_length=300)
    comm_type = models.CharField(max_length=12, choices=COMM_TYPES, default="internal")
    audience = models.JSONField(default=dict, blank=True, help_text='{} = everyone; {"roles": [], "departments": [], "units": []}')
    channels = models.JSONField(default=list, blank=True)
    template = models.ForeignKey(CommTemplate, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    body = models.TextField(blank=True)
    scheduled_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=12, default="draft", choices=[("draft", "Draft"), ("review", "In review"), ("approved", "Approved"),
                                                                       ("scheduled", "Scheduled"), ("sending", "Sending"), ("sent", "Sent"),
                                                                       ("cancelled", "Cancelled")])
    approval = _approval()
    sender = _user()
    recipient_count = models.PositiveIntegerField(default=0)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class AnnouncementControl(BaseModel):
    LEVELS = [("organization", "Organization"), ("business_unit", "Business unit"), ("department", "Department"), ("team", "Team"),
              ("location", "Location"), ("project", "Project"), ("emergency", "Emergency")]
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    announcement = models.OneToOneField("workspace.Announcement", on_delete=models.CASCADE, related_name="control")
    level = models.CharField(max_length=14, choices=LEVELS, default="organization")
    status = models.CharField(max_length=12, default="draft", choices=[("draft", "Draft"), ("review", "In review"), ("approved", "Approved"),
                                                                       ("published", "Published"), ("withdrawn", "Withdrawn")])
    channels = models.JSONField(default=list, blank=True)
    approval = _approval()
    publisher = _user()
    published_at = models.DateTimeField(null=True, blank=True)
    incident = models.JSONField(default=dict, blank=True, help_text='Linked incident for emergencies: {"type", "id", "label"}.')
    policy_document = models.ForeignKey("knowledge.LibraryDocument", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    recipients = models.PositiveIntegerField(default=0)


class Delivery(BaseModel):
    organization = _org()
    source_type = models.CharField(max_length=24)
    source_id = models.CharField(max_length=64, db_index=True)
    recipient = models.ForeignKey(USER, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    address = models.CharField(max_length=200, blank=True, help_text="External address (stored masked in lists).")
    channel = models.CharField(max_length=10, choices=CHANNELS)
    status = models.CharField(max_length=10, choices=DELIVERY, default="queued")
    failure = models.CharField(max_length=24, choices=FAILURES, blank=True)
    provider_status = models.CharField(max_length=60, blank=True)
    provider = models.ForeignKey(ChannelProvider, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(null=True, blank=True)
    idempotency_key = models.CharField(max_length=160)
    priority = models.PositiveSmallIntegerField(default=5, help_text="1 = emergency.")
    title = models.CharField(max_length=160, blank=True)
    body = models.TextField(blank=True)
    link = models.CharField(max_length=200, blank=True)
    mandatory = models.BooleanField(default=False, help_text="Emergency / security: overrides ordinary preferences.")
    notification = models.ForeignKey("workspace.WorkNotification", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    sent_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["organization", "idempotency_key"], name="comms_delivery_idem")]
        indexes = [models.Index(fields=["organization", "status"], name="comms_delivery_status"),
                   models.Index(fields=["source_type", "source_id"], name="comms_delivery_source")]


class CommPreference(BaseModel):
    organization = _org()
    user = models.OneToOneField(USER, on_delete=models.CASCADE, related_name="comm_preference")
    email = models.BooleanField(default=True)
    sms = models.BooleanField(default=False)
    push = models.BooleanField(default=True)
    whatsapp = models.BooleanField(default=False)
    digest = models.CharField(max_length=8, default="off", choices=[("off", "Off"), ("daily", "Daily"), ("weekly", "Weekly")])
    quiet_start = models.TimeField(null=True, blank=True)
    quiet_end = models.TimeField(null=True, blank=True)
    language = models.CharField(max_length=10, default="en")


class CommsEvent(BaseModel):
    organization = _org()
    record_type = models.CharField(max_length=40)
    record_id = models.CharField(max_length=64, db_index=True)
    kind = models.CharField(max_length=20)
    from_status = models.CharField(max_length=24, blank=True)
    to_status = models.CharField(max_length=24, blank=True)
    reason = models.TextField(blank=True)
    actor = _user()

    class Meta:
        ordering = ["-created_at"]
