from django.db import transaction
from django.utils import timezone

from auditlog.services import record_audit_event
from organizations.access import get_active_membership
from organizations.models import Membership

from .exceptions import (
    FindingPermissionDeniedError,
    FindingValidationError,
    FindingVersionConflictError,
)
from .models import Finding, FindingComment, RemediationTask

MANAGER_ROLES = (Membership.Role.OWNER, Membership.Role.SECURITY_MANAGER)
COMMENT_ROLES = (
    Membership.Role.OWNER,
    Membership.Role.SECURITY_MANAGER,
    Membership.Role.ANALYST,
    Membership.Role.DEVELOPER,
)
ALLOWED_TRANSITIONS = frozenset(
    {
        (Finding.Status.NEW, Finding.Status.CONFIRMED),
        (Finding.Status.CONFIRMED, Finding.Status.ASSIGNED),
        (Finding.Status.ASSIGNED, Finding.Status.IN_PROGRESS),
        (Finding.Status.IN_PROGRESS, Finding.Status.FIXED),
        (Finding.Status.FIXED, Finding.Status.VERIFICATION),
        (Finding.Status.VERIFICATION, Finding.Status.CLOSED),
        (Finding.Status.NEW, Finding.Status.FALSE_POSITIVE),
        (Finding.Status.CONFIRMED, Finding.Status.FALSE_POSITIVE),
        (Finding.Status.NEW, Finding.Status.ACCEPTED_RISK),
        (Finding.Status.CONFIRMED, Finding.Status.ACCEPTED_RISK),
        (Finding.Status.ASSIGNED, Finding.Status.ACCEPTED_RISK),
        (Finding.Status.CLOSED, Finding.Status.REOPENED),
        (Finding.Status.FIXED, Finding.Status.REOPENED),
        (Finding.Status.VERIFICATION, Finding.Status.REOPENED),
        (Finding.Status.REOPENED, Finding.Status.ASSIGNED),
        (Finding.Status.REOPENED, Finding.Status.IN_PROGRESS),
    }
)
ANALYST_TRANSITIONS = frozenset(
    {
        (Finding.Status.NEW, Finding.Status.CONFIRMED),
        (Finding.Status.NEW, Finding.Status.FALSE_POSITIVE),
        (Finding.Status.CONFIRMED, Finding.Status.FALSE_POSITIVE),
        (Finding.Status.NEW, Finding.Status.ACCEPTED_RISK),
        (Finding.Status.CONFIRMED, Finding.Status.ACCEPTED_RISK),
        (Finding.Status.ASSIGNED, Finding.Status.ACCEPTED_RISK),
        (Finding.Status.FIXED, Finding.Status.VERIFICATION),
        (Finding.Status.VERIFICATION, Finding.Status.CLOSED),
        (Finding.Status.CLOSED, Finding.Status.REOPENED),
        (Finding.Status.FIXED, Finding.Status.REOPENED),
        (Finding.Status.VERIFICATION, Finding.Status.REOPENED),
    }
)
DEVELOPER_TRANSITIONS = frozenset(
    {
        (Finding.Status.ASSIGNED, Finding.Status.IN_PROGRESS),
        (Finding.Status.IN_PROGRESS, Finding.Status.FIXED),
    }
)


def available_finding_transitions(*, finding: Finding, actor) -> list[str]:
    """Return transitions the current actor may submit for this finding."""
    membership = get_active_membership(
        organization=finding.project.organization,
        user=actor,
    )
    if membership is None:
        return []

    available = []
    for target_status in Finding.Status.values:
        if (finding.status, target_status) not in ALLOWED_TRANSITIONS:
            continue
        if target_status == Finding.Status.ASSIGNED and finding.assigned_to_id is None:
            continue
        try:
            _require_transition_permission(
                finding=finding,
                membership=membership,
                actor=actor,
                target_status=target_status,
            )
        except FindingPermissionDeniedError:
            continue
        available.append(target_status)
    return available


def _lock_finding(finding: Finding) -> Finding:
    return (
        Finding.objects.select_for_update(of=('self',))
        .select_related('project__organization', 'assigned_to')
        .get(pk=finding.pk)
    )


def _membership(*, finding: Finding, actor) -> Membership:
    membership = get_active_membership(
        organization=finding.project.organization,
        user=actor,
        for_update=True,
    )
    if membership is None:
        raise FindingPermissionDeniedError(
            'An active organization membership is required.'
        )
    return membership


