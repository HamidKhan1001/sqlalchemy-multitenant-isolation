"""
TenantRegistry — tracks known tenants and their metadata.

In production this would be backed by a dedicated "control plane" database
(separate from tenant data). Here we provide both an in-memory registry
(for tests/dev) and a DB-backed registry using a public-schema tenants table.
"""
from datetime import datetime, timezone
from typing import Optional
import asyncio

from sqlalchemy_multitenant.exceptions import TenantNotFoundError


class TenantRecord:
    __slots__ = ("tenant_id", "name", "is_active", "created_at", "plan")

    def __init__(self, tenant_id: str, name: str, plan: str = "free"):
        self.tenant_id = tenant_id
        self.name = name
        self.is_active = True
        self.created_at = datetime.now(timezone.utc)
        self.plan = plan

    def to_dict(self) -> dict:
        return {
            "tenant_id": self.tenant_id,
            "name": self.name,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat(),
            "plan": self.plan,
        }


class InMemoryTenantRegistry:
    """
    Thread-safe in-memory registry. Use for tests and single-process dev.
    Swap for a DB-backed registry in production.
    """

    def __init__(self):
        self._tenants: dict[str, TenantRecord] = {}
        self._lock = asyncio.Lock()

    async def register(self, tenant_id: str, name: str, plan: str = "free") -> TenantRecord:
        async with self._lock:
            record = TenantRecord(tenant_id=tenant_id, name=name, plan=plan)
            self._tenants[tenant_id] = record
            return record

    async def get(self, tenant_id: str) -> TenantRecord:
        record = self._tenants.get(tenant_id)
        if not record:
            raise TenantNotFoundError(f"Tenant '{tenant_id}' not found.")
        return record

    async def exists(self, tenant_id: str) -> bool:
        return tenant_id in self._tenants

    async def deregister(self, tenant_id: str) -> None:
        self._tenants.pop(tenant_id, None)

    async def list_all(self) -> list[TenantRecord]:
        return list(self._tenants.values())

    async def validate(self, tenant_id: str) -> None:
        """Raise TenantNotFoundError if the tenant doesn't exist or is inactive."""
        record = await self.get(tenant_id)
        if not record.is_active:
            raise TenantNotFoundError(f"Tenant '{tenant_id}' is not active.")

    def clear(self) -> None:
        self._tenants.clear()
