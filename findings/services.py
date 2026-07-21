from django.db import transaction

from assets.models import Asset
from scans.models import Scan

from .fingerprints import build_finding_fingerprint
from .models import Finding, ScanOccurrence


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
        for field, value in finding_data.items():
            setattr(finding, field, value)
        finding.asset = asset
        finding.scanner = scanner
        finding.last_seen_at = detected_at
        finding.times_detected += 1
        finding.is_active = True
        if finding.status == Finding.Status.CLOSED:
            finding.status = Finding.Status.REOPENED
        finding.save(
            update_fields=(
                *finding_data.keys(),
                'asset',
                'scanner',
                'last_seen_at',
                'times_detected',
                'is_active',
                'status',
                'updated_at',
            )
        )
        result = 'updated'

    ScanOccurrence.objects.create(
        scan=scan,
        finding=finding,
        raw_data=raw_data,
        detected_at=detected_at,
    )
    return result
