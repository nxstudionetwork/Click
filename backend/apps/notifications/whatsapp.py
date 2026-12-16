"""
WhatsApp for Click.: sign-in codes (first choice, SMS is the second) and, for customers who opt in, order / ride /
booking updates and weekly recommendations.

Pick the provider with CLICK_WHATSAPP_PROVIDER; keys come from environment variables, never from code:

  ""          WhatsApp off: codes go by SMS, no WhatsApp updates (production default until you configure it)
  "console"   development only: messages are written to the API log
  "meta"      WhatsApp Cloud API (Meta's official API). WHATSAPP_ACCESS_TOKEN, WHATSAPP_PHONE_NUMBER_ID and the names of
              your approved templates:
                WHATSAPP_OTP_TEMPLATE     authentication template: body {{1}} = code, copy-code button
                WHATSAPP_UPDATE_TEMPLATE  utility template: body {{1}} = title, {{2}} = detail, URL button suffix = link
                WHATSAPP_OFFER_TEMPLATE   marketing template: same shape as the update template
              optional WHATSAPP_TEMPLATE_LANG (default "en"), WHATSAPP_API_VERSION (default "v21.0")
  "dotted.path.ToYourSender"   any other WhatsApp provider (Gupshup, MSG91, Interakt, ...): a class with
              send_template(phone_e164, kind, params, link) -> provider message id

WhatsApp only allows business-started messages through pre-approved templates, and marketing messages only to people
who opted in, so updates and offers are sent only after the customer switches them on in Settings (consent is
recorded with the time). Messages are queued (WhatsAppMessage) and delivered by `click_jobs --messages`, so a slow
provider never delays an order; a failed send is retried a few times, then marked failed.
"""

from __future__ import annotations

import json
import logging
import os
import urllib.request

from django.conf import settings
from django.utils.module_loading import import_string

logger = logging.getLogger("click.whatsapp")
TIMEOUT = 8
KINDS = ("otp", "update", "offer")


class WhatsAppUnavailable(Exception):
    pass


class ConsoleWhatsAppSender:
    """Development only. Hard-wired off when DEBUG is off."""

    name = "console"

    def send_template(self, phone: str, kind: str, params: list[str], link: str = "") -> str:
        if not settings.DEBUG:
            raise WhatsAppUnavailable("console sender is development-only")
        text = " · ".join(params) + (f"  [{link}]" if link else "")
        logger.warning("[development WhatsApp %s] to %s: %s", kind, phone, text)
        print(f"\n[development WhatsApp {kind}] to {phone}: {text}\n", flush=True)
        return "console"


