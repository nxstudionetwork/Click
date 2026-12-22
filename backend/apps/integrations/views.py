"""Integrations API (/api/v1/os/integrations/*). The web app shows it at /integrations.

Integration home (command center), connector catalog, connection tests and the circuit breaker, sync runs, mapping
previews, conflicts, reconciliation, API client keys (shown once), the event stream, delivery actions (retry, replay,
discard, resolve), webhook tests, monitoring, logs, the dependency graph and search. `inbound/<id>` is the public
receiver for incoming webhooks (signature-checked; no session). Registers are served under r/<kind>."""

from __future__ import annotations

import json

from datetime import date, timedelta

from django.db.models import Avg, Count, Q
from django.utils import timezone
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance.views import FinView

from . import catalog, core
from .models import (ApiClient, Connection, Delivery, Event, EventType, InboundMessage, Integration, IntegrationLog, Mapping, Subscription,
                     SyncConflict, SyncJob, WebhookEndpoint)
from .regs import CLIENTS, CONFLICTS, CONNECTIONS, DELIVERIES, INTEGRATIONS, REGISTRY, SYNCS, WEBHOOKS

P = "/integrations"
NAV = [
    ("overview", "Overview", [("home", "Integration home", P, "integrations.integration.view|integrations.monitor.view"),
                              ("monitoring", "Monitoring", f"{P}/monitoring", "integrations.monitor.view"),
                              ("search", "Search", f"{P}/search", "integrations.integration.view")]),
    ("integrations", "Integrations", [("catalog", "Connector catalog", f"{P}/catalog", "integrations.integration.view"),
                                      ("list", "Integrations", f"{P}/integrations", "integrations.integration.view"),
                                      ("graph", "Dependency map", f"{P}/dependencies", "integrations.integration.view")]),
    ("connections", "Connections", [("connections", "Connections", f"{P}/connections", "integrations.connection.view")]),
    ("apis", "APIs", [("apis", "API catalog", f"{P}/apis", "integrations.api.view"),
                      ("clients", "API clients", f"{P}/api-clients", "integrations.api.view")]),
    ("events", "Events & webhooks", [("types", "Event catalog", f"{P}/event-types", "integrations.event.view"),
                                     ("stream", "Event stream", f"{P}/events", "integrations.event.view"),
                                     ("subscriptions", "Subscriptions", f"{P}/subscriptions", "integrations.event.view"),
                                     ("webhooks", "Webhook endpoints", f"{P}/webhooks", "integrations.webhook.view"),
                                     ("deliveries", "Deliveries", f"{P}/deliveries", "integrations.event.view"),
                                     ("dlq", "Dead-letter queue", f"{P}/dead-letters", "integrations.event.view"),
                                     ("inbound", "Incoming calls", f"{P}/inbound", "integrations.webhook.view")]),
    ("data", "Data integration", [("mappings", "Mappings", f"{P}/mappings", "integrations.sync.view"),
                                  ("syncs", "Sync jobs", f"{P}/syncs", "integrations.sync.view"),
                                  ("conflicts", "Conflicts", f"{P}/conflicts", "integrations.sync.view"),
                                  ("recon", "Reconciliation", f"{P}/reconciliation", "integrations.sync.view")]),
    ("tools", "Tools", [("console", "Test console", f"{P}/console", "integrations.integration.configure|integrations.event.manage|integrations.sync.manage"),
                        ("logs", "Logs", f"{P}/logs", "integrations.monitor.view")]),
]


def _allowed(ctx, perm):
    return perm is None or any(ctx.has(p) for p in perm.split("|"))


def _bad(msg, field=None, code="validation_error", status=400):
    raise DomainError(msg, code=code, details={field: [msg]} if field else None, status_code=status)


def _row(ctx, kind, obj):
    return {**REGISTRY.row(ctx, kind, obj), "detail": kind.detail(ctx, obj) if kind.detail else {}}


def _get(ctx, kind, pk):
    return REGISTRY.get(ctx, kind, pk)


def _since(hours=24):
    return timezone.now() - timedelta(hours=hours)


