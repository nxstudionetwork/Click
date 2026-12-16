"""Communications API (/api/v1/os/comms/*). The web app shows it at /communications.

Unified inbox, conversations (direct, group, team channels) with threads, mentions, reactions, edits with history,
retraction, internal notes, reports and AI assistance (summaries and reply drafts — never sent automatically);
governed announcements (draft → approval → publish, emergency with a recorded reason), template preview, meeting tasks,
summaries and minutes filed to Documents, personal preferences, delivery health, settings and the job runner.
Registers are served under r/<kind>."""

from __future__ import annotations

from datetime import time

from django.db.models import Count, Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.response import Response

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance.views import FinView

from . import core
from .models import AnnouncementControl, Broadcast, CommPreference, CommTemplate, Conversation, Correspondence, Meeting, Message, MessageReport, Participant
from .regs import REGISTRY

P = "/communications"
NAV = [
    ("work", "Communicate", [("home", "Inbox", P, None), ("messages", "Messages", f"{P}/conversations", "communications.message.create"),
                             ("channels", "Channels", f"{P}/channels", "communications.channel.view"),
                             ("announcements", "Announcements", f"{P}/announcements", "communications.announcement.view|communications.announcement.create"),
                             ("meetings", "Meetings", f"{P}/meetings", "communications.meeting.view"),
                             ("correspondence", "Correspondence", f"{P}/correspondence", "communications.correspondence.view")]),
    ("send", "Outreach", [("broadcasts", "Broadcasts", f"{P}/broadcasts", "communications.broadcast.view"),
                          ("templates", "Templates", f"{P}/templates", "communications.template.view")]),
    ("me", "My settings", [("preferences", "My preferences", f"{P}/preferences", None)]),
    ("admin", "Administration", [("health", "Delivery health", f"{P}/health", "communications.delivery.view"),
                                 ("deliveries", "Delivery log", f"{P}/deliveries", "communications.delivery.view"),
                                 ("providers", "Channels & providers", f"{P}/providers", "communications.channel.view"),
                                 ("all", "All conversations", f"{P}/admin/conversations", "communications.channel.configure"),
                                 ("moderation", "Moderation", f"{P}/moderation", "communications.message.moderate"),
                                 ("settings", "Settings", f"{P}/settings", "communications.settings.view")]),
]


def _allowed(ctx, perm):
    return perm is None or any(ctx.has(p) for p in perm.split("|"))


def _bad(msg, field=None):
    raise DomainError(msg, code="validation_error", details={field: [msg]} if field else None)


def _conv_row(ctx, c: Conversation):
    return {"id": str(c.pk), "number": c.number, "kind": c.kind, "name": c.name or core._direct_name(ctx, c), "topic": c.topic, "visibility": c.visibility,
            "external": c.has_external, "unread": core.unread_count(ctx.user, c), "lastMessageAt": c.last_message_at, "status": c.status,
            "context": c.context, "member": Participant.objects.filter(conversation=c, user=ctx.user, left_at__isnull=True).exists()}


class NavView(FinView):
    def get(self, request):
        ctx = self.authz
        return Response({"sections": [{"key": k, "label": lbl, "items": vis} for k, lbl, items in NAV
                                      if (vis := [{"key": a, "label": b, "path": c} for a, b, c, perm in items if _allowed(ctx, perm)])]})


class HomeView(FinView):
    def get(self, request):
        ctx = self.authz
        items = core.inbox(ctx)
        today = timezone.localdate()
        meetings = core.meetings_for(ctx, Meeting.objects.filter(organization=ctx.organization, status="scheduled", starts_at__date__gte=today)
                                     ).order_by("starts_at")[:6]
        out = {"inbox": items, "kpis": {"unread": sum(i.get("count", 0) for i in items if i["type"] == "conversation"),
                                        "needsAck": sum(1 for i in items if i.get("needsAck")),
                                        "responsesDue": sum(1 for i in items if i["type"] == "correspondence"),
                                        "meetingsToday": sum(1 for i in items if i["type"] == "meeting")},
               "meetings": [{"id": str(m.pk), "number": m.number, "title": m.title, "startsAt": m.starts_at, "location": m.location} for m in meetings],
               "canMessage": ctx.has("communications.message.create")}
        if ctx.has("communications.delivery.view"):
            h = core.health(ctx.organization)
            out["health"] = {k: h[k] for k in ("queue", "deliveries24h", "failed24h", "failureRate", "openReports")}
        if ctx.has("communications.announcement.approve"):
            out["pendingAnnouncements"] = AnnouncementControl.objects.filter(organization=ctx.organization, status__in=["review", "approved"]).count()
        return Response(out)


