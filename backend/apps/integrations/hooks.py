"""Integrations in global search, Business AI and alerts, plus the bridges that turn other modules' events into catalogued
integration events (subscribers in their EVENTS lists, and marketplace order / payment / partner changes). A bridge never
breaks the business action: problems are swallowed and the event is simply not published."""

import re
from datetime import timedelta
from decimal import Decimal

from django.apps import apps as django_apps
from django.db.models import Q
from django.utils import timezone

from apps.workspace import ai as ai_mod
from apps.workspace import alerts as alerts_mod
from apps.workspace import search as search_mod

from . import core
from .models import Connection, Delivery, EventType, Integration, SyncConflict, SyncJob, WebhookEndpoint


# ---------------------------------------------------------------------------------------------------------------------
# Search
def _integrations(ctx, q, n):
    qs = Integration.objects.filter(organization=ctx.organization).filter(Q(name__icontains=q) | Q(number__iexact=q) | Q(connector__icontains=q))
    return [{"id": str(i.pk), "title": f"{i.number} · {i.name}", "subtitle": f"Integration · {i.get_status_display()}",
             "path": f"/integrations/integrations?open={i.pk}"} for i in qs[:n]]


def _connections(ctx, q, n):
    qs = Connection.objects.filter(organization=ctx.organization).filter(Q(name__icontains=q) | Q(number__iexact=q))
    return [{"id": str(c.pk), "title": f"{c.number} · {c.name}", "subtitle": f"Connection · {c.get_status_display()} · {c.get_environment_display()}",
             "path": f"/integrations/connections?open={c.pk}"} for c in qs[:n]]


def _event_types(ctx, q, n):
    qs = EventType.objects.filter(organization=ctx.organization).filter(Q(key__icontains=q) | Q(name__icontains=q))
    return [{"id": str(e.pk), "title": e.key, "subtitle": f"Event type · {e.name}", "path": f"/integrations/event-types?open={e.pk}"} for e in qs[:n]]


for _p in (search_mod.Provider("integration", "Integrations", "integrations.integration.view", _integrations),
           search_mod.Provider("integration_connection", "Connections", "integrations.connection.view", _connections),
           search_mod.Provider("event_type", "Event types", "integrations.event.view", _event_types)):
    search_mod.PROVIDERS[_p.type] = _p


# ---------------------------------------------------------------------------------------------------------------------
# Business AI (read-only, within the person's permissions)
def _ai(ctx, q):
    org = ctx.organization
    ints = Integration.objects.filter(organization=org)
    bad = list(ints.filter(status__in=("failed", "degraded", "auth_expired")).values_list("name", "status")[:5])
    parts = [f"{ints.filter(status='active').count()} active integration(s)"]
    if bad:
        parts.append("needing attention: " + ", ".join(f"{n} ({s.replace('_', ' ')})" for n, s in bad))
    if ctx.has("integrations.event.view"):
        dl = Delivery.objects.filter(organization=org, status="dead_lettered").count()
        if dl:
            last = Delivery.objects.filter(organization=org, status="dead_lettered").exclude(error_class="").first()
            parts.append(f"{dl} delivery(ies) in the dead-letter queue" + (f", latest: {last.get_error_class_display().lower()} — {last.last_error}"
                                                                          if last else ""))
    if ctx.has("integrations.sync.view"):
        c = SyncConflict.objects.filter(organization=org, status="open").count()
        if c:
            parts.append(f"{c} sync conflict(s) waiting for a decision")
    opened = Connection.objects.filter(organization=org, circuit="open").values_list("name", flat=True)[:3]
    if opened:
        parts.append(f"requests paused (circuit open) for {', '.join(opened)}")
    return {"answer": "; ".join(parts) + ". Failure analysis suggestions are advisory — fixes go through the normal controls.", "link": "/integrations"}


ai_mod.EXTRA_TOOLS += [
    ai_mod.Tool("integrations", "Integrations & connectors", "integrations.integration.view",
                ("integration", "connector", "webhook", "api client", "sync", "dead letter", "event delivery", "circuit breaker", "provider outage"), _ai),
]


# ---------------------------------------------------------------------------------------------------------------------
# Alerts
@alerts_mod.detector("integrations.health", category="technology", source="Integrations", permission="integrations.integration.view")
def _health(org):
    out = []
    sev = {"critical": "critical", "high": "high", "medium": "medium", "low": "low"}
    for i in Integration.objects.filter(organization=org, status__in=("failed", "degraded", "auth_expired")):
        level = sev[i.criticality] if i.status in ("failed", "auth_expired") else "medium"
        out.append(alerts_mod.Found(f"int:{i.pk}:{i.status}", level, f"{i.name}: {i.get_status_display().lower()}",
                                    link=f"/integrations/integrations?open={i.pk}"))
    for c in Connection.objects.filter(organization=org, circuit="open"):
        out.append(alerts_mod.Found(f"circuit:{c.pk}", "high", f"{c.name}: requests paused after repeated failures", link=f"/integrations/connections?open={c.pk}"))
    return out


