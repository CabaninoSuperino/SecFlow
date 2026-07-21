class ProjectDomainError(Exception):
    """Base exception for project business rules."""


class ProjectPermissionDeniedError(ProjectDomainError):
    """Raised when a membership role cannot perform a project operation."""


class ProjectValidationError(ProjectDomainError):
    """Raised when project data violates a business rule."""


class ProjectSlugConflictError(ProjectDomainError):
    """Raised when a project slug conflicts after normalization."""