class MetaCloudSender:
    """WhatsApp Cloud API (graph.facebook.com) with approved message templates."""

    name = "meta"

    def __init__(self):
        env = {k: os.environ.get(k, "").strip() for k in ("WHATSAPP_ACCESS_TOKEN", "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_OTP_TEMPLATE")}
        missing = [k for k, v in env.items() if not v]
        if missing:
            raise WhatsAppUnavailable(f"missing settings: {', '.join(missing)}")
        self.token, self.number_id = env["WHATSAPP_ACCESS_TOKEN"], env["WHATSAPP_PHONE_NUMBER_ID"]
        self.templates = {"otp": env["WHATSAPP_OTP_TEMPLATE"], "update": os.environ.get("WHATSAPP_UPDATE_TEMPLATE", "").strip(),
                          "offer": os.environ.get("WHATSAPP_OFFER_TEMPLATE", "").strip()}
        self.lang = os.environ.get("WHATSAPP_TEMPLATE_LANG", "en").strip() or "en"
        self.url = f"https://graph.facebook.com/{os.environ.get('WHATSAPP_API_VERSION', 'v21.0').strip()}/{self.number_id}/messages"

    def payload(self, phone: str, kind: str, params: list[str], link: str = "") -> dict:
        name = self.templates.get(kind)
        if not name:
            raise WhatsAppUnavailable(f"no template configured for {kind}")
        components = [{"type": "body", "parameters": [{"type": "text", "text": p} for p in params]}]
        if kind == "otp":  # the copy-code button carries the code too
            components.append({"type": "button", "sub_type": "url", "index": "0", "parameters": [{"type": "text", "text": params[0]}]})
        elif link:
            components.append({"type": "button", "sub_type": "url", "index": "0", "parameters": [{"type": "text", "text": link.lstrip("/")}]})
        return {"messaging_product": "whatsapp", "to": phone.lstrip("+"), "type": "template",
                "template": {"name": name, "language": {"code": self.lang}, "components": components}}

    def send_template(self, phone: str, kind: str, params: list[str], link: str = "") -> str:
        body = json.dumps(self.payload(phone, kind, params, link)).encode()
        req = urllib.request.Request(self.url, data=body, method="POST",
                                     headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:  # noqa: S310 — fixed provider URL
                data = json.loads(r.read().decode("utf-8") or "{}")
        except Exception as e:  # noqa: BLE001
            logger.error("whatsapp request failed: %s", e)
            raise WhatsAppUnavailable("provider request failed") from e
        try:
            return data["messages"][0]["id"]
        except (KeyError, IndexError, TypeError) as e:
            raise WhatsAppUnavailable("unexpected provider response") from e


SENDERS = {"meta": MetaCloudSender}


def current():
    """The configured sender, or None when WhatsApp isn't set up (no provider, or its keys are missing)."""
    path = getattr(settings, "CLICK_WHATSAPP_PROVIDER", "")
    if not path:
        return None
    if path == "console":
        return ConsoleWhatsAppSender() if settings.DEBUG else None
    try:
        return SENDERS[path]() if path in SENDERS else import_string(path)()
    except WhatsAppUnavailable as e:
        logger.error("WhatsApp provider %s is not ready: %s", path, e)
        return None


# --- updates and recommendations (opt-in, queued) ------------------------------------------------------------------

# Categories sent as WhatsApp updates to customers who switched updates on. Offers go only with the offers opt-in.
UPDATE_CATEGORIES = {"orders", "rides", "deliveries", "bookings", "payments", "wallet", "support"}
MAX_ATTEMPTS = 3


def verified_phone(customer) -> str:
    """WhatsApp goes only to the number the customer proved they own at sign-in."""
    u = customer.user
    return u.phone if u.phone and u.phone_verified else ""


def queue_for(notification) -> None:
    """Called for every new in-app notification: queues its WhatsApp copy when the customer opted in."""
    from .models import NotificationPreference, WhatsAppMessage

    pref = NotificationPreference.objects.filter(customer=notification.customer).only("whatsapp_updates", "whatsapp_offers").first()
    if not pref:
        return
    kind = "update" if notification.category in UPDATE_CATEGORIES and pref.whatsapp_updates else \
        "offer" if notification.category == "offers" and pref.whatsapp_offers else ""
    if not kind:
        return
    phone = verified_phone(notification.customer)
    if not phone:
        return
    WhatsAppMessage.objects.create(customer=notification.customer, phone=phone, kind=kind,
                                   params=[notification.title[:60], (notification.body or notification.title)[:160]],
                                   link_path=notification.link_path)


def deliver_pending(limit: int = 200) -> dict:
    """Sends queued messages (oldest first). Safe to run often and in parallel: each row is claimed under a lock."""
    from django.db import transaction
    from django.utils import timezone

    from .models import WhatsAppMessage

    sender = current()
    if sender is None:
        return {"whatsapp_sent": 0, "whatsapp_waiting": WhatsAppMessage.objects.filter(status="queued").count()}
    sent = failed = 0
    for _ in range(limit):
        with transaction.atomic():
            m = WhatsAppMessage.objects.select_for_update(skip_locked=True).filter(status="queued").order_by("created_at").first()
            if m is None:
                break
            m.attempts += 1
            try:
                m.provider_message_id = sender.send_template(m.phone, m.kind, list(m.params), m.link_path)[:100]
                m.status, m.sent_at, m.error = "sent", timezone.now(), ""
                sent += 1
            except Exception as e:  # noqa: BLE001 — one bad message must not stop the queue
                m.error = str(e)[:200]
                if m.attempts >= MAX_ATTEMPTS:
                    m.status = "failed"
                    failed += 1
            m.save(update_fields=["attempts", "provider_message_id", "status", "sent_at", "error", "updated_at"])
            if m.status == "queued":
                break  # provider trouble: leave the rest for the next run
    return {"whatsapp_sent": sent, "whatsapp_failed": failed}


def weekly_recommendations(limit_customers: int = 5000) -> int:
    """At most one recommendation a week, only to customers who opted in to offers on WhatsApp. Picks come from the
    same transparent rules as the app (stores like ones you ordered from, then highly rated), each with its reason."""
    from datetime import timedelta

    from django.utils import timezone

    from apps.stores.recommendations import recommend_stores

    from .models import NotificationPreference, WhatsAppMessage

    since = timezone.now() - timedelta(days=7)
    queued = 0
    prefs = NotificationPreference.objects.filter(whatsapp_offers=True).select_related("customer__user")[:limit_customers]
    for p in prefs:
        if WhatsAppMessage.objects.filter(customer=p.customer, kind="offer", created_at__gte=since).exists():
            continue
        picks = recommend_stores(p.customer, "restaurant", limit=1)
        if not picks:
            continue
        s, reason = picks[0]["store"], picks[0]["reason"]
        phone = verified_phone(p.customer)
        if not phone:
            continue
        WhatsAppMessage.objects.create(customer=p.customer, phone=phone, kind="offer",
                                       params=[f"Try {s.name}"[:60], f"{reason}. Open Click. to see the menu."[:160]],
                                       link_path=f"/stores/{s.slug}")
        queued += 1
    return queued
