import importlib.util
import json
import logging
import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
import yaml
from django.conf import settings
from django.urls import Resolver404, resolve

from auditlog.context import reset_request_context, set_request_context
from config.logging import REDACTED, RequestContextRedactionFilter
from config.production import (
    build_cache_configuration,
    build_proxy_ssl_header,
    validate_production_configuration,
)
from scans.serializers import ScanSerializer

ROOT = Path(__file__).resolve().parents[1]


def production_environment(**overrides):
    environment = os.environ.copy()
    environment.update(
        {
            'DJANGO_SETTINGS_MODULE': 'config.settings',
            'DJANGO_PRODUCTION': 'True',
            'DJANGO_DEBUG': 'False',
            'DJANGO_SECRET_KEY': 'valid-production-secret-' + ('x' * 40),
            'DJANGO_ALLOWED_HOSTS': 'localhost',
            'DJANGO_CSRF_TRUSTED_ORIGINS': 'http://localhost:8080',
            'DJANGO_ENABLE_API_DOCS': 'False',
            'DJANGO_SESSION_COOKIE_SECURE': 'True',
            'DJANGO_CSRF_COOKIE_SECURE': 'True',
            'DJANGO_USE_PROXY_SSL_HEADER': 'True',
            'REDIS_CACHE_URL': 'redis://redis:6379/2',
            'POSTGRES_DB': 'secflow',
            'POSTGRES_USER': 'secflow',
            'POSTGRES_PASSWORD': 'test-only',
            'POSTGRES_HOST': 'db',
        }
    )
    environment.update(overrides)
    return environment


def run_settings_script(script, **overrides):
    return subprocess.run(
        [sys.executable, '-c', script],
        cwd=ROOT,
        env=production_environment(**overrides),
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    'overrides',
    [
        {'DJANGO_DEBUG': 'True'},
        {'DJANGO_SECRET_KEY': ''},
        {'DJANGO_SECRET_KEY': 'django-insecure-not-production'},
        {'DJANGO_ALLOWED_HOSTS': ''},
        {'DJANGO_ALLOWED_HOSTS': '*'},
        {'REDIS_CACHE_URL': ''},
    ],
)
def test_unsafe_production_settings_are_rejected(overrides):
    result = run_settings_script('import config.settings', **overrides)

    assert result.returncode != 0
    assert 'valid-production-secret' not in result.stderr
    assert 'test-only' not in result.stderr


def test_secure_production_settings_load_from_environment():
    script = """
import json
from config import settings
print(json.dumps({
    'cache': settings.CACHES['default']['BACKEND'],
    'session_secure': settings.SESSION_COOKIE_SECURE,
    'csrf_secure': settings.CSRF_COOKIE_SECURE,
    'proxy': settings.SECURE_PROXY_SSL_HEADER,
    'docs': settings.ENABLE_API_DOCS,
    'static_root': str(settings.STATIC_ROOT),
}))
"""
    result = run_settings_script(script)

    assert result.returncode == 0, result.stderr
    loaded = json.loads(result.stdout)
    assert loaded['cache'] == 'django.core.cache.backends.redis.RedisCache'
    assert loaded['session_secure'] is True
    assert loaded['csrf_secure'] is True
    assert loaded['proxy'] == ['HTTP_X_FORWARDED_PROTO', 'https']
    assert loaded['docs'] is False
    assert loaded['static_root'].endswith('staticfiles')


@pytest.mark.parametrize(('enabled', 'expected'), [(True, 3), (False, 0)])
def test_api_docs_routes_follow_environment_flag(enabled, expected):
    script = """
import django
django.setup()
from config.urls import urlpatterns
names = {'schema', 'swagger-ui', 'redoc'}
print(sum(getattr(pattern, 'name', None) in names for pattern in urlpatterns))
"""
    result = run_settings_script(
        script,
        DJANGO_ENABLE_API_DOCS=str(enabled),
    )

    assert result.returncode == 0, result.stderr
    assert int(result.stdout) == expected


