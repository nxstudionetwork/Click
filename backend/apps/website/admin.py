from django.contrib import admin

from .models import Enquiry


@admin.register(Enquiry)
class EnquiryAdmin(admin.ModelAdmin):
    list_display = ("reference", "topic", "name", "email", "city", "status", "created_at")
    list_filter = ("status", "topic", "created_at")
    search_fields = ("reference", "name", "email", "phone", "organization", "message")
    readonly_fields = ("reference", "topic", "name", "email", "phone", "organization", "city", "message", "page", "created_at")
    fields = ("reference", "status", "topic", "name", "email", "phone", "organization", "city", "page", "message", "internal_note", "created_at")
