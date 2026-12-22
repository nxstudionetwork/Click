"""
Communications rules and services.

Access
* A conversation is readable only by its active participants; open team channels are also readable (and joinable) by
  employees who can use channels. Removing someone ends their access immediately; deactivated people lose access through
  sign-in and are taken off conversations by the daily job (history is kept). External participants see only the
  conversations they are in, never internal notes. Administrators see delivery health and volumes, not message content —
  reading other people's conversations needs `communications.content.review` and is audited.
* Notifications about a message never include its text for restricted conversations, and mentioning someone who isn't in
  a private conversation doesn't tell them anything.

Delivery
* Every outgoing communication becomes Delivery rows (one per recipient and channel) with an idempotency key, so the same
  broadcast, announcement or correspondence is never delivered twice. Routing picks channels from the communication type,
  the person's preferences and quiet hours, and which providers are configured; emergency and security messages are
  mandatory and override ordinary preferences. In-app delivery uses the central `notify()`; email uses Django's email
  backend when an email provider is active; other channels are adapter extension points (nothing is sent through a
  provider that isn't configured). Status is "sent" when a provider only confirms submission — never "delivered".
* Organization-wide hourly limits, per-person message limits, bulk thresholds that require approval, retries with
  back-off only for transient failures (invalid recipients are never retried), and cancellation.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Callable

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance import ledger
from apps.workflows.hooks import on_decision
from apps.workspace.notify import notify

from .models import (AnnouncementControl, Broadcast, ChannelProvider, CommPreference, CommsEvent, CommsSettings, CommTemplate, Conversation, Correspondence,
                     Delivery, Meeting, Message, MessageReport, Participant, Reaction)

SERIES = {"comms_conv": "CNV-", "comms_meeting": "MTG-", "comms_corr": "COR-", "comms_tpl": "CTPL-", "comms_bc": "BC-", "comms_ann": "ANN-",
          "comms_report": "MRP-"}
REACTIONS = ("👍", "👀", "✅", "🎉", "🙏", "❤️", "😄")
SAFE_VARIABLES = {"customer_name": "Customer name", "employee_name": "Employee name", "partner_name": "Partner name", "organization": "Organization",
                  "order_id": "Order ID", "appointment": "Appointment", "project": "Project", "location": "Location", "due_date": "Due date",
                  "meeting_title": "Meeting", "meeting_time": "Meeting time", "link": "Link", "sender": "Sender", "message": "Message",
                  "policy": "Policy", "incident": "Incident"}
VAR_RX = re.compile(r"\{\{\s*([a-z_]+)\s*\}\}")
LINK_RX = re.compile(r"https?://[^\s<>\"]+", re.I)
SUSPICIOUS = re.compile(r"(https?://\d{1,3}(\.\d{1,3}){3})|bit\.ly|tinyurl|t\.co/|goo\.gl|javascript:|data:text/html|\.(exe|scr|bat|js|vbs)(\?|$)|"
                        r"(login|verify|password|update)[-.]?(account|secure)", re.I)
SENSITIVE = [("card number", re.compile(r"\b(?:\d[ -]?){13,19}\b")), ("Aadhaar", re.compile(r"\b\d{4}\s?\d{4}\s?\d{4}\b")),
             ("PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")), ("IFSC / bank", re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")),
             ("password", re.compile(r"\bpass(word)?\s*[:=]", re.I))]


def num(org, key):
    return ledger.next_number(org, key)


def settings_for(org) -> CommsSettings:
    return CommsSettings.objects.get_or_create(organization=org)[0]


def ev(obj, kind, reason="", actor=None, from_="", to=""):
    org_id = getattr(obj, "organization_id", None) or obj.conversation.organization_id
    CommsEvent.objects.create(organization_id=org_id, record_type=type(obj).__name__.lower(), record_id=str(obj.pk), kind=kind[:20],
                              from_status=from_ or "", to_status=to or "", reason=(reason or "")[:1000], actor=actor if getattr(actor, "pk", None) else None)


def _bad(msg, code="validation_error", field=None, status=400):
    raise DomainError(msg, code=code, details={field: [msg]} if field else None, status_code=status)


def _n(u):
    return (u.full_name or u.email) if u else None


def is_external(ctx) -> bool:
    return ctx.kind not in ("employee",)


def _account_kind(user, org):
    from apps.access.models import OSAccount

    a = OSAccount.objects.filter(user=user, organization=org).first()
    return a.kind if a else None


# ---------------------------------------------------------------------------------------------------------------------
# Audiences
def audience_users(org, aud: dict | None):
    """Active Business OS people in an audience: {} = everyone; roles / departments / units narrow it (any match)."""
    from apps.access.models import OSAccount, RoleAssignment
    from apps.people.models import Employee
    from apps.users.models import User

    aud = aud or {}
    base = User.objects.filter(is_active=True, os_account__organization=org, os_account__status=OSAccount.Status.ACTIVE)
    if not (aud.get("roles") or aud.get("departments") or aud.get("units") or aud.get("kinds")):
        return base.filter(os_account__kind="employee")
    q = Q(pk__in=[])
    if aud.get("roles"):
        q |= Q(pk__in=RoleAssignment.objects.filter(role__organization=org, role__key__in=aud["roles"], is_active=True).values("user_id"))
    if aud.get("departments"):
        q |= Q(pk__in=Employee.objects.filter(organization=org, department_id__in=aud["departments"]).values("user_id"))
    if aud.get("units"):
        emps = Employee.objects.filter(organization=org).select_related("org_unit")
        ids = [e.user_id for e in emps if e.org_unit_id and set(e.org_unit.ancestor_ids) & {str(u) for u in aud["units"]}]
        q |= Q(pk__in=ids)
    if aud.get("kinds"):
        q |= Q(os_account__kind__in=aud["kinds"])
    return base.filter(q).distinct()


def clean_audience(ctx, raw) -> dict:
    from apps.workspace.home_views import _clean_audience

    return _clean_audience(ctx, raw if isinstance(raw, dict) else {})


# ---------------------------------------------------------------------------------------------------------------------
# Conversations
def conversations_for(ctx, qs=None):
    qs = qs if qs is not None else Conversation.objects.filter(organization=ctx.organization)
    mine = Q(pk__in=Participant.objects.filter(user=ctx.user, left_at__isnull=True).values("conversation_id"))
    if is_external(ctx):
        return qs.filter(mine)
    if ctx.has("communications.channel.view"):
        return qs.filter(mine | Q(kind="channel", visibility="open", status="active"))
    return qs.filter(mine)


def participant(ctx, conv) -> Participant | None:
    return Participant.objects.filter(conversation=conv, user=ctx.user, left_at__isnull=True).first()


def get_conversation(ctx, pk, *, review=False, request=None) -> Conversation:
    conv = Conversation.objects.filter(organization=ctx.organization, pk=pk).first()
    if conv and conversations_for(ctx, Conversation.objects.filter(pk=conv.pk)).exists():
        return conv
    if conv and review and ctx.has("communications.content.review"):
        if request is not None:
            record(request, "communications.content.reviewed", category="security", module="communications", resource=conv, sensitive=True,
                   new={"conversation": conv.number})
        return conv
    raise DomainError("Not found.", code="not_found", status_code=404)


def _system(conv, text, actor=None):
    Message.objects.create(conversation=conv, author=actor, kind="system", body=text[:500])


def create_conversation(ctx, request, data) -> Conversation:
    ctx.require("communications.message.create")
    kind = data.get("kind") or "group"
    if kind not in dict(Conversation.KINDS):
        _bad("Choose direct, group or channel.", field="kind")
    if kind == "channel":
        ctx.require("communications.channel.view")
        if is_external(ctx):
            raise DomainError("External participants can't create channels.", code="permission_denied", status_code=403)
    from apps.access.models import OSAccount

    ids = {str(x) for x in (data.get("participants") or [])} - {str(ctx.user.pk)}
    accts = list(OSAccount.objects.filter(organization=ctx.organization, user_id__in=ids, status=OSAccount.Status.ACTIVE, user__is_active=True).select_related("user"))
    if len(accts) != len(ids):
        _bad("Some people can't be added — they aren't active in your organization.", field="participants")
    externals = [a for a in accts if a.kind != "employee"]
    s = settings_for(ctx.organization)
    if externals and (not s.allow_external_participants or is_external(ctx) and kind != "direct"):
        _bad("External participants aren't allowed here.", field="participants")
    if kind == "direct":
        if len(accts) != 1:
            _bad("A direct message is between you and one other person.", field="participants")
        other = accts[0].user
        existing = Conversation.objects.filter(organization=ctx.organization, kind="direct", status="active", participants__user=ctx.user,
                                               participants__left_at__isnull=True).filter(participants__user=other).first()
        if existing:
            return existing
    name = str(data.get("name") or "").strip()[:120]
    if kind != "direct" and not name:
        _bad("Give the conversation a name.", field="name")
    vis = data.get("visibility") if data.get("visibility") in ("open", "private", "restricted") else ("open" if kind == "channel" else "private")
    if externals and vis == "open":
        vis = "private"
    ctxt = data.get("context") if isinstance(data.get("context"), dict) else {}
    with transaction.atomic():
        conv = Conversation.objects.create(organization=ctx.organization, number=num(ctx.organization, "comms_conv"), kind=kind, name=name,
                                           topic=str(data.get("topic") or "")[:300], visibility=vis, owner=request.user, has_external=bool(externals),
                                           department_id=data.get("department_id") or None, posting="moderators" if data.get("announcement_only") else "members",
                                           context={k: str(v)[:120] for k, v in ctxt.items() if k in ("type", "id", "label")})
        Participant.objects.create(conversation=conv, user=request.user, role="owner", added_by=request.user)
        for a in accts:
            Participant.objects.create(conversation=conv, user=a.user, role="external" if a.kind != "employee" else "member", added_by=request.user)
    record(request, "communications.conversation.created", category="data", module="communications", resource=conv,
           new={"kind": kind, "participants": len(accts) + 1, "external": bool(externals)})
    ev(conv, "created", f"{conv.get_kind_display()} created", request.user)
    return conv


def _manage(ctx, conv):
    p = participant(ctx, conv)
    if not ((p and p.role in ("owner", "moderator")) or ctx.has("communications.channel.configure")):
        raise DomainError("Only owners and moderators can change members.", code="permission_denied", status_code=403)


def add_participant(ctx, request, conv, user_id, role="member"):
    _manage(ctx, conv)
    if conv.kind == "direct":
        _bad("Start a group conversation to add more people.")
    from apps.access.models import OSAccount

    a = OSAccount.objects.filter(organization=ctx.organization, user_id=user_id, status=OSAccount.Status.ACTIVE).select_related("user").first()
    if a is None:
        _bad("Choose an active person in your organization.", field="user_id")
    if a.kind != "employee":
        if not settings_for(ctx.organization).allow_external_participants:
            _bad("External participants aren't allowed.", field="user_id")
        role = "external"
        if conv.visibility == "open":
            conv.visibility = "private"
        conv.has_external = True
        conv.save(update_fields=["has_external", "visibility", "updated_at"])
    p, created = Participant.objects.get_or_create(conversation=conv, user=a.user, defaults={"role": role, "added_by": request.user})
    if not created:
        p.left_at, p.removed_by, p.role, p.added_by = None, None, role, request.user
        p.save()
    _system(conv, f"{_n(a.user)} was added{' as an external participant' if role == 'external' else ''}.", request.user)
    record(request, "communications.participant.added", category="access", module="communications", resource=conv, new={"user": a.user.email, "role": role})
    return p


def remove_participant(ctx, request, conv, user_id):
    if str(user_id) != str(ctx.user.pk):
        _manage(ctx, conv)
    p = Participant.objects.filter(conversation=conv, user_id=user_id, left_at__isnull=True).select_related("user").first()
    if p is None:
        raise DomainError("Not found.", code="not_found", status_code=404)
    p.left_at, p.removed_by = timezone.now(), request.user
    p.save(update_fields=["left_at", "removed_by", "updated_at"])
    if conv.has_external and not conv.participants.filter(role="external", left_at__isnull=True).exists():
        conv.has_external = False
        conv.save(update_fields=["has_external", "updated_at"])
    _system(conv, f"{_n(p.user)} {'left' if str(user_id) == str(ctx.user.pk) else 'was removed'}.", request.user)
    record(request, "communications.participant.removed", category="access", module="communications", resource=conv, new={"user": p.user.email})


def safety_flags(text: str) -> list[str]:
    flags = []
    for url in LINK_RX.findall(text or ""):
        if SUSPICIOUS.search(url):
            flags.append("suspicious_link")
            break
    for label, rx in SENSITIVE:
        if rx.search(text or ""):
            flags.append(f"sensitive:{label}")
    return flags


def post_message(ctx, request, conv, data) -> Message:
    ctx.require("communications.message.create")
    if conv.status != "active":
        raise DomainError("This conversation is archived.", code="locked", status_code=409)
    p = participant(ctx, conv)
    if p is None:
        if conv.kind == "channel" and conv.visibility == "open" and not is_external(ctx):
            p = Participant.objects.update_or_create(conversation=conv, user=ctx.user, defaults={"role": "member", "left_at": None, "added_by": ctx.user})[0]
        else:
            raise DomainError("Not found.", code="not_found", status_code=404)
    if conv.posting == "moderators" and p.role not in ("owner", "moderator"):
        raise DomainError("Only owners and moderators post in this channel.", code="permission_denied", status_code=403)
    body = str(data.get("body") or "").strip()
    if not body:
        _bad("Write a message.", field="body")
    if len(body) > 8000:
        _bad("Messages are limited to 8,000 characters.", field="body")
    s = settings_for(ctx.organization)
    recent = Message.objects.filter(author=ctx.user, created_at__gte=timezone.now() - timedelta(minutes=1)).count()
    if recent >= s.messages_per_minute:
        ev(conv, "rate_limited", f"{_n(ctx.user)} exceeded {s.messages_per_minute} messages per minute", ctx.user)
        raise DomainError("You're sending messages too quickly — wait a moment.", code="rate_limited", status_code=429)
    kind = "note" if data.get("kind") == "note" else "message"
    if kind == "note" and is_external(ctx):
        raise DomainError("External participants can't post internal notes.", code="permission_denied", status_code=403)
    flags = safety_flags(body)
    if conv.has_external and kind == "message" and any(f.startswith("sensitive:") for f in flags) and not data.get("confirm_external"):
        raise DomainError("This message looks like it contains sensitive data and the conversation includes external participants. "
                          "Confirm to send it anyway.", code="confirm_required", status_code=409, details={"flags": flags})
    parent = None
    if data.get("parent"):
        parent = Message.objects.filter(conversation=conv, pk=data["parent"]).first()
        if parent is None or (parent.kind == "note" and is_external(ctx)):
            _bad("You can only reply to a message in this conversation.", field="parent")
        if parent.parent_id:
            parent = parent.parent  # one level of threads
    doc = None
    if data.get("document_id"):
        from apps.knowledge import core as kc
        from apps.knowledge.models import LibraryDocument

        doc = LibraryDocument.objects.filter(organization=ctx.organization, pk=data["document_id"]).first()
        if doc is None or not kc.can_see_doc(ctx, doc):
            _bad("Choose a document you can open.", field="document_id")
        if conv.has_external and doc.classification not in ("public", "internal"):
            _bad("Confidential documents can't be referenced in conversations with external participants.", field="document_id")
    members = {str(x) for x in Participant.objects.filter(conversation=conv, left_at__isnull=True).values_list("user_id", flat=True)}
    mentions = [str(m) for m in (data.get("mentions") or []) if str(m) in members and str(m) != str(ctx.user.pk)][:20]
    with transaction.atomic():
        m = Message.objects.create(conversation=conv, author=ctx.user, kind=kind, body=body, parent=parent, mentions=mentions, document=doc, flags=flags,
                                   ai_assisted=bool(data.get("ai_assisted")))
        conv.last_message_at = m.created_at
        conv.save(update_fields=["last_message_at", "updated_at"])
        p.last_read_at = m.created_at
        p.save(update_fields=["last_read_at", "updated_at"])
    title = conv.name or "a direct message"
    preview = "" if conv.visibility == "restricted" or kind == "note" else body[:140]
    externals = {str(x) for x in Participant.objects.filter(conversation=conv, role="external").values_list("user_id", flat=True)}
    from apps.users.models import User

    targets = set(mentions)
    if conv.kind == "direct":
        targets |= members - {str(ctx.user.pk)}
    for u in User.objects.filter(pk__in=targets):
        if kind == "note" and str(u.pk) in externals:
            continue
        if Participant.objects.filter(conversation=conv, user=u, muted=True).exists() and str(u.pk) not in mentions:
            continue
        notify(u, "business", f"{_n(ctx.user)} {'mentioned you in' if str(u.pk) in mentions else 'messaged you in'} {title}"[:160], body=preview,
               link=f"/communications/conversations/{conv.pk}", module="communications", dedupe_key=f"comms-msg-{m.pk}-{u.pk}")
    if "suspicious_link" in flags:
        ev(conv, "flagged", "Message with a suspicious link", ctx.user)
    return m


def edit_message(ctx, request, m: Message, body: str) -> Message:
    if m.author_id != ctx.user.pk:
        raise DomainError("You can only edit your own messages.", code="permission_denied", status_code=403)
    if m.retracted_at or m.kind == "system":
        raise DomainError("This message can't be edited.", code="locked", status_code=409)
    s = settings_for(m.conversation.organization)
    if timezone.now() - m.created_at > timedelta(minutes=s.edit_window_minutes):
        raise DomainError(f"Messages can be edited for {s.edit_window_minutes} minutes.", code="locked", status_code=409)
    body = body.strip()
    if not body:
        _bad("Write a message.", field="body")
    m.edits = [*(m.edits or []), {"body": m.body, "at": timezone.now().isoformat()}][-20:]
    m.body, m.edited_at, m.flags = body[:8000], timezone.now(), safety_flags(body)
    m.save()
    record(request, "communications.message.edited", category="data", module="communications", resource=m.conversation, new={"message": str(m.pk)})
    return m


def retract_message(ctx, request, m: Message) -> Message:
    conv = m.conversation
    p = participant(ctx, conv)
    if not (m.author_id == ctx.user.pk or (p and p.role in ("owner", "moderator")) or ctx.has("communications.message.moderate")):
        raise DomainError("You can't remove this message.", code="permission_denied", status_code=403)
    if conv.legal_hold:
        raise DomainError("This conversation is under legal hold — messages can't be removed.", code="legal_hold", status_code=409)
    if not m.retracted_at:
        m.edits = [*(m.edits or []), {"body": m.body, "at": timezone.now().isoformat(), "retracted": True}][-20:]
        m.retracted_at, m.retracted_by = timezone.now(), ctx.user
        m.save()
        record(request, "communications.message.retracted", category="data", module="communications", resource=conv,
               new={"message": str(m.pk), "by_author": m.author_id == ctx.user.pk})
    return m


def react(ctx, m: Message, emoji: str) -> bool:
    if emoji not in REACTIONS:
        _bad("Choose one of the available reactions.", field="emoji")
    r = Reaction.objects.filter(message=m, user=ctx.user, emoji=emoji).first()
    if r:
        r.delete()
        return False
    Reaction.objects.create(message=m, user=ctx.user, emoji=emoji)
    return True


def message_json(ctx, m: Message, moderator=False) -> dict:
    body = m.body
    if m.retracted_at:
        body = "Message removed."
    elif m.hidden and not moderator:
        body = "Hidden by a moderator."
    reacts = {}
    for r in m.reactions.all():
        reacts.setdefault(r.emoji, []).append(str(r.user_id))
    return {"id": str(m.pk), "author": _n(m.author), "authorId": str(m.author_id or ""), "kind": m.kind, "body": body, "parent": str(m.parent_id or ""),
            "at": m.created_at, "edited": bool(m.edited_at), "removed": bool(m.retracted_at), "hidden": m.hidden, "flags": m.flags if not m.retracted_at else [],
            "mentions": m.mentions, "aiAssisted": m.ai_assisted,
            "reactions": [{"emoji": e, "count": len(us), "mine": str(ctx.user.pk) in us} for e, us in reacts.items()],
            "document": {"id": str(m.document_id), "number": m.document.number, "title": m.document.title} if m.document_id else None,
            "replies": m.replies.count() if not m.parent_id else 0, "mine": m.author_id == ctx.user.pk}


def messages_for(ctx, conv, *, parent=None, before=None, limit=60):
    qs = conv.messages.select_related("author", "document").prefetch_related("reactions")
    qs = qs.filter(parent_id=parent) if parent else qs.filter(parent__isnull=True)
    if is_external(ctx):
        qs = qs.exclude(kind="note")
    if before:
        qs = qs.filter(created_at__lt=before)
    p = participant(ctx, conv)
    mod = bool((p and p.role in ("owner", "moderator")) or ctx.has("communications.message.moderate"))
    rows = list(qs.order_by("-created_at")[:limit])[::-1]
    return [message_json(ctx, m, mod) for m in rows]


def unread_count(user, conv) -> int:
    p = Participant.objects.filter(conversation=conv, user=user, left_at__isnull=True).first()
    if p is None:
        return 0
    qs = conv.messages.exclude(author=user).exclude(kind="system")
    if p.role == "external":
        qs = qs.exclude(kind="note")
    return qs.filter(created_at__gt=p.last_read_at).count() if p.last_read_at else qs.count()


# ---------------------------------------------------------------------------------------------------------------------
# AI assistance (deterministic, labelled, never sends)
ACTION_RX = re.compile(r"(?P<owner>\b[A-Z][a-zA-Z]+(?: [A-Z][a-zA-Z]+)?(?: team)?) will (?P<what>[^.\n]{4,160}?)(?: by (?P<due>[A-Za-z0-9 ,]{3,30}))?[.\n]")
DECISION_RX = re.compile(r"\b(decided|agreed|approved|we will|decision)\b", re.I)


def extract_actions(text: str) -> list[dict]:
    return [{"owner": m.group("owner"), "action": m.group("what").strip(), "due": (m.group("due") or "").strip() or None}
            for m in ACTION_RX.finditer((text or "") + "\n")][:15]


def summarize(lines: list[str]) -> dict:
    text = "\n".join(lines)
    return {"assistance": True, "note": "AI-assisted summary from the messages you can see — check it before relying on it.",
            "keyPoints": [ln[:200] for ln in lines if len(ln) > 40][:5], "decisions": [ln[:200] for ln in lines if DECISION_RX.search(ln)][:8],
            "questions": [ln[:200] for ln in lines if ln.rstrip().endswith("?")][:8], "actions": extract_actions(text)}


def summarize_conversation(ctx, conv) -> dict:
    msgs = [m for m in messages_for(ctx, conv, limit=200) if not m["removed"] and m["kind"] != "system"]
    out = summarize([f"{m['author']}: {m['body']}" for m in msgs])
    out["messages"] = len(msgs)
    return out


def draft_reply(ctx, conv) -> dict:
    last = next((m for m in reversed(messages_for(ctx, conv, limit=30)) if not m["mine"] and m["kind"] == "message" and not m["removed"]), None)
    if last is None:
        return {"draft": "", "note": "Nothing to reply to yet."}
    first = (last["author"] or "").split(" ")[0]
    q = last["body"].rstrip().endswith("?")
    draft = f"Hi {first}, thanks for your message. " + ("I'll check and come back to you shortly." if q else "Noted — I'll take it from here.")
    return {"draft": draft, "assistance": True, "note": "Draft for you to review and edit. Nothing is sent until you send it."}


# ---------------------------------------------------------------------------------------------------------------------
# Routing and delivery
SENDERS: dict[str, Callable] = {}


def sender(channel):
    def deco(fn):
        SENDERS[channel] = fn
        return fn
    return deco


@sender("email")
def _send_email(d: Delivery, provider: ChannelProvider) -> tuple[str, str]:
    from django.core.mail import send_mail

    to = d.address or (d.recipient.email if d.recipient_id else "")
    if not to or "@" not in to:
        return "failed", "invalid_address"
    send_mail(d.title[:150] or "Click Business OS", f"{d.body}\n\n{d.link}" if d.link else d.body, None, [to], fail_silently=False)
    return ("delivered" if provider.delivery_receipts else "sent"), ""


def active_provider(org, channel) -> ChannelProvider | None:
    return ChannelProvider.objects.filter(organization=org, channel=channel, status__in=["active", "degraded"]).order_by("priority").first()


def _quiet(pref, s, now) -> datetime | None:
    start, end = (pref.quiet_start, pref.quiet_end) if pref and pref.quiet_start and pref.quiet_end else (s.quiet_start, s.quiet_end)
    if not (start and end):
        return None
    t = timezone.localtime(now).time()
    inside = (start <= t < end) if start < end else (t >= start or t < end)
    if not inside:
        return None
    day = timezone.localdate(now) + (timedelta(days=1) if start > end and t >= start else timedelta())
    return timezone.make_aware(datetime.combine(day, end))


def route(org, comm_type, user, requested=None) -> list[tuple[str, bool]]:
    """→ [(channel, mandatory)]. In-app always; other channels only when a provider is configured and (unless mandatory) the
    person wants that channel."""
    mandatory = comm_type in ("emergency", "security")
    pref = CommPreference.objects.filter(user=user).first()
    out = [("in_app", mandatory)]
    for ch in (requested or (["email", "sms", "push", "whatsapp"] if mandatory else [])):
        if ch == "in_app" or ch not in ("email", "sms", "push", "whatsapp", "webhook"):
            continue
        if not mandatory and pref is not None and not getattr(pref, ch, False):
            continue
        out.append((ch, mandatory))
    return out


def enqueue(org, source_type, source_id, users, *, title, body="", link="", comm_type="internal", channels=None, key_prefix="", priority=5) -> int:
    s = settings_for(org)
    now = timezone.now()
    rows = []
    for u in users:
        pref = CommPreference.objects.filter(user=u).first()
        for ch, mandatory in route(org, comm_type, u, channels):
            later = None if mandatory or ch == "in_app" else _quiet(pref, s, now)
            rows.append(Delivery(organization=org, source_type=source_type, source_id=str(source_id), recipient=u, channel=ch, title=title[:160],
                                 body=body[:4000], link=link[:200], mandatory=mandatory, priority=1 if mandatory else priority, next_attempt_at=later,
                                 idempotency_key=f"{key_prefix or source_type}:{source_id}:{u.pk}:{ch}"[:160]))
    before = Delivery.objects.filter(organization=org, source_type=source_type, source_id=str(source_id)).count()
    Delivery.objects.bulk_create(rows, ignore_conflicts=True, batch_size=500)
    return Delivery.objects.filter(organization=org, source_type=source_type, source_id=str(source_id)).count() - before


def process_queue(org, limit=500) -> dict:
    s = settings_for(org)
    now = timezone.now()
    sent_hour = Delivery.objects.filter(organization=org, sent_at__gte=now - timedelta(hours=1)).count()
    budget = max(0, s.org_sends_per_hour - sent_hour)
    out = {"processed": 0, "delivered": 0, "sent": 0, "failed": 0, "deferred": 0, "rateLimited": 0}
    qs = Delivery.objects.filter(organization=org, status="queued").filter(Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lte=now)).select_related(
        "recipient").order_by("priority", "created_at")
    for d in qs[:limit]:
        if budget <= 0 and not d.mandatory:
            out["rateLimited"] += 1
            continue
        _deliver(org, d, s)
        budget -= 1
        out["processed"] += 1
        out[{"delivered": "delivered", "sent": "sent", "queued": "deferred"}.get(d.status, "failed")] += 1
    if out["rateLimited"]:
        CommsEvent.objects.create(organization=org, record_type="queue", record_id="org", kind="rate_limited",
                                  reason=f"{out['rateLimited']} deliveries held by the hourly limit")
    return out


def _deliver(org, d: Delivery, s):
    d.attempts += 1
    now = timezone.now()
    if d.channel == "in_app":
        typ = "security" if d.mandatory else ("announcement" if d.source_type == "announcement" else "business")
        n = notify(d.recipient, typ, d.title, body=d.body[:500], link=d.link, module="communications",
                   priority="critical" if d.mandatory else "normal", dedupe_key=f"comms-d-{d.pk}")
        if n is None:
            d.status, d.failure, d.provider_status = "rejected", "policy_restriction", "muted by recipient or already delivered"
        else:
            d.status, d.notification, d.sent_at, d.delivered_at, d.provider_status = "delivered", n, now, now, "in-app"
        d.save()
        return
    provider = active_provider(org, d.channel)
    fn = SENDERS.get(d.channel)
    if provider is None or fn is None:
        d.status, d.failure, d.provider_status = "failed", "provider_not_configured", "no active provider"
        d.save()
        return
    d.provider = provider
    try:
        status, failure = fn(d, provider)
    except Exception as e:  # transient: retry with back-off
        status, failure = "failed", "provider_failure"
        d.provider_status = str(e)[:60]
    if status == "failed" and failure in ("provider_failure", "network_error", "rate_limit") and d.attempts < s.retry_limit:
        d.status, d.next_attempt_at, d.failure = "queued", now + timedelta(minutes=5 * (2 ** d.attempts)), failure
    else:
        d.status, d.failure = status, failure
        if status in ("sent", "delivered"):
            d.sent_at = now
            d.delivered_at = now if status == "delivered" else None
    d.save()


def delivery_stats(source_type, source_id) -> dict:
    qs = Delivery.objects.filter(source_type=source_type, source_id=str(source_id))
    stats = dict(qs.values_list("status").annotate(n=Count("id")))
    read = qs.filter(channel="in_app", notification__read_at__isnull=False).count()
    return {"total": qs.count(), "byStatus": stats, "read": read, "failedReasons": dict(qs.exclude(failure="").values_list("failure").annotate(n=Count("id")))}


# ---------------------------------------------------------------------------------------------------------------------
# Announcements (governed lifecycle over workspace.Announcement)
def ann_json(ctrl: AnnouncementControl, ctx=None) -> dict:
    from apps.workspace.models import AnnouncementAck

    a = ctrl.announcement
    acks = AnnouncementAck.objects.filter(announcement=a, acknowledged_at__isnull=False).count()
    stats = delivery_stats("announcement", ctrl.pk)
    overdue = 0
    if a.requires_ack and ctrl.published_at and ctrl.published_at < timezone.now() - timedelta(days=3):
        overdue = max(0, ctrl.recipients - acks)
    return {"id": str(ctrl.pk), "number": ctrl.number, "title": a.title, "body": a.body, "category": a.category, "priority": a.priority, "level": ctrl.level,
            "levelLabel": ctrl.get_level_display(), "status": ctrl.status, "statusLabel": ctrl.get_status_display(), "audience": a.audience,
            "startsAt": a.starts_at, "endsAt": a.ends_at, "requiresAck": a.requires_ack, "channels": ctrl.channels, "publisher": _n(ctrl.publisher),
            "publishedAt": ctrl.published_at, "recipients": ctrl.recipients, "delivered": stats["byStatus"].get("delivered", 0) + stats["read"],
            "viewed": stats["read"], "acknowledged": acks, "overdueAck": overdue, "failed": stats["byStatus"].get("failed", 0),
            "incident": ctrl.incident, "author": _n(a.created_by), "approval": str(ctrl.approval_id or ""),
            "policyDocument": {"id": str(ctrl.policy_document_id), "number": ctrl.policy_document.number} if ctrl.policy_document_id else None}


def create_announcement(ctx, request, d) -> AnnouncementControl:
    from apps.workspace.models import Announcement

    level = d.get("level") if d.get("level") in dict(AnnouncementControl.LEVELS) else "organization"
    ctx.require("communications.emergency.send" if level == "emergency" else "communications.announcement.create")
    title, body = str(d.get("title") or "").strip(), str(d.get("body") or "").strip()
    if len(title) < 3 or len(body) < 3:
        _bad("Add a title and message.", field="title")
    from django.utils.dateparse import parse_datetime

    starts = parse_datetime(str(d.get("starts_at") or "")) or timezone.now()
    ends = parse_datetime(str(d.get("ends_at") or "")) if d.get("ends_at") else None
    if ends and ends <= starts:
        _bad("The end must be after the start.", field="ends_at")
    pr = "critical" if level == "emergency" else (d.get("priority") if d.get("priority") in Announcement.Priority.values else "normal")
    cat = d.get("category") if d.get("category") in Announcement.Category.values else ("security" if level == "emergency" else "company")
    chans = [c for c in (d.get("channels") or []) if c in ("email", "sms", "push", "whatsapp")]
    doc = None
    if d.get("policy_document_id"):
        from apps.knowledge import core as kc
        from apps.knowledge.models import LibraryDocument

        doc = LibraryDocument.objects.filter(organization=ctx.organization, pk=d["policy_document_id"]).first()
        if doc is None or not kc.can_see_doc(ctx, doc) or not doc.published_version_id:
            _bad("Link a published document you can open.", field="policy_document_id")
    with transaction.atomic():
        a = Announcement.objects.create(organization=ctx.organization, title=title[:160], body=body[:4000], category=cat, priority=pr,
                                        audience=clean_audience(ctx, d.get("audience")), starts_at=starts, ends_at=ends,
                                        requires_ack=bool(d.get("requires_ack")) or level == "emergency", is_published=False, created_by=request.user)
        ctrl = AnnouncementControl.objects.create(organization=ctx.organization, number=num(ctx.organization, "comms_ann"), announcement=a, level=level,
                                                  channels=chans, policy_document=doc,
                                                  incident={k: str(v)[:120] for k, v in (d.get("incident") or {}).items() if k in ("type", "id", "label")})
    record(request, "communications.announcement.drafted", category="data", module="communications", resource=a, new={"level": level, "title": title})
    ev(ctrl, "created", f"{ctrl.get_level_display()} announcement drafted", request.user, "", "draft")
    return ctrl


def announcement_action(ctx, request, ctrl: AnnouncementControl, action: str, data) -> AnnouncementControl:
    a = ctrl.announcement
    prev = ctrl.status
    if action == "submit":
        if ctrl.status != "draft":
            raise DomainError("Only drafts can be submitted.", code="invalid_transition", status_code=409)
        ctx.require("communications.announcement.create")
        from apps.workflows import engine

        req = engine.submit(request, "comms.announcement", title=f"Announcement {ctrl.number}: {a.title}"[:160], description=a.body[:1000],
                            resource_type="comms.announcement", resource_id=str(ctrl.pk),
                            metadata={"level": ctrl.level, "priority": a.priority, "sod_exclude": [str(request.user.pk)]})
        ctrl.status, ctrl.approval = "review", req
    elif action == "withdraw_review":
        if ctrl.status != "review":
            raise DomainError("Not in review.", code="invalid_transition", status_code=409)
        ctrl.status = "draft"
    elif action == "publish":
        emergency = ctrl.level == "emergency"
        if emergency:
            ctx.require("communications.emergency.send")
            if ctrl.status not in ("draft", "approved"):
                raise DomainError("Already published or withdrawn.", code="invalid_transition", status_code=409)
            if not str(data.get("reason") or "").strip():
                _bad("Say why this emergency message goes out without approval.", field="reason")
        else:
            ctx.require("communications.announcement.approve")
            if ctrl.status != "approved":
                raise DomainError("Announcements are published after approval.", code="invalid_transition", status_code=409)
        publish_announcement(ctrl, request.user, reason=str(data.get("reason") or ""))
    elif action == "withdraw":
        if ctrl.status != "published":
            raise DomainError("Only published announcements can be withdrawn.", code="invalid_transition", status_code=409)
        ctx.require("communications.announcement.approve")
        if not str(data.get("reason") or "").strip():
            _bad("Give a reason.", field="reason")
        a.is_published, a.ends_at = False, timezone.now()
        a.save(update_fields=["is_published", "ends_at", "updated_at"])
        ctrl.status = "withdrawn"
        Delivery.objects.filter(source_type="announcement", source_id=str(ctrl.pk), status="queued").update(status="cancelled")
    else:
        raise DomainError("Not found.", code="not_found", status_code=404)
    ctrl.save()
    record(request, f"communications.announcement.{action}", category="data", module="communications", resource=a, old={"status": prev},
           new={"status": ctrl.status, "reason": str(data.get("reason") or "")[:200]})
    ev(ctrl, "status", str(data.get("reason") or action), request.user, prev, ctrl.status)
    return ctrl


def publish_announcement(ctrl: AnnouncementControl, user, reason=""):
    a = ctrl.announcement
    now = timezone.now()
    a.is_published = True
    if a.starts_at > now and ctrl.level == "emergency":
        a.starts_at = now
    a.save(update_fields=["is_published", "starts_at", "updated_at"])
    ctrl.status, ctrl.publisher, ctrl.published_at = "published", user, now
    users = list(audience_users(a.organization, a.audience))
    ctrl.recipients = len(users)
    ctrl.save()
    comm = "emergency" if ctrl.level == "emergency" else ("security" if a.category == "security" else "internal")
    enqueue(a.organization, "announcement", ctrl.pk, users, title=f"{'EMERGENCY: ' if comm == 'emergency' else ''}{a.title}"[:160], body=a.body[:500],
            link="/", comm_type=comm, channels=ctrl.channels or None, priority=1 if comm == "emergency" else 4)
    process_queue(a.organization, limit=2000 if comm == "emergency" else 300)


@on_decision("comms.announcement")
def _ann_decided(req, outcome):
    if outcome == "resubmitted":
        return
    ctrl = AnnouncementControl.objects.filter(pk=req.resource_id, approval_id=req.pk, status="review").first()
    if ctrl is None:
        return
    from apps.assurance.core import decider

    ctrl.status = "approved" if outcome == "approved" else "draft"
    ctrl.save(update_fields=["status", "updated_at"])
    ev(ctrl, "status", f"Approval {outcome}", decider(req), "review", ctrl.status)
    if outcome == "approved" and ctrl.announcement.created_by_id:
        notify(ctrl.announcement.created_by, "approval_result", f"Announcement approved: {ctrl.announcement.title}"[:160], link="/communications/announcements",
               module="communications")


# ---------------------------------------------------------------------------------------------------------------------
# Broadcasts
def bc_guard(ctx, request, b: Broadcast, to, data):
    if to in ("review", "approved", "scheduled", "sending"):
        if not (b.body.strip() or b.template_id):
            _bad("Write the message or choose a template.", field="body")
        if b.comm_type not in ("internal", "operational", "service", "emergency", "security"):
            _bad("Broadcasts are for internal, operational, service and emergency communication — campaigns belong in Marketing.", field="comm_type")
        if b.template_id and b.template.status != "approved":
            _bad("Use an approved template.", field="template_id")
        n = audience_users(b.organization, b.audience).count()
        s = settings_for(b.organization)
        if n == 0:
            _bad("The audience is empty.", field="audience")
        if n > s.max_broadcast_recipients:
            _bad(f"At most {s.max_broadcast_recipients} recipients per broadcast.", field="audience")
        b.recipient_count = n
    if to == "approved":
        if b.approval_id or needs_approval(b):
            raise DomainError("This broadcast needs approval through the approval engine.", code="invalid_transition", status_code=409)
    if to == "sending" and b.status != "approved":
        raise DomainError("Only approved broadcasts can be sent.", code="invalid_transition", status_code=409)


def needs_approval(b: Broadcast) -> bool:
    s = settings_for(b.organization)
    return b.recipient_count > s.bulk_approval_threshold or any(c in ("email", "sms", "whatsapp") for c in (b.channels or [])) or b.comm_type == "emergency"


def bc_after(ctx, request, b: Broadcast, from_, to, data):
    if to == "review":
        from apps.workflows import engine

        req = engine.submit(request, "comms.broadcast", title=f"Broadcast {b.number}: {b.title} ({b.recipient_count} people)"[:160], description=b.purpose[:1000],
                            resource_type="comms.broadcast", resource_id=str(b.pk),
                            metadata={"recipients": b.recipient_count, "channels": b.channels, "sod_exclude": [str(request.user.pk)]})
        b.approval = req
        b.save(update_fields=["approval", "recipient_count", "updated_at"])
    elif to == "sending":
        if b.scheduled_at and b.scheduled_at > timezone.now():
            b.status = "scheduled"
            b.save(update_fields=["status", "updated_at"])
            return
        send_broadcast(b, request.user)
    elif to == "cancelled":
        Delivery.objects.filter(source_type="broadcast", source_id=str(b.pk), status="queued").update(status="cancelled")
    else:
        b.save(update_fields=["recipient_count", "updated_at"])


def render(tpl: CommTemplate | None, body: str, values: dict) -> tuple[str, str]:
    text = tpl.body if tpl else body
    subject = tpl.subject if tpl else ""
    missing = [v for v in VAR_RX.findall(text + subject) if not str(values.get(v) or "").strip()]
    if missing:
        raise DomainError(f"Missing values: {', '.join(sorted(set(missing)))}.", code="missing_variable")
    fill = lambda t: VAR_RX.sub(lambda m: str(values.get(m.group(1)))[:500], t)  # noqa: E731
    return fill(subject), fill(text)


def send_broadcast(b: Broadcast, user):
    users = list(audience_users(b.organization, b.audience))
    subject, body = render(b.template, b.body, {"organization": b.organization.name, "sender": _n(b.sender) or "", "message": b.body})
    b.status, b.sent_at, b.recipient_count = "sending", timezone.now(), len(users)
    b.save(update_fields=["status", "sent_at", "recipient_count", "updated_at"])
    enqueue(b.organization, "broadcast", b.pk, users, title=(subject or b.title)[:160], body=body, link="/communications", comm_type=b.comm_type,
            channels=b.channels or None, key_prefix="broadcast")
    process_queue(b.organization, limit=300)
    if not Delivery.objects.filter(source_type="broadcast", source_id=str(b.pk), status="queued").exists():
        b.status = "sent"
        b.save(update_fields=["status", "updated_at"])
    ev(b, "sent", f"Sent to {len(users)} people", user, "approved", b.status)


@on_decision("comms.broadcast")
def _bc_decided(req, outcome):
    if outcome == "resubmitted":
        return
    b = Broadcast.objects.filter(pk=req.resource_id, approval_id=req.pk, status="review").first()
    if b is None:
        return
    from apps.assurance.core import decider

    b.status = "approved" if outcome == "approved" else "draft"
    b.save(update_fields=["status", "updated_at"])
    ev(b, "status", f"Approval {outcome}", decider(req), "review", b.status)


# ---------------------------------------------------------------------------------------------------------------------
# Templates
def tpl_validate(t: CommTemplate):
    used = set(VAR_RX.findall(t.body + " " + t.subject))
    bad = used - set(SAFE_VARIABLES)
    if bad:
        _bad(f"Only safe variables can be used: {', '.join(sorted(bad))} is not allowed.", code="invalid_template", field="body")
    t.variables = sorted(used)
    if t.channel == "sms" and len(t.body) > 480:
        _bad("SMS templates are limited to 480 characters.", field="body")
    if t.translation_of_id and t.translation_of.language == t.language:
        _bad("A translation needs a different language.", field="language")


def tpl_saved(ctx, request, t, data, changed=None):
    tpl_validate(t)
    if changed and {"body", "subject"} & set(changed) and t.status == "approved":
        t.version += 1
        t.status = "draft"
    t.save()


def tpl_after(ctx, request, t: CommTemplate, from_, to, data):
    if to == "review":
        from apps.workflows import engine

        t.approval = engine.submit(request, "comms.template", title=f"Template {t.number} v{t.version}: {t.name}"[:160], description=t.body[:1000],
                                   resource_type="comms.template", resource_id=str(t.pk), metadata={"sod_exclude": [str(request.user.pk)]})
        t.save(update_fields=["approval", "updated_at"])


def no_manual_approve(label):
    def guard(ctx, request, obj, to, data):
        if to == "approved":
            raise DomainError(f"{label} are approved through the approval engine.", code="invalid_transition", status_code=409)
    return guard


def _decided(model, key):
    @on_decision(key)
    def _f(req, outcome):
        if outcome == "resubmitted":
            return
        x = model.objects.filter(pk=req.resource_id, approval_id=req.pk, status="review").first()
        if x is None:
            return
        from apps.assurance.core import decider

        x.status = "approved" if outcome == "approved" else "draft"
        x.save(update_fields=["status", "updated_at"])
        ev(x, "status", f"Approval {outcome}", decider(req), "review", x.status)
    return _f


_decided(CommTemplate, "comms.template")
_decided(Correspondence, "comms.correspondence")


# ---------------------------------------------------------------------------------------------------------------------
# Correspondence
def corr_visible(ctx, qs):
    if ctx.has("communications.correspondence.approve"):
        return qs
    return qs.filter(Q(owner=ctx.user) | Q(classification="internal"))


def corr_guard(ctx, request, c: Correspondence, to, data):
    if to == "approved":
        raise DomainError("Correspondence is approved through the approval engine.", code="invalid_transition", status_code=409)
    if to == "sent":
        if c.direction != "outgoing" or c.status != "approved":
            raise DomainError("Only approved outgoing correspondence can be sent.", code="invalid_transition", status_code=409)
        if not c.recipient_address:
            _bad("Add the recipient's address.", field="recipient_address")
    if to == "review" and c.direction == "outgoing" and not c.body.strip():
        _bad("Write the letter first.", field="body")
    if to == "responded" and not (c.response_required or c.direction == "incoming"):
        _bad("No response was required.")


def corr_after(ctx, request, c: Correspondence, from_, to, data):
    if to == "review":
        from apps.workflows import engine

        c.approval = engine.submit(request, "comms.correspondence", title=f"{c.number}: {c.subject}"[:160], description=c.body[:1000],
                                   resource_type="comms.correspondence", resource_id=str(c.pk),
                                   metadata={"kind": c.kind, "recipient": c.recipient_name, "sod_exclude": [str(request.user.pk)]})
        c.save(update_fields=["approval", "updated_at"])
    elif to == "sent":
        Delivery.objects.get_or_create(organization=c.organization, idempotency_key=f"correspondence:{c.pk}:{c.channel}", defaults={
            "source_type": "correspondence", "source_id": str(c.pk), "address": c.recipient_address, "channel": c.channel, "title": c.subject[:160],
            "body": c.body, "priority": 3})
        process_queue(c.organization, limit=50)
        d = Delivery.objects.get(organization=c.organization, idempotency_key=f"correspondence:{c.pk}:{c.channel}")
        if d.status in ("failed", "rejected"):
            c.status = "approved"
            c.save(update_fields=["status", "updated_at"])
            raise DomainError(f"Not sent: {d.get_failure_display() or 'delivery failed'}. It stays approved — fix the channel or address and send again.",
                              code="delivery_failed", status_code=409)
        c.sent_at = timezone.now()
        c.save(update_fields=["sent_at", "updated_at"])
    elif to == "responded":
        c.responded_at = timezone.now()
        c.save(update_fields=["responded_at", "updated_at"])
        if c.in_reply_to_id:
            Correspondence.objects.filter(pk=c.in_reply_to_id).update(status="responded", responded_at=timezone.now())


# ---------------------------------------------------------------------------------------------------------------------
# Meetings
def meetings_for(ctx, qs=None):
    qs = qs if qs is not None else Meeting.objects.filter(organization=ctx.organization)
    if ctx.has("communications.meeting.manage"):
        return qs
    return qs.filter(Q(organizer=ctx.user) | Q(participants=ctx.user)).distinct()


def meeting_created(ctx, request, m: Meeting, data):
    if m.ends_at and m.ends_at <= m.starts_at:
        _bad("The meeting must end after it starts.", field="ends_at")
    m.participants.add(request.user)
    users = list(m.participants.exclude(pk=request.user.pk))
    enqueue(m.organization, "meeting", m.pk, users, title=f"Meeting invitation: {m.title}"[:160],
            body=f"{timezone.localtime(m.starts_at):%d %b %Y %H:%M}{' · ' + m.location if m.location else ''}", link=f"/communications/meetings?open={m.pk}",
            key_prefix="meeting-invite")
    process_queue(m.organization, limit=200)


def meeting_after(ctx, request, m: Meeting, from_, to, data):
    if to == "cancelled":
        users = list(m.participants.exclude(pk=request.user.pk))
        enqueue(m.organization, "meeting", m.pk, users, title=f"Cancelled: {m.title}"[:160], body=str(data.get("reason") or ""), key_prefix="meeting-cancel")
        process_queue(m.organization, limit=200)


def meeting_tasks(ctx, request, m: Meeting) -> list[dict]:
    """Action items → workflow tasks for participants (owners must be attendees)."""
    from apps.workflows.models import Task
    from django.utils.dateparse import parse_date

    if not (m.organizer_id == ctx.user.pk or ctx.has("communications.meeting.manage")):
        raise DomainError("Only the organizer creates tasks from this meeting.", code="permission_denied", status_code=403)
    attendees = {str(u) for u in m.participants.values_list("pk", flat=True)}
    out, items = [], []
    from apps.users.models import User

    for it in m.action_items or []:
        it = dict(it)
        if not it.get("task_id") and str(it.get("owner_id") or "") in attendees and str(it.get("text") or "").strip():
            due = parse_date(str(it.get("due") or ""))
            t = Task.objects.create(organization=m.organization, title=str(it["text"])[:160], description=f"From meeting {m.number}: {m.title}",
                                    assignee=User.objects.get(pk=it["owner_id"]), created_by=request.user, module="communications",
                                    link_path=f"/communications/meetings?open={m.pk}", source_type="communications.meeting", source_id=str(m.pk),
                                    due_at=timezone.make_aware(datetime.combine(due, datetime.min.time())) if due else None)
            it["task_id"] = str(t.pk)
            out.append({"task": str(t.pk), "title": t.title})
        items.append(it)
    m.action_items = items
    m.save(update_fields=["action_items", "updated_at"])
    return out


def meeting_summary(ctx, m: Meeting) -> dict:
    lines = [ln.strip() for ln in f"{m.notes}\n{m.decisions}".splitlines() if ln.strip()]
    out = summarize(lines)
    m.ai_summary = "\n".join(["Key points:", *[f"- {x}" for x in out["keyPoints"]], "Decisions:", *[f"- {x}" for x in out["decisions"]]])
    m.ai_summary_reviewed = False
    m.save(update_fields=["ai_summary", "ai_summary_reviewed", "updated_at"])
    return out


def file_meeting_notes(ctx, request, m: Meeting):
    """Formal minutes become a draft document in Documents & Knowledge (which owns it from then on)."""
    from django.core.files.base import ContentFile

    from apps.knowledge import core as kc
    from apps.knowledge.models import DocumentType

    ctx.require("documents.document.create")
    if m.notes_document_id:
        return m.notes_document
    t = DocumentType.objects.filter(organization=m.organization, key="meeting-minutes", status="active").first()
    if t is None:
        _bad("Set up the “meeting-minutes” document type first.")
    body = (f"MEETING MINUTES — {m.title}\nDate: {timezone.localtime(m.starts_at):%d %b %Y %H:%M}\n"
            f"Attendees: {', '.join(_n(u) for u in m.participants.all())}{'; ' + m.external_participants if m.external_participants else ''}\n\n"
            f"Agenda\n{m.agenda}\n\nNotes\n{m.notes}\n\nDecisions\n{m.decisions}\n\nRisks\n{m.risks}\n\nAction items\n"
            + "\n".join(f"- {i.get('text')} (due {i.get('due') or '—'})" for i in m.action_items or []))
    with transaction.atomic():
        d, _ = kc.create_with_file(ctx, request, {"doc_type_id": str(t.pk), "title": f"Minutes: {m.title}"[:200]},
                                   ContentFile(body.encode("utf-8"), name=f"minutes-{m.number}.txt"))
        d.metadata = {**(d.metadata or {}), "meeting": m.number}
        d.save(update_fields=["metadata", "updated_at"])
        m.notes_document = d
        m.save(update_fields=["notes_document", "updated_at"])
    record(request, "communications.meeting.filed", category="data", module="communications", resource=m, new={"document": d.number})
    return d


# ---------------------------------------------------------------------------------------------------------------------
# Inbox, health, jobs
def inbox(ctx) -> list[dict]:
    items = []
    for c in conversations_for(ctx).filter(participants__user=ctx.user, participants__left_at__isnull=True, status="active").distinct()[:100]:
        n = unread_count(ctx.user, c)
        if n:
            items.append({"source": "Internal message" if not c.has_external else "Conversation with external participants", "type": "conversation",
                          "id": str(c.pk), "title": c.name or _direct_name(ctx, c), "count": n, "at": c.last_message_at,
                          "path": f"/communications/conversations/{c.pk}"})
    for x in Correspondence.objects.filter(organization=ctx.organization, owner=ctx.user, response_required=True, responded_at__isnull=True).exclude(
            status__in=["closed", "cancelled", "responded"])[:30]:
        items.append({"source": "Correspondence", "type": "correspondence", "id": str(x.pk), "title": f"{x.number} · {x.subject}", "due": x.due_on,
                      "at": x.created_at, "path": f"/communications/correspondence?open={x.pk}"})
    from apps.workspace.announcements import visible_for

    for a in visible_for(ctx):
        ack = getattr(a, "_ack", None)
        if a.requires_ack and not (ack and ack.acknowledged_at):
            items.append({"source": "Announcement", "type": "announcement", "id": str(a.pk), "title": a.title, "at": a.starts_at, "path": "/",
                          "needsAck": True})
    for m in meetings_for(ctx, Meeting.objects.filter(organization=ctx.organization, status="scheduled", starts_at__date=timezone.localdate()))[:10]:
        items.append({"source": "Meeting", "type": "meeting", "id": str(m.pk), "title": m.title, "at": m.starts_at, "path": f"/communications/meetings?open={m.pk}"})
    return sorted(items, key=lambda x: x.get("at") or timezone.now(), reverse=True)


def _direct_name(ctx, c):
    other = c.participants.exclude(user=ctx.user).select_related("user").first()
    return _n(other.user) if other else "Direct message"


def health(org) -> dict:
    now = timezone.now()
    day = Delivery.objects.filter(organization=org, created_at__gte=now - timedelta(hours=24))
    total = day.count()
    failed = day.filter(status__in=["failed", "bounced", "rejected"]).count()
    lat = [(d.sent_at - d.created_at).total_seconds() for d in day.filter(sent_at__isnull=False).only("sent_at", "created_at")[:2000]]
    return {"providers": [{"id": str(p.pk), "channel": p.get_channel_display(), "name": p.name, "provider": p.provider, "status": p.status,
                           "receipts": p.delivery_receipts, "external": p.external} for p in ChannelProvider.objects.filter(organization=org)],
            "queue": Delivery.objects.filter(organization=org, status="queued").count(), "deliveries24h": total, "failed24h": failed,
            "failureRate": round(failed * 100 / total, 1) if total else 0, "avgLatencySeconds": round(sum(lat) / len(lat), 1) if lat else None,
            "failures": dict(day.exclude(failure="").values_list("failure").annotate(n=Count("id"))),
            "byChannel": dict(day.values_list("channel").annotate(n=Count("id"))),
            "rateLimited24h": CommsEvent.objects.filter(organization=org, kind="rate_limited", created_at__gte=now - timedelta(hours=24)).count(),
            "flagged24h": Message.objects.filter(conversation__organization=org, created_at__gte=now - timedelta(hours=24)).exclude(flags=[]).count(),
            "openReports": MessageReport.objects.filter(organization=org, status="open").count(),
            "note": "Health and volumes only — administrators don't see message content here."}


def jobs(org) -> dict:
    """Every few minutes: due scheduled broadcasts, the delivery queue, meeting reminders. Daily: offboarding clean-up, retention."""
    from apps.access.models import OSAccount

    now = timezone.now()
    out = {"broadcasts": 0}
    for b in Broadcast.objects.filter(organization=org, status="scheduled", scheduled_at__lte=now):
        b.status = "approved"
        send_broadcast(b, None)
        out["broadcasts"] += 1
    for b in Broadcast.objects.filter(organization=org, status="sending"):
        if not Delivery.objects.filter(source_type="broadcast", source_id=str(b.pk), status="queued").exists():
            b.status = "sent"
            b.save(update_fields=["status", "updated_at"])
    out["queue"] = process_queue(org)
    reminders = 0
    for m in Meeting.objects.filter(organization=org, status="scheduled", reminder_sent=False, starts_at__gt=now, starts_at__lte=now + timedelta(minutes=30)):
        reminders += enqueue(org, "meeting", m.pk, list(m.participants.all()), title=f"Starting soon: {m.title}"[:160], link=f"/communications/meetings?open={m.pk}",
                             key_prefix="meeting-reminder")
        m.reminder_sent = True
        m.save(update_fields=["reminder_sent", "updated_at"])
    out["reminders"] = reminders
    gone = Participant.objects.filter(conversation__organization=org, left_at__isnull=True).filter(
        Q(user__is_active=False) | ~Q(user__os_account__status=OSAccount.Status.ACTIVE))
    out["offboarded"] = 0
    for p in gone.select_related("conversation"):
        p.left_at = now
        p.save(update_fields=["left_at", "updated_at"])
        _system(p.conversation, "A participant's access ended (account deactivated or suspended). Their messages are kept.")
        if p.conversation.owner_id == p.user_id:
            nxt = p.conversation.participants.filter(left_at__isnull=True, role__in=["owner", "moderator", "member"]).exclude(user=p.user).first()
            if nxt:
                Conversation.objects.filter(pk=p.conversation_id).update(owner=nxt.user)
                Participant.objects.filter(pk=nxt.pk).update(role="owner")
        out["offboarded"] += 1
    s = settings_for(org)
    out["retention"] = 0
    if s.message_retention_days:
        cut = now - timedelta(days=s.message_retention_days)
        out["retention"] = Message.objects.filter(conversation__organization=org, conversation__legal_hold=False, created_at__lt=cut).exclude(
            body="Removed under the retention policy.").update(body="Removed under the retention policy.", edits=[], mentions=[])
    return out


def seed_providers(org):
    for ch, name, prov, ext, status, notes in (
            ("in_app", "Business OS inbox", "Click notifications", False, "active", "Always on; delivery is confirmed when it reaches the inbox."),
            ("email", "Email", "Django email backend (EMAIL_HOST …)", True, "not_configured", "Activate once the email server settings are in place."),
            ("sms", "SMS", "", True, "not_configured", "Connect an SMS gateway adapter (apps.comms.core.sender('sms'))."),
            ("whatsapp", "WhatsApp Business", "", True, "not_configured", "Connect an approved WhatsApp Business provider adapter."),
            ("push", "Mobile push", "", True, "not_configured", "Connect a push adapter for the mobile apps."),
            ("webhook", "Webhooks", "", True, "not_configured", "Event delivery to approved systems (Integrations).")):
        ChannelProvider.objects.get_or_create(organization=org, channel=ch, name=name, defaults={"provider": prov, "external": ext, "status": status,
                                                                                                "notes": notes, "delivery_receipts": ch == "in_app",
                                                                                                "read_receipts": ch == "in_app"})

