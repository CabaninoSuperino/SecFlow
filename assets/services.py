import ipaddress
from typing import Any
from uuid import UUID

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import URLValidator
from django.db import IntegrityError, transaction

from organizations.access import active_membership_has_role
from organizations.models import Membership, Organization
from projects.models import Project
from users.models import User

from .exceptions import (
    AssetPermissionDeniedError,
    AssetValidationError,
    DuplicateAssetError,
    InvalidAssetIdentifierError,
)
from .models import Asset

ASSET_EDITOR_ROLES = (
    Membership.Role.OWNER,
    Membership.Role.SECURITY_MANAGER,
    Membership.Role.ANALYST,
)
ASSET_MANAGER_ROLES = (
    Membership.Role.OWNER,
    Membership.Role.SECURITY_MANAGER,
)
ASSET_UPDATE_FIELDS = frozenset(
    {
        'name',
        'asset_type',
        'identifier',
        'criticality',
        'internet_exposed',
        'description',
    }
)


def _validate_choices(*, asset_type: str, criticality: str) -> None:
    if asset_type not in Asset.AssetType.values:
        raise AssetValidationError(f'Unsupported asset type: {asset_type}.')
    if criticality not in Asset.Criticality.values:
        raise AssetValidationError(f'Unsupported asset criticality: {criticality}.')


def normalize_identifier(*, asset_type: str, identifier: str) -> str:
    normalized_identifier = identifier.strip()
    if not normalized_identifier:
        raise InvalidAssetIdentifierError('Asset identifier cannot be empty.')

    if asset_type == Asset.AssetType.IP_ADDRESS:
        try:
            return str(ipaddress.ip_address(normalized_identifier))
        except ValueError as error:
            raise InvalidAssetIdentifierError(
                'Enter a valid IPv4 or IPv6 address.'
            ) from error

    if asset_type in {Asset.AssetType.DOMAIN, Asset.AssetType.HOSTNAME}:
        normalized_identifier = normalized_identifier.lower().rstrip('.')
        if not normalized_identifier:
            raise InvalidAssetIdentifierError(
                'Domain or hostname cannot be empty.'
            )
        return normalized_identifier

    if asset_type == Asset.AssetType.WEB_APPLICATION:
        validator = URLValidator(schemes=('http', 'https'))
        try:
            validator(normalized_identifier)
        except DjangoValidationError as error:
            raise InvalidAssetIdentifierError(
                'Enter a valid HTTP or HTTPS URL.'
            ) from error

    return normalized_identifier


def _lock_organization(organization_id: UUID) -> Organization:
    return Organization.objects.select_for_update().get(pk=organization_id)


def _lock_project(project: Project) -> tuple[Organization, Project]:
    organization = _lock_organization(project.organization_id)
    locked_project = Project.objects.select_for_update().get(
        pk=project.pk,
        organization=organization,
    )
    if not locked_project.is_active:
        raise AssetValidationError('Assets cannot be managed in an inactive project.')
    return organization, locked_project


def _require_role(
    *,
    organization: Organization,
    user: User,
    roles: tuple[str, ...],
) -> None:
    if not active_membership_has_role(
        organization=organization,
        user=user,
        roles=roles,
        for_update=True,
    ):
        raise AssetPermissionDeniedError(
            'The active organization membership does not allow this asset operation.'
        )


def _validate_update_fields(validated_data: dict[str, Any]) -> None:
    unsupported_fields = set(validated_data) - ASSET_UPDATE_FIELDS
    if unsupported_fields:
        fields = ', '.join(sorted(unsupported_fields))
        raise AssetValidationError(f'Asset fields cannot be changed: {fields}.')


def _ensure_identifier_is_available(
    *,
    project: Project,
    asset_type: str,
    identifier: str,
    exclude_pk: UUID | None = None,
) -> None:
    queryset = Asset.objects.filter(
        project=project,
        asset_type=asset_type,
        identifier=identifier,
    )
    if exclude_pk is not None:
        queryset = queryset.exclude(pk=exclude_pk)
    if queryset.exists():
        raise DuplicateAssetError(
            'An asset with this type and identifier already exists in the project.'
        )


@transaction.atomic
def create_asset(
    *,
    project: Project,
    user: User,
    name: str,
    asset_type: str,
    identifier: str,
    criticality: str,
    internet_exposed: bool = False,
    description: str = '',
) -> Asset:
    organization, locked_project = _lock_project(project)
    _require_role(
        organization=organization,
        user=user,
        roles=ASSET_EDITOR_ROLES,
    )
    _validate_choices(asset_type=asset_type, criticality=criticality)
    normalized_identifier = normalize_identifier(
        asset_type=asset_type,
        identifier=identifier,
    )
    _ensure_identifier_is_available(
        project=locked_project,
        asset_type=asset_type,
        identifier=normalized_identifier,
    )

    try:
        with transaction.atomic():
            return Asset.objects.create(
                project=locked_project,
                name=name,
                asset_type=asset_type,
                identifier=normalized_identifier,
                criticality=criticality,
                internet_exposed=internet_exposed,
                description=description,
                created_by=user,
            )
    except IntegrityError as error:
        raise DuplicateAssetError(
            'An asset with this type and identifier already exists in the project.'
        ) from error


@transaction.atomic
def update_asset(
    *,
    asset: Asset,
    acting_user: User,
    **validated_data: Any,
) -> Asset:
    _validate_update_fields(validated_data)
    organization, locked_project = _lock_project(asset.project)
    locked_asset = Asset.objects.select_for_update().get(
        pk=asset.pk,
        project=locked_project,
    )
    _require_role(
        organization=organization,
        user=acting_user,
        roles=ASSET_EDITOR_ROLES,
    )
    if not locked_asset.is_active:
        raise AssetValidationError('Inactive assets cannot be updated.')

    asset_type = validated_data.get('asset_type', locked_asset.asset_type)
    criticality = validated_data.get('criticality', locked_asset.criticality)
    _validate_choices(asset_type=asset_type, criticality=criticality)
    identifier = validated_data.get('identifier', locked_asset.identifier)
    normalized_identifier = normalize_identifier(
        asset_type=asset_type,
        identifier=identifier,
    )
    validated_data['identifier'] = normalized_identifier
    _ensure_identifier_is_available(
        project=locked_project,
        asset_type=asset_type,
        identifier=normalized_identifier,
        exclude_pk=locked_asset.pk,
    )

    for field, value in validated_data.items():
        setattr(locked_asset, field, value)

    try:
        with transaction.atomic():
            locked_asset.save(update_fields=(*validated_data.keys(), 'updated_at'))
    except IntegrityError as error:
        raise DuplicateAssetError(
            'An asset with this type and identifier already exists in the project.'
        ) from error
    return locked_asset


@transaction.atomic
def deactivate_asset(
    *,
    asset: Asset,
    acting_user: User,
) -> Asset:
    organization, locked_project = _lock_project(asset.project)
    locked_asset = Asset.objects.select_for_update().get(
        pk=asset.pk,
        project=locked_project,
    )
    _require_role(
        organization=organization,
        user=acting_user,
        roles=ASSET_MANAGER_ROLES,
    )
    locked_asset.is_active = False
    locked_asset.save(update_fields=('is_active', 'updated_at'))
    return locked_asset
