from contextvars import ContextVar
from dataclasses import dataclass
from uuid import UUID

from users.models import User


@dataclass(frozen=True)
class AuditRequestContext:
    request_id: UUID | None = None
    actor: User | None = None
    ip_address: str | None = None


_request_context = ContextVar(
    'audit_request_context',
    default=AuditRequestContext(),
)


def set_request_context(*, request_id, actor=None, ip_address=None):
    return _request_context.set(
        AuditRequestContext(
            request_id=request_id,
            actor=actor,
            ip_address=ip_address,
        )
    )


def reset_request_context(token) -> None:
    _request_context.reset(token)


def get_request_context() -> AuditRequestContext:
    return _request_context.get()
