"""Integrations registers (see apps.access.registers): integrations with their lifecycle, connections, Click's API catalog
and API clients, the event catalog, webhook endpoints and subscriptions, deliveries (with the dead-letter queue),
mappings, sync jobs, conflicts and reconciliation runs. Actions that aren't plain transitions (test, replay, run a sync,
issue a key, resolve a conflict) are separate endpoints in views.py."""

from __future__ import annotations

from apps.access.registers import F, Kind, Registry
from apps.core.api.exceptions import DomainError

from . import catalog, core
from .models import (CLASSIFICATION, CRITICALITY, ENVIRONMENTS, ApiClient, ApiDefinition, Connection, Delivery, EventType, Integration, IntegrationEvent,
                     Mapping, ReconciliationRun, Subscription, SyncConflict, SyncJob, WebhookEndpoint)

_n = core._n
NOBODY = "integrations.nobody.approve"  # set only by the approval engine or the platform


def ch(model, name):
    return model._meta.get_field(name).choices


def _ev(obj, kind, from_, to, actor, reason):
    core.ev(obj, kind, reason, actor, from_, to)


def _connectors(ctx):
    return [(c.key, f"{c.name} ({catalog.PROVIDERS[c.provider].name})") for c in catalog.CONNECTORS.values()]


def _connections(ctx):
    return Connection.objects.filter(organization=ctx.organization).exclude(status="revoked")


def _integrations(ctx):
    return Integration.objects.filter(organization=ctx.organization).exclude(status="retired")


def _credentials(ctx):
    from apps.sysadmin.models import Credential

    return Credential.objects.filter(organization=ctx.organization, status="active")


def _partners(ctx):
    from apps.partners.models import Partner

    return Partner.objects.exclude(business_name="").order_by("business_name")


def _event_types(ctx):
    return [(e.key, f"{e.key} — {e.name}") for e in EventType.objects.filter(organization=ctx.organization, status="active")]


def _outbound(ctx):
    return WebhookEndpoint.objects.filter(organization=ctx.organization, direction="outbound").exclude(status="disabled")


def _scopes(ctx):
    return [(s, s) for s in sorted({s for a in ApiDefinition.objects.filter(organization=ctx.organization) for s in a.scopes} | set(catalog.SCOPES))]


def _entities(ctx):
    return [(k, v[0]) for k, v in catalog.ENTITIES.items()]


def _modules(ctx):
    from apps.access import registry

    return [(m.key, m.label) for m in registry.MODULES]


def _unique(model, field="key", **extra):
    def check(ctx, request, data):
        import re

        v = str(data.get(field) or "").strip()
        if not re.fullmatch(r"[a-z][a-z0-9_.-]{1,59}", v):
            raise DomainError("Lowercase letters, digits, dots, hyphens or underscores, starting with a letter.", code="validation_error",
                              details={field: ["Invalid."]})
        flt = {"organization": ctx.organization, field: v, **{k: data.get(k) for k in extra}}
        if model.objects.filter(**flt).exists():
            raise DomainError("That key is already used.", code="validation_error", details={field: ["Already used."]})
        return {field: v}

    return check


def _dt(v):
    return v.isoformat() if v else None


# ---------------------------------------------------------------------------------------------------------------------
# Integrations
def _int_saved(ctx, request, i: Integration, data, changed=None):
    cn = catalog.CONNECTORS.get(i.connector)
    if cn is None:
        raise DomainError("Choose a connector from the catalog.", code="validation_error", details={"connector": ["Required."]})
    if not i.category:
        i.category = cn.category
    if changed is None:  # new: inherit what the connector implies
        i.financial = i.financial or cn.financial
        i.personal_data = i.personal_data or cn.personal_data
        if cn.internal and i.kind == "external":
            i.kind = "internal"
    if i.connection_id and i.connection.connector != i.connector:
        raise DomainError("The connection is for a different connector.", code="validation_error", details={"connection_id": ["Different connector."]})
    if i.status in ("active", "degraded", "failed") and changed and {"environment", "connector", "connection_id"} & set(changed):
        raise DomainError("Connector, connection and environment can't change while the integration is live. Suspend it first.",
                          code="invalid_transition", status_code=409)
    i.save()


def _int_guard(ctx, request, i: Integration, to, data):
    if to in ("active", "pending_approval"):
        if i.environment == "production" or to == "pending_approval":
            gaps = core.governance_gaps(i)
            if gaps and i.environment == "production":
                raise DomainError(f"Before going live in production, add: {', '.join(gaps)}.", code="validation_error",
                                  details={"governance": gaps})
        why = core.needs_approval(i)
        if to == "active" and why and i.status in ("testing", "configuring", "draft"):
            raise DomainError(f"Activation needs approval ({', '.join(why)}). Request activation instead.", code="approval_required", status_code=409)
        if i.connection_id is None:
            raise DomainError("Link a connection first.", code="validation_error", details={"connection_id": ["Required."]})
        if i.connection.status != "active":
            raise DomainError("Test the connection successfully first.", code="validation_error", details={"connection_id": ["Not active."]})


def _int_after(ctx, request, i: Integration, from_, to, data):
    if to == "pending_approval":
        why = core.needs_approval(i) or ["policy"]
        core.submit_change(request, i, "integration", f"Activate integration {i.number}: {i.name}",
                           f"{i.get_environment_display()} · {i.get_criticality_display()} criticality · {i.get_data_classification_display()} data. "
                           f"Needs approval because: {', '.join(why)}.\nPurpose: {i.purpose}")
    elif to == "active":
        core.activate(i, request.user)
    if to in ("suspended", "deprecated", "retired"):
        from apps.audit.services import record

        record(request, f"integrations.integration.{to}", category="config", module="integrations", resource=i,
               metadata={"criticality": i.criticality, "dependents": len(core.impact(i)["dependents"])})


