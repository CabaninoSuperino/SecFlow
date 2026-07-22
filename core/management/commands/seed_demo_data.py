import hashlib
import os
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from assets.models import Asset
from assets.services import create_asset
from findings.models import Finding, RemediationTask
from findings.services import create_remediation_task
from notifications.models import Notification, SlaPolicy
from notifications.services import create_notification, create_sla_policy
from organizations.models import Membership, Organization
from organizations.services import add_member_as_owner, create_organization
from projects.models import Project
from projects.services import create_project
from users.models import User

DEMO_ORGANIZATION_SLUG = 'secflow-demo'
DEMO_PROJECT_SLUG = 'secflow-demo-project'
DEMO_USERS = {
    Membership.Role.OWNER: ('demo-owner', 'demo-owner@example.com'),
    Membership.Role.SECURITY_MANAGER: (
        'demo-security-manager',
        'demo-security-manager@example.com',
    ),
    Membership.Role.ANALYST: ('demo-analyst', 'demo-analyst@example.com'),
    Membership.Role.DEVELOPER: ('demo-developer', 'demo-developer@example.com'),
    Membership.Role.VIEWER: ('demo-viewer', 'demo-viewer@example.com'),
}
DEMO_ASSETS = (
    {
        'name': 'Demo public application',
        'asset_type': Asset.AssetType.WEB_APPLICATION,
        'identifier': 'https://demo.example.com',
        'criticality': Asset.Criticality.CRITICAL,
        'internet_exposed': True,
    },
    {
        'name': 'Demo API host',
        'asset_type': Asset.AssetType.HOSTNAME,
        'identifier': 'api.demo.example.com',
        'criticality': Asset.Criticality.HIGH,
        'internet_exposed': True,
    },
    {
        'name': 'Demo internal database',
        'asset_type': Asset.AssetType.DATABASE,
        'identifier': 'demo-internal-database',
        'criticality': Asset.Criticality.HIGH,
        'internet_exposed': False,
    },
)


def _fingerprint(key: str) -> str:
    return hashlib.sha256(f'secflow-demo:{key}'.encode()).hexdigest()


