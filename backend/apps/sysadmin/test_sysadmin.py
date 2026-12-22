"""Administration & System Settings: settings resolve through scopes and explain where a value comes from; low-risk changes
apply directly while high-risk ones need approval by someone other than the requester; rollback goes back through the same
controls; numbering never moves backwards; turning a flag off is immediate; disabling a module removes it from everyone's
API until it's enabled again and core modules can't be disabled; read-only maintenance pauses changes except for
maintenance administrators; credentials never hold secrets; custom fields are approved before use and picklist values in
use are never deleted; exports never contain secret references and imports always need approval; people without
administration permissions see only their own flags, notices and preferences."""

import json

import pytest
from django.utils import timezone

from apps.access.tests import os_seed, signed_in  # noqa: F401
from apps.sysadmin import core
from apps.sysadmin.models import ConfigChange, CustomField, FeatureFlag, ModuleSetting, Picklist, SettingValue

A = "/api/v1/os/sysadmin"
pytestmark = pytest.mark.django_db
KUNAL, SHALINI, VIKRAM, DIVYA, DEV = ("kunal.bose@click.dev", "shalini.pillai@click.dev", "vikram.shah@click.dev", "divya.patel@click.dev",
                                      "dev.malhotra@click.dev")


def ok(r, code=200):
    assert r.status_code == code, r.content
    return r.json()


def err(r, code, status=None):
    assert r.status_code == (status or r.status_code) and r.json()["error"]["code"] == code, r.content
    return r.json()


def user(email):
    from apps.users.models import User

    return User.objects.get(email=email)


def pref(client, key):
    return next(p["value"] for p in ok(client.get(f"{A}/me"))["preferences"] if p["key"] == key)


def approve(client, change_id, status=200):
    c = ConfigChange.objects.get(pk=change_id)
    return client.post(f"/api/v1/os/approvals/{c.approval_id}/approve", {"comment": "ok"}, format="json")


