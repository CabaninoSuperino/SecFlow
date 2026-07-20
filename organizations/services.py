from uuid import UUID

from django.db import IntegrityError, transaction

from users.models import User

from .exceptions import (
    InvalidMembershipRoleError,
    LastActiveOwnerError,
    MembershipAlreadyExistsError,
    MembershipPermissionDeniedError,
    OrganizationSlugAlreadyExistsError,
)
from .models import Membership, Organization


def _validate_role(role: str) -> None:
    if role not in Membership.Role.values:
        raise InvalidMembershipRoleError(f'Unsupported membership role: {role}')


def _lock_organization(organization_id: UUID) -> Organization:
    return Organization.objects.select_for_update().get(pk=organization_id)


def _require_active_owner_locked(
    *,
    organization: Organization,
    user: User,
) -> Membership:
    membership = (
        Membership.objects.select_for_update()
        .filter(
            organization=organization,
            user=user,
            role=Membership.Role.OWNER,
            is_active=True,
        )
        .first()
    )
    if membership is None:
        raise MembershipPermissionDeniedError(
            'Only an active organization owner can perform this action.'
        )
    return membership


def _active_owner_count_locked(organization: Organization) -> int:
    owner_ids = Membership.objects.select_for_update().filter(
        organization=organization,
        role=Membership.Role.OWNER,
        is_active=True,
    ).values_list('pk', flat=True)
    return len(list(owner_ids))


def _create_membership(
    *,
    organization: Organization,
    user: User,
    role: str,
) -> Membership:
    _validate_role(role)

    if Membership.objects.filter(
        organization=organization,
        user=user,
    ).exists():
        raise MembershipAlreadyExistsError(
            'The user already has a membership in this organization.'
        )

    try:
        with transaction.atomic():
            return Membership.objects.create(
                organization=organization,
                user=user,
                role=role,
            )
    except IntegrityError as error:
        raise MembershipAlreadyExistsError(
            'The user already has a membership in this organization.'
        ) from error


@transaction.atomic
def create_organization(
    *,
    user: User,
    name: str,
    slug: str | None = None,
) -> Organization:
    try:
        with transaction.atomic():
            organization = Organization.objects.create(
                name=name,
                slug=slug or '',
                created_by=user,
            )
    except IntegrityError as error:
        raise OrganizationSlugAlreadyExistsError(
            'An organization with this slug already exists.'
        ) from error

    _create_membership(
        organization=organization,
        user=user,
        role=Membership.Role.OWNER,
    )
    return organization


@transaction.atomic
def add_member(
    *,
    organization: Organization,
    user: User,
    role: str,
) -> Membership:
    locked_organization = _lock_organization(organization.pk)
    return _create_membership(
        organization=locked_organization,
        user=user,
        role=role,
    )


@transaction.atomic
def add_member_as_owner(
    *,
    organization: Organization,
    user: User,
    role: str,
    acting_user: User,
) -> Membership:
    locked_organization = _lock_organization(organization.pk)
    _require_active_owner_locked(
        organization=locked_organization,
        user=acting_user,
    )
    return _create_membership(
        organization=locked_organization,
        user=user,
        role=role,
    )


@transaction.atomic
def change_member_role(
    *,
    membership: Membership,
    new_role: str,
    acting_user: User,
) -> Membership:
    _validate_role(new_role)
    locked_organization = _lock_organization(membership.organization_id)
    locked_membership = Membership.objects.select_for_update().get(
        pk=membership.pk,
        organization=locked_organization,
    )
    _require_active_owner_locked(
        organization=locked_organization,
        user=acting_user,
    )

    if (
        locked_membership.is_active
        and locked_membership.role == Membership.Role.OWNER
        and new_role != Membership.Role.OWNER
    ):
        active_owner_count = _active_owner_count_locked(locked_organization)
        if active_owner_count == 1:
            raise LastActiveOwnerError(
                'The last active owner cannot be assigned another role.'
            )

    locked_membership.role = new_role
    locked_membership.save(update_fields=('role',))
    return locked_membership


@transaction.atomic
def remove_member(
    *,
    membership: Membership,
    acting_user: User,
) -> None:
    locked_organization = _lock_organization(membership.organization_id)
    locked_membership = Membership.objects.select_for_update().get(
        pk=membership.pk,
        organization=locked_organization,
    )
    _require_active_owner_locked(
        organization=locked_organization,
        user=acting_user,
    )

    if (
        locked_membership.is_active
        and locked_membership.role == Membership.Role.OWNER
    ):
        active_owner_count = _active_owner_count_locked(locked_organization)
        if active_owner_count == 1:
            raise LastActiveOwnerError(
                'The last active owner cannot be removed.'
            )

    locked_membership.delete()
