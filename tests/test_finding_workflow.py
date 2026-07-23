from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from auditlog.models import AuditEvent
from findings.models import Finding
from findings.serializers import FindingDetailSerializer
from organizations.models import Membership
from tests.factories import (
    FindingCommentFactory,
    FindingFactory,
    MembershipFactory,
    OrganizationFactory,
    UserFactory,
)

pytestmark = pytest.mark.django_db


def authenticated_client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def transition_url(finding):
    return reverse(
        'finding-transition',
        kwargs={
            'organization_id': finding.project.organization_id,
            'project_id': finding.project_id,
            'finding_id': finding.pk,
        },
    )


def detail_url(finding):
    return reverse(
        'finding-detail',
        kwargs={
            'organization_id': finding.project.organization_id,
            'project_id': finding.project_id,
            'finding_id': finding.pk,
        },
    )


def assignment_url(finding):
    return reverse(
        'finding-assign',
        kwargs={
            'organization_id': finding.project.organization_id,
            'project_id': finding.project_id,
            'finding_id': finding.pk,
        },
    )


def deadline_url(finding):
    return reverse(
        'finding-deadline',
        kwargs={
            'organization_id': finding.project.organization_id,
            'project_id': finding.project_id,
            'finding_id': finding.pk,
        },
    )


def transition(client, finding, status, **extra):
    return client.post(
        transition_url(finding),
        {'status': status, 'version': finding.version, **extra},
        format='json',
    )


def role_user(finding, role):
    if role == Membership.Role.OWNER:
        return finding.project.organization.created_by
    user = UserFactory()
    MembershipFactory(
        organization=finding.project.organization,
        user=user,
        role=role,
    )
    return user


@pytest.mark.parametrize(
    ('status', 'expected'),
    [
        (
            Finding.Status.NEW,
            {
                Finding.Status.CONFIRMED,
                Finding.Status.FALSE_POSITIVE,
                Finding.Status.ACCEPTED_RISK,
            },
        ),
        (
            Finding.Status.CONFIRMED,
            {Finding.Status.FALSE_POSITIVE, Finding.Status.ACCEPTED_RISK},
        ),
        (
            Finding.Status.FIXED,
            {Finding.Status.VERIFICATION, Finding.Status.REOPENED},
        ),
        (
            Finding.Status.VERIFICATION,
            {Finding.Status.CLOSED, Finding.Status.REOPENED},
        ),
        (Finding.Status.CLOSED, {Finding.Status.REOPENED}),
    ],
)
def test_detail_exposes_role_aware_available_transitions(status, expected):
    finding = FindingFactory(status=status)
    analyst = role_user(finding, Membership.Role.ANALYST)

    response = authenticated_client(analyst).get(detail_url(finding))

    assert response.status_code == 200
    assert set(response.data['available_transitions']) == expected
    assert finding.status not in response.data['available_transitions']
    if status == Finding.Status.CLOSED:
        assert Finding.Status.CONFIRMED not in response.data['available_transitions']


def test_available_transitions_change_after_transition():
    finding = FindingFactory(status=Finding.Status.NEW)
    analyst = role_user(finding, Membership.Role.ANALYST)
    client = authenticated_client(analyst)

    before = client.get(detail_url(finding))
    changed = transition(client, finding, Finding.Status.CONFIRMED)
    after = client.get(detail_url(finding))

    assert Finding.Status.CONFIRMED in before.data['available_transitions']
    assert changed.status_code == 200
    assert Finding.Status.CONFIRMED not in after.data['available_transitions']
    assert set(after.data['available_transitions']) == {
        Finding.Status.FALSE_POSITIVE,
        Finding.Status.ACCEPTED_RISK,
    }


def test_available_transitions_respect_role_and_assignment():
    finding = FindingFactory(status=Finding.Status.ASSIGNED)
    assigned_developer = role_user(finding, Membership.Role.DEVELOPER)
    other_developer = role_user(finding, Membership.Role.DEVELOPER)
    viewer = role_user(finding, Membership.Role.VIEWER)
    Finding.objects.filter(pk=finding.pk).update(assigned_to=assigned_developer)

    assigned = authenticated_client(assigned_developer).get(detail_url(finding))
    other = authenticated_client(other_developer).get(detail_url(finding))
    read_only = authenticated_client(viewer).get(detail_url(finding))

    assert assigned.data['available_transitions'] == [Finding.Status.IN_PROGRESS]
    assert other.data['available_transitions'] == []
    assert read_only.data['available_transitions'] == []


