import uuid

from django.conf import settings
from django.db import models
from django.utils.text import slugify

from organizations.models import Organization


class Project(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name='projects',
    )
    name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='created_projects',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('name',)
        constraints = (
            models.UniqueConstraint(
                fields=('organization', 'slug'),
                name='unique_project_slug_per_org',
            ),
        )
        indexes = (
            models.Index(
                fields=('organization', 'is_active'),
                name='project_org_active_idx',
            ),
        )

    def __str__(self):
        return f'{self.organization}: {self.name}'

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = self.available_slug(
                organization_id=self.organization_id,
                source=self.name,
                exclude_pk=self.pk,
            )
        super().save(*args, **kwargs)

    @classmethod
    def available_slug(
        cls,
        *,
        organization_id,
        source: str,
        exclude_pk=None,
    ) -> str:
        base_slug = slugify(source)[:240] or 'project'
        candidate = base_slug
        suffix = 2
        queryset = cls.objects.filter(organization_id=organization_id)
        if exclude_pk is not None:
            queryset = queryset.exclude(pk=exclude_pk)

        while queryset.filter(slug=candidate).exists():
            suffix_text = f'-{suffix}'
            candidate = f'{base_slug[: 255 - len(suffix_text)]}{suffix_text}'
            suffix += 1

        return candidate
