from django.contrib import admin

from apps.core.models import AuditLog, SiteSettings


class ReadOnlyAdmin(admin.ModelAdmin):
    """Lets staff look at records in admin, but never add, change or delete them there.

    Used for records that must only change through a service (orders, stock
    movements, cart items) so that admin cannot bypass the business rules.
    """

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SiteSettings)
class SiteSettingsAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        # Only one row exists; it is created automatically on first use.
        return not SiteSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AuditLog)
class AuditLogAdmin(ReadOnlyAdmin):
    list_display = ("created_at", "action", "actor", "target_type", "target_id")
    list_filter = ("action",)
    search_fields = ("actor", "target_id")
