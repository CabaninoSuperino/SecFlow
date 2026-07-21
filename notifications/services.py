from collections import defaultdict
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from auditlog.services import record_audit_event, safe_audit_value
from findings.models import Finding
from organizations.access import active_membership_has_role
from organizations.models import Membership, Organization
from users.models import User

from .exceptions import (
    DuplicateSlaPolicyError,
    NotificationPermissionDeniedError,
    NotificationValidationError,
)
from .models import Notification, SlaPolicy

SLA_MANAGER_ROLES = (Membership.Role.OWNER, Membership.Role.SECURITY_MANAGER)
SLA_RECIPIENT_ROLES = (Membership.Role.OWNER, Membership.Role.SECURITY_MANAGER)
RISK_RECIPIENT_ROLES = (
    Membership.Role.OWNER,
    Membership.Role.SECURITY_MANAGER,
    Membership.Role.ANALYST,
)
TERMINAL_SLA_STATUSES = (
    Finding.Status.CLOSED,
    Finding.Status.FALSE_POSITIVE,
    Finding.Status.ACCEPTED_RISK,
)


def _lock_organization(organization: Organization) -> Organization:
    return Organization.objects.select_for_update().get(pk=organization.pk)


def _require_sla_manager(*, organization: Organization, actor: User) -> None:
    if not active_membership_has_role(
        organization=organization,
        user=actor,
        roles=SLA_MANAGER_ROLES,
        for_update=True,
    ):
        raise NotificationPermissionDeniedError(
            'Only an active owner or security manager can manage SLA policies.'
        )


def _validate_policy_values(
    *,
    severity: str,
    remediation_days: int,
    warning_hours: int,
) -> None:
    if severity not in SlaPolicy.Severity.values:
        raise NotificationValidationError('Unsupported SLA severity.')
    if remediation_days <= 0:
        raise NotificationValidationError('remediation_days must be greater than zero.')
    if warning_hours < 0:
        raise NotificationValidationError('warning_hours cannot be negative.')


@transaction.atomic
def create_sla_policy(
    *,
    organization: Organization,
    actor: User,
    severity: str,
    remediation_days: int,
    warning_hours: int = 24,
) -> SlaPolicy:
    locked_organization = _lock_organization(organization)
    _require_sla_manager(organization=locked_organization, actor=actor)
    _validate_policy_values(
        severity=severity,
        remediation_days=remediation_days,
        warning_hours=warning_hours,
    )
    try:
        with transaction.atomic():
            policy = SlaPolicy.objects.create(
                organization=locked_organization,
                severity=severity,
                remediation_days=remediation_days,
                warning_hours=warning_hours,
            )
    except IntegrityError as error:
        raise DuplicateSlaPolicyError(
            'An active SLA policy already exists for this severity.'
        ) from error
    record_audit_event(
        organization=locked_organization,
        actor=actor,
        action='sla_policy.created',
        object_type='sla_policy',
        object_id=policy.pk,
        new_values={
            'severity': severity,
            'remediation_days': remediation_days,
            'warning_hours': warning_hours,
            'is_active': True,
        },
    )
    return policy


@transaction.atomic
def update_sla_policy(
    *,
    policy: SlaPolicy,
    actor: User,
    **changes,
) -> SlaPolicy:
    locked_organization = _lock_organization(policy.organization)
    _require_sla_manager(organization=locked_organization, actor=actor)
    locked_policy = SlaPolicy.objects.select_for_update().get(
        pk=policy.pk,
        organization=locked_organization,
        is_active=True,
    )
    allowed_fields = {'severity', 'remediation_days', 'warning_hours'}
    if set(changes) - allowed_fields:
        raise NotificationValidationError('Unsupported SLA policy fields.')
    values = {
        'severity': changes.get('severity', locked_policy.severity),
        'remediation_days': changes.get(
            'remediation_days',
            locked_policy.remediation_days,
        ),
        'warning_hours': changes.get('warning_hours', locked_policy.warning_hours),
    }
    _validate_policy_values(**values)
    old_values = {
        'severity': locked_policy.severity,
        'remediation_days': locked_policy.remediation_days,
        'warning_hours': locked_policy.warning_hours,
    }
    for field, value in values.items():
        setattr(locked_policy, field, value)
    try:
        with transaction.atomic():
            locked_policy.save(update_fields=(*values.keys(), 'updated_at'))
    except IntegrityError as error:
        raise DuplicateSlaPolicyError(
            'An active SLA policy already exists for this severity.'
        ) from error
    record_audit_event(
        organization=locked_organization,
        actor=actor,
        action='sla_policy.updated',
        object_type='sla_policy',
        object_id=locked_policy.pk,
        old_values=old_values,
        new_values=values,
    )
    return locked_policy


