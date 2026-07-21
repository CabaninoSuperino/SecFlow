from django.contrib import admin

from .models import AuditEvent


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'organization',
        'actor',
        'action',
        'object_type',
        'object_id',
        'created_at',
    )
    list_filter = ('action', 'object_type', 'created_at')
    search_fields = (
        'id',
        'organization__name',
        'actor__username',
        'action',
        'object_type',
        'object_id',
        'request_id',
    )
    readonly_fields = (
        'id',
        'organization',
        'actor',
        'action',
        'object_type',
        'object_id',
        'old_values',
        'new_values',
        'metadata',
        'ip_address',
        'request_id',
        'created_at',
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
