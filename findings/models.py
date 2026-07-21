import uuid

from django.conf import settings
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
        ASSIGNED = 'ASSIGNED', 'Assigned'
        IN_PROGRESS = 'IN_PROGRESS', 'In progress'
        FIXED = 'FIXED', 'Fixed'
        VERIFICATION = 'VERIFICATION', 'Verification'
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
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='assigned_findings',
    )
    due_at = models.DateTimeField(null=True, blank=True)
    resolution_reason = models.TextField(blank=True)
    accepted_risk_expires_at = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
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


class RemediationTask(models.Model):
    class Status(models.TextChoices):
        OPEN = 'OPEN', 'Open'
        IN_PROGRESS = 'IN_PROGRESS', 'In progress'
        DONE = 'DONE', 'Done'
        CANCELLED = 'CANCELLED', 'Cancelled'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    finding = models.ForeignKey(
        Finding,
        on_delete=models.CASCADE,
        related_name='remediation_tasks',
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='remediation_tasks',
    )
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.OPEN,
    )
    title = models.CharField(max_length=500)
    description = models.TextField(blank=True)
    due_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='created_remediation_tasks',
    )
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-created_at',)
        constraints = (
            models.UniqueConstraint(
                fields=('finding',),
                condition=models.Q(status__in=('OPEN', 'IN_PROGRESS')),
                name='unique_active_remediation_task_per_finding',
            ),
        )
        indexes = (
            models.Index(
                fields=('finding', 'status'),
                name='remediation_finding_status_idx',
            ),
        )

    def __str__(self):
        return f'{self.finding_id}: {self.title} ({self.status})'


class FindingComment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    finding = models.ForeignKey(
        Finding,
        on_delete=models.CASCADE,
        related_name='comments',
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='finding_comments',
    )
    body = models.TextField(max_length=5000)
    is_system = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('created_at',)
        indexes = (
            models.Index(
                fields=('finding', 'created_at'),
                name='comment_finding_created_idx',
            ),
        )

    def __str__(self):
        return f'{self.finding_id}: {self.author_id}'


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