def _int_detail(ctx, i: Integration):
    cn = catalog.CONNECTORS.get(i.connector)
    out = {"connector": {"key": i.connector, "name": cn.name if cn else i.connector, "provider": catalog.PROVIDERS[cn.provider].name if cn else "",
                         "operations": list(cn.operations) if cn else [], "docs": cn.docs if cn else ""},
           "connection": {"id": str(i.connection_id), "number": i.connection.number, "name": i.connection.name, "status": i.connection.status,
                          "circuit": i.connection.circuit} if i.connection_id else None,
           "needsApproval": core.needs_approval(i), "governanceGaps": core.governance_gaps(i), "health": core.health_of(i), "impact": core.impact(i),
           "dependencies": [{"id": str(d.pk), "number": d.number, "name": d.name, "status": d.status} for d in i.dependencies.all()],
           "mappings": [{"id": str(m.pk), "number": m.number, "name": m.name, "status": m.status, "entity": m.click_entity} for m in i.mappings.all()],
           "webhooks": [{"id": str(w.pk), "number": w.number, "name": w.name, "direction": w.direction, "status": w.status} for w in i.webhooks.all()],
           "lastSuccess": _dt(i.last_success_at), "lastFailure": _dt(i.last_failure_at), "activatedAt": _dt(i.activated_at),
           "approval": str(i.approval_id) if i.approval_id else None}
    return out


INTEGRATIONS = Kind(
    "integrations", "Integrations", Integration, "integrations.integration.view", "integrations.integration.configure", series="int_integration",
    title_field="name",
    desc="Each business and technical relationship with another system: purpose, owners, connector and connection, pattern, direction, data "
         "classification, criticality, SLA, runbook, dependencies and lifecycle. Production, financial, personal-data and partner integrations "
         "need approval to go live.",
    fields=[F("name", "Name", required=True), F("connector", "Connector", "select", required=True, options=_connectors, edit=True),
            F("kind", "Kind", "select", options=ch(Integration, "kind")), F("environment", "Environment", "select", options=ENVIRONMENTS),
            F("connection_id", "Connection", "fk", options=_connections, label_of=lambda c: f"{c.number} {c.name} ({c.environment})"),
            F("purpose", "Purpose", "textarea", half=False, hint="What it does and why — required for production."),
            F("description", "Description", "textarea", half=False),
            F("direction", "Data direction", "select", options=ch(Integration, "direction")), F("pattern", "Pattern", "select", options=ch(Integration, "pattern")),
            F("data_classification", "Data classification", "select", options=CLASSIFICATION), F("criticality", "Criticality", "select", options=CRITICALITY),
            F("personal_data", "Personal data", "checkbox"), F("financial", "Financial data", "checkbox"),
            F("owner_id", "Owner", "user"), F("technical_owner_id", "Technical owner", "user"), F("business_owner_id", "Business owner", "user"),
            F("partner_id", "Partner (partner-specific)", "fk", options=_partners, label_of=lambda p: p.business_name),
            F("sla_success_pct", "SLA: success %", "number"), F("sla_latency_ms", "SLA: latency (ms)", "int"),
            F("sync_every_minutes", "Sync every (minutes)", "int"), F("version", "Version"),
            F("payload_logging", "Keep masked payloads in logs", "checkbox"), F("log_retention_days", "Log retention (days)", "int"),
            F("data_residency", "Data residency"), F("documentation", "Documentation link"), F("fallback", "Fallback"),
            F("runbook", "Recovery procedure (runbook)", "textarea", half=False), F("expires_on", "Contract / access ends", "date")],
    columns=[("connector", "Connector", lambda x: catalog.CONNECTORS[x.connector].name if x.connector in catalog.CONNECTORS else x.connector),
             ("env", "Environment", lambda x: x.get_environment_display()), ("health", "Health", lambda x: x.get_health_display()),
             ("criticality", "Criticality", lambda x: x.get_criticality_display()), ("pattern", "Pattern", lambda x: x.get_pattern_display()),
             ("owner", "Owner", lambda x: _n(x.owner)), ("lastSuccess", "Last success", lambda x: _dt(x.last_success_at))],
    statuses={"draft": ["configuring", "retired"], "configuring": ["testing", "draft"], "testing": ["active", "pending_approval", "configuring"],
              "pending_approval": [], "active": ["suspended", "maintenance", "deprecated"], "degraded": ["suspended", "maintenance", "testing"],
              "failed": ["suspended", "testing"], "auth_expired": ["testing", "suspended"], "suspended": ["testing", "deprecated"],
              "maintenance": ["active", "testing"], "deprecated": ["retired", "active"], "retired": []},
    status_perm={"pending_approval": "integrations.integration.configure"}, reason_on=("suspended", "deprecated", "retired", "maintenance"),
    guard=_int_guard, after=_int_after, on_create=_int_saved, on_edit=_int_saved, detail=_int_detail,
    filters=("status", "environment", "criticality", "category", "health", "kind"), search=("number", "name", "connector", "purpose"),
    related=("owner", "connection"), ordering=("name",), event=_ev)


