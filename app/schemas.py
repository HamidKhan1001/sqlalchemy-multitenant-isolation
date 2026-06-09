from datetime import datetime
from typing import Optional
from pydantic import BaseModel


class TenantCreate(BaseModel):
    tenant_id: str
    name: str
    plan: str = "free"


class TenantOut(BaseModel):
    tenant_id: str
    name: str
    is_active: bool
    plan: str
    created_at: str


class UserCreate(BaseModel):
    username: str
    email: str
    role: str = "member"


class UserOut(BaseModel):
    id: int
    username: str
    email: str
    role: str
    tenant_id: str
    created_at: datetime
    model_config = {"from_attributes": True}


class DocumentCreate(BaseModel):
    title: str
    content: Optional[str] = None
    owner_id: int


class DocumentOut(BaseModel):
    id: int
    title: str
    content: Optional[str]
    owner_id: int
    tenant_id: str
    created_at: datetime
    model_config = {"from_attributes": True}
