import hashlib
import json
from pathlib import PurePath

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from assets.exceptions import AssetDomainError, DuplicateAssetError
from assets.models import Asset
from assets.services import create_asset, normalize_identifier
from findings.services import process_finding
from organizations.access import active_membership_has_role
from organizations.models import Membership, Organization
from projects.models import Project
from users.models import User

from .exceptions import (
    DuplicateScanError,
    FindingEntryError,
    ScanFormatError,
    ScanPermissionDeniedError,
    ScanUploadValidationError,
)
from .models import Scan
from .report_format import parse_finding, parse_report

SCAN_UPLOADER_ROLES = (
    Membership.Role.OWNER,
    Membership.Role.SECURITY_MANAGER,
    Membership.Role.ANALYST,
)
ALLOWED_JSON_MIME_TYPES = frozenset(
    {
        'application/json',
        'application/octet-stream',
        'text/json',
        'text/plain',
    }
)


def hash_uploaded_file(uploaded_file) -> str:
    digest = hashlib.sha256()
    for chunk in uploaded_file.chunks():
        digest.update(chunk)
    uploaded_file.seek(0)
    return digest.hexdigest()


def validate_scan_upload(uploaded_file) -> tuple[str, str]:
    if uploaded_file is None:
        raise ScanUploadValidationError('A JSON report file is required.')

    original_filename = str(uploaded_file.name).replace('\\', '/').rsplit('/', 1)[-1]
    if not original_filename or PurePath(original_filename).suffix.lower() != '.json':
        raise ScanUploadValidationError('Only files with the .json extension are allowed.')
    if len(original_filename) > 255:
        raise ScanUploadValidationError('The original filename is too long.')
    if uploaded_file.size > settings.SCAN_MAX_UPLOAD_SIZE:
        raise ScanUploadValidationError(
            f'The report exceeds the {settings.SCAN_MAX_UPLOAD_SIZE}-byte limit.'
        )

    content_type = (getattr(uploaded_file, 'content_type', '') or '').lower()
    if content_type and content_type not in ALLOWED_JSON_MIME_TYPES:
        raise ScanUploadValidationError('The file MIME type is not compatible with JSON.')
    return original_filename, hash_uploaded_file(uploaded_file)


def _require_upload_role(*, organization: Organization, user: User) -> None:
    if not active_membership_has_role(
        organization=organization,
        user=user,
        roles=SCAN_UPLOADER_ROLES,
        for_update=True,
    ):
        raise ScanPermissionDeniedError(
            'The active organization membership does not allow scan uploads.'
        )


def enqueue_scan(scan_id) -> None:
    from .tasks import process_scan

    updated = Scan.objects.filter(
        pk=scan_id,
        status=Scan.Status.UPLOADED,
    ).update(status=Scan.Status.QUEUED)
    if updated:
        process_scan.delay(str(scan_id))


def upload_scan(*, project: Project, user: User, uploaded_file) -> Scan:
    original_filename, file_sha256 = validate_scan_upload(uploaded_file)

    with transaction.atomic():
        organization = Organization.objects.select_for_update().get(
            pk=project.organization_id
        )
        locked_project = Project.objects.select_for_update().get(
            pk=project.pk,
            organization=organization,
            is_active=True,
        )
        _require_upload_role(organization=organization, user=user)
        if Scan.objects.filter(
            project=locked_project,
            file_sha256=file_sha256,
        ).exists():
            raise DuplicateScanError(
                'This report has already been uploaded to the project.'
            )

        scan = Scan.objects.create(
            project=locked_project,
            uploaded_by=user,
            source_file=uploaded_file,
            original_filename=original_filename,
            file_sha256=file_sha256,
            status=Scan.Status.UPLOADED,
        )
        transaction.on_commit(lambda: enqueue_scan(scan.pk))
    return scan


def _mark_failed(scan: Scan, message: str) -> None:
    scan.status = Scan.Status.FAILED
    scan.error_message = message
    scan.completed_at = timezone.now()
    scan.save(
        update_fields=(
            'status',
            'error_message',
            'completed_at',
            'scanner',
            'processed_findings',
            'created_findings',
            'updated_findings',
            'ignored_findings',
            'error_findings',
            'total_findings',
            'updated_at',
        )
    )


def _load_report(scan: Scan):
    try:
        with scan.source_file.open('rb') as report_file:
            return json.load(report_file)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise ScanFormatError('The report is not valid JSON.') from error


