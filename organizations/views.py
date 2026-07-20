from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiParameter,
    extend_schema,
    extend_schema_view,
)
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from .exceptions import (
    LastActiveOwnerError,
    MembershipPermissionDeniedError,
)
from .models import Membership, Organization
from .serializers import (
    MembershipCreateSerializer,
    MembershipRoleUpdateSerializer,
    MembershipSerializer,
    OrganizationCreateSerializer,
    OrganizationSerializer,
)
from .services import remove_member


@extend_schema_view(
    list=extend_schema(summary='List organizations available to the current user'),
    create=extend_schema(
        summary='Create an organization',
        request=OrganizationCreateSerializer,
        responses=OrganizationSerializer,
    ),
    retrieve=extend_schema(summary='Retrieve an available organization'),
)
class OrganizationViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    queryset = Organization.objects.none()
    serializer_class = OrganizationSerializer

    def create(self, request, *args, **kwargs):
        serializer = OrganizationCreateSerializer(
            data=request.data,
            context=self.get_serializer_context(),
        )
        serializer.is_valid(raise_exception=True)
        organization = serializer.save()
        return Response(
            OrganizationSerializer(organization).data,
            status=status.HTTP_201_CREATED,
        )

    def get_queryset(self):
        user = self.request.user
        if not user.is_authenticated:
            return Organization.objects.none()
        return (
            Organization.objects.filter(
                memberships__user=user,
                memberships__is_active=True,
            )
            .select_related('created_by')
            .distinct()
        )

    def get_serializer_class(self):
        if self.action == 'create':
            return OrganizationCreateSerializer
        if self.action == 'members' and self.request.method == 'POST':
            return MembershipCreateSerializer
        if self.action == 'member_detail' and self.request.method == 'PATCH':
            return MembershipRoleUpdateSerializer
        if self.action in {'members', 'member_detail'}:
            return MembershipSerializer
        return OrganizationSerializer

    @extend_schema(
        methods=('GET',),
        summary='List organization memberships',
        responses=MembershipSerializer(many=True),
    )
    @extend_schema(
        methods=('POST',),
        summary='Add an organization member',
        request=MembershipCreateSerializer,
        responses={201: MembershipSerializer},
    )
    @action(detail=True, methods=('get', 'post'), url_path='members')
    def members(self, request, pk=None):
        organization = self.get_object()

        if request.method == 'GET':
            memberships = organization.memberships.select_related('user').all()
            serializer = MembershipSerializer(memberships, many=True)
            return Response(serializer.data)

        serializer = MembershipCreateSerializer(
            data=request.data,
            context=self.get_serializer_context(),
        )
        serializer.is_valid(raise_exception=True)
        membership = serializer.save(organization=organization)
        return Response(
            MembershipSerializer(membership).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        methods=('PATCH',),
        summary='Change an organization member role',
        request=MembershipRoleUpdateSerializer,
        responses=MembershipSerializer,
        parameters=[
            OpenApiParameter(
                name='membership_id',
                type=OpenApiTypes.UUID,
                location=OpenApiParameter.PATH,
                description='Membership UUID within the selected organization',
            ),
        ],
    )
    @extend_schema(
        methods=('DELETE',),
        summary='Remove an organization member',
        responses={204: None},
        parameters=[
            OpenApiParameter(
                name='membership_id',
                type=OpenApiTypes.UUID,
                location=OpenApiParameter.PATH,
                description='Membership UUID within the selected organization',
            ),
        ],
    )
    @action(
        detail=True,
        methods=('patch', 'delete'),
        url_path=r'members/(?P<membership_id>[^/.]+)',
    )
    def member_detail(self, request, membership_id=None, pk=None):
        organization = self.get_object()
        membership = get_object_or_404(
            Membership.objects.select_related('organization', 'user'),
            pk=membership_id,
            organization=organization,
        )

        if request.method == 'PATCH':
            serializer = MembershipRoleUpdateSerializer(
                membership,
                data=request.data,
                context=self.get_serializer_context(),
            )
            serializer.is_valid(raise_exception=True)
            updated_membership = serializer.save()
            return Response(MembershipSerializer(updated_membership).data)

        try:
            remove_member(
                membership=membership,
                acting_user=request.user,
            )
        except MembershipPermissionDeniedError as error:
            raise PermissionDenied(str(error)) from error
        except LastActiveOwnerError as error:
            raise ValidationError({'detail': str(error)}) from error
        return Response(status=status.HTTP_204_NO_CONTENT)
