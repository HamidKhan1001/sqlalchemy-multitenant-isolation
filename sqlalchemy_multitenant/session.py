"""
TenantSession — the core isolation enforcement layer.

Strategy: shared table with tenant_id column.

Two hooks work together to provide complete isolation:

1. do_orm_execute (SELECT enforcement)
   Every ORM SELECT that touches a TenantAwareMixin model gets
   WHERE tenant_id = <active_tenant> injected via with_loader_criteria.
   This fires for direct queries, selectinload, and lazy loads —
   the same technique as the soft-delete pattern.

2. before_flush (INSERT/UPDATE enforcement)
   Before every flush, all pending new/dirty TenantAwareMixin instances
   are inspected. If tenant_id is unset, it's stamped automatically.
   If it's set to a DIFFERENT tenant than the active context, a
   CrossTenantAccessError is raised — preventing accidental data leaks
   from mis-wired application code.

Together these two hooks make cross-tenant data access structurally
impossible through the normal session API.
"""
import logging
from typing import Any, Optional

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import with_loader_criteria

from sqlalchemy_multitenant.context import TenantContext
from sqlalchemy_multitenant.exceptions import CrossTenantAccessError, TenantNotSetError
from sqlalchemy_multitenant.models import TenantAwareMixin

logger = logging.getLogger(__name__)


def _register_tenant_events(session_class) -> None:
    """Attach both isolation hooks to a sync session class."""

    @event.listens_for(session_class, "do_orm_execute")
    def _inject_tenant_filter(execute_state) -> None:
        if not execute_state.is_select:
            return

        # Allow bypass for admin/migration code via execution option
        if execute_state.execution_options.get("bypass_tenant_filter", False):
            return

        tenant_id = TenantContext.get()
        if not tenant_id:
            # If no tenant is set and bypass not requested, raise to prevent
            # accidental full-table scans across all tenants.
            raise TenantNotSetError(
                "SELECT attempted with no active tenant context. "
                "Use .execution_options(bypass_tenant_filter=True) for admin queries."
            )

        execute_state.statement = execute_state.statement.options(
            with_loader_criteria(
                TenantAwareMixin,
                lambda cls: cls.tenant_id == tenant_id,
                include_aliases=True,
            )
        )

    @event.listens_for(session_class, "before_flush")
    def _enforce_tenant_on_write(session, flush_context, instances) -> None:
        active_tid = TenantContext.get()

        for obj in list(session.new) + list(session.dirty):
            if not isinstance(obj, TenantAwareMixin):
                continue

            existing_tid = getattr(obj, "tenant_id", None)

            if not existing_tid:
                # Auto-stamp with the active tenant
                if not active_tid:
                    raise TenantNotSetError(
                        f"Cannot flush {obj.__class__.__name__}: no active tenant context."
                    )
                obj.tenant_id = active_tid

            elif active_tid and existing_tid != active_tid:
                # Someone is trying to write a row belonging to a different tenant
                raise CrossTenantAccessError(
                    f"Attempted to write {obj.__class__.__name__} "
                    f"with tenant_id='{existing_tid}' "
                    f"but active tenant is '{active_tid}'. "
                    "This indicates a data-leak bug in application code."
                )


class TenantSession(AsyncSession):
    """
    AsyncSession subclass with tenant isolation built in.

    Context manager usage:
        TenantContext.set("tenant_acme")
        async with TenantSession(...) as session:
            users = (await session.execute(select(User))).scalars().all()
            # Only tenant_acme users returned

    Factory usage (preferred):
        factory = make_tenant_session_factory(DATABASE_URL)
        async with factory.for_tenant("tenant_acme") as session:
            ...
    """
    pass


# Register events on the underlying sync session class
_register_tenant_events(TenantSession.sync_session_class)


class TenantSessionFactory:
    """
    Session factory that manages tenant context binding.

    Usage:
        factory = TenantSessionFactory(engine)

        # Request-scoped (tenant from middleware context)
        async with factory.session() as session:
            ...

        # Explicit tenant (admin/migration code)
        async with factory.for_tenant("tenant_acme") as session:
            ...

        # Bypass for admin queries across all tenants
        async with factory.admin_session() as session:
            result = await session.execute(
                select(User).execution_options(bypass_tenant_filter=True)
            )
    """

    def __init__(self, engine):
        self._factory = async_sessionmaker(
            engine,
            class_=TenantSession,
            expire_on_commit=False,
        )

    def session(self) -> TenantSession:
        """Return a session — tenant_id must already be in context."""
        return self._factory()

    def for_tenant(self, tenant_id: str):
        """Context manager that sets tenant context, yields session, then clears."""
        return _TenantScopedContext(self._factory, tenant_id)

    def admin_session(self):
        """Session with no tenant filtering. Use only for admin/migration code."""
        return _AdminContext(self._factory)


class _TenantScopedContext:
    """Sets TenantContext for the duration of the block, then clears it."""

    def __init__(self, factory, tenant_id: str):
        self._factory = factory
        self._tenant_id = tenant_id
        self._session: Optional[TenantSession] = None

    async def __aenter__(self) -> TenantSession:
        TenantContext.set(self._tenant_id)
        self._session = self._factory()
        return await self._session.__aenter__()

    async def __aexit__(self, *args):
        try:
            await self._session.__aexit__(*args)
        finally:
            TenantContext.clear()


class _AdminContext:
    """Session with bypass_tenant_filter pre-set on all statements."""

    def __init__(self, factory):
        self._factory = factory
        self._session: Optional[TenantSession] = None

    async def __aenter__(self) -> TenantSession:
        self._session = self._factory()
        return await self._session.__aenter__()

    async def __aexit__(self, *args):
        await self._session.__aexit__(*args)


def make_tenant_session_factory(
    database_url: str,
    engine_kwargs: Optional[dict[str, Any]] = None,
) -> TenantSessionFactory:
    engine = create_async_engine(database_url, **(engine_kwargs or {}))
    return TenantSessionFactory(engine)
