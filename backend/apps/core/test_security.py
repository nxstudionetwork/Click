"""Request protections: a client can't choose its own IP (rate limits, OTP limits, audit) and personal API responses
are never cached and carry hardening headers."""

import pytest
from django.test import RequestFactory, override_settings
from rest_framework.request import Request
from rest_framework.throttling import ScopedRateThrottle

from apps.core.security import client_ip

pytestmark = pytest.mark.django_db
rf = RequestFactory()


def test_forwarded_for_is_ignored_unless_behind_trusted_proxies():
    req = rf.get("/", HTTP_X_FORWARDED_FOR="1.2.3.4", REMOTE_ADDR="203.0.113.9")
    assert client_ip(req) == "203.0.113.9"  # default: no proxies trusted, a spoofed header changes nothing
    with override_settings(CLICK_TRUSTED_PROXIES=1):
        spoofed = rf.get("/", HTTP_X_FORWARDED_FOR="6.6.6.6, 198.51.100.7", REMOTE_ADDR="10.0.0.2")
        assert client_ip(spoofed) == "198.51.100.7"  # the hop our load balancer added, not the client's own claim
        assert client_ip(rf.get("/", REMOTE_ADDR="10.0.0.2")) == "10.0.0.2"


def test_rate_limits_key_on_the_real_address_not_a_spoofed_header():
    t = ScopedRateThrottle()
    a = Request(rf.post("/api/v1/auth/login", HTTP_X_FORWARDED_FOR="10.0.0.1", REMOTE_ADDR="203.0.113.9"))
    b = Request(rf.post("/api/v1/auth/login", HTTP_X_FORWARDED_FOR="10.0.0.2", REMOTE_ADDR="203.0.113.9"))
    assert t.get_ident(a) == t.get_ident(b) == "203.0.113.9"


def test_personal_api_responses_are_not_cached_and_are_hardened(api):
    r = api.get("/api/v1/me")
    assert r["Cache-Control"] == "no-store, private"
    assert "default-src 'none'" in r["Content-Security-Policy"] and "camera=()" in r["Permissions-Policy"]
    assert r["X-Frame-Options"] == "DENY" and r["X-Content-Type-Options"] == "nosniff"
    public = api.get("/api/v1/experiences/home")
    assert "no-store" not in public.get("Cache-Control", "")


def test_deploy_check_flags_default_proxy_and_admin_settings(settings):
    from apps.core.security import check_production_hardening

    settings.CLICK_TRUSTED_PROXIES, settings.CLICK_ADMIN_PATH = 0, "admin/"
    assert {w.id for w in check_production_hardening()} == {"click.W001", "click.W002"}
    settings.CLICK_TRUSTED_PROXIES, settings.CLICK_ADMIN_PATH = 1, "ops-7f3a/"
    assert check_production_hardening() == []
