from django.contrib import admin

from .models import Membership, Organization


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'created_by', 'created_at', 'updated_at')
    search_fields = ('name', 'slug', 'created_by__username', 'created_by__email')
    autocomplete_fields = ('created_by',)
    readonly_fields = ('created_at', 'updated_at')


@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = ('organization', 'user', 'role', 'is_active', 'joined_at')
    search_fields = (
        'organization__name',
        'organization__slug',
        'user__username',
        'user__email',
    )
    list_filter = ('role', 'is_active', 'organization')
    autocomplete_fields = ('organization', 'user')
    readonly_fields = ('joined_at',)
