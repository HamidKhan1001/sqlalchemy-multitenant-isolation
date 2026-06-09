"""
SchemaProvisioner — schema-per-tenant isolation strategy.

In this approach each tenant gets a dedicated PostgreSQL schema:
  public (shared)
  tenant_acme.users, tenant_acme.documents, ...
  tenant_globex.users, tenant_globex.documents, ...

Isolation is enforced at the DB level by setting the connection's
search_path before each transaction. PostgreSQL will only resolve
unqualified table names against the active schema, making cross-tenant
access structurally impossible even if application code has a bug.

Setup:
  1. Provision a schema when a new tenant signs up.
  2. Run migrations (Alembic) against that schema.
  3. Use a connection event to SET search_path on checkout.

This file provides:
  - SchemaProvisioner.provision(tenant_id)   — CREATE SCHEMA + tables
  - SchemaProvisioner.deprovision(tenant_id) — DROP SCHEMA CASCADE
  - set_search_path_on_checkout()            — SQLAlchemy event hook factory
  - tenant_schema_name(tenant_id)            — naming convention
"""
import re
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncEngine

from sqlalchemy_multitenant.context import TenantContext

_SAFE_TENANT_RE = re.compile(r"^[a-z0-9_]{1,50}$")


def tenant_schema_name(tenant_id: str) -> str:
    """
    Return the PostgreSQL schema name for a tenant.
    Normalises to lowercase and validates characters to prevent SQL injection.
    """
    safe = tenant_id.lower().replace("-", "_")
    if not _SAFE_TENANT_RE.match(safe):
        raise ValueError(
            f"Invalid tenant_id '{tenant_id}'. "
            "Only lowercase letters, digits, and underscores are allowed (max 50 chars)."
        )
    return f"tenant_{safe}"


def register_search_path_hook(engine: AsyncEngine) -> None:
    """
    Register a connection checkout event that sets PostgreSQL's search_path
    to the active tenant's schema for the lifetime of that connection checkout.

    This is the schema-per-tenant enforcement hook. Every SQL statement
    executed on a checked-out connection automatically resolves table names
    against the active tenant's schema — no application-level filtering needed.

    Must be called once at app startup after the engine is created.
    """

    @event.listens_for(engine.sync_engine, "checkout")
    def _set_search_path(dbapi_conn, connection_record, connection_proxy):
        tenant_id = TenantContext.get()
        if not tenant_id:
            return
        schema = tenant_schema_name(tenant_id)
        # Use a synchronous cursor — this runs inside the sync checkout event
        cursor = dbapi_conn.cursor()
        cursor.execute(f"SET search_path TO {schema}, public")
        cursor.close()
        dbapi_conn.commit()


class SchemaProvisioner:
    """
    Manages the lifecycle of per-tenant PostgreSQL schemas.

    Example:
        provisioner = SchemaProvisioner(engine, Base.metadata)
        await provisioner.provision("acme")
        # Creates schema tenant_acme + all Base tables inside it

        await provisioner.deprovision("acme")
        # Drops schema tenant_acme CASCADE (all data deleted)
    """

    def __init__(self, engine: AsyncEngine, metadata: Any):
        self._engine = engine
        self._metadata = metadata

    async def provision(self, tenant_id: str) -> str:
        """
        Create a schema for a new tenant and run table DDL inside it.
        Returns the created schema name.
        """
        schema = tenant_schema_name(tenant_id)
        async with self._engine.begin() as conn:
            await conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {schema}"))
            # Run metadata DDL scoped to the new schema
            await conn.execute(text(f"SET search_path TO {schema}"))
            await conn.run_sync(self._metadata.create_all)
            await conn.execute(text("SET search_path TO public"))
        return schema

    async def deprovision(self, tenant_id: str) -> None:
        """Drop a tenant's schema and all its data. IRREVERSIBLE."""
        schema = tenant_schema_name(tenant_id)
        async with self._engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))

    async def schema_exists(self, tenant_id: str) -> bool:
        schema = tenant_schema_name(tenant_id)
        async with self._engine.connect() as conn:
            result = await conn.execute(
                text(
                    "SELECT 1 FROM information_schema.schemata "
                    "WHERE schema_name = :name"
                ),
                {"name": schema},
            )
            return result.scalar() is not None

    @staticmethod
    def schema_name(tenant_id: str) -> str:
        return tenant_schema_name(tenant_id)
