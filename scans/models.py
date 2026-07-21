import uuid

from django.conf import settings
from django.db import models

from projects.models import Project


def scan_upload_path(instance, filename):
    del filename
    return f'scans/{instance.project_id}/{uuid.uuid4().hex}.json'


class Scan(models.Model):
    class Status(models.TextChoices):
        UPLOADED = 'UPLOADED', 'Uploaded'
        QUEUED = 'QUEUED', 'Queued'
        PROCESSING = 'PROCESSING', 'Processing'
        COMPLETED = 'COMPLETED', 'Completed'
        PARTIALLY_COMPLETED = 'PARTIALLY_COMPLETED', 'Partially completed'
        FAILED = 'FAILED', 'Failed'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name='scans',
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='uploaded_scans',
    )
    scanner = models.CharField(max_length=128, blank=True)
    source_file = models.FileField(upload_to=scan_upload_path, max_length=255)
    original_filename = models.CharField(max_length=255)
    file_sha256 = models.CharField(max_length=64)
    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.UPLOADED,
    )
    processed_findings = models.PositiveIntegerField(default=0)
    created_findings = models.PositiveIntegerField(default=0)
    updated_findings = models.PositiveIntegerField(default=0)
    ignored_findings = models.PositiveIntegerField(default=0)
    error_findings = models.PositiveIntegerField(default=0)
    total_findings = models.PositiveIntegerField(default=0)
    error_message = models.TextField(blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-created_at',)
        constraints = (
            models.UniqueConstraint(
                fields=('project', 'file_sha256'),
                name='unique_scan_file_hash_per_project',
            ),
        )
        indexes = (
            models.Index(
                fields=('project', 'status'),
                name='scan_project_status_idx',
            ),
            models.Index(
                fields=('project', '-created_at'),
                name='scan_project_created_idx',
            ),
        )

    def __str__(self):
        return f'{self.project}: {self.original_filename} ({self.status})'
