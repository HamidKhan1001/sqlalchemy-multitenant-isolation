import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.database import engine, tenant_registry
from app.models import Base
from app.routers import documents, tenants, users
from sqlalchemy_multitenant.middleware import TenantMiddleware

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()


app = FastAPI(
    title="SQLAlchemy Multi-Tenant Isolation",
    description=(
        "Shared-database, shared-table multi-tenancy with strict tenant_id isolation "
        "via do_orm_execute + with_loader_criteria. Two strategies: shared-table and "
        "schema-per-tenant (PostgreSQL)."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    TenantMiddleware,
    registry=tenant_registry,
    jwt_secret="demo-secret",
    header="X-Tenant-ID",
)

app.include_router(tenants.router)
app.include_router(users.router)
app.include_router(documents.router)


@app.get("/health", tags=["Health"])
async def health():
    return {"status": "ok"}
