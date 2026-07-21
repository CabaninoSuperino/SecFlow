import json
from unittest.mock import patch

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from rest_framework.test import APIClient

from assets.models import Asset
from findings.models import Finding
from organizations.models import Membership
from scans.models import Scan
from tests.factories import (
    MembershipFactory,
    OrganizationFactory,
    ProjectFactory,
    ScanFactory,
    UserFactory,
)

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def scan_media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


def authenticated_client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def scan_list_url(organization, project):
    return reverse(
        'scan-list',
        kwargs={
            'organization_id': organization.pk,
            'project_id': project.pk,
        },
    )


def scan_detail_url(organization, project, scan):
    return reverse(
        'scan-detail',
        kwargs={
            'organization_id': organization.pk,
            'project_id': project.pk,
            'scan_id': scan.pk,
        },
    )


def valid_report_bytes():
    return json.dumps(
        {
            'scanner': 'secflow-demo',
            'asset': {
                'name': 'Server 01',
                'asset_type': 'IP_ADDRESS',
                'identifier': '192.168.1.15',
                'criticality': 'HIGH',
                'internet_exposed': True,
            },
            'findings': [
                {
                    'external_id': 'SSH-001',
                    'title': 'Outdated OpenSSH',
                    'severity': 'HIGH',
                    'protocol': 'tcp',
                    'port': 22,
                }
            ],
        }
    ).encode()


def report_file(
    *,
    name='report.json',
    data=None,
    content_type='application/json',
):
    return SimpleUploadedFile(
        name,
        data if data is not None else valid_report_bytes(),
        content_type=content_type,
    )


def upload(client, url, capture_callbacks, uploaded_file=None, **extra):
    with patch('scans.tasks.process_scan.delay') as delay:
        with capture_callbacks(execute=True):
            response = client.post(
                url,
                {'file': uploaded_file or report_file(), **extra},
                format='multipart',
            )
    return response, delay


@pytest.mark.parametrize(
    'role',
    [
        Membership.Role.OWNER,
        Membership.Role.SECURITY_MANAGER,
        Membership.Role.ANALYST,
    ],
)
def test_allowed_role_uploads_json_and_receives_accepted(
    role,
    django_capture_on_commit_callbacks,
):
    organization = OrganizationFactory()
    project = ProjectFactory(organization=organization)
    user = organization.created_by if role == Membership.Role.OWNER else UserFactory()
    if role != Membership.Role.OWNER:
        MembershipFactory(organization=organization, user=user, role=role)

    response, delay = upload(
        authenticated_client(user),
        scan_list_url(organization, project),
        django_capture_on_commit_callbacks,
    )

    assert response.status_code == 202
    scan = Scan.objects.get(pk=response.data['id'])
    assert scan.project == project
    assert scan.uploaded_by == user
    assert scan.status == Scan.Status.QUEUED
    assert scan.scanner == ''
    delay.assert_called_once_with(str(scan.pk))


@pytest.mark.parametrize(
    'role',
    [Membership.Role.DEVELOPER, Membership.Role.VIEWER],
)
def test_read_only_role_cannot_upload_scan(
    role,
    django_capture_on_commit_callbacks,
):
    organization = OrganizationFactory()
    project = ProjectFactory(organization=organization)
    user = UserFactory()
    MembershipFactory(organization=organization, user=user, role=role)

    response, delay = upload(
        authenticated_client(user),
        scan_list_url(organization, project),
        django_capture_on_commit_callbacks,
    )

    assert response.status_code == 403
    assert not Scan.objects.filter(project=project, uploaded_by=user).exists()
    delay.assert_not_called()


def test_anonymous_upload_receives_unauthorized():
    project = ProjectFactory()

    response = APIClient().post(
        scan_list_url(project.organization, project),
        {'file': report_file()},
        format='multipart',
    )

    assert response.status_code == 401


def test_foreign_project_upload_returns_not_found(
    django_capture_on_commit_callbacks,
):
    organization = OrganizationFactory()
    foreign_project = ProjectFactory()

    response, delay = upload(
        authenticated_client(organization.created_by),
        scan_list_url(organization, foreign_project),
        django_capture_on_commit_callbacks,
    )

    assert response.status_code == 404
    delay.assert_not_called()