class PeopleView(FinView):
    """People you can start a conversation with (active Business OS accounts in your organization)."""

    def get(self, request):
        from apps.access.models import OSAccount

        ctx = self.authz
        ctx.require("communications.message.create")
        q = str(request.query_params.get("q") or "").strip()
        qs = OSAccount.objects.filter(organization=ctx.organization, status="active", user__is_active=True).exclude(user=ctx.user).select_related("user")
        if core.is_external(ctx):  # external participants only see people they already talk to
            qs = qs.filter(user__in=Participant.objects.filter(conversation__participants__user=ctx.user, left_at__isnull=True).values("user"))
        if q:
            qs = qs.filter(Q(user__full_name__icontains=q) | Q(user__email__icontains=q))
        return Response({"results": [{"id": str(a.user_id), "name": a.user.full_name or a.user.email, "kind": a.kind, "external": a.kind != "employee"}
                                     for a in qs.order_by("user__full_name")[:30]]})


class ConversationsView(FinView):
    def get(self, request):
        ctx = self.authz
        qs = core.conversations_for(ctx).filter(status=request.query_params.get("status") or "active")
        kind = request.query_params.get("kind")
        if kind:
            qs = qs.filter(kind=kind)
        if request.query_params.get("browse") == "true":  # open channels I could join
            qs = qs.filter(kind="channel", visibility="open")
        else:
            qs = qs.filter(participants__user=ctx.user, participants__left_at__isnull=True)
        q = str(request.query_params.get("q") or "").strip()
        if q:
            qs = qs.filter(Q(name__icontains=q) | Q(topic__icontains=q) | Q(number__iexact=q))
        rows = [_conv_row(ctx, c) for c in qs.distinct().order_by("-last_message_at", "-created_at")[:100]]
        return Response({"results": rows, "canCreateChannel": ctx.has("communications.channel.view") and not core.is_external(ctx)})

    def post(self, request):
        ctx = self.authz
        c = core.create_conversation(ctx, request, request.data)
        return Response(_conv_row(ctx, c), status=201)


class ConversationView(FinView):
    def get(self, request, pk):
        ctx = self.authz
        c = core.get_conversation(ctx, pk, review=request.query_params.get("review") == "true", request=request)
        before = parse_datetime(str(request.query_params.get("before") or "")) if request.query_params.get("before") else None
        p = core.participant(ctx, c)
        thread = request.query_params.get("thread")
        out = _conv_row(ctx, c) | {
            "messages": core.messages_for(ctx, c, parent=thread, before=before), "thread": thread,
            "participants": [{"id": str(x.user_id), "name": core._n(x.user), "role": x.role} for x in
                             c.participants.filter(left_at__isnull=True).select_related("user")],
            "myRole": p.role if p else None, "muted": bool(p and p.muted), "legalHold": c.legal_hold, "posting": c.posting,
            "canManage": bool(p and p.role in ("owner", "moderator")) or ctx.has("communications.channel.configure"),
            "canPost": c.status == "active" and (p is not None or (c.kind == "channel" and c.visibility == "open")) and
                       (c.posting == "members" or bool(p and p.role in ("owner", "moderator"))),
            "reactions": list(core.REACTIONS), "reviewing": p is None and not (c.kind == "channel" and c.visibility == "open")}
        if p and not thread and not before:
            p.last_read_at = timezone.now()
            p.save(update_fields=["last_read_at", "updated_at"])
        return Response(out)


class PostMessageView(FinView):
    def post(self, request, pk):
        ctx = self.authz
        c = core.get_conversation(ctx, pk)
        m = core.post_message(ctx, request, c, request.data)
        return Response(core.message_json(ctx, m), status=201)


