"""
Integrations rules and services.

* Events: only catalogued, active event types are published; data is checked against the type's schema, de-duplicated
  by idempotency key and numbered in order. Active subscriptions whose filter matches get a Delivery each.
* Outgoing webhooks are signed (`X-Click-Signature: t=<unix>,v1=<HMAC-SHA256 of "<t>.<body>">`, `X-Click-Event-Id`),
  production URLs must be public HTTPS (no private or loopback addresses). Only retryable errors (network, timeout,
  rate limit, provider) are retried, with back-off; the rest — and retries that run out — go to the dead-letter queue,
  where authorized people inspect, replay, discard or resolve them. Financial events are never replayed without approval.
  Sandbox endpoints never leave Click: a simulated receiver answers as configured.
* Incoming webhooks check, in order: endpoint active, rate limit, timestamp (replay window), signature, JSON, message ID
  (duplicates are acknowledged and ignored), accepted event type and schema. Every call is recorded.
* Connections use a circuit breaker: repeated failures open it (requests stop), after a cool-down one request tests
  recovery (half-open), success closes it.
* Sync: records are read from the connection, mapped and transformed, validated, de-duplicated and resolved against
  earlier links. Changes to fields Click owns are never applied silently: the mapping's conflict policy decides, and
  "manual" raises a conflict. Imports are staged; the owning module applies them (no direct database coupling).
* Reconciliation keeps transaction value, customer payment, partner amount, Click commission and fee, taxes, gateway fee,
  refunds and net payable apart — never one "revenue" number. Finance decides the accounting.
* Secrets never pass through: credentials are references (apps.sysadmin); `env:` references are resolved on the server
  at the moment of use. Logs mask credentials and personal data, and keep payloads only when the integration allows it.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import os
import re
import socket
import time
import uuid
from datetime import timedelta
from decimal import Decimal

from django.conf import settings as dj
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import Max
from django.utils import timezone

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance import ledger
from apps.workflows.hooks import on_decision
from apps.workspace.notify import notify

from . import catalog
from .models import (ApiClient, ApiDefinition, Connection, Delivery, Event, EventType, ExternalLink, InboundMessage, Integration, IntegrationEvent,
                     IntegrationLog, Mapping, Subscription, SyncConflict, SyncJob, SyncRecord, WebhookEndpoint)

SERIES = {"int_connection": "CON-", "int_integration": "INT-", "int_api": "API-", "int_client": "APC-", "int_event_type": "EVT-",
          "int_webhook": "WHK-", "int_subscription": "SUB-", "int_delivery": "DLV-", "int_mapping": "MAP-", "int_sync": "SYN-",
          "int_conflict": "CNF-", "int_recon": "REC-"}
RETRYABLE = {"network", "timeout", "rate_limit", "provider"}
BACKOFF_MIN = [1, 5, 15, 60, 240, 720]
CIRCUIT_THRESHOLD = 5
CIRCUIT_COOLDOWN = timedelta(minutes=5)
DISABLE_AFTER = 20  # consecutive failed deliveries before an endpoint is disabled
SENSITIVE = re.compile(r"(pass|secret|token|api_?key|authorization|card|cvv|otp|pin\b|aadhaar|pan_?no|account_?number|ifsc)", re.I)
FIN_KEYS = ["transaction_value", "customer_payment", "partner_amount", "click_commission", "click_platform_fee", "taxes", "gateway_fee", "refunds",
            "net_payable"]
TYPES = {"string": str, "number": (int, float, Decimal), "list": list, "bool": bool, "object": dict}


class IntegrationError(Exception):
    def __init__(self, message, error_class="system", status=None):
        super().__init__(message)
        self.error_class, self.status = error_class, status


def _n(u):
    return (u.full_name or u.email) if u else None


def num(org, key):
    return ledger.next_number(org, key)


def ev(obj, kind, reason="", actor=None, from_="", to=""):
    IntegrationEvent.objects.create(organization_id=obj.organization_id, record_type=type(obj).__name__.lower(), record_id=str(obj.pk), kind=kind[:20],
                                    from_status=from_ or "", to_status=to or "", reason=(reason or "")[:1000],
                                    actor=actor if getattr(actor, "pk", None) else None)


def _bad(msg, field=None, code="validation_error", status=400):
    raise DomainError(msg, code=code, details={field: [msg]} if field else None, status_code=status)


def environment() -> str:
    from apps.sysadmin.core import environment as env

    return env()


def classify(status: int | None) -> str:
    if status is None:
        return "network"
    if status == 401:
        return "authentication"
    if status == 403:
        return "authorization"
    if status == 429:
        return "rate_limit"
    if status in (408, 504):
        return "timeout"
    if status == 409:
        return "business"
    if 400 <= status < 500:
        return "validation"
    return "provider"


# ---------------------------------------------------------------------------------------------------------------------
# Masking and logging
def _mask_value(k, v):
    if v in (None, ""):
        return v
    s = str(v)
    if "@" in s:
        name, _, dom = s.partition("@")
        return f"{name[:1]}•••@{dom}"
    digits = re.sub(r"\D", "", s)
    if len(digits) >= 6:
        return "•••" + digits[-4:]
    return "•••"


def mask(data, pii=()):
    """Credentials are removed, personal fields partly hidden, everything else kept."""
    if isinstance(data, dict):
        out = {}
        for k, v in data.items():
            if SENSITIVE.search(str(k)):
                out[k] = "[hidden]"
            elif k in pii:
                out[k] = _mask_value(k, v)
            else:
                out[k] = mask(v, pii)
        return out
    if isinstance(data, list):
        return [mask(x, pii) for x in data[:50]]
    return data


def log(org, kind, operation, outcome, *, integration=None, connection=None, api_client=None, direction="outbound", status_code=None, error_class="",
        latency_ms=None, summary="", payload=None, pii=(), correlation_id=""):
    keep = payload is not None and integration is not None and integration.payload_logging
    return IntegrationLog.objects.create(
        organization_id=getattr(org, "pk", org), integration=integration, connection=connection, api_client=api_client, kind=kind, direction=direction,
        operation=operation[:120], outcome=outcome, status_code=status_code, error_class=error_class or "", latency_ms=latency_ms,
        correlation_id=correlation_id[:64], summary=summary[:300], payload=mask(payload, pii) if keep else None)


# ---------------------------------------------------------------------------------------------------------------------
# Catalog per organization
def install_catalog(org) -> None:
    for key, (name, owner, fields, required, pii, fin) in catalog.EVENTS.items():
        if not EventType.objects.filter(organization=org, key=key).exists():
            EventType.objects.create(organization=org, number=num(org, "int_event_type"), key=key, name=name, owner_module=owner,
                                     schema={"fields": fields, "required": required}, pii_fields=pii, financial=fin)
    for key, name, path, owner, audience, scopes, rate in catalog.APIS:
        if not ApiDefinition.objects.filter(organization=org, key=key).exists():
            ApiDefinition.objects.create(organization=org, number=num(org, "int_api"), key=key, name=name, version="v1", base_path=path,
                                         owner_module=owner, audience=audience, scopes=scopes, rate_limit_per_min=rate, status="active")


def schema_check(schema: dict) -> None:
    fields = schema.get("fields") if isinstance(schema, dict) else None
    if not isinstance(fields, dict) or not fields:
        _bad('Schema needs "fields": {"name": "string" | "number" | "list" | "bool" | "object"}.', "schema")
    bad = [f for f, t in fields.items() if t not in TYPES]
    if bad:
        _bad(f"Unknown type for: {', '.join(bad)}.", "schema")
    missing = [f for f in schema.get("required", []) if f not in fields]
    if missing:
        _bad(f"Required fields not in the schema: {', '.join(missing)}.", "schema")


def validate_data(et: EventType, data) -> list[str]:
    if not isinstance(data, dict):
        return ["Event data must be an object."]
    fields, errors = et.schema.get("fields", {}), []
    for f in et.schema.get("required", []):
        if data.get(f) in (None, ""):
            errors.append(f"{f} is required.")
    for f, v in data.items():
        t = fields.get(f)
        if t and v is not None and not (isinstance(v, TYPES[t]) and not (t == "number" and isinstance(v, bool))):
            errors.append(f"{f} must be a {t}.")
    return errors


def _matches(flt: dict, data: dict) -> bool:
    for k, v in (flt or {}).items():
        have = data.get(k)
        if isinstance(v, list):
            if str(have) not in {str(x) for x in v}:
                return False
        elif str(have) != str(v):
            return False
    return True


def publish(org, type_key: str, data: dict, *, source: str, subject: str = "", idempotency_key: str | None = None, occurred_at=None,
            strict: bool = True) -> Event | None:
    """Record an event and queue deliveries to matching subscriptions. Unknown or deprecated types are not published."""
    et = EventType.objects.filter(organization=org, key=type_key, status="active").first()
    if et is None:
        if strict:
            raise IntegrationError(f"{type_key} isn't an active event type in the catalog.", "validation")
        return None
    errors = validate_data(et, data)
    if errors:
        raise IntegrationError("; ".join(errors), "validation")
    known = et.schema.get("fields", {})
    clean = {k: v for k, v in data.items() if k in known}  # minimization: only catalogued fields travel
    key = (idempotency_key or f"{type_key}:{uuid.uuid4().hex}")[:120]
    found = Event.objects.filter(organization=org, idempotency_key=key).first()
    if found:
        return found
    try:
        with transaction.atomic():
            seq = (Event.objects.filter(organization=org).aggregate(m=Max("sequence"))["m"] or 0) + 1
            e = Event.objects.create(organization=org, type=type_key, version=et.version, source=source[:60], subject=subject[:120], data=clean,
                                     idempotency_key=key, sequence=seq, occurred_at=occurred_at or timezone.now())
            now = timezone.now()
            for sub in Subscription.objects.filter(organization=org, event_type=type_key, status="active", endpoint__status="active",
                                                   endpoint__direction="outbound").select_related("endpoint"):
                if _matches(sub.filter, clean):
                    Delivery.objects.create(organization=org, number=num(org, "int_delivery"), event=e, subscription=sub, endpoint=sub.endpoint,
                                            max_attempts=sub.max_attempts, next_attempt_at=now, simulated=sub.endpoint.environment != "production")
    except IntegrityError:  # the same key published concurrently
        return Event.objects.get(organization=org, idempotency_key=key)
    return e


def platform_org():
    """The organization that runs Click itself: marketplace events (orders, payments, partners) belong to it."""
    from apps.organization.models import Organization

    return Organization.objects.filter(code="click").first() or Organization.objects.order_by("created_at").first()


def safe_publish(org, type_key, data, **kw):
    """For bridges from other modules: an integration problem never breaks the business action."""
    try:
        if org is not None:
            return publish(org, type_key, data, strict=False, **kw)
    except Exception:  # noqa: BLE001
        return None
    return None


# ---------------------------------------------------------------------------------------------------------------------
# Secrets and signatures
def resolve_secret(cred) -> str | None:
    """Only `env:` references are resolvable in this deployment; vault/kms references need the platform's secret store."""
    if cred is None or cred.status != "active":
        return None
    if cred.expires_on and cred.expires_on < timezone.localdate():
        return None
    ref = cred.secret_ref or ""
    if ref.startswith("env:"):
        return os.environ.get(ref[4:]) or None
    return None


