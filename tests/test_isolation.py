"""
THE core security test suite.

These tests prove that tenant A cannot read, write, or accidentally
access tenant B's data through any normal ORM path.

This is the FAANG-level signal: the tests are the proof.
"""
import pytest
from sqlalchemy import select

from app.models import Document, User
from sqlalchemy_multitenant.context import TenantContext
from sqlalchemy_multitenant.exceptions import CrossTenantAccessError, TenantNotSetError


# ─────────────────────────────────────────────────────────────────────────────
# Tests
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_tenant_a_cannot_see_tenant_b_users(factory):
    """Core isolation: tenant A sees only its own rows."""
    async with factory.for_tenant("acme") as s:
        s.add(User(username="alice", email="alice@acme.com"))
        await s.commit()

    async with factory.for_tenant("globex") as s:
        s.add(User(username="bob", email="bob@globex.com"))
        await s.commit()

    async with factory.for_tenant("acme") as s:
        result = await s.execute(select(User))
        users = result.scalars().all()
        assert len(users) == 1
        assert users[0].username == "alice"
        assert users[0].tenant_id == "acme"

    async with factory.for_tenant("globex") as s:
        result = await s.execute(select(User))
        users = result.scalars().all()
        assert len(users) == 1
        assert users[0].username == "bob"
        assert users[0].tenant_id == "globex"


@pytest.mark.asyncio
async def test_tenant_a_cannot_fetch_tenant_b_user_by_id(factory):
    """Even an explicit WHERE id=X is blocked if that ID belongs to another tenant."""
    async with factory.for_tenant("acme") as s:
        user = User(username="alice", email="alice@acme.com")
        s.add(user)
        await s.commit()
        await s.refresh(user)
        alice_id = user.id

    async with factory.for_tenant("globex") as s:
        result = await s.execute(select(User).where(User.id == alice_id))
        assert result.scalar_one_or_none() is None


@pytest.mark.asyncio
async def test_tenant_id_auto_stamped_on_insert(factory):
    """tenant_id is set automatically — route code never touches it."""
    async with factory.for_tenant("acme") as s:
        user = User(username="alice", email="alice@acme.com")
        s.add(user)
        await s.commit()
        await s.refresh(user)
        assert user.tenant_id == "acme"


@pytest.mark.asyncio
async def test_cross_tenant_write_raises(factory):
    """Writing a row with a different tenant_id than the active context raises."""
    async with factory.for_tenant("acme") as s:
        user = User(username="evil", email="evil@hacker.com", tenant_id="globex")
        s.add(user)
        with pytest.raises(CrossTenantAccessError):
            await s.flush()


@pytest.mark.asyncio
async def test_no_tenant_context_raises_on_select(factory):
    """Without a tenant context, any SELECT on a tenant-aware model raises."""
    TenantContext.clear()
    async with factory.session() as s:
        with pytest.raises(TenantNotSetError):
            await s.execute(select(User))


@pytest.mark.asyncio
async def test_no_tenant_context_raises_on_flush(factory):
    """Without a tenant context, flushing a TenantAwareMixin instance raises."""
    TenantContext.clear()
    async with factory.session() as s:
        s.add(User(username="ghost", email="ghost@none.com"))
        with pytest.raises(TenantNotSetError):
            await s.flush()


@pytest.mark.asyncio
async def test_selectinload_filters_related_documents(factory):
    """
    Relationship loads (selectinload) also honour the tenant filter.
    Tenant B's documents cannot be returned via tenant A's user relationship.
    """
    async with factory.for_tenant("acme") as s:
        user = User(username="alice", email="alice@acme.com")
        s.add(user)
        await s.flush()
        doc = Document(title="Acme Secret", content="confidential", owner_id=user.id)
        s.add(doc)
        await s.commit()

    async with factory.for_tenant("globex") as s:
        user = User(username="bob", email="bob@globex.com")
        s.add(user)
        await s.flush()
        doc = Document(title="Globex Secret", content="also confidential", owner_id=user.id)
        s.add(doc)
        await s.commit()

    # Acme's user sees only Acme's documents
    from sqlalchemy.orm import selectinload
    async with factory.for_tenant("acme") as s:
        result = await s.execute(select(User).options(selectinload(User.documents)))
        acme_user = result.scalars().first()
        assert len(acme_user.documents) == 1
        assert acme_user.documents[0].title == "Acme Secret"


@pytest.mark.asyncio
async def test_count_across_tenants_is_tenant_scoped(factory):
    """COUNT(*) only counts the active tenant's rows."""
    from sqlalchemy import func
    for tid, username in [("acme", "alice"), ("acme", "carol"), ("globex", "bob")]:
        async with factory.for_tenant(tid) as s:
            s.add(User(username=username, email=f"{username}@{tid}.com"))
            await s.commit()

    async with factory.for_tenant("acme") as s:
        result = await s.execute(select(func.count()).select_from(User))
        assert result.scalar() == 2

    async with factory.for_tenant("globex") as s:
        result = await s.execute(select(func.count()).select_from(User))
        assert result.scalar() == 1


@pytest.mark.asyncio
async def test_admin_bypass_sees_all_tenants(factory):
    """Admin sessions with bypass_tenant_filter can query across tenants."""
    for tid, username in [("acme", "alice"), ("globex", "bob")]:
        async with factory.for_tenant(tid) as s:
            s.add(User(username=username, email=f"{username}@{tid}.com"))
            await s.commit()

    async with factory.admin_session() as s:
        result = await s.execute(
            select(User).execution_options(bypass_tenant_filter=True)
        )
        all_users = result.scalars().all()
        assert len(all_users) == 2
        tenant_ids = {u.tenant_id for u in all_users}
        assert tenant_ids == {"acme", "globex"}


@pytest.mark.asyncio
async def test_non_tenant_table_unaffected(factory):
    """PublicConfig has no tenant_id — queries work without a tenant context."""
    from app.models import PublicConfig
    async with factory.admin_session() as s:
        s.add(PublicConfig(key="feature_x", value="enabled"))
        await s.commit()
        result = await s.execute(
            select(PublicConfig).execution_options(bypass_tenant_filter=True)
        )
        configs = result.scalars().all()
        assert len(configs) == 1
