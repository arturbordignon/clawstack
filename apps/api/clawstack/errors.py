"""Domain errors. Services raise these; the API layer maps them to HTTP responses."""

from typing import Any, ClassVar


class ClawstackError(Exception):
    status: ClassVar[int] = 400
    code: ClassVar[str] = "bad_request"

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class InvalidRequestError(ClawstackError):
    status = 422
    code = "invalid_request"


class AuthenticationError(ClawstackError):
    status = 401
    code = "unauthenticated"


class PermissionDeniedError(ClawstackError):
    status = 403
    code = "permission_denied"


class NotFoundError(ClawstackError):
    status = 404
    code = "not_found"


class ConflictError(ClawstackError):
    status = 409
    code = "conflict"


class LimitExceededError(ClawstackError):
    status = 429
    code = "limit_exceeded"


class ServiceUnavailableError(ClawstackError):
    status = 503
    code = "service_unavailable"
