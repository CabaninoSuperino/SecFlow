from django.contrib import admin

from .models import Notification, SlaPolicy


@admin.register(SlaPolicy)
class SlaPolicyAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'organization',
        'severity',
        'remediation_days',
        'warning_hours',
        'is_active',
        'updated_at',
    )
    list_filter = ('severity', 'is_active', 'created_at', 'updated_at')
    search_fields = ('id', 'organization__name', 'organization__slug')
    readonly_fields = ('created_at', 'updated_at')


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'recipient',
        'organization',
        'notification_type',
        'read_at',
        'created_at',
    )
    list_filter = ('notification_type', 'read_at', 'created_at')
    search_fields = (
        'id',
        'recipient__username',
        'recipient__email',
        'organization__name',
        'title',
        'object_id',
        'deduplication_key',
    )
    readonly_fields = (
        'id',
        'organization',
        'recipient',
        'notification_type',
        'title',
        'message',
        'object_type',
        'object_id',
        'deduplication_key',
        'metadata',
        'read_at',
        'created_at',
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
