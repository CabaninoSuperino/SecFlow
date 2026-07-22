import os


def _integer(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


bind = os.environ.get('GUNICORN_BIND', '0.0.0.0:8000')
workers = _integer('GUNICORN_WORKERS', 2)
threads = _integer('GUNICORN_THREADS', 2)
timeout = _integer('GUNICORN_TIMEOUT', 60)
graceful_timeout = _integer('GUNICORN_GRACEFUL_TIMEOUT', 30)
keepalive = _integer('GUNICORN_KEEPALIVE', 5)
max_requests = _integer('GUNICORN_MAX_REQUESTS', 1000)
max_requests_jitter = _integer('GUNICORN_MAX_REQUESTS_JITTER', 100)
loglevel = os.environ.get('GUNICORN_LOG_LEVEL', 'info')
accesslog = '-'
errorlog = '-'
capture_output = True
access_log_format = (
    '%({x-forwarded-for}i)s %(l)s %(u)s %(t)s "%(r)s" '
    '%(s)s %(b)s "%(f)s" "%(a)s" %(L)s'
)
