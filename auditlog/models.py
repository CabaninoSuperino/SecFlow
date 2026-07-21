import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from organizations.models import Organization


class AuditEventQuerySet(models.QuerySet):
    def update(self, **kwargs):
        del kwargs
        raise ValidationError('Audit events are immutable.')

    def delete(self):
        raise ValidationError('Audit events cannot be deleted.')


class AuditEvent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.PROTECT,
        related_name='audit_events',
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name='audit_events',
    )
    action = models.CharField(max_length=128)
    object_type = models.CharField(max_length=128)
    object_id = models.UUIDField()
    old_values = models.JSONField(default=dict)
    new_values = models.JSONField(default=dict)
    metadata = models.JSONField(default=dict)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    request_id = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = AuditEventQuerySet.as_manager()

    class Meta:
        ordering = ('-created_at',)
        indexes = (
            models.Index(
                fields=('organization', '-created_at'),
                name='audit_org_created_idx',
            ),
            models.Index(
                fields=('organization', 'action'),
                name='audit_org_action_idx',
            ),
            models.Index(
                fields=('object_type', 'object_id'),
                name='audit_object_idx',
            ),
        )

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError('Audit events are immutable.')
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        del args, kwargs
        raise ValidationError('Audit events cannot be deleted.')

    def __str__(self):
        return f'{self.action}: {self.object_type} {self.object_id}'
