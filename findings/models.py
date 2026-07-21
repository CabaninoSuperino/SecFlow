import uuid

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from assets.models import Asset
from projects.models import Project
from scans.models import Scan


class Finding(models.Model):
    class Severity(models.TextChoices):
        INFO = 'INFO', 'Info'
        LOW = 'LOW', 'Low'
        MEDIUM = 'MEDIUM', 'Medium'
        HIGH = 'HIGH', 'High'
        CRITICAL = 'CRITICAL', 'Critical'

    class Status(models.TextChoices):
        NEW = 'NEW', 'New'
        CONFIRMED = 'CONFIRMED', 'Confirmed'
        FALSE_POSITIVE = 'FALSE_POSITIVE', 'False positive'
        ACCEPTED_RISK = 'ACCEPTED_RISK', 'Accepted risk'
        CLOSED = 'CLOSED', 'Closed'
        REOPENED = 'REOPENED', 'Reopened'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name='findings',
    )
    asset = models.ForeignKey(
        Asset,
        on_delete=models.CASCADE,
        related_name='findings',
    )
    scanner = models.CharField(max_length=128)
    external_id = models.CharField(max_length=255, blank=True)
    title = models.CharField(max_length=500)
    severity = models.CharField(max_length=16, choices=Severity.choices)
    protocol = models.CharField(max_length=32, blank=True)
    port = models.PositiveIntegerField(
        null=True,
        blank=True,
        validators=(MinValueValidator(1), MaxValueValidator(65535)),
    )
    endpoint = models.CharField(max_length=2048, blank=True)
    description = models.TextField(blank=True)
    recommendation = models.TextField(blank=True)
    evidence = models.TextField(blank=True)
    fingerprint = models.CharField(max_length=64)
    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.NEW,
    )
    first_seen_at = models.DateTimeField(default=timezone.now)
    last_seen_at = models.DateTimeField(default=timezone.now)
    times_detected = models.PositiveIntegerField(default=1)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-created_at',)
        constraints = (
            models.UniqueConstraint(
                fields=('project', 'fingerprint'),
                name='unique_finding_fingerprint_per_project',
            ),
        )
        indexes = (
            models.Index(
                fields=('project', 'asset'),
                name='finding_project_asset_idx',
            ),
            models.Index(
                fields=('project', 'severity'),
                name='finding_project_severity_idx',
            ),
            models.Index(
                fields=('project', 'status'),
                name='finding_project_status_idx',
            ),
            models.Index(
                fields=('project', 'is_active'),
                name='finding_project_active_idx',
            ),
        )

    def __str__(self):
        return f'{self.title} ({self.severity})'


class ScanOccurrence(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    scan = models.ForeignKey(
        Scan,
        on_delete=models.CASCADE,
        related_name='occurrences',
    )
    finding = models.ForeignKey(
        Finding,
        on_delete=models.CASCADE,
        related_name='occurrences',
    )
    raw_data = models.JSONField()
    detected_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-created_at',)
        constraints = (
            models.UniqueConstraint(
                fields=('scan', 'finding'),
                name='unique_finding_occurrence_per_scan',
            ),
        )

    def __str__(self):
        return f'{self.scan_id}: {self.finding_id}'
