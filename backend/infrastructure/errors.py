"""Domain errors raised by services. The API layer maps them onto the error envelope.

Services never import DRF; they raise these and the exception handler renders
{ "error": { "code", "message", "details" } } with the matching HTTP status.
"""

from typing import Any


class DomainError(Exception):
    status_code = 400
    code = "BAD_REQUEST"
    default_message = "The request could not be processed."

    def __init__(self, message: str | None = None, *, code: str | None = None,
                 details: dict[str, Any] | None = None) -> None:
        self.message = message or self.default_message
        if code:
            self.code = code
        self.details = details or {}
        super().__init__(self.message)


class ValidationFailed(DomainError):
    status_code = 400
    code = "VALIDATION_ERROR"
    default_message = "Some fields are invalid."


class NotFound(DomainError):
    status_code = 404
    code = "NOT_FOUND"
    default_message = "Not found."


class Forbidden(DomainError):
    status_code = 403
    code = "FORBIDDEN"
    default_message = "You do not have permission to perform this action."


class Conflict(DomainError):
    status_code = 409
    code = "CONFLICT"
    default_message = "The request conflicts with the current state."


class RateLimited(DomainError):
    status_code = 429
    code = "RATE_LIMITED"
    default_message = "Too many requests. Try again shortly."
