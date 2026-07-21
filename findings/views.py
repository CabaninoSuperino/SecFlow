from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiParameter,
    extend_schema,
    extend_schema_view,
)
from rest_framework import filters, generics

from projects.models import Project

from .filters import FindingFilter
from .models import Finding
from .serializers import FindingSerializer

ORGANIZATION_ID_PARAMETER = OpenApiParameter(
    name='organization_id',
    type=OpenApiTypes.UUID,
    location=OpenApiParameter.PATH,
    description='Organization UUID available through an active membership',
)
PROJECT_ID_PARAMETER = OpenApiParameter(
    name='project_id',
    type=OpenApiTypes.UUID,
    location=OpenApiParameter.PATH,
    description='Active project UUID within the selected organization',
)
FINDING_ID_PARAMETER = OpenApiParameter(
    name='finding_id',
    type=OpenApiTypes.UUID,
    location=OpenApiParameter.PATH,
    description='Finding UUID within the selected project',
)


class ProjectScopedMixin:
    project = None

    def get_project(self):
        if self.project is None:
            user = self.request.user
            if not user.is_authenticated:
                return get_object_or_404(Project.objects.none())
            self.project = get_object_or_404(
                Project.objects.filter(
                    pk=self.kwargs['project_id'],
                    organization_id=self.kwargs['organization_id'],
                    organization__memberships__user=user,
                    organization__memberships__is_active=True,
                    is_active=True,
                )
                .select_related('organization')
                .distinct()
            )
        return self.project


@extend_schema_view(
    get=extend_schema(
        summary='List findings in a project',
        parameters=[ORGANIZATION_ID_PARAMETER, PROJECT_ID_PARAMETER],
        responses=FindingSerializer(many=True),
    )
)
class FindingListView(ProjectScopedMixin, generics.ListAPIView):
    serializer_class = FindingSerializer
    filter_backends = (DjangoFilterBackend, filters.OrderingFilter)
    filterset_class = FindingFilter
    ordering_fields = ('created_at', 'last_seen_at', 'severity', 'times_detected')
    ordering = ('-created_at',)

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Finding.objects.none()
        return Finding.objects.filter(project=self.get_project()).select_related(
            'project',
            'asset',
        )


@extend_schema_view(
    get=extend_schema(
        summary='Retrieve a finding in a project',
        parameters=[
            ORGANIZATION_ID_PARAMETER,
            PROJECT_ID_PARAMETER,
            FINDING_ID_PARAMETER,
        ],
        responses=FindingSerializer,
    )
)
class FindingDetailView(ProjectScopedMixin, generics.RetrieveAPIView):
    serializer_class = FindingSerializer
    lookup_url_kwarg = 'finding_id'

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Finding.objects.none()
        return Finding.objects.filter(project=self.get_project()).select_related(
            'project',
            'asset',
        )