def test_settings_changes_approval_rollback_and_numbering(os_seed):
    kunal, shalini, divya = signed_in(KUNAL), signed_in(SHALINI), signed_in(DIVYA)

    # Approvers review; they don't make changes. Employees don't see administration.
    err(shalini.post(f"{A}/changes", {"key": "regional.date_format", "value": "DD/MM/YYYY", "reason": "x"}, format="json"), "permission_denied", 403)
    err(divya.get(f"{A}/settings"), "permission_denied", 403)

    # Validation: unknown options, server-managed baselines and a missing reason are refused.
    err(kunal.post(f"{A}/changes", {"key": "regional.date_format", "value": "DD.MM.YY", "reason": "x"}, format="json"), "validation_error", 400)
    err(kunal.post(f"{A}/changes", {"key": "security.session_idle_minutes", "value": 600, "reason": "x"}, format="json"), "validation_error", 400)
    err(kunal.post(f"{A}/changes", {"key": "regional.date_format", "value": "DD/MM/YYYY"}, format="json"), "validation_error", 400)

    # Low risk: applied at once, versioned and explained.
    c = ok(kunal.post(f"{A}/changes", {"key": "regional.date_format", "value": "DD/MM/YYYY", "reason": "Finance prefers numeric dates"},
                      format="json"), 201)
    assert c["status"] == "applied"
    assert core.effective(os_seed, "regional.date_format") == "DD/MM/YYYY"
    detail = ok(kunal.get(f"{A}/settings/regional.date_format"))
    assert detail["source"] == "organization" and detail["history"][0]["new"] == "DD/MM/YYYY"

    # A person's own preference overrides the organization for them only, and the explanation says so.
    ok(divya.put(f"{A}/me", {"preferences": {"regional.date_format": "YYYY-MM-DD"}}, format="json"))
    assert pref(divya, "regional.date_format") == "YYYY-MM-DD"
    ex = ok(kunal.get(f"{A}/settings/regional.date_format?user={user(DIVYA).pk}"))["explain"]
    assert ex["source"] == "user" and ex["value"] == "YYYY-MM-DD"
    assert core.effective(os_seed, "regional.date_format", user=user(KUNAL)) == "DD/MM/YYYY"
    err(divya.put(f"{A}/me", {"preferences": {"currency.base": "USD"}}, format="json"), "validation_error", 400)

    # High risk: needs approval, never by the requester; applied when approved.
    c = ok(kunal.post(f"{A}/changes", {"key": "fiscal.year_start_month", "value": "1", "reason": "Group reporting moves to calendar year"},
                      format="json"), 201)
    assert c["status"] == "review" and core.effective(os_seed, "fiscal.year_start_month") == "4"
    assert approve(kunal, c["id"]).status_code in (400, 403, 409)
    ok(approve(shalini, c["id"]))
    ch = ConfigChange.objects.get(pk=c["id"])
    assert ch.status == "applied" and core.effective(os_seed, "fiscal.year_start_month") == "1"
    ok(kunal.post(f"{A}/changes/{ch.pk}/verify", {"note": "Periods checked"}, format="json"))
    assert ConfigChange.objects.get(pk=ch.pk).status == "completed"

    # Rollback is a new change through the same controls; the original is marked rolled back once applied.
    rb = ok(kunal.post(f"{A}/changes/{ch.pk}/rollback", {"reason": "Group decision reversed"}, format="json"))
    assert rb["status"] == "review"
    ok(approve(shalini, rb["id"]))
    assert ConfigChange.objects.get(pk=ch.pk).status == "rolled_back"
    assert core.effective(os_seed, "fiscal.year_start_month") == "4"
    assert not SettingValue.objects.filter(organization=os_seed, key="fiscal.year_start_month").exists()
    err(kunal.post(f"{A}/changes/{ch.pk}/rollback", {"reason": "again"}, format="json"), "invalid_transition", 409)

    # Numbering: prefix and padding change through approval; the sequence never moves.
    from apps.finance import ledger
    from apps.finance.models import NumberSeries

    first = ledger.next_number(os_seed, "comms_meeting")
    before = NumberSeries.objects.get(organization=os_seed, key="comms_meeting").next_value
    err(kunal.post(f"{A}/changes", {"target": "numbering", "key": "comms_meeting", "value": {"prefix": "mtg x", "padding": 5}, "reason": "x"},
                   format="json"), "validation_error", 400)
    n = ok(kunal.post(f"{A}/changes", {"target": "numbering", "key": "comms_meeting", "value": {"prefix": "MEET-", "padding": 5},
                                       "reason": "Shorter meeting numbers"}, format="json"), 201)
    assert n["status"] == "review"
    ok(approve(shalini, n["id"]))
    ns = NumberSeries.objects.get(organization=os_seed, key="comms_meeting")
    assert ns.prefix == "MEET-" and ns.padding == 5 and ns.next_value == before
    assert ledger.next_number(os_seed, "comms_meeting") == f"MEET-{before:05d}" and first.startswith("MTG-")

    # Change history and search.
    assert any(e["type"] == "configchange" for e in ok(kunal.get(f"{A}/history"))["results"])
    assert any(r["type"] == "setting" for r in ok(kunal.get(f"{A}/search?q=fiscal"))["results"])