def test_available_transitions_field_is_read_only():
    serializer = FindingDetailSerializer(
        data={'available_transitions': [Finding.Status.CLOSED]},
        partial=True,
    )

    assert serializer.is_valid(), serializer.errors
    assert 'available_transitions' not in serializer.validated_data


def test_analyst_can_confirm_new_finding_and_version_increases():
    finding = FindingFactory(status=Finding.Status.NEW)
    analyst = role_user(finding, Membership.Role.ANALYST)

    response = transition(
        authenticated_client(analyst),
        finding,
        Finding.Status.CONFIRMED,
    )

    finding.refresh_from_db()
    assert response.status_code == 200
    assert finding.status == Finding.Status.CONFIRMED
    assert finding.version == 2
    event = AuditEvent.objects.get(action='finding.status_changed')
    assert event.old_values['status'] == Finding.Status.NEW
    assert event.new_values['status'] == Finding.Status.CONFIRMED
    assert event.actor == analyst


def test_new_to_closed_is_rejected():
    finding = FindingFactory(status=Finding.Status.NEW)

    response = transition(
        authenticated_client(finding.project.created_by),
        finding,
        Finding.Status.CLOSED,
    )

    assert response.status_code == 400
    finding.refresh_from_db()
    assert finding.status == Finding.Status.NEW
    assert finding.version == 1


def test_developer_cannot_close_confirmed_finding():
    finding = FindingFactory(status=Finding.Status.CONFIRMED)
    developer = role_user(finding, Membership.Role.DEVELOPER)

    response = transition(
        authenticated_client(developer),
        finding,
        Finding.Status.CLOSED,
    )

    assert response.status_code == 400
    finding.refresh_from_db()
    assert finding.status == Finding.Status.CONFIRMED


def test_developer_starts_only_finding_assigned_to_them():
    finding = FindingFactory(status=Finding.Status.ASSIGNED)
    developer = role_user(finding, Membership.Role.DEVELOPER)
    Finding.objects.filter(pk=finding.pk).update(assigned_to=developer)
    finding.refresh_from_db()

    response = transition(
        authenticated_client(developer),
        finding,
        Finding.Status.IN_PROGRESS,
    )

    assert response.status_code == 200
    finding.refresh_from_db()
    assert finding.status == Finding.Status.IN_PROGRESS


def test_other_developer_cannot_change_assigned_finding():
    finding = FindingFactory(status=Finding.Status.ASSIGNED)
    assigned = role_user(finding, Membership.Role.DEVELOPER)
    other = role_user(finding, Membership.Role.DEVELOPER)
    Finding.objects.filter(pk=finding.pk).update(assigned_to=assigned)
    finding.refresh_from_db()

    response = transition(
        authenticated_client(other),
        finding,
        Finding.Status.IN_PROGRESS,
    )

    assert response.status_code == 403


def test_fixed_requires_reason_or_comment():
    finding = FindingFactory(status=Finding.Status.IN_PROGRESS)
    developer = role_user(finding, Membership.Role.DEVELOPER)
    Finding.objects.filter(pk=finding.pk).update(assigned_to=developer)
    finding.refresh_from_db()
    client = authenticated_client(developer)

    rejected = transition(client, finding, Finding.Status.FIXED)
    FindingCommentFactory(finding=finding, author=developer)
    accepted = transition(client, finding, Finding.Status.FIXED)

    assert rejected.status_code == 400
    assert accepted.status_code == 200
    finding.refresh_from_db()
    assert finding.status == Finding.Status.FIXED


def test_analyst_verifies_and_closes_finding():
    finding = FindingFactory(status=Finding.Status.FIXED, resolution_reason='Patched')
    analyst = role_user(finding, Membership.Role.ANALYST)
    client = authenticated_client(analyst)

    verify_response = transition(
        client,
        finding,
        Finding.Status.VERIFICATION,
    )
    finding.refresh_from_db()
    close_response = transition(client, finding, Finding.Status.CLOSED)

    assert verify_response.status_code == 200
    assert close_response.status_code == 200
    finding.refresh_from_db()
    assert finding.status == Finding.Status.CLOSED
    assert finding.version == 3


def test_false_positive_requires_reason():
    finding = FindingFactory(status=Finding.Status.NEW)
    analyst = role_user(finding, Membership.Role.ANALYST)

    rejected = transition(
        authenticated_client(analyst),
        finding,
        Finding.Status.FALSE_POSITIVE,
    )
    accepted = transition(
        authenticated_client(analyst),
        finding,
        Finding.Status.FALSE_POSITIVE,
        resolution_reason='Scanner false positive',
    )

    assert rejected.status_code == 400
    assert accepted.status_code == 200


