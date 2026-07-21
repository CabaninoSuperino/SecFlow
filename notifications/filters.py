import django_filters

from .models import Notification


class NotificationFilter(django_filters.FilterSet):
    unread = django_filters.BooleanFilter(method='filter_unread')

    class Meta:
        model = Notification
        fields = ('notification_type',)

    def filter_unread(self, queryset, name, value):
        del name
        if value is None:
            return queryset
        return queryset.filter(read_at__isnull=value)
