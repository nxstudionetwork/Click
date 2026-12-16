"""Integrations: connections are tested before use and production needs real secrets on the server; financial, production and
partner integrations need approval by someone else and full governance; events are validated, de-duplicated and delivered
with signed, retried deliveries — only retryable errors are retried, the rest are dead-lettered, and financial replays need
approval; incoming webhooks check signature, timestamp, duplicates, type and schema; production destinations must be public
HTTPS; syncs map, validate, de-duplicate and never silently overwrite fields Click owns; reconciliation keeps amounts
apart; API clients are limited by status, scope and rate; operators can't configure and approvers can't approve their own."""

import json
import time

import pytest
from rest_framework.test import APIClient

from apps.access.tests import os_seed, signed_in  # noqa: F401
from apps.integrations import core
from apps.integrations.models import ApiClient, Connection, Delivery, Event, Integration, SyncConflict, WebhookEndpoint
from apps.sysadmin.models import Credential

A = "/api/v1/os/integrations"
pytestmark = pytest.mark.django_db
OMKAR, NAINA, SAMEER, DIVYA = "omkar.patil@click.dev", "naina.reddy@click.dev", "sameer.joshi@click.dev", "divya.patel@click.dev"


def ok(r, code=200):
    assert r.status_code == code, r.content
    return r.json()


def err(r, code, status=None):
    assert r.status_code == (status or r.status_code) and r.json()["error"]["code"] == code, r.content
    return r.json()


def approve(client, approval_id):
    return ok(client.post(f"/api/v1/os/approvals/{approval_id}/approve", {"comment": "ok"}, format="json"))


def to(client, kind, pk, status, **data):
    return client.post(f"{A}/r/{kind}/{pk}/to/{status}", data, format="json")


@pytest.fixture(autouse=True)
def _staging(settings):
    settings.CLICK_ENVIRONMENT = "staging"  # the console refuses test events in production (the default when unset)


def test_connections_integrations_lifecycle_and_approval(os_seed):
    omkar, naina, sameer, divya = signed_in(OMKAR), signed_in(NAINA), signed_in(SAMEER), signed_in(DIVYA)
    err(divya.get(f"{A}/home"), "permission_denied", 403)
    home = ok(omkar.get(f"{A}/home"))
    assert home["overall"]["pendingApproval"] >= 1 and "security" in home
    cat = ok(omkar.get(f"{A}/catalog", {"category": "payments"}))["results"]
    assert cat and all(c["category"] == "payments" for c in cat)

    cred = Credential.objects.filter(organization=os_seed, name__contains="Razorpay test key").first()
    # Operators keep things running; they don't set up integrations.
    err(sameer.post(f"{A}/r/integrations", {"name": "X", "connector": "razorpay"}, format="json"), "permission_denied", 403)

    c = ok(omkar.post(f"{A}/r/connections", {"name": "Razorpay test 2", "connector": "razorpay", "environment": "sandbox", "authMethod": "api_key",
                                             "credentialId": str(cred.pk)}, format="json"), 201)
    t = ok(omkar.post(f"{A}/connections/{c['id']}/test"))
    assert t["ok"] and t["status"] == "active"
    # Unsupported authentication for the connector is refused.
    err(omkar.post(f"{A}/r/connections", {"name": "Bad", "connector": "razorpay", "authMethod": "basic", "credentialId": str(cred.pk)}, format="json"),
        "validation_error", 400)
    # Production: the secret must be on the server (it isn't), so the test fails and the connection isn't usable.
    p = ok(omkar.post(f"{A}/r/connections", {"name": "Razorpay live", "connector": "razorpay", "environment": "production", "authMethod": "api_key",
                                             "credentialId": str(cred.pk)}, format="json"), 201)
    assert not ok(omkar.post(f"{A}/connections/{p['id']}/test"))["ok"]
    assert Connection.objects.get(pk=p["id"]).status == "failed"

    i = ok(omkar.post(f"{A}/r/integrations", {"name": "Payments v2", "connector": "razorpay", "environment": "sandbox", "connectionId": c["id"],
                                              "purpose": "Payments", "criticality": "critical"}, format="json"), 201)
    obj = Integration.objects.get(pk=i["id"])
    assert obj.financial and obj.personal_data  # inherited from the connector
    ok(to(omkar, "integrations", i["id"], "configuring"))
    ok(to(omkar, "integrations", i["id"], "testing"))
    err(to(omkar, "integrations", i["id"], "active"), "approval_required", 409)
    ok(to(omkar, "integrations", i["id"], "pending_approval"))
    obj.refresh_from_db()
    assert obj.status == "pending_approval" and obj.approval_id
    # Not by the requester, and not by an operator.
    assert omkar.post(f"/api/v1/os/approvals/{obj.approval_id}/approve", {"comment": "mine"}, format="json").status_code in (403, 409)
    approve(naina, obj.approval_id)
    obj.refresh_from_db()
    assert obj.status == "active" and obj.activated_at

    # Production governance: owners, purpose, runbook and an active connection in the same environment.
    prod = ok(omkar.post(f"{A}/r/integrations", {"name": "Live payments", "connector": "razorpay", "environment": "production", "connectionId": p["id"]},
                         format="json"), 201)
    ok(to(omkar, "integrations", prod["id"], "configuring"))
    ok(to(omkar, "integrations", prod["id"], "testing"))
    e = err(to(omkar, "integrations", prod["id"], "pending_approval"), "validation_error", 400)
    assert "Recovery procedure (runbook)" in e["error"]["details"]["governance"]

    # Impact analysis and the dependency map.
    seeded = Integration.objects.get(organization=os_seed, name__contains="Razorpay payments")
    d = ok(omkar.get(f"{A}/r/integrations/{seeded.pk}"))
    assert any("Click customer" in x["name"] for x in d["extra"]["impact"]["dependents"]) and d["extra"]["governanceGaps"] == []
    g = ok(omkar.get(f"{A}/graph"))
    assert any(n["kind"] == "connection" for n in g["nodes"]) and g["edges"]

    # Circuit breaker: the seeded Shiprocket connection is open; a reset closes it (audited).
    ship = Connection.objects.get(organization=os_seed, name__contains="Shiprocket")
    assert ship.circuit == "open"
    ok(sameer.post(f"{A}/connections/{ship.pk}/reset-circuit"))
    ship.refresh_from_db()
    assert ship.circuit == "closed"


