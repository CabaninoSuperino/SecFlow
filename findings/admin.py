from django.contrib import admin

from .models import Finding, FindingComment, RemediationTask, ScanOccurrence


@admin.register(Finding)
class FindingAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'title',
        'project',
        'asset',
        'severity',
        'status',
        'assigned_to',
        'due_at',
        'version',
        'times_detected',
        'is_active',
    )
    list_filter = ('severity', 'status', 'is_active', 'scanner')
    search_fields = (
        'id',
        'title',
        'external_id',
        'fingerprint',
        'asset__identifier',
    )
    readonly_fields = (
        'fingerprint',
        'status',
        'assigned_to',
        'due_at',
        'resolution_reason',
        'accepted_risk_expires_at',
        'version',
        'times_detected',
        'first_seen_at',
        'last_seen_at',
        'created_at',
        'updated_at',
    )


@admin.register(ScanOccurrence)
class ScanOccurrenceAdmin(admin.ModelAdmin):
    list_display = ('id', 'scan', 'finding', 'detected_at', 'created_at')
    list_filter = ('detected_at', 'created_at')
    search_fields = ('id', 'scan__id', 'finding__id', 'finding__title')
    readonly_fields = ('detected_at', 'created_at')


@admin.register(RemediationTask)
class RemediationTaskAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'title',
        'finding',
        'assigned_to',
        'status',
        'due_at',
        'completed_at',
        'created_at',
    )
    list_filter = ('status', 'due_at', 'completed_at', 'created_at')
    search_fields = (
        'id',
        'title',
        'finding__title',
        'assigned_to__username',
    )
    readonly_fields = ('completed_at', 'created_at', 'updated_at')


@admin.register(FindingComment)
class FindingCommentAdmin(admin.ModelAdmin):
    list_display = ('id', 'finding', 'author', 'is_system', 'created_at')
    list_filter = ('is_system', 'created_at')
    search_fields = ('id', 'finding__title', 'author__username', 'body')
    readonly_fields = ('created_at', 'updated_at')
