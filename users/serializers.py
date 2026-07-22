from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import RefreshToken

from .exceptions import DuplicateUserError, InvalidCurrentPasswordError
from .models import User
from .services import (
    change_user_password,
    password_validation_messages,
    register_user,
)


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = (
            'id',
            'username',
            'email',
            'first_name',
            'last_name',
            'date_joined',
        )
        read_only_fields = fields


class RegisterSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    password_confirm = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
    )
    first_name = serializers.CharField(max_length=150, required=False, default='')
    last_name = serializers.CharField(max_length=150, required=False, default='')

    def validate(self, attrs):
        if attrs['password'] != attrs['password_confirm']:
            raise serializers.ValidationError(
                {'password_confirm': 'Passwords do not match.'}
            )
        return attrs

    def create(self, validated_data):
        validated_data.pop('password_confirm')
        try:
            return register_user(**validated_data)
        except DuplicateUserError as error:
            raise serializers.ValidationError({'detail': str(error)}) from error
        except DjangoValidationError as error:
            raise serializers.ValidationError(
                {'password': password_validation_messages(error)}
            ) from error


class UserUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ('first_name', 'last_name')

    def validate(self, attrs):
        unsupported = set(self.initial_data) - set(self.fields)
        if unsupported:
            raise serializers.ValidationError(
                {field: 'This field cannot be changed here.' for field in unsupported}
            )
        return attrs


class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True, trim_whitespace=False)
    new_password = serializers.CharField(write_only=True, trim_whitespace=False)
    new_password_confirm = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
    )

    def validate(self, attrs):
        if attrs['new_password'] != attrs['new_password_confirm']:
            raise serializers.ValidationError(
                {'new_password_confirm': 'Passwords do not match.'}
            )
        return attrs

    def save(self, **kwargs):
        del kwargs
        try:
            return change_user_password(
                user=self.context['request'].user,
                current_password=self.validated_data['current_password'],
                new_password=self.validated_data['new_password'],
            )
        except InvalidCurrentPasswordError as error:
            raise serializers.ValidationError(
                {'current_password': str(error)}
            ) from error
        except DjangoValidationError as error:
            raise serializers.ValidationError(
                {'new_password': password_validation_messages(error)}
            ) from error


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField(write_only=True, trim_whitespace=False)

    def save(self, **kwargs):
        del kwargs
        try:
            token = RefreshToken(self.validated_data['refresh'])
            user_id = token.get(api_settings.USER_ID_CLAIM)
            current_user_id = getattr(
                self.context['request'].user,
                api_settings.USER_ID_FIELD,
            )
            if str(user_id) != str(current_user_id):
                raise TokenError('Token does not belong to the current user.')
            token.blacklist()
        except TokenError as error:
            raise serializers.ValidationError(
                {'refresh': 'The refresh token is invalid or already revoked.'}
            ) from error
        return {}
