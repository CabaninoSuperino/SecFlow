from django.urls import path

from .views import (
    NotificationDetailView,
    NotificationListView,
    NotificationReadAllView,
    NotificationReadView,
)

urlpatterns = [
    path('', NotificationListView.as_view(), name='notification-list'),
    path('read-all/', NotificationReadAllView.as_view(), name='notification-read-all'),
    path(
        '<uuid:notification_id>/',
        NotificationDetailView.as_view(),
        name='notification-detail',
    ),
    path(
        '<uuid:notification_id>/read/',
        NotificationReadView.as_view(),
        name='notification-read',
    ),
]
