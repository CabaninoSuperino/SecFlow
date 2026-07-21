from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied

from .exceptions import (
    ProjectDomainError,
    ProjectPermissionDeniedError,
)
from .models import Project
from .services import create_project, update_project


def _reject_protected_fields(serializer, field_names: set[str]) -> None:
    supplied_fields = field_names.intersection(serializer.initial_data)
    if supplied_fields:
        fields = ', '.join(sorted(supplied_fields))
        raise serializers.ValidationError(
            {field: 'This field cannot be supplied.' for field in supplied_fields}
            | {'detail': f'Protected project fields: {fields}.'}
        )


class ProjectCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Project
        fields = ('name', 'slug', 'description')
        extra_kwargs = {'slug': {'required': False}}

    def validate(self, attrs):
        _reject_protected_fields(
            self,
            {'organization', 'created_by', 'created_at', 'updated_at', 'is_active'},
        )
        return attrs

    def create(self, validated_data):
        try:
            return create_project(
                organization=validated_data.pop('organization'),
                user=self.context['request'].user,
                **validated_data,
            )
        except ProjectPermissionDeniedError as error:
            raise PermissionDenied(str(error)) from error
        except ProjectDomainError as error:
            raise serializers.ValidationError({'detail': str(error)}) from error


class ProjectSerializer(serializers.ModelSerializer):
    organization_id = serializers.UUIDField(read_only=True)
    created_by_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = Project
        fields = (
            'id',
            'organization_id',
            'name',
            'slug',
            'description',
            'is_active',
            'created_by_id',
            'created_at',
            'updated_at',
        )
        read_only_fields = fields


class ProjectUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Project
        fields = ('name', 'slug', 'description')

    def validate(self, attrs):
        _reject_protected_fields(
            self,
            {'organization', 'created_by', 'created_at', 'updated_at', 'is_active'},
        )
        return attrs

    def update(self, instance, validated_data):
        try:
            return update_project(
                project=instance,
                acting_user=self.context['request'].user,
                **validated_data,
            )
        except ProjectPermissionDeniedError as error:
            raise PermissionDenied(str(error)) from error
        except ProjectDomainError as error:
            raise serializers.ValidationError({'detail': str(error)}) from error
