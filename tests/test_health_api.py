from unittest.mock import patch

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


@patch('core.views.redis_is_available', return_value=True)
def test_health_returns_200_without_authentication(mock_redis, client):
    response = client.get(reverse('health'))

    assert response.status_code == 200
    assert response.json() == {
        'status': 'ok',
        'checks': {'django': 'ok', 'postgresql': 'ok', 'redis': 'ok'},
    }
    mock_redis.assert_called_once_with()


@patch('core.views.database_is_available', return_value=False)
@patch('core.views.redis_is_available', return_value=True)
def test_health_returns_503_when_postgresql_is_unavailable(mock_redis, mock_db, client):
    response = client.get(reverse('health'))

    assert response.status_code == 503
    assert response.json()['checks']['postgresql'] == 'unavailable'
    assert 'password' not in str(response.json()).lower()
    assert 'hostname' not in str(response.json()).lower()
    mock_db.assert_called_once_with()
    mock_redis.assert_called_once_with()


@patch('core.views.database_is_available', return_value=True)
@patch('core.views.redis_is_available', return_value=False)
def test_health_returns_503_when_redis_is_unavailable(mock_redis, mock_db, client):
    response = client.get(reverse('health'))

    assert response.status_code == 503
    assert response.json()['checks']['redis'] == 'unavailable'
    assert 'redis://' not in str(response.json())
    mock_db.assert_called_once_with()
    mock_redis.assert_called_once_with()
