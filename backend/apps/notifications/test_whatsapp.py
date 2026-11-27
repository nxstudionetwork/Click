"""WhatsApp: sign-in code first (SMS second), opt-in updates and offers, queued delivery with retries."""

import pytest

from apps.identity.models import OtpChallenge
from apps.notifications import whatsapp
from apps.notifications.models import NotificationPreference, WhatsAppMessage
from apps.notifications.services import notify
from conftest import SMS_OUTBOX

pytestmark = pytest.mark.django_db
WA_OUTBOX: list[tuple[str, str, list, str]] = []


class TestWhatsAppSender:
    fail = False

    def send_template(self, phone, kind, params, link=""):
        if TestWhatsAppSender.fail:
            raise whatsapp.WhatsAppUnavailable("not on WhatsApp")
        WA_OUTBOX.append((phone, kind, list(params), link))
        return f"wamid.{len(WA_OUTBOX)}"


@pytest.fixture
def wa(settings):
    settings.CLICK_WHATSAPP_PROVIDER = "apps.notifications.test_whatsapp.TestWhatsAppSender"
    WA_OUTBOX.clear()
    TestWhatsAppSender.fail = False
    yield
    TestWhatsAppSender.fail = False


def test_code_goes_to_whatsapp_first(api, wa):
    assert api.get("/api/v1/auth/otp/channels").json() == {"whatsapp": True, "sms": True}
    r = api.post("/api/v1/auth/otp/request", {"phone": "+919000044441"}).json()
    assert r["channel"] == "whatsapp" and r["channels"] == {"whatsapp": True, "sms": True}
    phone, kind, params, _ = WA_OUTBOX[-1]
    assert phone == "+919000044441" and kind == "otp" and params[0].isdigit() and not SMS_OUTBOX
    assert OtpChallenge.objects.get(pk=r["challengeId"]).channel == "whatsapp"
    ex = api.post("/api/v1/auth/identity/exchange", {"provider": "phone_otp", "token": f"{r['challengeId']}.{params[0]}"}, HTTP_X_CLICK_CLIENT="customer")
    assert ex.json()["status"] == "profile_required"  # the WhatsApp code signs in like any other


def test_sms_when_asked_or_when_whatsapp_cannot_deliver(api, wa):
    r = api.post("/api/v1/auth/otp/request", {"phone": "+919000044442", "channel": "sms"}).json()
    assert r["channel"] == "sms" and SMS_OUTBOX[-1][0] == "+919000044442" and not WA_OUTBOX
    TestWhatsAppSender.fail = True
    r = api.post("/api/v1/auth/otp/request", {"phone": "+919000044443"}).json()
    assert r["channel"] == "sms" and SMS_OUTBOX[-1][0] == "+919000044443"  # automatic fallback, same code works


def test_without_whatsapp_codes_go_by_sms(api):
    assert api.get("/api/v1/auth/otp/channels").json() == {"whatsapp": False, "sms": True}
    assert api.post("/api/v1/auth/otp/request", {"phone": "+919000044444"}).json()["channel"] == "sms"


def _verified(user):
    """The customer profile of a user whose phone is verified (the `customer` fixture is the User)."""
    user.phone, user.phone_verified = "+919000055555", True
    user.save(update_fields=["phone", "phone_verified"])
    return user.customer_profile


def test_updates_only_after_opt_in_and_offers_separately(auth_api, customer, wa):
    profile = _verified(customer)
    notify(profile, "orders", "Order confirmed", "Royal Rasoi accepted your order", "/orders/1")
    assert not WhatsAppMessage.objects.exists()  # no consent yet

    out = auth_api.patch("/api/v1/customer/notifications/preferences", {"whatsapp": {"updates": True}}, format="json").json()
    assert out["whatsapp"]["updates"] is True and out["whatsapp"]["offers"] is False and out["whatsapp"]["consentAt"]
    notify(profile, "orders", "Order confirmed", "Royal Rasoi accepted your order", "/orders/1")
    notify(profile, "offers", "20% off tonight", "", "/offers")  # offers need their own opt-in
    assert list(WhatsAppMessage.objects.values_list("kind", flat=True)) == ["update"]

    assert whatsapp.deliver_pending() == {"whatsapp_sent": 1, "whatsapp_failed": 0}
    assert WA_OUTBOX[-1] == ("+919000055555", "update", ["Order confirmed", "Royal Rasoi accepted your order"], "/orders/1")
    assert WhatsAppMessage.objects.get().status == "sent"


def test_opting_out_clears_the_queue_and_consent(auth_api, customer, wa):
    profile = _verified(customer)
    auth_api.patch("/api/v1/customer/notifications/preferences", {"whatsapp": {"updates": True, "offers": True}}, format="json")
    notify(profile, "rides", "Driver arriving", "", "/rides")
    out = auth_api.patch("/api/v1/customer/notifications/preferences", {"whatsapp": {"updates": False, "offers": False}}, format="json").json()
    assert out["whatsapp"]["consentAt"] is None and not WhatsAppMessage.objects.filter(status="queued").exists()


def test_unverified_numbers_never_get_whatsapp(customer, wa):
    customer.phone_verified = False
    customer.save(update_fields=["phone_verified"])
    profile = customer.customer_profile
    NotificationPreference.objects.create(customer=profile, whatsapp_updates=True)
    notify(profile, "orders", "Order confirmed")
    assert not WhatsAppMessage.objects.exists()


def test_failed_sends_retry_then_stop(customer, wa):
    profile = _verified(customer)
    NotificationPreference.objects.create(customer=profile, whatsapp_updates=True)
    notify(profile, "orders", "Order confirmed")
    TestWhatsAppSender.fail = True
    for _ in range(whatsapp.MAX_ATTEMPTS):
        whatsapp.deliver_pending()
    m = WhatsAppMessage.objects.get()
    assert m.status == "failed" and m.attempts == whatsapp.MAX_ATTEMPTS and m.error


def test_meta_payload_uses_approved_templates(monkeypatch):
    for k, v in {"WHATSAPP_ACCESS_TOKEN": "t", "WHATSAPP_PHONE_NUMBER_ID": "123", "WHATSAPP_OTP_TEMPLATE": "click_otp",
                 "WHATSAPP_UPDATE_TEMPLATE": "click_update"}.items():
        monkeypatch.setenv(k, v)
    s = whatsapp.MetaCloudSender()
    otp = s.payload("+919000000101", "otp", ["123456"])
    assert otp["to"] == "919000000101" and otp["template"]["name"] == "click_otp"
    assert otp["template"]["components"][1]["parameters"][0]["text"] == "123456"  # copy-code button
    upd = s.payload("+919000000101", "update", ["Order confirmed", "On its way"], "/orders/7")
    assert upd["template"]["components"][1]["parameters"][0]["text"] == "orders/7"
    with pytest.raises(whatsapp.WhatsAppUnavailable):
        s.payload("+919000000101", "offer", ["x", "y"])  # no offer template configured: never sent untemplated
    monkeypatch.delenv("WHATSAPP_ACCESS_TOKEN")
    with pytest.raises(whatsapp.WhatsAppUnavailable):
        whatsapp.MetaCloudSender()