@transaction.atomic
def deactivate_sla_policy(*, policy: SlaPolicy, actor: User) -> SlaPolicy:
    locked_organization = _lock_organization(policy.organization)
    _require_sla_manager(organization=locked_organization, actor=actor)
    locked_policy = SlaPolicy.objects.select_for_update().get(
        pk=policy.pk,
        organization=locked_organization,
        is_active=True,
    )
    locked_policy.is_active = False
    locked_policy.save(update_fields=('is_active', 'updated_at'))
    record_audit_event(
        organization=locked_organization,
        actor=actor,
        action='sla_policy.deactivated',
        object_type='sla_policy',
        object_id=locked_policy.pk,
        old_values={'is_active': True},
        new_values={'is_active': False},
    )
    return locked_policy


@transaction.atomic
def calculate_finding_due_at(
    *,
    finding: Finding,
    actor: User | None = None,
    calculated_at=None,
    lock: bool = True,
) -> Finding:
    target = finding
    if lock:
        target = (
            Finding.objects.select_for_update(of=('self',))
            .select_related('project__organization')
            .get(pk=finding.pk)
        )
    if target.due_at is not None:
        return target
    policy = SlaPolicy.objects.filter(
        organization=target.project.organization,
        severity=target.severity,
        is_active=True,
    ).first()
    if policy is None:
        return target
    now = calculated_at or timezone.now()
    target.due_at = now + timedelta(days=policy.remediation_days)
    target.save(update_fields=('due_at', 'updated_at'))
    record_audit_event(
        organization=target.project.organization,
        actor=actor,
        action='finding.deadline_calculated',
        object_type='finding',
        object_id=target.pk,
        old_values={'due_at': None},
        new_values={'due_at': target.due_at},
        metadata={'sla_policy_id': policy.pk},
    )
    return target


def _active_recipient_users(*, organization: Organization, roles) -> dict[int, User]:
    memberships = Membership.objects.filter(
        organization=organization,
        role__in=roles,
        is_active=True,
    ).select_related('user')
    return {membership.user_id: membership.user for membership in memberships}


def _sla_recipients(finding: Finding) -> list[User]:
    recipients = _active_recipient_users(
        organization=finding.project.organization,
        roles=SLA_RECIPIENT_ROLES,
    )
    if finding.assigned_to_id is not None:
        membership = Membership.objects.filter(
            organization=finding.project.organization,
            user_id=finding.assigned_to_id,
            is_active=True,
        ).select_related('user').first()
        if membership is not None:
            recipients[membership.user_id] = membership.user
    return list(recipients.values())


def _risk_recipients(finding: Finding) -> list[User]:
    return list(
        _active_recipient_users(
            organization=finding.project.organization,
            roles=RISK_RECIPIENT_ROLES,
        ).values()
    )


def _reopened_recipients(finding: Finding) -> list[User]:
    return _sla_recipients(finding)


def create_notification(
    *,
    organization: Organization,
    recipient: User,
    notification_type: str,
    title: str,
    message: str,
    object_type: str,
    object_id,
    deduplication_key: str,
    metadata: dict | None = None,
) -> tuple[Notification, bool]:
    if notification_type not in Notification.Type.values:
        raise NotificationValidationError('Unsupported notification type.')
    if not Membership.objects.filter(
        organization=organization,
        user=recipient,
        is_active=True,
    ).exists():
        raise NotificationValidationError(
            'Notification recipient must be an active organization member.'
        )
    safe_metadata = safe_audit_value(metadata or {})
    try:
        with transaction.atomic():
            return (
                Notification.objects.create(
                    organization=organization,
                    recipient=recipient,
                    notification_type=notification_type,
                    title=title[:255],
                    message=message,
                    object_type=object_type[:128],
                    object_id=object_id,
                    deduplication_key=deduplication_key[:512],
                    metadata=safe_metadata,
                ),
                True,
            )
    except IntegrityError:
        return Notification.objects.get(deduplication_key=deduplication_key[:512]), False


@transaction.atomic
def mark_notification_read(*, notification: Notification, actor: User) -> Notification:
    locked = Notification.objects.select_for_update().get(
        pk=notification.pk,
        recipient=actor,
    )
    if locked.read_at is not None:
        return locked
    locked.read_at = timezone.now()
    locked.save(update_fields=('read_at',))
    record_audit_event(
        organization=locked.organization,
        actor=actor,
        action='notification.read',
        object_type='notification',
        object_id=locked.pk,
        old_values={'read_at': None},
        new_values={'read_at': locked.read_at},
    )
    return locked


