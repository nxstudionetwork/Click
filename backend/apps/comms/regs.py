"""Communications registers (see apps.access.registers): conversations (administration view — content stays with
participants), meetings, formal correspondence, communication templates, broadcasts, governed announcements, delivery
log, channel providers and moderation reports."""

from __future__ import annotations

from apps.access.registers import F, Kind, Registry

from . import core
from .models import (CHANNELS, COMM_TYPES, AnnouncementControl, Broadcast, ChannelProvider, CommsEvent, CommTemplate, Conversation, Correspondence, Delivery,
                     Meeting, MessageReport)

_n = core._n


def ch(model, name):
    return model._meta.get_field(name).choices


def _ev(obj, kind, from_, to, actor, reason):
    core.ev(obj, kind, reason, actor, from_, to)


def _people(ctx):
    from apps.access.models import OSAccount

    return [(str(a.user_id), (a.user.full_name or a.user.email) + ("" if a.kind == "employee" else f" ({a.get_kind_display()})"))
            for a in OSAccount.objects.filter(organization=ctx.organization, status="active", user__is_active=True).select_related("user")
            .order_by("user__full_name")[:800]]


def _templates(ctx):
    return CommTemplate.objects.filter(organization=ctx.organization, status="approved")


def _docs(ctx):
    from apps.knowledge import core as kc

    return kc.docs_for(ctx).filter(status="published")


def _depts(ctx):
    from apps.organization.models import Department

    return Department.objects.filter(organization=ctx.organization).order_by("name")


# ---------------------------------------------------------------------------------------------------------------------
def _conv_detail(ctx, c: Conversation):
    return {"participants": [{"user": _n(p.user), "role": p.get_role_display(), "since": p.created_at.isoformat(),
                              "left": p.left_at.isoformat() if p.left_at else None} for p in c.participants.select_related("user")[:200]],
            "messages": c.messages.count(), "context": c.context, "legalHold": c.legal_hold,
            "note": "Message content is visible to participants. Reviewing it needs the content-review permission and is audited."}


def _conv_visible(ctx, qs):
    return qs if ctx.has("communications.channel.configure") else core.conversations_for(ctx, qs)


CONVERSATIONS = Kind(
    "conversations", "Conversations & channels", Conversation, "communications.channel.view", "communications.channel.configure",
    create_perm="communications.nobody.create", title_field="name",
    desc="Direct messages, group conversations and team channels: members, linked records, legal hold and archive. Start conversations from Messages.",
    fields=[F("name", "Name"), F("topic", "Topic", half=False), F("visibility", "Visibility", "select", options=ch(Conversation, "visibility")),
            F("posting", "Who can post", "select", options=ch(Conversation, "posting")), F("department_id", "Department", "fk", options=_depts),
            F("legal_hold", "Legal hold", "checkbox"), F("legal_hold_reason", "Legal hold reason", half=False)],
    columns=[("kind", "Type", lambda x: x.get_kind_display()), ("visibility", "Visibility", lambda x: x.get_visibility_display()),
             ("members", "Members", lambda x: x.participants.filter(left_at__isnull=True).count()), ("external", "External", lambda x: x.has_external),
             ("hold", "Legal hold", lambda x: x.legal_hold), ("last", "Last message", lambda x: x.last_message_at.isoformat() if x.last_message_at else None)],
    statuses={"active": ["archived"], "archived": ["active"]}, status_perm={"archived": "communications.channel.configure", "active": "communications.channel.configure"},
    reason_on=("archived",), visible=_conv_visible, detail=_conv_detail, filters=("status", "kind", "visibility", "legal_hold"), search=("number", "name", "topic"),
    related=("owner",), ordering=("-last_message_at",), event=_ev)


def _meeting_detail(ctx, m: Meeting):
    return {"participants": [{"id": str(u.pk), "name": _n(u)} for u in m.participants.all()[:100]], "actionItems": m.action_items,
            "aiSummary": m.ai_summary, "aiSummaryReviewed": m.ai_summary_reviewed,
            "notesDocument": {"id": str(m.notes_document_id), "number": m.notes_document.number} if m.notes_document_id else None,
            "canManage": m.organizer_id == ctx.user.pk or ctx.has("communications.meeting.manage"),
            "deliveries": core.delivery_stats("meeting", m.pk)}