# ---------------------------------------------------------------------------------------------------------------------
def _conn_saved(ctx, request, c: Connection, data, changed=None):
    cn = catalog.CONNECTORS.get(c.connector)
    if cn is None:
        raise DomainError("Choose a connector from the catalog.", code="validation_error", details={"connector": ["Required."]})
    if c.auth_method not in cn.auth and c.auth_method != "none":
        raise DomainError(f"{cn.name} supports: {', '.join(cn.auth)}.", code="validation_error", details={"auth_method": ["Not supported."]})
    if c.base_url:
        core.check_url(c.base_url, False)
    if changed and {"credential_id", "environment", "auth_method"} & set(changed):
        c.status, c.health = "pending", "unknown"  # re-test after a credential or environment change
        c.save(update_fields=["status", "health", "updated_at"])
        from apps.audit.services import record

        record(request, "integrations.connection.credential_changed", category="security", module="integrations", resource=c, sensitive=True,
               metadata={"changed": sorted(changed)})


def _conn_detail(ctx, c: Connection):
    from apps.sysadmin.core import cred_state

    return {"checks": core.connection_checks(c), "circuit": c.circuit, "failureCount": c.failure_count, "circuitOpenedAt": _dt(c.circuit_opened_at),
            "lastTestedAt": _dt(c.last_tested_at), "lastTestResult": c.last_test_result, "lastSuccess": _dt(c.last_success_at),
            "credential": {"id": str(c.credential_id), "number": c.credential.number, "name": c.credential.name, "reference": c.credential.secret_ref,
                           **cred_state(c.credential)} if c.credential_id else None,
            "integrations": [{"id": str(i.pk), "number": i.number, "name": i.name, "status": i.status} for i in c.integrations.all()],
            "note": "Secrets never appear here — the credential is a reference resolved on the server when it's used."}


def _conn_after(ctx, request, c: Connection, from_, to, data):
    if to == "revoked":
        for i in c.integrations.filter(status__in=("active", "degraded", "failed", "testing")):
            old = i.status
            i.status = "suspended"
            i.save(update_fields=["status", "updated_at"])
            core.ev(i, "status", "Connection revoked", request.user, old, "suspended")


CONNECTIONS = Kind(
    "connections", "Connections", Connection, "integrations.connection.view", "integrations.connection.manage", series="int_connection",
    title_field="name",
    desc="Actual configured accounts or systems for a connector, per environment: authentication method, credential reference, owner, health "
         "and the circuit breaker. Test a connection before integrations use it.",
    fields=[F("name", "Name", required=True), F("connector", "Connector", "select", required=True, options=_connectors),
            F("environment", "Environment", "select", options=ENVIRONMENTS), F("auth_method", "Authentication", "select", options=ch(Connection, "auth_method")),
            F("credential_id", "Credential", "fk", options=_credentials, label_of=lambda c: f"{c.number} {c.name} ({c.environment})",
              hint="Add it in Administration → Certificates & credentials (a reference, never the secret)."),
            F("oauth_scopes", "OAuth scopes", "list"), F("account_ref", "Account / merchant ID"), F("base_url", "Base URL", half=False),
            F("owner_id", "Owner", "user"), F("partner_id", "Partner (partner's own connection)", "fk", options=_partners,
                                                 label_of=lambda p: p.business_name), F("expires_at", "Access expires", "datetime")],
    columns=[("connector", "Connector", lambda x: catalog.CONNECTORS[x.connector].name if x.connector in catalog.CONNECTORS else x.connector),
             ("env", "Environment", lambda x: x.get_environment_display()), ("auth", "Authentication", lambda x: x.get_auth_method_display()),
             ("health", "Health", lambda x: x.get_health_display()), ("circuit", "Circuit", lambda x: x.get_circuit_display()),
             ("tested", "Last tested", lambda x: _dt(x.last_tested_at)), ("owner", "Owner", lambda x: _n(x.owner))],
    statuses={"pending": ["revoked"], "active": ["revoked"], "failed": ["revoked"], "expired": ["revoked"]}, reason_on=("revoked",),
    status_perm={"active": NOBODY}, after=_conn_after, on_create=_conn_saved, on_edit=_conn_saved, detail=_conn_detail,
    filters=("status", "environment", "connector", "health", "circuit"), search=("number", "name", "connector", "account_ref"),
    related=("owner", "credential"), ordering=("name",), event=_ev)


# ---------------------------------------------------------------------------------------------------------------------
def _api_saved(ctx, request, a: ApiDefinition, data, changed=None):
    if not a.base_path.startswith("/api/"):
        raise DomainError("Base path starts with /api/.", code="validation_error", details={"base_path": ["Invalid."]})
    bad = [s for s in a.scopes if not s.startswith(a.key + ".")]
    if bad:
        raise DomainError(f"Scopes start with the API key ({a.key}.read, {a.key}.write).", code="validation_error", details={"scopes": bad})


def _api_guard(ctx, request, a: ApiDefinition, to, data):
    if to == "deprecated" and not (data.get("sunset_on") or a.sunset_on):
        raise DomainError("Set the sunset date before deprecating, so clients know when it stops.", code="validation_error",
                          details={"sunset_on": ["Required."]})
    if to == "retired":
        from django.utils import timezone

        users = [c.name for c in ApiClient.objects.filter(organization=a.organization, status="active") if set(c.scopes) & set(a.scopes)]
        others = ApiDefinition.objects.filter(organization=a.organization, key=a.key, status="active").exclude(pk=a.pk).exists()
        if users and not others and (a.sunset_on is None or a.sunset_on > timezone.localdate()):
            raise DomainError(f"Active clients still use it ({', '.join(users[:5])}) and its sunset date hasn't passed.", code="invalid_transition",
                              status_code=409)


