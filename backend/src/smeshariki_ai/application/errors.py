class ApplicationServiceError(Exception):
    """Base error for application service operations."""


class AgentServiceUnavailableError(ApplicationServiceError):
    """Raised when the service can no longer accept background work."""


class DialogEventStoreUnavailableError(ApplicationServiceError):
    """Raised when events cannot be read from or published to the broker."""