class ParticipantsView(FinView):
    def post(self, request, pk):
        ctx = self.authz
        c = core.get_conversation(ctx, pk)
        core.add_participant(ctx, request, c, request.data.get("user_id"), request.data.get("role") if request.data.get("role") == "moderator" else "member")
        return Response({"ok": True}, status=201)


class ParticipantView(FinView):
    def delete(self, request, pk, user_id):
        ctx = self.authz
        c = core.get_conversation(ctx, pk)
        core.remove_participant(ctx, request, c, user_id)
        return Response(status=204)


class MuteView(FinView):
    def post(self, request, pk):
        ctx = self.authz
        p = core.participant(ctx, core.get_conversation(ctx, pk))
        if p is None:
            _bad("Join the conversation first.")
        p.muted = not p.muted
        p.save(update_fields=["muted", "updated_at"])
        return Response({"muted": p.muted})


class AssistView(FinView):
    def get(self, request, pk, what):
        ctx = self.authz
        if what not in ("summary", "draft"):
            raise DomainError("Not found.", code="not_found", status_code=404)
        c = core.get_conversation(ctx, pk)
        if core.participant(ctx, c) is None:
            raise DomainError("Join the conversation first.", code="permission_denied", status_code=403)
        out = core.summarize_conversation(ctx, c) if what == "summary" else core.draft_reply(ctx, c)
        record(request, f"communications.ai.{what}", category="data", module="communications", resource=c, new={"conversation": c.number})
        return Response(out)


def _message(ctx, pk) -> Message:
    m = Message.objects.filter(pk=pk, conversation__organization=ctx.organization).select_related("conversation").first()
    if m is None or not core.conversations_for(ctx, Conversation.objects.filter(pk=m.conversation_id)).exists() or (
            m.kind == "note" and core.is_external(ctx)):
        raise DomainError("Not found.", code="not_found", status_code=404)
    return m


class MessageView(FinView):
    def patch(self, request, pk):
        ctx = self.authz
        m = core.edit_message(ctx, request, _message(ctx, pk), str(request.data.get("body") or ""))
        return Response(core.message_json(ctx, m))

    def delete(self, request, pk):
        ctx = self.authz
        core.retract_message(ctx, request, _message(ctx, pk))
        return Response(status=204)


class ReactView(FinView):
    def post(self, request, pk):
        ctx = self.authz
        return Response({"added": core.react(ctx, _message(ctx, pk), str(request.data.get("emoji") or ""))})


class ReportView(FinView):
    def post(self, request, pk):
        ctx = self.authz
        m = _message(ctx, pk)
        reason = request.data.get("reason")
        if reason not in dict(MessageReport._meta.get_field("reason").choices):
            _bad("Choose a reason.", "reason")
        r = MessageReport.objects.create(organization=ctx.organization, number=core.num(ctx.organization, "comms_report"), message=m, reporter=request.user,
                                         reason=reason, comment=str(request.data.get("comment") or "")[:2000])
        from apps.access.models import RolePermission

        mods = RolePermission.objects.filter(role__organization=ctx.organization, permission__code="communications.message.moderate",
                                             role__assignments__is_active=True).values_list("role__assignments__user", flat=True).distinct()
        from apps.users.models import User

        for u in User.objects.filter(pk__in=list(mods)[:20]):
            core.notify(u, "business", f"Message reported: {r.get_reason_display()}", link=f"{P}/moderation?open={r.pk}", module="communications",
                        dedupe_key=f"comms-report-{r.pk}-{u.pk}")
        record(request, "communications.message.reported", category="security", module="communications", resource=m.conversation, new={"report": r.number})
        return Response({"number": r.number}, status=201)


