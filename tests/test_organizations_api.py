import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from organizations.exceptions import MembershipAlreadyExistsError
from organizations.models import Membership, Organization
from organizations.services import add_member
from tests.factories import MembershipFactory, OrganizationFactory, UserFactory

pytestmark = pytest.mark.django_db


def authenticated_client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def members_url(organization):
    return reverse('organization-members', kwargs={'pk': organization.pk})


def member_detail_url(organization, membership):
    return reverse(
        'organization-member-detail',
        kwargs={
            'pk': organization.pk,
            'membership_id': membership.pk,
        },
    )


def test_create_organization_creates_owner_membership():
    user = UserFactory()
    client = authenticated_client(user)

    response = client.post(
        reverse('organization-list'),
        {'name': 'Security Team'},
        format='json',
    )

    assert response.status_code == 201
    organization = Organization.objects.get(pk=response.data['id'])
    assert organization.created_by == user
    assert organization.slug == 'security-team'
    membership = Membership.objects.get(
        organization=organization,
        user=user,
    )
    assert membership.role == Membership.Role.OWNER
    assert membership.is_active is True


def test_user_sees_only_organizations_with_active_membership():
    user = UserFactory()
    visible_organization = OrganizationFactory(created_by=user)
    hidden_organization = OrganizationFactory()
    client = authenticated_client(user)

    response = client.get(reverse('organization-list'))

    assert response.status_code == 200
    returned_ids = {item['id'] for item in response.data}
    assert returned_ids == {str(visible_organization.pk)}
    assert str(hidden_organization.pk) not in returned_ids


def test_user_cannot_retrieve_another_users_organization():
    user = UserFactory()
    hidden_organization = OrganizationFactory()
    client = authenticated_client(user)

    response = client.get(
        reverse('organization-detail', kwargs={'pk': hidden_organization.pk})
    )

    assert response.status_code == 404
    assert Organization.objects.filter(pk=hidden_organization.pk).exists()


def test_user_cannot_list_members_of_another_organization():
    user = UserFactory()
    hidden_organization = OrganizationFactory()
    client = authenticated_client(user)

    response = client.get(members_url(hidden_organization))

    assert response.status_code == 404
    assert hidden_organization.memberships.exists()


def test_viewer_cannot_add_members():
    organization = OrganizationFactory()
    viewer = UserFactory()
    MembershipFactory(
        organization=organization,
        user=viewer,
        role=Membership.Role.VIEWER,
    )
    new_user = UserFactory()
    client = authenticated_client(viewer)

    response = client.post(
        members_url(organization),
        {'user_id': new_user.pk, 'role': Membership.Role.ANALYST},
        format='json',
    )

    assert response.status_code == 403
    assert not Membership.objects.filter(
        organization=organization,
        user=new_user,
    ).exists()


def test_owner_can_add_member():
    owner = UserFactory()
    organization = OrganizationFactory(created_by=owner)
    new_user = UserFactory()
    client = authenticated_client(owner)

    response = client.post(
        members_url(organization),
        {'user_id': new_user.pk, 'role': Membership.Role.ANALYST},
        format='json',
    )

    assert response.status_code == 201
    membership = Membership.objects.get(
        organization=organization,
        user=new_user,
    )
    assert response.data['id'] == str(membership.pk)
    assert membership.role == Membership.Role.ANALYST
    assert membership.is_active is True


def test_duplicate_membership_is_rejected():
    organization = OrganizationFactory()
    user = UserFactory()
    original_membership = MembershipFactory(
        organization=organization,
        user=user,
        role=Membership.Role.VIEWER,
    )

    with pytest.raises(MembershipAlreadyExistsError):
        add_member(
            organization=organization,
            user=user,
            role=Membership.Role.ANALYST,
        )

    assert Membership.objects.filter(
        organization=organization,
        user=user,
    ).count() == 1
    original_membership.refresh_from_db()
    assert original_membership.role == Membership.Role.VIEWER