def _api_detail(ctx, a: ApiDefinition):
    users = [c for c in ApiClient.objects.filter(organization=a.organization, status="active") if set(c.scopes) & set(a.scopes)]
    from datetime import timedelta

    from django.utils import timezone

    from .models import IntegrationLog

    calls = IntegrationLog.objects.filter(organization=a.organization, kind="api", operation__contains=a.base_path,
                                          created_at__gte=timezone.now() - timedelta(days=1))
    return {"clients": [{"id": str(c.pk), "number": c.number, "name": c.name, "kind": c.kind} for c in users],
            "usage24h": {"calls": calls.count(), "failures": calls.filter(outcome="failure").count(),
                         "rateLimited": calls.filter(error_class="rate_limit").count()},
            "versions": [{"id": str(v.pk), "version": v.version, "status": v.status, "sunset": v.sunset_on.isoformat() if v.sunset_on else None}
                         for v in ApiDefinition.objects.filter(organization=a.organization, key=a.key).order_by("version")],
            "auth": "Authorization: ClickKey <prefix>.<secret> — keys belong to API clients, are shown once and stored hashed."}


APIS = Kind(
    "apis", "API catalog", ApiDefinition, "integrations.api.view", "integrations.api.manage", series="int_api", title_field="name",
    desc="Click's own APIs: base path, version, audience, scopes, rate limit, documentation, deprecation and sunset. Retired versions refuse calls.",
    fields=[F("key", "Key", required=True, edit=False, hint="e.g. orders"), F("version", "Version", required=True, edit=False, hint="v1"),
            F("name", "Name", required=True), F("base_path", "Base path", required=True, hint="/api/v1/orders"),
            F("owner_module", "Owner module", "select", options=_modules), F("audience", "Audience", "select", options=ch(ApiDefinition, "audience")),
            F("scopes", "Scopes", "list", half=False, hint="orders.read, orders.write"), F("rate_limit_per_min", "Default rate limit / min", "int"),
            F("description", "Description", "textarea", half=False), F("documentation", "Documentation link", half=False), F("sunset_on", "Sunset", "date"),
            F("replaced_by_id", "Replaced by", "fk", options=lambda ctx: ApiDefinition.objects.filter(organization=ctx.organization),
              label_of=lambda a: f"{a.name} {a.version}")],
    columns=[("key", "Key", lambda x: x.key), ("version", "Version", lambda x: x.version), ("path", "Base path", lambda x: x.base_path),
             ("audience", "Audience", lambda x: x.get_audience_display()), ("rate", "Rate / min", lambda x: x.rate_limit_per_min),
             ("sunset", "Sunset", lambda x: x.sunset_on.isoformat() if x.sunset_on else None)],
    statuses={"draft": ["active"], "active": ["deprecated"], "deprecated": ["retired", "active"]}, reason_on=("deprecated", "retired"),
    guard=_api_guard, defaults=_unique(ApiDefinition, "key", version=True), on_create=_api_saved, on_edit=_api_saved, detail=_api_detail,
    filters=("status", "audience", "owner_module"), search=("number", "key", "name", "base_path"), ordering=("key", "version"), event=_ev)


# ---------------------------------------------------------------------------------------------------------------------
def _client_saved(ctx, request, c: ApiClient, data, changed=None):
    known = {s for a in ApiDefinition.objects.filter(organization=c.organization) for s in a.scopes}
    bad = [s for s in c.scopes if s not in known]
    if bad:
        raise DomainError(f"Unknown scopes: {', '.join(bad)}.", code="validation_error", details={"scopes": bad})
    if c.status == "active" and changed and {"scopes", "kind", "environment"} & set(changed):
        raise DomainError("Scopes, kind and environment of an active client change through a new request: suspend it, edit, and submit again.",
                          code="invalid_transition", status_code=409)


def _client_needs_approval(c: ApiClient) -> list[str]:
    why = []
    if c.kind in ("partner", "external"):
        why.append(f"{c.get_kind_display().lower()} access")
    if c.environment == "production":
        why.append("production")
    if any(s.endswith(".write") for s in c.scopes):
        why.append("write access")
    return why


def _client_guard(ctx, request, c: ApiClient, to, data):
    if to == "active" and c.status == "draft" and _client_needs_approval(c):
        raise DomainError(f"Needs approval ({', '.join(_client_needs_approval(c))}). Submit for approval.", code="approval_required", status_code=409)
    if to in ("active", "review") and not c.scopes:
        raise DomainError("Give the client at least one scope.", code="validation_error", details={"scopes": ["Required."]})


def _client_after(ctx, request, c: ApiClient, from_, to, data):
    from apps.audit.services import record

    if to == "review":
        core.submit_change(request, c, "api_client", f"API access {c.number}: {c.name}",
                           f"{c.get_kind_display()} · {c.get_environment_display()} · scopes {', '.join(c.scopes)} · {c.rate_limit_per_min}/min.\n{c.purpose}")
    if to == "revoked":
        core.revoke_client(c)
    record(request, f"integrations.api_client.{to}", category="security", module="integrations", resource=c, sensitive=True,
           metadata={"scopes": c.scopes})


def _client_detail(ctx, c: ApiClient):
    sa = c.service_account
    return {"needsApproval": _client_needs_approval(c), "key": {"prefix": sa.key_prefix, "lastUsed": _dt(sa.last_used_at), "revoked": bool(sa.revoked_at),
                                                               "expires": _dt(sa.expires_at)} if sa else None,
            "lastUsed": _dt(c.last_used_at), "approval": str(c.approval_id) if c.approval_id else None,
            "note": "Keys are shown once when issued and stored hashed. Issuing a new key revokes the previous one."}


