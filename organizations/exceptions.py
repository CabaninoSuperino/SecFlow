class OrganizationDomainError(Exception):
    """Base exception for organization and membership business rules."""


class OrganizationSlugAlreadyExistsError(OrganizationDomainError):
    """Raised when an organization slug is already occupied."""


class MembershipAlreadyExistsError(OrganizationDomainError):
    """Raised when a user already has a membership in an organization."""


class MembershipPermissionDeniedError(OrganizationDomainError):
    """Raised when an active owner is required for an operation."""


class LastActiveOwnerError(OrganizationDomainError):
    """Raised when an operation would leave no active organization owner."""


class InvalidMembershipRoleError(OrganizationDomainError):
    """Raised when a role is not one of the supported membership roles."""
