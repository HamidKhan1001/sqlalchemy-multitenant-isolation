"""Tests for TenantMiddleware — header, JWT, and 403/401 responses."""
import pytest
from jose import jwt


@pytest.mark.asyncio
async def test_missing_tenant_returns_401(client):
    resp = await client.get("/users")
    assert resp.status_code == 401
    assert resp.json()["error"] == "tenant_required"


@pytest.mark.asyncio
async def test_unknown_tenant_returns_403(client):
    resp = await client.get("/users", headers={"X-Tenant-ID": "ghost"})
    assert resp.status_code == 403
    assert resp.json()["error"] == "tenant_not_found"


@pytest.mark.asyncio
async def test_known_tenant_passes(client, registered_tenants):
    resp = await client.get("/users", headers={"X-Tenant-ID": "acme"})
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_tenant_id_echoed_in_response_header(client, registered_tenants):
    resp = await client.get("/users", headers={"X-Tenant-ID": "acme"})
    assert resp.headers.get("x-tenant-id") == "acme"


@pytest.mark.asyncio
async def test_jwt_bearer_resolves_tenant(client, registered_tenants):
    token = jwt.encode({"tenant_id": "acme"}, "demo-secret", algorithm="HS256")
    resp = await client.get("/users", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_health_no_tenant_required(client):
    resp = await client.get("/health")
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_tenants_endpoint_no_tenant_required(client):
    resp = await client.post("/tenants", json={"tenant_id": "test", "name": "Test"})
    assert resp.status_code == 201


@pytest.mark.asyncio
async def test_create_user_stamps_tenant_id(client, registered_tenants):
    resp = await client.post(
        "/users",
        json={"username": "alice", "email": "alice@acme.com"},
        headers={"X-Tenant-ID": "acme"},
    )
    assert resp.status_code == 201
    assert resp.json()["tenant_id"] == "acme"


@pytest.mark.asyncio
async def test_tenants_isolated_through_api(client, registered_tenants):
    """End-to-end proof via HTTP: acme and globex cannot see each other's users."""
    await client.post(
        "/users",
        json={"username": "alice", "email": "alice@acme.com"},
        headers={"X-Tenant-ID": "acme"},
    )
    await client.post(
        "/users",
        json={"username": "bob", "email": "bob@globex.com"},
        headers={"X-Tenant-ID": "globex"},
    )

    acme_users = (await client.get("/users", headers={"X-Tenant-ID": "acme"})).json()
    globex_users = (await client.get("/users", headers={"X-Tenant-ID": "globex"})).json()

    assert len(acme_users) == 1 and acme_users[0]["username"] == "alice"
    assert len(globex_users) == 1 and globex_users[0]["username"] == "bob"
