from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied

from .exceptions import AssetDomainError, AssetPermissionDeniedError
from .models import Asset
from .services import create_asset, update_asset


def _reject_protected_fields(serializer, field_names: set[str]) -> None:
    supplied_fields = field_names.intersection(serializer.initial_data)
    if supplied_fields:
        fields = ', '.join(sorted(supplied_fields))
        raise serializers.ValidationError(
            {field: 'This field cannot be supplied.' for field in supplied_fields}
            | {'detail': f'Protected asset fields: {fields}.'}
        )


class AssetCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Asset
        fields = (
            'name',
            'asset_type',
            'identifier',
            'criticality',
            'internet_exposed',
            'description',
        )

    def validate(self, attrs):
        _reject_protected_fields(
            self,
            {'project', 'created_by', 'created_at', 'updated_at', 'is_active'},
        )
        return attrs

    def create(self, validated_data):
        try:
            return create_asset(
                project=validated_data.pop('project'),
                user=self.context['request'].user,
                **validated_data,
            )
        except AssetPermissionDeniedError as error:
            raise PermissionDenied(str(error)) from error
        except AssetDomainError as error:
            raise serializers.ValidationError({'detail': str(error)}) from error


class AssetSerializer(serializers.ModelSerializer):
    project_id = serializers.UUIDField(read_only=True)
    created_by_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = Asset
        fields = (
            'id',
            'project_id',
            'name',
            'asset_type',
            'identifier',
            'criticality',
            'internet_exposed',
            'description',
            'is_active',
            'created_by_id',
            'created_at',
            'updated_at',
        )
        read_only_fields = fields


class AssetUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Asset
        fields = (
            'name',
            'asset_type',
            'identifier',
            'criticality',
            'internet_exposed',
            'description',
        )

    def validate(self, attrs):
        _reject_protected_fields(
            self,
            {'project', 'created_by', 'created_at', 'updated_at', 'is_active'},
        )
        return attrs

    def update(self, instance, validated_data):
        try:
            return update_asset(
                asset=instance,
                acting_user=self.context['request'].user,
                **validated_data,
            )
        except AssetPermissionDeniedError as error:
            raise PermissionDenied(str(error)) from error
        except AssetDomainError as error:
            raise serializers.ValidationError({'detail': str(error)}) from error
