from unittest.mock import patch

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from auditlog.models import AuditEvent
from findings.models import Finding, FindingComment, RemediationTask
from findings.services import transition_finding
from organizations.models import Membership
from tests.factories import (
    FindingFactory,
    MembershipFactory,
    RemediationTaskFactory,
    UserFactory,
)

pytestmark = pytest.mark.django_db


def authenticated_client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def add_member(finding, role):
    user = UserFactory()
    MembershipFactory(
        organization=finding.project.organization,
        user=user,
        role=role,
    )
    return user


def task_list_url(finding):
    return reverse(
        'remediation-task-list',
        kwargs={
            'organization_id': finding.project.organization_id,
            'project_id': finding.project_id,
            'finding_id': finding.pk,
        },
    )


def task_action_url(finding, task, action):
    return reverse(
        f'remediation-task-{action}',
        kwargs={
            'organization_id': finding.project.organization_id,
            'project_id': finding.project_id,
            'finding_id': finding.pk,
            'task_id': task.pk,
        },
    )


def comment_list_url(finding):
    return reverse(
        'finding-comment-list',
        kwargs={
            'organization_id': finding.project.organization_id,
            'project_id': finding.project_id,
            'finding_id': finding.pk,
        },
    )


def create_task(client, finding, assignee, **overrides):
    payload = {
        'assigned_to_id': assignee.pk,
        'title': 'Patch the affected service',
        'description': 'Upgrade and restart safely.',
        'version': finding.version,
    }
    payload.update(overrides)
    return client.post(task_list_url(finding), payload, format='json')


def test_create_task_assigns_finding_and_prevents_second_active_task():
    finding = FindingFactory(status=Finding.Status.CONFIRMED)
    developer = add_member(finding, Membership.Role.DEVELOPER)
    owner_client = authenticated_client(finding.project.created_by)

    first = create_task(owner_client, finding, developer)
    finding.refresh_from_db()
    second = create_task(owner_client, finding, developer)

    assert first.status_code == 201
    assert second.status_code == 400
    assert finding.status == Finding.Status.ASSIGNED
    assert finding.assigned_to == developer
    assert finding.version == 2
    assert RemediationTask.objects.filter(finding=finding).count() == 1
    assert AuditEvent.objects.filter(action='remediation.created').exists()


def test_assigned_developer_starts_and_completes_task():
    finding = FindingFactory(status=Finding.Status.CONFIRMED)
    developer = add_member(finding, Membership.Role.DEVELOPER)
    owner_client = authenticated_client(finding.project.created_by)
    create_response = create_task(owner_client, finding, developer)
    task = RemediationTask.objects.get(pk=create_response.data['id'])
    finding.refresh_from_db()
    developer_client = authenticated_client(developer)

    start = developer_client.post(
        task_action_url(finding, task, 'start'),
        {'version': finding.version},
        format='json',
    )
    finding.refresh_from_db()
    complete = developer_client.post(
        task_action_url(finding, task, 'complete'),
        {'version': finding.version, 'resolution_reason': 'Package upgraded.'},
        format='json',
    )

    assert start.status_code == 200
    assert complete.status_code == 200
    finding.refresh_from_db()
    task.refresh_from_db()
    assert finding.status == Finding.Status.FIXED
    assert finding.version == 4
    assert task.status == RemediationTask.Status.DONE
    assert task.completed_at is not None
    assert AuditEvent.objects.filter(action='remediation.started').exists()
    assert AuditEvent.objects.filter(action='remediation.completed').exists()


def test_cancel_task_does_not_close_or_increment_finding():
    finding = FindingFactory(status=Finding.Status.CONFIRMED)
    developer = add_member(finding, Membership.Role.DEVELOPER)
    owner_client = authenticated_client(finding.project.created_by)
    create_response = create_task(owner_client, finding, developer)
    task = RemediationTask.objects.get(pk=create_response.data['id'])
    finding.refresh_from_db()
    version_before_cancel = finding.version

    response = owner_client.post(
        task_action_url(finding, task, 'cancel'),
        {'version': finding.version},
        format='json',
    )

    assert response.status_code == 200
    finding.refresh_from_db()
    task.refresh_from_db()
    assert task.status == RemediationTask.Status.CANCELLED
    assert finding.status == Finding.Status.ASSIGNED
    assert finding.version == version_before_cancel


