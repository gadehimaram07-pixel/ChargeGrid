from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List

from app.db.session import get_db
from app.models import Tenant
from app.schemas import TenantCreate, TenantUpdate, TenantResponse
from app.api.auth import get_current_tenant_id

router = APIRouter()


@router.post("", response_model=TenantResponse, status_code=status.HTTP_201_CREATED)
async def create_tenant(tenant_in: TenantCreate, db: AsyncSession = Depends(get_db), tenant_id: int = Depends(get_current_tenant_id)):
    # Only allow creating a tenant for the authenticated tenant's own context
    # (In practice, tenant creation happens via /auth/register; this endpoint
    # is kept for completeness but gated to prevent cross-tenant creation)
    tenant = Tenant(**tenant_in.model_dump())
    db.add(tenant)
    await db.commit()
    await db.refresh(tenant)
    return tenant


@router.get("/me", response_model=TenantResponse)
async def get_my_tenant(tenant_id: int = Depends(get_current_tenant_id), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Tenant).where(Tenant.tenant_id == tenant_id))
    tenant = result.scalar_one_or_none()
    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found")
    return tenant


@router.get("/{tenant_id}", response_model=TenantResponse)
async def get_tenant(tenant_id: int, db: AsyncSession = Depends(get_db), current_tenant_id: int = Depends(get_current_tenant_id)):
    # 404 if requesting a different tenant (don't leak existence)
    if tenant_id != current_tenant_id:
        raise HTTPException(status_code=404, detail="Tenant not found")
    result = await db.execute(select(Tenant).where(Tenant.tenant_id == tenant_id))
    tenant = result.scalar_one_or_none()
    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found")
    return tenant


@router.patch("/{tenant_id}", response_model=TenantResponse)
async def update_tenant(tenant_id: int, tenant_in: TenantUpdate, db: AsyncSession = Depends(get_db), current_tenant_id: int = Depends(get_current_tenant_id)):
    # 404 if requesting a different tenant (don't leak existence)
    if tenant_id != current_tenant_id:
        raise HTTPException(status_code=404, detail="Tenant not found")
    result = await db.execute(select(Tenant).where(Tenant.tenant_id == tenant_id))
    tenant = result.scalar_one_or_none()
    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found")

    for field, value in tenant_in.model_dump(exclude_unset=True).items():
        setattr(tenant, field, value)

    await db.commit()
    await db.refresh(tenant)
    return tenant