def sandbox_secret(ep: WebhookEndpoint) -> str:
    """A per-endpoint signing secret for sandbox endpoints only, derived on the server (never stored)."""
    return "whsec_sbx_" + hmac.new(dj.SECRET_KEY.encode(), f"sandbox:{ep.pk}".encode(), hashlib.sha256).hexdigest()[:32]


def signing_secret(ep: WebhookEndpoint) -> str | None:
    s = resolve_secret(ep.secret)
    if s:
        return s
    return sandbox_secret(ep) if ep.environment != "production" else None


def sign(secret: str, body: str, ts: int | None = None) -> str:
    ts = int(ts or time.time())
    mac = hmac.new(secret.encode(), f"{ts}.{body}".encode(), hashlib.sha256).hexdigest()
    return f"t={ts},v1={mac}"


def verify(secret: str, body: str, header: str, tolerance: int, now: float | None = None) -> str | None:
    """None when valid, otherwise the reason."""
    parts = dict(p.split("=", 1) for p in (header or "").split(",") if "=" in p)
    try:
        ts = int(parts.get("t", ""))
    except ValueError:
        return "Missing or malformed signature."
    if abs((now or time.time()) - ts) > tolerance:
        return "Timestamp outside the allowed window (possible replay)."
    want = hmac.new(secret.encode(), f"{ts}.{body}".encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(want, parts.get("v1", "")):
        return "Signature doesn't match."
    return None


def check_url(url: str, production: bool) -> None:
    """Outgoing webhook destinations: production must be public HTTPS (no private, loopback or link-local hosts)."""
    from urllib.parse import urlparse

    u = urlparse(url or "")
    if u.scheme not in ("https", "http") or not u.hostname:
        _bad("Give the full URL, e.g. https://partner.example.com/webhooks/click.", "url")
    if not production:
        return
    if u.scheme != "https":
        _bad("Production webhooks must use HTTPS.", "url")
    try:
        addrs = {ai[4][0] for ai in socket.getaddrinfo(u.hostname, u.port or 443, proto=socket.IPPROTO_TCP)}
    except OSError:
        _bad("That host can't be resolved.", "url")
    for a in addrs:
        ip = ipaddress.ip_address(a.split("%")[0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            _bad("Webhooks can't be sent to private or internal addresses.", "url")


# ---------------------------------------------------------------------------------------------------------------------
# Outgoing delivery
def _simulate(ep: WebhookEndpoint):
    behaviour = ep.sandbox_behaviour
    if behaviour == "timeout":
        raise IntegrationError("The receiver didn't answer within 10 seconds (simulated).", "timeout")
    return {"accept": 200, "reject": 400, "unauthorized": 401, "error": 500}.get(behaviour, 200)


def _post(url: str, body: str, headers: dict) -> int:
    import urllib.error
    import urllib.request

    req = urllib.request.Request(url, data=body.encode(), method="POST", headers={**headers, "Content-Type": "application/json",
                                                                                 "User-Agent": "Click-Webhooks/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310 (URL checked by check_url)
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except (TimeoutError, socket.timeout) as e:
        raise IntegrationError("The receiver didn't answer in time.", "timeout") from e
    except urllib.error.URLError as e:
        raise IntegrationError(f"Couldn't reach the receiver: {e.reason}"[:200], "network") from e


def envelope(e: Event) -> str:
    return json.dumps({"id": str(e.pk), "type": e.type, "version": e.version, "occurredAt": e.occurred_at.isoformat(), "sequence": e.sequence,
                       "subject": e.subject, "data": e.data}, sort_keys=True, default=str)


def send(ep: WebhookEndpoint, body: str, event_id: str) -> tuple[int, int]:
    """(status code, latency ms). Raises IntegrationError for transport problems."""
    t0 = time.monotonic()
    secret = signing_secret(ep)
    if secret is None:
        raise IntegrationError("The signing secret isn't available on the server.", "authentication")
    headers = {"X-Click-Signature": sign(secret, body), "X-Click-Event-Id": event_id}
    if ep.environment != "production":
        code = _simulate(ep)
    else:
        check_url(ep.url, True)
        code = _post(ep.url, body, headers)
    return code, int((time.monotonic() - t0) * 1000) + (35 if ep.environment != "production" else 0)


def attempt(d: Delivery) -> Delivery:
    ep, now = d.endpoint, timezone.now()
    if ep.status == "paused":
        d.next_attempt_at = now + timedelta(minutes=15)
        d.save(update_fields=["next_attempt_at", "updated_at"])
        return d
    if ep.status != "active":
        d.status, d.error_class, d.last_error = "dead_lettered", "system", f"Endpoint {ep.get_status_display().lower()}."
        d.save(update_fields=["status", "error_class", "last_error", "updated_at"])
        return d
    d.attempts += 1
    code, latency, err_cls, err = None, None, "", ""
    try:
        code, latency = send(ep, envelope(d.event), str(d.event_id))
        if not 200 <= code < 300:
            err_cls, err = classify(code), f"Receiver answered {code}."
    except IntegrationError as e:
        err_cls, err = e.error_class, str(e)
    except DomainError as e:
        err_cls, err = "validation", str(e)
    d.response_code, d.latency_ms = code, latency
    if not err_cls:
        d.status, d.delivered_at, d.error_class, d.last_error, d.next_attempt_at = "delivered", now, "", "", None
        ep.consecutive_failures = 0
    else:
        d.error_class, d.last_error = err_cls, err[:300]
        ep.consecutive_failures += 1
        if err_cls in RETRYABLE and d.attempts < d.max_attempts:
            d.status = "retrying"
            d.next_attempt_at = now + timedelta(minutes=BACKOFF_MIN[min(d.attempts - 1, len(BACKOFF_MIN) - 1)])
        else:
            d.status, d.next_attempt_at = "dead_lettered", None
    ep.last_delivery_at = now
    if ep.consecutive_failures >= DISABLE_AFTER and ep.status == "active":
        ep.status, ep.disabled_reason = "disabled", f"Disabled after {DISABLE_AFTER} failed deliveries in a row."
        ev(ep, "status", ep.disabled_reason, None, "active", "disabled")
        if ep.owner_id:
            notify(ep.owner, "alert", f"Webhook {ep.number} disabled after repeated failures"[:160], link=f"/integrations/webhooks?open={ep.pk}",
                   module="integrations")
    ep.save(update_fields=["consecutive_failures", "last_delivery_at", "status", "disabled_reason", "updated_at"])
    d.save()
    integ = ep.integration
    log(d.organization_id, "webhook", f"deliver {d.event.type}", "success" if not err_cls else "failure", integration=integ, status_code=code,
        error_class=err_cls, latency_ms=latency, summary=f"{d.number} → {ep.name}: {err or 'delivered'}" + (" (sandbox)" if d.simulated else ""),
        correlation_id=str(d.event_id))
    if integ:
        Integration.objects.filter(pk=integ.pk).update(**({"last_success_at": now} if not err_cls else {"last_failure_at": now}))
    return d


def process_deliveries(org=None, limit=200) -> dict:
    qs = Delivery.objects.filter(status__in=("pending", "retrying"), next_attempt_at__lte=timezone.now()).select_related("endpoint", "event",
                                                                                                                     "endpoint__integration")
    if org is not None:
        qs = qs.filter(organization=org)
    out = {"delivered": 0, "retrying": 0, "dead_lettered": 0}
    for d in qs.order_by("next_attempt_at")[:limit]:
        d = attempt(d)
        if d.status in out:
            out[d.status] += 1
    return out


def replay_impact(d: Delivery) -> dict:
    et = EventType.objects.filter(organization_id=d.organization_id, key=d.event.type).first()
    same = Delivery.objects.filter(event=d.event, endpoint=d.endpoint)
    return {"eventType": d.event.type, "financial": bool(et and et.financial), "eventTypeActive": bool(et and et.status == "active"),
            "endpointActive": d.endpoint.status == "active", "alreadyDelivered": same.filter(status="delivered").count(),
            "pendingReplays": same.filter(status__in=("pending", "retrying", "awaiting_approval")).count(),
            "note": "The receiver gets the same event ID, so receivers that de-duplicate will ignore a second copy."}


def delivery_action(request, ctx, d: Delivery, action: str, reason: str = "") -> Delivery:
    reason = (reason or "").strip()
    if action == "retry":
        ctx.require("integrations.event.replay")
        if d.status != "retrying":
            _bad("Only deliveries waiting for a retry can be retried now.", code="invalid_transition", status=409)
        d.next_attempt_at = timezone.now()
        d.save(update_fields=["next_attempt_at", "updated_at"])
        return attempt(d)
    if action in ("discard", "resolve"):
        ctx.require("integrations.event.replay")
        if d.status != "dead_lettered":
            _bad("Only dead-lettered deliveries can be discarded or resolved.", code="invalid_transition", status=409)
        if not reason:
            _bad("Give a reason.", "reason")
        old = d.status
        d.status, d.resolved_by, d.resolution = ("discarded" if action == "discard" else "resolved"), request.user, reason[:300]
        d.save(update_fields=["status", "resolved_by", "resolution", "updated_at"])
        ev(d, action, reason, request.user, old, d.status)
        record(request, f"integrations.delivery.{action}", category="data", module="integrations", resource=d, metadata={"event": d.event.type})
        return d
    if action == "replay":
        ctx.require("integrations.event.replay")
        if d.status not in ("dead_lettered", "delivered", "discarded", "resolved"):
            _bad("This delivery is still in progress.", code="invalid_transition", status=409)
        impact = replay_impact(d)
        if not impact["eventTypeActive"]:
            _bad("The event type is no longer active, so it can't be replayed.", code="invalid_transition", status=409)
        if not impact["endpointActive"]:
            _bad("The endpoint isn't active. Re-activate it first.", code="invalid_transition", status=409)
        if impact["pendingReplays"]:
            _bad("A replay of this event to this endpoint is already in progress.", code="duplicate", status=409)
        if not reason:
            _bad("Give a reason for the replay.", "reason")
        r = Delivery.objects.create(organization_id=d.organization_id, number=num(ctx.organization, "int_delivery"), event=d.event,
                                    subscription=d.subscription, endpoint=d.endpoint, max_attempts=d.max_attempts, replay_of=d, simulated=d.simulated,
                                    status="awaiting_approval" if impact["financial"] else "pending",
                                    next_attempt_at=None if impact["financial"] else timezone.now())
        ev(d, "replay", reason, request.user)
        if impact["financial"]:
            from apps.workflows import engine

            r.approval = engine.submit(request, "integrations.replay", title=f"Replay financial event {d.event.type} to {d.endpoint.name}"[:160],
                                       description=f"{reason}\nDelivery {d.number}; event {d.event_id}. Already delivered "
                                                   f"{impact['alreadyDelivered']} time(s).", resource_type="integrations.delivery",
                                       resource_id=str(r.pk), metadata={"sod_exclude": [str(request.user.pk)]})
            r.save(update_fields=["approval", "updated_at"])
        record(request, "integrations.delivery.replay", category="data", module="integrations", resource=r,
               metadata={"event": d.event.type, "financial": impact["financial"], "of": d.number})
        return r
    _bad("Unknown action.", code="not_found", status=404)


@on_decision("integrations.replay")
def _replay_decided(req, outcome):
    if outcome == "resubmitted":
        return
    d = Delivery.objects.filter(pk=req.resource_id, approval_id=req.pk, status="awaiting_approval").first()
    if d is None:
        return
    from apps.assurance.core import decider

    who = decider(req)
    if outcome == "approved":
        d.status, d.next_attempt_at = "pending", timezone.now()
    else:
        d.status, d.resolution = "discarded", f"Replay {outcome}."
    d.save(update_fields=["status", "next_attempt_at", "resolution", "updated_at"])
    ev(d, "approval", f"Replay {outcome}", who, "awaiting_approval", d.status)


# ---------------------------------------------------------------------------------------------------------------------
# Incoming webhooks
def receive(endpoint_id, raw: bytes, headers) -> tuple[int, dict]:
    ep = WebhookEndpoint.objects.select_related("integration", "secret").filter(pk=endpoint_id, direction="inbound").first()
    if ep is None:
        return 404, {"error": "unknown_endpoint"}
    org = ep.organization_id

    def reject(code, reason, cls, msg_id="", sig=False, typ=""):
        InboundMessage.objects.create(organization_id=org, endpoint=ep, message_id=msg_id[:120], type=typ[:60], status="rejected", reason=reason[:200],
                                      error_class=cls, signature_valid=sig)
        log(org, "webhook", f"receive {typ or 'call'}", "failure", integration=ep.integration, direction="inbound", status_code=code, error_class=cls,
            summary=f"{ep.name}: {reason}", correlation_id=msg_id)
        return code, {"error": cls, "message": reason}

    if ep.status != "active":
        return reject(410, "This endpoint isn't active.", "authorization")
    bucket = f"int:in:{ep.pk}:{int(time.time() // 60)}"
    cache.add(bucket, 0, 120)
    try:
        used = cache.incr(bucket)
    except ValueError:
        used = 1
    if used > ep.rate_limit_per_min:
        return reject(429, "Too many calls — slow down.", "rate_limit")
    body = raw.decode("utf-8", errors="replace")
    secret = signing_secret(ep)
    if secret is None:
        return reject(503, "The signing secret isn't available on the server.", "system")
    problem = verify(secret, body, headers.get("X-Click-Signature", ""), ep.tolerance_seconds)
    if problem:
        return reject(401, problem, "authentication")
    try:
        msg = json.loads(body or "{}")
    except ValueError:
        return reject(400, "The body isn't valid JSON.", "validation", sig=True)
    msg_id = str(headers.get("X-Click-Event-Id") or msg.get("id") or "")[:120]
    typ = str(msg.get("type") or "")[:60]
    if not msg_id:
        return reject(400, "Give a unique message ID (X-Click-Event-Id).", "validation", sig=True, typ=typ)
    if InboundMessage.objects.filter(endpoint=ep, message_id=msg_id, status="accepted").exists():
        InboundMessage.objects.create(organization_id=org, endpoint=ep, message_id=msg_id, type=typ, status="duplicate", signature_valid=True,
                                      reason="Already processed — acknowledged, not processed again.")
        return 200, {"status": "duplicate", "id": msg_id}
    if ep.event_types and typ not in ep.event_types:
        return reject(422, f"This endpoint doesn't accept {typ or 'untyped'} events.", "validation", msg_id, True, typ)
    data = msg.get("data") if isinstance(msg.get("data"), dict) else {}
    try:
        e = publish(ep.organization, typ, data, source=f"webhook:{ep.number}", subject=str(msg.get("subject") or "")[:120],
                    idempotency_key=f"in:{ep.pk}:{msg_id}")
    except IntegrationError as err:
        return reject(422, str(err), err.error_class, msg_id, True, typ)
    et = EventType.objects.filter(organization_id=org, key=typ).first()
    keep = ep.integration is not None and ep.integration.payload_logging
    InboundMessage.objects.create(organization_id=org, endpoint=ep, message_id=msg_id, type=typ, status="accepted", signature_valid=True, event=e,
                                  data=mask(data, et.pii_fields if et else ()) if keep else {})
    log(org, "webhook", f"receive {typ}", "success", integration=ep.integration, direction="inbound", status_code=202,
        summary=f"{ep.name}: accepted {msg_id}", correlation_id=msg_id)
    if ep.integration_id:
        Integration.objects.filter(pk=ep.integration_id).update(last_success_at=timezone.now())
    return 202, {"status": "accepted", "id": msg_id, "event": str(e.pk)}


def test_webhook(request, ep: WebhookEndpoint) -> dict:
    """Outgoing: send a signed test call (simulated in sandbox). Incoming: run a signed sample through the full pipeline."""
    if ep.direction == "outbound":
        body = json.dumps({"id": f"test_{uuid.uuid4().hex[:12]}", "type": "integration.test", "data": {"message": "Test from Click"}})
        try:
            code, ms = send(ep, body, "test")
            ok, msg = 200 <= code < 300, f"Receiver answered {code}."
        except (IntegrationError, DomainError) as e:
            ok, msg, code, ms = False, str(e), None, None
        log(ep.organization_id, "test", "webhook test", "success" if ok else "failure", integration=ep.integration, status_code=code, latency_ms=ms,
            summary=f"{ep.name}: {msg}")
        return {"ok": ok, "message": msg + (" (sandbox — nothing left Click)" if ep.environment != "production" else ""), "latencyMs": ms}
    typ = (ep.event_types or ["customer.updated"])[0]
    et = EventType.objects.filter(organization_id=ep.organization_id, key=typ).first()
    sample = {f: ("TEST-1" if t == "string" else 1 if t == "number" else [] if t == "list" else True if t == "bool" else {})
              for f, t in (et.schema.get("fields", {}) if et else {}).items()}
    body = json.dumps({"id": f"test_{uuid.uuid4().hex[:12]}", "type": typ, "data": sample})
    secret = signing_secret(ep)
    if secret is None:
        return {"ok": False, "message": "The signing secret isn't available on the server."}
    code, out = receive(ep.pk, body.encode(), {"X-Click-Signature": sign(secret, body)})
    return {"ok": code in (200, 202), "message": f"{code}: {out.get('status') or out.get('message')}", "sample": json.loads(body)}


# ---------------------------------------------------------------------------------------------------------------------
# Connections and the circuit breaker
def call(conn: Connection, operation: str, fn, *, integration=None, kind="api"):
    now = timezone.now()
    if conn.circuit == "open":
        if conn.circuit_opened_at and now - conn.circuit_opened_at < CIRCUIT_COOLDOWN:
            log(conn.organization_id, "circuit", operation, "failure", integration=integration, connection=conn, error_class="provider",
                summary=f"{conn.name}: paused — the provider failed repeatedly; retrying after the cool-down.")
            raise IntegrationError("Paused: the provider has been failing. Click will test recovery shortly.", "provider")
        conn.circuit = "half_open"
        conn.save(update_fields=["circuit", "updated_at"])
    t0 = time.monotonic()
    try:
        result = fn()
    except IntegrationError as e:
        ms = int((time.monotonic() - t0) * 1000)
        conn.failure_count += 1
        conn.last_failure_at = now
        if conn.circuit == "half_open" or conn.failure_count >= CIRCUIT_THRESHOLD:
            opened = conn.circuit != "open"
            conn.circuit, conn.circuit_opened_at, conn.health = "open", now, "failed"
            if opened:
                log(conn.organization_id, "circuit", operation, "failure", integration=integration, connection=conn, error_class=e.error_class,
                    summary=f"{conn.name}: circuit opened after {conn.failure_count} failures.")
                if conn.owner_id:
                    notify(conn.owner, "alert", f"{conn.name}: requests paused after repeated failures"[:160],
                           link=f"/integrations/connections?open={conn.pk}", module="integrations")
        else:
            conn.health = "degraded"
        conn.save(update_fields=["failure_count", "last_failure_at", "circuit", "circuit_opened_at", "health", "updated_at"])
        log(conn.organization_id, kind, operation, "failure", integration=integration, connection=conn, error_class=e.error_class, status_code=e.status,
            latency_ms=ms, summary=f"{conn.name}: {e}")
        raise
    ms = int((time.monotonic() - t0) * 1000)
    conn.failure_count, conn.circuit, conn.circuit_opened_at, conn.health, conn.last_success_at = 0, "closed", None, "healthy", now
    conn.requests_today += 1
    conn.save(update_fields=["failure_count", "circuit", "circuit_opened_at", "health", "last_success_at", "requests_today", "updated_at"])
    log(conn.organization_id, kind, operation, "success", integration=integration, connection=conn, latency_ms=ms, summary=f"{conn.name}: {operation} ok")
    return result


def connection_checks(conn: Connection) -> list[dict]:
    from apps.sysadmin.core import cred_state

    cn = catalog.CONNECTORS.get(conn.connector)
    checks = [{"label": "Connector", "status": "ok" if cn else "error", "detail": cn.name if cn else "Unknown connector"}]
    if conn.environment not in ((cn.environments if cn else ()) or ("sandbox", "production")):
        checks.append({"label": "Environment", "status": "error", "detail": f"{cn.name} has no {conn.environment} environment."})
    if conn.auth_method != "none":
        if conn.credential is None:
            checks.append({"label": "Credential", "status": "error", "detail": "No credential linked."})
        else:
            st = cred_state(conn.credential)
            bad = conn.credential.status != "active" or st["health"] == "expired"
            checks.append({"label": "Credential", "status": "error" if bad else "warning" if st["health"] != "ok" else "ok",
                           "detail": f"{conn.credential.number} {conn.credential.name}: "
                                     + ("revoked" if conn.credential.status == "revoked" else humanize_health(st))})
            if conn.environment == "production" and not bad:
                found = resolve_secret(conn.credential) is not None
                checks.append({"label": "Secret on server", "status": "ok" if found else "error",
                               "detail": "Found" if found else f"{conn.credential.secret_ref} isn't set on this server."})
    if conn.environment == "production" and cn and cn.server:
        val = getattr(dj, cn.server, "")
        checks.append({"label": "Server configuration", "status": "ok" if val and val != "console" else "error",
                       "detail": f"{cn.server} = {val}" if val else f"{cn.server} isn't configured."})
    if conn.environment == "production" and cn and not cn.server and not cn.internal:
        checks.append({"label": "Live adapter", "status": "error",
                       "detail": "No live adapter for this connector is installed on the server yet — use the sandbox."})
    return checks


def humanize_health(st) -> str:
    if st["daysToExpiry"] is None:
        return "no expiry"
    return f"expired {-st['daysToExpiry']} days ago" if st["daysToExpiry"] < 0 else f"expires in {st['daysToExpiry']} days"


def test_connection(request, conn: Connection) -> dict:
    checks = connection_checks(conn)

    def run():
        failed = [c for c in checks if c["status"] == "error"]
        if failed:
            cls = "authentication" if failed[0]["label"] in ("Credential", "Secret on server") else "system"
            raise IntegrationError(f"{failed[0]['label']}: {failed[0]['detail']}", cls)
        return True

    ok, msg = True, "Connection works" + (" (sandbox — simulated provider)" if conn.environment != "production" else "")
    try:
        call(conn, "connection test", run, kind="test")
    except IntegrationError as e:
        ok, msg = False, str(e)
    now = timezone.now()
    old = conn.status
    conn.last_tested_at, conn.last_test_result = now, msg[:300]
    if ok and conn.status in ("pending", "failed", "expired"):
        conn.status = "active"
    elif not ok and conn.status != "revoked":
        conn.status = "expired" if "expired" in msg else "failed"
    conn.save(update_fields=["last_tested_at", "last_test_result", "status", "updated_at"])
    if old != conn.status:
        ev(conn, "status", msg, request.user if request else None, old, conn.status)
    return {"ok": ok, "message": msg, "checks": checks, "status": conn.status, "circuit": conn.circuit}


def reset_circuit(request, conn: Connection) -> Connection:
    old = conn.circuit
    conn.circuit, conn.failure_count, conn.circuit_opened_at = "closed", 0, None
    conn.save(update_fields=["circuit", "failure_count", "circuit_opened_at", "updated_at"])
    ev(conn, "circuit", "Circuit reset by hand", request.user, old, "closed")
    record(request, "integrations.connection.circuit_reset", category="config", module="integrations", resource=conn)
    return conn


# ---------------------------------------------------------------------------------------------------------------------
# Integration lifecycle
def needs_approval(i: Integration) -> list[str]:
    why = []
    if i.environment == "production":
        why.append("production")
    if i.financial:
        why.append("financial data")
    if i.personal_data:
        why.append("personal data")
    if i.data_classification in ("confidential", "restricted"):
        why.append(f"{i.data_classification} data")
    if i.kind == "partner":
        why.append("partner data sharing")
    cn = catalog.CONNECTORS.get(i.connector)
    if cn and cn.category == "banking":
        why.append("banking")
    return why


def governance_gaps(i: Integration) -> list[str]:
    """What a production integration must have before it goes live (spec §167)."""
    gaps = []
    for label, ok in (("Owner", i.owner_id), ("Technical owner", i.technical_owner_id), ("Business owner", i.business_owner_id),
                      ("Purpose", i.purpose.strip()), ("Connection", i.connection_id), ("Recovery procedure (runbook)", i.runbook.strip())):
        if not ok:
            gaps.append(label)
    if i.connection_id and i.connection.status != "active":
        gaps.append("A tested, active connection")
    if i.connection_id and i.connection.environment != i.environment:
        gaps.append("Connection in the same environment")
    return gaps


def activate(i: Integration, who) -> None:
    i.status, i.activated_at = "active", i.activated_at or timezone.now()
    i.save(update_fields=["status", "activated_at", "updated_at"])


@on_decision("integrations.change")
def _change_decided(req, outcome):
    if outcome == "resubmitted":
        return
    from apps.assurance.core import decider

    who = decider(req)
    rt = req.resource_type
    if rt == "integrations.integration":
        i = Integration.objects.filter(pk=req.resource_id, approval_id=req.pk, status="pending_approval").first()
        if i is None:
            return
        if outcome == "approved":
            activate(i, who)
        else:
            i.status = "testing"
            i.save(update_fields=["status", "updated_at"])
        ev(i, "approval", f"Activation {outcome}", who, "pending_approval", i.status)
        if i.owner_id:
            notify(i.owner, "approval_result", f"Integration {i.number} activation {outcome}"[:160], link=f"/integrations/integrations?open={i.pk}",
                   module="integrations")
    elif rt == "integrations.api_client":
        c = ApiClient.objects.filter(pk=req.resource_id, approval_id=req.pk, status="review").first()
        if c is None:
            return
        c.status = "active" if outcome == "approved" else "draft"
        c.save(update_fields=["status", "updated_at"])
        ev(c, "approval", f"Access {outcome}", who, "review", c.status)
        if c.owner_id:
            notify(c.owner, "approval_result", f"API client {c.number} {outcome}"[:160], link=f"/integrations/api-clients?open={c.pk}",
                   module="integrations")
    elif rt == "integrations.webhook":
        w = WebhookEndpoint.objects.filter(pk=req.resource_id, approval_id=req.pk, status="review").first()
        if w is None:
            return
        w.status = "active" if outcome == "approved" else "draft"
        w.save(update_fields=["status", "updated_at"])
        ev(w, "approval", f"Destination {outcome}", who, "review", w.status)


def submit_change(request, obj, kind: str, title: str, description: str):
    from apps.workflows import engine

    obj.approval = engine.submit(request, "integrations.change", title=title[:160], description=description[:1000], resource_type=f"integrations.{kind}",
                                 resource_id=str(obj.pk), metadata={"sod_exclude": [str(request.user.pk)]})
    obj.save(update_fields=["approval", "updated_at"])


def impact(i: Integration) -> dict:
    """What breaks if this integration fails: dependents (transitively), event subscriptions, modules and criticality."""
    seen, stack = {}, [i]
    while stack:
        cur = stack.pop()
        for d in cur.dependents.all():
            if d.pk not in seen and d.pk != i.pk:
                seen[d.pk] = d
                stack.append(d)
    cn = catalog.CONNECTORS.get(i.connector)
    modules = sorted({catalog.ENTITIES[e][1] for e in (cn.entities if cn else ()) if e in catalog.ENTITIES}
                     | {catalog.ENTITIES[m.click_entity][1] for m in i.mappings.all() if m.click_entity in catalog.ENTITIES})
    subs = Subscription.objects.filter(endpoint__integration=i, status="active")
    rank = {"low": 0, "medium": 1, "high": 2, "critical": 3}
    worst = max([i, *seen.values()], key=lambda x: rank[x.criticality]).criticality
    return {"dependents": [{"id": str(d.pk), "number": d.number, "name": d.name, "criticality": d.criticality, "status": d.status} for d in seen.values()],
            "subscriptions": [{"id": str(s.pk), "number": s.number, "event": s.event_type} for s in subs],
            "modules": modules, "highestCriticality": worst,
            "sharesConnection": [{"id": str(x.pk), "number": x.number, "name": x.name} for x in
                                 Integration.objects.filter(connection_id=i.connection_id).exclude(pk=i.pk)] if i.connection_id else []}


def health_of(i: Integration, hours=24) -> dict:
    since = timezone.now() - timedelta(hours=hours)
    # Rejected incoming calls (bad signature, wrong schema, too many calls) are the caller's problem, not the integration's.
    logs = list(IntegrationLog.objects.filter(integration=i, created_at__gte=since).exclude(kind="circuit")
                .exclude(direction="inbound", outcome="failure").values_list("outcome", "latency_ms"))
    total = len(logs)
    ok = sum(1 for o, _ in logs if o == "success")
    lat = sorted(x for _, x in logs if x is not None)
    p95 = lat[min(len(lat) - 1, int(len(lat) * 0.95))] if lat else None
    rate = round(ok * 100 / total, 1) if total else None
    if i.connection_id and i.connection.circuit == "open":
        h = "failed"
    elif rate is None:
        h = "unknown"
    elif rate < 80 and total >= 10:  # too few requests to call it failed; degraded at most
        h = "failed"
    elif rate < float(i.sla_success_pct) or (p95 is not None and p95 > i.sla_latency_ms):
        h = "degraded"
    else:
        h = "healthy"
    return {"health": h, "requests": total, "successRate": rate, "p95Ms": p95, "failures": total - ok}


def refresh_health(org) -> int:
    """Health from the last 24 hours; live integrations move between active, degraded and failed automatically."""
    changed = 0
    for i in Integration.objects.filter(organization=org, status__in=("active", "degraded", "failed")).select_related("connection"):
        h = health_of(i)["health"]
        target = {"healthy": "active", "unknown": i.status, "degraded": "degraded", "failed": "failed"}[h]
        if h != i.health or target != i.status:
            old = i.status
            i.health, i.status = h, target
            i.save(update_fields=["health", "status", "updated_at"])
            if old != target:
                ev(i, "health", f"Health {h}", None, old, target)
                changed += 1
                if target == "failed" and i.owner_id:
                    notify(i.owner, "alert", f"Integration {i.number} {i.name} is failing"[:160], link=f"/integrations/integrations?open={i.pk}",
                           module="integrations")
    return changed


def expire_credentials(org) -> int:
    """Connections whose credential expired: authentication expired; their live integrations too."""
    today, n = timezone.localdate(), 0
    for c in Connection.objects.filter(organization=org, status="active", credential__expires_on__lt=today):
        c.status, c.health = "expired", "failed"
        c.save(update_fields=["status", "health", "updated_at"])
        ev(c, "status", "Credential expired", None, "active", "expired")
        for i in c.integrations.filter(status__in=("active", "degraded")):
            old = i.status
            i.status = "auth_expired"
            i.save(update_fields=["status", "updated_at"])
            ev(i, "status", "Credential expired", None, old, "auth_expired")
        n += 1
    return n


# ---------------------------------------------------------------------------------------------------------------------
# Mapping and transformation
def _get(rec: dict, path: str):
    cur = rec
    for part in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


def transform(value, name: str):
    if value is None or not name:
        return value
    s = str(value)
    if name == "trim":
        return s.strip()
    if name == "upper":
        return s.strip().upper()
    if name == "lower":
        return s.strip().lower()
    if name == "title":  # acronyms such as LLP or GST stay as they are
        return " ".join(w if (w.isupper() and len(w) <= 4) else w.capitalize() for w in s.strip().split())
    if name == "digits":
        return re.sub(r"\D", "", s)
    if name == "phone_in":
        d = re.sub(r"\D", "", s)
        d = d[-10:] if len(d) >= 10 else d
        return f"+91{d}" if len(d) == 10 else None
    if name == "paise_to_rupees":
        return float(Decimal(s) / 100)
    if name == "rupees_to_paise":
        return int(Decimal(s) * 100)
    if name == "date_iso":
        return s[:10]
    if name == "bool":
        return s.strip().lower() in ("1", "true", "yes", "y")
    raise IntegrationError(f"Unknown transformation {name}.", "data")


def mapping_check(m: Mapping) -> None:
    if m.click_entity not in catalog.ENTITIES:
        _bad("Choose the Click record type.", "click_entity")
    if not isinstance(m.fields, list) or not m.fields:
        _bad("Map at least one field.", "fields")
    seen = set()
    for f in m.fields:
        if not isinstance(f, dict) or not f.get("click") or not f.get("external"):
            _bad('Each field needs "click" and "external".', "fields")
        if f["click"] in seen:
            _bad(f"{f['click']} is mapped twice.", "fields")
        seen.add(f["click"])
        if f.get("transform") and f["transform"] not in catalog.TRANSFORMS:
            _bad(f"Unknown transformation {f['transform']}.", "fields")
        if f.get("authority") and f["authority"] not in ("click", "external"):
            _bad('Authority is "click" or "external".', "fields")
    bad = [k for k in m.dedupe_keys if k not in seen]
    if bad:
        _bad(f"De-duplication keys must be mapped fields: {', '.join(bad)}.", "dedupe_keys")


def apply_mapping(m: Mapping, rec: dict) -> tuple[dict, list[str]]:
    out, errors = {}, []
    for f in m.fields:
        try:
            v = transform(_get(rec, f["external"]), f.get("transform", ""))
        except (IntegrationError, ArithmeticError, ValueError) as e:
            errors.append(f"{f['click']}: {e}")
            continue
        if f.get("required") and v in (None, ""):
            errors.append(f"{f['click']} is required.")
        out[f["click"]] = v
    return out, errors


def authority(m: Mapping, field: str) -> str:
    for f in m.fields:
        if f["click"] == field and f.get("authority"):
            return f["authority"]
    return "external" if m.source_of_truth == "external" else "click"


# ---------------------------------------------------------------------------------------------------------------------
# Sandbox provider data — deterministic, clearly simulated
SANDBOX_CONTACTS = [
    {"Id": "SBX-1001", "DisplayName": "  sharma traders ", "GSTIN": "36AABCS1234F1Z5", "Email": "accounts@sharmatraders.example",
     "Phone": "98480 12345", "City": "Hyderabad", "UpdatedAt": "2026-12-10T09:00:00"},
    {"Id": "SBX-1002", "DisplayName": "Deccan Fresh Farms", "GSTIN": "36AAFCD5678K1Z2", "Email": "billing@deccanfresh.example", "Phone": "040-2345 6789",
     "City": "Hyderabad", "UpdatedAt": "2026-12-11T10:30:00"},
    {"Id": "SBX-1003", "DisplayName": "Sharma Traders (branch)", "GSTIN": "36AABCS1234F1Z5", "Email": "branch@sharmatraders.example",
     "Phone": "98480 12399", "City": "Secunderabad", "UpdatedAt": "2026-12-12T11:00:00"},
    {"Id": "SBX-1004", "DisplayName": "", "GSTIN": "", "Email": "unknown@example.invalid", "Phone": "", "City": "", "UpdatedAt": "2026-12-12T12:00:00"},
    {"Id": "SBX-1005", "DisplayName": "Golconda Packaging", "GSTIN": "36AAGCG4321M1Z9", "Email": "orders@golcondapack.example", "Phone": "91000 55555",
     "City": "Hyderabad", "UpdatedAt": "2026-12-13T08:15:00"},
]


def fetch_records(i: Integration, m: Mapping, since: str = "", run: int = 0) -> list[dict]:
    """Records from the external system. Sandbox connections answer with simulated data; live adapters are server-side."""
    conn = i.connection
    if conn is None:
        raise IntegrationError("Link a connection first.", "system")
    if conn.environment != "production":
        rows = [dict(r) for r in SANDBOX_CONTACTS]
        if run and run % 2 == 0:  # the provider's later answer: one record changed upstream
            rows[1].update({"DisplayName": "Deccan Fresh Farms LLP", "Email": "finance@deccanfresh.example", "UpdatedAt": "2026-12-14T09:00:00"})
        return [r for r in rows if not since or r["UpdatedAt"] > since]
    raise IntegrationError("No live adapter for this connector is installed on the server.", "system")


def _key(m: Mapping, data: dict) -> str:
    vals = [str(data.get(k) or "").strip().lower() for k in m.dedupe_keys]
    return "|".join(vals) if any(vals) else ""


def run_sync(request, i: Integration, m: Mapping, mode="incremental") -> SyncJob:
    if m.integration_id != i.pk or m.status != "active":
        _bad("Use an active mapping of this integration.", "mapping")
    if i.status not in ("testing", "active", "degraded"):
        _bad(f"The integration is {i.get_status_display().lower()} — it can't sync now.", code="invalid_transition", status=409)
    org = i.organization
    prev = SyncJob.objects.filter(integration=i, mapping=m, status__in=("succeeded", "partial")).order_by("-created_at").first()
    since = prev.cursor_to if (prev and mode == "incremental") else ""
    runs = SyncJob.objects.filter(integration=i, mapping=m).count()
    job = SyncJob.objects.create(organization=org, number=num(org, "int_sync"), integration=i, mapping=m, mode=mode, status="running",
                                 started_at=timezone.now(), cursor_from=since, triggered_by=getattr(request, "user", None))
    counts = {k: 0 for k in ("read", "create", "update", "skip", "duplicate", "conflict", "invalid")}
    try:
        rows = call(i.connection, f"sync {m.external_entity}", lambda: fetch_records(i, m, since, runs + 1), integration=i, kind="sync")
    except IntegrationError as e:
        job.status = "delayed" if e.error_class in ("rate_limit", "timeout") else "failed"
        job.error, job.error_class, job.finished_at = str(e)[:300], e.error_class, timezone.now()
        job.save()
        return job
    seen, now, cursor = {}, timezone.now(), since
    for rec in rows:
        counts["read"] += 1
        ext_id = str(rec.get("Id") or rec.get("id") or "")
        cursor = max(cursor, str(rec.get("UpdatedAt") or ""))
        data, errors = apply_mapping(m, rec)
        if errors or not ext_id:
            counts["invalid"] += 1
            SyncRecord.objects.create(organization=org, job=job, entity=m.click_entity, external_id=ext_id, action="invalid", data=data,
                                      errors=errors or ["No external ID."])
            continue
        link = ExternalLink.objects.filter(integration=i, entity=m.click_entity, external_id=ext_id).first()
        k = _key(m, data)
        if link is None and k:
            dup = seen.get(k) or ExternalLink.objects.filter(integration=i, entity=m.click_entity, checksum=hashlib.sha256(k.encode()).hexdigest()).first()
            if dup is not None:
                counts["duplicate"] += 1
                other = dup if isinstance(dup, str) else dup.external_id
                SyncRecord.objects.create(organization=org, job=job, entity=m.click_entity, external_id=ext_id, action="duplicate", data=data,
                                          errors=[f"Same {', '.join(m.dedupe_keys)} as {other} — not imported twice."])
                continue
        if link is None:
            ExternalLink.objects.create(organization=org, integration=i, entity=m.click_entity, external_id=ext_id, values=data, last_synced_at=now,
                                        checksum=hashlib.sha256(k.encode()).hexdigest() if k else "")
            if k:
                seen[k] = ext_id
            counts["create"] += 1
            SyncRecord.objects.create(organization=org, job=job, entity=m.click_entity, external_id=ext_id, action="create", data=data)
            continue
        changed = {f: v for f, v in data.items() if link.values.get(f) != v}
        if not changed:
            counts["skip"] += 1
            continue
        take, conflicts = {}, []
        for f, v in changed.items():
            owner = authority(m, f)
            if owner == "external" or m.conflict_policy in ("target_wins",):
                take[f] = v
            elif m.conflict_policy == "latest" and str(rec.get("UpdatedAt") or "") > (link.last_synced_at.isoformat() if link.last_synced_at else ""):
                take[f] = v
            elif m.conflict_policy in ("manual", "field"):
                conflicts.append(f)
            # source_wins with Click as the source: the Click value stays; nothing is overwritten
        for f in conflicts:
            if not SyncConflict.objects.filter(integration=i, entity=m.click_entity, external_id=ext_id, field=f, status="open").exists():
                SyncConflict.objects.create(organization=org, number=num(org, "int_conflict"), integration=i, job=job, entity=m.click_entity,
                                            click_id=link.click_id, external_id=ext_id, field=f, click_value=link.values.get(f), external_value=data[f])
        if take:
            link.values = {**link.values, **take}
            link.last_synced_at = now
            link.save(update_fields=["values", "last_synced_at", "updated_at"])
            counts["update"] += 1
            SyncRecord.objects.create(organization=org, job=job, entity=m.click_entity, external_id=ext_id, click_id=link.click_id, action="update",
                                      data=take)
        if conflicts:
            counts["conflict"] += len(conflicts)
            SyncRecord.objects.create(organization=org, job=job, entity=m.click_entity, external_id=ext_id, click_id=link.click_id, action="conflict",
                                      data={f: data[f] for f in conflicts}, errors=[f"{f}: Click owns this field — needs a decision." for f in conflicts])
    job.counts, job.cursor_to, job.finished_at = counts, cursor, timezone.now()
    job.status = "partial" if counts["invalid"] or counts["conflict"] else "succeeded"
    job.save()
    Integration.objects.filter(pk=i.pk).update(last_success_at=job.finished_at)
    return job


def resolve_conflict(request, c: SyncConflict, resolution: str, value=None) -> SyncConflict:
    if c.status != "open":
        _bad("This conflict is already resolved.", code="invalid_transition", status=409)
    if resolution not in ("click", "external", "manual"):
        _bad("Choose Keep Click value, Take external value or a manual value.", "resolution")
    final = c.click_value if resolution == "click" else c.external_value if resolution == "external" else value
    if resolution == "manual" and final in (None, ""):
        _bad("Give the value to keep.", "value")
    link = ExternalLink.objects.filter(integration=c.integration, entity=c.entity, external_id=c.external_id).first()
    if link:
        link.values = {**link.values, c.field: final}
        link.save(update_fields=["values", "updated_at"])
    c.status, c.resolution, c.resolved_value, c.resolved_by, c.resolved_at = "resolved", resolution, final, request.user, timezone.now()
    c.save()
    ev(c, "resolved", f"{c.field}: {resolution}", request.user, "open", "resolved")
    record(request, "integrations.conflict.resolved", category="data", module="integrations", resource=c, old={"value": c.click_value},
           new={"value": final})
    return c


# ---------------------------------------------------------------------------------------------------------------------
# Reconciliation (payments keep every amount distinct)
def _sum(rows, k):
    return round(sum(Decimal(str(r.get(k) or 0)) for r in rows), 2)


def settlement_report(i: Integration, events: list[Event]) -> list[dict]:
    """The provider's settlement report for the period. Sandbox: simulated from Click's own events, with the kinds of
    differences real reports have (a missing payment, a different gateway fee)."""
    if i.connection is None or i.connection.environment == "production":
        raise IntegrationError("No live settlement adapter is installed on the server.", "system")
    out = []
    for e in events:
        h = int(hashlib.sha256(str(e.pk).encode()).hexdigest(), 16)
        if h % 7 == 0:
            continue
        row = {k: e.data.get(k) for k in ["payment_id", *FIN_KEYS]}
        if h % 5 == 0 and row.get("gateway_fee") is not None:
            row["gateway_fee"] = float(Decimal(str(row["gateway_fee"])) + Decimal("1.50"))
        out.append(row)
    return out


def reconcile(request, i: Integration, start, end):
    from .models import ReconciliationRun

    org = i.organization
    evs = list(Event.objects.filter(organization=org, type="payment.completed", occurred_at__date__gte=start, occurred_at__date__lte=end))
    refunds = list(Event.objects.filter(organization=org, type="refund.created", occurred_at__date__gte=start, occurred_at__date__lte=end))
    ext = call(i.connection, "settlement report", lambda: settlement_report(i, evs), integration=i, kind="sync")
    ours = [{k: e.data.get(k) for k in ["payment_id", *FIN_KEYS]} for e in evs]
    by_ext = {r["payment_id"]: r for r in ext}
    mism, matched = [], 0
    for r in ours:
        x = by_ext.pop(r["payment_id"], None)
        if x is None:
            mism.append({"paymentId": r["payment_id"], "issue": "Missing at the provider", "click": r, "external": None})
            continue
        diffs = [k for k in FIN_KEYS if Decimal(str(r.get(k) or 0)) != Decimal(str(x.get(k) or 0))]
        if diffs:
            mism.append({"paymentId": r["payment_id"], "issue": "Different " + ", ".join(d.replace("_", " ") for d in diffs), "click": r, "external": x})
        else:
            matched += 1
    for pid, x in by_ext.items():
        mism.append({"paymentId": pid, "issue": "Only at the provider", "click": None, "external": x})
    ct = {k: float(_sum(ours, k)) for k in FIN_KEYS}
    ct["refunds"] = float(round(sum(Decimal(str(e.data.get("amount") or 0)) for e in refunds), 2))
    xt = {k: float(_sum(ext, k)) for k in FIN_KEYS}
    # Refunds: the sandbox provider reports the same refunds Click recorded; a live adapter reports its own.
    xt["refunds"] = ct["refunds"] if i.connection.environment != "production" else 0.0
    if Decimal(str(ct["refunds"])) != Decimal(str(xt["refunds"])):
        mism.append({"paymentId": "—", "issue": "Refund totals differ", "click": {"refunds": ct["refunds"]}, "external": {"refunds": xt["refunds"]}})
    run = ReconciliationRun.objects.create(organization=org, number=num(org, "int_recon"), integration=i, kind="payments", period_start=start,
                                           period_end=end, click_totals={"count": len(ours), **ct}, external_totals={"count": len(ext), **xt},
                                           matched=matched, mismatches=mism[:200], status="mismatched" if mism else "matched",
                                           run_by=getattr(request, "user", None))
    if request is not None:
        record(request, "integrations.reconciliation.run", category="financial", module="integrations", resource=run,
               metadata={"matched": matched, "mismatches": len(mism)})
    return run


# ---------------------------------------------------------------------------------------------------------------------
# API clients (Click's own APIs)
def issue_key(request, c: ApiClient) -> str:
    """A new key for an active client (shown once). An earlier key is revoked."""
    from apps.access.models import ServiceAccount

    if c.status != "active":
        _bad("Only active clients get keys.", code="invalid_transition", status=409)
    old = c.service_account
    if old and not old.revoked_at:
        old.revoked_at = timezone.now()
        old.save(update_fields=["revoked_at", "updated_at"])
    expires = None
    if c.expires_on:
        from datetime import datetime, time as dtime

        expires = timezone.make_aware(datetime.combine(c.expires_on, dtime.max))
    acct, key = ServiceAccount.issue(organization=c.organization, name=f"API client {c.number} {c.name}"[:120], created_by=request.user,
                                     description=f"Integrations API client {c.number}", expires_at=expires)
    c.service_account = acct
    c.save(update_fields=["service_account", "updated_at"])
    ev(c, "key", "Key issued" + (" (previous key revoked)" if old else ""), request.user)
    record(request, "integrations.api_client.key_issued", category="security", module="integrations", resource=c, sensitive=True,
           metadata={"prefix": acct.key_prefix, "rotated": bool(old)})
    return key


def revoke_client(c: ApiClient) -> None:
    if c.service_account and not c.service_account.revoked_at:
        c.service_account.revoked_at = timezone.now()
        c.service_account.save(update_fields=["revoked_at", "updated_at"])


def _api_for(org_id, path: str):
    best = None
    for a in ApiDefinition.objects.filter(organization_id=org_id).exclude(status="draft"):
        if path.startswith(a.base_path) and (best is None or len(a.base_path) > len(best.base_path)):
            best = a
    return best


def api_guard(request) -> None:
    """Called for every service-account request to /api/v1/os/*: a registered client must be active, within its rate
    limit and hold the API's scope; retired APIs refuse calls. Logged as an API call."""
    from rest_framework.exceptions import PermissionDenied, Throttled

    acct = getattr(request, "os_service_account", None)
    c = ApiClient.objects.filter(service_account=acct).first() if acct else None
    if c is None:
        return  # a service account without an API client: governed by its roles only (Access)
    path = request.path
    api = _api_for(c.organization_id, path)
    t0 = time.monotonic()

    def deny(exc, cls, code):
        log(c.organization_id, "api", f"{request.method} {path}", "failure", api_client=c, direction="inbound", status_code=code, error_class=cls,
            summary=f"{c.name}: {exc.detail}")
        raise exc

    if c.status != "active":
        deny(PermissionDenied(f"API client {c.get_status_display().lower()}."), "authorization", 403)
    bucket = f"int:api:{c.pk}:{int(time.time() // 60)}"
    cache.add(bucket, 0, 120)
    try:
        used = cache.incr(bucket)
    except ValueError:
        used = 1
    if used > c.rate_limit_per_min:
        deny(Throttled(wait=60 - int(time.time()) % 60, detail="Rate limit reached for this API client."), "rate_limit", 429)
    if api is not None:
        if api.status == "retired":
            deny(PermissionDenied(f"{api.name} {api.version} is retired."), "authorization", 410)
        need = f"{api.key}.{'read' if request.method in ('GET', 'HEAD', 'OPTIONS') else 'write'}"
        if need in api.scopes and need not in c.scopes:
            deny(PermissionDenied(f"This client doesn't have the {need} scope."), "authorization", 403)
    ApiClient.objects.filter(pk=c.pk).update(last_used_at=timezone.now())
    log(c.organization_id, "api", f"{request.method} {path}", "success", api_client=c, direction="inbound", status_code=200,
        latency_ms=int((time.monotonic() - t0) * 1000), summary=f"{c.name} → {api.name if api else path}"
        + (f" (deprecated, sunset {api.sunset_on})" if api and api.status == "deprecated" else ""))


# ---------------------------------------------------------------------------------------------------------------------
# Home and jobs
def purge_logs(org) -> int:
    n = 0
    for i in Integration.objects.filter(organization=org):
        n += IntegrationLog.objects.filter(integration=i, created_at__lt=timezone.now() - timedelta(days=i.log_retention_days)).delete()[0]
    n += IntegrationLog.objects.filter(organization=org, integration__isnull=True, created_at__lt=timezone.now() - timedelta(days=90)).delete()[0]
    return n


def run_scheduled_syncs(org) -> int:
    n, now = 0, timezone.now()
    for i in Integration.objects.filter(organization=org, status__in=("active", "degraded"), sync_every_minutes__isnull=False).select_related("connection"):
        last = SyncJob.objects.filter(integration=i).order_by("-created_at").first()
        if last and last.created_at > now - timedelta(minutes=i.sync_every_minutes):
            continue
        for m in i.mappings.filter(status="active"):
            run_sync(None, i, m)
            n += 1
    return n


def delayed_syncs(org) -> list[Integration]:
    now, out = timezone.now(), []
    for i in Integration.objects.filter(organization=org, status__in=("active", "degraded"), sync_every_minutes__isnull=False):
        last = SyncJob.objects.filter(integration=i, status__in=("succeeded", "partial")).order_by("-created_at").first()
        if last is None or last.created_at < now - timedelta(minutes=2 * i.sync_every_minutes):
            out.append(i)
    return out
