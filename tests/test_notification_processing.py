from datetime import timedelta

import pytest
from django.utils import timezone

from findings.models import Finding
from notifications.models import Notification
from notifications.services import (
    process_accepted_risk_notifications,
    process_sla_notifications,
)
from organizations.models import Membership
from tests.factories import (
    FindingFactory,
    MembershipFactory,
    SlaPolicyFactory,
    UserFactory,
)

pytestmark = pytest.mark.django_db


def member(organization, role, *, is_active=True):
    user = UserFactory()
    MembershipFactory(
        organization=organization,
        user=user,
        role=role,
        is_active=is_active,
    )
    return user


def test_sla_warning_recipients_and_repeated_run_are_deduplicated():
    finding = FindingFactory(
        status=Finding.Status.ASSIGNED,
        due_at=timezone.now() + timedelta(hours=2),
    )
    organization = finding.project.organization
    assigned = member(organization, Membership.Role.DEVELOPER)
    manager = member(organization, Membership.Role.SECURITY_MANAGER)
    inactive = member(
        organization,
        Membership.Role.SECURITY_MANAGER,
        is_active=False,
    )
    finding.assigned_to = assigned
    finding.save(update_fields=('assigned_to',))
    SlaPolicyFactory(
        organization=organization,
        severity=finding.severity,
        warning_hours=4,
    )

    first = process_sla_notifications()
    second = process_sla_notifications()

    recipient_ids = set(
        Notification.objects.filter(
            notification_type=Notification.Type.SLA_WARNING
        ).values_list('recipient_id', flat=True)
    )
    assert first == 3
    assert second == 0
    assert recipient_ids == {organization.created_by_id, assigned.pk, manager.pk}
    assert inactive.pk not in recipient_ids


def test_overdue_notification_is_created_after_deadline():
    finding = FindingFactory(
        status=Finding.Status.CONFIRMED,
        due_at=timezone.now() - timedelta(minutes=1),
    )

    created = process_sla_notifications()

    assert created == 1
    assert Notification.objects.filter(
        recipient=finding.project.organization.created_by,
        notification_type=Notification.Type.SLA_OVERDUE,
    ).exists()


@pytest.mark.parametrize(
    'status',
    [
        Finding.Status.CLOSED,
        Finding.Status.FALSE_POSITIVE,
        Finding.Status.ACCEPTED_RISK,
    ],
)
def test_terminal_findings_are_ignored_by_sla_processing(status):
    FindingFactory(status=status, due_at=timezone.now() - timedelta(days=1))

    assert process_sla_notifications() == 0
    assert not Notification.objects.exists()


@pytest.mark.parametrize(
    ('offset', 'expected_type'),
    [
        (timedelta(hours=2), Notification.Type.ACCEPTED_RISK_EXPIRING),
        (timedelta(minutes=-1), Notification.Type.ACCEPTED_RISK_EXPIRED),
    ],
)
def test_accepted_risk_expiring_and_expired_notifications(offset, expected_type):
    finding = FindingFactory(
        status=Finding.Status.ACCEPTED_RISK,
        accepted_risk_expires_at=timezone.now() + offset,
    )
    organization = finding.project.organization
    manager = member(organization, Membership.Role.SECURITY_MANAGER)
    analyst = member(organization, Membership.Role.ANALYST)
    SlaPolicyFactory(
        organization=organization,
        severity=finding.severity,
        warning_hours=4,
    )

    first = process_accepted_risk_notifications()
    second = process_accepted_risk_notifications()

    recipients = set(
        Notification.objects.filter(notification_type=expected_type).values_list(
            'recipient_id',
            flat=True,
        )
    )
    assert first == 3
    assert second == 0
    assert recipients == {organization.created_by_id, manager.pk, analyst.pk}
