import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

from app.main import app
from app.database import get_tenant_session, get_admin_session, tenant_registry
from app.models import Base
from sqlalchemy_multitenant.session import TenantSession, TenantSessionFactory
from sqlalchemy_multitenant.context import TenantContext

TEST_DB = "sqlite+aiosqlite:///:memory:"


@pytest_asyncio.fixture
async def engine():
    eng = create_async_engine(TEST_DB)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield eng
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await eng.dispose()


@pytest_asyncio.fixture
async def factory(engine):
    return TenantSessionFactory(engine)


@pytest.fixture(autouse=True)
def clear_tenant_context():
    TenantContext.clear()
    yield
    TenantContext.clear()


@pytest_asyncio.fixture(autouse=True)
async def setup_app_db():
    eng = create_async_engine(TEST_DB)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = TenantSessionFactory(eng)

    async def override_tenant():
        async with factory.session() as s:
            yield s

    async def override_admin():
        async with factory.admin_session() as s:
            yield s

    app.dependency_overrides[get_tenant_session] = override_tenant
    app.dependency_overrides[get_admin_session] = override_admin
    tenant_registry.clear()

    yield

    app.dependency_overrides.clear()
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await eng.dispose()


@pytest_asyncio.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


@pytest_asyncio.fixture
async def registered_tenants(client):
    for tid, name in [("acme", "Acme Corp"), ("globex", "Globex Inc")]:
        await client.post("/tenants", json={"tenant_id": tid, "name": name})
    return ["acme", "globex"]
