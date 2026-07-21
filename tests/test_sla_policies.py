from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from auditlog.models import AuditEvent
from findings.models import Finding
from findings.services import transition_finding
from notifications.models import SlaPolicy
from organizations.models import Membership
from tests.factories import (
    FindingFactory,
    MembershipFactory,
    OrganizationFactory,
    SlaPolicyFactory,
    UserFactory,
)

pytestmark = pytest.mark.django_db


def client_for(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def list_url(organization):
    return reverse('sla-policy-list', kwargs={'organization_id': organization.pk})


def detail_url(policy):
    return reverse(
        'sla-policy-detail',
        kwargs={
            'organization_id': policy.organization_id,
            'policy_id': policy.pk,
        },
    )


def add_member(organization, role, *, is_active=True):
    user = UserFactory()
    MembershipFactory(
        organization=organization,
        user=user,
        role=role,
        is_active=is_active,
    )
    return user


@pytest.mark.parametrize(
    'role',
    [Membership.Role.OWNER, Membership.Role.SECURITY_MANAGER],
)
def test_owner_and_security_manager_can_create_policy(role):
    organization = OrganizationFactory()
    actor = (
        organization.created_by
        if role == Membership.Role.OWNER
        else add_member(organization, role)
    )

    response = client_for(actor).post(
        list_url(organization),
        {'severity': 'HIGH', 'remediation_days': 5, 'warning_hours': 12},
        format='json',
    )

    assert response.status_code == 201
    assert SlaPolicy.objects.filter(
        organization=organization,
        severity='HIGH',
        is_active=True,
    ).exists()
    assert AuditEvent.objects.filter(action='sla_policy.created', actor=actor).exists()


@pytest.mark.parametrize('role', [Membership.Role.ANALYST, Membership.Role.VIEWER])
def test_analyst_and_viewer_cannot_create_policy(role):
    organization = OrganizationFactory()
    actor = add_member(organization, role)

    response = client_for(actor).post(
        list_url(organization),
        {'severity': 'HIGH', 'remediation_days': 5},
        format='json',
    )

    assert response.status_code == 403


def test_active_member_can_list_but_foreign_or_inactive_member_gets_404():
    organization = OrganizationFactory()
    policy = SlaPolicyFactory(organization=organization)
    viewer = add_member(organization, Membership.Role.VIEWER)
    foreign = UserFactory()
    inactive = add_member(organization, Membership.Role.VIEWER, is_active=False)

    allowed = client_for(viewer).get(list_url(organization))
    denied_foreign = client_for(foreign).get(list_url(organization))
    denied_inactive = client_for(inactive).get(list_url(organization))

    assert allowed.status_code == 200
    assert allowed.json()[0]['id'] == str(policy.pk)
    assert denied_foreign.status_code == 404
    assert denied_inactive.status_code == 404


def test_duplicate_policy_and_zero_days_are_rejected():
    organization = OrganizationFactory()
    SlaPolicyFactory(organization=organization, severity='HIGH')
    client = client_for(organization.created_by)

    duplicate = client.post(
        list_url(organization),
        {'severity': 'HIGH', 'remediation_days': 2},
        format='json',
    )
    invalid = client.post(
        list_url(organization),
        {'severity': 'LOW', 'remediation_days': 0},
        format='json',
    )

    assert duplicate.status_code == 400
    assert invalid.status_code == 400


def test_delete_soft_deactivates_policy():
    policy = SlaPolicyFactory()

    response = client_for(policy.organization.created_by).delete(detail_url(policy))

    policy.refresh_from_db()
    assert response.status_code == 204
    assert policy.is_active is False
    assert AuditEvent.objects.filter(
        action='sla_policy.deactivated',
        object_id=policy.pk,
    ).exists()


def test_confirmed_finding_gets_sla_deadline_and_audit_event():
    finding = FindingFactory(status=Finding.Status.NEW, severity=Finding.Severity.HIGH)
    SlaPolicyFactory(
        organization=finding.project.organization,
        severity=Finding.Severity.HIGH,
        remediation_days=3,
    )
    before = timezone.now()

    transition_finding(
        finding=finding,
        actor=finding.project.organization.created_by,
        target_status=Finding.Status.CONFIRMED,
        expected_version=finding.version,
    )

    finding.refresh_from_db()
    assert before + timedelta(days=3) <= finding.due_at
    assert finding.due_at <= timezone.now() + timedelta(days=3)
    assert AuditEvent.objects.filter(
        action='finding.deadline_calculated',
        object_id=finding.pk,
    ).exists()


def test_missing_policy_leaves_deadline_empty():
    finding = FindingFactory(status=Finding.Status.NEW)

    transition_finding(
        finding=finding,
        actor=finding.project.organization.created_by,
        target_status=Finding.Status.CONFIRMED,
        expected_version=finding.version,
    )

    finding.refresh_from_db()
    assert finding.due_at is None


def test_manual_deadline_is_not_overwritten():
    manual_due_at = timezone.now() + timedelta(days=30)
    finding = FindingFactory(status=Finding.Status.NEW, due_at=manual_due_at)
    SlaPolicyFactory(
        organization=finding.project.organization,
        severity=finding.severity,
        remediation_days=2,
    )

    transition_finding(
        finding=finding,
        actor=finding.project.organization.created_by,
        target_status=Finding.Status.CONFIRMED,
        expected_version=finding.version,
    )

    finding.refresh_from_db()
    assert finding.due_at == manual_due_at
    assert not AuditEvent.objects.filter(
        action='finding.deadline_calculated',
        object_id=finding.pk,
    ).exists()