# ---------------------------------------------------------------------------------------------------------------------
class AnnouncementsView(FinView):
    def get(self, request):
        ctx = self.authz
        if not (ctx.has("communications.announcement.view") or ctx.has("communications.announcement.create")):
            raise DomainError("You don't have permission to do this.", code="permission_denied", status_code=403)
        qs = AnnouncementControl.objects.filter(organization=ctx.organization).select_related("announcement", "publisher", "announcement__created_by")
        if not ctx.has("communications.announcement.view"):
            qs = qs.filter(announcement__created_by=ctx.user)
        st = request.query_params.get("status")
        if st:
            qs = qs.filter(status=st)
        return Response({"results": [core.ann_json(x, ctx) for x in qs.order_by("-created_at")[:100]],
                         "canCreate": ctx.has("communications.announcement.create"), "canApprove": ctx.has("communications.announcement.approve"),
                         "canEmergency": ctx.has("communications.emergency.send"),
                         "levels": [{"value": k, "label": v} for k, v in AnnouncementControl.LEVELS]})

    def post(self, request):
        ctx = self.authz
        ctrl = core.create_announcement(ctx, request, request.data)
        if ctrl.level == "emergency" and request.data.get("publish_now"):
            ctrl = core.announcement_action(ctx, request, ctrl, "publish", request.data)
        return Response(core.ann_json(ctrl, ctx), status=201)


class AnnouncementActionView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        ctrl = AnnouncementControl.objects.filter(organization=ctx.organization, pk=pk).select_related("announcement").first()
        if ctrl is None:
            raise DomainError("Not found.", code="not_found", status_code=404)
        if action in ("submit", "withdraw_review") and ctrl.announcement.created_by_id != ctx.user.pk and not ctx.has("communications.announcement.approve"):
            raise DomainError("Only the author can do this.", code="permission_denied", status_code=403)
        return Response(core.ann_json(core.announcement_action(ctx, request, ctrl, action, request.data), ctx))


class TemplatePreviewView(FinView):
    def post(self, request, pk):
        ctx = self.authz
        ctx.require("communications.template.view")
        t = CommTemplate.objects.filter(organization=ctx.organization, pk=pk).first()
        if t is None:
            raise DomainError("Not found.", code="not_found", status_code=404)
        vals = request.data.get("values") if isinstance(request.data.get("values"), dict) else {}
        vals = {k: v for k, v in vals.items() if k in core.SAFE_VARIABLES}
        subject, body = core.render(t, "", vals)
        return Response({"subject": subject, "body": body, "length": len(body)})


class MeetingActionView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        m = REGISTRY.get(ctx, REGISTRY.kind("meetings"), pk)
        if action == "tasks":
            return Response({"created": core.meeting_tasks(ctx, request, m)})
        if not (m.organizer_id == ctx.user.pk or ctx.has("communications.meeting.manage")):
            raise DomainError("Only the organizer can do this.", code="permission_denied", status_code=403)
        if action == "summary":
            return Response(core.meeting_summary(ctx, m) | {"assistance": True})
        if action == "review-summary":
            m.ai_summary_reviewed = True
            m.save(update_fields=["ai_summary_reviewed", "updated_at"])
            return Response({"ok": True})
        if action == "file":
            d = core.file_meeting_notes(ctx, request, m)
            return Response({"id": str(d.pk), "number": d.number}, status=201)
        raise DomainError("Not found.", code="not_found", status_code=404)


# ---------------------------------------------------------------------------------------------------------------------
PREF_FIELDS = ("email", "sms", "push", "whatsapp", "digest", "quiet_start", "quiet_end", "language")


def _t(v):
    return v.strftime("%H:%M") if v else None


class PreferencesView(FinView):
    def get(self, request):
        ctx = self.authz
        p = CommPreference.objects.get_or_create(user=ctx.user, defaults={"organization": ctx.organization})[0]
        acct = getattr(ctx.user, "os_account", None)
        return Response({f: (_t(getattr(p, f)) if f.startswith("quiet") else getattr(p, f)) for f in PREF_FIELDS} | {
            "mutedTypes": ((acct.preferences or {}).get("notifications", {}) if acct else {}).get("muted", []),
            "note": "Preferences choose how you hear about ordinary messages. Emergency and security messages, approvals and mandatory notices still "
                    "reach you. Marketing consent is managed separately."})

    def patch(self, request):
        ctx = self.authz
        p = CommPreference.objects.get_or_create(user=ctx.user, defaults={"organization": ctx.organization})[0]
        d = request.data
        for f in ("email", "sms", "push", "whatsapp"):
            if f in d:
                setattr(p, f, str(d[f]).lower() in ("true", "1", "yes"))
        if "digest" in d:
            if d["digest"] not in ("off", "daily", "weekly"):
                _bad("Choose off, daily or weekly.", "digest")
            p.digest = d["digest"]
        for f in ("quiet_start", "quiet_end"):
            if f in d:
                if not d[f]:
                    setattr(p, f, None)
                    continue
                try:
                    hh, mm = str(d[f]).split(":")[:2]
                    setattr(p, f, time(int(hh), int(mm)))
                except (ValueError, TypeError):
                    _bad("Use HH:MM.", f)
        if "language" in d:
            p.language = str(d["language"])[:10]
        p.save()
        record(request, "communications.preferences.changed", category="data", module="communications", new={f: str(getattr(p, f)) for f in PREF_FIELDS})
        return Response({f: (_t(getattr(p, f)) if f.startswith("quiet") else getattr(p, f)) for f in PREF_FIELDS})


