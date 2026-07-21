import hashlib
import uuid

import factory
from django.contrib.auth.hashers import make_password
from factory.django import DjangoModelFactory

from assets.models import Asset
from assets.services import create_asset
from auditlog.models import AuditEvent
from findings.models import (
    Finding,
    FindingComment,
    RemediationTask,
    ScanOccurrence,
)
from organizations.models import Membership, Organization
from notifications.models import Notification, SlaPolicy
from organizations.services import create_organization
from projects.models import Project
from projects.services import create_project
from scans.models import Scan
from users.models import User


class UserFactory(DjangoModelFactory):
    class Meta:
        model = User

    username = factory.Sequence(lambda number: f'user-{number}')
    email = factory.LazyAttribute(lambda user: f'{user.username}@example.com')
    password = factory.LazyFunction(lambda: make_password('test-password'))


class OrganizationFactory(DjangoModelFactory):
    class Meta:
        model = Organization

    name = factory.Sequence(lambda number: f'Organization {number}')
    slug = factory.Sequence(lambda number: f'organization-{number}')
    created_by = factory.SubFactory(UserFactory)

    @classmethod
    def _create(cls, model_class, *args, **kwargs):
        return create_organization(
            user=kwargs.pop('created_by'),
            name=kwargs.pop('name'),
            slug=kwargs.pop('slug', None),
        )


class MembershipFactory(DjangoModelFactory):
    class Meta:
        model = Membership

    organization = factory.SubFactory(OrganizationFactory)
    user = factory.SubFactory(UserFactory)
    role = Membership.Role.VIEWER
    is_active = True


class ProjectFactory(DjangoModelFactory):
    class Meta:
        model = Project

    organization = factory.SubFactory(OrganizationFactory)
    name = factory.Sequence(lambda number: f'Project {number}')
    slug = factory.Sequence(lambda number: f'project-{number}')
    description = ''
    created_by = factory.SelfAttribute('organization.created_by')

    @classmethod
    def _create(cls, model_class, *args, **kwargs):
        is_active = kwargs.pop('is_active', True)
        project = create_project(
            organization=kwargs.pop('organization'),
            user=kwargs.pop('created_by'),
            name=kwargs.pop('name'),
            slug=kwargs.pop('slug', None),
            description=kwargs.pop('description', ''),
        )
        if not is_active:
            Project.objects.filter(pk=project.pk).update(is_active=False)
            project.is_active = False
        return project


class AssetFactory(DjangoModelFactory):
    class Meta:
        model = Asset

    project = factory.SubFactory(ProjectFactory)
    name = factory.Sequence(lambda number: f'Asset {number}')
    asset_type = Asset.AssetType.DOMAIN
    identifier = factory.Sequence(lambda number: f'asset-{number}.example.com')
    criticality = Asset.Criticality.MEDIUM
    internet_exposed = False
    description = ''
    created_by = factory.SelfAttribute('project.created_by')

    @classmethod
    def _create(cls, model_class, *args, **kwargs):
        is_active = kwargs.pop('is_active', True)
        asset = create_asset(
            project=kwargs.pop('project'),
            user=kwargs.pop('created_by'),
            name=kwargs.pop('name'),
            asset_type=kwargs.pop('asset_type'),
            identifier=kwargs.pop('identifier'),
            criticality=kwargs.pop('criticality'),
            internet_exposed=kwargs.pop('internet_exposed', False),
            description=kwargs.pop('description', ''),
        )
        if not is_active:
            Asset.objects.filter(pk=asset.pk).update(is_active=False)
            asset.is_active = False
        return asset


class ScanFactory(DjangoModelFactory):
    class Meta:
        model = Scan

    project = factory.SubFactory(ProjectFactory)
    uploaded_by = factory.SelfAttribute('project.created_by')
    scanner = ''
    source_file = factory.django.FileField(filename='report.json', data=b'{}')
    original_filename = 'report.json'
    file_sha256 = factory.Sequence(
        lambda number: hashlib.sha256(f'scan-{number}'.encode()).hexdigest()
    )
    status = Scan.Status.QUEUED


class FindingFactory(DjangoModelFactory):
    class Meta:
        model = Finding

    asset = factory.SubFactory(AssetFactory)
    project = factory.SelfAttribute('asset.project')
    scanner = 'secflow-test'
    external_id = factory.Sequence(lambda number: f'TEST-{number}')
    title = factory.Sequence(lambda number: f'Test finding {number}')
    severity = Finding.Severity.MEDIUM
    fingerprint = factory.Sequence(
        lambda number: hashlib.sha256(f'finding-{number}'.encode()).hexdigest()
    )


class ScanOccurrenceFactory(DjangoModelFactory):
    class Meta:
        model = ScanOccurrence

    finding = factory.SubFactory(FindingFactory)
    scan = factory.SubFactory(
        ScanFactory,
        project=factory.SelfAttribute('..finding.project'),
    )
    raw_data = factory.LazyAttribute(
        lambda occurrence: {
            'external_id': occurrence.finding.external_id,
            'title': occurrence.finding.title,
            'severity': occurrence.finding.severity,
        }
    )


class FindingCommentFactory(DjangoModelFactory):
    class Meta:
        model = FindingComment

    finding = factory.SubFactory(FindingFactory)
    author = factory.SelfAttribute('finding.project.created_by')
    body = factory.Sequence(lambda number: f'Finding comment {number}')
    is_system = False


class RemediationTaskFactory(DjangoModelFactory):
    class Meta:
        model = RemediationTask

    finding = factory.SubFactory(FindingFactory)
    assigned_to = factory.SelfAttribute('finding.project.created_by')
    status = RemediationTask.Status.OPEN
    title = factory.Sequence(lambda number: f'Remediation task {number}')
    description = ''
    created_by = factory.SelfAttribute('finding.project.created_by')


class AuditEventFactory(DjangoModelFactory):
    class Meta:
        model = AuditEvent

    organization = factory.SubFactory(OrganizationFactory)
    actor = factory.SelfAttribute('organization.created_by')
    action = 'finding.status_changed'
    object_type = 'finding'
    object_id = factory.LazyFunction(uuid.uuid4)
    old_values = factory.LazyFunction(dict)
    new_values = factory.LazyFunction(dict)
    metadata = factory.LazyFunction(dict)


class SlaPolicyFactory(DjangoModelFactory):
    class Meta:
        model = SlaPolicy

    organization = factory.SubFactory(OrganizationFactory)
    severity = SlaPolicy.Severity.MEDIUM
    remediation_days = 7
    warning_hours = 24
    is_active = True


class NotificationFactory(DjangoModelFactory):
    class Meta:
        model = Notification

    organization = factory.SubFactory(OrganizationFactory)
    recipient = factory.SelfAttribute('organization.created_by')
    notification_type = Notification.Type.SLA_WARNING
    title = 'Finding SLA deadline is approaching'
    message = factory.Sequence(lambda number: f'Notification message {number}')
    object_type = 'finding'
    object_id = factory.LazyFunction(uuid.uuid4)
    deduplication_key = factory.Sequence(lambda number: f'test-notification-{number}')
    metadata = factory.LazyFunction(dict)
