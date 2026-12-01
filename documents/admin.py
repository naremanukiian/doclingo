from django.contrib import admin

from .models import (ApiToken, ExtractedField, NotaryKey, Page, ReviewEvent, TextBlock, TranslationJob,
                     TranslationMemory, WebhookDelivery, WebhookEndpoint)


class FieldInline(admin.TabularInline):
    model = ExtractedField
    extra = 0
    fields = ("key", "value_source", "value_target", "confidence", "flagged", "edited")


class EventInline(admin.TabularInline):
    model = ReviewEvent
    extra = 0
    fields = ("seq", "created_at", "actor_label", "action", "from_status", "to_status", "note", "hash")
    readonly_fields = fields
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(TranslationJob)
class TranslationJobAdmin(admin.ModelAdmin):
    list_display = ("original_filename", "document_type", "source_lang", "target_lang", "status", "priority",
                    "translator", "notary", "certificate_number", "due_at")
    list_filter = ("status", "priority", "document_type", "target_lang")
    search_fields = ("original_filename", "client_reference", "certificate_number")
    readonly_fields = ("file_sha256", "content_hash", "certified_at", "certificate_payload", "signature",
                       "signing_key", "locked_by", "locked_at", "attempts", "error", "metrics", "purged_at")
    inlines = [FieldInline, EventInline]


@admin.register(ReviewEvent)
class ReviewEventAdmin(admin.ModelAdmin):
    """Read-only: the audit log is append-only (edits would break the hash chain anyway)."""
    list_display = ("job", "seq", "created_at", "actor_label", "action", "to_status")
    list_filter = ("action",)

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request):
        return False


@admin.register(TranslationMemory)
class TranslationMemoryAdmin(admin.ModelAdmin):
    list_display = ("source_text", "target_text", "source_lang", "target_lang", "scope", "uses", "updated_at")
    list_filter = ("source_lang", "target_lang", "scope")
    search_fields = ("source_text", "target_text")


@admin.register(NotaryKey)
class NotaryKeyAdmin(admin.ModelAdmin):
    list_display = ("user", "fingerprint", "created_at", "active")
    readonly_fields = ("public_key", "encrypted_private_key", "fingerprint")


@admin.register(WebhookEndpoint)
class WebhookEndpointAdmin(admin.ModelAdmin):
    list_display = ("url", "owner", "active", "events")


@admin.register(WebhookDelivery)
class WebhookDeliveryAdmin(admin.ModelAdmin):
    list_display = ("endpoint", "event", "status_code", "attempts", "delivered_at", "created_at")


@admin.register(ApiToken)
class ApiTokenAdmin(admin.ModelAdmin):
    list_display = ("user", "name", "prefix", "created_at", "last_used_at")
    readonly_fields = ("key_hash", "prefix")


admin.site.register(Page)
admin.site.register(TextBlock)
