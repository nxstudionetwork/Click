from django.contrib import admin, messages

from . import mailer, os_bridge
from .models import Enquiry


@admin.register(Enquiry)
class EnquiryAdmin(admin.ModelAdmin):
    list_display = ("reference", "topic", "name", "email", "city", "status", "confirmation_sent", "os_record", "voice_published", "created_at")
    list_filter = ("status", "topic", "voice_published", "may_publish", "created_at")
    search_fields = ("reference", "name", "email", "phone", "organization", "message", "os_record")
    readonly_fields = ("reference", "topic", "name", "email", "phone", "organization", "city", "message", "page", "os_record",
                       "confirmation_sent", "may_publish", "created_at")
    fieldsets = (
        (None, {"fields": ("reference", "status", "topic", "name", "email", "phone", "organization", "city", "page", "message",
                           "os_record", "confirmation_sent", "internal_note", "created_at")}),
        ("Voices of Click. (website)", {"fields": ("may_publish", "voice_published", "voice_quote", "voice_rating"),
                                        "description": "Publish only feedback whose author agreed (may publish). The website shows "
                                                       "the first name and city only."}),
    )
    actions = ("send_to_os", "resend_emails", "publish_voice", "unpublish_voice")

    @admin.action(description="Send to Business OS (partner/business → Sales lead, feedback → CRM)")
    def send_to_os(self, request, queryset):
        done = sum(1 for e in queryset.filter(os_record="") if os_bridge.forward(e))
        self.message_user(request, f"{done} enquir{'y' if done == 1 else 'ies'} sent to Business OS.", messages.SUCCESS if done else messages.WARNING)

    @admin.action(description="Send the confirmation and team emails again")
    def resend_emails(self, request, queryset):
        done = 0
        for e in queryset:
            if mailer.send_enquiry_emails(e):
                Enquiry.objects.filter(pk=e.pk).update(confirmation_sent=True)
                done += 1
        self.message_user(request, f"{done} confirmation email(s) sent.", messages.SUCCESS if done else messages.WARNING)

    @admin.action(description="Publish as a Voice of Click. (only if the person agreed)")
    def publish_voice(self, request, queryset):
        done = 0
        for e in queryset.filter(may_publish=True):
            e.voice_quote = e.voice_quote or e.message[:400]
            e.voice_published = True
            e.save(update_fields=["voice_quote", "voice_published", "updated_at"])
            done += 1
        skipped = queryset.filter(may_publish=False).count()
        self.message_user(request, f"{done} published." + (f" {skipped} skipped: the person did not agree to publishing." if skipped else ""),
                          messages.SUCCESS if done else messages.WARNING)

    @admin.action(description="Remove from Voices of Click.")
    def unpublish_voice(self, request, queryset):
        n = queryset.update(voice_published=False)
        self.message_user(request, f"{n} removed from the website.")
