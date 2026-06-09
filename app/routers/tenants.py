"""
Tenant admin — provision/deprovision tenants.
These routes are excluded from TenantMiddleware (no tenant context needed).
"""
from typing import List

from fastapi import APIRouter, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import tenant_registry
from app.schemas import TenantCreate, TenantOut
from sqlalchemy_multitenant.exceptions import TenantNotFoundError

router = APIRouter(prefix="/tenants", tags=["Tenant Admin"])


@router.post("", response_model=TenantOut, status_code=201)
async def provision_tenant(payload: TenantCreate):
    record = await tenant_registry.register(
        tenant_id=payload.tenant_id,
        name=payload.name,
        plan=payload.plan,
    )
    return TenantOut(**record.to_dict())


@router.get("", response_model=List[TenantOut])
async def list_tenants():
    records = await tenant_registry.list_all()
    return [TenantOut(**r.to_dict()) for r in records]


@router.get("/{tenant_id}", response_model=TenantOut)
async def get_tenant(tenant_id: str):
    try:
        record = await tenant_registry.get(tenant_id)
    except TenantNotFoundError:
        raise HTTPException(status_code=404, detail=f"Tenant '{tenant_id}' not found.")
    return TenantOut(**record.to_dict())


@router.delete("/{tenant_id}", status_code=204)
async def deprovision_tenant(tenant_id: str):
    if not await tenant_registry.exists(tenant_id):
        raise HTTPException(status_code=404, detail=f"Tenant '{tenant_id}' not found.")
    await tenant_registry.deregister(tenant_id)
