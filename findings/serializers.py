from rest_framework import serializers

from .models import Finding


class FindingSerializer(serializers.ModelSerializer):
    project_id = serializers.UUIDField(read_only=True)
    asset_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = Finding
        fields = (
            'id',
            'project_id',
            'asset_id',
            'scanner',
            'external_id',
            'title',
            'severity',
            'protocol',
            'port',
            'endpoint',
            'description',
            'recommendation',
            'evidence',
            'fingerprint',
            'status',
            'first_seen_at',
            'last_seen_at',
            'times_detected',
            'is_active',
            'created_at',
            'updated_at',
        )
        read_only_fields = fields
