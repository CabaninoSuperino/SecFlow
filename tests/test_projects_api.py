import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from organizations.models import Membership
from projects.models import Project
from tests.factories import MembershipFactory, OrganizationFactory, ProjectFactory
from tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def authenticated_client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def project_list_url(organization):
    return reverse(
        'project-list',
        kwargs={'organization_id': organization.pk},
    )


def project_detail_url(organization, project):
    return reverse(
        'project-detail',
        kwargs={
            'organization_id': organization.pk,
            'project_id': project.pk,
        },
    )


def project_payload(**overrides):
    payload = {
        'name': 'Customer Portal',
        'description': 'Customer-facing application',
    }
    payload.update(overrides)
    return payload


def test_owner_can_create_project():
    owner = UserFactory()
    organization = OrganizationFactory(created_by=owner)
    client = authenticated_client(owner)

    response = client.post(
        project_list_url(organization),
        project_payload(),
        format='json',
    )

    assert response.status_code == 201
    project = Project.objects.get(pk=response.data['id'])
    assert project.organization == organization
    assert project.created_by == owner
    assert project.slug == 'customer-portal'
    assert project.is_active is True


def test_security_manager_can_create_project():
    organization = OrganizationFactory()
    security_manager = UserFactory()
    MembershipFactory(
        organization=organization,
        user=security_manager,
        role=Membership.Role.SECURITY_MANAGER,
    )
    client = authenticated_client(security_manager)

    response = client.post(
        project_list_url(organization),
        project_payload(name='Internal Platform'),
        format='json',
    )

    assert response.status_code == 201
    project = Project.objects.get(pk=response.data['id'])
    assert project.created_by == security_manager
    assert project.organization == organization


@pytest.mark.parametrize('role', [Membership.Role.ANALYST, Membership.Role.VIEWER])
def test_role_cannot_create_project(role):
    organization = OrganizationFactory()
    user = UserFactory()
    MembershipFactory(organization=organization, user=user, role=role)
    client = authenticated_client(user)

    response = client.post(
        project_list_url(organization),
        project_payload(),
        format='json',
    )

    assert response.status_code == 403
    assert not Project.objects.filter(
        organization=organization,
        created_by=user,
    ).exists()


def test_user_sees_projects_only_in_available_organization():
    user = UserFactory()
    organization = OrganizationFactory()
    MembershipFactory(
        organization=organization,
        user=user,
        role=Membership.Role.VIEWER,
    )
    visible_project = ProjectFactory(organization=organization)
    hidden_project = ProjectFactory()
    client = authenticated_client(user)

    visible_response = client.get(project_list_url(organization))
    hidden_response = client.get(project_list_url(hidden_project.organization))

    assert visible_response.status_code == 200
    assert [item['id'] for item in visible_response.data] == [
        str(visible_project.pk)
    ]
    assert hidden_response.status_code == 404
    assert Project.objects.filter(pk=hidden_project.pk).exists()


def test_foreign_project_returns_not_found():
    owner = UserFactory()
    organization = OrganizationFactory(created_by=owner)
    foreign_project = ProjectFactory()
    client = authenticated_client(owner)

    response = client.get(project_detail_url(organization, foreign_project))

    assert response.status_code == 404
    assert Project.objects.filter(pk=foreign_project.pk).exists()


def test_same_slug_is_allowed_in_different_organizations():
    first_project = ProjectFactory(slug='shared-project')
    second_project = ProjectFactory(slug='shared-project')

    assert first_project.organization != second_project.organization
    assert first_project.slug == second_project.slug == 'shared-project'
    assert Project.objects.filter(slug='shared-project').count() == 2


def test_slug_conflict_in_organization_gets_numeric_suffix():
    owner = UserFactory()
    organization = OrganizationFactory(created_by=owner)
    client = authenticated_client(owner)

    first_response = client.post(
        project_list_url(organization),
        project_payload(name='API Gateway'),
        format='json',
    )
    second_response = client.post(
        project_list_url(organization),
        project_payload(name='API Gateway'),
        format='json',
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 201
    assert {first_response.data['slug'], second_response.data['slug']} == {
        'api-gateway',
        'api-gateway-2',
    }
    assert Project.objects.filter(organization=organization).count() == 2


def test_patch_cannot_move_project_to_another_organization():
    owner = UserFactory()
    organization = OrganizationFactory(created_by=owner)
    project = ProjectFactory(organization=organization)
    other_organization = OrganizationFactory()
    client = authenticated_client(owner)

    response = client.patch(
        project_detail_url(organization, project),
        {'organization': str(other_organization.pk)},
        format='json',
    )

    assert response.status_code == 400
    project.refresh_from_db()
    assert project.organization == organization


def test_delete_deactivates_project_without_deleting_it():
    owner = UserFactory()
    organization = OrganizationFactory(created_by=owner)
    project = ProjectFactory(organization=organization)
    client = authenticated_client(owner)

    response = client.delete(project_detail_url(organization, project))

    assert response.status_code == 204
    project.refresh_from_db()
    assert project.is_active is False
    assert Project.objects.filter(pk=project.pk).exists()
    assert client.get(project_detail_url(organization, project)).status_code == 404


def test_inactive_membership_does_not_grant_project_access():
    organization = OrganizationFactory()
    project = ProjectFactory(organization=organization)
    user = UserFactory()
    membership = MembershipFactory(
        organization=organization,
        user=user,
        role=Membership.Role.OWNER,
        is_active=False,
    )
    client = authenticated_client(user)

    list_response = client.get(project_list_url(organization))
    detail_response = client.get(project_detail_url(organization, project))

    assert list_response.status_code == 404
    assert detail_response.status_code == 404
    membership.refresh_from_db()
    assert membership.is_active is False
    assert Project.objects.filter(pk=project.pk).exists()