CLIENTS = Kind(
    "api-clients", "API clients", ApiClient, "integrations.api.view", "integrations.api.manage", series="int_client", title_field="name",
    desc="Who may call Click's APIs: scopes, rate limit, environment and owner. Partner, external, production and write access need approval; "
         "keys are shown once and stored hashed.",
    fields=[F("name", "Name", required=True), F("kind", "Kind", "select", options=ch(ApiClient, "kind")),
            F("environment", "Environment", "select", options=ENVIRONMENTS), F("scopes", "Scopes", "multiselect", options=_scopes, half=False),
            F("rate_limit_per_min", "Rate limit / min", "int"), F("owner_id", "Owner", "user"),
            F("partner_id", "Partner", "fk", options=_partners, label_of=lambda p: p.business_name),
            F("purpose", "Purpose", "textarea", half=False, required=True), F("expires_on", "Access ends", "date")],
    columns=[("kind", "Kind", lambda x: x.get_kind_display()), ("env", "Environment", lambda x: x.get_environment_display()),
             ("scopes", "Scopes", lambda x: ", ".join(x.scopes)), ("rate", "Rate / min", lambda x: x.rate_limit_per_min),
             ("lastUsed", "Last used", lambda x: _dt(x.last_used_at)), ("owner", "Owner", lambda x: _n(x.owner))],
    statuses={"draft": ["active", "review", "revoked"], "review": [], "active": ["suspended", "revoked"], "suspended": ["active", "revoked", "draft"],
              "revoked": []}, reason_on=("suspended", "revoked"), guard=_client_guard, after=_client_after,
    on_create=_client_saved, on_edit=_client_saved, detail=_client_detail, filters=("status", "kind", "environment"), search=("number", "name", "purpose"),
    related=("owner", "service_account"), ordering=("name",), event=_ev)


# ---------------------------------------------------------------------------------------------------------------------
def _et_saved(ctx, request, e: EventType, data, changed=None):
    core.schema_check(e.schema)
    bad = [f for f in e.pii_fields if f not in e.schema.get("fields", {})]
    if bad:
        raise DomainError(f"Personal-data fields must be in the schema: {', '.join(bad)}.", code="validation_error", details={"pii_fields": bad})
    if changed and "schema" in changed:
        e.version += 1  # a schema change is a new version; consumers see it on every event
        e.save(update_fields=["version", "updated_at"])


def _et_detail(ctx, e: EventType):
    from .models import Event

    subs = Subscription.objects.filter(organization=e.organization, event_type=e.key)
    last = Event.objects.filter(organization=e.organization, type=e.key).first()
    return {"subscriptions": [{"id": str(s.pk), "number": s.number, "name": s.name, "endpoint": s.endpoint.name, "status": s.status} for s in subs],
            "published": Event.objects.filter(organization=e.organization, type=e.key).count(), "lastPublished": _dt(last.occurred_at) if last else None,
            "example": {"id": "evt_…", "type": e.key, "version": e.version, "occurredAt": "2026-12-16T10:00:00+05:30",
                        "data": {f: f"<{t}>" for f, t in e.schema.get("fields", {}).items()}}}


EVENT_TYPES = Kind(
    "event-types", "Event catalog", EventType, "integrations.event.view", "integrations.event.manage", series="int_event_type", title_field="name",
    desc="Every event Click publishes, with its owner module, schema, version, personal-data fields and whether it's financial (financial events "
         "are never replayed without approval). Changing a schema raises the version.",
    fields=[F("key", "Key", required=True, edit=False, hint="noun.verb, e.g. order.created"), F("name", "Name", required=True),
            F("owner_module", "Owner module", "select", options=_modules, required=True), F("description", "Description", "textarea", half=False),
            F("schema", "Schema", "json", half=False, hint='{"fields": {"order_id": "string", "amount": "number"}, "required": ["order_id"]}'),
            F("pii_fields", "Personal-data fields (masked)", "list"), F("financial", "Financial", "checkbox")],
    columns=[("key", "Key", lambda x: x.key), ("owner", "Owner", lambda x: x.owner_module), ("version", "Version", lambda x: x.version),
             ("pii", "Personal data", lambda x: bool(x.pii_fields)), ("financial", "Financial", lambda x: x.financial)],
    statuses={"active": ["deprecated"], "deprecated": ["active"]}, reason_on=("deprecated",), defaults=_unique(EventType),
    on_create=_et_saved, on_edit=_et_saved, detail=_et_detail, filters=("status", "owner_module", "financial"), search=("number", "key", "name"),
    ordering=("key",), event=_ev)


# ---------------------------------------------------------------------------------------------------------------------
def _wh_saved(ctx, request, w: WebhookEndpoint, data, changed=None):
    if w.direction == "outbound":
        if not w.url:
            raise DomainError("Give the receiver's URL.", code="validation_error", details={"url": ["Required."]})
        core.check_url(w.url, w.environment == "production")
        if w.environment == "production" and not w.secret_id:
            raise DomainError("Production webhooks are signed: choose the signing secret's credential.", code="validation_error",
                              details={"secret_id": ["Required."]})
    else:
        w.url = f"/api/v1/os/integrations/inbound/{w.pk}"
        unknown = [t for t in w.event_types if not EventType.objects.filter(organization=w.organization, key=t).exists()]
        if unknown:
            raise DomainError(f"Unknown event types: {', '.join(unknown)}.", code="validation_error", details={"event_types": unknown})
        if w.environment == "production" and not w.secret_id:
            raise DomainError("Production webhooks verify signatures: choose the signing secret's credential.", code="validation_error",
                              details={"secret_id": ["Required."]})
        w.save(update_fields=["url", "updated_at"])
    if w.status == "active" and changed and {"url", "environment", "secret_id"} & set(changed):
        from apps.audit.services import record

        if w.direction == "outbound" and w.environment == "production" and "url" in changed:
            raise DomainError("A new production destination needs approval: pause the endpoint, edit it and submit it again.",
                              code="invalid_transition", status_code=409)
        record(request, "integrations.webhook.changed", category="security", module="integrations", resource=w, metadata={"changed": sorted(changed)})


