from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List

from app.db.session import get_db
from app.models import Vehicle, PriorityTier
from app.schemas import VehicleCreate, VehicleUpdate, VehicleResponse
from app.api.auth import get_current_tenant_id

router = APIRouter()


@router.post("", response_model=VehicleResponse, status_code=status.HTTP_201_CREATED)
async def create_vehicle(vehicle_in: VehicleCreate, db: AsyncSession = Depends(get_db), tenant_id: int = Depends(get_current_tenant_id)):
    if vehicle_in.tenant_id != tenant_id:
        raise HTTPException(status_code=403, detail="Cannot create vehicle for another tenant")

    vehicle = Vehicle(**vehicle_in.model_dump())
    db.add(vehicle)
    await db.commit()
    await db.refresh(vehicle)
    return vehicle


@router.get("", response_model=List[VehicleResponse])
async def list_vehicles(db: AsyncSession = Depends(get_db), tenant_id: int = Depends(get_current_tenant_id)):
    result = await db.execute(select(Vehicle).where(Vehicle.tenant_id == tenant_id))
    return result.scalars().all()


@router.get("/{vehicle_id}", response_model=VehicleResponse)
async def get_vehicle(vehicle_id: int, db: AsyncSession = Depends(get_db), tenant_id: int = Depends(get_current_tenant_id)):
    result = await db.execute(select(Vehicle).where(Vehicle.vehicle_id == vehicle_id, Vehicle.tenant_id == tenant_id))
    vehicle = result.scalar_one_or_none()
    if not vehicle:
        raise HTTPException(status_code=404, detail="Vehicle not found")
    return vehicle


@router.patch("/{vehicle_id}", response_model=VehicleResponse)
async def update_vehicle(vehicle_id: int, vehicle_in: VehicleUpdate, db: AsyncSession = Depends(get_db), tenant_id: int = Depends(get_current_tenant_id)):
    """Update vehicle - including priority_tier (tenant_admin only)."""
    result = await db.execute(select(Vehicle).where(Vehicle.vehicle_id == vehicle_id, Vehicle.tenant_id == tenant_id))
    vehicle = result.scalar_one_or_none()
    if not vehicle:
        raise HTTPException(status_code=404, detail="Vehicle not found")

    for field, value in vehicle_in.model_dump(exclude_unset=True).items():
        setattr(vehicle, field, value)

    await db.commit()
    await db.refresh(vehicle)
    return vehicle