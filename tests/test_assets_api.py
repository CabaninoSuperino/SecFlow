import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from assets.models import Asset
from organizations.models import Membership
from tests.factories import (
    AssetFactory,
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


def asset_list_url(organization, project):
    return reverse(
        'asset-list',
        kwargs={
            'organization_id': organization.pk,
            'project_id': project.pk,
        },
    )


def asset_detail_url(organization, project, asset):
    return reverse(
        'asset-detail',
        kwargs={
            'organization_id': organization.pk,
            'project_id': project.pk,
            'asset_id': asset.pk,
        },
    )


def asset_payload(**overrides):
    payload = {
        'name': 'Public API',
        'asset_type': Asset.AssetType.DOMAIN,
        'identifier': 'api.example.com',
        'criticality': Asset.Criticality.HIGH,
        'internet_exposed': True,
        'description': 'Public API entry point',
    }
    payload.update(overrides)
    return payload


@pytest.mark.parametrize(
    'role',
    [
        Membership.Role.OWNER,
        Membership.Role.SECURITY_MANAGER,
        Membership.Role.ANALYST,
    ],
)
def test_role_can_create_asset(role):
    organization = OrganizationFactory()
    project = ProjectFactory(organization=organization)
    user = organization.created_by if role == Membership.Role.OWNER else UserFactory()
    if role != Membership.Role.OWNER:
        MembershipFactory(organization=organization, user=user, role=role)
    client = authenticated_client(user)

    response = client.post(
        asset_list_url(organization, project),
        asset_payload(identifier=f'{role.lower()}.example.com'),
        format='json',
    )

    assert response.status_code == 201
    asset = Asset.objects.get(pk=response.data['id'])
    assert asset.project == project
    assert asset.created_by == user
    assert asset.is_active is True


@pytest.mark.parametrize(
    'role',
    [Membership.Role.DEVELOPER, Membership.Role.VIEWER],
)
def test_read_only_role_cannot_create_asset(role):
    organization = OrganizationFactory()
    project = ProjectFactory(organization=organization)
    user = UserFactory()
    MembershipFactory(organization=organization, user=user, role=role)
    client = authenticated_client(user)

    response = client.post(
        asset_list_url(organization, project),
        asset_payload(),
        format='json',
    )

    assert response.status_code == 403
    assert not Asset.objects.filter(project=project, created_by=user).exists()


def test_user_sees_only_active_assets_in_available_project():
    organization = OrganizationFactory()
    first_project = ProjectFactory(organization=organization)
    second_project = ProjectFactory(organization=organization)
    visible_asset = AssetFactory(project=first_project)
    inactive_asset = AssetFactory(project=first_project, is_active=False)
    other_project_asset = AssetFactory(project=second_project)
    viewer = UserFactory()
    MembershipFactory(
        organization=organization,
        user=viewer,
        role=Membership.Role.VIEWER,
    )
    client = authenticated_client(viewer)

    response = client.get(asset_list_url(organization, first_project))

    assert response.status_code == 200
    assert [item['id'] for item in response.data] == [str(visible_asset.pk)]
    assert str(inactive_asset.pk) not in {item['id'] for item in response.data}
    assert str(other_project_asset.pk) not in {item['id'] for item in response.data}


def test_foreign_asset_returns_not_found():
    organization = OrganizationFactory()
    first_project = ProjectFactory(organization=organization)
    second_project = ProjectFactory(organization=organization)
    foreign_asset = AssetFactory(project=second_project)
    owner = organization.created_by
    client = authenticated_client(owner)

    response = client.get(
        asset_detail_url(organization, first_project, foreign_asset)
    )

    assert response.status_code == 404
    assert Asset.objects.filter(pk=foreign_asset.pk).exists()


def test_asset_from_another_organization_cannot_be_retrieved_by_uuid_spoofing():
    organization = OrganizationFactory()
    foreign_project = ProjectFactory()
    foreign_asset = AssetFactory(project=foreign_project)
    client = authenticated_client(organization.created_by)

    response = client.get(
        asset_detail_url(organization, foreign_project, foreign_asset)
    )

    assert response.status_code == 404
    assert Asset.objects.filter(pk=foreign_asset.pk).exists()


def test_asset_from_another_project_cannot_be_updated():
    organization = OrganizationFactory()
    first_project = ProjectFactory(organization=organization)
    second_project = ProjectFactory(organization=organization)
    foreign_asset = AssetFactory(project=second_project)
    client = authenticated_client(organization.created_by)

    response = client.patch(
        asset_detail_url(organization, first_project, foreign_asset),
        {'name': 'Compromised name'},
        format='json',
    )

    assert response.status_code == 404
    foreign_asset.refresh_from_db()
    assert foreign_asset.name != 'Compromised name'


def test_duplicate_type_and_normalized_identifier_in_project_is_rejected():
    organization = OrganizationFactory()
    project = ProjectFactory(organization=organization)
    client = authenticated_client(organization.created_by)

    first_response = client.post(
        asset_list_url(organization, project),
        asset_payload(identifier='Example.COM.'),
        format='json',
    )
    second_response = client.post(
        asset_list_url(organization, project),
        asset_payload(identifier='example.com'),
        format='json',
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 400
    assert Asset.objects.filter(
        project=project,
        asset_type=Asset.AssetType.DOMAIN,
        identifier='example.com',
    ).count() == 1


def test_same_identifier_is_allowed_in_different_projects():
    organization = OrganizationFactory()
    first_project = ProjectFactory(organization=organization)
    second_project = ProjectFactory(organization=organization)
    first_asset = AssetFactory(
        project=first_project,
        identifier='shared.example.com',
    )
    second_asset = AssetFactory(
        project=second_project,
        identifier='shared.example.com',
    )

    assert first_asset.identifier == second_asset.identifier
    assert Asset.objects.filter(identifier='shared.example.com').count() == 2


def test_ip_address_is_normalized():
    organization = OrganizationFactory()
    project = ProjectFactory(organization=organization)
    client = authenticated_client(organization.created_by)

    response = client.post(
        asset_list_url(organization, project),
        asset_payload(
            asset_type=Asset.AssetType.IP_ADDRESS,
            identifier='2001:0db8:0000:0000:0000:0000:0000:0001',
        ),
        format='json',
    )

    assert response.status_code == 201
    asset = Asset.objects.get(pk=response.data['id'])
    assert asset.identifier == '2001:db8::1'


def test_domain_is_lowercased_and_trailing_dot_is_removed():
    organization = OrganizationFactory()
    project = ProjectFactory(organization=organization)
    client = authenticated_client(organization.created_by)

    response = client.post(
        asset_list_url(organization, project),
        asset_payload(identifier='  API.Example.COM.  '),
        format='json',
    )

    assert response.status_code == 201
    asset = Asset.objects.get(pk=response.data['id'])
    assert asset.identifier == 'api.example.com'


def test_invalid_ip_address_returns_bad_request():
    organization = OrganizationFactory()
    project = ProjectFactory(organization=organization)
    client = authenticated_client(organization.created_by)

    response = client.post(
        asset_list_url(organization, project),
        asset_payload(
            asset_type=Asset.AssetType.IP_ADDRESS,
            identifier='999.999.999.999',
        ),
        format='json',
    )

    assert response.status_code == 400
    assert not Asset.objects.filter(project=project).exists()
    assert 'valid IPv4 or IPv6' in str(response.data)


def test_invalid_web_application_url_returns_bad_request():
    organization = OrganizationFactory()
    project = ProjectFactory(organization=organization)
    client = authenticated_client(organization.created_by)

    response = client.post(
        asset_list_url(organization, project),
        asset_payload(
            asset_type=Asset.AssetType.WEB_APPLICATION,
            identifier='ftp://example.com/application',
        ),
        format='json',
    )

    assert response.status_code == 400
    assert not Asset.objects.filter(project=project).exists()
    assert 'valid HTTP or HTTPS URL' in str(response.data)


def test_analyst_can_update_asset():
    organization = OrganizationFactory()
    project = ProjectFactory(organization=organization)
    asset = AssetFactory(project=project)
    analyst = UserFactory()
    MembershipFactory(
        organization=organization,
        user=analyst,
        role=Membership.Role.ANALYST,
    )
    client = authenticated_client(analyst)

    response = client.patch(
        asset_detail_url(organization, project, asset),
        {'criticality': Asset.Criticality.CRITICAL},
        format='json',
    )

    assert response.status_code == 200
    asset.refresh_from_db()
    assert asset.criticality == Asset.Criticality.CRITICAL


def test_analyst_cannot_deactivate_asset():
    organization = OrganizationFactory()
    project = ProjectFactory(organization=organization)
    asset = AssetFactory(project=project)
    analyst = UserFactory()
    MembershipFactory(
        organization=organization,
        user=analyst,
        role=Membership.Role.ANALYST,
    )
    client = authenticated_client(analyst)

    response = client.delete(asset_detail_url(organization, project, asset))

    assert response.status_code == 403
    asset.refresh_from_db()
    assert asset.is_active is True


def test_owner_delete_deactivates_asset_without_deleting_it():
    organization = OrganizationFactory()
    project = ProjectFactory(organization=organization)
    asset = AssetFactory(project=project)
    client = authenticated_client(organization.created_by)

    response = client.delete(asset_detail_url(organization, project, asset))

    assert response.status_code == 204
    asset.refresh_from_db()
    assert asset.is_active is False
    assert Asset.objects.filter(pk=asset.pk).exists()
    assert (
        client.get(asset_detail_url(organization, project, asset)).status_code
        == 404
    )


def test_anonymous_user_receives_unauthorized_for_asset_api():
    project = ProjectFactory()
    asset = AssetFactory(project=project)
    client = APIClient()

    list_response = client.get(asset_list_url(project.organization, project))
    detail_response = client.get(
        asset_detail_url(project.organization, project, asset)
    )

    assert list_response.status_code == 401
    assert detail_response.status_code == 401
    assert Asset.objects.filter(pk=asset.pk).exists()