def _wh_guard(ctx, request, w: WebhookEndpoint, to, data):
    if to == "active" and w.status == "draft" and w.direction == "outbound" and w.environment == "production":
        raise DomainError("A new production destination needs approval. Submit it for approval.", code="approval_required", status_code=409)


def _wh_after(ctx, request, w: WebhookEndpoint, from_, to, data):
    if to == "review":
        core.submit_change(request, w, "webhook", f"Webhook destination {w.number}: {w.name}",
                           f"Outgoing to {w.url} ({w.get_environment_display()}). Events: "
                           + ", ".join(sorted({s.event_type for s in w.subscriptions.all()})) or "none yet")
    if to == "active":
        w.consecutive_failures, w.disabled_reason = 0, ""
        w.save(update_fields=["consecutive_failures", "disabled_reason", "updated_at"])


def _wh_detail(ctx, w: WebhookEndpoint):
    out = {"subscriptions": [{"id": str(s.pk), "number": s.number, "event": s.event_type, "status": s.status} for s in w.subscriptions.all()],
           "secret": {"number": w.secret.number, "name": w.secret.name, "reference": w.secret.secret_ref} if w.secret_id else None,
           "consecutiveFailures": w.consecutive_failures, "disabledReason": w.disabled_reason, "lastDelivery": _dt(w.last_delivery_at),
           "signature": "X-Click-Signature: t=<unix seconds>,v1=<hex HMAC-SHA256 of \"<t>.<raw body>\">; X-Click-Event-Id: <unique id>",
           "delivered24h": w.deliveries.filter(status="delivered").count(), "deadLettered": w.deliveries.filter(status="dead_lettered").count()}
    if w.direction == "inbound":
        out["receiveUrl"] = w.url
        out["rules"] = (f"Signed with the endpoint secret; timestamps older than {w.tolerance_seconds} s are refused; a repeated message ID is "
                        f"acknowledged but not processed again; at most {w.rate_limit_per_min} calls a minute; the event type must be accepted and "
                        "match its schema.")
    if w.environment != "production" and ctx.has("integrations.webhook.manage"):
        out["sandboxSecret"] = core.sandbox_secret(w)
    return out


WEBHOOKS = Kind(
    "webhooks", "Webhook endpoints", WebhookEndpoint, "integrations.webhook.view", "integrations.webhook.manage", series="int_webhook", title_field="name",
    desc="Incoming endpoints (signature, timestamp window, replay protection, rate limit, schema) and outgoing destinations (signed, retried, "
         "dead-lettered). New production destinations need approval. Sandbox endpoints never leave Click.",
    fields=[F("name", "Name", required=True), F("direction", "Direction", "select", options=ch(WebhookEndpoint, "direction"), edit=False),
            F("environment", "Environment", "select", options=ENVIRONMENTS), F("url", "Receiver URL (outgoing)", half=False),
            F("integration_id", "Integration", "fk", options=_integrations, label_of=lambda i: f"{i.number} {i.name}"),
            F("secret_id", "Signing secret", "fk", options=_credentials, label_of=lambda c: f"{c.number} {c.name}",
              hint="Required in production. Sandbox endpoints use a server-derived test secret."),
            F("event_types", "Accepted event types (incoming)", "multiselect", options=_event_types, half=False),
            F("tolerance_seconds", "Timestamp window (seconds)", "int"), F("rate_limit_per_min", "Rate limit / min", "int"),
            F("sandbox_behaviour", "Sandbox receiver answers", "select", options=ch(WebhookEndpoint, "sandbox_behaviour")), F("owner_id", "Owner", "user")],
    columns=[("direction", "Direction", lambda x: x.get_direction_display()), ("env", "Environment", lambda x: x.get_environment_display()),
             ("url", "URL", lambda x: x.url), ("failures", "Failures in a row", lambda x: x.consecutive_failures),
             ("last", "Last delivery", lambda x: _dt(x.last_delivery_at)), ("owner", "Owner", lambda x: _n(x.owner))],
    statuses={"draft": ["active", "review"], "review": [], "active": ["paused", "disabled"], "paused": ["active", "disabled"],
              "disabled": ["active", "draft"]}, reason_on=("paused", "disabled"), guard=_wh_guard, after=_wh_after,
    on_create=_wh_saved, on_edit=_wh_saved, detail=_wh_detail, filters=("status", "direction", "environment"), search=("number", "name", "url"),
    related=("owner", "secret", "integration"), ordering=("name",), event=_ev)


# ---------------------------------------------------------------------------------------------------------------------
def _sub_saved(ctx, request, s: Subscription, data, changed=None):
    if not EventType.objects.filter(organization=s.organization, key=s.event_type, status="active").exists():
        raise DomainError("Choose an active event type.", code="validation_error", details={"event_type": ["Unknown."]})
    if s.endpoint.direction != "outbound":
        raise DomainError("Subscriptions deliver to outgoing endpoints.", code="validation_error", details={"endpoint_id": ["Not outgoing."]})
    if not isinstance(s.filter, dict):
        raise DomainError('Filter is an object, e.g. {"city": "Hyderabad"}.', code="validation_error", details={"filter": ["Invalid."]})
    if not 1 <= s.max_attempts <= 10:
        raise DomainError("Attempts: 1 to 10.", code="validation_error", details={"max_attempts": ["1–10."]})


