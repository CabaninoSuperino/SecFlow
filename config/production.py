from django.core.exceptions import ImproperlyConfigured


def validate_production_configuration(
    *,
    production: bool,
    debug: bool,
    secret_key: str,
    allowed_hosts: list[str],
    redis_cache_url: str,
) -> None:
    if not production:
        return
    if debug:
        raise ImproperlyConfigured('DEBUG cannot be enabled in production.')
    if not secret_key or secret_key.startswith('django-insecure-'):
        raise ImproperlyConfigured(
            'A non-development DJANGO_SECRET_KEY is required in production.'
        )
    normalized_hosts = [host.strip() for host in allowed_hosts if host.strip()]
    if not normalized_hosts:
        raise ImproperlyConfigured(
            'Explicit DJANGO_ALLOWED_HOSTS are required in production.'
        )
    if '*' in normalized_hosts:
        raise ImproperlyConfigured(
            'Wildcard DJANGO_ALLOWED_HOSTS are forbidden in production.'
        )
    if not redis_cache_url.strip():
        raise ImproperlyConfigured('REDIS_CACHE_URL is required in production.')


def build_cache_configuration(
    *,
    production: bool,
    redis_cache_url: str,
) -> dict:
    if redis_cache_url:
        return {
            'default': {
                'BACKEND': 'django.core.cache.backends.redis.RedisCache',
                'LOCATION': redis_cache_url,
            }
        }
    if production:
        raise ImproperlyConfigured('REDIS_CACHE_URL is required in production.')
    return {
        'default': {
            'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
            'LOCATION': 'secflow-development',
        }
    }


def build_proxy_ssl_header(enabled: bool):
    if enabled:
        return ('HTTP_X_FORWARDED_PROTO', 'https')
    return None
