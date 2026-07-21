from rest_framework import serializers

from .models import AuditEvent


class AuditEventSerializer(serializers.ModelSerializer):
    organization_id = serializers.UUIDField(read_only=True)
    actor_id = serializers.IntegerField(read_only=True, allow_null=True)

    class Meta:
        model = AuditEvent
        fields = (
            'id',
            'organization_id',
            'actor_id',
            'action',
            'object_type',
            'object_id',
            'old_values',
            'new_values',
            'metadata',
            'ip_address',
            'request_id',
            'created_at',
        )
        read_only_fields = fields
