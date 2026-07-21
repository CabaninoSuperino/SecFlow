class AssetDomainError(Exception):
    """Base exception for asset business rules."""


class AssetPermissionDeniedError(AssetDomainError):
    """Raised when a membership role cannot perform an asset operation."""


class AssetValidationError(AssetDomainError):
    """Raised when asset data violates a business rule."""


class InvalidAssetIdentifierError(AssetValidationError):
    """Raised when an asset identifier is invalid for its type."""


class DuplicateAssetError(AssetDomainError):
    """Raised when an asset identifier already exists in a project."""
