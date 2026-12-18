from django.contrib import admin

from apps.privacy.models import ConsentRecord


@admin.register(ConsentRecord)
class ConsentRecordAdmin(admin.ModelAdmin):
    """Read-only: consent records are evidence and are never edited by hand."""

    list_display = ("created_at", "purpose", "granted", "policy_version", "source", "user", "guest_email")
    list_filter = ("purpose", "granted", "source", "policy_version")
    search_fields = ("user__email", "guest_email")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