def _check_version(*, finding: Finding, expected_version: int) -> None:
    if finding.version != expected_version:
        raise FindingVersionConflictError(
            'The finding version does not match the current database version.'
        )


def _require_manager(membership: Membership) -> None:
    if membership.role not in MANAGER_ROLES:
        raise FindingPermissionDeniedError(
            'Only an owner or security manager can perform this operation.'
        )


def _require_transition_permission(
    *,
    finding: Finding,
    membership: Membership,
    actor,
    target_status: str,
) -> None:
    transition = (finding.status, target_status)
    if membership.role in MANAGER_ROLES:
        return
    if membership.role == Membership.Role.ANALYST and transition in ANALYST_TRANSITIONS:
        return
    if (
        membership.role == Membership.Role.DEVELOPER
        and transition in DEVELOPER_TRANSITIONS
        and finding.assigned_to_id == actor.pk
    ):
        return
    raise FindingPermissionDeniedError(
        'The active membership role cannot perform this transition.'
    )


def _active_assignee(*, finding: Finding, assigned_to_id):
    membership = (
        Membership.objects.select_for_update()
        .select_related('user')
        .filter(
            organization=finding.project.organization,
            user_id=assigned_to_id,
            is_active=True,
        )
        .first()
    )
    if membership is None:
        raise FindingValidationError(
            'The assignee must be an active member of the finding organization.'
        )
    return membership.user


def _audit_status_change(
    *,
    finding: Finding,
    actor,
    old_status: str,
    old_version: int,
    metadata: dict | None = None,
) -> None:
    record_audit_event(
        organization=finding.project.organization,
        actor=actor,
        action='finding.status_changed',
        object_type='finding',
        object_id=finding.pk,
        old_values={'status': old_status, 'version': old_version},
        new_values={'status': finding.status, 'version': finding.version},
        metadata=metadata,
    )


def _calculate_sla_deadline_if_needed(*, finding: Finding, actor) -> None:
    if finding.status not in {Finding.Status.CONFIRMED, Finding.Status.ASSIGNED}:
        return
    # Local import keeps the workflow module independent while Django loads apps.
    from notifications.services import calculate_finding_due_at

    calculate_finding_due_at(finding=finding, actor=actor, lock=False)


def _create_comment_locked(
    *,
    finding: Finding,
    author,
    body: str,
    is_system: bool = False,
) -> FindingComment:
    normalized_body = body.strip()
    if not normalized_body:
        raise FindingValidationError('Comment body cannot be empty.')
    if len(normalized_body) > 5000:
        raise FindingValidationError('Comment body exceeds 5000 characters.')
    comment = FindingComment.objects.create(
        finding=finding,
        author=author,
        body=normalized_body,
        is_system=is_system,
    )
    record_audit_event(
        organization=finding.project.organization,
        actor=author,
        action='finding.comment_created',
        object_type='finding_comment',
        object_id=comment.pk,
        new_values={
            'finding_id': finding.pk,
            'author_id': author.pk,
            'is_system': is_system,
        },
    )
    return comment


