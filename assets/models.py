import uuid

from django.conf import settings
from django.db import models

from projects.models import Project


class Asset(models.Model):
    class AssetType(models.TextChoices):
        IP_ADDRESS = 'IP_ADDRESS', 'IP address'
        DOMAIN = 'DOMAIN', 'Domain'
        HOSTNAME = 'HOSTNAME', 'Hostname'
        WEB_APPLICATION = 'WEB_APPLICATION', 'Web application'
        SERVER = 'SERVER', 'Server'
        DATABASE = 'DATABASE', 'Database'
        NETWORK_DEVICE = 'NETWORK_DEVICE', 'Network device'
        MOBILE_APPLICATION = 'MOBILE_APPLICATION', 'Mobile application'
        OTHER = 'OTHER', 'Other'

    class Criticality(models.TextChoices):
        LOW = 'LOW', 'Low'
        MEDIUM = 'MEDIUM', 'Medium'
        HIGH = 'HIGH', 'High'
        CRITICAL = 'CRITICAL', 'Critical'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name='assets',
    )
    name = models.CharField(max_length=255)
    asset_type = models.CharField(max_length=32, choices=AssetType.choices)
    identifier = models.CharField(max_length=2048)
    criticality = models.CharField(
        max_length=16,
        choices=Criticality.choices,
    )
    internet_exposed = models.BooleanField(default=False)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='created_assets',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('name',)
        constraints = (
            models.UniqueConstraint(
                fields=('project', 'asset_type', 'identifier'),
                name='unique_asset_identifier_per_project',
            ),
        )
        indexes = (
            models.Index(
                fields=('project', 'is_active'),
                name='asset_project_active_idx',
            ),
            models.Index(
                fields=('project', 'asset_type'),
                name='asset_project_type_idx',
            ),
            models.Index(
                fields=('project', 'criticality'),
                name='asset_project_critical_idx',
            ),
        )

    def __str__(self):
        return f'{self.name} ({self.identifier})'
