from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_tenant_session
from app.models import User, Document
from app.schemas import UserCreate, UserOut, DocumentOut

router = APIRouter(prefix="/users", tags=["Users"])


@router.post("", response_model=UserOut, status_code=201)
async def create_user(
    payload: UserCreate,
    session: AsyncSession = Depends(get_tenant_session),
):
    """
    Create a user. tenant_id is auto-stamped from the active TenantContext —
    no route code touches tenant_id directly.
    """
    user = User(**payload.model_dump())
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


@router.get("", response_model=List[UserOut])
async def list_users(session: AsyncSession = Depends(get_tenant_session)):
    """Only returns users for the active tenant — WHERE tenant_id injected automatically."""
    result = await session.execute(select(User))
    return result.scalars().all()


@router.get("/{user_id}", response_model=UserOut)
async def get_user(user_id: int, session: AsyncSession = Depends(get_tenant_session)):
    result = await session.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    return user


@router.get("/{user_id}/documents", response_model=List[DocumentOut])
async def user_documents(user_id: int, session: AsyncSession = Depends(get_tenant_session)):
    """
    Documents via relationship eager load — filter is applied through selectinload too,
    so tenant B cannot retrieve tenant A's documents even via a user join.
    """
    result = await session.execute(
        select(User).where(User.id == user_id).options(selectinload(User.documents))
    )
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    return user.documents


@router.delete("/{user_id}", status_code=204)
async def delete_user(user_id: int, session: AsyncSession = Depends(get_tenant_session)):
    result = await session.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    await session.delete(user)
    await session.commit()