class NavView(FinView):
    def get(self, request):
        ctx = self.authz
        return Response({"environment": core.environment(),
                         "sections": [{"key": k, "label": lbl, "items": vis} for k, lbl, items in NAV
                                      if (vis := [{"key": a, "label": b, "path": c} for a, b, c, perm in items if _allowed(ctx, perm)])]})


def _metrics(org):
    logs = IntegrationLog.objects.filter(organization=org, created_at__gte=_since())
    api = logs.filter(kind="api")
    a = api.aggregate(n=Count("id"), ok=Count("id", filter=Q(outcome="success")), avg=Avg("latency_ms"),
                      rl=Count("id", filter=Q(error_class="rate_limit")))
    d = Delivery.objects.filter(organization=org)
    sj = SyncJob.objects.filter(organization=org, created_at__gte=_since())
    inbound = InboundMessage.objects.filter(organization=org, created_at__gte=_since())
    return {
        "api": {"requests": a["n"], "successRate": round(a["ok"] * 100 / a["n"], 1) if a["n"] else None,
                "errorRate": round((a["n"] - a["ok"]) * 100 / a["n"], 1) if a["n"] else None, "avgLatencyMs": round(a["avg"]) if a["avg"] else None,
                "rateLimited": a["rl"]},
        "sync": {"succeeded": sj.filter(status="succeeded").count(), "failed": sj.filter(status="failed").count(), "partial": sj.filter(status="partial").count(),
                 "pending": SyncJob.objects.filter(organization=org, status__in=("queued", "running")).count(),
                 "delayed": len(core.delayed_syncs(org)), "conflicts": SyncConflict.objects.filter(organization=org, status="open").count()},
        "events": {"published": Event.objects.filter(organization=org, created_at__gte=_since()).count(),
                   "delivered": d.filter(status="delivered", delivered_at__gte=_since()).count(),
                   "retrying": d.filter(status="retrying").count(), "deadLettered": d.filter(status="dead_lettered").count(),
                   "awaitingApproval": d.filter(status="awaiting_approval").count()},
        "webhooks": {"active": WebhookEndpoint.objects.filter(organization=org, status="active").count(),
                     "disabled": WebhookEndpoint.objects.filter(organization=org, status="disabled").count(),
                     "accepted": inbound.filter(status="accepted").count(), "rejected": inbound.filter(status="rejected").count(),
                     "duplicates": inbound.filter(status="duplicate").count()},
    }


def _security(org):
    from apps.sysadmin.core import cred_state

    creds, seen = [], set()
    for c in Connection.objects.filter(organization=org).exclude(status="revoked").select_related("credential"):
        if c.credential_id and c.credential_id not in seen:
            seen.add(c.credential_id)
            st = cred_state(c.credential)
            if st["health"] in ("expired", "expiring", "rotation_due"):
                creds.append({"id": str(c.credential_id), "number": c.credential.number, "name": c.credential.name, "connection": c.name, **st})
    logs = IntegrationLog.objects.filter(organization=org, created_at__gte=_since())
    return {"credentials": creds, "expired": sum(1 for c in creds if c["health"] == "expired"),
            "expiring": sum(1 for c in creds if c["health"] == "expiring"),
            "unauthorized": logs.filter(error_class__in=("authentication", "authorization"), direction="inbound").count(),
            "rateLimited": logs.filter(error_class="rate_limit", direction="inbound").count(),
            "openCircuits": Connection.objects.filter(organization=org, circuit="open").count()}


