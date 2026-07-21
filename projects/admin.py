from django.contrib import admin

from .models import Project


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = (
        'name',
        'organization',
        'slug',
        'is_active',
        'created_by',
        'created_at',
    )
    search_fields = (
        'name',
        'slug',
        'organization__name',
        'organization__slug',
        'created_by__username',
        'created_by__email',
    )
    list_filter = ('is_active', 'organization')
    autocomplete_fields = ('organization', 'created_by')
    readonly_fields = ('created_at', 'updated_at')
