import uuid

from django.conf import settings
from django.db import models
from django.utils.text import slugify


class Organization(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255, unique=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='created_organizations',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('name',)

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = self._generate_unique_slug()
        super().save(*args, **kwargs)

    def _generate_unique_slug(self):
        base_slug = slugify(self.name)[:240] or 'organization'
        candidate = base_slug
        suffix = 2
        queryset = type(self).objects.exclude(pk=self.pk)

        while queryset.filter(slug=candidate).exists():
            suffix_text = f'-{suffix}'
            candidate = f'{base_slug[: 255 - len(suffix_text)]}{suffix_text}'
            suffix += 1

        return candidate


class Membership(models.Model):
    class Role(models.TextChoices):
        OWNER = 'OWNER', 'Owner'
        SECURITY_MANAGER = 'SECURITY_MANAGER', 'Security manager'
        ANALYST = 'ANALYST', 'Analyst'
        DEVELOPER = 'DEVELOPER', 'Developer'
        VIEWER = 'VIEWER', 'Viewer'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name='memberships',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='organization_memberships',
    )
    role = models.CharField(
        max_length=32,
        choices=Role.choices,
        default=Role.VIEWER,
    )
    is_active = models.BooleanField(default=True)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('joined_at',)
        constraints = (
            models.UniqueConstraint(
                fields=('organization', 'user'),
                name='unique_organization_membership',
            ),
        )
        indexes = (
            models.Index(
                fields=('organization', 'is_active'),
                name='membership_org_active_idx',
            ),
            models.Index(
                fields=('user', 'is_active'),
                name='membership_user_active_idx',
            ),
            models.Index(
                fields=('organization', 'role'),
                name='membership_org_role_idx',
            ),
        )

    def __str__(self):
        return f'{self.user} in {self.organization} ({self.role})'
