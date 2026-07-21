from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics

from organizations.models import Organization

from .models import AuditEvent
from .serializers import AuditEventSerializer

ORGANIZATION_ID_PARAMETER = OpenApiParameter(
    name='organization_id',
    type=OpenApiTypes.UUID,
    location=OpenApiParameter.PATH,
    description='Organization UUID available through an active membership',
)


class AuditEventListView(generics.ListAPIView):
    serializer_class = AuditEventSerializer

    @extend_schema(
        summary='List immutable audit events for an organization',
        parameters=[ORGANIZATION_ID_PARAMETER],
        responses=AuditEventSerializer(many=True),
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return AuditEvent.objects.none()
        organization = get_object_or_404(
            Organization.objects.filter(
                memberships__user=self.request.user,
                memberships__is_active=True,
            ).distinct(),
            pk=self.kwargs['organization_id'],
        )
        return AuditEvent.objects.filter(organization=organization).select_related(
            'actor',
            'organization',
        )