def test_accepted_risk_requires_reason_and_future_expiration():
    finding = FindingFactory(status=Finding.Status.CONFIRMED)
    analyst = role_user(finding, Membership.Role.ANALYST)
    client = authenticated_client(analyst)

    missing_reason = transition(
        client,
        finding,
        Finding.Status.ACCEPTED_RISK,
        accepted_risk_expires_at=timezone.now() + timedelta(days=1),
    )
    past_expiration = transition(
        client,
        finding,
        Finding.Status.ACCEPTED_RISK,
        resolution_reason='Temporary exception',
        accepted_risk_expires_at=timezone.now() - timedelta(minutes=1),
    )
    accepted = transition(
        client,
        finding,
        Finding.Status.ACCEPTED_RISK,
        resolution_reason='Temporary exception',
        accepted_risk_expires_at=timezone.now() + timedelta(days=30),
    )

    assert missing_reason.status_code == 400
    assert past_expiration.status_code == 400
    assert accepted.status_code == 200
    finding.refresh_from_db()
    assert finding.status == Finding.Status.ACCEPTED_RISK


def test_stale_version_returns_conflict():
    finding = FindingFactory(status=Finding.Status.NEW)
    analyst = role_user(finding, Membership.Role.ANALYST)
    client = authenticated_client(analyst)

    first = client.post(
        transition_url(finding),
        {'status': Finding.Status.CONFIRMED, 'version': 1},
        format='json',
    )
    stale = client.post(
        transition_url(finding),
        {'status': Finding.Status.FALSE_POSITIVE, 'version': 1, 'resolution_reason': 'x'},
        format='json',
    )

    assert first.status_code == 200
    assert stale.status_code == 409


@pytest.mark.parametrize(
    'role',
    [Membership.Role.OWNER, Membership.Role.SECURITY_MANAGER],
)
def test_manager_assigns_active_member_and_creates_audit(role):
    finding = FindingFactory(status=Finding.Status.CONFIRMED)
    actor = role_user(finding, role)
    assignee = role_user(finding, Membership.Role.DEVELOPER)

    response = authenticated_client(actor).post(
        assignment_url(finding),
        {'assigned_to_id': assignee.pk, 'version': finding.version},
        format='json',
    )

    assert response.status_code == 200
    finding.refresh_from_db()
    assert finding.assigned_to == assignee
    assert finding.status == Finding.Status.ASSIGNED
    assert AuditEvent.objects.filter(
        action='finding.assigned',
        actor=actor,
        object_id=finding.pk,
    ).exists()


def test_assignment_rejects_foreign_or_inactive_member():
    finding = FindingFactory(status=Finding.Status.CONFIRMED)
    owner = finding.project.created_by
    foreign_user = OrganizationFactory().created_by
    inactive_user = UserFactory()
    MembershipFactory(
        organization=finding.project.organization,
        user=inactive_user,
        role=Membership.Role.DEVELOPER,
        is_active=False,
    )
    client = authenticated_client(owner)

    foreign_response = client.post(
        assignment_url(finding),
        {'assigned_to_id': foreign_user.pk, 'version': finding.version},
        format='json',
    )
    inactive_response = client.post(
        assignment_url(finding),
        {'assigned_to_id': inactive_user.pk, 'version': finding.version},
        format='json',
    )

    assert foreign_response.status_code == 400
    assert inactive_response.status_code == 400
    finding.refresh_from_db()
    assert finding.assigned_to is None


def test_manager_updates_deadline_and_overdue_filter():
    finding = FindingFactory(status=Finding.Status.CONFIRMED)
    overdue_at = timezone.now() - timedelta(days=1)
    client = authenticated_client(finding.project.created_by)

    response = client.patch(
        deadline_url(finding),
        {'due_at': overdue_at, 'version': finding.version},
        format='json',
    )
    list_response = client.get(
        reverse(
            'finding-list',
            kwargs={
                'organization_id': finding.project.organization_id,
                'project_id': finding.project_id,
            },
        ),
        {'overdue': 'true'},
    )

    assert response.status_code == 200
    assert [item['id'] for item in list_response.data] == [str(finding.pk)]
    assert AuditEvent.objects.filter(action='finding.deadline_changed').exists()