def _transition_locked(
    *,
    finding: Finding,
    actor,
    membership: Membership,
    target_status: str,
    resolution_reason: str = '',
    accepted_risk_expires_at=None,
    comment: str = '',
) -> Finding:
    transition = (finding.status, target_status)
    if transition not in ALLOWED_TRANSITIONS:
        raise FindingValidationError(
            f'Transition {finding.status} -> {target_status} is not allowed.'
        )
    _require_transition_permission(
        finding=finding,
        membership=membership,
        actor=actor,
        target_status=target_status,
    )

    normalized_reason = resolution_reason.strip()
    normalized_comment = comment.strip()
    if target_status == Finding.Status.FALSE_POSITIVE and not normalized_reason:
        raise FindingValidationError('FALSE_POSITIVE requires a resolution reason.')
    if target_status == Finding.Status.ACCEPTED_RISK:
        if not normalized_reason:
            raise FindingValidationError('ACCEPTED_RISK requires a resolution reason.')
        if (
            accepted_risk_expires_at is None
            or accepted_risk_expires_at <= timezone.now()
        ):
            raise FindingValidationError(
                'ACCEPTED_RISK requires a future expiration date.'
            )
    if target_status == Finding.Status.FIXED:
        has_comment = bool(normalized_comment) or finding.comments.exists()
        if not normalized_reason and not has_comment:
            raise FindingValidationError(
                'FIXED requires a resolution reason or finding comment.'
            )
    if target_status == Finding.Status.ASSIGNED and finding.assigned_to_id is None:
        raise FindingValidationError('ASSIGNED requires an assignee.')

    old_status = finding.status
    old_version = finding.version
    finding.status = target_status
    finding.version += 1
    update_fields = ['status', 'version', 'updated_at']

    if target_status in {
        Finding.Status.FALSE_POSITIVE,
        Finding.Status.ACCEPTED_RISK,
        Finding.Status.FIXED,
    }:
        finding.resolution_reason = normalized_reason
        update_fields.append('resolution_reason')
    if target_status == Finding.Status.ACCEPTED_RISK:
        finding.accepted_risk_expires_at = accepted_risk_expires_at
        update_fields.append('accepted_risk_expires_at')
    if target_status == Finding.Status.REOPENED:
        finding.resolution_reason = ''
        finding.accepted_risk_expires_at = None
        finding.is_active = True
        update_fields.extend(
            ('resolution_reason', 'accepted_risk_expires_at', 'is_active')
        )

    finding.save(update_fields=update_fields)
    _calculate_sla_deadline_if_needed(finding=finding, actor=actor)
    if normalized_comment:
        _create_comment_locked(
            finding=finding,
            author=actor,
            body=normalized_comment,
        )
    _audit_status_change(
        finding=finding,
        actor=actor,
        old_status=old_status,
        old_version=old_version,
    )
    return finding


@transaction.atomic
def transition_finding(
    *,
    finding: Finding,
    actor,
    target_status: str,
    expected_version: int,
    resolution_reason: str = '',
    accepted_risk_expires_at=None,
    comment: str = '',
) -> Finding:
    locked_finding = _lock_finding(finding)
    membership = _membership(finding=locked_finding, actor=actor)
    _check_version(finding=locked_finding, expected_version=expected_version)
    return _transition_locked(
        finding=locked_finding,
        actor=actor,
        membership=membership,
        target_status=target_status,
        resolution_reason=resolution_reason,
        accepted_risk_expires_at=accepted_risk_expires_at,
        comment=comment,
    )


@transaction.atomic
def assign_finding(
    *,
    finding: Finding,
    actor,
    assigned_to_id,
    expected_version: int,
) -> Finding:
    locked_finding = _lock_finding(finding)
    membership = _membership(finding=locked_finding, actor=actor)
    _require_manager(membership)
    _check_version(finding=locked_finding, expected_version=expected_version)
    if locked_finding.status not in {
        Finding.Status.CONFIRMED,
        Finding.Status.REOPENED,
        Finding.Status.ASSIGNED,
        Finding.Status.IN_PROGRESS,
    }:
        raise FindingValidationError(
            'This finding cannot be assigned in its current status.'
        )

    assignee = _active_assignee(
        finding=locked_finding,
        assigned_to_id=assigned_to_id,
    )
    old_assigned_to_id = locked_finding.assigned_to_id
    old_status = locked_finding.status
    old_version = locked_finding.version
    locked_finding.assigned_to = assignee
    if locked_finding.status in {Finding.Status.CONFIRMED, Finding.Status.REOPENED}:
        locked_finding.status = Finding.Status.ASSIGNED
    locked_finding.version += 1
    locked_finding.save(
        update_fields=('assigned_to', 'status', 'version', 'updated_at')
    )
    _calculate_sla_deadline_if_needed(finding=locked_finding, actor=actor)
    record_audit_event(
        organization=locked_finding.project.organization,
        actor=actor,
        action='finding.assigned',
        object_type='finding',
        object_id=locked_finding.pk,
        old_values={'assigned_to_id': old_assigned_to_id, 'version': old_version},
        new_values={'assigned_to_id': assignee.pk, 'version': locked_finding.version},
    )
    if old_status != locked_finding.status:
        _audit_status_change(
            finding=locked_finding,
            actor=actor,
            old_status=old_status,
            old_version=old_version,
        )
    return locked_finding


