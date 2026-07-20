from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.checks import run_checks
from django.urls import reverse

from users.models import User


def test_django_starts():
    assert not run_checks()


def test_custom_user_model_is_configured():
    assert settings.AUTH_USER_MODEL == 'users.User'
    assert get_user_model() is User

    email_field = User._meta.get_field('email')
    assert email_field.unique
    assert not email_field.blank
    assert User._meta.get_field('username').unique


def test_openapi_schema_endpoint_is_available(client):
    response = client.get(reverse('schema'))

    assert response.status_code == 200


def test_swagger_endpoint_is_available(client):
    response = client.get(reverse('swagger-ui'))

    assert response.status_code == 200
