from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiParameter,
    extend_schema,
    extend_schema_view,
)
from rest_framework import generics, status
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from projects.models import Project

from .models import Scan
from .serializers import ScanSerializer, ScanUploadSerializer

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
SCAN_ID_PARAMETER = OpenApiParameter(
    name='scan_id',
    type=OpenApiTypes.UUID,
    location=OpenApiParameter.PATH,
    description='Scan UUID within the selected project',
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
        summary='List scans in a project',
        parameters=[ORGANIZATION_ID_PARAMETER, PROJECT_ID_PARAMETER],
        responses=ScanSerializer(many=True),
    ),
    post=extend_schema(
        summary='Upload a JSON scan report for asynchronous processing',
        description='Accepts multipart/form-data with a single JSON file.',
        parameters=[ORGANIZATION_ID_PARAMETER, PROJECT_ID_PARAMETER],
        request=ScanUploadSerializer,
        responses={202: ScanSerializer},
    ),
)
class ScanListCreateView(ProjectScopedMixin, generics.ListCreateAPIView):
    serializer_class = ScanSerializer
    parser_classes = (MultiPartParser,)

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Scan.objects.none()
        return Scan.objects.filter(project=self.get_project()).select_related(
            'project',
            'uploaded_by',
        )

    def post(self, request, *args, **kwargs):
        serializer = ScanUploadSerializer(
            data=request.data,
            context=self.get_serializer_context(),
        )
        serializer.is_valid(raise_exception=True)
        scan = serializer.save(project=self.get_project())
        scan.refresh_from_db()
        return Response(ScanSerializer(scan).data, status=status.HTTP_202_ACCEPTED)


@extend_schema_view(
    get=extend_schema(
        summary='Retrieve a scan in a project',
        parameters=[
            ORGANIZATION_ID_PARAMETER,
            PROJECT_ID_PARAMETER,
            SCAN_ID_PARAMETER,
        ],
        responses=ScanSerializer,
    )
)
class ScanDetailView(ProjectScopedMixin, generics.RetrieveAPIView):
    serializer_class = ScanSerializer
    lookup_url_kwarg = 'scan_id'

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Scan.objects.none()
        return Scan.objects.filter(project=self.get_project()).select_related(
            'project',
            'uploaded_by',
        )
