"""Typed application errors -> uniform JSON responses (no stack traces leaked)."""


class AppError(Exception):
    status_code = 500
    code = "internal_error"

    def __init__(self, message: str = "Internal error", *, code: str | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code


class ValidationFailed(AppError):
    status_code, code = 422, "validation_failed"


class AuthenticationError(AppError):
    status_code, code = 401, "authentication_failed"


class PermissionDenied(AppError):
    status_code, code = 403, "permission_denied"


class NotFound(AppError):
    status_code, code = 404, "not_found"


class RateLimited(AppError):
    status_code, code = 429, "rate_limited"


class AccountLocked(AppError):
    status_code, code = 423, "account_locked"


class DataSourceUnavailable(AppError):
    """The attendance data source is not configured or not reachable."""
    status_code, code = 503, "data_source_unavailable"


class MappingError(AppError):
    """Sample-DB mapping does not match the actual schema."""
    status_code, code = 500, "mapping_error"
