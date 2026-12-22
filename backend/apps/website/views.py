"""Public endpoints for the Click website (apps/website)."""

import re

from rest_framework import permissions, serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from . import mailer, os_bridge
from .models import Enquiry

PHONE = re.compile(r"^\+?\d{10,15}$")


class EnquirySerializer(serializers.ModelSerializer):
    # Honeypot: a field people never see. Bots fill it; their submission is acknowledged but not stored.
    website = serializers.CharField(required=False, allow_blank=True, write_only=True)
    consent = serializers.BooleanField(write_only=True)

    class Meta:
        model = Enquiry
        fields = ("topic", "name", "email", "phone", "organization", "city", "message", "page", "website", "consent", "may_publish")

    def validate_name(self, v):
        v = v.strip()
        if len(v) < 2:
            raise serializers.ValidationError("Enter your name.")
        return v

    def validate_message(self, v):
        v = v.strip()
        if len(v) < 10:
            raise serializers.ValidationError("Tell us a little more (at least 10 characters).")
        return v

    def validate_phone(self, v):
        v = v.strip()
        compact = re.sub(r"[\s\-()]", "", v)
        if v and (not PHONE.match(compact) or (len(compact) == 10 and compact[0] not in "6789")):
            raise serializers.ValidationError("Enter a valid phone number, e.g. 98765 43210 or +91 98765 43210.")
        return v

    def validate_consent(self, v):
        if not v:
            raise serializers.ValidationError("Please agree so we can reply to you.")
        return v


class EnquiryCreateView(APIView):
    """POST /site/enquiries — contact form on the public website. Returns a reference the visitor can quote."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_scope = "site_enquiry"

    def post(self, request):
        s = EnquirySerializer(data=request.data)
        s.is_valid(raise_exception=True)
        data = dict(s.validated_data)
        trap = data.pop("website", "")
        data.pop("consent", None)
        if trap:
            return Response({"reference": Enquiry._meta.get_field("reference").default(), "received": True}, status=status.HTTP_201_CREATED)
        if data.get("topic") != Enquiry.Topic.FEEDBACK:
            data["may_publish"] = False
        e = Enquiry.objects.create(**data)
        os_bridge.forward(e)
        e.refresh_from_db(fields=["os_record"])
        if mailer.send_enquiry_emails(e):
            Enquiry.objects.filter(pk=e.pk).update(confirmation_sent=True)
            e.confirmation_sent = True
        return Response({"reference": e.reference, "received": True, "confirmation_sent": e.confirmation_sent}, status=status.HTTP_201_CREATED)


class TopicsView(APIView):
    """GET /site/enquiry-topics — the topics the contact form offers."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request):
        return Response({"topics": [{"value": v, "label": label} for v, label in Enquiry.Topic.choices]})


class VoicesView(APIView):
    """GET /site/voices — feedback the authors agreed to share and the team published. First name and city only."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request):
        qs = Enquiry.objects.filter(voice_published=True, may_publish=True).order_by("-created_at")[:12]
        return Response({"voices": [{
            "name": (e.name.split() or ["A customer"])[0],
            "context": f"Customer, {e.city}" if e.city else "Customer",
            "quote": e.voice_quote or e.message[:400],
            "rating": e.voice_rating,
        } for e in qs]})