class HealthView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("communications.delivery.view")
        out = core.health(ctx.organization)
        out["recentBroadcasts"] = [{"id": str(b.pk), "number": b.number, "title": b.title, "status": b.status, "recipients": b.recipient_count,
                                    "deliveries": core.delivery_stats("broadcast", b.pk)}
                                   for b in Broadcast.objects.filter(organization=ctx.organization).exclude(status="draft").order_by("-created_at")[:5]]
        out["responsesOverdue"] = Correspondence.objects.filter(organization=ctx.organization, response_required=True, responded_at__isnull=True,
                                                                due_on__lt=timezone.localdate()).exclude(status__in=["closed", "cancelled"]).count()
        out["conversations"] = dict(Conversation.objects.filter(organization=ctx.organization, status="active").values_list("kind").annotate(n=Count("id")))
        return Response(out)


SETTINGS_FIELDS = ("messages_per_minute", "bulk_approval_threshold", "max_broadcast_recipients", "org_sends_per_hour", "edit_window_minutes",
                   "message_retention_days", "quiet_start", "quiet_end", "allow_external_participants", "retry_limit")
LIMITS = {"messages_per_minute": (1, 600), "bulk_approval_threshold": (1, 100000), "max_broadcast_recipients": (1, 500000),
          "org_sends_per_hour": (10, 10000000), "edit_window_minutes": (0, 1440), "message_retention_days": (30, 36500), "retry_limit": (0, 10)}


def _settings_json(s):
    return {f: (_t(getattr(s, f)) if f.startswith("quiet") else getattr(s, f)) for f in SETTINGS_FIELDS}


class SettingsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("communications.settings.view")
        return Response(_settings_json(core.settings_for(ctx.organization)) | {"canConfigure": ctx.has("communications.settings.configure")})

    def patch(self, request):
        ctx = self.authz
        ctx.require("communications.settings.configure")
        s = core.settings_for(ctx.organization)
        before = _settings_json(s)
        d = request.data
        for f, (lo, hi) in LIMITS.items():
            if f in d:
                if f == "message_retention_days" and d[f] in (None, ""):
                    s.message_retention_days = None
                    continue
                try:
                    v = int(d[f])
                except (TypeError, ValueError):
                    _bad("Use a whole number.", f)
                if not lo <= v <= hi:
                    _bad(f"Between {lo} and {hi}.", f)
                setattr(s, f, v)
        for f in ("quiet_start", "quiet_end"):
            if f in d:
                try:
                    setattr(s, f, time(*map(int, str(d[f]).split(":")[:2])) if d[f] else None)
                except (TypeError, ValueError):
                    _bad("Use HH:MM.", f)
        if "allow_external_participants" in d:
            s.allow_external_participants = str(d["allow_external_participants"]).lower() in ("true", "1", "yes")
        s.save()
        after = _settings_json(s)
        record(request, "communications.settings.changed", category="config", module="communications", old=before, new=after)
        return Response(after)


class JobsView(FinView):
    def post(self, request):
        ctx = self.authz
        ctx.require("communications.settings.configure")
        out = core.jobs(ctx.organization)
        record(request, "communications.jobs.run", category="config", module="communications", new={k: str(v) for k, v in out.items()})
        return Response(out)