def test_cache_and_proxy_helpers_keep_development_safe():
    local_cache = build_cache_configuration(production=False, redis_cache_url='')
    redis_cache = build_cache_configuration(
        production=True,
        redis_cache_url='redis://redis:6379/2',
    )

    assert local_cache['default']['BACKEND'].endswith('LocMemCache')
    assert redis_cache['default']['BACKEND'].endswith('RedisCache')
    assert build_proxy_ssl_header(False) is None
    assert build_proxy_ssl_header(True) == ('HTTP_X_FORWARDED_PROTO', 'https')


def test_production_validation_does_not_affect_development():
    validate_production_configuration(
        production=False,
        debug=True,
        secret_key='',
        allowed_hosts=['*'],
        redis_cache_url='',
    )


def test_static_is_configured_and_scan_media_is_not_public():
    assert settings.STATIC_ROOT.name == 'staticfiles'
    assert 'source_file' not in ScanSerializer.Meta.fields
    with pytest.raises(Resolver404):
        resolve('/media/private-scan.json')


def test_logging_redacts_sensitive_values_and_adds_request_id():
    request_id = uuid.uuid4()
    context_token = set_request_context(request_id=request_id)
    record = logging.LogRecord(
        name='secflow.test',
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg={
            'message': 'request processed',
            'password': 'do-not-log',
            'nested': {'refresh_token': 'jwt-do-not-log'},
        },
        args=(),
        exc_info=None,
    )
    try:
        assert RequestContextRedactionFilter().filter(record) is True
    finally:
        reset_request_context(context_token)

    assert record.request_id == str(request_id)
    assert record.msg['password'] == REDACTED
    assert record.msg['nested']['refresh_token'] == REDACTED
    assert 'do-not-log' not in str(record.msg)


def test_production_requirements_contain_runtime_dependencies_only():
    requirements = (ROOT / 'requirements' / 'production.txt').read_text().lower()

    for runtime_dependency in ('django', 'celery', 'gunicorn', 'psycopg'):
        assert runtime_dependency in requirements
    for development_dependency in (
        'pytest',
        'coverage',
        'factory',
        'ruff',
        'bandit',
        'pre-commit',
    ):
        assert development_dependency not in requirements


def test_production_compose_and_dockerfile_enforce_boundaries():
    compose = yaml.safe_load((ROOT / 'compose.prod.yaml').read_text())
    services = compose['services']
    dockerfile = (ROOT / 'Dockerfile.prod').read_text()

    assert 'ports' not in services['web']
    assert services['web']['build']['dockerfile'] == 'Dockerfile.prod'
    assert 'gunicorn' in services['web']['command']
    assert services['nginx']['ports'] == ['127.0.0.1:8080:8080']
    assert not any('scan_media' in item for item in services['nginx']['volumes'])
    assert 'ports' not in services['db']
    assert 'ports' not in services['redis']
    assert 'USER secflow' in dockerfile
    assert 'requirements/production.txt' in dockerfile
    assert 'migrate' not in dockerfile


def test_gunicorn_configuration_imports():
    spec = importlib.util.spec_from_file_location(
        'secflow_gunicorn_config',
        ROOT / 'gunicorn.conf.py',
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.bind
    assert module.workers > 0
    assert module.threads > 0
    assert module.accesslog == '-'
    assert module.errorlog == '-'


def test_nginx_serves_static_but_denies_media():
    nginx_config = (ROOT / 'nginx' / 'nginx.conf').read_text()

    assert 'server_tokens off' in nginx_config
    assert 'location ^~ /static/' in nginx_config
    assert 'alias /var/www/static/' in nginx_config
    assert 'location ^~ /media/' in nginx_config
    assert 'return 404' in nginx_config
    assert 'proxy_set_header X-Request-ID' in nginx_config


def test_container_workflow_is_valid_and_has_no_hardcoded_credentials():
    workflow_path = ROOT / '.github' / 'workflows' / 'container.yml'
    workflow = yaml.safe_load(workflow_path.read_text())
    content = workflow_path.read_text()

    assert workflow['jobs']['publish']
    assert 'Dockerfile.prod' in content
    assert 'secrets.GITHUB_TOKEN' in content
    assert 'docker/build-push-action' in content
    assert 'password: plain' not in content.lower()
    assert 'token: plain' not in content.lower()