MEETINGS = Kind(
    "meetings", "Meetings", Meeting, "communications.meeting.view", "communications.meeting.create", create_perm="communications.meeting.create",
    series="comms_meeting",
    desc="Meetings with agenda, notes, decisions, risks and action items. Action items become tasks; formal minutes are filed to Documents & Knowledge.",
    fields=[F("title", "Title", required=True, half=False), F("starts_at", "Starts", "datetime", required=True), F("ends_at", "Ends", "datetime"),
            F("participants", "Participants", "multiselect", options=_people, half=False),
            F("external_participants", "External attendees", half=False, hint="Names and organizations — they are not given access."),
            F("location", "Location"), F("virtual_link", "Video link"), F("recurrence", "Repeats", "select", options=ch(Meeting, "recurrence")),
            F("agenda", "Agenda", "textarea", half=False), F("notes", "Notes", "textarea", half=False, create=False),
            F("decisions", "Decisions", "textarea", half=False, create=False), F("risks", "Risks & issues", "textarea", half=False, create=False),
            F("action_items", "Action items", "json", half=False, create=False, hint='[{"text": "…", "owner_id": "<participant>", "due": "2026-12-31"}]'),
            F("follow_up_on", "Follow-up date", "date", create=False), F("context", "Related record", "json", half=False, hint='{"type": "…", "id": "…", "label": "…"}')],
    columns=[("starts", "Starts", lambda x: x.starts_at.isoformat()), ("organizer", "Organizer", lambda x: _n(x.organizer)),
             ("people", "People", lambda x: x.participants.count()), ("actions", "Actions", lambda x: len(x.action_items or []))],
    statuses={"scheduled": ["in_progress", "completed", "cancelled"], "in_progress": ["completed", "cancelled"], "completed": [], "cancelled": []},
    reason_on=("cancelled",), defaults=lambda ctx, request, data: {"organizer": request.user}, on_create=core.meeting_created, after=core.meeting_after,
    visible=lambda ctx, qs: core.meetings_for(ctx, qs), can_edit=lambda ctx, m: m.organizer_id == ctx.user.pk or ctx.has("communications.meeting.manage"),
    detail=_meeting_detail, filters=("status", "recurrence"), search=("number", "title", "agenda"), related=("organizer",), ordering=("-starts_at",), event=_ev)


def _corr_detail(ctx, c: Correspondence):
    return {"deliveries": core.delivery_stats("correspondence", c.pk), "approval": str(c.approval_id or ""),
            "document": {"id": str(c.document_id), "number": c.document.number} if c.document_id else None}


CORRESPONDENCE = Kind(
    "correspondence", "Correspondence", Correspondence, "communications.correspondence.view", "communications.correspondence.create",
    create_perm="communications.correspondence.create", series="comms_corr", title_field="subject",
    desc="Formal letters, notices and official responses — incoming and outgoing — with approval before anything is sent, response tracking and the "
         "final document linked from Documents & Knowledge.",
    fields=[F("subject", "Subject", required=True, half=False), F("kind", "Type", "select", options=Correspondence.KINDS),
            F("direction", "Direction", "select", options=ch(Correspondence, "direction")), F("recipient_name", "Recipient / sender"),
            F("recipient_address", "Address", hint="Email or postal address."), F("channel", "Channel", "select", options=CHANNELS),
            F("classification", "Classification", "select", options=ch(Correspondence, "classification")),
            F("body", "Letter", "textarea", half=False), F("response_required", "Response required", "checkbox"), F("due_on", "Response due", "date"),
            F("template_id", "Template", "fk", options=_templates), F("document_id", "Final document", "fk", options=_docs, label_of=lambda d: f"{d.number} · {d.title}"),
            F("related", "Related record", "json", half=False)],
    columns=[("kind", "Type", lambda x: x.get_kind_display()), ("direction", "Direction", lambda x: x.get_direction_display()),
             ("to", "Recipient", lambda x: x.recipient_name), ("owner", "Owner", lambda x: _n(x.owner)),
             ("due", "Due", lambda x: x.due_on.isoformat() if x.due_on else None)],
    statuses={"draft": ["review", "cancelled", "received"], "review": ["draft", "approved"], "approved": ["sent", "draft"], "sent": ["responded", "closed"],
              "received": ["responded", "closed"], "responded": ["closed"], "closed": [], "cancelled": []},
    status_perm={"sent": "communications.correspondence.create", "approved": "communications.correspondence.approve"},
    reason_on=("cancelled",), guard=core.corr_guard, after=core.corr_after, defaults=lambda ctx, request, data: {"owner": request.user},
    visible=core.corr_visible, can_edit=lambda ctx, c: c.status in ("draft", "received"), detail=_corr_detail,
    filters=("status", "kind", "direction", "channel"), search=("number", "subject", "recipient_name"), related=("owner",), event=_ev)


def _tpl_detail(ctx, t: CommTemplate):
    return {"variables": t.variables, "safeVariables": core.SAFE_VARIABLES, "body": t.body, "subject": t.subject,
            "translations": [{"id": str(x.pk), "language": x.language, "status": x.status} for x in t.translations.all()]}