class HomeView(FinView):
    def get(self, request):
        ctx = self.authz
        if not (ctx.has("integrations.integration.view") or ctx.has("integrations.monitor.view")):
            ctx.require("integrations.integration.view")
        org = ctx.organization
        ints = Integration.objects.filter(organization=org)
        by = dict(ints.values_list("status").annotate(n=Count("id")))
        out = {"environment": core.environment(),
               "overall": {"total": ints.exclude(status="retired").count(), "active": by.get("active", 0),
                           "inactive": sum(by.get(s, 0) for s in ("draft", "configuring", "testing", "suspended", "deprecated")),
                           "degraded": by.get("degraded", 0), "failed": by.get("failed", 0), "authExpired": by.get("auth_expired", 0),
                           "maintenance": by.get("maintenance", 0), "pendingApproval": by.get("pending_approval", 0)},
               **_metrics(org), "security": _security(org),
               "pending": {"integrations": by.get("pending_approval", 0),
                           "apiClients": ApiClient.objects.filter(organization=org, status="review").count(),
                           "webhooks": WebhookEndpoint.objects.filter(organization=org, status="review").count(),
                           "replays": Delivery.objects.filter(organization=org, status="awaiting_approval").count()},
               "cost": {"note": "Provider costs aren't recorded per call yet. Finance stays the accounting source of truth."}}
        att = []
        for i in ints.filter(status__in=("failed", "degraded", "auth_expired")).order_by("-criticality")[:8]:
            att.append({"severity": "high" if i.status in ("failed", "auth_expired") else "medium", "label": f"{i.number} {i.name}: {i.get_status_display()}",
                        "to": f"{P}/integrations?open={i.pk}"})
        if out["events"]["deadLettered"]:
            att.append({"severity": "high", "label": f"{out['events']['deadLettered']} deliveries in the dead-letter queue", "to": f"{P}/dead-letters"})
        if out["security"]["openCircuits"]:
            att.append({"severity": "high", "label": f"{out['security']['openCircuits']} connection(s) paused by the circuit breaker",
                        "to": f"{P}/connections?circuit=open"})
        for c in out["security"]["credentials"][:5]:
            att.append({"severity": "high" if c["health"] == "expired" else "medium",
                        "label": f"Credential {c['number']} ({c['connection']}): {c['health'].replace('_', ' ')}", "to": "/administration/credentials"})
        if out["sync"]["conflicts"]:
            att.append({"severity": "medium", "label": f"{out['sync']['conflicts']} sync conflict(s) need a decision", "to": f"{P}/conflicts?status=open"})
        if out["sync"]["delayed"]:
            att.append({"severity": "medium", "label": f"{out['sync']['delayed']} scheduled sync(s) delayed", "to": f"{P}/syncs"})
        if out["webhooks"]["disabled"]:
            att.append({"severity": "medium", "label": f"{out['webhooks']['disabled']} webhook endpoint(s) disabled", "to": f"{P}/webhooks?status=disabled"})
        out["attention"] = att
        out["recentFailures"] = [{"at": x.created_at, "kind": x.get_kind_display(), "operation": x.operation, "summary": x.summary,
                                  "errorClass": x.get_error_class_display() if x.error_class else None}
                                 for x in IntegrationLog.objects.filter(organization=org, outcome="failure").order_by("-created_at")[:8]]
        return Response(out)


class CatalogView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("integrations.integration.view")
        org, q, cat = ctx.organization, (request.query_params.get("q") or "").lower().strip(), request.query_params.get("category") or ""
        conns = {}
        for c in Connection.objects.filter(organization=org).exclude(status="revoked"):
            conns.setdefault(c.connector, []).append(c)
        ints = dict(Integration.objects.filter(organization=org).exclude(status="retired").values_list("connector").annotate(n=Count("id")))
        from django.conf import settings as dj

        rows = []
        for c in catalog.CONNECTORS.values():
            p = catalog.PROVIDERS[c.provider]
            if cat and c.category != cat:
                continue
            if q and q not in f"{c.name} {p.name} {c.category} {' '.join(c.operations)} {' '.join(c.events)}".lower():
                continue
            live = bool(c.server and getattr(dj, c.server, "") and getattr(dj, c.server, "") != "console")
            rows.append({"key": c.key, "name": c.name, "provider": p.name, "category": c.category, "operations": list(c.operations),
                         "authentication": list(c.auth), "events": list(c.events), "entities": [catalog.ENTITIES[e][0] for e in c.entities if e in catalog.ENTITIES],
                         "environments": list(c.environments), "version": c.version, "status": c.status, "security": list(c.security), "docs": c.docs,
                         "financial": c.financial, "personalData": c.personal_data, "internal": c.internal,
                         "serverConfigured": live if c.server else None, "connections": len(conns.get(c.key, [])), "integrations": ints.get(c.key, 0)})
        return Response({"results": rows, "categories": catalog.CATEGORIES,
                         "lifecycle": ["Discover", "Review", "Configure", "Authenticate", "Map", "Test", "Approve", "Activate", "Monitor", "Maintain",
                                       "Deprecate", "Retire"]})


