# SQLAlchemy Multi-Tenant Isolation

Production-grade **shared-table multi-tenancy** for SQLAlchemy 2.0 async. Every `SELECT`, `INSERT`, `UPDATE`, and `DELETE` is automatically scoped to the active tenant — zero boilerplate in route code.

## How it works

```
Request → TenantMiddleware → TenantContext (ContextVar) → SQLAlchemy events → isolated queries
```

Three enforcement layers, each independently blocking cross-tenant access:

| Layer | Mechanism | What it blocks |
|-------|-----------|----------------|
| **Read isolation** | `do_orm_execute` + `with_loader_criteria` | All SELECTs, including `selectinload` relationships |
| **Write isolation** | `before_flush` hook | INSERTs with wrong `tenant_id`, cross-tenant updates |
| **Auto-stamp** | `before_flush` hook | Sets `tenant_id` automatically — routes never touch it |

## Project structure

```
sqlalchemy_multitenant/
├── context.py       # TenantContext — ContextVar wrapper
├── session.py       # Core: do_orm_execute + before_flush hooks, TenantSessionFactory
├── middleware.py    # TenantMiddleware — header / JWT / subdomain resolution
├── registry.py      # InMemoryTenantRegistry — pluggable tenant store
├── models.py        # TenantAwareMixin — one line to opt a model into isolation
├── schema.py        # Schema-per-tenant alternative (PostgreSQL search_path)
└── exceptions.py    # TenantNotSetError, CrossTenantAccessError

app/
├── main.py          # FastAPI app wiring
├── models.py        # User, Document (tenant-aware), PublicConfig (public)
├── database.py      # Async engine + session factory
└── routers/
    ├── users.py     # Fully isolated CRUD — no tenant_id in any route
    └── tenants.py   # Tenant provisioning (bypasses middleware)
```

## Tenant resolution (middleware)

`TenantMiddleware` resolves the active tenant from three sources in order:

1. **`X-Tenant-ID` header** — `X-Tenant-ID: acme`
2. **JWT Bearer token** — `Authorization: Bearer <token>` with `tenant_id` claim
3. **Subdomain** — `acme.api.example.com`

Unknown tenant IDs return `403 tenant_not_found`. Missing tenant on protected routes returns `401 tenant_required`.

## Quick start

```bash
# In-memory SQLite (no DB needed)
pip install -r requirements.txt
uvicorn app.main:app --reload

# Register a tenant
curl -X POST http://localhost:8000/tenants \
  -H 'Content-Type: application/json' \
  -d '{"tenant_id": "acme", "name": "Acme Corp"}'

# Create a user (tenant_id auto-stamped, never in request body)
curl -X POST http://localhost:8000/users \
  -H 'X-Tenant-ID: acme' \
  -H 'Content-Type: application/json' \
  -d '{"username": "alice", "email": "alice@acme.com"}'

# List users — only acme's users returned
curl http://localhost:8000/users -H 'X-Tenant-ID: acme'
```

## Using the library directly

```python
from sqlalchemy_multitenant.session import TenantSessionFactory
from sqlalchemy_multitenant.models import TenantAwareMixin

# Make any model tenant-aware
class Order(TenantAwareMixin, Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    total: Mapped[float]

# Session factory wires up isolation automatically
factory = TenantSessionFactory(engine)

# Scoped session — all queries filtered to "acme"
async with factory.for_tenant("acme") as session:
    orders = await session.execute(select(Order))  # WHERE tenant_id = 'acme' injected

# Admin bypass — cross-tenant reporting
async with factory.admin_session() as session:
    all_orders = await session.execute(
        select(Order).execution_options(bypass_tenant_filter=True)
    )
```

## Running tests

```bash
pytest tests/ -v
```

27 tests covering:
- Read isolation between tenants
- Cross-tenant fetch by ID returns nothing
- `tenant_id` auto-stamp on insert
- Cross-tenant write raises `CrossTenantAccessError`
- Missing context raises `TenantNotSetError`
- `selectinload` relationships are also filtered
- `COUNT(*)` is tenant-scoped
- Admin bypass sees all tenants
- Non-tenant models unaffected
- `ContextVar` isolation between concurrent async tasks
- Middleware: header, JWT, 401, 403 responses

## Docker

```bash
docker compose up
```

## Security guarantees

- **No `tenant_id` in route code** — stamped and enforced by ORM hooks
- **Relationship loads isolated** — `selectinload`, `lazyload`, `joinedload` all filtered
- **Admin bypass is explicit** — requires `.execution_options(bypass_tenant_filter=True)` per query
- **Context is async-safe** — `ContextVar` is isolated per asyncio task, not per thread
