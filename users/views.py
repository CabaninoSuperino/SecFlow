from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import generics, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework_simplejwt.serializers import (
    TokenObtainPairSerializer,
    TokenRefreshSerializer,
)
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from .serializers import (
    ChangePasswordSerializer,
    LogoutSerializer,
    RegisterSerializer,
    UserSerializer,
    UserUpdateSerializer,
)


class RegisterView(generics.GenericAPIView):
    permission_classes = (AllowAny,)
    authentication_classes = ()
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = 'register'
    serializer_class = RegisterSerializer

    @extend_schema(
        summary='Register a user',
        request=RegisterSerializer,
        responses={201: UserSerializer},
    )
    def post(self, request, *args, **kwargs):
        del args, kwargs
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


@extend_schema_view(
    post=extend_schema(
        summary='Obtain an access and refresh token pair',
        request=TokenObtainPairSerializer,
        responses=TokenObtainPairSerializer,
    )
)
class LoginView(TokenObtainPairView):
    permission_classes = (AllowAny,)
    authentication_classes = ()
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = 'token'


@extend_schema_view(
    post=extend_schema(
        summary='Rotate a refresh token and obtain a new access token',
        request=TokenRefreshSerializer,
        responses=TokenRefreshSerializer,
    )
)
class RefreshView(TokenRefreshView):
    permission_classes = (AllowAny,)
    authentication_classes = ()
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = 'token'


class LogoutView(generics.GenericAPIView):
    serializer_class = LogoutSerializer

    @extend_schema(
        summary='Blacklist a refresh token',
        request=LogoutSerializer,
        responses={204: None},
    )
    def post(self, request, *args, **kwargs):
        del args, kwargs
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(generics.GenericAPIView):
    def get_serializer_class(self):
        if self.request.method == 'PATCH':
            return UserUpdateSerializer
        return UserSerializer

    @extend_schema(summary='Return the current user', responses=UserSerializer)
    def get(self, request, *args, **kwargs):
        del args, kwargs
        return Response(UserSerializer(request.user).data)

    @extend_schema(
        summary='Update the current user profile',
        request=UserUpdateSerializer,
        responses=UserSerializer,
    )
    def patch(self, request, *args, **kwargs):
        del args, kwargs
        serializer = UserUpdateSerializer(
            request.user,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(UserSerializer(user).data)


class ChangePasswordView(generics.GenericAPIView):
    serializer_class = ChangePasswordSerializer
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = 'password_change'

    @extend_schema(
        summary='Change the current user password',
        request=ChangePasswordSerializer,
        responses={204: None},
    )
    def post(self, request, *args, **kwargs):
        del args, kwargs
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(status=status.HTTP_204_NO_CONTENT)
