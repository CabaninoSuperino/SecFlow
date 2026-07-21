import uuid

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from organizations.models import Organization


class SlaPolicy(models.Model):
    class Severity(models.TextChoices):
        INFO = 'INFO', 'Info'
        LOW = 'LOW', 'Low'
        MEDIUM = 'MEDIUM', 'Medium'
        HIGH = 'HIGH', 'High'
        CRITICAL = 'CRITICAL', 'Critical'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name='sla_policies',
    )
    severity = models.CharField(max_length=16, choices=Severity.choices)
    remediation_days = models.PositiveIntegerField(
        validators=(MinValueValidator(1),)
    )
    warning_hours = models.PositiveIntegerField(
        default=24,
        validators=(MinValueValidator(0),),
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('severity',)
        constraints = (
            models.UniqueConstraint(
                fields=('organization', 'severity'),
                condition=models.Q(is_active=True),
                name='unique_active_sla_policy_per_org_severity',
            ),
            models.CheckConstraint(
                condition=models.Q(remediation_days__gt=0),
                name='sla_remediation_days_positive',
            ),
            models.CheckConstraint(
                condition=models.Q(warning_hours__gte=0),
                name='sla_warning_hours_nonnegative',
            ),
        )
        indexes = (
            models.Index(
                fields=('organization', 'is_active'),
                name='sla_org_active_idx',
            ),
        )

    def __str__(self):
        return f'{self.organization}: {self.severity} ({self.remediation_days}d)'


class Notification(models.Model):
    class Type(models.TextChoices):
        SLA_WARNING = 'SLA_WARNING', 'SLA warning'
        SLA_OVERDUE = 'SLA_OVERDUE', 'SLA overdue'
        ACCEPTED_RISK_EXPIRING = (
            'ACCEPTED_RISK_EXPIRING',
            'Accepted risk expiring',
        )
        ACCEPTED_RISK_EXPIRED = (
            'ACCEPTED_RISK_EXPIRED',
            'Accepted risk expired',
        )
        FINDING_REOPENED = 'FINDING_REOPENED', 'Finding reopened'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name='notifications',
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='notifications',
    )
    notification_type = models.CharField(max_length=32, choices=Type.choices)
    title = models.CharField(max_length=255)
    message = models.TextField()
    object_type = models.CharField(max_length=128)
    object_id = models.UUIDField()
    deduplication_key = models.CharField(max_length=512, unique=True)
    metadata = models.JSONField(default=dict)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-created_at',)
        indexes = (
            models.Index(
                fields=('recipient', '-created_at'),
                name='notif_recipient_created_idx',
            ),
            models.Index(
                fields=('recipient', 'read_at'),
                name='notif_recipient_read_idx',
            ),
            models.Index(
                fields=('organization', 'notification_type'),
                name='notification_org_type_idx',
            ),
        )

    def __str__(self):
        return f'{self.recipient}: {self.notification_type}'