def test_oversized_report_is_rejected(
    settings,
    django_capture_on_commit_callbacks,
):
    settings.SCAN_MAX_UPLOAD_SIZE = 10
    project = ProjectFactory()

    response, delay = upload(
        authenticated_client(project.created_by),
        scan_list_url(project.organization, project),
        django_capture_on_commit_callbacks,
        report_file(data=b'01234567890'),
    )

    assert response.status_code == 400
    assert not Scan.objects.filter(project=project).exists()
    delay.assert_not_called()


def test_non_json_extension_is_rejected(django_capture_on_commit_callbacks):
    project = ProjectFactory()

    response, _ = upload(
        authenticated_client(project.created_by),
        scan_list_url(project.organization, project),
        django_capture_on_commit_callbacks,
        report_file(name='report.xml'),
    )

    assert response.status_code == 400


def test_incompatible_mime_is_rejected(django_capture_on_commit_callbacks):
    project = ProjectFactory()

    response, _ = upload(
        authenticated_client(project.created_by),
        scan_list_url(project.organization, project),
        django_capture_on_commit_callbacks,
        report_file(content_type='image/png'),
    )

    assert response.status_code == 400


def test_duplicate_report_does_not_create_second_scan(
    django_capture_on_commit_callbacks,
):
    project = ProjectFactory()
    client = authenticated_client(project.created_by)
    url = scan_list_url(project.organization, project)

    first, _ = upload(client, url, django_capture_on_commit_callbacks)
    second, _ = upload(client, url, django_capture_on_commit_callbacks)

    assert first.status_code == 202
    assert second.status_code == 400
    assert Scan.objects.filter(project=project).count() == 1


def test_upload_uses_random_storage_name_and_keeps_original_name(
    django_capture_on_commit_callbacks,
):
    project = ProjectFactory()

    response, _ = upload(
        authenticated_client(project.created_by),
        scan_list_url(project.organization, project),
        django_capture_on_commit_callbacks,
        report_file(name='customer-report.json'),
    )

    scan = Scan.objects.get(pk=response.data['id'])
    assert scan.original_filename == 'customer-report.json'
    assert scan.source_file.name.startswith(f'scans/{project.pk}/')
    assert not scan.source_file.name.endswith('customer-report.json')
    assert 'source_file' not in response.data


def test_upload_does_not_process_json_synchronously(
    django_capture_on_commit_callbacks,
):
    project = ProjectFactory()

    response, delay = upload(
        authenticated_client(project.created_by),
        scan_list_url(project.organization, project),
        django_capture_on_commit_callbacks,
    )

    assert response.status_code == 202
    assert Asset.objects.filter(project=project).count() == 0
    assert Finding.objects.filter(project=project).count() == 0
    delay.assert_called_once()


def test_viewer_can_list_scans_but_not_foreign_scan():
    organization = OrganizationFactory()
    project = ProjectFactory(organization=organization)
    visible_scan = ScanFactory(project=project)
    foreign_scan = ScanFactory()
    viewer = UserFactory()
    MembershipFactory(organization=organization, user=viewer, role=Membership.Role.VIEWER)
    client = authenticated_client(viewer)

    list_response = client.get(scan_list_url(organization, project))
    detail_response = client.get(scan_detail_url(organization, project, foreign_scan))

    assert list_response.status_code == 200
    assert [item['id'] for item in list_response.data] == [str(visible_scan.pk)]
    assert detail_response.status_code == 404


def test_inactive_membership_cannot_access_scans():
    organization = OrganizationFactory()
    project = ProjectFactory(organization=organization)
    user = UserFactory()
    MembershipFactory(organization=organization, user=user, is_active=False)

    response = authenticated_client(user).get(scan_list_url(organization, project))

    assert response.status_code == 404


def test_protected_scan_fields_cannot_be_supplied(
    django_capture_on_commit_callbacks,
):
    project = ProjectFactory()

    response, _ = upload(
        authenticated_client(project.created_by),
        scan_list_url(project.organization, project),
        django_capture_on_commit_callbacks,
        status=Scan.Status.COMPLETED,
    )

    assert response.status_code == 400
    assert not Scan.objects.filter(project=project).exists()
