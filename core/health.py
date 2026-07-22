from django.conf import settings
from django.db import connections
from redis import Redis


def database_is_available() -> bool:
    try:
        with connections['default'].cursor() as cursor:
            cursor.execute('SELECT 1')
            return cursor.fetchone() == (1,)
    except Exception:
        return False


def redis_is_available() -> bool:
    try:
        client = Redis.from_url(
            settings.REDIS_URL,
            socket_connect_timeout=settings.HEALTHCHECK_REDIS_TIMEOUT_SECONDS,
            socket_timeout=settings.HEALTHCHECK_REDIS_TIMEOUT_SECONDS,
        )
        return bool(client.ping())
    except Exception:
        return False
