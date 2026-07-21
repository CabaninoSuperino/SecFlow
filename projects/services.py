from typing import Any
from uuid import UUID

from django.db import IntegrityError, transaction

from organizations.access import active_membership_has_role
from organizations.models import Membership, Organization
from users.models import User

from .exceptions import (
    ProjectPermissionDeniedError,
    ProjectSlugConflictError,
    ProjectValidationError,
)
from .models import Project

PROJECT_MANAGER_ROLES = (
    Membership.Role.OWNER,
    Membership.Role.SECURITY_MANAGER,
)
PROJECT_UPDATE_FIELDS = frozenset({'name', 'slug', 'description'})


def _lock_organization(organization_id: UUID) -> Organization:
    return Organization.objects.select_for_update().get(pk=organization_id)


def _require_project_manager(
    *,
    organization: Organization,
    user: User,
) -> None:
    if not active_membership_has_role(
        organization=organization,
        user=user,
        roles=PROJECT_MANAGER_ROLES,
        for_update=True,
    ):
        raise ProjectPermissionDeniedError(
            'Only an active owner or security manager can manage projects.'
        )


def _validate_update_fields(validated_data: dict[str, Any]) -> None:
    unsupported_fields = set(validated_data) - PROJECT_UPDATE_FIELDS
    if unsupported_fields:
        fields = ', '.join(sorted(unsupported_fields))
        raise ProjectValidationError(f'Project fields cannot be changed: {fields}.')


@transaction.atomic
def create_project(
    *,
    organization: Organization,
    user: User,
    name: str,
    slug: str | None = None,
    description: str = '',
) -> Project:
    locked_organization = _lock_organization(organization.pk)
    _require_project_manager(organization=locked_organization, user=user)
    available_slug = Project.available_slug(
        organization_id=locked_organization.pk,
        source=slug or name,
    )

    try:
        with transaction.atomic():
            return Project.objects.create(
                organization=locked_organization,
                name=name,
                slug=available_slug,
                description=description,
                created_by=user,
            )
    except IntegrityError as error:
        raise ProjectSlugConflictError(
            'A project with this slug already exists in the organization.'
        ) from error


@transaction.atomic
def update_project(
    *,
    project: Project,
    acting_user: User,
    **validated_data: Any,
) -> Project:
    _validate_update_fields(validated_data)
    locked_organization = _lock_organization(project.organization_id)
    locked_project = Project.objects.select_for_update().get(
        pk=project.pk,
        organization=locked_organization,
    )
    _require_project_manager(
        organization=locked_organization,
        user=acting_user,
    )
    if not locked_project.is_active:
        raise ProjectValidationError('Inactive projects cannot be updated.')

    if 'slug' in validated_data:
        validated_data['slug'] = Project.available_slug(
            organization_id=locked_organization.pk,
            source=validated_data['slug'],
            exclude_pk=locked_project.pk,
        )

    for field, value in validated_data.items():
        setattr(locked_project, field, value)

    try:
        with transaction.atomic():
            locked_project.save(update_fields=(*validated_data.keys(), 'updated_at'))
    except IntegrityError as error:
        raise ProjectSlugConflictError(
            'A project with this slug already exists in the organization.'
        ) from error
    return locked_project


@transaction.atomic
def deactivate_project(
    *,
    project: Project,
    acting_user: User,
) -> Project:
    locked_organization = _lock_organization(project.organization_id)
    locked_project = Project.objects.select_for_update().get(
        pk=project.pk,
        organization=locked_organization,
    )
    _require_project_manager(
        organization=locked_organization,
        user=acting_user,
    )
    locked_project.is_active = False
    locked_project.save(update_fields=('is_active', 'updated_at'))
    return locked_project
