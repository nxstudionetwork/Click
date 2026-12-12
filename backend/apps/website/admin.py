from django.contrib import admin, messages

from . import os_bridge
from .models import Enquiry


@admin.register(Enquiry)
class EnquiryAdmin(admin.ModelAdmin):
    list_display = ("reference", "topic", "name", "email", "city", "status", "os_record", "created_at")
    list_filter = ("status", "topic", "created_at")
    search_fields = ("reference", "name", "email", "phone", "organization", "message", "os_record")
    readonly_fields = ("reference", "topic", "name", "email", "phone", "organization", "city", "message", "page", "os_record", "created_at")
    fields = ("reference", "status", "topic", "name", "email", "phone", "organization", "city", "page", "message", "os_record", "internal_note", "created_at")
    actions = ("send_to_os",)

    @admin.action(description="Send to Business OS (partner/business → Sales lead, feedback → CRM)")
    def send_to_os(self, request, queryset):
        done = sum(1 for e in queryset.filter(os_record="") if os_bridge.forward(e))
        self.message_user(request, f"{done} enquir{'y' if done == 1 else 'ies'} sent to Business OS.", messages.SUCCESS if done else messages.WARNING)
