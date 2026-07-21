import django_filters
from django.db.models import Q
from django.utils import timezone

from .models import Finding


class FindingFilter(django_filters.FilterSet):
    overdue = django_filters.BooleanFilter(method='filter_overdue')

    class Meta:
        model = Finding
        fields = (
            'severity',
            'status',
            'asset',
            'is_active',
            'scanner',
            'assigned_to',
        )

    def filter_overdue(self, queryset, name, value):
        del name
        if value is None:
            return queryset
        terminal_statuses = (
            Finding.Status.CLOSED,
            Finding.Status.FALSE_POSITIVE,
            Finding.Status.ACCEPTED_RISK,
        )
        overdue = Q(due_at__lt=timezone.now()) & ~Q(status__in=terminal_statuses)
        return queryset.filter(overdue) if value else queryset.exclude(overdue)
