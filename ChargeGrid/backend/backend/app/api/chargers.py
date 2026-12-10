from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List

from app.db.session import get_db
from app.models import Charger, ChargerStatus, Session, SessionStatus, Tenant, Vehicle
from app.schemas import ChargerCreate, ChargerUpdate, ChargerResponse
from app.api.auth import get_current_tenant_id

router = APIRouter()


@router.post("", response_model=ChargerResponse, status_code=status.HTTP_201_CREATED)
async def create_charger(
    charger_in: ChargerCreate,
    db: AsyncSession = Depends(get_db),
    tenant_id: int = Depends(get_current_tenant_id),
):
    if charger_in.tenant_id != tenant_id:
        raise HTTPException(
            status_code=403,
            detail="Cannot create charger for another tenant"
        )

    tenant_result = await db.execute(
        select(Tenant).where(
            Tenant.tenant_id == tenant_id,
            Tenant.site_id == charger_in.site_id,
        )
    )
    if not tenant_result.scalar_one_or_none():
        raise HTTPException(
            status_code=400,
            detail="site_id does not belong to the authenticated tenant"
        )

    charger = Charger(**charger_in.model_dump())
    db.add(charger)
    await db.commit()
    await db.refresh(charger)
    return charger


@router.get("", response_model=List[ChargerResponse])
async def list_chargers(
    db: AsyncSession = Depends(get_db),
    tenant_id: int = Depends(get_current_tenant_id),
):
    result = await db.execute(
        select(Charger).where(Charger.tenant_id == tenant_id)
    )
    return result.scalars().all()


@router.get("/{charger_id}", response_model=ChargerResponse)
async def get_charger(
    charger_id: int,
    db: AsyncSession = Depends(get_db),
    tenant_id: int = Depends(get_current_tenant_id),
):
    result = await db.execute(
        select(Charger).where(
            Charger.charger_id == charger_id,
            Charger.tenant_id == tenant_id,
        )
    )
    charger = result.scalar_one_or_none()

    if not charger:
        raise HTTPException(status_code=404, detail="Charger not found")

    return charger


@router.patch("/{charger_id}", response_model=ChargerResponse)
async def update_charger(
    charger_id: int,
    charger_in: ChargerUpdate,
    db: AsyncSession = Depends(get_db),
    tenant_id: int = Depends(get_current_tenant_id),
):
    result = await db.execute(
        select(Charger).where(
            Charger.charger_id == charger_id,
            Charger.tenant_id == tenant_id,
        )
    )
    charger = result.scalar_one_or_none()

    if not charger:
        raise HTTPException(status_code=404, detail="Charger not found")

    for field, value in charger_in.model_dump(exclude_unset=True).items():
        setattr(charger, field, value)

    await db.commit()
    await db.refresh(charger)
    return charger


@router.post("/{charger_id}/start-session", response_model=ChargerResponse)
async def start_charging_session(
    charger_id: int,
    vehicle_id: int,
    db: AsyncSession = Depends(get_db),
    tenant_id: int = Depends(get_current_tenant_id),
):
    """Start a charging session for a vehicle on this charger."""

    result = await db.execute(
        select(Charger).where(
            Charger.charger_id == charger_id,
            Charger.tenant_id == tenant_id,
        )
    )
    charger = result.scalar_one_or_none()

    if not charger:
        raise HTTPException(status_code=404, detail="Charger not found")

    if charger.status != ChargerStatus.AVAILABLE:
        raise HTTPException(status_code=400, detail="Charger not available")

    result = await db.execute(
        select(Vehicle).where(
            Vehicle.vehicle_id == vehicle_id,
            Vehicle.tenant_id == tenant_id,
        )
    )
    vehicle = result.scalar_one_or_none()

    if not vehicle:
        raise HTTPException(status_code=404, detail="Vehicle not found")

    charger.status = ChargerStatus.CHARGING

    session = Session(
        charger_id=charger_id,
        vehicle_id=vehicle_id,
        tenant_id=tenant_id,
        start_time=datetime.utcnow(),
        status=SessionStatus.ACTIVE,
    )

    db.add(session)
    await db.commit()
    await db.refresh(charger)

    return charger


@router.post("/{charger_id}/stop-session", response_model=ChargerResponse)
async def stop_charging_session(
    charger_id: int,
    db: AsyncSession = Depends(get_db),
    tenant_id: int = Depends(get_current_tenant_id),
):
    """Stop the active charging session on this charger."""

    result = await db.execute(
        select(Charger).where(
            Charger.charger_id == charger_id,
            Charger.tenant_id == tenant_id,
        )
    )
    charger = result.scalar_one_or_none()

    if not charger:
        raise HTTPException(status_code=404, detail="Charger not found")

    result = await db.execute(
        select(Session)
        .where(
            Session.charger_id == charger_id,
            Session.tenant_id == tenant_id,
            Session.status == SessionStatus.ACTIVE,
        )
        .order_by(Session.start_time.desc())
    )

    session = result.scalar_one_or_none()

    if session:
        session.status = SessionStatus.COMPLETED
        session.end_time = datetime.utcnow()

    charger.status = ChargerStatus.AVAILABLE

    await db.commit()
    await db.refresh(charger)

    return charger  