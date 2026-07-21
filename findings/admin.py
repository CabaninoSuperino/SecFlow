from django.contrib import admin

from .models import Finding, ScanOccurrence


@admin.register(Finding)
class FindingAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'title',
        'project',
        'asset',
        'severity',
        'status',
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
