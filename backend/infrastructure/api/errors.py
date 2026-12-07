"""Standard error envelope for every API error response."""

import logging
from typing import Any

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404, JsonResponse
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError

from infrastructure.errors import DomainError

logger = logging.getLogger(__name__)


def envelope(code: str, message: str, details: Any = None) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "details": details or {}}}


def _message_from(detail: Any, fallback: str) -> str:
    if isinstance(detail, str):
        return detail
    if isinstance(detail, list) and detail and isinstance(detail[0], str):
        return detail[0]
    return fallback


def exception_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    if isinstance(exc, DomainError):
        return Response(envelope(exc.code, exc.message, exc.details), status=exc.status_code)

    if isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, DjangoPermissionDenied):
        exc = exceptions.PermissionDenied()
    elif isinstance(exc, TokenError):
        exc = InvalidToken(exc.args[0] if exc.args else None)

    response = drf_exception_handler(exc, context)
    if response is None:
        return None

    if isinstance(exc, exceptions.ValidationError):
        body = envelope("VALIDATION_ERROR", "Some fields are invalid.", exc.detail)
    elif isinstance(exc, (exceptions.NotAuthenticated, exceptions.AuthenticationFailed)):
        code = getattr(exc, "outpost_code", None) or "UNAUTHORIZED"
        body = envelope(code, _message_from(exc.detail, "Authentication required."))
        response.status_code = status.HTTP_401_UNAUTHORIZED
    elif isinstance(exc, exceptions.PermissionDenied):
        body = envelope("FORBIDDEN", _message_from(exc.detail, "Forbidden."))
    elif isinstance(exc, exceptions.NotFound):
        body = envelope("NOT_FOUND", "Not found.")
    elif isinstance(exc, exceptions.Throttled):
        body = envelope(
            "RATE_LIMITED", "Too many requests. Try again shortly.", {"retry_after": exc.wait}
        )
    elif isinstance(exc, exceptions.MethodNotAllowed):
        body = envelope("METHOD_NOT_ALLOWED", _message_from(exc.detail, "Method not allowed."))
    elif isinstance(exc, exceptions.UnsupportedMediaType):
        body = envelope("UNSUPPORTED_MEDIA_TYPE", _message_from(exc.detail, "Unsupported."))
    elif isinstance(exc, exceptions.ParseError):
        body = envelope("VALIDATION_ERROR", _message_from(exc.detail, "Malformed request body."))
    else:
        body = envelope(
            getattr(exc, "default_code", "ERROR").upper(), _message_from(exc.detail, "Error.")
        )
    response.data = body
    return response


def json_404(request, exception=None) -> JsonResponse:
    return JsonResponse(envelope("NOT_FOUND", "Not found."), status=404)


def json_500(request) -> JsonResponse:
    return JsonResponse(envelope("SERVER_ERROR", "Something went wrong on our side."), status=500)