def test_flags_modules_and_maintenance(os_seed):
    kunal, shalini, vikram, divya, dev = signed_in(KUNAL), signed_in(SHALINI), signed_in(VIKRAM), signed_in(DIVYA), signed_in(DEV)

    # Flags: switching off is immediate (kill switch); switching a high-risk flag on needs approval.
    ai = FeatureFlag.objects.get(organization=os_seed, key="ai-meeting-summaries")
    assert "ai-meeting-summaries" in ok(divya.get(f"{A}/me"))["flags"]
    off = ok(kunal.post(f"{A}/flags/{ai.pk}/toggle", {"enabled": False, "reason": "Summaries misattributing speakers"}, format="json"), 201)
    assert off["status"] == "applied" and "ai-meeting-summaries" not in ok(divya.get(f"{A}/me"))["flags"]
    pay = FeatureFlag.objects.get(organization=os_seed, key="payments-new-provider")
    on = ok(kunal.post(f"{A}/flags/{pay.pk}/toggle", {"enabled": True, "reason": "Go live"}, format="json"), 201)
    assert on["status"] == "review" and not FeatureFlag.objects.get(pk=pay.pk).enabled
    # Percentage rollout is stable per person.
    f = FeatureFlag.objects.get(organization=os_seed, key="new-home-dashboard")
    assert core._flag_for(os_seed, f, user(DIVYA), []) == core._flag_for(os_seed, f, user(DIVYA), [])
    err(divya.post(f"{A}/r/flags", {"key": "x-flag", "name": "X"}, format="json"), "permission_denied", 403)
    err(kunal.post(f"{A}/r/flags", {"key": "Bad Key", "name": "X"}, format="json"), "validation_error", 400)
    err(kunal.post(f"{A}/r/flags", {"key": "new-home-dashboard", "name": "Duplicate"}, format="json"), "validation_error", 400)

    # Modules: core modules can't be disabled; disabling needs approval and then removes the module from everyone's API.
    ok(dev.get("/api/v1/os/marketing/home"))
    err(kunal.post(f"{A}/changes", {"target": "module", "key": "marketing", "value": False, "reason": "x"}, format="json"), "permission_denied", 403)
    err(vikram.post(f"{A}/changes", {"target": "module", "key": "access", "value": False, "reason": "x"}, format="json"), "validation_error", 400)
    m = ok(vikram.post(f"{A}/changes", {"target": "module", "key": "marketing", "value": False, "reason": "Marketing pauses for the quarter"},
                       format="json"), 201)
    assert m["status"] == "review" and any("access" in i.lower() for i in m["detail"]["impact"])
    assert approve(vikram, m["id"]).status_code in (400, 403, 409)
    ok(approve(shalini, m["id"]))
    assert ModuleSetting.objects.get(organization=os_seed, module="marketing").enabled is False
    err(signed_in(DEV).get("/api/v1/os/marketing/home"), "permission_denied", 403)
    mods = {x["key"]: x for x in ok(kunal.get(f"{A}/modules"))["results"]}
    assert mods["marketing"]["enabled"] is False and mods["access"]["core"] is True
    back = ok(vikram.post(f"{A}/changes/{m['id']}/rollback", {"reason": "Back on"}, format="json"))
    ok(approve(shalini, back["id"]))
    ok(signed_in(DEV).get("/api/v1/os/marketing/home"))

    # Read-only maintenance: changes pause for everyone except maintenance administrators; reads keep working.
    now = timezone.now()
    w = ok(kunal.post(f"{A}/r/maintenance", {"title": "Index rebuild", "kind": "emergency", "starts_at": now.isoformat(),
                                             "ends_at": (now + timezone.timedelta(hours=1)).isoformat(), "message": "Read-only for an hour",
                                             "reason": "Index corruption", "read_only": True}, format="json"), 201)
    err(kunal.post(f"{A}/r/maintenance", {"title": "Bad", "starts_at": now.isoformat(), "ends_at": now.isoformat(), "message": "m", "reason": "r"},
                   format="json"), "validation_error", 400)
    ok(kunal.post(f"{A}/r/maintenance/{w['id']}/to/active", {}, format="json"))
    me = ok(divya.get(f"{A}/me"))
    assert me["readOnly"] is True and me["notices"][0]["active"] is True
    err(divya.put(f"{A}/me", {"preferences": {"regional.time_format": "12h"}}, format="json"), "maintenance", 503)
    ok(kunal.put(f"{A}/me", {"preferences": {"regional.time_format": "12h"}}, format="json"))
    ok(kunal.post(f"{A}/r/maintenance/{w['id']}/to/completed", {}, format="json"))
    ok(divya.put(f"{A}/me", {"preferences": {"regional.time_format": "12h"}}, format="json"))


