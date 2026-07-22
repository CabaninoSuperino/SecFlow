import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from organizations.models import Organization
from tests.factories import UserFactory
from users.models import User

pytestmark = pytest.mark.django_db

STRONG_PASSWORD = 'Correct-Horse-2026!'


def registration_payload(**overrides):
    payload = {
        'username': 'new-user',
        'email': 'New-User@Example.COM',
        'password': STRONG_PASSWORD,
        'password_confirm': STRONG_PASSWORD,
        'first_name': 'New',
        'last_name': 'User',
    }
    payload.update(overrides)
    return payload


def authenticated_client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def token_pair(client, user, password='test-password'):
    response = client.post(
        reverse('auth-token'),
        {'username': user.username, 'password': password},
        format='json',
    )
    assert response.status_code == 200
    return response.json()


def test_registration_creates_only_user_and_hides_passwords():
    response = APIClient().post(
        reverse('auth-register'),
        registration_payload(),
        format='json',
    )

    user = User.objects.get(username='new-user')
    assert response.status_code == 201
    assert user.email == 'new-user@example.com'
    assert user.check_password(STRONG_PASSWORD)
    assert 'password' not in response.json()
    assert 'password_confirm' not in response.json()
    assert not Organization.objects.exists()


def test_registration_rejects_password_mismatch_and_weak_password():
    mismatch = APIClient().post(
        reverse('auth-register'),
        registration_payload(password_confirm='Different-Pass-2026!'),
        format='json',
    )
    weak = APIClient().post(
        reverse('auth-register'),
        registration_payload(
            username='weak-user',
            email='weak@example.com',
            password='password',
            password_confirm='password',
        ),
        format='json',
    )

    assert mismatch.status_code == 400
    assert weak.status_code == 400


def test_registration_rejects_duplicate_username():
    UserFactory(username='new-user', email='existing@example.com')

    response = APIClient().post(
        reverse('auth-register'),
        registration_payload(),
        format='json',
    )

    assert response.status_code == 400


def test_registration_rejects_email_with_different_case():
    UserFactory(username='existing', email='new-user@example.com')

    response = APIClient().post(
        reverse('auth-register'),
        registration_payload(username='another-user'),
        format='json',
    )

    assert response.status_code == 400


def test_token_login_returns_access_and_refresh_without_leaking_account_state():
    user = UserFactory()
    client = APIClient()

    valid = token_pair(client, user)
    wrong_password = client.post(
        reverse('auth-token'),
        {'username': user.username, 'password': 'wrong-password'},
        format='json',
    )
    unknown_user = client.post(
        reverse('auth-token'),
        {'username': 'missing-user', 'password': 'wrong-password'},
        format='json',
    )

    assert {'access', 'refresh'} <= valid.keys()
    assert wrong_password.status_code == 401
    assert unknown_user.status_code == 401
    assert wrong_password.json() == unknown_user.json()


def test_refresh_rotates_token_and_blacklists_previous_refresh():
    user = UserFactory()
    client = APIClient()
    pair = token_pair(client, user)

    rotated = client.post(
        reverse('auth-token-refresh'),
        {'refresh': pair['refresh']},
        format='json',
    )
    reused = client.post(
        reverse('auth-token-refresh'),
        {'refresh': pair['refresh']},
        format='json',
    )

    assert rotated.status_code == 200
    assert {'access', 'refresh'} <= rotated.json().keys()
    assert rotated.json()['refresh'] != pair['refresh']
    assert reused.status_code == 401


def test_logout_blacklists_current_users_refresh_token():
    user = UserFactory()
    client = APIClient()
    pair = token_pair(client, user)
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {pair['access']}")

    logout = client.post(
        reverse('auth-logout'),
        {'refresh': pair['refresh']},
        format='json',
    )
    reused = APIClient().post(
        reverse('auth-token-refresh'),
        {'refresh': pair['refresh']},
        format='json',
    )

    assert logout.status_code == 204
    assert reused.status_code == 401


def test_me_requires_authentication_and_returns_current_user():
    user = UserFactory(first_name='Alice', last_name='Example')

    anonymous = APIClient().get(reverse('auth-me'))
    authenticated = authenticated_client(user).get(reverse('auth-me'))

    assert anonymous.status_code == 401
    assert authenticated.status_code == 200
    assert authenticated.json()['id'] == user.pk
    assert authenticated.json()['email'] == user.email


def test_me_patch_changes_only_names_and_rejects_protected_fields():
    user = UserFactory(first_name='Before')
    client = authenticated_client(user)

    updated = client.patch(
        reverse('auth-me'),
        {'first_name': 'After', 'last_name': 'Name'},
        format='json',
    )
    forbidden = client.patch(
        reverse('auth-me'),
        {
            'email': 'changed@example.com',
            'username': 'changed',
            'is_staff': True,
        },
        format='json',
    )

    user.refresh_from_db()
    assert updated.status_code == 200
    assert forbidden.status_code == 400
    assert user.first_name == 'After'
    assert user.last_name == 'Name'
    assert user.username != 'changed'
    assert user.email != 'changed@example.com'
    assert user.is_staff is False


def test_change_password_requires_correct_current_password():
    user = UserFactory()

    response = authenticated_client(user).post(
        reverse('auth-change-password'),
        {
            'current_password': 'incorrect',
            'new_password': STRONG_PASSWORD,
            'new_password_confirm': STRONG_PASSWORD,
        },
        format='json',
    )

    user.refresh_from_db()
    assert response.status_code == 400
    assert user.check_password('test-password')


def test_change_password_rejects_mismatch_and_weak_password():
    user = UserFactory()
    client = authenticated_client(user)

    mismatch = client.post(
        reverse('auth-change-password'),
        {
            'current_password': 'test-password',
            'new_password': STRONG_PASSWORD,
            'new_password_confirm': 'Different-Pass-2026!',
        },
        format='json',
    )
    weak = client.post(
        reverse('auth-change-password'),
        {
            'current_password': 'test-password',
            'new_password': 'password',
            'new_password_confirm': 'password',
        },
        format='json',
    )

    assert mismatch.status_code == 400
    assert weak.status_code == 400


def test_successful_password_change_invalidates_old_password():
    user = UserFactory()
    response = authenticated_client(user).post(
        reverse('auth-change-password'),
        {
            'current_password': 'test-password',
            'new_password': STRONG_PASSWORD,
            'new_password_confirm': STRONG_PASSWORD,
        },
        format='json',
    )

    user.refresh_from_db()
    assert response.status_code == 204
    assert not user.check_password('test-password')
    assert user.check_password(STRONG_PASSWORD)
