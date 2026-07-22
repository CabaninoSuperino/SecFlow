from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .health import database_is_available, redis_is_available

HealthResponseSerializer = inline_serializer(
    name='HealthResponse',
    fields={
        'status': serializers.ChoiceField(choices=('ok', 'unavailable')),
        'checks': serializers.DictField(child=serializers.CharField()),
    },
)


class BaseHealthView(APIView):
    permission_classes = (AllowAny,)
    authentication_classes = ()
    throttle_classes = ()


class LiveHealthView(BaseHealthView):
    @extend_schema(
        summary='Check that the Django process is alive',
        responses={200: HealthResponseSerializer},
        auth=[],
    )
    def get(self, request, *args, **kwargs):
        del request, args, kwargs
        return Response({'status': 'ok', 'checks': {'django': 'ok'}})


class ReadyHealthView(BaseHealthView):

    @extend_schema(
        summary='Check Django, PostgreSQL, and Redis availability',
        responses={200: HealthResponseSerializer, 503: HealthResponseSerializer},
        auth=[],
    )
    def get(self, request, *args, **kwargs):
        del request, args, kwargs
        checks = {
            'django': True,
            'postgresql': database_is_available(),
            'redis': redis_is_available(),
        }
        healthy = all(checks.values())
        body = {
            'status': 'ok' if healthy else 'unavailable',
            'checks': {
                name: 'ok' if available else 'unavailable'
                for name, available in checks.items()
            },
        }
        return Response(
            body,
            status=status.HTTP_200_OK
            if healthy
            else status.HTTP_503_SERVICE_UNAVAILABLE,
        )


class HealthView(ReadyHealthView):
    """Backward-compatible readiness endpoint."""