TEMPLATES = Kind(
    "templates", "Communication templates", CommTemplate, "communications.template.view", "communications.template.create",
    create_perm="communications.template.create", series="comms_tpl", title_field="name",
    desc="Approved templates per channel and language. Only declared, safe variables like {{employee_name}} can be used; changing an approved template "
         "starts a new version that is approved again.",
    fields=[F("name", "Name", required=True), F("purpose", "Purpose", "select", options=CommTemplate.PURPOSES), F("channel", "Channel", "select", options=CHANNELS),
            F("language", "Language"), F("translation_of_id", "Translation of", "fk", options=lambda ctx: CommTemplate.objects.filter(organization=ctx.organization)),
            F("subject", "Subject", half=False), F("body", "Body", "textarea", required=True, half=False,
                                                  hint="Variables: " + ", ".join("{{" + k + "}}" for k in core.SAFE_VARIABLES))],
    columns=[("channel", "Channel", lambda x: x.get_channel_display()), ("lang", "Language", lambda x: x.language), ("version", "Version", lambda x: x.version),
             ("purpose", "Purpose", lambda x: x.get_purpose_display())],
    statuses={"draft": ["review", "retired"], "review": ["draft", "approved"], "approved": ["retired", "draft"], "retired": ["draft"]},
    status_perm={"retired": "communications.template.approve"}, guard=core.no_manual_approve("Templates"), after=core.tpl_after,
    defaults=lambda ctx, request, data: {"owner": request.user}, on_create=lambda ctx, r, t, d: core.tpl_saved(ctx, r, t, d),
    on_edit=core.tpl_saved, detail=_tpl_detail, filters=("status", "channel", "language", "purpose"), search=("number", "name", "body"), event=_ev)


def _bc_detail(ctx, b: Broadcast):
    return {"deliveries": core.delivery_stats("broadcast", b.pk), "needsApproval": core.needs_approval(b),
            "estimatedRecipients": core.audience_users(b.organization, b.audience).count(), "approval": str(b.approval_id or "")}


BROADCASTS = Kind(
    "broadcasts", "Broadcasts", Broadcast, "communications.broadcast.view", "communications.broadcast.create", create_perm="communications.broadcast.create",
    series="comms_bc",
    desc="Controlled bulk communication for internal, operational, service and emergency messages — with purpose, audience, approval above the bulk "
         "threshold or for external channels, rate limits and per-recipient delivery. Marketing campaigns belong in Marketing.",
    fields=[F("title", "Title", required=True, half=False), F("purpose", "Purpose", required=True, half=False), F("comm_type", "Type", "select", options=COMM_TYPES),
            F("audience", "Audience", "json", half=False, hint='{} = all employees; {"roles": ["…"], "departments": ["<id>"], "units": ["<id>"]}'),
            F("channels", "Extra channels", "multiselect", options=[c for c in CHANNELS if c[0] in ("email", "sms", "push", "whatsapp")],
              hint="In-app is always used. Other channels need a configured provider."),
            F("template_id", "Template", "fk", options=_templates), F("body", "Message", "textarea", half=False), F("scheduled_at", "Send at", "datetime")],
    columns=[("type", "Type", lambda x: x.get_comm_type_display()), ("recipients", "Recipients", lambda x: x.recipient_count),
             ("sender", "Sender", lambda x: _n(x.sender)), ("sent", "Sent", lambda x: x.sent_at.isoformat() if x.sent_at else None)],
    statuses={"draft": ["review", "approved", "cancelled"], "review": ["draft", "approved"], "approved": ["sending", "cancelled"], "scheduled": ["cancelled"],
              "sending": ["cancelled"], "sent": [], "cancelled": []},
    status_perm={"sending": "communications.broadcast.send", "cancelled": "communications.broadcast.create"},
    reason_on=("cancelled",), guard=core.bc_guard, after=core.bc_after, defaults=lambda ctx, request, data: {"sender": request.user,
                                                                                                           "audience": core.clean_audience(ctx, data.get("audience"))},
    can_edit=lambda ctx, b: b.status == "draft", detail=_bc_detail, filters=("status", "comm_type"), search=("number", "title", "purpose"), event=_ev)


ANNOUNCEMENTS = Kind(
    "announcements", "Announcements", AnnouncementControl, "communications.announcement.view", "communications.announcement.approve",
    create_perm="communications.nobody.create", title_field="number",
    desc="Governed announcements: draft → approval → published, with audience, level, acknowledgement and delivery tracking. Create them from the "
         "Announcements page; emergency messages can go out immediately with a recorded reason.",
    fields=[], columns=[("title", "Title", lambda x: x.announcement.title), ("level", "Level", lambda x: x.get_level_display()),
                        ("priority", "Priority", lambda x: x.announcement.get_priority_display()), ("recipients", "Recipients", lambda x: x.recipients),
                        ("published", "Published", lambda x: x.published_at.isoformat() if x.published_at else None)],
    can_edit=lambda ctx, x: False, detail=lambda ctx, x: core.ann_json(x, ctx), filters=("status", "level"), search=("number", "announcement__title"),
    related=("announcement",), event=_ev)


