from django.contrib.auth import get_user_model
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied

from .exceptions import (
    LastActiveOwnerError,
    MembershipAlreadyExistsError,
    MembershipPermissionDeniedError,
    OrganizationSlugAlreadyExistsError,
)
from .models import Membership, Organization
from .services import (
    add_member_as_owner,
    change_member_role,
    create_organization,
)

User = get_user_model()


class OrganizationCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Organization
        fields = ('name', 'slug')
        extra_kwargs = {'slug': {'required': False}}

    def create(self, validated_data):
        try:
            return create_organization(
                user=self.context['request'].user,
                **validated_data,
            )
        except OrganizationSlugAlreadyExistsError as error:
            raise serializers.ValidationError({'slug': str(error)}) from error


class OrganizationSerializer(serializers.ModelSerializer):
    created_by_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = Organization
        fields = (
            'id',
            'name',
            'slug',
            'created_by_id',
            'created_at',
            'updated_at',
        )
        read_only_fields = fields


class MembershipSerializer(serializers.ModelSerializer):
    user_id = serializers.IntegerField(read_only=True)
    username = serializers.CharField(source='user.username', read_only=True)
    email = serializers.EmailField(source='user.email', read_only=True)

    class Meta:
        model = Membership
        fields = (
            'id',
            'user_id',
            'username',
            'email',
            'role',
            'is_active',
            'joined_at',
        )
        read_only_fields = fields


class MembershipCreateSerializer(serializers.Serializer):
    user_id = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(),
        source='user',
    )
    role = serializers.ChoiceField(choices=Membership.Role.choices)

    def create(self, validated_data):
        try:
            return add_member_as_owner(
                organization=validated_data['organization'],
                user=validated_data['user'],
                role=validated_data['role'],
                acting_user=self.context['request'].user,
            )
        except MembershipPermissionDeniedError as error:
            raise PermissionDenied(str(error)) from error
        except MembershipAlreadyExistsError as error:
            raise serializers.ValidationError({'user_id': str(error)}) from error


class MembershipRoleUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Membership
        fields = ('role',)

    def update(self, instance, validated_data):
        try:
            return change_member_role(
                membership=instance,
                new_role=validated_data['role'],
                acting_user=self.context['request'].user,
            )
        except MembershipPermissionDeniedError as error:
            raise PermissionDenied(str(error)) from error
        except LastActiveOwnerError as error:
            raise serializers.ValidationError({'role': str(error)}) from error
