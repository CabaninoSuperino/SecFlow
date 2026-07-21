class NotificationDomainError(Exception):
    """Base exception for SLA and notification business rules."""


class NotificationPermissionDeniedError(NotificationDomainError):
    """Raised when an active membership cannot manage SLA policies."""


class NotificationValidationError(NotificationDomainError):
    """Raised for invalid SLA or notification data."""


class DuplicateSlaPolicyError(NotificationValidationError):
    """Raised when an active SLA policy already exists."""