class ConnectionActionView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        conn = _get(ctx, CONNECTIONS, pk)
        ctx.require("integrations.connection.manage")
        if action == "test":
            out = core.test_connection(request, conn)
            return Response({**out, "row": _row(ctx, CONNECTIONS, conn)})
        if action == "reset-circuit":
            core.reset_circuit(request, conn)
            return Response(_row(ctx, CONNECTIONS, conn))
        _bad("Unknown action.", code="not_found", status=404)


class IntegrationActionView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        i = _get(ctx, INTEGRATIONS, pk)
        d = request.data
        if action == "sync":
            ctx.require("integrations.sync.run")
            m = Mapping.objects.filter(organization=ctx.organization, pk=d.get("mapping") or d.get("mapping_id")).first() \
                or i.mappings.filter(status="active").first()
            if m is None:
                _bad("Add and activate a mapping first.", "mapping")
            mode = d.get("mode") or "incremental"
            if mode not in ("incremental", "full"):
                _bad("Mode is incremental or full.", "mode")
            job = core.run_sync(request, i, m, mode)
            record(request, "integrations.sync.run", category="data", module="integrations", resource=job, metadata={"mode": mode, "counts": job.counts})
            return Response(_row(ctx, SYNCS, job), status=201)
        if action == "reconcile":
            ctx.require("integrations.sync.run")
            try:
                start = date.fromisoformat(str(d.get("start") or (timezone.localdate() - timedelta(days=7)).isoformat()))
                end = date.fromisoformat(str(d.get("end") or timezone.localdate().isoformat()))
            except ValueError:
                _bad("Dates are YYYY-MM-DD.", "start")
            if end < start or (end - start).days > 92:
                _bad("Choose up to 92 days, start before end.", "end")
            try:
                run = core.reconcile(request, i, start, end)
            except core.IntegrationError as e:
                _bad(str(e), code="integration_error", status=409)
            from .regs import RECONCILIATIONS

            return Response(_row(ctx, RECONCILIATIONS, run), status=201)
        _bad("Unknown action.", code="not_found", status=404)


class ApiClientKeyView(FinView):
    def post(self, request, pk):
        ctx = self.authz
        c = _get(ctx, CLIENTS, pk)
        ctx.require("integrations.api.manage")
        key = core.issue_key(request, c)
        return Response({"key": key, "prefix": c.service_account.key_prefix, "header": f"Authorization: ClickKey {key}",
                         "note": "Copy it now — it won't be shown again. The previous key, if any, no longer works."})


class EventsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("integrations.event.view")
        org, qp = ctx.organization, request.query_params
        qs = Event.objects.filter(organization=org)
        if qp.get("type"):
            qs = qs.filter(type=qp["type"])
        if qp.get("source"):
            qs = qs.filter(source__icontains=qp["source"])
        if qp.get("q"):
            qs = qs.filter(Q(subject__icontains=qp["q"]) | Q(idempotency_key__icontains=qp["q"]))
        pii = {e.key: e.pii_fields for e in EventType.objects.filter(organization=org)}
        page = int(qp.get("page") or 1)
        rows = qs.annotate(dn=Count("deliveries"), dd=Count("deliveries", filter=Q(deliveries__status="delivered")),
                           dl=Count("deliveries", filter=Q(deliveries__status="dead_lettered")))[(page - 1) * 50: page * 50]
        return Response({"count": qs.count(), "results": [
            {"id": str(e.pk), "sequence": e.sequence, "type": e.type, "version": e.version, "source": e.source, "subject": e.subject,
             "occurredAt": e.occurred_at, "data": core.mask(e.data, pii.get(e.type, ())), "deliveries": e.dn, "delivered": e.dd, "deadLettered": e.dl}
            for e in rows], "types": sorted(pii)})


