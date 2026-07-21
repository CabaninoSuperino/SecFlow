from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from notifications.models import Notification
from tests.factories import NotificationFactory, OrganizationFactory

pytestmark = pytest.mark.django_db


def client_for(user=None):
    client = APIClient()
    if user is not None:
        client.force_authenticate(user=user)
    return client


def detail_url(notification):
    return reverse(
        'notification-detail',
        kwargs={'notification_id': notification.pk},
    )


def read_url(notification):
    return reverse(
        'notification-read',
        kwargs={'notification_id': notification.pk},
    )


def test_user_sees_only_own_notifications_and_foreign_uuid_is_404():
    own = NotificationFactory()
    foreign = NotificationFactory(organization=OrganizationFactory())
    client = client_for(own.recipient)

    response = client.get(reverse('notification-list'))
    foreign_response = client.get(detail_url(foreign))

    assert response.status_code == 200
    assert [item['id'] for item in response.json()] == [str(own.pk)]
    assert foreign_response.status_code == 404


def test_unread_and_notification_type_filters_work():
    organization = OrganizationFactory()
    recipient = organization.created_by
    unread = NotificationFactory(
        organization=organization,
        recipient=recipient,
        notification_type=Notification.Type.SLA_WARNING,
    )
    NotificationFactory(
        organization=organization,
        recipient=recipient,
        notification_type=Notification.Type.SLA_WARNING,
        read_at=timezone.now(),
    )
    NotificationFactory(
        organization=organization,
        recipient=recipient,
        notification_type=Notification.Type.SLA_OVERDUE,
    )

    response = client_for(recipient).get(
        reverse('notification-list'),
        {'unread': 'true', 'notification_type': Notification.Type.SLA_WARNING},
    )

    assert response.status_code == 200
    assert [item['id'] for item in response.json()] == [str(unread.pk)]


def test_read_endpoint_is_idempotent_and_creates_one_audit_event():
    notification = NotificationFactory()
    client = client_for(notification.recipient)

    first = client.post(read_url(notification))
    first_read_at = first.json()['read_at']
    second = client.post(read_url(notification))

    notification.refresh_from_db()
    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json()['read_at'] == first_read_at
    assert notification.read_at is not None
    assert notification.organization.audit_events.filter(
        action='notification.read',
        object_id=notification.pk,
    ).count() == 1


def test_read_all_only_changes_current_users_notifications():
    organization = OrganizationFactory()
    recipient = organization.created_by
    NotificationFactory(organization=organization, recipient=recipient)
    NotificationFactory(organization=organization, recipient=recipient)
    foreign = NotificationFactory(organization=OrganizationFactory())

    response = client_for(recipient).post(reverse('notification-read-all'))

    foreign.refresh_from_db()
    assert response.status_code == 200
    assert response.json() == {'updated': 2}
    assert not Notification.objects.filter(
        recipient=recipient,
        read_at__isnull=True,
    ).exists()
    assert foreign.read_at is None


def test_notification_crud_methods_are_not_available():
    notification = NotificationFactory()
    client = client_for(notification.recipient)

    assert client.post(reverse('notification-list'), {}, format='json').status_code == 405
    assert client.patch(detail_url(notification), {}, format='json').status_code == 405
    assert client.delete(detail_url(notification)).status_code == 405


def test_anonymous_user_gets_401():
    response = client_for().get(reverse('notification-list'))

    assert response.status_code == 401


def test_notification_ordering_by_created_at_is_supported():
    organization = OrganizationFactory()
    recipient = organization.created_by
    older = NotificationFactory(organization=organization, recipient=recipient)
    newer = NotificationFactory(organization=organization, recipient=recipient)
    Notification.objects.filter(pk=older.pk).update(
        created_at=timezone.now() - timedelta(days=1)
    )

    response = client_for(recipient).get(
        reverse('notification-list'),
        {'ordering': 'created_at'},
    )

    assert [item['id'] for item in response.json()] == [
        str(older.pk),
        str(newer.pk),
    ]