def _resolve_asset(*, scan: Scan, asset_data: dict) -> Asset:
    organization = scan.project.organization
    if not active_membership_has_role(
        organization=organization,
        user=scan.uploaded_by,
        roles=SCAN_UPLOADER_ROLES,
        for_update=True,
    ):
        raise ScanPermissionDeniedError(
            'The scan uploader is no longer authorized to process reports.'
        )

    try:
        normalized_identifier = normalize_identifier(
            asset_type=asset_data['asset_type'],
            identifier=asset_data['identifier'],
        )
    except AssetDomainError as error:
        raise ScanFormatError('The report contains an invalid asset identifier.') from error

    existing_asset = Asset.objects.filter(
        project=scan.project,
        asset_type=asset_data['asset_type'],
        identifier=normalized_identifier,
    ).first()
    if existing_asset is not None:
        return existing_asset

    try:
        return create_asset(
            project=scan.project,
            user=scan.uploaded_by,
            **asset_data,
        )
    except DuplicateAssetError:
        return Asset.objects.get(
            project=scan.project,
            asset_type=asset_data['asset_type'],
            identifier=normalized_identifier,
        )
    except AssetDomainError as error:
        raise ScanFormatError('The report asset could not be created.') from error


@transaction.atomic
def process_scan_report(scan_id) -> Scan | None:
    scan = (
        Scan.objects.select_for_update()
        .select_related('project__organization', 'uploaded_by')
        .filter(pk=scan_id)
        .first()
    )
    if scan is None or scan.status == Scan.Status.COMPLETED:
        return scan

    scan.status = Scan.Status.PROCESSING
    scan.started_at = timezone.now()
    scan.completed_at = None
    scan.error_message = ''
    scan.scanner = ''
    scan.processed_findings = 0
    scan.created_findings = 0
    scan.updated_findings = 0
    scan.ignored_findings = 0
    scan.error_findings = 0
    scan.total_findings = 0
    scan.save(
        update_fields=(
            'status',
            'started_at',
            'completed_at',
            'error_message',
            'scanner',
            'processed_findings',
            'created_findings',
            'updated_findings',
            'ignored_findings',
            'error_findings',
            'total_findings',
            'updated_at',
        )
    )

    try:
        report = parse_report(_load_report(scan))
        scan.scanner = report.scanner
        scan.total_findings = len(report.findings)
        asset = _resolve_asset(scan=scan, asset_data=report.asset)
    except (ScanFormatError, ScanPermissionDeniedError):
        _mark_failed(scan, 'The report format or processing authorization is invalid.')
        return scan

    counters = {'created': 0, 'updated': 0, 'ignored': 0, 'error': 0}
    detected_at = timezone.now()
    for raw_finding in report.findings:
        try:
            finding_data = parse_finding(raw_finding)
            with transaction.atomic():
                outcome = process_finding(
                    scan=scan,
                    asset=asset,
                    scanner=report.scanner,
                    finding_data=finding_data,
                    raw_data=raw_finding,
                    detected_at=detected_at,
                )
            counters[outcome] += 1
        except FindingEntryError:
            counters['error'] += 1

    successful = counters['created'] + counters['updated'] + counters['ignored']
    scan.processed_findings = successful
    scan.created_findings = counters['created']
    scan.updated_findings = counters['updated']
    scan.ignored_findings = counters['ignored']
    scan.error_findings = counters['error']
    scan.completed_at = timezone.now()

    if counters['error'] == 0:
        scan.status = Scan.Status.COMPLETED
        scan.error_message = ''
    elif successful:
        scan.status = Scan.Status.PARTIALLY_COMPLETED
        scan.error_message = 'One or more finding entries could not be processed.'
    else:
        scan.status = Scan.Status.FAILED
        scan.error_message = 'No finding entries could be processed.'

    scan.save(
        update_fields=(
            'status',
            'scanner',
            'processed_findings',
            'created_findings',
            'updated_findings',
            'ignored_findings',
            'error_findings',
            'total_findings',
            'error_message',
            'completed_at',
            'updated_at',
        )
    )
    return scan


@transaction.atomic
def mark_scan_failed(scan_id) -> None:
    scan = Scan.objects.select_for_update().filter(pk=scan_id).first()
    if scan is not None and scan.status != Scan.Status.COMPLETED:
        _mark_failed(scan, 'Scan processing failed due to an internal error.')
