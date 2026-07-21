class ScanDomainError(Exception):
    """Base exception for scan upload and processing rules."""


class ScanPermissionDeniedError(ScanDomainError):
    """Raised when the active membership cannot upload or process scans."""


class ScanUploadValidationError(ScanDomainError):
    """Raised when an uploaded file fails safety validation."""


class DuplicateScanError(ScanDomainError):
    """Raised when a report with the same hash already exists in a project."""


class ScanFormatError(ScanDomainError):
    """Raised when a report does not match the supported JSON format."""


class FindingEntryError(ScanFormatError):
    """Raised for one invalid finding entry without aborting other entries."""
