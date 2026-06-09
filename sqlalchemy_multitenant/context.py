"""
TenantContext — per-request tenant ID storage using contextvars.

Why contextvars and not a thread-local or global?
  - Thread-local breaks under asyncio (many coroutines share one thread).
  - A global would allow cross-request bleed on the same worker.
  - contextvars are isolated per async task and auto-propagated to child tasks,
    making them the correct primitive for request-scoped state in FastAPI.

The middleware sets the tenant_id at request start and clears it on teardown.
All session and query-level code reads it from here — never from the request
object directly — so it's testable without an HTTP stack.
"""
from contextvars import ContextVar
from typing import Optional

from sqlalchemy_multitenant.exceptions import TenantNotSetError

_tenant_id: ContextVar[Optional[str]] = ContextVar("tenant_id", default=None)


class TenantContext:
    """Namespace for managing the active tenant ID in contextvars."""

    @staticmethod
    def set(tenant_id: str) -> None:
        """Bind tenant_id to the current async context."""
        if not tenant_id or not tenant_id.strip():
            raise ValueError("tenant_id must be a non-empty string.")
        _tenant_id.set(tenant_id.strip().lower())

    @staticmethod
    def get() -> Optional[str]:
        """Return the active tenant_id, or None if not set."""
        return _tenant_id.get()

    @staticmethod
    def require() -> str:
        """
        Return the active tenant_id or raise TenantNotSetError.
        Use this in any code path that must run inside a tenant context.
        """
        tid = _tenant_id.get()
        if not tid:
            raise TenantNotSetError(
                "No tenant context is active. "
                "Ensure TenantMiddleware is installed and the request carries a valid tenant identifier."
            )
        return tid

    @staticmethod
    def clear() -> None:
        """Remove the active tenant binding. Called at request teardown."""
        _tenant_id.set(None)

    @staticmethod
    def is_set() -> bool:
        return _tenant_id.get() is not None


# Module-level alias for ergonomic imports
tenant_context = TenantContext