class Command(BaseCommand):
    help = 'Create or logically deactivate deterministic SecFlow demo data.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--force',
            action='store_true',
            help='Allow demo operations when DEBUG=False.',
        )
        parser.add_argument(
            '--reset-demo',
            action='store_true',
            help='Logically deactivate only deterministic demo objects.',
        )

    def handle(self, *args, **options):
        del args
        if not settings.DEBUG and not options['force']:
            raise CommandError(
                'Demo data is disabled when DEBUG=False. Use --force explicitly.'
            )
        if options['reset_demo']:
            self._reset_demo()
            return
        password = os.environ.get('DEMO_PASSWORD') or os.environ.get(
            'SECFLOW_DEMO_PASSWORD'
        )
        if not password:
            raise CommandError(
                'DEMO_PASSWORD must be set before creating demo users.'
            )
        with transaction.atomic():
            counts = self._seed(password=password)
        self.stdout.write(
            self.style.SUCCESS(
                'Demo data ready: '
                + ', '.join(f'{name}={count}' for name, count in counts.items())
            )
        )

    def _get_or_create_users(self, *, password: str) -> dict[str, User]:
        users = {}
        for role, (username, email) in DEMO_USERS.items():
            user = User.objects.filter(username=username).first()
            if user is not None and user.email.lower() != email:
                raise CommandError(
                    f'Reserved demo username {username!r} belongs to another user.'
                )
            if user is None:
                user = User.objects.create_user(
                    username=username,
                    email=email,
                    password=password,
                    first_name='Demo',
                    last_name=role.replace('_', ' ').title(),
                )
            else:
                user.email = email
                user.first_name = 'Demo'
                user.last_name = role.replace('_', ' ').title()
                user.is_active = True
                user.set_password(password)
                user.save(
                    update_fields=(
                        'email',
                        'first_name',
                        'last_name',
                        'is_active',
                        'password',
                    )
                )
            users[role] = user
        return users

    def _get_or_create_organization(
        self,
        *,
        owner: User,
    ) -> Organization:
        organization = Organization.objects.filter(
            slug=DEMO_ORGANIZATION_SLUG
        ).first()
        if organization is None:
            return create_organization(
                user=owner,
                name='SecFlow Demo Organization',
                slug=DEMO_ORGANIZATION_SLUG,
            )
        if organization.created_by_id != owner.pk:
            raise CommandError(
                'The reserved demo organization slug belongs to another owner.'
            )
        return organization

    def _ensure_memberships(
        self,
        *,
        organization: Organization,
        users: dict[str, User],
    ) -> None:
        owner = users[Membership.Role.OWNER]
        for role, user in users.items():
            membership = Membership.objects.filter(
                organization=organization,
                user=user,
            ).first()
            if membership is None:
                if role == Membership.Role.OWNER:
                    raise CommandError('The demo organization has no owner membership.')
                add_member_as_owner(
                    organization=organization,
                    user=user,
                    role=role,
                    acting_user=owner,
                )
                continue
            if membership.role != role or not membership.is_active:
                membership.role = role
                membership.is_active = True
                membership.save(update_fields=('role', 'is_active'))

    def _get_or_create_project(
        self,
        *,
        organization: Organization,
        owner: User,
    ) -> Project:
        project = Project.objects.filter(
            organization=organization,
            slug=DEMO_PROJECT_SLUG,
        ).first()
        if project is None:
            return create_project(
                organization=organization,
                user=owner,
                name='SecFlow Demo Project',
                slug=DEMO_PROJECT_SLUG,
                description='Deterministic development-only SecFlow demo project.',
            )
        if not project.is_active:
            project.is_active = True
            project.save(update_fields=('is_active', 'updated_at'))
        return project

    def _get_or_create_assets(
        self,
        *,
        project: Project,
        owner: User,
    ) -> list[Asset]:
        assets = []
        for definition in DEMO_ASSETS:
            asset = Asset.objects.filter(
                project=project,
                asset_type=definition['asset_type'],
                identifier=definition['identifier'],
            ).first()
            if asset is None:
                asset = create_asset(
                    project=project,
                    user=owner,
                    description='Deterministic SecFlow demo asset.',
                    **definition,
                )
            elif not asset.is_active:
                asset.is_active = True
                asset.save(update_fields=('is_active', 'updated_at'))
            assets.append(asset)
        return assets

    def _ensure_sla_policies(
        self,
        *,
        organization: Organization,
        owner: User,
    ) -> None:
        days_by_severity = {
            Finding.Severity.CRITICAL: 2,
            Finding.Severity.HIGH: 7,
            Finding.Severity.MEDIUM: 14,
            Finding.Severity.LOW: 30,
            Finding.Severity.INFO: 60,
        }
        for severity, days in days_by_severity.items():
            if not SlaPolicy.objects.filter(
                organization=organization,
                severity=severity,
                is_active=True,
            ).exists():
                create_sla_policy(
                    organization=organization,
                    actor=owner,
                    severity=severity,
                    remediation_days=days,
                    warning_hours=24,
                )

    def _get_or_create_findings(
        self,
        *,
        project: Project,
        assets: list[Asset],
        developer: User,
    ) -> dict[str, Finding]:
        now = timezone.now()
        definitions = {
            'critical-confirmed': {
                'asset': assets[0],
                'title': 'Demo exposed administrative endpoint',
                'severity': Finding.Severity.CRITICAL,
                'status': Finding.Status.CONFIRMED,
                'due_at': now + timedelta(days=2),
            },
            'high-remediation': {
                'asset': assets[1],
                'title': 'Demo outdated API dependency',
                'severity': Finding.Severity.HIGH,
                'status': Finding.Status.CONFIRMED,
                'due_at': now + timedelta(days=7),
            },
            'medium-progress': {
                'asset': assets[2],
                'title': 'Demo database encryption review',
                'severity': Finding.Severity.MEDIUM,
                'status': Finding.Status.IN_PROGRESS,
                'assigned_to': developer,
                'due_at': now + timedelta(days=14),
            },
            'low-accepted-risk': {
                'asset': assets[1],
                'title': 'Demo verbose server header',
                'severity': Finding.Severity.LOW,
                'status': Finding.Status.ACCEPTED_RISK,
                'resolution_reason': 'Accepted for the demo release window.',
                'accepted_risk_expires_at': now + timedelta(days=30),
            },
            'info-closed': {
                'asset': assets[0],
                'title': 'Demo informational TLS observation',
                'severity': Finding.Severity.INFO,
                'status': Finding.Status.CLOSED,
                'resolution_reason': 'Verified in the demo environment.',
            },
        }
        findings = {}
        for key, defaults in definitions.items():
            finding, created = Finding.objects.get_or_create(
                project=project,
                fingerprint=_fingerprint(key),
                defaults={
                    'scanner': 'secflow-demo',
                    'external_id': f'DEMO-{key.upper()}',
                    'description': 'Deterministic development-only demo finding.',
                    'recommendation': 'Review and remediate in the demo workflow.',
                    **defaults,
                },
            )
            if not created and not finding.is_active:
                finding.is_active = True
                finding.save(update_fields=('is_active', 'updated_at'))
            findings[key] = finding
        return findings

    def _ensure_remediation_task(
        self,
        *,
        finding: Finding,
        owner: User,
        developer: User,
    ) -> None:
        if finding.remediation_tasks.filter(
            status__in=(
                RemediationTask.Status.OPEN,
                RemediationTask.Status.IN_PROGRESS,
            )
        ).exists():
            return
        finding.refresh_from_db()
        create_remediation_task(
            finding=finding,
            actor=owner,
            assigned_to_id=developer.pk,
            title='Upgrade the demo API dependency',
            description='Development-only remediation task.',
            due_at=timezone.now() + timedelta(days=7),
            expected_version=finding.version,
        )

    def _ensure_notifications(
        self,
        *,
        organization: Organization,
        users: dict[str, User],
        findings: dict[str, Finding],
    ) -> None:
        definitions = (
            (
                users[Membership.Role.OWNER],
                Notification.Type.SLA_WARNING,
                findings['critical-confirmed'],
                'A demo critical finding is approaching its SLA deadline.',
            ),
            (
                users[Membership.Role.SECURITY_MANAGER],
                Notification.Type.SLA_OVERDUE,
                findings['high-remediation'],
                'A demo finding represents an overdue SLA notification.',
            ),
            (
                users[Membership.Role.ANALYST],
                Notification.Type.ACCEPTED_RISK_EXPIRING,
                findings['low-accepted-risk'],
                'A demo accepted risk is approaching expiration.',
            ),
        )
        for recipient, notification_type, finding, message in definitions:
            create_notification(
                organization=organization,
                recipient=recipient,
                notification_type=notification_type,
                title=f'Demo: {notification_type.replace("_", " ").title()}',
                message=message,
                object_type='finding',
                object_id=finding.pk,
                deduplication_key=(
                    f'secflow-demo:v1:{notification_type}:{recipient.username}'
                ),
                metadata={'demo': True, 'finding_id': finding.pk},
            )

    def _seed(self, *, password: str) -> dict[str, int]:
        users = self._get_or_create_users(password=password)
        owner = users[Membership.Role.OWNER]
        organization = self._get_or_create_organization(owner=owner)
        self._ensure_memberships(organization=organization, users=users)
        project = self._get_or_create_project(
            organization=organization,
            owner=owner,
        )
        assets = self._get_or_create_assets(project=project, owner=owner)
        self._ensure_sla_policies(organization=organization, owner=owner)
        findings = self._get_or_create_findings(
            project=project,
            assets=assets,
            developer=users[Membership.Role.DEVELOPER],
        )
        self._ensure_remediation_task(
            finding=findings['high-remediation'],
            owner=owner,
            developer=users[Membership.Role.DEVELOPER],
        )
        self._ensure_notifications(
            organization=organization,
            users=users,
            findings=findings,
        )
        return {
            'users': len(users),
            'memberships': organization.memberships.count(),
            'projects': organization.projects.count(),
            'assets': project.assets.count(),
            'findings': project.findings.count(),
            'remediation_tasks': RemediationTask.objects.filter(
                finding__project=project
            ).count(),
            'sla_policies': organization.sla_policies.count(),
            'notifications': organization.notifications.count(),
        }

    @transaction.atomic
    def _reset_demo(self) -> None:
        organization = Organization.objects.filter(
            slug=DEMO_ORGANIZATION_SLUG,
            created_by__username=DEMO_USERS[Membership.Role.OWNER][0],
        ).first()
        if organization is None:
            self.stdout.write('No marked demo organization exists.')
            return
        now = timezone.now()
        organization.memberships.update(is_active=False)
        Project.objects.filter(organization=organization).update(is_active=False)
        Asset.objects.filter(project__organization=organization).update(is_active=False)
        Finding.objects.filter(project__organization=organization).update(is_active=False)
        RemediationTask.objects.filter(
            finding__project__organization=organization
        ).exclude(status=RemediationTask.Status.DONE).update(
            status=RemediationTask.Status.CANCELLED
        )
        SlaPolicy.objects.filter(organization=organization).update(is_active=False)
        Notification.objects.filter(
            organization=organization,
            read_at__isnull=True,
        ).update(read_at=now)
        for username, email in DEMO_USERS.values():
            user = User.objects.filter(username=username, email=email).first()
            if user is not None:
                user.is_active = False
                user.set_unusable_password()
                user.save(update_fields=('is_active', 'password'))
        self.stdout.write(
            self.style.SUCCESS(
                'Demo objects were logically deactivated; audited history was retained.'
            )
        )
