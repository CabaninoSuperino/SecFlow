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

from projects.models import Project

from .exceptions import AssetDomainError, AssetPermissionDeniedError
from .models import Asset
from .serializers import (
    AssetCreateSerializer,
    AssetSerializer,
    AssetUpdateSerializer,
)
from .services import deactivate_asset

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
ASSET_ID_PARAMETER = OpenApiParameter(
    name='asset_id',
    type=OpenApiTypes.UUID,
    location=OpenApiParameter.PATH,
    description='Active asset UUID within the selected project',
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
        summary='List active assets in a project',
        parameters=[ORGANIZATION_ID_PARAMETER, PROJECT_ID_PARAMETER],
        responses=AssetSerializer(many=True),
    ),
    post=extend_schema(
        summary='Create an asset in a project',
        parameters=[ORGANIZATION_ID_PARAMETER, PROJECT_ID_PARAMETER],
        request=AssetCreateSerializer,
        responses={201: AssetSerializer},
    ),
)
class AssetListCreateView(ProjectScopedMixin, generics.ListCreateAPIView):
    serializer_class = AssetSerializer

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Asset.objects.none()
        return Asset.objects.filter(
            project=self.get_project(),
            is_active=True,
        ).select_related('project', 'created_by')

    def post(self, request, *args, **kwargs):
        serializer = AssetCreateSerializer(
            data=request.data,
            context=self.get_serializer_context(),
        )
        serializer.is_valid(raise_exception=True)
        asset = serializer.save(project=self.get_project())
        return Response(AssetSerializer(asset).data, status=status.HTTP_201_CREATED)


@extend_schema_view(
    get=extend_schema(
        summary='Retrieve an active asset',
        parameters=[
            ORGANIZATION_ID_PARAMETER,
            PROJECT_ID_PARAMETER,
            ASSET_ID_PARAMETER,
        ],
        responses=AssetSerializer,
    ),
    patch=extend_schema(
        summary='Update an active asset',
        parameters=[
            ORGANIZATION_ID_PARAMETER,
            PROJECT_ID_PARAMETER,
            ASSET_ID_PARAMETER,
        ],
        request=AssetUpdateSerializer,
        responses=AssetSerializer,
    ),
    delete=extend_schema(
        summary='Deactivate an asset',
        parameters=[
            ORGANIZATION_ID_PARAMETER,
            PROJECT_ID_PARAMETER,
            ASSET_ID_PARAMETER,
        ],
        responses={204: None},
    ),
)
class AssetDetailView(ProjectScopedMixin, generics.RetrieveUpdateDestroyAPIView):
    serializer_class = AssetSerializer
    lookup_url_kwarg = 'asset_id'

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Asset.objects.none()
        return Asset.objects.filter(
            project=self.get_project(),
            is_active=True,
        ).select_related('project', 'created_by')

    def patch(self, request, *args, **kwargs):
        asset = self.get_object()
        serializer = AssetUpdateSerializer(
            asset,
            data=request.data,
            partial=True,
            context=self.get_serializer_context(),
        )
        serializer.is_valid(raise_exception=True)
        updated_asset = serializer.save()
        return Response(AssetSerializer(updated_asset).data)

    def delete(self, request, *args, **kwargs):
        asset = self.get_object()
        try:
            deactivate_asset(asset=asset, acting_user=request.user)
        except AssetPermissionDeniedError as error:
            raise PermissionDenied(str(error)) from error
        except AssetDomainError as error:
            raise ValidationError({'detail': str(error)}) from error
        return Response(status=status.HTTP_204_NO_CONTENT)