class ConsoleView(FinView):
    """Test console: validate an event, preview a mapping, publish a sandbox test event."""

    def post(self, request, action):
        ctx = self.authz
        d = request.data
        org = ctx.organization
        if action == "validate":
            if not (ctx.has("integrations.event.manage") or ctx.has("integrations.integration.configure")):
                ctx.require("integrations.event.manage")
            et = EventType.objects.filter(organization=org, key=d.get("type")).first()
            if et is None:
                _bad("Unknown event type.", "type")
            errors = core.validate_data(et, d.get("data"))
            return Response({"valid": not errors, "errors": errors, "version": et.version, "pii": et.pii_fields,
                             "masked": core.mask(d.get("data") or {}, et.pii_fields) if isinstance(d.get("data"), dict) else None})
        if action == "preview":
            ctx.require("integrations.sync.view")
            m = Mapping.objects.filter(organization=org, pk=d.get("mapping")).first()
            if m is None:
                _bad("Choose a mapping.", "mapping")
            # The sample arrives as a JSON string: request keys are re-cased by the API parser, external field names must not be.
            raw, sample = d.get("sample_json"), None
            if isinstance(raw, str) and raw.strip():
                try:
                    sample = json.loads(raw)
                except ValueError:
                    _bad("The sample must be JSON.", "sample_json")
                if not isinstance(sample, dict):
                    _bad("The sample must be a JSON object.", "sample_json")
            if sample is None:
                sample = core.SANDBOX_CONTACTS[0]
            data, errors = core.apply_mapping(m, sample)
            return Response({"input": sample, "output": data, "errors": errors, "dedupeKey": core._key(m, data)})
        if action == "publish":
            ctx.require("integrations.event.manage")
            if core.environment() == "production":
                _bad("Test events can't be published in production.", code="permission_denied", status=403)
            try:
                e = core.publish(org, str(d.get("type") or ""), d.get("data") or {}, source="test-console", subject=str(d.get("subject") or "test")[:120])
            except core.IntegrationError as err:
                _bad(str(err), "data")
            record(request, "integrations.event.test_published", category="data", module="integrations", metadata={"type": e.type, "event": str(e.pk)})
            return Response({"id": str(e.pk), "sequence": e.sequence, "deliveries": e.deliveries.count()}, status=201)
        _bad("Unknown action.", code="not_found", status=404)


class DeliveryActionView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        d = _get(ctx, DELIVERIES, pk)
        r = core.delivery_action(request, ctx, d, action, str(request.data.get("reason") or ""))
        return Response(_row(ctx, DELIVERIES, r))


class ProcessQueueView(FinView):
    def post(self, request):
        ctx = self.authz
        ctx.require("integrations.event.replay")
        return Response(core.process_deliveries(ctx.organization))


class WebhookTestView(FinView):
    def post(self, request, pk):
        ctx = self.authz
        w = _get(ctx, WEBHOOKS, pk)
        ctx.require("integrations.webhook.manage")
        return Response(core.test_webhook(request, w))


class ConflictResolveView(FinView):
    def post(self, request, pk):
        ctx = self.authz
        c = _get(ctx, CONFLICTS, pk)
        ctx.require("integrations.sync.manage")
        core.resolve_conflict(request, c, str(request.data.get("resolution") or ""), request.data.get("value"))
        return Response(_row(ctx, CONFLICTS, c))


class InboundMessagesView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("integrations.webhook.view")
        qs = InboundMessage.objects.filter(organization=ctx.organization).select_related("endpoint")
        st = request.query_params.get("status")
        if st:
            qs = qs.filter(status=st)
        return Response({"count": qs.count(), "results": [
            {"id": str(m.pk), "at": m.created_at, "endpoint": m.endpoint.name, "endpointId": str(m.endpoint_id), "messageId": m.message_id, "type": m.type,
             "status": m.status, "reason": m.reason, "errorClass": m.get_error_class_display() if m.error_class else None,
             "signatureValid": m.signature_valid, "event": str(m.event_id) if m.event_id else None} for m in qs[:200]]})


class InboundView(APIView):
    """Public receiver for incoming webhooks — no session; the signature is the authentication."""
    authentication_classes: list = []
    permission_classes = [AllowAny]
    throttle_classes: list = []

    def post(self, request, pk):
        raw = request.body
        code, body = core.receive(pk, raw, request.headers)
        return Response(body, status=code)


class LogsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("integrations.monitor.view")
        qp = request.query_params
        qs = IntegrationLog.objects.filter(organization=ctx.organization).select_related("integration", "connection", "api_client")
        for f in ("kind", "outcome", "error_class", "direction"):
            if qp.get(f):
                qs = qs.filter(**{f: qp[f]})
        if qp.get("integration"):
            qs = qs.filter(integration_id=qp["integration"])
        if qp.get("q"):
            qs = qs.filter(Q(operation__icontains=qp["q"]) | Q(summary__icontains=qp["q"]) | Q(correlation_id__icontains=qp["q"]))
        payloads = ctx.has("integrations.integration.configure")
        return Response({"count": qs.count(), "results": [
            {"id": str(x.pk), "at": x.created_at, "kind": x.get_kind_display(), "direction": x.direction, "operation": x.operation, "outcome": x.outcome,
             "statusCode": x.status_code, "errorClass": x.get_error_class_display() if x.error_class else None, "latencyMs": x.latency_ms,
             "integration": x.integration.name if x.integration_id else None, "connection": x.connection.name if x.connection_id else None,
             "client": x.api_client.name if x.api_client_id else None, "summary": x.summary, "correlationId": x.correlation_id,
             "payload": x.payload if payloads else None} for x in qs[:200]]})


class MonitoringView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("integrations.monitor.view")
        org = ctx.organization
        rows = []
        for i in Integration.objects.filter(organization=org).exclude(status__in=("retired", "draft")).select_related("connection", "owner"):
            h = core.health_of(i)
            rows.append({"id": str(i.pk), "number": i.number, "name": i.name, "status": i.status, "criticality": i.criticality, "environment": i.environment,
                         "slaSuccessPct": float(i.sla_success_pct), "slaLatencyMs": i.sla_latency_ms, **h,
                         "circuit": i.connection.circuit if i.connection_id else None, "lastSuccess": i.last_success_at, "lastFailure": i.last_failure_at,
                         "owner": core._n(i.owner)})
        by_err = dict(IntegrationLog.objects.filter(organization=org, outcome="failure", created_at__gte=_since())
                      .values_list("error_class").annotate(n=Count("id")))
        return Response({"integrations": rows, **_metrics(org), "errorsByClass": [{"key": k or "unclassified", "count": n} for k, n in by_err.items()],
                         "delayedSyncs": [{"id": str(i.pk), "number": i.number, "name": i.name, "every": i.sync_every_minutes} for i in core.delayed_syncs(org)]})


class GraphView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("integrations.integration.view")
        org = ctx.organization
        ints = list(Integration.objects.filter(organization=org).exclude(status="retired").prefetch_related("dependencies", "mappings")
                    .select_related("connection"))
        nodes, edges = [], []
        for i in ints:
            cn = catalog.CONNECTORS.get(i.connector)
            nodes.append({"id": f"i:{i.pk}", "kind": "integration", "label": f"{i.number} {i.name}", "status": i.status, "health": i.health,
                          "criticality": i.criticality, "ref": str(i.pk)})
            for d in i.dependencies.all():
                edges.append({"from": f"i:{i.pk}", "to": f"i:{d.pk}", "label": "depends on"})
            if i.connection_id:
                edges.append({"from": f"i:{i.pk}", "to": f"c:{i.connection_id}", "label": "uses"})
            mods = {catalog.ENTITIES[e][1] for e in (cn.entities if cn else ()) if e in catalog.ENTITIES} | \
                   {catalog.ENTITIES[m.click_entity][1] for m in i.mappings.all() if m.click_entity in catalog.ENTITIES}
            for m in mods:
                edges.append({"from": f"m:{m}", "to": f"i:{i.pk}", "label": "data"})
        for c in Connection.objects.filter(organization=org, integrations__in=[i.pk for i in ints]).distinct():
            p = catalog.CONNECTORS.get(c.connector)
            nodes.append({"id": f"c:{c.pk}", "kind": "connection", "label": f"{c.name} ({catalog.PROVIDERS[p.provider].name if p else c.connector})",
                          "status": c.status, "health": c.health, "circuit": c.circuit, "ref": str(c.pk)})
        for m in sorted({e["from"][2:] for e in edges if e["from"].startswith("m:")}):
            nodes.append({"id": f"m:{m}", "kind": "module", "label": m.replace("_", " ").title()})
        return Response({"nodes": nodes, "edges": edges})


