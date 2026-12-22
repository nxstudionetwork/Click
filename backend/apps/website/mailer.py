"""Emails for website enquiries: a confirmation to the visitor and a notification to the Click. team.

Delivery is configured with environment variables, so no code changes are needed per environment:

    CLICK_SMTP_HOST, CLICK_SMTP_PORT (587), CLICK_SMTP_USER, CLICK_SMTP_PASSWORD, CLICK_SMTP_TLS (1)
    CLICK_MAIL_FROM            e.g. "Click. <hello@click.in>"   (default: the support address)
    CLICK_WEBSITE_NOTIFY_EMAIL where new enquiries are sent     (default: CLICK_SUPPORT_EMAIL)

With Gmail, use an App Password (Google account > Security > App passwords), host smtp.gmail.com, port 587.
Without CLICK_SMTP_HOST, development prints the emails to the server console and production skips them; tests use
Django's in-memory outbox. Sending never blocks or fails the contact form.
"""

import logging
import os
from html import escape

from django.conf import settings
from django.core.mail import EmailMultiAlternatives, get_connection

log = logging.getLogger(__name__)


def _support() -> str:
    return getattr(settings, "CLICK_SUPPORT_EMAIL", "") or "click.startup2026@gmail.com"


def _from() -> str:
    return os.environ.get("CLICK_MAIL_FROM") or f"Click. <{_support()}>"


def team_inbox() -> str:
    return os.environ.get("CLICK_WEBSITE_NOTIFY_EMAIL") or _support()


def _connection():
    if "locmem" in getattr(settings, "EMAIL_BACKEND", ""):  # tests
        return get_connection()
    host = os.environ.get("CLICK_SMTP_HOST", "")
    if host:
        return get_connection(
            "django.core.mail.backends.smtp.EmailBackend", host=host, port=int(os.environ.get("CLICK_SMTP_PORT", "587")),
            username=os.environ.get("CLICK_SMTP_USER", ""), password=os.environ.get("CLICK_SMTP_PASSWORD", ""),
            use_tls=os.environ.get("CLICK_SMTP_TLS", "1") == "1", timeout=10)
    if settings.DEBUG:
        return get_connection("django.core.mail.backends.console.EmailBackend")
    return None


def _html(title: str, intro: str, rows: list[tuple[str, str]], outro: str) -> str:
    table = "".join(
        f'<tr><td style="padding:6px 12px 6px 0;color:#64748b;white-space:nowrap;vertical-align:top">{escape(k)}</td>'
        f'<td style="padding:6px 0;color:#0f172a">{escape(v).replace(chr(10), "<br>")}</td></tr>' for k, v in rows if v)
    return f"""<!doctype html><html><body style="margin:0;background:#f1f5f9;font-family:Segoe UI,Arial,sans-serif">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:32px 12px">
<table role="presentation" width="560" cellpadding="0" cellspacing="0" style="max-width:560px;background:#fff;border-radius:16px;overflow:hidden">
<tr><td style="background:#0a0f33;padding:22px 28px;color:#fff;font-size:22px;font-weight:800">Click<span style="color:#fbbf24">.</span></td></tr>
<tr><td style="padding:28px"><h1 style="margin:0 0 12px;font-size:20px;color:#0f172a">{escape(title)}</h1>
<p style="margin:0 0 18px;color:#334155;line-height:1.55">{escape(intro)}</p>
<table role="presentation" cellpadding="0" cellspacing="0" style="font-size:14px;line-height:1.5">{table}</table>
<p style="margin:18px 0 0;color:#334155;line-height:1.55">{escape(outro)}</p></td></tr>
<tr><td style="padding:16px 28px;background:#f8fafc;color:#94a3b8;font-size:12px">Click. · A startup by IFX Group</td></tr>
</table></td></tr></table></body></html>"""


def _send(conn, subject: str, to: list[str], text: str, html: str, reply_to: list[str] | None = None) -> bool:
    msg = EmailMultiAlternatives(subject, text, _from(), to, reply_to=reply_to, connection=conn)
    msg.attach_alternative(html, "text/html")
    return msg.send(fail_silently=False) == 1


def send_enquiry_emails(e) -> bool:
    """Confirmation to the visitor and notification to the team. Returns True when the confirmation went out."""
    conn = _connection()
    if conn is None:
        log.info("Website enquiry %s: email not configured (set CLICK_SMTP_HOST); no emails sent.", e.reference)
        return False
    topic = e.get_topic_display()
    rows = [("Reference", e.reference), ("Topic", topic), ("Name", e.name), ("Email", e.email), ("Phone", e.phone),
            ("Business", e.organization), ("City", e.city), ("Message", e.message)]
    first = e.name.split()[0] if e.name else "there"
    sent = False
    try:
        sent = _send(
            conn, f"We’ve received your message · {e.reference}", [e.email],
            f"Hi {first},\n\nThanks for contacting Click. We’ve received your message ({topic}) and will reply to this "
            f"email address, usually within 2 working days.\n\nYour reference: {e.reference}\n\nYour message:\n{e.message}\n\n— Team Click.",
            _html(f"Thanks, {first}. We’ve got your message.",
                  "We’ll reply to this email address, usually within 2 working days. Quote your reference if you write again.",
                  rows[:2] + [("Message", e.message)], "— Team Click."),
            reply_to=[team_inbox()])
    except Exception:  # noqa: BLE001 — never fail the form because mail is down
        log.exception("Website enquiry %s: confirmation email failed", e.reference)
    try:
        _send(conn, f"[Website] {topic} from {e.name} · {e.reference}", [team_inbox()],
              "\n".join(f"{k}: {v}" for k, v in rows if v) + f"\nPage: {e.page}\nBusiness OS: {e.os_record or '—'}",
              _html(f"New website enquiry: {topic}", "Reply to this email to answer the visitor directly.",
                    rows + [("Page", e.page), ("Business OS", e.os_record)], "Also in Django admin › Website › Enquiries."),
              reply_to=[e.email])
    except Exception:  # noqa: BLE001
        log.exception("Website enquiry %s: team notification failed", e.reference)
    return sent
