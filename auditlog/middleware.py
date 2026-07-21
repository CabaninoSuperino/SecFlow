import uuid

from .context import reset_request_context, set_request_context


def _request_id(request) -> uuid.UUID:
    supplied = request.headers.get('X-Request-ID', '')
    try:
        return uuid.UUID(supplied)
    except (TypeError, ValueError, AttributeError):
        return uuid.uuid4()


class RequestContextMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request_id = _request_id(request)
        request.request_id = request_id
        user = getattr(request, 'user', None)
        actor = user if getattr(user, 'is_authenticated', False) else None
        token = set_request_context(
            request_id=request_id,
            actor=actor,
            ip_address=request.META.get('REMOTE_ADDR'),
        )
        try:
            response = self.get_response(request)
            response['X-Request-ID'] = str(request_id)
            return response
        finally:
            reset_request_context(token)