@transaction.atomic
def mark_all_notifications_read(*, actor: User) -> int:
    notifications = list(
        Notification.objects.select_for_update()
        .filter(recipient=actor, read_at__isnull=True)
        .select_related('organization')
    )
    if not notifications:
        return 0
    now = timezone.now()
    by_organization = defaultdict(list)
    for notification in notifications:
        notification.read_at = now
        by_organization[notification.organization_id].append(notification)
    Notification.objects.bulk_update(notifications, ('read_at',))
    organizations = {item.organization_id: item.organization for item in notifications}
    for organization_id, items in by_organization.items():
        record_audit_event(
            organization=organizations[organization_id],
            actor=actor,
            action='notifications.read_all',
            object_type='notification_collection',
            object_id=organization_id,
            old_values={'unread_count': len(items)},
            new_values={'unread_count': 0},
        )
    return len(notifications)


def _policy_warning_hours() -> dict[tuple, int]:
    return {
        (policy.organization_id, policy.severity): policy.warning_hours
        for policy in SlaPolicy.objects.filter(is_active=True)
    }


def process_sla_notifications(*, now=None, batch_size: int = 200) -> int:
    current_time = now or timezone.now()
    warning_hours = _policy_warning_hours()
    findings = (
        Finding.objects.filter(due_at__isnull=False)
        .exclude(status__in=TERMINAL_SLA_STATUSES)
        .select_related('project__organization', 'assigned_to')
    )
    created_count = 0
    for finding in findings.iterator(chunk_size=batch_size):
        hours = warning_hours.get(
            (finding.project.organization_id, finding.severity),
            24,
        )
        if finding.due_at <= current_time:
            notification_type = Notification.Type.SLA_OVERDUE
            title = 'Finding SLA is overdue'
            message = f'Finding {finding.pk} has passed its remediation deadline.'
        elif finding.due_at <= current_time + timedelta(hours=hours):
            notification_type = Notification.Type.SLA_WARNING
            title = 'Finding SLA deadline is approaching'
            message = f'Finding {finding.pk} is approaching its remediation deadline.'
        else:
            continue
        for recipient in _sla_recipients(finding):
            _, created = create_notification(
                organization=finding.project.organization,
                recipient=recipient,
                notification_type=notification_type,
                title=title,
                message=message,
                object_type='finding',
                object_id=finding.pk,
                deduplication_key=(
                    f'{notification_type}:{finding.pk}:{finding.due_at.isoformat()}:'
                    f'{recipient.pk}'
                ),
                metadata={
                    'finding_id': finding.pk,
                    'due_at': finding.due_at,
                    'severity': finding.severity,
                },
            )
            created_count += int(created)
    return created_count


def process_accepted_risk_notifications(*, now=None, batch_size: int = 200) -> int:
    current_time = now or timezone.now()
    warning_hours = _policy_warning_hours()
    findings = Finding.objects.filter(
        status=Finding.Status.ACCEPTED_RISK,
        accepted_risk_expires_at__isnull=False,
    ).select_related('project__organization')
    created_count = 0
    for finding in findings.iterator(chunk_size=batch_size):
        hours = warning_hours.get(
            (finding.project.organization_id, finding.severity),
            24,
        )
        if finding.accepted_risk_expires_at <= current_time:
            notification_type = Notification.Type.ACCEPTED_RISK_EXPIRED
            title = 'Accepted risk has expired'
            message = f'Accepted risk for finding {finding.pk} has expired.'
        elif finding.accepted_risk_expires_at <= current_time + timedelta(hours=hours):
            notification_type = Notification.Type.ACCEPTED_RISK_EXPIRING
            title = 'Accepted risk is expiring'
            message = f'Accepted risk for finding {finding.pk} is approaching expiration.'
        else:
            continue
        for recipient in _risk_recipients(finding):
            _, created = create_notification(
                organization=finding.project.organization,
                recipient=recipient,
                notification_type=notification_type,
                title=title,
                message=message,
                object_type='finding',
                object_id=finding.pk,
                deduplication_key=(
                    f'{notification_type}:{finding.pk}:'
                    f'{finding.accepted_risk_expires_at.isoformat()}:{recipient.pk}'
                ),
                metadata={
                    'finding_id': finding.pk,
                    'accepted_risk_expires_at': finding.accepted_risk_expires_at,
                    'severity': finding.severity,
                },
            )
            created_count += int(created)
    return created_count


def create_finding_reopened_notifications(*, finding: Finding, scan) -> int:
    created_count = 0
    for recipient in _reopened_recipients(finding):
        _, created = create_notification(
            organization=finding.project.organization,
            recipient=recipient,
            notification_type=Notification.Type.FINDING_REOPENED,
            title='Finding reopened after rediscovery',
            message=f'Finding {finding.pk} was rediscovered by a new scan.',
            object_type='finding',
            object_id=finding.pk,
            deduplication_key=(
                f'{Notification.Type.FINDING_REOPENED}:{finding.pk}:{scan.pk}:'
                f'{recipient.pk}'
            ),
            metadata={'finding_id': finding.pk, 'scan_id': scan.pk},
        )
        created_count += int(created)
    return created_count