def test_foreign_task_id_returns_not_found():
    finding = FindingFactory(status=Finding.Status.CONFIRMED)
    other_finding = FindingFactory(asset=finding.asset, project=finding.project)
    foreign_task = RemediationTaskFactory(finding=other_finding)

    response = authenticated_client(finding.project.created_by).get(
        reverse(
            'remediation-task-detail',
            kwargs={
                'organization_id': finding.project.organization_id,
                'project_id': finding.project_id,
                'finding_id': finding.pk,
                'task_id': foreign_task.pk,
            },
        )
    )

    assert response.status_code == 404


def test_other_developer_cannot_start_task():
    finding = FindingFactory(status=Finding.Status.CONFIRMED)
    assigned = add_member(finding, Membership.Role.DEVELOPER)
    other = add_member(finding, Membership.Role.DEVELOPER)
    create_response = create_task(
        authenticated_client(finding.project.created_by),
        finding,
        assigned,
    )
    task = RemediationTask.objects.get(pk=create_response.data['id'])
    finding.refresh_from_db()

    response = authenticated_client(other).post(
        task_action_url(finding, task, 'start'),
        {'version': finding.version},
        format='json',
    )

    assert response.status_code == 403


@pytest.mark.parametrize(
    'role',
    [
        Membership.Role.OWNER,
        Membership.Role.SECURITY_MANAGER,
        Membership.Role.ANALYST,
        Membership.Role.DEVELOPER,
    ],
)
def test_allowed_role_creates_comment_and_audit(role):
    finding = FindingFactory()
    actor = (
        finding.project.created_by
        if role == Membership.Role.OWNER
        else add_member(finding, role)
    )

    response = authenticated_client(actor).post(
        comment_list_url(finding),
        {'body': 'Validated remediation context.'},
        format='json',
    )

    assert response.status_code == 201
    comment = FindingComment.objects.get(pk=response.data['id'])
    assert comment.author == actor
    assert comment.is_system is False
    assert AuditEvent.objects.filter(
        action='finding.comment_created',
        object_id=comment.pk,
    ).exists()


def test_viewer_cannot_comment_but_can_read_comments():
    finding = FindingFactory()
    viewer = add_member(finding, Membership.Role.VIEWER)
    FindingComment.objects.create(
        finding=finding,
        author=finding.project.created_by,
        body='Existing comment',
    )
    client = authenticated_client(viewer)

    create_response = client.post(
        comment_list_url(finding),
        {'body': 'Not allowed'},
        format='json',
    )
    list_response = client.get(comment_list_url(finding))

    assert create_response.status_code == 403
    assert list_response.status_code == 200
    assert len(list_response.data) == 1


def test_empty_or_system_comment_is_rejected():
    finding = FindingFactory()
    client = authenticated_client(finding.project.created_by)

    empty = client.post(comment_list_url(finding), {'body': '   '}, format='json')
    system = client.post(
        comment_list_url(finding),
        {'body': 'Forged system note', 'is_system': True},
        format='json',
    )

    assert empty.status_code == 400
    assert system.status_code == 400
    assert not FindingComment.objects.filter(finding=finding).exists()


def test_foreign_finding_comment_url_returns_not_found():
    finding = FindingFactory()
    foreign = FindingFactory()
    client = authenticated_client(finding.project.created_by)
    url = reverse(
        'finding-comment-list',
        kwargs={
            'organization_id': finding.project.organization_id,
            'project_id': finding.project_id,
            'finding_id': foreign.pk,
        },
    )

    response = client.post(url, {'body': 'Tenant spoof'}, format='json')

    assert response.status_code == 404


def test_audit_failure_rolls_back_status_change():
    finding = FindingFactory(status=Finding.Status.NEW)
    analyst = add_member(finding, Membership.Role.ANALYST)

    with patch(
        'findings.workflow.record_audit_event',
        side_effect=RuntimeError('audit unavailable'),
    ):
        with pytest.raises(RuntimeError, match='audit unavailable'):
            transition_finding(
                finding=finding,
                actor=analyst,
                target_status=Finding.Status.CONFIRMED,
                expected_version=finding.version,
            )

    finding.refresh_from_db()
    assert finding.status == Finding.Status.NEW
    assert finding.version == 1