SUBSCRIPTIONS = Kind(
    "subscriptions", "Event subscriptions", Subscription, "integrations.event.view", "integrations.webhook.manage", series="int_subscription",
    title_field="name",
    desc="Which events go to which outgoing endpoint, with an optional filter and the retry budget. Only retryable errors are retried.",
    fields=[F("name", "Name", required=True), F("event_type", "Event type", "select", options=_event_types, required=True),
            F("endpoint_id", "Endpoint", "fk", options=_outbound, label_of=lambda w: f"{w.number} {w.name} ({w.environment})", required=True),
            F("filter", "Filter", "json", half=False, hint='{"city": "Hyderabad"} — empty for all'), F("max_attempts", "Attempts", "int"),
            F("owner_id", "Owner", "user")],
    columns=[("event", "Event", lambda x: x.event_type), ("endpoint", "Endpoint", lambda x: x.endpoint.name),
             ("filter", "Filter", lambda x: ", ".join(f"{k}={v}" for k, v in (x.filter or {}).items())), ("attempts", "Attempts", lambda x: x.max_attempts)],
    statuses={"active": ["paused", "retired"], "paused": ["active", "retired"]}, reason_on=("retired",), on_create=_sub_saved, on_edit=_sub_saved,
    filters=("status", "event_type"), search=("number", "name", "event_type"), related=("endpoint", "owner"), ordering=("event_type",), event=_ev)


# ---------------------------------------------------------------------------------------------------------------------
def _dlv_detail(ctx, d: Delivery):
    et = EventType.objects.filter(organization=d.organization, key=d.event.type).first()
    return {"event": {"id": str(d.event_id), "type": d.event.type, "subject": d.event.subject, "sequence": d.event.sequence,
                      "occurredAt": _dt(d.event.occurred_at), "data": core.mask(d.event.data, et.pii_fields if et else ())},
            "endpoint": {"id": str(d.endpoint_id), "number": d.endpoint.number, "name": d.endpoint.name, "status": d.endpoint.status},
            "attempts": d.attempts, "maxAttempts": d.max_attempts, "nextAttempt": _dt(d.next_attempt_at), "responseCode": d.response_code,
            "latencyMs": d.latency_ms, "errorClass": d.get_error_class_display() if d.error_class else None, "lastError": d.last_error,
            "retryable": d.error_class in core.RETRYABLE, "simulated": d.simulated, "resolution": d.resolution, "resolvedBy": _n(d.resolved_by),
            "replayOf": {"id": str(d.replay_of_id), "number": d.replay_of.number} if d.replay_of_id else None,
            "impact": core.replay_impact(d) if d.status in ("dead_lettered", "delivered", "discarded", "resolved") else None,
            "actions": [a for a, ok in (("retry", d.status == "retrying"), ("replay", d.status in ("dead_lettered", "delivered", "discarded", "resolved")),
                                        ("discard", d.status == "dead_lettered"), ("resolve", d.status == "dead_lettered"))
                        if ok and ctx.has("integrations.event.replay")]}


DELIVERIES = Kind(
    "deliveries", "Deliveries", Delivery, "integrations.event.view", "integrations.nobody.manage", create_perm="integrations.nobody.create",
    title_field="label",
    desc="Every event delivery attempt: response, latency, error class and retries. Dead-lettered deliveries can be inspected, replayed (financial "
         "events only with approval), discarded or resolved.",
    fields=[F("number", "Number", edit=False)],
    columns=[("event", "Event", lambda x: x.event.type), ("endpoint", "Endpoint", lambda x: x.endpoint.name), ("attempts", "Attempts", lambda x: x.attempts),
             ("code", "Response", lambda x: x.response_code), ("error", "Error", lambda x: x.get_error_class_display() if x.error_class else None),
             ("next", "Next attempt", lambda x: _dt(x.next_attempt_at)), ("sandbox", "Sandbox", lambda x: x.simulated)],
    statuses={s: [] for s, _ in ch(Delivery, "status")}, detail=_dlv_detail, filters=("status", "error_class", "endpoint"), search=("number", "last_error"),
    related=("event", "endpoint", "replay_of", "resolved_by"), ordering=("-created_at",), event=_ev)


# ---------------------------------------------------------------------------------------------------------------------
def _map_saved(ctx, request, m: Mapping, data, changed=None):
    core.mapping_check(m)
    if changed and {"fields", "source_of_truth", "conflict_policy", "dedupe_keys"} & set(changed) and m.status == "active":
        m.version += 1
        m.save(update_fields=["version", "updated_at"])
        core.ev(m, "version", f"Mapping changed → version {m.version}: {', '.join(sorted(changed))}", request.user)


def _map_detail(ctx, m: Mapping):
    return {"transforms": catalog.TRANSFORMS, "entity": catalog.ENTITIES.get(m.click_entity, (m.click_entity, ""))[0],
            "owner": catalog.ENTITIES.get(m.click_entity, ("", ""))[1],
            "lastSync": next(({"id": str(j.pk), "number": j.number, "status": j.status, "counts": j.counts} for j in m.syncs.all()[:1]), None),
            "note": "Imports are staged and the owning module applies them; fields Click owns are never overwritten silently."}