def test_events_webhooks_retries_dead_letters_and_replay(os_seed):
    omkar, naina, sameer = signed_in(OMKAR), signed_in(NAINA), signed_in(SAMEER)
    w = ok(omkar.post(f"{A}/r/webhooks", {"name": "Test receiver", "direction": "outbound", "environment": "sandbox", "url": "https://rx.example.com/h",
                                          "sandboxBehaviour": "timeout"}, format="json"), 201)
    ok(to(omkar, "webhooks", w["id"], "active"))
    ok(omkar.post(f"{A}/r/subscriptions", {"name": "Projects", "eventType": "project.created", "endpointId": w["id"], "maxAttempts": 3}, format="json"), 201)

    # Schema: required fields and types are checked; unknown types are refused.
    v = ok(omkar.post(f"{A}/console/validate", {"type": "project.created", "data": {"name": 5}}, format="json"))
    assert not v["valid"] and len(v["errors"]) == 2
    err(omkar.post(f"{A}/console/publish", {"type": "nope.happened", "data": {}}, format="json"), "validation_error", 400)
    ev1 = ok(omkar.post(f"{A}/console/publish", {"type": "project.created", "data": {"project_id": "PRJ-1", "name": "Launch"}}, format="json"), 201)
    assert ev1["deliveries"] == 1
    # Idempotency: the same key returns the same event, no second delivery.
    a = core.publish(os_seed, "project.created", {"project_id": "PRJ-2"}, source="t", idempotency_key="k-1")
    b = core.publish(os_seed, "project.created", {"project_id": "PRJ-2"}, source="t", idempotency_key="k-1")
    assert a.pk == b.pk and Delivery.objects.filter(event=a).count() == 1

    d = Delivery.objects.get(event_id=ev1["id"])
    ok(sameer.post(f"{A}/deliveries/process"))
    d.refresh_from_db()
    assert d.status == "retrying" and d.error_class == "timeout" and d.attempts == 1  # retryable → retried later
    WebhookEndpoint.objects.filter(pk=w["id"]).update(sandbox_behaviour="reject")
    r = ok(sameer.post(f"{A}/deliveries/{d.pk}/retry"))
    assert r["status"] == "dead_lettered"  # a 400 is not retryable
    err(omkar.post(f"{A}/deliveries/{d.pk}/discard", {}, format="json"), "validation_error", 400)  # a reason is required

    WebhookEndpoint.objects.filter(pk=w["id"]).update(sandbox_behaviour="accept")
    rep = ok(sameer.post(f"{A}/deliveries/{d.pk}/replay", {"reason": "Receiver fixed"}, format="json"))
    assert rep["status"] == "pending"
    err(sameer.post(f"{A}/deliveries/{d.pk}/replay", {"reason": "again"}, format="json"), "duplicate", 409)
    ok(sameer.post(f"{A}/deliveries/process"))
    assert Delivery.objects.get(pk=rep["id"]).status == "delivered"

    # Financial events: replay needs approval by someone else.
    fin = Delivery.objects.filter(organization=os_seed, status="dead_lettered", event__type="payment.completed").first()
    assert fin is not None
    WebhookEndpoint.objects.filter(pk=fin.endpoint_id).update(sandbox_behaviour="accept")
    rf = ok(sameer.post(f"{A}/deliveries/{fin.pk}/replay", {"reason": "Accounting bridge fixed"}, format="json"))
    assert rf["status"] == "awaiting_approval"
    approve(naina, Delivery.objects.get(pk=rf["id"]).approval_id)
    assert Delivery.objects.get(pk=rf["id"]).status == "pending"

    # Production destinations must be public HTTPS.
    err(omkar.post(f"{A}/r/webhooks", {"name": "Internal", "direction": "outbound", "environment": "production", "url": "https://127.0.0.1/h"},
                   format="json"), "validation_error", 400)
    err(omkar.post(f"{A}/r/webhooks", {"name": "Plain", "direction": "outbound", "environment": "production", "url": "http://example.com/h"},
                   format="json"), "validation_error", 400)

    # Incoming: signature, timestamp window, duplicates, accepted types, schema.
    i = ok(omkar.post(f"{A}/r/webhooks", {"name": "CRM in", "direction": "inbound", "environment": "sandbox", "eventTypes": ["customer.updated"]},
                      format="json"), 201)
    ok(to(omkar, "webhooks", i["id"], "active"))
    ep = WebhookEndpoint.objects.get(pk=i["id"])
    secret, anon, url = core.sandbox_secret(ep), APIClient(), f"{A}/inbound/{ep.pk}"

    def call(body, sig=None):
        raw = json.dumps(body)
        return anon.post(url, data=raw, content_type="application/json", HTTP_X_CLICK_SIGNATURE=sig or core.sign(secret, raw))

    good = {"id": "m-1", "type": "customer.updated", "data": {"customer_id": "C-9", "changed": ["email"]}}
    assert call(good).status_code == 202
    assert call(good).json()["status"] == "duplicate"
    assert call({**good, "id": "m-2"}, sig="t=%d,v1=deadbeef" % int(time.time())).status_code == 401
    raw = json.dumps({**good, "id": "m-3"})
    assert anon.post(url, data=raw, content_type="application/json", HTTP_X_CLICK_SIGNATURE=core.sign(secret, raw, int(time.time()) - 3600)).status_code == 401
    assert call({"id": "m-4", "type": "order.created", "data": {"order_id": "O"}}).status_code == 422
    assert call({"id": "m-5", "type": "customer.updated", "data": {}}).status_code == 422
    assert Event.objects.filter(organization=os_seed, source=f"webhook:{ep.number}").count() == 1
    msgs = ok(omkar.get(f"{A}/inbound-messages"))["results"]
    assert {"accepted", "duplicate", "rejected"} <= {m["status"] for m in msgs}
    t = ok(omkar.post(f"{A}/webhooks/{ep.pk}/test"))
    assert t["ok"]

    # The event stream masks personal data.
    stream = ok(sameer.get(f"{A}/events", {"type": "customer.created"}))["results"]
    assert stream and "•••" in stream[0]["data"]["email"]


