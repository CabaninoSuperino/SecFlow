from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiParameter,
    extend_schema,
    extend_schema_view,
)
from rest_framework import generics, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from organizations.models import Organization

from .exceptions import ProjectDomainError, ProjectPermissionDeniedError
from .models import Project
from .serializers import (
    ProjectCreateSerializer,
    ProjectSerializer,
    ProjectUpdateSerializer,
)
from .services import deactivate_project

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


class OrganizationScopedMixin:
    organization = None

    def get_organization(self):
        if self.organization is None:
            user = self.request.user
            if not user.is_authenticated:
                return get_object_or_404(Organization.objects.none())
            self.organization = get_object_or_404(
                Organization.objects.filter(
                    memberships__user=user,
                    memberships__is_active=True,
                ).distinct(),
                pk=self.kwargs['organization_id'],
            )
        return self.organization


@extend_schema_view(
    get=extend_schema(
        summary='List active projects in an organization',
        parameters=[ORGANIZATION_ID_PARAMETER],
        responses=ProjectSerializer(many=True),
    ),
    post=extend_schema(
        summary='Create a project in an organization',
        parameters=[ORGANIZATION_ID_PARAMETER],
        request=ProjectCreateSerializer,
        responses={201: ProjectSerializer},
    ),
)
class ProjectListCreateView(OrganizationScopedMixin, generics.ListCreateAPIView):
    serializer_class = ProjectSerializer

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Project.objects.none()
        return Project.objects.filter(
            organization=self.get_organization(),
            is_active=True,
        ).select_related('organization', 'created_by')

    def post(self, request, *args, **kwargs):
        serializer = ProjectCreateSerializer(
            data=request.data,
            context=self.get_serializer_context(),
        )
        serializer.is_valid(raise_exception=True)
        project = serializer.save(organization=self.get_organization())
        return Response(ProjectSerializer(project).data, status=status.HTTP_201_CREATED)


@extend_schema_view(
    get=extend_schema(
        summary='Retrieve an active project',
        parameters=[ORGANIZATION_ID_PARAMETER, PROJECT_ID_PARAMETER],
        responses=ProjectSerializer,
    ),
    patch=extend_schema(
        summary='Update an active project',
        parameters=[ORGANIZATION_ID_PARAMETER, PROJECT_ID_PARAMETER],
        request=ProjectUpdateSerializer,
        responses=ProjectSerializer,
    ),
    delete=extend_schema(
        summary='Deactivate a project',
        parameters=[ORGANIZATION_ID_PARAMETER, PROJECT_ID_PARAMETER],
        responses={204: None},
    ),
)
class ProjectDetailView(OrganizationScopedMixin, generics.RetrieveUpdateDestroyAPIView):
    serializer_class = ProjectSerializer
    lookup_url_kwarg = 'project_id'

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Project.objects.none()
        return Project.objects.filter(
            organization=self.get_organization(),
            is_active=True,
        ).select_related('organization', 'created_by')

    def patch(self, request, *args, **kwargs):
        project = self.get_object()
        serializer = ProjectUpdateSerializer(
            project,
            data=request.data,
            partial=True,
            context=self.get_serializer_context(),
        )
        serializer.is_valid(raise_exception=True)
        updated_project = serializer.save()
        return Response(ProjectSerializer(updated_project).data)

    def delete(self, request, *args, **kwargs):
        project = self.get_object()
        try:
            deactivate_project(project=project, acting_user=request.user)
        except ProjectPermissionDeniedError as error:
            raise PermissionDenied(str(error)) from error
        except ProjectDomainError as error:
            raise ValidationError({'detail': str(error)}) from error
        return Response(status=status.HTTP_204_NO_CONTENT)
