class MultiTenantError(Exception):
    """Base for all multi-tenant isolation errors."""


class TenantNotSetError(MultiTenantError):
    """
    Raised when a tenant-scoped session is used but no tenant_id is bound.
    This is a programmer error — tenant context must be set before any DB access.
    """


class TenantNotFoundError(MultiTenantError):
    """Raised when the requested tenant does not exist in the registry."""


class CrossTenantAccessError(MultiTenantError):
    """
    Raised when a write operation attempts to set a tenant_id different from
    the active tenant context. Prevents accidental cross-tenant data insertion.
    """