MAPPINGS = Kind(
    "mappings", "Mappings", Mapping, "integrations.sync.view", "integrations.sync.manage", series="int_mapping", title_field="name",
    desc="Entity and field mapping with transformations, source of truth (per record or per field), conflict policy and de-duplication keys. "
         "Changing an active mapping raises its version.",
    fields=[F("name", "Name", required=True), F("integration_id", "Integration", "fk", options=_integrations, label_of=lambda i: f"{i.number} {i.name}",
                                                  required=True),
            F("click_entity", "Click record", "select", options=_entities, required=True), F("external_entity", "External record", required=True),
            F("fields", "Fields", "json", half=False,
              hint='[{"click": "name", "external": "DisplayName", "transform": "title", "required": true, "authority": "click"}]'),
            F("source_of_truth", "Source of truth", "select", options=ch(Mapping, "source_of_truth")),
            F("conflict_policy", "Conflicts", "select", options=ch(Mapping, "conflict_policy")), F("dedupe_keys", "De-duplication keys", "list")],
    columns=[("integration", "Integration", lambda x: x.integration.name), ("entity", "Click record", lambda x: catalog.ENTITIES.get(x.click_entity, ("",))[0]),
             ("external", "External", lambda x: x.external_entity), ("fields", "Fields", lambda x: len(x.fields or [])),
             ("truth", "Source of truth", lambda x: x.get_source_of_truth_display()), ("version", "Version", lambda x: x.version)],
    statuses={"draft": ["active"], "active": ["retired", "draft"], "retired": ["draft"]}, reason_on=("retired",), on_create=_map_saved, on_edit=_map_saved,
    detail=_map_detail, filters=("status", "click_entity", "integration"), search=("number", "name", "external_entity"), related=("integration",),
    ordering=("name",), event=_ev)


def _sync_detail(ctx, j: SyncJob):
    recs = j.records.all()[:200]
    return {"counts": j.counts, "cursor": {"from": j.cursor_from, "to": j.cursor_to}, "error": j.error,
            "errorClass": j.get_error_class_display() if j.error_class else None, "started": _dt(j.started_at), "finished": _dt(j.finished_at),
            "records": [{"action": r.action, "externalId": r.external_id, "clickId": r.click_id, "data": r.data, "errors": r.errors} for r in recs]}


SYNCS = Kind(
    "syncs", "Sync jobs", SyncJob, "integrations.sync.view", "integrations.nobody.manage", create_perm="integrations.nobody.create", title_field="label",
    desc="Synchronization runs: records read, new, updated, unchanged, duplicates, conflicts and invalid, with the incremental cursor.",
    fields=[F("number", "Number", edit=False)],
    columns=[("integration", "Integration", lambda x: x.integration.name), ("mode", "Mode", lambda x: x.get_mode_display()),
             ("read", "Read", lambda x: (x.counts or {}).get("read")), ("new", "New", lambda x: (x.counts or {}).get("create")),
             ("updated", "Updated", lambda x: (x.counts or {}).get("update")), ("conflicts", "Conflicts", lambda x: (x.counts or {}).get("conflict")),
             ("invalid", "Invalid", lambda x: (x.counts or {}).get("invalid")), ("finished", "Finished", lambda x: _dt(x.finished_at)),
             ("by", "By", lambda x: _n(x.triggered_by) or "Schedule")],
    statuses={s: [] for s, _ in ch(SyncJob, "status")}, detail=_sync_detail, filters=("status", "integration"), search=("number", "error"), related=("integration", "triggered_by"), event=_ev)


CONFLICTS = Kind(
    "conflicts", "Sync conflicts", SyncConflict, "integrations.sync.view", "integrations.nobody.manage", create_perm="integrations.nobody.create",
    title_field="label",
    desc="Fields changed outside Click that Click owns. Nothing is overwritten until someone decides.",
    fields=[F("field", "Field", edit=False)],
    columns=[("integration", "Integration", lambda x: x.integration.name), ("entity", "Record", lambda x: catalog.ENTITIES.get(x.entity, (x.entity,))[0]),
             ("external", "External ID", lambda x: x.external_id), ("click", "Click value", lambda x: x.click_value),
             ("ext", "External value", lambda x: x.external_value), ("resolution", "Decision", lambda x: x.get_resolution_display() if x.resolution else None)],
    statuses={"open": [], "resolved": []}, filters=("status", "integration", "entity"), search=("number", "field", "external_id"), related=("integration", "resolved_by"), event=_ev)


RECONCILIATIONS = Kind(
    "reconciliations", "Reconciliation", ReconciliationRun, "integrations.sync.view", "integrations.nobody.manage",
    create_perm="integrations.nobody.create", title_field="label",
    desc="Click's records against the provider's, with every amount kept apart: transaction value, customer payment, partner amount, Click commission "
         "and fee, taxes, gateway fee, refunds and net payable. Finance decides the accounting.",
    fields=[F("note", "Note", "textarea", half=False)],
    columns=[("integration", "Integration", lambda x: x.integration.name), ("period", "Period", lambda x: f"{x.period_start} – {x.period_end}"),
             ("matched", "Matched", lambda x: x.matched), ("mismatches", "Mismatches", lambda x: len(x.mismatches or [])),
             ("by", "Run by", lambda x: _n(x.run_by))],
    statuses={"mismatched": ["resolved"]}, status_perm={"resolved": "integrations.sync.manage"}, reason_on=("resolved",),
    detail=lambda ctx, r: {"click": r.click_totals, "external": r.external_totals, "mismatches": r.mismatches, "keys": core.FIN_KEYS},
    filters=("status", "integration"), search=("number",), related=("integration", "run_by"), event=_ev)


REGISTRY = Registry("integrations", [INTEGRATIONS, CONNECTIONS, APIS, CLIENTS, EVENT_TYPES, WEBHOOKS, SUBSCRIPTIONS, DELIVERIES, MAPPINGS, SYNCS,
                                     CONFLICTS, RECONCILIATIONS], event_model=IntegrationEvent)
