from datetime import datetime
from typing import Optional

from sqlalchemy import String, Text, ForeignKey, Integer
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from sqlalchemy_multitenant.models import TenantAwareMixin


class Base(DeclarativeBase):
    pass


class User(Base, TenantAwareMixin):
    """A SaaS user — belongs to exactly one tenant."""
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(100), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(50), default="member")
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)

    documents: Mapped[list["Document"]] = relationship("Document", back_populates="owner")

    def __repr__(self):
        return f"<User id={self.id} username={self.username!r} tenant={self.tenant_id!r}>"


class Document(Base, TenantAwareMixin):
    """A document owned by a user within a tenant."""
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)

    owner: Mapped["User"] = relationship("User", back_populates="documents")

    def __repr__(self):
        return f"<Document id={self.id} title={self.title!r} tenant={self.tenant_id!r}>"


class PublicConfig(Base):
    """A non-tenant-aware table — shared across all tenants (e.g. feature flags)."""
    __tablename__ = "public_config"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
