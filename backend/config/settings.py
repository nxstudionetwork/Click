"""
Click platform settings.

One settings module, configured entirely through environment variables
(12-factor). Production refuses to start without a real secret key and
explicit allowed hosts.
"""

from datetime import timedelta
from decimal import Decimal
from pathlib import Path
import os
import sys

import dj_database_url

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader for local development. Real env vars always win."""
    if not path.exists():
        return
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(BASE_DIR / ".env")


def env_bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    return [v.strip() for v in os.environ.get(name, default).split(",") if v.strip()]


DEBUG = env_bool("DJANGO_DEBUG", False)
TESTING = env_bool("CLICK_TESTING", False) or "pytest" in sys.modules

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if DEBUG or TESTING:
        SECRET_KEY = "insecure-dev-only-key-never-use-in-production-0000"
    else:
        raise RuntimeError("DJANGO_SECRET_KEY must be set when DJANGO_DEBUG is false.")

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1" if DEBUG else "")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    # Third party
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",
    # Click domains
    "apps.core",
    "apps.users",
    "apps.customers",
    "apps.stores",
    "apps.catalog",
    "apps.carts",
    "apps.orders",
    "apps.payments",
    "apps.wishlists",
    "apps.notifications",
    "apps.rewards",
    "apps.support",
    "apps.ai",
    "apps.wallet",
    "apps.bookings",
    "apps.identity",
    "apps.activity",
    "apps.partners",
    "apps.buzz",
    "apps.rides",
    "apps.shop",
    "apps.groceries",
    "apps.parcels",
    "apps.professionals",
    "apps.eventhub",
    "apps.hotels",
    "apps.travel",
    "apps.experiences",
    "apps.offers",
    "apps.search",
    "apps.reviews",
    "apps.invoices",
    "apps.giftcards",
    "apps.discover",
    "apps.pharma",
    "apps.referrals",
    "apps.analytics",
    "apps.geo",
    "apps.streaming",
    # Business OS foundation
    "apps.organization",
    "apps.people",
    "apps.access",
    "apps.audit",
    "apps.workflows",
    "apps.workspace",
    "apps.documents",
    "apps.finance",
    "apps.procurement",
    "apps.inventory",
    "apps.supplychain",
    "apps.relationships",
    "apps.sales",
    "apps.crm",
    "apps.locations",
    "apps.operations",
    "apps.projects",
    "apps.legal",
    "apps.grc",
    "apps.assurance",
    "apps.bi",
    "apps.automation",
    "apps.knowledge",
    "apps.comms",
    "apps.sysadmin",
    "apps.integrations",
    "apps.marketing",
    "apps.website",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.core.security.SecurityHeadersMiddleware",
    "apps.partners.team.ResetMemberMiddleware",
]

# How many reverse proxies / load balancers sit in front of Django. X-Forwarded-For is trusted for exactly this many
# hops (rate limits, OTP limits, audit IPs); 0 = use the connecting address. Set it to match the deployment (e.g. 1
# behind a single load balancer) — too high lets clients choose their own IP, too low makes everyone share the proxy's.
CLICK_TRUSTED_PROXIES = int(os.environ.get("CLICK_TRUSTED_PROXIES", "0"))
# Django admin URL. Production should use an unguessable path so the login form isn't a target for scanners.
CLICK_ADMIN_PATH = os.environ.get("DJANGO_ADMIN_PATH", "admin/").strip("/") + "/"

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

# PostgreSQL is the primary database. Connections are pooled per-process.
DATABASES = {
    "default": dj_database_url.config(
        env="DATABASE_URL",
        default="postgres://click:click@localhost:5432/click",
        conn_max_age=60,
        conn_health_checks=True,
    )
}
# Separate test databases for parallel test runs (CI jobs, several developers on one machine): they would otherwise
# share `test_<name>` and block each other.
if os.environ.get("CLICK_TEST_DB_NAME"):
    DATABASES["default"]["TEST"] = {"NAME": os.environ["CLICK_TEST_DB_NAME"]}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_USER_MODEL = "users.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
if TESTING:
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
# User uploads (profile photos). Local disk in development; object storage in production.
MEDIA_URL = "/media/"
MEDIA_ROOT = Path(os.environ.get("MEDIA_ROOT", BASE_DIR / "media"))
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024

# --- API ---------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["apps.core.api.renderers.CamelCaseJSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["apps.core.api.parsers.CamelCaseJSONParser"],
    "DEFAULT_PAGINATION_CLASS": "apps.core.api.pagination.DefaultPagination",
    "EXCEPTION_HANDLER": "apps.core.api.exceptions.click_exception_handler",
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": os.environ.get("THROTTLE_ANON", "120/min"),
        "user": os.environ.get("THROTTLE_USER", "600/min"),
        "auth": os.environ.get("THROTTLE_AUTH", "10/min"),  # login / register (credential guessing)
        "auth_session": os.environ.get("THROTTLE_AUTH_SESSION", "120/min"),  # refresh / logout run on every page load
        "partner_onboarding": os.environ.get("THROTTLE_PARTNER_ONBOARDING", "60/min"),
        "order_placement": os.environ.get("THROTTLE_ORDERS", "20/min"),
        "ai": os.environ.get("THROTTLE_AI", "20/min"),
        "quote": os.environ.get("THROTTLE_QUOTE", "60/min"),  # ride fare quotes
        "search": os.environ.get("THROTTLE_SEARCH", "120/min"),
        "reviews": os.environ.get("THROTTLE_REVIEWS", "20/min"),  # writing / reporting reviews  # Shopping search
        "uploads": os.environ.get("THROTTLE_UPLOADS", "30/min"),  # customer / partner photo uploads
        "buzz": os.environ.get("THROTTLE_BUZZ", "120/min"),  # Buzz likes, saves, views, reports
        "geo": os.environ.get("THROTTLE_GEO", "90/min"),  # place search, current-location address, route preview
        "os_auth": os.environ.get("THROTTLE_OS_AUTH", "20/min"),  # Business OS sign-in steps
        "site_enquiry": os.environ.get("THROTTLE_SITE_ENQUIRY", "5/min"),  # website contact form
    },
    "TEST_REQUEST_DEFAULT_FORMAT": "json",
    # Throttles key on the client IP; never on a client-supplied X-Forwarded-For (see CLICK_TRUSTED_PROXIES).
    "NUM_PROXIES": CLICK_TRUSTED_PROXIES,
}
if TESTING:
    REST_FRAMEWORK["DEFAULT_THROTTLE_CLASSES"] = []

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=int(os.environ.get("JWT_ACCESS_MINUTES", "10"))),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=int(os.environ.get("JWT_REFRESH_DAYS", "14"))),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "SIGNING_KEY": os.environ.get("JWT_SIGNING_KEY", SECRET_KEY),
    "USER_ID_FIELD": "id",
}

# Refresh tokens live only in an httpOnly cookie scoped to the auth endpoints;
# access tokens are short-lived and kept in memory by the frontend.
AUTH_REFRESH_COOKIE = {
    "name": "click_refresh",
    "path": "/api/v1/auth/",
    "secure": not DEBUG,
    "samesite": os.environ.get("AUTH_COOKIE_SAMESITE", "Lax"),
    "domain": os.environ.get("AUTH_COOKIE_DOMAIN") or None,
}

CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS", "http://localhost:5173,http://localhost:5174,http://localhost:5177,http://localhost:5178" if DEBUG else "")
CORS_ALLOW_CREDENTIALS = True
from corsheaders.defaults import default_headers  # noqa: E402

CORS_ALLOW_HEADERS = (*default_headers, "x-click-client", "idempotency-key")
CSRF_TRUSTED_ORIGINS = CORS_ALLOWED_ORIGINS

# --- Security hardening (production) ---------------------------------
if not DEBUG and not TESTING:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
    SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_HSTS_SECONDS", "31536000"))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

# --- Click business configuration ------------------------------------
CLICK_DEV_PORT = os.environ.get("CLICK_DEV_PORT", "4000")
# DEVELOPMENT-ONLY one-click login as the seeded test customer. Hard-wired off unless DEBUG is on,
# so it cannot be enabled in production even if the env var is set.
CLICK_DEV_LOGIN_ENABLED = DEBUG and env_bool("CLICK_DEV_LOGIN", True)
CLICK_DEV_TEST_CUSTOMER_EMAIL = "test.customer@click.local"

# --- Customer identity ------------------------------------------------
# Phone sign-in: Click's own OTP (apps/identity/otp.py) proves the phone; Click then issues its own session.
# Another identity provider can be added as a verifier here without changing the app's screens.
CLICK_IDENTITY_PROVIDERS = {
    "phone_otp": "apps.identity.otp.PhoneOtpVerifier",
}
# Who delivers the code: "" = none (sign-in unavailable until the SMS provider is configured), "console" = development
# only (code printed in the API log), or a dotted path to your SMS sender class (see apps/identity/sms.py).
CLICK_SMS_PROVIDER = os.environ.get("CLICK_SMS_PROVIDER", "console" if (DEBUG or TESTING) else "")
# Online checkout payments not confirmed by the provider within this time are cancelled (stock released).
CLICK_ONLINE_PAYMENT_TTL_MINUTES = int(os.environ.get("CLICK_ONLINE_PAYMENT_TTL_MINUTES", "15"))
# WhatsApp: sign-in codes go here first (SMS is the second choice) and opted-in customers get updates / offers.
# "" = off, "console" = development log, "meta" = WhatsApp Cloud API, or a dotted path (apps/notifications/whatsapp.py).
CLICK_WHATSAPP_PROVIDER = os.environ.get("CLICK_WHATSAPP_PROVIDER", "console" if (DEBUG and not TESTING) else "")
CLICK_OTP_TTL_SECONDS = int(os.environ.get("CLICK_OTP_TTL_SECONDS", "300"))
CLICK_OTP_RESEND_SECONDS = int(os.environ.get("CLICK_OTP_RESEND_SECONDS", "30"))
# Web OTP: with the app's public domain set (e.g. "click.in"), the SMS ends with "@click.in #123456" so Chrome on
# Android can fill the code itself after the customer taps Allow. Leave empty while DLT templates do not include it.
CLICK_WEBOTP_DOMAIN = os.environ.get("CLICK_WEBOTP_DOMAIN", "").strip().lstrip("@")
CLICK_OTP_MAX_ATTEMPTS = int(os.environ.get("CLICK_OTP_MAX_ATTEMPTS", "5"))
CLICK_OTP_MAX_PER_HOUR = int(os.environ.get("CLICK_OTP_MAX_PER_HOUR", "5"))
CLICK_OTP_MAX_PER_IP_HOUR = int(os.environ.get("CLICK_OTP_MAX_PER_IP_HOUR", "30"))
# Legacy email/password endpoints: development/test accounts only. Customers sign in with phone OTP.
CLICK_PASSWORD_AUTH_ENABLED = env_bool("CLICK_PASSWORD_AUTH", DEBUG or TESTING)
CLICK_DEFAULT_CURRENCY = os.environ.get("CLICK_DEFAULT_CURRENCY", "INR")
CLICK_TAX_RATE = Decimal(os.environ.get("CLICK_TAX_RATE", "0.05"))
# Local time for customer-facing dates (Showtime days, "Tonight"); the server itself stays on UTC.
CLICK_LOCAL_TIMEZONE = os.environ.get("CLICK_LOCAL_TIMEZONE", "Asia/Kolkata")
# Shopping price-discovery sections ("Under ₹499" ...), comma-separated rupee thresholds.
CLICK_SHOP_PRICE_BANDS = [int(x) for x in os.environ.get("CLICK_SHOP_PRICE_BANDS", "499,999,1999").split(",") if x.strip()]
# GST on platform convenience fees (bookings).
CLICK_SERVICE_FEE_TAX_RATE = Decimal(os.environ.get("CLICK_SERVICE_FEE_TAX_RATE", "0.18"))
CLICK_REWARD_POINTS_PER_100 = int(os.environ.get("CLICK_REWARD_POINTS_PER_100", "10"))
CLICK_REWARD_EXPIRY_DAYS = int(os.environ.get("CLICK_REWARD_EXPIRY_DAYS", "365"))
CLICK_REWARD_EXPIRING_SOON_DAYS = int(os.environ.get("CLICK_REWARD_EXPIRING_SOON_DAYS", "30"))
# Loyalty tiers by points earned in the last 365 days, with the earning multiplier each tier gets (business rules).
CLICK_REWARD_TIERS = [("bronze", "Bronze", 0, "1.0"), ("silver", "Silver", 2000, "1.1"), ("gold", "Gold", 5000, "1.25"), ("platinum", "Platinum", 12000, "1.5")]

# Click. Wallet business limits (configuration, not regulatory values) and promo-credit rules.
CLICK_WALLET_MIN_TOPUP = os.environ.get("CLICK_WALLET_MIN_TOPUP", "100")
CLICK_WALLET_MAX_TOPUP = os.environ.get("CLICK_WALLET_MAX_TOPUP", "10000")
CLICK_WALLET_DAILY_TOPUP_LIMIT = os.environ.get("CLICK_WALLET_DAILY_TOPUP_LIMIT", "20000")
CLICK_WALLET_MONTHLY_TOPUP_LIMIT = os.environ.get("CLICK_WALLET_MONTHLY_TOPUP_LIMIT", "50000")
CLICK_WALLET_MAX_BALANCE = os.environ.get("CLICK_WALLET_MAX_BALANCE", "100000")
CLICK_WALLET_PROMO_REFUND_DAYS = int(os.environ.get("CLICK_WALLET_PROMO_REFUND_DAYS", "30"))
CLICK_WALLET_EXPIRING_SOON_DAYS = int(os.environ.get("CLICK_WALLET_EXPIRING_SOON_DAYS", "7"))
CLICK_WALLET_DEBIT_NOTIFY_FROM = os.environ.get("CLICK_WALLET_DEBIT_NOTIFY_FROM", "1")

# Payment provider for wallet top-ups. "sandbox" (test mode, no real money) is allowed only when CLICK_PAYMENT_SANDBOX is on.
CLICK_PAYMENT_PROVIDER = os.environ.get("CLICK_PAYMENT_PROVIDER", "")
CLICK_PAYMENT_SANDBOX = os.environ.get("CLICK_PAYMENT_SANDBOX", "1" if DEBUG else "0") == "1"
# Adding money to the Click. Wallet. Off in production until a licensed partner (RBI PPI) runs the wallet; on in
# development so the sandbox can be tested. Refunds, cashback, rewards and promo credit work either way.
CLICK_WALLET_TOPUP = env_bool("CLICK_WALLET_TOPUP", DEBUG or TESTING)
CLICK_PAYMENT_WEBHOOK_SECRET = os.environ.get("CLICK_PAYMENT_WEBHOOK_SECRET", "")

# Official Click. support contacts (shown in Help & Support).
# Emergency services number shown in Safety Center (India: 112, the national emergency number).
# Referrals: points to the referrer / the new customer when the new customer's first order is delivered; monthly cap.
CLICK_REFERRAL_REFERRER_POINTS = int(os.environ.get("CLICK_REFERRAL_REFERRER_POINTS", "200"))
CLICK_REFERRAL_REFEREE_POINTS = int(os.environ.get("CLICK_REFERRAL_REFEREE_POINTS", "100"))
CLICK_REFERRAL_MONTHLY_CAP = int(os.environ.get("CLICK_REFERRAL_MONTHLY_CAP", "10"))
CLICK_EMERGENCY_NUMBER = os.environ.get("CLICK_EMERGENCY_NUMBER", "112")
# Maps (apps.geo). Open-source OpenStreetMap engines, no Google. Development uses the public Photon and OSRM servers
# (fair use); production must set self-hosted or contracted URLs, otherwise search uses Click's own places and fares use
# the labelled straight-line estimate. Tests never call out.
_DEV_MAPS = DEBUG and not TESTING
CLICK_GEOCODER_URL = os.environ.get("CLICK_GEOCODER_URL", "https://photon.komoot.io" if _DEV_MAPS else "")
CLICK_ROUTER_URL = os.environ.get("CLICK_ROUTER_URL", "https://router.project-osrm.org" if _DEV_MAPS else "")
CLICK_SUPPORT_EMAIL = os.environ.get("CLICK_SUPPORT_EMAIL", "click.startup2026@gmail.com")
CLICK_SUPPORT_PHONE = os.environ.get("CLICK_SUPPORT_PHONE", "")  # e.g. +91 98765 43210; hidden until set
CLICK_SUPPORT_HOURS = os.environ.get("CLICK_SUPPORT_HOURS", "")  # e.g. "Every day, 8 AM – 11 PM"
# More ways to reach Click. on the Help page; each is shown only once it's set (nothing is invented).
CLICK_SUPPORT_WHATSAPP = os.environ.get("CLICK_SUPPORT_WHATSAPP", "")  # WhatsApp Business number, e.g. +91 98765 43210
CLICK_COMPANY_NAME = os.environ.get("CLICK_COMPANY_NAME", "")  # registered business name
CLICK_SUPPORT_ADDRESS = os.environ.get("CLICK_SUPPORT_ADDRESS", "")  # registered office address
# Grievance Officer: required on the platform under India's Consumer Protection (E-Commerce) Rules, 2020.
CLICK_GRIEVANCE_OFFICER = os.environ.get("CLICK_GRIEVANCE_OFFICER", "")
CLICK_GRIEVANCE_EMAIL = os.environ.get("CLICK_GRIEVANCE_EMAIL", "")
CLICK_GRIEVANCE_PHONE = os.environ.get("CLICK_GRIEVANCE_PHONE", "")
CLICK_SUPPORT_TICKETS_PER_HOUR = int(os.environ.get("CLICK_SUPPORT_TICKETS_PER_HOUR", "5"))
# Dotted path to an apps.ai.providers.AIProvider implementation. Default: Buddy basic mode
# (built-in, answers only from real Click data). Set to empty to disable AI.
CLICK_AI_PROVIDER = os.environ.get("CLICK_AI_PROVIDER", "apps.ai.buddy.ClickBasicBuddy")
# Speech-to-text for Buddy GO / voice search (dotted path to an apps.ai.speech.SpeechProvider). Empty = voice off.
CLICK_SPEECH_PROVIDER = os.environ.get("CLICK_SPEECH_PROVIDER", "")
# Image recognition for camera search. Empty = off (QR scanning still works on-device in the app).
CLICK_VISION_PROVIDER = os.environ.get("CLICK_VISION_PROVIDER", "")

# --- Click Business OS -----------------------------------------------
# Separate refresh cookie from the customer/partner apps, scoped to the OS auth endpoints.
CLICK_OS_REFRESH_COOKIE = {
    "name": "click_os_refresh",
    "path": "/api/v1/os/auth/",
    "secure": not DEBUG,
    "samesite": os.environ.get("AUTH_COOKIE_SAMESITE", "Lax"),
    "domain": os.environ.get("AUTH_COOKIE_DOMAIN") or None,
}
CLICK_OS_IDLE_MINUTES = int(os.environ.get("CLICK_OS_IDLE_MINUTES", "60"))  # signed out after this long without activity
CLICK_OS_SESSION_MAX_HOURS = int(os.environ.get("CLICK_OS_SESSION_MAX_HOURS", "12"))  # absolute session length
CLICK_OS_MAX_FAILED_LOGINS = int(os.environ.get("CLICK_OS_MAX_FAILED_LOGINS", "5"))
CLICK_OS_LOCKOUT_MINUTES = int(os.environ.get("CLICK_OS_LOCKOUT_MINUTES", "15"))
# Sensitive permissions (payroll, identity admin, sensitive audit …) and roles marked requires_mfa only take effect
# with MFA on. Always on outside development.
CLICK_OS_SENSITIVE_REQUIRES_MFA = env_bool("CLICK_OS_SENSITIVE_REQUIRES_MFA", not DEBUG) or not (DEBUG or TESTING)
# Sign-in methods offered after the identifier step. Only list what is configured ("otp", "sso" plug in later).
CLICK_OS_AUTH_METHODS = env_list("CLICK_OS_AUTH_METHODS", "password")
# Extra notification channels beyond in-app, e.g. "apps.workspace.notify.EmailChannel".
CLICK_OS_NOTIFICATION_CHANNELS = env_list("CLICK_OS_NOTIFICATION_CHANNELS", "")
# Business AI provider (apps.workspace.ai.BusinessAIProvider). Basic = answers only from permission-checked tools.
CLICK_OS_AI_PROVIDER = os.environ.get("CLICK_OS_AI_PROVIDER", "apps.workspace.ai.BasicBusinessAI")
# DEVELOPMENT ONLY persona sign-in on the OS login screen (seeded by `manage.py seed_os_dev`). Off unless DEBUG.
CLICK_OS_DEV_LOGIN = DEBUG and env_bool("CLICK_OS_DEV_LOGIN", True)
# Approvals at or above this amount (currency) are flagged "high value" unless the policy sets its own threshold.
CLICK_OS_HIGH_VALUE_AMOUNT = os.environ.get("CLICK_OS_HIGH_VALUE_AMOUNT", "100000")
# Where "Contact support" in Business OS Help points (internal IT / Business OS support).
CLICK_OS_SUPPORT_EMAIL = os.environ.get("CLICK_OS_SUPPORT_EMAIL", "")
# Payroll provider for People & HR payroll inputs (dotted path). Empty = not connected; inputs can still be exported.
CLICK_PAYROLL_PROVIDER = os.environ.get("CLICK_PAYROLL_PROVIDER", "")
# Business OS ID namespace, deliberately different from the Click apps (customers CL-CU-…, partners CLK-PT-…, orders CLK-…).
CLICK_OS_EMPLOYEE_ID_PREFIX = os.environ.get("CLICK_OS_EMPLOYEE_ID_PREFIX", "EMP")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": os.environ.get("LOG_LEVEL", "INFO")},
    "loggers": {"click.audit": {"handlers": ["console"], "level": "INFO", "propagate": False}},
}
