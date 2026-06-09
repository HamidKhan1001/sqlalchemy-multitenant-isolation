from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession

from sqlalchemy_multitenant.session import TenantSession, TenantSessionFactory
from sqlalchemy_multitenant.registry import InMemoryTenantRegistry
from sqlalchemy_multitenant.context import TenantContext

DATABASE_URL = "sqlite+aiosqlite:///./saas.db"

engine = create_async_engine(DATABASE_URL, echo=False)
tenant_factory = TenantSessionFactory(engine)
tenant_registry = InMemoryTenantRegistry()


async def get_tenant_session() -> AsyncSession:
    """
    FastAPI dependency that yields a tenant-scoped session.
    TenantContext must already be set by TenantMiddleware.
    """
    async with tenant_factory.session() as session:
        yield session


async def get_admin_session() -> AsyncSession:
    """
    FastAPI dependency for admin routes — no tenant filtering.
    Queries must use .execution_options(bypass_tenant_filter=True).
    """
    async with tenant_factory.admin_session() as session:
        yield session
