import json

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from auditlog.models import AuditEvent
from assets.models import Asset
from findings.fingerprints import build_finding_fingerprint
from findings.models import Finding, ScanOccurrence
from notifications.models import Notification
from scans.models import Scan
from scans.tasks import process_scan
from tests.factories import AssetFactory, ProjectFactory, ScanFactory

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def scan_media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


def valid_report(**overrides):
    report = {
        'scanner': 'secflow-demo',
        'asset': {
            'name': 'Server 01',
            'asset_type': Asset.AssetType.IP_ADDRESS,
            'identifier': '192.168.1.15',
            'criticality': Asset.Criticality.HIGH,
            'internet_exposed': True,
        },
        'findings': [
            {
                'external_id': 'SSH-001',
                'title': 'Outdated OpenSSH',
                'severity': Finding.Severity.HIGH,
                'protocol': 'tcp',
                'port': 22,
                'endpoint': 'ssh://192.168.1.15:22',
                'description': 'Unsupported OpenSSH version.',
                'recommendation': 'Upgrade OpenSSH.',
                'evidence': 'OpenSSH 7.2 detected',
            }
        ],
    }
    report.update(overrides)
    return report


def scan_for_report(report, *, project=None, status=Scan.Status.QUEUED):
    project = project or ProjectFactory()
    if isinstance(report, bytes):
        data = report
    else:
        data = json.dumps(report).encode()
    return ScanFactory(
        project=project,
        uploaded_by=project.created_by,
        source_file=SimpleUploadedFile(
            'report.json',
            data,
            content_type='application/json',
        ),
        status=status,
    )


def run_scan(scan):
    process_scan.run(str(scan.pk))
    scan.refresh_from_db()
    return scan


def test_valid_report_creates_asset_finding_and_occurrence():
    scan = run_scan(scan_for_report(valid_report()))

    asset = Asset.objects.get(project=scan.project)
    finding = Finding.objects.get(project=scan.project)
    occurrence = ScanOccurrence.objects.get(scan=scan, finding=finding)
    assert asset.identifier == '192.168.1.15'
    assert finding.asset == asset
    assert occurrence.raw_data['external_id'] == 'SSH-001'
    assert scan.status == Scan.Status.COMPLETED
    assert scan.scanner == 'secflow-demo'
    assert scan.total_findings == 1
    assert scan.processed_findings == 1
    assert scan.created_findings == 1
    assert scan.error_findings == 0
    assert scan.started_at is not None
    assert scan.completed_at is not None


def test_existing_normalized_asset_is_reused():
    project = ProjectFactory()
    existing = AssetFactory(
        project=project,
        asset_type=Asset.AssetType.IP_ADDRESS,
        identifier='192.168.1.15',
    )

    scan = run_scan(scan_for_report(valid_report(), project=project))

    finding = Finding.objects.get(project=project)
    assert finding.asset == existing
    assert Asset.objects.filter(project=project).count() == 1
    assert scan.created_findings == 1


def test_rediscovery_updates_finding_and_creates_new_occurrence():
    project = ProjectFactory()
    first = run_scan(scan_for_report(valid_report(), project=project))
    changed = valid_report()
    changed['findings'][0]['description'] = 'A newer description.'
    changed['findings'][0]['evidence'] = 'OpenSSH 7.2.1 detected'

    second = run_scan(scan_for_report(changed, project=project))

    finding = Finding.objects.get(project=project)
    assert Finding.objects.filter(project=project).count() == 1
    assert finding.times_detected == 2
    assert finding.description == 'A newer description.'
    assert finding.evidence == 'OpenSSH 7.2.1 detected'
    assert ScanOccurrence.objects.filter(finding=finding).count() == 2
    assert first.created_findings == 1
    assert second.updated_findings == 1


def test_closed_finding_is_reopened_on_rediscovery():
    project = ProjectFactory()
    run_scan(scan_for_report(valid_report(), project=project))
    finding = Finding.objects.get(project=project)
    Finding.objects.filter(pk=finding.pk).update(status=Finding.Status.CLOSED)

    scan = run_scan(scan_for_report(valid_report(), project=project))

    finding.refresh_from_db()
    assert finding.status == Finding.Status.REOPENED
    assert scan.updated_findings == 1
    event = AuditEvent.objects.get(
        action='finding.status_changed',
        object_id=finding.pk,
    )
    assert event.actor is None
    assert event.old_values['status'] == Finding.Status.CLOSED
    assert event.new_values['status'] == Finding.Status.REOPENED
    assert event.metadata['scan_id'] == str(scan.pk)
    notification = Notification.objects.get(
        notification_type=Notification.Type.FINDING_REOPENED,
        recipient=project.created_by,
    )
    assert str(finding.pk) in notification.deduplication_key
    assert str(scan.pk) in notification.deduplication_key

    run_scan(scan)

    assert AuditEvent.objects.filter(
        action='finding.status_changed',
        object_id=finding.pk,
    ).count() == 1
    assert Notification.objects.filter(
        notification_type=Notification.Type.FINDING_REOPENED,
        recipient=project.created_by,
    ).count() == 1