def test_owner_can_change_member_role():
    owner = UserFactory()
    organization = OrganizationFactory(created_by=owner)
    membership = MembershipFactory(
        organization=organization,
        role=Membership.Role.VIEWER,
    )
    client = authenticated_client(owner)

    response = client.patch(
        member_detail_url(organization, membership),
        {'role': Membership.Role.SECURITY_MANAGER},
        format='json',
    )

    assert response.status_code == 200
    membership.refresh_from_db()
    assert membership.role == Membership.Role.SECURITY_MANAGER


def test_non_owner_cannot_change_member_role():
    organization = OrganizationFactory()
    analyst = UserFactory()
    MembershipFactory(
        organization=organization,
        user=analyst,
        role=Membership.Role.ANALYST,
    )
    target_membership = MembershipFactory(
        organization=organization,
        role=Membership.Role.VIEWER,
    )
    client = authenticated_client(analyst)

    response = client.patch(
        member_detail_url(organization, target_membership),
        {'role': Membership.Role.DEVELOPER},
        format='json',
    )

    assert response.status_code == 403
    target_membership.refresh_from_db()
    assert target_membership.role == Membership.Role.VIEWER


def test_last_active_owner_cannot_be_demoted():
    owner = UserFactory()
    organization = OrganizationFactory(created_by=owner)
    owner_membership = Membership.objects.get(
        organization=organization,
        user=owner,
    )
    client = authenticated_client(owner)

    response = client.patch(
        member_detail_url(organization, owner_membership),
        {'role': Membership.Role.VIEWER},
        format='json',
    )

    assert response.status_code == 400
    owner_membership.refresh_from_db()
    assert owner_membership.role == Membership.Role.OWNER
    assert owner_membership.is_active is True


def test_last_active_owner_cannot_be_removed():
    owner = UserFactory()
    organization = OrganizationFactory(created_by=owner)
    owner_membership = Membership.objects.get(
        organization=organization,
        user=owner,
    )
    client = authenticated_client(owner)

    response = client.delete(member_detail_url(organization, owner_membership))

    assert response.status_code == 400
    assert Membership.objects.filter(pk=owner_membership.pk).exists()


def test_owner_can_be_removed_when_another_active_owner_exists():
    owner = UserFactory()
    organization = OrganizationFactory(created_by=owner)
    second_owner = MembershipFactory(
        organization=organization,
        role=Membership.Role.OWNER,
        is_active=True,
    )
    client = authenticated_client(owner)

    response = client.delete(member_detail_url(organization, second_owner))

    assert response.status_code == 204
    assert not Membership.objects.filter(pk=second_owner.pk).exists()
    assert Membership.objects.filter(
        organization=organization,
        role=Membership.Role.OWNER,
        is_active=True,
    ).count() == 1


def test_membership_from_another_organization_cannot_be_changed():
    owner = UserFactory()
    organization = OrganizationFactory(created_by=owner)
    other_membership = MembershipFactory()
    client = authenticated_client(owner)

    response = client.patch(
        member_detail_url(organization, other_membership),
        {'role': Membership.Role.ANALYST},
        format='json',
    )

    assert response.status_code == 404
    other_membership.refresh_from_db()
    assert other_membership.role == Membership.Role.VIEWER


def test_inactive_membership_does_not_grant_access():
    organization = OrganizationFactory()
    user = UserFactory()
    membership = MembershipFactory(
        organization=organization,
        user=user,
        is_active=False,
    )
    client = authenticated_client(user)

    list_response = client.get(reverse('organization-list'))
    detail_response = client.get(
        reverse('organization-detail', kwargs={'pk': organization.pk})
    )
    members_response = client.get(members_url(organization))

    assert list_response.status_code == 200
    assert list_response.data == []
    assert detail_response.status_code == 404
    assert members_response.status_code == 404
    membership.refresh_from_db()
    assert membership.is_active is False


def test_anonymous_user_receives_unauthorized():
    organization = OrganizationFactory()
    client = APIClient()

    list_response = client.get(reverse('organization-list'))
    detail_response = client.get(
        reverse('organization-detail', kwargs={'pk': organization.pk})
    )

    assert list_response.status_code == 401
    assert detail_response.status_code == 401
    assert Organization.objects.filter(pk=organization.pk).exists()
