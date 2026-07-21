from django.contrib import admin

from .models import Scan


@admin.register(Scan)
class ScanAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'project',
        'scanner',
        'status',
        'uploaded_by',
        'total_findings',
        'created_at',
    )
    list_filter = ('status', 'scanner', 'created_at')
    search_fields = (
        'id',
        'project__name',
        'scanner',
        'original_filename',
        'file_sha256',
    )
    readonly_fields = (
        'source_file',
        'file_sha256',
        'processed_findings',
        'created_findings',
        'updated_findings',
        'ignored_findings',
        'error_findings',
        'total_findings',
        'started_at',
        'completed_at',
        'created_at',
        'updated_at',
    )
