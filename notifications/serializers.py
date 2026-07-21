from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied

from .exceptions import (
    NotificationDomainError,
    NotificationPermissionDeniedError,
)
from .models import Notification, SlaPolicy
from .services import create_sla_policy, update_sla_policy


def _raise_api_error(error):
    if isinstance(error, NotificationPermissionDeniedError):
        raise PermissionDenied(str(error)) from error
    raise serializers.ValidationError({'detail': str(error)}) from error


class SlaPolicySerializer(serializers.ModelSerializer):
    organization_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = SlaPolicy
        fields = (
            'id',
            'organization_id',
            'severity',
            'remediation_days',
            'warning_hours',
            'is_active',
            'created_at',
            'updated_at',
        )
        read_only_fields = fields


class SlaPolicyWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = SlaPolicy
        fields = ('severity', 'remediation_days', 'warning_hours')

    def validate(self, attrs):
        forbidden = {'organization', 'is_active', 'created_at', 'updated_at'}.intersection(
            self.initial_data
        )
        if forbidden:
            raise serializers.ValidationError(
                {field: 'This field cannot be supplied.' for field in forbidden}
            )
        return attrs

    def create(self, validated_data):
        try:
            return create_sla_policy(
                organization=validated_data.pop('organization'),
                actor=self.context['request'].user,
                **validated_data,
            )
        except NotificationDomainError as error:
            _raise_api_error(error)

    def update(self, instance, validated_data):
        try:
            return update_sla_policy(
                policy=instance,
                actor=self.context['request'].user,
                **validated_data,
            )
        except NotificationDomainError as error:
            _raise_api_error(error)


class NotificationSerializer(serializers.ModelSerializer):
    organization_id = serializers.UUIDField(read_only=True)
    recipient_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = Notification
        fields = (
            'id',
            'organization_id',
            'recipient_id',
            'notification_type',
            'title',
            'message',
            'object_type',
            'object_id',
            'metadata',
            'read_at',
            'created_at',
        )
        read_only_fields = fields


class NotificationReadAllSerializer(serializers.Serializer):
    updated = serializers.IntegerField(read_only=True)
