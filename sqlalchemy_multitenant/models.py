"""
TenantAwareMixin — shared-table isolation strategy.

Every model that mixes this in gets a tenant_id column.
The TenantSession's do_orm_execute hook automatically injects
WHERE tenant_id = :active_tenant on every SELECT, and the
before_flush hook enforces tenant_id on INSERT/UPDATE.

This is the "shared table" approach — all tenants in the same
physical table, isolated by application-enforced filtering.

Contrast with schema_per_tenant (see schema.py) where each tenant
gets a dedicated PostgreSQL schema and isolation is enforced at the
DB level via search_path.
"""
from typing import ClassVar, Optional

from sqlalchemy import String, event
from sqlalchemy.orm import Mapped, mapped_column


class TenantAwareMixin:
    """
    Mixin for shared-table multi-tenancy.

    Adds:
      - tenant_id: indexed String column
      - alive_for_tenant(tid): class-level filter expression
    """

    tenant_id: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
    )

    @classmethod
    def tenant_filter(cls, tenant_id: str):
        """WHERE tenant_id = :tid — for manual query construction."""
        return cls.tenant_id == tenant_id
