import os

from django.conf import settings

from config.celery import app as celery_app
from core.tasks import add


def test_postgresql_database_engine_is_configured():
    database = settings.DATABASES['default']
    configured_name = os.environ.get('POSTGRES_DB', 'secflow')

    assert database['ENGINE'] == 'django.db.backends.postgresql'
    assert database['NAME'] in {configured_name, f'test_{configured_name}'}
    assert database['USER'] == os.environ.get('POSTGRES_USER', 'secflow')
    assert database['HOST'] == os.environ.get('POSTGRES_HOST', 'localhost')
    assert database['PORT'] == int(os.environ.get('POSTGRES_PORT', '5432'))


def test_celery_settings_are_loaded():
    assert celery_app.conf.broker_url == settings.CELERY_BROKER_URL
    assert celery_app.conf.result_backend == settings.CELERY_RESULT_BACKEND
    assert celery_app.conf.accept_content == ['json']
    assert celery_app.conf.task_serializer == 'json'
    assert celery_app.conf.result_serializer == 'json'
    assert celery_app.conf.timezone == settings.TIME_ZONE


def test_add_task_returns_sum_without_worker():
    assert add.run(2, 3) == 5
