"""Exceptions used across the trader ERP. Callers get a code and whether a retry can help."""
class TraderError(Exception):
    code, retryable = "error", False
    def __init__(self, message="", **info):
        super().__init__(message); self.info = info
class ValidationFailed(TraderError): code = "validation_failed"
class DuplicateRequest(TraderError): code = "duplicate"
class AuthError(TraderError): code = "unauthenticated"
class Forbidden(TraderError): code = "forbidden"
class RetryExhausted(TraderError): code = "retry_exhausted"
class ServiceUnavailable(TraderError): code, retryable = "service_unavailable", True
class QueueUnavailable(ServiceUnavailable): code = "queue_unavailable"