@alerts_mod.detector("integrations.delivery", category="technology", source="Integrations", permission="integrations.event.view")
def _deliveries(org):
    out = []
    dl = Delivery.objects.filter(organization=org, status="dead_lettered").count()
    if dl:
        out.append(alerts_mod.Found("dlq", "high" if dl >= 10 else "medium", f"{dl} event delivery(ies) in the dead-letter queue",
                                    link="/integrations/dead-letters", metric=Decimal(dl)))
    off = WebhookEndpoint.objects.filter(organization=org, status="disabled").count()
    if off:
        out.append(alerts_mod.Found("disabled", "medium", f"{off} webhook endpoint(s) disabled", link="/integrations/webhooks?status=disabled"))
    return out


@alerts_mod.detector("integrations.sync", category="technology", source="Integrations", permission="integrations.sync.view")
def _sync(org):
    out = []
    failed = SyncJob.objects.filter(organization=org, status="failed", created_at__gte=timezone.now() - timedelta(hours=24)).count()
    if failed:
        out.append(alerts_mod.Found("failed", "medium", f"{failed} sync job(s) failed in the last 24 hours", link="/integrations/syncs?status=failed"))
    conflicts = SyncConflict.objects.filter(organization=org, status="open").count()
    if conflicts:
        out.append(alerts_mod.Found("conflicts", "low", f"{conflicts} sync conflict(s) need a decision", link="/integrations/conflicts?status=open"))
    for i in core.delayed_syncs(org):
        out.append(alerts_mod.Found(f"delayed:{i.pk}", "medium", f"{i.name}: scheduled sync delayed", link=f"/integrations/integrations?open={i.pk}"))
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Bridges from other modules
_REFS = {"lead": "sales.Lead", "opportunity": "sales.Opportunity", "campaign": "marketing.Campaign", "work": "operations.WorkItem",
         "incident": "operations.Incident", "location": "locations.Location", "branch": "locations.Branch"}
_NAMES = {"LeadCreated": "lead.created", "OpportunityCreated": "opportunity.created", "CampaignApproved": "campaign.approved",
          "LocationCreated": "location.created", "BranchOpened": "branch.opened", "OperationCreated": "operation.created", "SLABreached": "sla.breached",
          "IncidentCreated": "incident.created"}


def _dotted(name: str) -> str:
    return _NAMES.get(name) or re.sub(r"(?<!^)(?=[A-Z])", ".", name).lower()


def bridge(name, payload):
    """Subscriber for the EVENTS lists of sales, marketing, operations and locations."""
    type_key = _dotted(name)
    for field, ref in _REFS.items():
        pk = (payload or {}).get(field)
        if not pk:
            continue
        model = django_apps.get_model(ref)
        obj = model.objects.filter(pk=pk).only("organization").first() if hasattr(model, "organization") else None
        if obj is None:
            return
        core.safe_publish(obj.organization, type_key, {field: str(pk)}, source=ref.split(".")[0], subject=f"{field}:{pk}",
                          idempotency_key=f"{type_key}:{pk}")
        return


def _order_saved(sender, instance, created, **kw):
    status = str(getattr(instance, "status", ""))
    type_key = "order.created" if created else {"delivered": "order.completed", "cancelled": "order.cancelled"}.get(status)
    if not type_key:
        return
    from django.db import transaction

    def go():
        amount = getattr(instance, "total", None) or getattr(instance, "grand_total", None)
        data = {"order_id": str(getattr(instance, "number", "") or instance.pk)}
        if type_key == "order.created":
            data.update({"amount": float(amount) if amount is not None else None, "store": str(getattr(instance, "store_id", "") or "")})
        if type_key == "order.completed" and amount is not None:
            data["amount"] = float(amount)
        if type_key == "order.cancelled":
            data["reason"] = str(getattr(instance, "cancel_reason", "") or "")[:200]
        core.safe_publish(core.platform_org(), type_key, {k: v for k, v in data.items() if v not in (None, "")}, source="click-apps",
                          subject=f"order:{data['order_id']}", idempotency_key=f"{type_key}:{instance.pk}")

    transaction.on_commit(go)


def _payment_saved(sender, instance, created, **kw):
    if str(getattr(instance, "status", "")) not in ("captured", "paid", "succeeded", "completed"):
        return
    from django.db import transaction

    def go():
        amt = getattr(instance, "amount", None)
        data = {"payment_id": str(instance.pk), "customer_payment": float(amt) if amt is not None else None,
                "transaction_value": float(amt) if amt is not None else None}
        order = getattr(instance, "order_id", None)
        if order:
            data["order_id"] = str(order)
        core.safe_publish(core.platform_org(), "payment.completed", {k: v for k, v in data.items() if v is not None}, source="payments",
                          subject=f"payment:{instance.pk}", idempotency_key=f"payment.completed:{instance.pk}")

    transaction.on_commit(go)


def connect():
    for mod in ("apps.sales.core", "apps.marketing.core", "apps.operations.core", "apps.locations.core"):
        try:
            m = __import__(mod, fromlist=["EVENTS"])
        except ImportError:
            continue
        if bridge not in m.EVENTS:
            m.EVENTS.append(bridge)
    from django.db.models.signals import post_save

    for ref, fn, uid in (("orders.Order", _order_saved, "integrations.order"), ("payments.Payment", _payment_saved, "integrations.payment")):
        try:
            post_save.connect(fn, sender=django_apps.get_model(ref), dispatch_uid=uid)
        except LookupError:
            pass
