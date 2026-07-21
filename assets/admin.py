from django.contrib import admin

from .models import Asset


@admin.register(Asset)
class AssetAdmin(admin.ModelAdmin):
    list_display = (
        'name',
        'project',
        'asset_type',
        'identifier',
        'criticality',
        'internet_exposed',
        'is_active',
    )
    search_fields = (
        'name',
        'identifier',
        'project__name',
        'project__organization__name',
        'created_by__username',
        'created_by__email',
    )
    list_filter = (
        'asset_type',
        'criticality',
        'internet_exposed',
        'is_active',
    )
    autocomplete_fields = ('project', 'created_by')
    readonly_fields = ('created_at', 'updated_at')
