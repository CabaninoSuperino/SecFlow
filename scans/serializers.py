from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied

from .exceptions import ScanDomainError, ScanPermissionDeniedError
from .models import Scan
from .services import upload_scan


class ScanUploadSerializer(serializers.Serializer):
    file = serializers.FileField(write_only=True)

    def validate(self, attrs):
        protected_fields = {
            'project',
            'uploaded_by',
            'scanner',
            'source_file',
            'original_filename',
            'file_sha256',
            'status',
            'processed_findings',
            'created_findings',
            'updated_findings',
            'ignored_findings',
            'error_findings',
            'total_findings',
        }
        supplied = protected_fields.intersection(self.initial_data)
        if supplied:
            raise serializers.ValidationError(
                {field: 'This field cannot be supplied.' for field in supplied}
            )
        return attrs

    def create(self, validated_data):
        try:
            return upload_scan(
                project=validated_data['project'],
                user=self.context['request'].user,
                uploaded_file=validated_data['file'],
            )
        except ScanPermissionDeniedError as error:
            raise PermissionDenied(str(error)) from error
        except ScanDomainError as error:
            raise serializers.ValidationError({'detail': str(error)}) from error


class ScanSerializer(serializers.ModelSerializer):
    project_id = serializers.UUIDField(read_only=True)
    uploaded_by_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = Scan
        fields = (
            'id',
            'project_id',
            'uploaded_by_id',
            'scanner',
            'original_filename',
            'file_sha256',
            'status',
            'processed_findings',
            'created_findings',
            'updated_findings',
            'ignored_findings',
            'error_findings',
            'total_findings',
            'error_message',
            'started_at',
            'completed_at',
            'created_at',
            'updated_at',
        )
        read_only_fields = fields