DELIVERIES = Kind(
    "deliveries", "Delivery log", Delivery, "communications.delivery.view", "communications.delivery.view", create_perm="communications.nobody.create",
    title_field="title", number_field="source_type",
    desc="Every delivery attempt per recipient and channel with normalized status and failure reason. \"Sent\" means a provider accepted it; "
         "\"Delivered\" only when the channel confirms it.",
    fields=[], columns=[("to", "Recipient", lambda x: _n(x.recipient) if x.recipient_id else (x.address[:3] + "…" if x.address else "")),
                        ("channel", "Channel", lambda x: x.get_channel_display()), ("failure", "Failure", lambda x: x.get_failure_display()),
                        ("attempts", "Attempts", lambda x: x.attempts), ("at", "When", lambda x: x.created_at.isoformat())],
    can_edit=lambda ctx, x: False, filters=("status", "channel", "failure", "source_type"), search=("title", "source_id"), related=("recipient",), event=_ev)


PROVIDERS = Kind(
    "providers", "Channels & providers", ChannelProvider, "communications.channel.view", "communications.channel.configure",
    create_perm="communications.channel.configure", title_field="name", number_field="channel",
    desc="Delivery channels and their providers. Credentials are referenced by the name of a server secret — never stored here. Nothing is sent "
         "through a channel until its provider is active.",
    fields=[F("channel", "Channel", "select", options=CHANNELS, required=True), F("name", "Name", required=True), F("provider", "Provider"),
            F("credentials_ref", "Credentials setting name", hint="e.g. EMAIL_HOST_PASSWORD — the secret itself stays in server configuration."),
            F("delivery_receipts", "Confirms delivery", "checkbox"), F("read_receipts", "Confirms reads", "checkbox"),
            F("rate_per_minute", "Rate per minute", "int"), F("external", "Reaches external people", "checkbox"), F("priority", "Priority", "int"),
            F("notes", "Notes", half=False)],
    columns=[("channel", "Channel", lambda x: x.get_channel_display()), ("provider", "Provider", lambda x: x.provider),
             ("receipts", "Delivery receipts", lambda x: x.delivery_receipts)],
    statuses={"not_configured": ["active", "disabled"], "active": ["degraded", "down", "disabled"], "degraded": ["active", "down", "disabled"],
              "down": ["active", "disabled"], "disabled": ["active", "not_configured"]},
    status_perm={s: "communications.channel.configure" for s in ("active", "degraded", "down", "disabled", "not_configured")},
    reason_on=("disabled",), filters=("status", "channel"), search=("name", "provider"), ordering=("channel", "priority"), event=_ev)


def _report_detail(ctx, r: MessageReport):
    m = r.message
    return {"message": {"author": _n(m.author), "body": m.body if not m.retracted_at else "Message removed.", "flags": m.flags, "hidden": m.hidden,
                        "at": m.created_at.isoformat()}, "conversation": {"id": str(m.conversation_id), "number": m.conversation.number}}


def _report_after(ctx, request, r: MessageReport, from_, to, data):
    from apps.audit.services import record

    r.handled_by = request.user
    r.resolution = str(data.get("reason") or "")[:2000]
    r.save(update_fields=["handled_by", "resolution", "updated_at"])
    if to == "actioned" and data.get("hide", True):
        r.message.hidden = True
        r.message.save(update_fields=["hidden", "updated_at"])
    record(request, "communications.moderation.decided", category="security", module="communications", resource=r.message.conversation,
           new={"report": r.number, "outcome": to})


REPORTS = Kind(
    "reports", "Moderation", MessageReport, "communications.message.moderate", "communications.message.moderate", create_perm="communications.nobody.create",
    series="comms_report", title_field="number",
    desc="Messages people reported (spam, harassment, phishing, sensitive data). Actioning hides the message from others; the original is kept for audit.",
    fields=[], columns=[("reason", "Reason", lambda x: x.get_reason_display()), ("reporter", "Reported by", lambda x: _n(x.reporter)),
                        ("at", "When", lambda x: x.created_at.isoformat())],
    statuses={"open": ["actioned", "dismissed"], "actioned": [], "dismissed": []}, reason_on=("actioned", "dismissed"),
    after=_report_after, can_edit=lambda ctx, x: False, detail=_report_detail, filters=("status", "reason"), search=("number",), event=_ev)


REGISTRY = Registry("communications", [CONVERSATIONS, MEETINGS, CORRESPONDENCE, TEMPLATES, BROADCASTS, ANNOUNCEMENTS, DELIVERIES, PROVIDERS, REPORTS],
                    event_model=CommsEvent)
