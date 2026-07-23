from django.db import transaction

from auditlog.services import record_audit_event
from assets.models import Asset
from scans.models import Scan

from .fingerprints import build_finding_fingerprint
from .models import Finding, ScanOccurrence
from .workflow import (
    assign_finding,
    available_finding_transitions,
    cancel_remediation_task,
    complete_remediation_task,
    create_finding_comment,
    create_remediation_task,
    start_remediation_task,
    transition_finding,
    update_finding_deadline,
)

__all__ = (
    'assign_finding',
    'available_finding_transitions',
    'cancel_remediation_task',
    'complete_remediation_task',
    'create_finding_comment',
    'create_remediation_task',
    'process_finding',
    'start_remediation_task',
    'transition_finding',
    'update_finding_deadline',
)


@transaction.atomic
def process_finding(
    *,
    scan: Scan,
    asset: Asset,
    scanner: str,
    finding_data: dict,
    raw_data: dict,
    detected_at,
) -> str:
    fingerprint = build_finding_fingerprint(
        project_id=scan.project_id,
        asset_id=asset.pk,
        scanner=scanner,
        external_id=finding_data['external_id'],
        title=finding_data['title'],
        protocol=finding_data['protocol'],
        port=finding_data['port'],
        endpoint=finding_data['endpoint'],
    )
    finding = (
        Finding.objects.select_for_update()
        .filter(project_id=scan.project_id, fingerprint=fingerprint)
        .first()
    )

    if finding is not None and ScanOccurrence.objects.filter(
        scan=scan,
        finding=finding,
    ).exists():
        return 'ignored'

    if finding is None:
        finding = Finding.objects.create(
            project_id=scan.project_id,
            asset=asset,
            scanner=scanner,
            fingerprint=fingerprint,
            first_seen_at=detected_at,
            last_seen_at=detected_at,
            **finding_data,
        )
        result = 'created'
    else:
        old_status = finding.status
        old_version = finding.version
        for field, value in finding_data.items():
            setattr(finding, field, value)
        finding.asset = asset
        finding.scanner = scanner
        finding.last_seen_at = detected_at
        finding.times_detected += 1
        finding.is_active = True
        finding.version += 1
        if finding.status == Finding.Status.CLOSED:
            finding.status = Finding.Status.REOPENED
            finding.resolution_reason = ''
            finding.accepted_risk_expires_at = None
        finding.save(
            update_fields=(
                *finding_data.keys(),
                'asset',
                'scanner',
                'last_seen_at',
                'times_detected',
                'is_active',
                'status',
                'resolution_reason',
                'accepted_risk_expires_at',
                'version',
                'updated_at',
            )
        )
        if old_status != finding.status:
            record_audit_event(
                organization=scan.project.organization,
                actor=None,
                action='finding.status_changed',
                object_type='finding',
                object_id=finding.pk,
                old_values={'status': old_status, 'version': old_version},
                new_values={'status': finding.status, 'version': finding.version},
                metadata={'scan_id': scan.pk},
            )
            from notifications.services import create_finding_reopened_notifications

            create_finding_reopened_notifications(finding=finding, scan=scan)
        result = 'updated'

    ScanOccurrence.objects.create(
        scan=scan,
        finding=finding,
        raw_data=raw_data,
        detected_at=detected_at,
    )
    return result