class SearchView(FinView):
    """Search integrations, connectors, event types and APIs ("payment failures" finds the payment integrations and events)."""

    def get(self, request):
        ctx = self.authz
        ctx.require("integrations.integration.view")
        q = (request.query_params.get("q") or "").strip().lower()
        if len(q) < 2:
            return Response({"results": []})
        org, words, out = ctx.organization, [w for w in q.replace("-", " ").split() if len(w) > 2], []

        def hit(text):
            """Words match on their stem (failures → failur), so plain-language queries find things."""
            t = text.lower()
            if not words:
                return q in t
            return sum(1 for w in words if (w[:-2] if len(w) > 5 else w) in t) >= max(1, len(words) - 1)

        for i in Integration.objects.filter(organization=org):
            if hit(f"{i.name} {i.number} {i.connector} {i.category} {i.purpose} {i.status}"):
                out.append({"kind": "Integration", "label": f"{i.number} {i.name}", "detail": i.get_status_display(), "to": f"{P}/integrations?open={i.pk}"})
        for c in catalog.CONNECTORS.values():
            if hit(f"{c.name} {catalog.PROVIDERS[c.provider].name} {c.category} {' '.join(c.operations)}"):
                out.append({"kind": "Connector", "label": c.name, "detail": c.category, "to": f"{P}/catalog?q={c.key}"})
        if ctx.has("integrations.event.view"):
            for e in EventType.objects.filter(organization=org):
                if hit(f"{e.key} {e.name} {e.owner_module} {e.description}"):
                    out.append({"kind": "Event type", "label": e.key, "detail": e.name, "to": f"{P}/event-types?open={e.pk}"})
        if ctx.has("integrations.api.view"):
            from .models import ApiDefinition

            for a in ApiDefinition.objects.filter(organization=org):
                if hit(f"{a.key} {a.name} {a.base_path}"):
                    out.append({"kind": "API", "label": f"{a.name} {a.version}", "detail": a.base_path, "to": f"{P}/apis?open={a.pk}"})
        if ctx.has("integrations.monitor.view") and any(w in q for w in ("fail", "error", "down")):
            for x in IntegrationLog.objects.filter(organization=org, outcome="failure").order_by("-created_at")[:5]:
                out.append({"kind": "Failure", "label": x.operation, "detail": x.summary, "to": f"{P}/logs?q={x.correlation_id or x.operation}"})
        return Response({"results": out[:40]})


class SubscriptionsForEndpointView(FinView):
    def get(self, request, pk):
        ctx = self.authz
        ctx.require("integrations.event.view")
        return Response({"results": [{"id": str(s.pk), "number": s.number, "event": s.event_type, "status": s.status}
                                     for s in Subscription.objects.filter(organization=ctx.organization, endpoint_id=pk)]})

class EventFeedView(FinView):
    """Pull feed for API clients (`Authorization: ClickKey …`, scope events.read) and for people with event access: events after a
    sequence number, oldest first, personal data masked. Clients keep the last `sequence` they processed (at-least-once)."""
    allow_service_accounts = True

    def get(self, request):
        acct = getattr(request, "os_service_account", None)
        if acct is not None:
            client = ApiClient.objects.filter(service_account=acct).first()
            if client is None:
                _bad("This key isn't registered as an API client.", code="permission_denied", status=403)
            org_id = client.organization_id
        else:
            ctx = self.authz
            ctx.require("integrations.event.view")
            org_id = ctx.organization.pk
        qp = request.query_params
        try:
            after = int(qp.get("after") or 0)
        except ValueError:
            _bad("after is a sequence number.", "after")
        qs = Event.objects.filter(organization_id=org_id, sequence__gt=after).order_by("sequence")
        if qp.get("types"):
            qs = qs.filter(type__in=[t.strip() for t in qp["types"].split(",") if t.strip()])
        pii = {e.key: e.pii_fields for e in EventType.objects.filter(organization_id=org_id)}
        rows = list(qs[:100])
        return Response({"events": [{"id": str(e.pk), "sequence": e.sequence, "type": e.type, "version": e.version, "occurredAt": e.occurred_at,
                                     "subject": e.subject, "data": core.mask(e.data, pii.get(e.type, ()))} for e in rows],
                         "next": rows[-1].sequence if rows else after, "more": qs.count() > len(rows)})