def test_malformed_json_marks_scan_failed_without_retrying_format_error():
    scan = run_scan(scan_for_report(b'{not valid json'))

    assert scan.status == Scan.Status.FAILED
    assert scan.completed_at is not None
    assert scan.error_message
    assert 'traceback' not in scan.error_message.lower()
    assert not Finding.objects.filter(project=scan.project).exists()


def test_unknown_severity_is_counted_as_finding_error():
    report = valid_report()
    report['findings'][0]['severity'] = 'URGENT'

    scan = run_scan(scan_for_report(report))

    assert scan.status == Scan.Status.FAILED
    assert scan.total_findings == 1
    assert scan.error_findings == 1
    assert scan.processed_findings == 0
    assert not Finding.objects.filter(project=scan.project).exists()


def test_mixed_valid_and_invalid_findings_partially_complete():
    report = valid_report()
    report['findings'].append(
        {
            'title': 'Invalid port',
            'severity': Finding.Severity.LOW,
            'port': 70000,
        }
    )

    scan = run_scan(scan_for_report(report))

    assert scan.status == Scan.Status.PARTIALLY_COMPLETED
    assert scan.total_findings == 2
    assert scan.created_findings == 1
    assert scan.error_findings == 1
    assert Finding.objects.filter(project=scan.project).count() == 1
    assert ScanOccurrence.objects.filter(scan=scan).count() == 1


def test_fully_invalid_finding_list_marks_scan_failed():
    report = valid_report(
        findings=[
            {'severity': Finding.Severity.HIGH},
            {'title': 'No severity'},
        ]
    )

    scan = run_scan(scan_for_report(report))

    assert scan.status == Scan.Status.FAILED
    assert scan.total_findings == 2
    assert scan.error_findings == 2
    assert scan.processed_findings == 0


def test_completed_scan_is_not_processed_again():
    scan = scan_for_report(valid_report(), status=Scan.Status.COMPLETED)

    run_scan(scan)

    assert not Asset.objects.filter(project=scan.project).exists()
    assert not Finding.objects.filter(project=scan.project).exists()


def test_repeated_task_run_does_not_create_extra_findings_or_occurrences():
    scan = run_scan(scan_for_report(valid_report()))

    run_scan(scan)

    finding = Finding.objects.get(project=scan.project)
    assert finding.times_detected == 1
    assert Finding.objects.filter(project=scan.project).count() == 1
    assert ScanOccurrence.objects.filter(scan=scan).count() == 1


def test_duplicate_finding_inside_one_scan_is_ignored_idempotently():
    report = valid_report()
    report['findings'].append(dict(report['findings'][0]))

    scan = run_scan(scan_for_report(report))

    finding = Finding.objects.get(project=scan.project)
    assert scan.status == Scan.Status.COMPLETED
    assert scan.created_findings == 1
    assert scan.ignored_findings == 1
    assert finding.times_detected == 1
    assert ScanOccurrence.objects.filter(scan=scan).count() == 1


def test_invalid_asset_type_fails_whole_report():
    report = valid_report()
    report['asset']['asset_type'] = 'UNKNOWN'

    scan = run_scan(scan_for_report(report))

    assert scan.status == Scan.Status.FAILED
    assert not Asset.objects.filter(project=scan.project).exists()
    assert scan.error_message == 'The report format or processing authorization is invalid.'


def test_inactive_uploader_membership_blocks_processing():
    project = ProjectFactory()
    project.organization.memberships.filter(user=project.created_by).update(
        is_active=False
    )

    scan = run_scan(scan_for_report(valid_report(), project=project))

    assert scan.status == Scan.Status.FAILED
    assert not Asset.objects.filter(project=project).exists()


def test_fingerprint_excludes_mutable_text_fields():
    project = ProjectFactory()
    asset = AssetFactory(project=project)
    arguments = {
        'project_id': project.pk,
        'asset_id': asset.pk,
        'scanner': ' Scanner ',
        'external_id': '',
        'title': '  Outdated   OpenSSH ',
        'protocol': 'TCP',
        'port': 22,
        'endpoint': ' SSH://HOST:22 ',
    }

    first = build_finding_fingerprint(**arguments)
    second = build_finding_fingerprint(
        **(arguments | {'title': 'outdated openssh', 'scanner': 'scanner'})
    )

    assert first == second
    assert len(first) == 64
