from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import filters, generics, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from organizations.models import Organization

from .exceptions import (
    NotificationDomainError,
    NotificationPermissionDeniedError,
)
from .filters import NotificationFilter
from .models import Notification, SlaPolicy
from .serializers import (
    NotificationReadAllSerializer,
    NotificationSerializer,
    SlaPolicySerializer,
    SlaPolicyWriteSerializer,
)
from .services import (
    deactivate_sla_policy,
    mark_all_notifications_read,
    mark_notification_read,
)

ORGANIZATION_ID_PARAMETER = OpenApiParameter(
    name='organization_id',
    type=OpenApiTypes.UUID,
    location=OpenApiParameter.PATH,
    description='Organization UUID available through an active membership',
)
POLICY_ID_PARAMETER = OpenApiParameter(
    name='policy_id',
    type=OpenApiTypes.UUID,
    location=OpenApiParameter.PATH,
    description='Active SLA policy UUID within the selected organization',
)
NOTIFICATION_ID_PARAMETER = OpenApiParameter(
    name='notification_id',
    type=OpenApiTypes.UUID,
    location=OpenApiParameter.PATH,
    description='Notification UUID belonging to the current user',
)


class OrganizationScopedMixin:
    organization = None

    def get_organization(self):
        if self.organization is None:
            self.organization = get_object_or_404(
                Organization.objects.filter(
                    memberships__user=self.request.user,
                    memberships__is_active=True,
                ).distinct(),
                pk=self.kwargs['organization_id'],
            )
        return self.organization


@extend_schema_view(
    get=extend_schema(
        summary='List active SLA policies in an organization',
        parameters=[ORGANIZATION_ID_PARAMETER],
        responses=SlaPolicySerializer(many=True),
    ),
    post=extend_schema(
        summary='Create an SLA policy for a severity',
        parameters=[ORGANIZATION_ID_PARAMETER],
        request=SlaPolicyWriteSerializer,
        responses={201: SlaPolicySerializer},
    ),
)
class SlaPolicyListCreateView(OrganizationScopedMixin, generics.ListCreateAPIView):
    def get_serializer_class(self):
        if self.request.method == 'POST':
            return SlaPolicyWriteSerializer
        return SlaPolicySerializer

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return SlaPolicy.objects.none()
        return SlaPolicy.objects.filter(
            organization=self.get_organization(),
            is_active=True,
        )

    def post(self, request, *args, **kwargs):
        serializer = SlaPolicyWriteSerializer(
            data=request.data,
            context=self.get_serializer_context(),
        )
        serializer.is_valid(raise_exception=True)
        policy = serializer.save(organization=self.get_organization())
        return Response(
            SlaPolicySerializer(policy).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema_view(
    get=extend_schema(
        summary='Retrieve an active SLA policy',
        parameters=[ORGANIZATION_ID_PARAMETER, POLICY_ID_PARAMETER],
        responses=SlaPolicySerializer,
    ),
    patch=extend_schema(
        summary='Update an active SLA policy',
        parameters=[ORGANIZATION_ID_PARAMETER, POLICY_ID_PARAMETER],
        request=SlaPolicyWriteSerializer,
        responses=SlaPolicySerializer,
    ),
    delete=extend_schema(
        summary='Deactivate an SLA policy',
        parameters=[ORGANIZATION_ID_PARAMETER, POLICY_ID_PARAMETER],
        responses={204: None},
    ),
)
class SlaPolicyDetailView(OrganizationScopedMixin, generics.RetrieveUpdateDestroyAPIView):
    lookup_url_kwarg = 'policy_id'

    def get_serializer_class(self):
        if self.request.method == 'PATCH':
            return SlaPolicyWriteSerializer
        return SlaPolicySerializer

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return SlaPolicy.objects.none()
        return SlaPolicy.objects.filter(
            organization=self.get_organization(),
            is_active=True,
        )

    def patch(self, request, *args, **kwargs):
        policy = self.get_object()
        serializer = SlaPolicyWriteSerializer(
            policy,
            data=request.data,
            partial=True,
            context=self.get_serializer_context(),
        )
        serializer.is_valid(raise_exception=True)
        updated = serializer.save()
        return Response(SlaPolicySerializer(updated).data)

    def delete(self, request, *args, **kwargs):
        try:
            deactivate_sla_policy(policy=self.get_object(), actor=request.user)
        except NotificationPermissionDeniedError as error:
            raise PermissionDenied(str(error)) from error
        except NotificationDomainError as error:
            raise ValidationError({'detail': str(error)}) from error
        return Response(status=status.HTTP_204_NO_CONTENT)


class NotificationScopedMixin:
    notification = None

    def get_notification(self):
        if self.notification is None:
            self.notification = get_object_or_404(
                Notification.objects.select_related('organization', 'recipient'),
                pk=self.kwargs['notification_id'],
                recipient=self.request.user,
            )
        return self.notification


@extend_schema_view(
    get=extend_schema(
        summary='List notifications belonging to the current user',
        responses=NotificationSerializer(many=True),
    )
)
class NotificationListView(generics.ListAPIView):
    serializer_class = NotificationSerializer
    filter_backends = (DjangoFilterBackend, filters.OrderingFilter)
    filterset_class = NotificationFilter
    ordering_fields = ('created_at',)
    ordering = ('-created_at',)

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Notification.objects.none()
        return Notification.objects.filter(recipient=self.request.user).select_related(
            'organization',
            'recipient',
        )


class NotificationDetailView(NotificationScopedMixin, generics.RetrieveAPIView):
    serializer_class = NotificationSerializer

    @extend_schema(
        summary='Retrieve a notification belonging to the current user',
        parameters=[NOTIFICATION_ID_PARAMETER],
        responses=NotificationSerializer,
    )
    def get(self, request, *args, **kwargs):
        return Response(NotificationSerializer(self.get_notification()).data)

    def get_queryset(self):
        return Notification.objects.none()


class NotificationReadView(NotificationScopedMixin, generics.GenericAPIView):
    serializer_class = NotificationSerializer

    @extend_schema(
        summary='Mark one notification as read',
        parameters=[NOTIFICATION_ID_PARAMETER],
        request=None,
        responses=NotificationSerializer,
    )
    def post(self, request, *args, **kwargs):
        notification = mark_notification_read(
            notification=self.get_notification(),
            actor=request.user,
        )
        return Response(NotificationSerializer(notification).data)


class NotificationReadAllView(generics.GenericAPIView):
    serializer_class = NotificationReadAllSerializer

    @extend_schema(
        summary='Mark all current-user notifications as read',
        request=None,
        responses=NotificationReadAllSerializer,
    )
    def post(self, request, *args, **kwargs):
        updated = mark_all_notifications_read(actor=request.user)
        return Response({'updated': updated})
