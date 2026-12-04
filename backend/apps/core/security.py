"""
Request-level protections shared by every Click app.

client_ip           the caller's real IP. `X-Forwarded-For` is only believed for the number of proxies Click actually
                    runs behind (CLICK_TRUSTED_PROXIES, also DRF's NUM_PROXIES), so a client can't pick its own address
                    to dodge rate limits, OTP limits or audit records.
SecurityHeaders     headers Django doesn't add: no caching of anything personal (tokens, profiles, bookings), a
                    Permissions-Policy that switches off browser features the API never needs, and a locked-down CSP
                    for API responses (they're JSON; nothing should ever run in them).
"""

from __future__ import annotations

from django.conf import settings
from django.core import checks

_NO_STORE_PREFIXES = ("/api/v1/auth/", "/api/v1/me", "/api/v1/partner/", "/api/v1/os/", "/api/v1/customer/")


def client_ip(request) -> str | None:
    if request is None:
        return None
    remote = request.META.get("REMOTE_ADDR") or None
    proxies = getattr(settings, "CLICK_TRUSTED_PROXIES", 0)
    if proxies <= 0:
        return remote
    hops = [h.strip() for h in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",") if h.strip()]
    # Each trusted proxy appends the address it received the request from; the client is `proxies` hops from the end.
    return hops[-proxies] if len(hops) >= proxies else remote


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        path = request.path
        if path.startswith("/api/"):
            response.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()")
            response.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            response.setdefault("Cross-Origin-Resource-Policy", "same-site")
            personal = path.startswith(_NO_STORE_PREFIXES) or "HTTP_AUTHORIZATION" in request.META or response.has_header("Set-Cookie")
            if personal and not response.has_header("Cache-Control"):
                response["Cache-Control"] = "no-store, private"
                response["Pragma"] = "no-cache"
        return response


@checks.register(checks.Tags.security, deploy=True)
def check_production_hardening(app_configs=None, **kwargs):
    """`manage.py check --deploy` reminds whoever deploys Click of the two settings only they can set."""
    found = []
    if getattr(settings, "CLICK_TRUSTED_PROXIES", 0) <= 0:
        found.append(checks.Warning(
            "CLICK_TRUSTED_PROXIES is 0: behind a load balancer every customer shares one address for sign-in limits.",
            hint="Set CLICK_TRUSTED_PROXIES to the number of proxies in front of the API (usually 1).", id="click.W001"))
    if getattr(settings, "CLICK_ADMIN_PATH", "admin/") == "admin/":
        found.append(checks.Warning("The Django admin is at the guessable /admin/ address.",
                                    hint="Set DJANGO_ADMIN_PATH to a private path.", id="click.W002"))
    return found