def test_sync_conflicts_reconciliation_and_api_clients(os_seed):
    omkar, sameer, naina = signed_in(OMKAR), signed_in(SAMEER), signed_in(NAINA)
    zoho = Integration.objects.get(organization=os_seed, name__contains="Zoho Books")
    m = ok(omkar.post(f"{A}/r/mappings", {"name": "Contacts v2", "integrationId": str(zoho.pk), "clickEntity": "customer", "externalEntity": "contacts",
                                          "fields": [{"click": "name", "external": "DisplayName", "transform": "title", "required": True},
                                                     {"click": "gstin", "external": "GSTIN", "transform": "upper"}],
                                          "dedupeKeys": ["gstin"], "conflictPolicy": "manual"}, format="json"), 201)
    err(omkar.post(f"{A}/r/mappings", {"name": "Bad", "integrationId": str(zoho.pk), "clickEntity": "customer", "externalEntity": "x",
                                       "fields": [{"click": "name", "external": "N", "transform": "rot13"}]}, format="json"), "validation_error", 400)
    ok(to(omkar, "mappings", m["id"], "active"))
    pv = ok(omkar.post(f"{A}/console/preview", {"mapping": m["id"], "sampleJson": json.dumps({"DisplayName": "  acme  traders llp", "GSTIN": "36aab"})}, format="json"))
    assert pv["output"] == {"name": "Acme Traders Llp", "gstin": "36AAB"} and not pv["errors"]

    j = ok(sameer.post(f"{A}/integrations/{zoho.pk}/sync", {"mapping": m["id"], "mode": "full"}, format="json"), 201)
    counts = j["detail"]["counts"]
    assert counts["create"] == 3 and counts["duplicate"] == 1 and counts["invalid"] == 1 and j["status"] == "partial"
    j2 = ok(sameer.post(f"{A}/integrations/{zoho.pk}/sync", {"mapping": m["id"]}, format="json"), 201)
    assert j2["detail"]["counts"]["conflict"] == 1  # the upstream rename of a field Click owns waits for a decision
    c = SyncConflict.objects.filter(integration=zoho, status="open", job_id=j2["id"]).get()
    err(omkar.post(f"{A}/conflicts/{c.pk}/resolve", {"resolution": "manual"}, format="json"), "validation_error", 400)
    ok(sameer.post(f"{A}/conflicts/{c.pk}/resolve", {"resolution": "external"}, format="json"))
    c.refresh_from_db()
    assert c.status == "resolved" and c.resolved_value == "Deccan Fresh Farms LLP"

    # Reconciliation keeps every amount apart.
    pay = Integration.objects.get(organization=os_seed, name__contains="Razorpay payments")
    r = ok(sameer.post(f"{A}/integrations/{pay.pk}/reconcile", {}, format="json"), 201)
    tot = r["detail"]["click"]
    for k in ("transactionValue", "customerPayment", "partnerAmount", "clickCommission", "clickPlatformFee", "taxes", "gatewayFee", "refunds", "netPayable"):
        assert k in tot
    assert tot["count"] >= 1 and all(m_["paymentId"] and m_["issue"] for m_ in r["detail"]["mismatches"])
    assert r["status"] == ("mismatched" if r["detail"]["mismatches"] else "matched")

    # API clients: approval for partner access; internal read-only can go live directly; keys shown once.
    p = ok(omkar.post(f"{A}/r/api-clients", {"name": "Partner X", "kind": "partner", "scopes": ["orders.read"], "purpose": "POS"}, format="json"), 201)
    err(to(omkar, "api-clients", p["id"], "active"), "approval_required", 409)
    ok(to(omkar, "api-clients", p["id"], "review"))
    approve(naina, ApiClient.objects.get(pk=p["id"]).approval_id)
    assert ApiClient.objects.get(pk=p["id"]).status == "active"
    err(omkar.post(f"{A}/r/api-clients", {"name": "Y", "scopes": ["made.up"], "purpose": "x"}, format="json"), "validation_error", 400)

    i = ok(omkar.post(f"{A}/r/api-clients", {"name": "Feed reader", "kind": "internal", "scopes": ["events.read"], "rateLimitPerMin": 3,
                                             "purpose": "Reads the event feed"}, format="json"), 201)
    ok(to(omkar, "api-clients", i["id"], "active"))
    key = ok(omkar.post(f"{A}/api-clients/{i['id']}/key"))["key"]
    bot = APIClient()
    bot.credentials(HTTP_AUTHORIZATION=f"ClickKey {key}")
    f1 = ok(bot.get(f"{A}/feed", {"after": 0}))
    assert f1["events"] and f1["next"] >= f1["events"][-1]["sequence"]
    assert all("@" not in str(e["data"].get("email", "")) or "•••" in e["data"]["email"] for e in f1["events"])
    ok(bot.get(f"{A}/feed", {"after": f1["next"]}))
    ok(bot.get(f"{A}/feed"))
    assert bot.get(f"{A}/feed").status_code == 429  # rate limit: 3 a minute
    assert bot.get(f"{A}/home").status_code == 403  # interactive endpoints stay closed to keys

    # Without the scope, or suspended, the key stops working.
    ApiClient.objects.filter(pk=i["id"]).update(scopes=["orders.read"], rate_limit_per_min=100)
    assert bot.get(f"{A}/feed").status_code == 403
    ApiClient.objects.filter(pk=i["id"]).update(scopes=["events.read"], status="suspended")
    assert bot.get(f"{A}/feed").status_code == 403
    # A new key revokes the old one.
    ApiClient.objects.filter(pk=i["id"]).update(status="active")
    ok(omkar.post(f"{A}/api-clients/{i['id']}/key"))
    assert bot.get(f"{A}/feed").status_code == 401
    logs = ok(sameer.get(f"{A}/logs", {"kind": "api"}))["results"]
    assert any(x["errorClass"] == "Rate limit" for x in logs)
    assert ok(omkar.get(f"{A}/search", {"q": "payment failures"}))["results"]