@transaction.atomic
def update_finding_deadline(
    *,
    finding: Finding,
    actor,
    due_at,
    expected_version: int,
) -> Finding:
    locked_finding = _lock_finding(finding)
    membership = _membership(finding=locked_finding, actor=actor)
    _require_manager(membership)
    _check_version(finding=locked_finding, expected_version=expected_version)
    old_due_at = locked_finding.due_at
    old_version = locked_finding.version
    locked_finding.due_at = due_at
    locked_finding.version += 1
    locked_finding.save(update_fields=('due_at', 'version', 'updated_at'))
    record_audit_event(
        organization=locked_finding.project.organization,
        actor=actor,
        action='finding.deadline_changed',
        object_type='finding',
        object_id=locked_finding.pk,
        old_values={'due_at': old_due_at, 'version': old_version},
        new_values={'due_at': due_at, 'version': locked_finding.version},
    )
    return locked_finding


@transaction.atomic
def create_finding_comment(*, finding: Finding, actor, body: str) -> FindingComment:
    locked_finding = _lock_finding(finding)
    membership = _membership(finding=locked_finding, actor=actor)
    if membership.role not in COMMENT_ROLES:
        raise FindingPermissionDeniedError(
            'The active membership role cannot create comments.'
        )
    return _create_comment_locked(
        finding=locked_finding,
        author=actor,
        body=body,
    )


@transaction.atomic
def create_remediation_task(
    *,
    finding: Finding,
    actor,
    assigned_to_id,
    title: str,
    description: str = '',
    due_at=None,
    expected_version: int,
) -> RemediationTask:
    locked_finding = _lock_finding(finding)
    membership = _membership(finding=locked_finding, actor=actor)
    _require_manager(membership)
    _check_version(finding=locked_finding, expected_version=expected_version)
    if locked_finding.status not in {
        Finding.Status.CONFIRMED,
        Finding.Status.REOPENED,
        Finding.Status.ASSIGNED,
    }:
        raise FindingValidationError(
            'A remediation task cannot be created in the current finding status.'
        )
    if locked_finding.remediation_tasks.filter(
        status__in=(RemediationTask.Status.OPEN, RemediationTask.Status.IN_PROGRESS)
    ).exists():
        raise FindingValidationError(
            'The finding already has an active remediation task.'
        )
    normalized_title = title.strip()
    if not normalized_title:
        raise FindingValidationError('Remediation task title cannot be empty.')
    assignee = _active_assignee(
        finding=locked_finding,
        assigned_to_id=assigned_to_id,
    )

    old_assigned_to_id = locked_finding.assigned_to_id
    old_status = locked_finding.status
    old_version = locked_finding.version
    locked_finding.assigned_to = assignee
    locked_finding.status = Finding.Status.ASSIGNED
    locked_finding.version += 1
    locked_finding.save(
        update_fields=('assigned_to', 'status', 'version', 'updated_at')
    )
    _calculate_sla_deadline_if_needed(finding=locked_finding, actor=actor)
    task = RemediationTask.objects.create(
        finding=locked_finding,
        assigned_to=assignee,
        title=normalized_title,
        description=description,
        due_at=due_at,
        created_by=actor,
    )
    record_audit_event(
        organization=locked_finding.project.organization,
        actor=actor,
        action='finding.assigned',
        object_type='finding',
        object_id=locked_finding.pk,
        old_values={'assigned_to_id': old_assigned_to_id, 'version': old_version},
        new_values={'assigned_to_id': assignee.pk, 'version': locked_finding.version},
        metadata={'remediation_task_id': task.pk},
    )
    if old_status != locked_finding.status:
        _audit_status_change(
            finding=locked_finding,
            actor=actor,
            old_status=old_status,
            old_version=old_version,
            metadata={'remediation_task_id': task.pk},
        )
    record_audit_event(
        organization=locked_finding.project.organization,
        actor=actor,
        action='remediation.created',
        object_type='remediation_task',
        object_id=task.pk,
        new_values={
            'finding_id': locked_finding.pk,
            'assigned_to_id': assignee.pk,
            'status': task.status,
            'due_at': due_at,
        },
    )
    return task


def _lock_task(*, finding: Finding, task: RemediationTask) -> RemediationTask:
    return (
        RemediationTask.objects.select_for_update()
        .select_related('assigned_to', 'finding')
        .get(pk=task.pk, finding=finding)
    )


