from rest_framework.exceptions import APIException


class FindingDomainError(Exception):
    """Base exception for finding workflow rules."""


class FindingValidationError(FindingDomainError):
    """Raised when workflow input or a transition is invalid."""


class FindingPermissionDeniedError(FindingDomainError):
    """Raised when an active membership cannot perform an operation."""


class FindingVersionConflictError(FindingDomainError):
    """Raised when optimistic locking detects a stale Finding version."""


class FindingConflictResponse(APIException):
    status_code = 409
    default_detail = 'The finding was changed by another request.'
    default_code = 'finding_version_conflict'
