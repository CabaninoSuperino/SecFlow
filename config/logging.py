import logging
import re
from collections.abc import Mapping

from django.core.exceptions import AppRegistryNotReady

REDACTED = '[REDACTED]'
SENSITIVE_FIELDS = frozenset(
    {
        'password',
        'token',
        'refresh',
        'access',
        'authorization',
        'secret',
        'source_file',
        'raw_data',
        'evidence',
    }
)
SENSITIVE_ASSIGNMENT = re.compile(
    r'(?i)(["\']?(?:password|token|refresh|access|authorization|secret|'
    r'source_file|raw_data|evidence)["\']?)(\s*[=:]\s*)'
    r'(?:Bearer\s+[^\s,;]+|["\'][^"\']*["\']|[^\s,;]+)'
)
BEARER_TOKEN = re.compile(r'(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+')
URI_CREDENTIALS = re.compile(r'(?i)(://)([^/@\s]+)@')


def _is_sensitive_key(key) -> bool:
    normalized = str(key).lower()
    return any(field in normalized for field in SENSITIVE_FIELDS)


def redact_sensitive(value):
    if isinstance(value, Mapping):
        return {
            key: REDACTED if _is_sensitive_key(key) else redact_sensitive(item)
            for key, item in value.items()
        }
    if isinstance(value, tuple):
        return tuple(redact_sensitive(item) for item in value)
    if isinstance(value, list):
        return [redact_sensitive(item) for item in value]
    if isinstance(value, str):
        redacted = BEARER_TOKEN.sub('Bearer [REDACTED]', value)
        redacted = SENSITIVE_ASSIGNMENT.sub(r'\1\2[REDACTED]', redacted)
        return URI_CREDENTIALS.sub(r'\1[REDACTED]@', redacted)
    return value


class RequestContextRedactionFilter(logging.Filter):
    def filter(self, record):
        record.msg = redact_sensitive(record.msg)
        if record.args:
            record.args = redact_sensitive(record.args)
        request_id = '-'
        try:
            from auditlog.context import get_request_context

            context_request_id = get_request_context().request_id
            if context_request_id is not None:
                request_id = str(context_request_id)
        except (ImportError, AppRegistryNotReady):
            request_id = '-'
        record.request_id = request_id
        return True