def _require_task_worker(*, membership: Membership, task: RemediationTask, actor) -> None:
    if membership.role in MANAGER_ROLES:
        return
    if (
        membership.role == Membership.Role.DEVELOPER
        and task.assigned_to_id == actor.pk
        and task.finding.assigned_to_id == actor.pk
    ):
        return
    raise FindingPermissionDeniedError(
        'Only a manager or the assigned developer can work on this task.'
    )


@transaction.atomic
def start_remediation_task(
    *,
    task: RemediationTask,
    actor,
    expected_version: int,
) -> RemediationTask:
    locked_finding = _lock_finding(task.finding)
    locked_task = _lock_task(finding=locked_finding, task=task)
    membership = _membership(finding=locked_finding, actor=actor)
    _require_task_worker(membership=membership, task=locked_task, actor=actor)
    _check_version(finding=locked_finding, expected_version=expected_version)
    if locked_task.status != RemediationTask.Status.OPEN:
        raise FindingValidationError('Only an OPEN remediation task can be started.')
    if locked_finding.status != Finding.Status.ASSIGNED:
        raise FindingValidationError('The finding must be ASSIGNED before task start.')

    _transition_locked(
        finding=locked_finding,
        actor=actor,
        membership=membership,
        target_status=Finding.Status.IN_PROGRESS,
    )
    locked_task.status = RemediationTask.Status.IN_PROGRESS
    locked_task.save(update_fields=('status', 'updated_at'))
    record_audit_event(
        organization=locked_finding.project.organization,
        actor=actor,
        action='remediation.started',
        object_type='remediation_task',
        object_id=locked_task.pk,
        old_values={'status': RemediationTask.Status.OPEN},
        new_values={'status': locked_task.status},
    )
    return locked_task


@transaction.atomic
def complete_remediation_task(
    *,
    task: RemediationTask,
    actor,
    expected_version: int,
    resolution_reason: str = '',
    comment: str = '',
) -> RemediationTask:
    locked_finding = _lock_finding(task.finding)
    locked_task = _lock_task(finding=locked_finding, task=task)
    membership = _membership(finding=locked_finding, actor=actor)
    _require_task_worker(membership=membership, task=locked_task, actor=actor)
    _check_version(finding=locked_finding, expected_version=expected_version)
    if locked_task.status != RemediationTask.Status.IN_PROGRESS:
        raise FindingValidationError(
            'Only an IN_PROGRESS remediation task can be completed.'
        )
    if locked_finding.status != Finding.Status.IN_PROGRESS:
        raise FindingValidationError(
            'The finding must be IN_PROGRESS before task completion.'
        )

    _transition_locked(
        finding=locked_finding,
        actor=actor,
        membership=membership,
        target_status=Finding.Status.FIXED,
        resolution_reason=resolution_reason,
        comment=comment,
    )
    locked_task.status = RemediationTask.Status.DONE
    locked_task.completed_at = timezone.now()
    locked_task.save(update_fields=('status', 'completed_at', 'updated_at'))
    record_audit_event(
        organization=locked_finding.project.organization,
        actor=actor,
        action='remediation.completed',
        object_type='remediation_task',
        object_id=locked_task.pk,
        old_values={'status': RemediationTask.Status.IN_PROGRESS},
        new_values={
            'status': locked_task.status,
            'completed_at': locked_task.completed_at,
        },
    )
    return locked_task


@transaction.atomic
def cancel_remediation_task(
    *,
    task: RemediationTask,
    actor,
    expected_version: int,
) -> RemediationTask:
    locked_finding = _lock_finding(task.finding)
    locked_task = _lock_task(finding=locked_finding, task=task)
    membership = _membership(finding=locked_finding, actor=actor)
    _require_manager(membership)
    _check_version(finding=locked_finding, expected_version=expected_version)
    if locked_task.status not in {
        RemediationTask.Status.OPEN,
        RemediationTask.Status.IN_PROGRESS,
    }:
        raise FindingValidationError('Only an active remediation task can be cancelled.')
    old_status = locked_task.status
    locked_task.status = RemediationTask.Status.CANCELLED
    locked_task.save(update_fields=('status', 'updated_at'))
    record_audit_event(
        organization=locked_finding.project.organization,
        actor=actor,
        action='remediation.cancelled',
        object_type='remediation_task',
        object_id=locked_task.pk,
        old_values={'status': old_status},
        new_values={'status': locked_task.status},
    )
    return locked_task
