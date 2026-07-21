import django_filters

from .models import Finding


class FindingFilter(django_filters.FilterSet):
    class Meta:
        model = Finding
        fields = ('severity', 'status', 'asset', 'is_active', 'scanner')