def test_customization_credentials_configuration_and_platform(os_seed):
    kunal, shalini, divya, vikram = signed_in(KUNAL), signed_in(SHALINI), signed_in(DIVYA), signed_in(VIKRAM)

    # Credentials hold references, never secrets.
    err(shalini.post(f"{A}/r/credentials", {"name": "Maps key", "secret_ref": "env:X_KEY"}, format="json"), "permission_denied", 403)
    platform = vikram  # System Administrator: holds credential management
    err(platform.post(f"{A}/r/credentials", {"name": "Maps key", "secret_ref": "AIzaSyD-very-secret-value"}, format="json"), "validation_error", 400)
    cred = ok(platform.post(f"{A}/r/credentials", {"name": "Maps key", "secret_ref": "env:CLICK_MAPS_KEY", "fingerprint": "…7Q2",
                                                   "expires_on": str(timezone.localdate() + timezone.timedelta(days=5))}, format="json"), 201)
    assert any("Maps key" in a["text"] for a in ok(platform.get(f"{A}/home"))["attention"]) or ok(platform.get(f"{A}/home"))["credentials"]["attention"] >= 1
    assert cred["id"]

    # Custom fields: approved before use, never by the requester; values are validated and permission-checked.
    pl = Picklist.objects.get(organization=os_seed, key="gst-registration-type")
    f = ok(kunal.post(f"{A}/r/custom-fields", {"entity": "procurement.supplier", "key": "msme_status", "label": "MSME status", "type": "select",
                                                "picklist_id": str(pl.pk)}, format="json"), 201)
    err(kunal.post(f"{A}/r/custom-fields/{f['id']}/to/active", {}, format="json"), "invalid_transition", 409)
    ok(kunal.post(f"{A}/r/custom-fields/{f['id']}/to/review", {}, format="json"))
    field = CustomField.objects.get(pk=f["id"])
    assert kunal.post(f"/api/v1/os/approvals/{field.approval_id}/approve", {"comment": "mine"}, format="json").status_code in (400, 403, 409)
    ok(shalini.post(f"/api/v1/os/approvals/{field.approval_id}/approve", {"comment": "ok"}, format="json"))
    assert CustomField.objects.get(pk=f["id"]).status == "active"
    from apps.access.models import Role, RoleAssignment
    from apps.procurement.models import Supplier

    sup = Supplier.objects.filter(organization=os_seed).first()
    err(divya.put(f"{A}/custom-values", {"entity": "procurement.supplier", "record": str(sup.pk), "values": {"msme_status": "regular"}}, format="json"),
        "permission_denied", 403)
    role = Role.objects.filter(organization=os_seed, grants__permission__code="procurement.supplier.edit", grants__scope="organization").first()
    RoleAssignment.objects.get_or_create(user=user(DIVYA), role=role, is_active=True)
    divya = signed_in(DIVYA)
    err(divya.put(f"{A}/custom-values", {"entity": "procurement.supplier", "record": str(sup.pk), "values": {"msme_status": "nonsense"}},
                  format="json"), "validation_error", 400)
    vals = ok(divya.put(f"{A}/custom-values", {"entity": "procurement.supplier", "record": str(sup.pk), "values": {"msme_status": "sez"}}, format="json"))
    assert next(x for x in vals["fields"] if x["key"] == "msme_status")["value"] == "sez"
    # Picklist values in use are deactivated, never deleted.
    used = pl.values.get(value="sez")
    err(kunal.delete(f"{A}/picklist-values/{used.pk}"), "in_use", 409)
    ok(kunal.patch(f"{A}/picklist-values/{used.pk}", {"active": False}, format="json"))

    # Export never includes secret references; drift is measured against the baseline; imports always need approval.
    exp = ok(kunal.post(f"{A}/configuration/export", {"name": "Before go-live"}, format="json"), 201)
    text = json.dumps(exp["data"])
    assert "env:" not in text and "vault:" not in text and "secret_ref" not in text
    assert ok(kunal.get(f"{A}/configuration/drift"))["differences"]
    bad = ok(kunal.post(f"{A}/configuration/import/validate", {"data": {**exp["data"], "settings": [{"key": "nope", "scope": "organization", "value": 1}]}},
                        format="json"))
    assert bad["valid"] is False and bad["errors"]
    data = {**exp["data"], "settings": [{"key": "regional.week_start", "scope": "organization", "scopeId": "", "value": "sunday"}]}
    assert ok(kunal.post(f"{A}/configuration/import/validate", {"data": data}, format="json"))["changes"]
    err(shalini.post(f"{A}/configuration/import/submit", {"data": data, "reason": "x"}, format="json"), "permission_denied", 403)
    imp = ok(vikram.post(f"{A}/configuration/import/submit", {"data": data, "reason": "Align with staging"}, format="json"), 201)
    assert imp["status"] == "review"
    ok(approve(shalini, imp["id"]))
    assert core.effective(os_seed, "regional.week_start") == "sunday"

    # Platform: health, jobs (never the bootstrap command), diagnostics without secrets.
    h = ok(kunal.get(f"{A}/health"))
    assert {c["key"] for c in h["checks"]} >= {"database", "cache", "jobs"}
    jobs = ok(kunal.get(f"{A}/jobs"))
    assert "os_admin_jobs" in [j["job"] for j in jobs["jobs"]] and "os_bootstrap" not in [j["job"] for j in jobs["jobs"]]
    run = ok(kunal.post(f"{A}/jobs/os_admin_jobs/run", {}, format="json"))
    assert run["status"] == "succeeded"
    err(kunal.post(f"{A}/jobs/os_bootstrap/run", {}, format="json"), "not_found", 404)
    from django.conf import settings

    diag = kunal.get(f"{A}/diagnostics")
    assert diag.status_code == 200 and settings.SECRET_KEY not in diag.content.decode()
    err(divya.get(f"{A}/health"), "permission_denied", 403)
    assert pref(divya, "regional.week_start") == "sunday"
