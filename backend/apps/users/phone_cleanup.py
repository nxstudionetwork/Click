"""
One phone number, one account. Phones were sometimes saved formatted ("+91 90010 00021") while phone sign-in looks
accounts up by the E.164 form ("+919001000021"), so a partner signing in with their own number got a second, empty
account. User.save now always stores E.164; this rewrites older rows and folds an accidental duplicate back in.

Works on model classes passed in, so the data migration (historical models) and tests (real models) share it.
"""

from __future__ import annotations

import re

_MOBILE = re.compile(r"^[6-9]\d{9}$")


def parse_indian_mobile(raw: str | None) -> str | None:
    """+91XXXXXXXXXX for an Indian mobile number in any common format, else None (same rules as apps.identity.phone)."""
    digits = re.sub(r"\D", "", raw or "")
    if (raw or "").strip().startswith("+") and not digits.startswith("91"):
        return None
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return f"+91{digits}" if _MOBILE.match(digits) else None


def normalize_existing_phones(User, ExternalIdentity, PartnerMembership) -> dict:
    fixed = merged = skipped = 0
    for user in User.objects.exclude(phone="").exclude(phone__regex=r"^\+91[6-9][0-9]{9}$"):
        phone = parse_indian_mobile(user.phone)
        if not phone:
            continue
        clash = User.objects.filter(phone=phone).exclude(pk=user.pk).first()
        if clash is not None:
            # The duplicate a phone sign-in created: same verified number, nothing of its own. Its sign-in identity moves
            # to the real account and it is switched off (kept, never deleted, for the audit trail).
            empty = not PartnerMembership.objects.filter(user_id=clash.pk).exists() and not clash.email
            if user.phone_verified and clash.phone_verified and empty:
                ExternalIdentity.objects.filter(user_id=clash.pk).update(user_id=user.pk)
                User.objects.filter(pk=clash.pk).update(is_active=False, phone="", phone_verified=False)
                merged += 1
            else:
                skipped += 1  # both hold real data: left for support to merge by hand
                continue
        User.objects.filter(pk=user.pk).update(phone=phone)
        fixed += 1
    return {"fixed": fixed, "merged": merged, "skipped": skipped}
