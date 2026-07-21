import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from findings.models import Finding
from organizations.models import Membership
from tests.factories import (
    AssetFactory,
    FindingFactory,
    MembershipFactory,
    OrganizationFactory,
    ProjectFactory,
    UserFactory,
)

pytestmark = pytest.mark.django_db


def authenticated_client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def finding_list_url(organization, project):
    return reverse(
        'finding-list',
        kwargs={
            'organization_id': organization.pk,
            'project_id': project.pk,
        },
    )


def finding_detail_url(organization, project, finding):
    return reverse(
        'finding-detail',
        kwargs={
            'organization_id': organization.pk,
            'project_id': project.pk,
            'finding_id': finding.pk,
        },
    )


def test_viewer_can_list_and_retrieve_project_findings():
    organization = OrganizationFactory()
    project = ProjectFactory(organization=organization)
    finding = FindingFactory(asset=AssetFactory(project=project))
    viewer = UserFactory()
    MembershipFactory(organization=organization, user=viewer, role=Membership.Role.VIEWER)
    client = authenticated_client(viewer)

    list_response = client.get(finding_list_url(organization, project))
    detail_response = client.get(finding_detail_url(organization, project, finding))

    assert list_response.status_code == 200
    assert [item['id'] for item in list_response.data] == [str(finding.pk)]
    assert detail_response.status_code == 200
    assert detail_response.data['asset_id'] == str(finding.asset_id)


def test_user_cannot_see_findings_from_another_project_or_tenant():
    organization = OrganizationFactory()
    project = ProjectFactory(organization=organization)
    visible = FindingFactory(asset=AssetFactory(project=project))
    foreign_project = ProjectFactory(organization=organization)
    foreign = FindingFactory(asset=AssetFactory(project=foreign_project))
    other_tenant = FindingFactory()
    client = authenticated_client(organization.created_by)

    list_response = client.get(finding_list_url(organization, project))
    project_spoof = client.get(finding_detail_url(organization, project, foreign))
    tenant_spoof = client.get(
        finding_detail_url(organization, other_tenant.project, other_tenant)
    )

    assert [item['id'] for item in list_response.data] == [str(visible.pk)]
    assert project_spoof.status_code == 404
    assert tenant_spoof.status_code == 404


def test_inactive_membership_cannot_access_findings():
    organization = OrganizationFactory()
    project = ProjectFactory(organization=organization)
    user = UserFactory()
    MembershipFactory(organization=organization, user=user, is_active=False)

    response = authenticated_client(user).get(
        finding_list_url(organization, project)
    )

    assert response.status_code == 404


def test_anonymous_user_receives_unauthorized():
    project = ProjectFactory()

    response = APIClient().get(finding_list_url(project.organization, project))

    assert response.status_code == 401


def test_filter_findings_by_severity():
    project = ProjectFactory()
    asset = AssetFactory(project=project)
    high = FindingFactory(asset=asset, severity=Finding.Severity.HIGH)
    FindingFactory(asset=asset, severity=Finding.Severity.LOW)

    response = authenticated_client(project.created_by).get(
        finding_list_url(project.organization, project),
        {'severity': Finding.Severity.HIGH},
    )

    assert [item['id'] for item in response.data] == [str(high.pk)]


def test_filter_findings_by_status():
    project = ProjectFactory()
    asset = AssetFactory(project=project)
    confirmed = FindingFactory(asset=asset, status=Finding.Status.CONFIRMED)
    FindingFactory(asset=asset, status=Finding.Status.NEW)

    response = authenticated_client(project.created_by).get(
        finding_list_url(project.organization, project),
        {'status': Finding.Status.CONFIRMED},
    )

    assert [item['id'] for item in response.data] == [str(confirmed.pk)]


def test_filter_findings_by_asset():
    project = ProjectFactory()
    first_asset = AssetFactory(project=project)
    second_asset = AssetFactory(project=project)
    expected = FindingFactory(asset=first_asset)
    FindingFactory(asset=second_asset)

    response = authenticated_client(project.created_by).get(
        finding_list_url(project.organization, project),
        {'asset': first_asset.pk},
    )

    assert [item['id'] for item in response.data] == [str(expected.pk)]


def test_filter_findings_by_scanner_and_active_flag():
    project = ProjectFactory()
    asset = AssetFactory(project=project)
    expected = FindingFactory(asset=asset, scanner='scanner-a', is_active=False)
    FindingFactory(asset=asset, scanner='scanner-a', is_active=True)
    FindingFactory(asset=asset, scanner='scanner-b', is_active=False)

    response = authenticated_client(project.created_by).get(
        finding_list_url(project.organization, project),
        {'scanner': 'scanner-a', 'is_active': 'false'},
    )

    assert [item['id'] for item in response.data] == [str(expected.pk)]


def test_findings_can_be_ordered_by_times_detected():
    project = ProjectFactory()
    asset = AssetFactory(project=project)
    low_count = FindingFactory(asset=asset, times_detected=1)
    high_count = FindingFactory(asset=asset, times_detected=5)

    response = authenticated_client(project.created_by).get(
        finding_list_url(project.organization, project),
        {'ordering': '-times_detected'},
    )

    assert [item['id'] for item in response.data] == [
        str(high_count.pk),
        str(low_count.pk),
    ]


def test_finding_api_is_read_only():
    project = ProjectFactory()
    finding = FindingFactory(asset=AssetFactory(project=project))
    client = authenticated_client(project.created_by)
    url = finding_detail_url(project.organization, project, finding)

    patch_response = client.patch(
        url,
        {'status': Finding.Status.FALSE_POSITIVE},
        format='json',
    )
    delete_response = client.delete(url)

    finding.refresh_from_db()
    assert patch_response.status_code == 405
    assert delete_response.status_code == 405
    assert finding.status == Finding.Status.NEW
    assert Finding.objects.filter(pk=finding.pk).exists()
