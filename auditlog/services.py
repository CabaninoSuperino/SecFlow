from collections.abc import Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from uuid import UUID

from django.db.models import Model

from organizations.models import Organization
from users.models import User

from .context import get_request_context
from .models import AuditEvent

SENSITIVE_KEYS = frozenset(
    {
        'authorization',
        'evidence',
        'jwt',
        'password',
        'raw_data',
        'secret',
        'source_file',
        'token',
    }
)


def _safe_key(key) -> str:
    return str(key)[:128]


def safe_audit_value(value, *, key: str = ''):
    normalized_key = key.casefold()
    if any(sensitive in normalized_key for sensitive in SENSITIVE_KEYS):
        return '[REDACTED]'
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (UUID, Decimal)):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Enum):
        return safe_audit_value(value.value)
    if isinstance(value, Model):
        return str(value.pk)
    if isinstance(value, Mapping):
        return {
            _safe_key(item_key): safe_audit_value(item_value, key=str(item_key))
            for item_key, item_value in value.items()
        }
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return [safe_audit_value(item) for item in value]
    return str(value)


def record_audit_event(
    *,
    organization: Organization,
    actor: User | None,
    action: str,
    object_type: str,
    object_id,
    old_values: dict | None = None,
    new_values: dict | None = None,
    metadata: dict | None = None,
) -> AuditEvent:
    context = get_request_context()
    effective_actor = actor if actor is not None else context.actor
    return AuditEvent.objects.create(
        organization=organization,
        actor=effective_actor,
        action=action,
        object_type=object_type,
        object_id=object_id,
        old_values=safe_audit_value(old_values or {}),
        new_values=safe_audit_value(new_values or {}),
        metadata=safe_audit_value(metadata or {}),
        ip_address=context.ip_address,
        request_id=context.request_id,
    )
