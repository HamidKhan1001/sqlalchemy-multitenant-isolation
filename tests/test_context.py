"""Unit tests for TenantContext — no DB needed."""
import asyncio
import pytest

from sqlalchemy_multitenant.context import TenantContext
from sqlalchemy_multitenant.exceptions import TenantNotSetError


def test_set_and_get():
    TenantContext.set("acme")
    assert TenantContext.get() == "acme"
    TenantContext.clear()


def test_clear_resets_to_none():
    TenantContext.set("acme")
    TenantContext.clear()
    assert TenantContext.get() is None


def test_require_raises_when_not_set():
    TenantContext.clear()
    with pytest.raises(TenantNotSetError):
        TenantContext.require()


def test_require_returns_when_set():
    TenantContext.set("acme")
    assert TenantContext.require() == "acme"
    TenantContext.clear()


def test_normalises_to_lowercase():
    TenantContext.set("ACME")
    assert TenantContext.get() == "acme"
    TenantContext.clear()


def test_empty_string_raises():
    with pytest.raises(ValueError):
        TenantContext.set("")


def test_is_set():
    TenantContext.clear()
    assert TenantContext.is_set() is False
    TenantContext.set("acme")
    assert TenantContext.is_set() is True
    TenantContext.clear()


@pytest.mark.asyncio
async def test_context_isolated_between_tasks():
    """
    Prove that contextvars are isolated per asyncio task —
    setting tenant_id in one task does not affect another.
    """
    results = {}

    async def task_a():
        TenantContext.set("tenant_a")
        await asyncio.sleep(0)
        results["a"] = TenantContext.get()

    async def task_b():
        TenantContext.set("tenant_b")
        await asyncio.sleep(0)
        results["b"] = TenantContext.get()

    await asyncio.gather(
        asyncio.ensure_future(task_a()),
        asyncio.ensure_future(task_b()),
    )

    assert results["a"] == "tenant_a"
    assert results["b"] == "tenant_b"
