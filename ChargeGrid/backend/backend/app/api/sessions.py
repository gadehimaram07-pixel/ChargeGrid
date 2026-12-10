from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List
from datetime import datetime

from app.db.session import get_db
from app.models import Session, SessionStatus, Charger, ChargerStatus, Vehicle
from app.schemas import SessionCreate, SessionUpdate, SessionResponse
from app.api.auth import get_current_tenant_id

router = APIRouter()


@router.post("", response_model=SessionResponse, status_code=status.HTTP_201_CREATED)
async def create_session(session_in: SessionCreate, db: AsyncSession = Depends(get_db), tenant_id: int = Depends(get_current_tenant_id)):
    if session_in.tenant_id != tenant_id:
        raise HTTPException(status_code=403, detail="Cannot create session for another tenant")

    charger_result = await db.execute(
        select(Charger).where(
            Charger.charger_id == session_in.charger_id,
            Charger.tenant_id == tenant_id,
        )
    )
    charger = charger_result.scalar_one_or_none()
    if not charger:
        raise HTTPException(status_code=404, detail="Charger not found")
    if charger.status != ChargerStatus.AVAILABLE:
        raise HTTPException(status_code=400, detail="Charger not available")

    vehicle_result = await db.execute(
        select(Vehicle).where(
            Vehicle.vehicle_id == session_in.vehicle_id,
            Vehicle.tenant_id == tenant_id,
        )
    )
    if not vehicle_result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Vehicle not found")

    charger.status = ChargerStatus.CHARGING

    session = Session(**session_in.model_dump())
    db.add(session)
    await db.commit()
    await db.refresh(session)
    return session


@router.get("", response_model=List[SessionResponse])
async def list_sessions(
    session_status: SessionStatus = None,
    charger_id: int = None,
    vehicle_id: int = None,
    db: AsyncSession = Depends(get_db),
    tenant_id: int = Depends(get_current_tenant_id)
):
    query = select(Session).where(Session.tenant_id == tenant_id)
    if session_status:
        query = query.where(Session.status == session_status)
    if charger_id:
        query = query.where(Session.charger_id == charger_id)
    if vehicle_id:
        query = query.where(Session.vehicle_id == vehicle_id)
    result = await db.execute(query.order_by(Session.start_time.desc()))
    return result.scalars().all()


@router.get("/active", response_model=List[SessionResponse])
async def list_active_sessions(db: AsyncSession = Depends(get_db), tenant_id: int = Depends(get_current_tenant_id)):
    result = await db.execute(
        select(Session).where(Session.tenant_id == tenant_id, Session.status == SessionStatus.ACTIVE)
    )
    return result.scalars().all()


@router.get("/{session_id}", response_model=SessionResponse)
async def get_session(session_id: int, db: AsyncSession = Depends(get_db), tenant_id: int = Depends(get_current_tenant_id)):
    result = await db.execute(select(Session).where(Session.session_id == session_id, Session.tenant_id == tenant_id))
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    return session


@router.patch("/{session_id}", response_model=SessionResponse)
async def update_session(session_id: int, session_in: SessionUpdate, db: AsyncSession = Depends(get_db), tenant_id: int = Depends(get_current_tenant_id)):
    result = await db.execute(select(Session).where(Session.session_id == session_id, Session.tenant_id == tenant_id))
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    for field, value in session_in.model_dump(exclude_unset=True).items():
        setattr(session, field, value)

    await db.commit()
    await db.refresh(session)
    return session


@router.post("/{session_id}/complete", response_model=SessionResponse)
async def complete_session(session_id: int, final_kwh: float, db: AsyncSession = Depends(get_db), tenant_id: int = Depends(get_current_tenant_id)):
    """Complete a session and generate invoice data."""
    result = await db.execute(select(Session).where(Session.session_id == session_id, Session.tenant_id == tenant_id))
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    session.status = SessionStatus.COMPLETED
    session.end_time = datetime.utcnow()
    session.kwh = final_kwh

    # Update charger status
    result = await db.execute(select(Charger).where(Charger.charger_id == session.charger_id))
    charger = result.scalar_one_or_none()
    if charger:
        charger.status = ChargerStatus.AVAILABLE

    await db.commit()
    await db.refresh(session)
    return session
