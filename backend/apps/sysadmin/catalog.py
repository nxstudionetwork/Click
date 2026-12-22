"""
The settings catalog: every platform setting Administration manages, with its type, allowed scopes, default, risk,
validation, what it affects and — where another record is the source of truth — where the value is applied.

Settings owned by a business module stay in that module (Communications, Documents & Knowledge, AI & Automation …);
Administration lists them in the module settings directory instead of copying them. Security baselines that protect
sign-in (session length, lockout, MFA enforcement, password rules) are set on the server so a compromised administrator
account can't weaken them from the browser; they are shown read-only with their source.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from django.conf import settings as dj

SCOPE_ORDER = ("user", "department", "location", "region", "organization")  # most specific first
TIMEZONES = [("Asia/Kolkata", "India (IST)"), ("Asia/Dubai", "Gulf (GST)"), ("Asia/Singapore", "Singapore"), ("Europe/London", "London"),
             ("UTC", "UTC")]
CURRENCIES = [("INR", "Indian rupee"), ("USD", "US dollar"), ("AED", "UAE dirham"), ("EUR", "Euro"), ("GBP", "Pound sterling"), ("SGD", "Singapore dollar")]
LANGUAGES = [("en", "English"), ("hi", "हिन्दी Hindi"), ("te", "తెలుగు Telugu"), ("ta", "தமிழ் Tamil"), ("kn", "ಕನ್ನಡ Kannada")]
MONTHS = [(str(i), n) for i, n in enumerate(("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
                                              "November", "December"), start=1)]


@dataclass
class Setting:
    key: str
    label: str
    group: str
    type: str = "text"  # text select int bool list
    default: Any = None
    scopes: tuple = ("organization",)
    risk: str = "low"
    options: list = field(default_factory=list)
    min: int | None = None
    max: int | None = None
    help: str = ""
    affects: tuple = ()
    apply: Callable | None = None  # (organization, value) -> None, for organization-scope values whose source of truth is another record
    current: Callable | None = None  # (organization) -> value, read from that record
    guard: Callable | None = None  # (organization, value) -> error text or None
    server: Callable | None = None  # read-only: value comes from server configuration

    @property
    def editable(self) -> bool:
        return self.server is None


def _org_attr(attr):
    def apply(org, value):
        setattr(org, attr, value)
        org.save(update_fields=[attr, "updated_at"])

    return apply, (lambda org: getattr(org, attr))


def _currency_guard(org, value):
    if value == org.base_currency:
        return None
    try:
        from apps.finance.models import Journal

        if Journal.objects.filter(organization=org).exists():
            return "The base currency can't change once accounting has started. Open a new legal entity instead."
    except ImportError:  # pragma: no cover
        pass
    return None


_name = _org_attr("name")
_legal = _org_attr("legal_name")
_tz = _org_attr("timezone")
_cur = _org_attr("base_currency")

GROUPS = [("organization", "Organization"), ("regional", "Regional & localization"), ("currency", "Currency"), ("fiscal", "Fiscal"),
          ("security", "Security baselines"), ("platform", "Platform & change control"), ("branding", "Branding & appearance")]

SETTINGS: list[Setting] = [
    Setting("org.display_name", "Organization name", "organization", risk="medium", apply=_name[0], current=_name[1],
            help="Shown across Business OS, documents and communications.", affects=("Business OS header", "documents", "communications")),
    Setting("org.legal_name", "Legal name", "organization", risk="medium", apply=_legal[0], current=_legal[1],
            help="Used on official documents and correspondence.", affects=("documents", "correspondence", "finance")),
    Setting("org.support_email", "Support contact email", "organization", default="", help="Shown on maintenance notices and system messages."),
    Setting("regional.timezone", "Time zone", "regional", "select", default="Asia/Kolkata", scopes=("organization", "region", "location"),
            risk="medium", options=TIMEZONES, apply=_tz[0], current=_tz[1],
            help="Default for schedules, deadlines and reports. People can still choose their own in Settings → Preferences.",
            affects=("scheduling", "jobs", "reports", "SLAs")),
    Setting("regional.language", "Language", "regional", "select", default="en", scopes=("organization", "region", "location"), options=LANGUAGES,
            help="Default language for people who haven't chosen one in Settings → Preferences.", affects=("communications templates",)),
    Setting("regional.date_format", "Date format", "regional", "select", default="DD MMM YYYY", scopes=("organization", "region", "department", "user"),
            options=[("DD MMM YYYY", "16 Dec 2026"), ("DD/MM/YYYY", "16/12/2026"), ("YYYY-MM-DD", "2026-12-16"), ("MM/DD/YYYY", "12/16/2026")]),
    Setting("regional.time_format", "Time format", "regional", "select", default="24h", scopes=("organization", "user"),
            options=[("24h", "24-hour (17:30)"), ("12h", "12-hour (5:30 pm)")]),
    Setting("regional.week_start", "First day of the week", "regional", "select", default="monday", scopes=("organization", "region", "user"),
            options=[("monday", "Monday"), ("sunday", "Sunday"), ("saturday", "Saturday")], affects=("calendar", "timesheets")),
    Setting("regional.number_format", "Number format", "regional", "select", default="en-IN", scopes=("organization", "user"),
            options=[("en-IN", "1,00,000.00 (Indian)"), ("en-US", "100,000.00 (International)")]),
    Setting("currency.base", "Base currency", "currency", "select", default="INR", risk="high", options=CURRENCIES, apply=_cur[0], current=_cur[1],
            guard=_currency_guard, help="Accounting currency. Can't change once accounting has started.",
            affects=("finance", "procurement", "sales", "analytics")),
    Setting("currency.allowed", "Transaction currencies", "currency", "list", default=["INR"], risk="medium",
            help="Currencies people may use on documents (codes such as INR, USD).", affects=("finance", "procurement", "sales")),
    Setting("currency.decimals", "Amount decimals", "currency", "int", default=2, min=0, max=3, risk="high", affects=("finance", "reports")),
    Setting("fiscal.year_start_month", "Fiscal year starts in", "fiscal", "select", default="4", risk="high", options=MONTHS,
            help="April in India.", affects=("finance periods", "budgets", "analytics")),
    Setting("fiscal.backdate_days", "Back-dating allowed (days)", "fiscal", "int", default=5, min=0, max=90, risk="high",
            help="How far back documents may be dated in an open period.", affects=("finance", "procurement", "inventory")),
    Setting("platform.direct_change_max_risk", "Changes allowed without approval", "platform", "select", default="low", risk="high",
            options=[("low", "Low-risk changes only"), ("none", "None — every change needs approval")],
            help="In production, medium and high-risk changes always need approval.", affects=("change management",)),
    Setting("platform.flag_max_days", "Temporary feature flags expire after (days)", "platform", "int", default=90, min=7, max=365),
    Setting("platform.maintenance_notice_hours", "Announce planned maintenance (hours ahead)", "platform", "int", default=24, min=1, max=168),
    Setting("branding.product_name", "Product name", "branding", default="Click Business OS", help="Click's logo and colours are fixed brand assets."),
    Setting("branding.default_theme", "Default appearance", "branding", "select", default="system",
            options=[("system", "Match the device"), ("light", "Light"), ("dark", "Dark")], help="People can still choose their own appearance."),
    # Read-only security baselines (server configuration)
    Setting("security.session_idle_minutes", "Idle sign-out (minutes)", "security", "int", server=lambda: dj.CLICK_OS_IDLE_MINUTES,
            affects=("sign-in",)),
    Setting("security.session_max_hours", "Maximum session (hours)", "security", "int", server=lambda: dj.CLICK_OS_SESSION_MAX_HOURS),
    Setting("security.max_failed_logins", "Lockout after failed attempts", "security", "int", server=lambda: dj.CLICK_OS_MAX_FAILED_LOGINS),
    Setting("security.lockout_minutes", "Lockout duration (minutes)", "security", "int", server=lambda: dj.CLICK_OS_LOCKOUT_MINUTES),
    Setting("security.sensitive_requires_mfa", "Two-step verification for sensitive access", "security", "bool",
            server=lambda: dj.CLICK_OS_SENSITIVE_REQUIRES_MFA),
    Setting("security.password_min_length", "Minimum password length", "security", "int", server=lambda: next(
        (v.get("OPTIONS", {}).get("min_length", 8) for v in dj.AUTH_PASSWORD_VALIDATORS if v["NAME"].endswith("MinimumLengthValidator")), None)),
]
BY_KEY = {s.key: s for s in SETTINGS}

# Business-module settings live in their modules: Administration links to them instead of duplicating them.
MODULE_SETTINGS = [
    ("documents", "Documents & Knowledge", "/documents/settings", "Document types, external links, expiry thresholds, watermarking"),
    ("communications", "Communications", "/communications/settings", "Channels and providers, rate limits, edit window, retention, quiet hours"),
    ("ai", "AI & Automation", "/ai", "AI switch, budget, rate limits, models, emergency stop"),
    ("workflows", "Approval policies", "/settings/workflows", "Approval levels, limits, escalation and segregation of duties"),
    ("access", "Identity & Access", "/access", "Roles, MFA requirements per role, access reviews, emergency access"),
    ("organization", "Organization structure", "/settings/organization", "Business units, regions, branches, departments, teams"),
    ("audit", "Audit log", "/settings/audit", "Who did what, when"),
    ("analytics", "Analytics & BI", "/analytics", "KPI definitions, data quality, certification"),
    ("risk", "Risk, Compliance & Security", "/risk", "Policies, controls, incidents, retention policies"),
]

# Modules that need another module (disabling the second one affects the first).
DEPENDS = {"procurement": ("finance",), "inventory": ("procurement",), "supply_chain": ("inventory",), "sales": ("finance", "crm"),
           "marketing": ("crm",), "projects": ("people",), "assurance": ("risk",), "risk": ("documents",), "locations": ("organization",)}
# Never disabled: switching them off would lock administrators out or break governance.
CORE_MODULES = {"home", "my_work", "approvals", "tasks", "notifications", "calendar", "organization", "identity", "access", "workflows",
                "integrations", "system", "audit"}


def validate(s: Setting, value):
    """Return (clean value, error)."""
    if not s.editable:
        return None, "This setting is set on the server and can't be changed here."
    if s.type == "int":
        try:
            v = int(value)
        except (TypeError, ValueError):
            return None, "Enter a whole number."
        if s.min is not None and v < s.min or s.max is not None and v > s.max:
            return None, f"Enter a number from {s.min} to {s.max}."
        return v, None
    if s.type == "bool":
        if isinstance(value, bool):
            return value, None
        return None, "Choose yes or no."
    if s.type == "select":
        v = str(value)
        if v not in {o for o, _ in s.options}:
            return None, "Choose one of the listed options."
        return v, None
    if s.type == "list":
        items = value if isinstance(value, list) else [x.strip() for x in str(value or "").split(",")]
        items = [str(x).strip().upper() for x in items if str(x).strip()]
        if not items:
            return None, "Add at least one value."
        if s.key == "currency.allowed":
            known = {c for c, _ in CURRENCIES}
            bad = [x for x in items if x not in known]
            if bad:
                return None, f"Unknown currency: {', '.join(bad)}."
        return sorted(set(items)), None
    v = str(value if value is not None else "").strip()
    if len(v) > 200:
        return None, "Keep it under 200 characters."
    if s.key == "org.support_email" and v and ("@" not in v or " " in v):
        return None, "Enter a valid email address."
    if s.key in ("org.display_name", "branding.product_name") and not v:
        return None, "This can't be empty."
    return v, None
