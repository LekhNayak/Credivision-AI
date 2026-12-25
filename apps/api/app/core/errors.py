"""The one error shape (SDD 15.1)."""

from typing import Any


class ApiError(Exception):
    def __init__(
        self, code: str, message: str, status: int, details: dict[str, Any] | None = None
    ) -> None:
        super().__init__(message)
        self.code, self.message, self.status = code, message, status
        self.details = details or {}


def unauthenticated() -> ApiError:
    return ApiError("UNAUTHENTICATED", "Sign in or open your link again.", 401)


def forbidden(message: str = "You can't do this.", code: str = "FORBIDDEN") -> ApiError:
    return ApiError(code, message, 403)


def not_found() -> ApiError:
    return ApiError("NOT_FOUND", "Not found.", 404)


def invalid_transition(state: str, event: str) -> ApiError:
    return ApiError(
        "INVALID_TRANSITION",
        "This step is not available yet.",
        409,
        {"state": state, "event": event},
    )


def conflict(code: str, message: str, **details: Any) -> ApiError:
    return ApiError(code, message, 409, details)


def validation(message: str, **details: Any) -> ApiError:
    return ApiError("VALIDATION_ERROR", message, 422, details)


def unavailable(message: str = "This service is not available right now.") -> ApiError:
    return ApiError("PROVIDER_UNAVAILABLE", message, 503)


def not_implemented(task: str) -> ApiError:
    """Typed 501 for endpoints whose task card is not merged yet."""
    return ApiError("NOT_IMPLEMENTED", "This step is not built yet.", 501, {"task": task})
