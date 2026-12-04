"""One phone, one account: formatted phones are stored as E.164, phone sign-in finds the existing (partner) account,
and an accidental duplicate created by the old mismatch is folded back in."""

import pytest
from django.utils import timezone

from apps.identity.models import ExternalIdentity
from apps.identity.services import resolve_user
from apps.partners.models import PartnerMembership
from apps.partners.test_home import make_partner
from apps.users.models import User
from apps.users.phone_cleanup import normalize_existing_phones, parse_indian_mobile

pytestmark = pytest.mark.django_db


def test_formats_parse_to_one_e164_number():
    for raw in ["+91 90010 00021", "9001000021", "090010 00021", "91-90010-00021", "+919001000021"]:
        assert parse_indian_mobile(raw) == "+919001000021"
    assert parse_indian_mobile("+44 20 7946 0958") is None and parse_indian_mobile("12345") is None


def test_saved_phone_is_e164_and_phone_sign_in_finds_the_partner():
    partner, _ = make_partner("plumber", "farhan@x.test", name="Farhan Qureshi")
    owner = PartnerMembership.objects.get(partner=partner).user
    owner.phone, owner.phone_verified = "+91 90010 00021", True
    owner.save()
    assert User.objects.get(pk=owner.pk).phone == "+919001000021"

    class Verified:
        provider, subject, phone_number = "phone_otp", "+919001000021", "+919001000021"

    assert resolve_user(Verified()) == owner


def test_cleanup_rewrites_old_rows_and_folds_the_duplicate_back():
    partner, _ = make_partner("plumber", "farhan@x.test", name="Farhan Qureshi")
    owner = PartnerMembership.objects.get(partner=partner).user
    User.objects.filter(pk=owner.pk).update(phone="+91 90010 00021", phone_verified=True)  # as older code saved it
    dup = User.objects.create_phone_user("+919001000021")
    ExternalIdentity.objects.create(user=dup, provider="phone_otp", subject="+919001000021", phone_number="+919001000021",
                                    last_verified_at=timezone.now())
    result = normalize_existing_phones(User, ExternalIdentity, PartnerMembership)
    assert result == {"fixed": 1, "merged": 1, "skipped": 0}
    owner.refresh_from_db()
    dup.refresh_from_db()
    assert owner.phone == "+919001000021" and not dup.is_active and dup.phone == ""
    assert ExternalIdentity.objects.get(subject="+919001000021").user == owner
