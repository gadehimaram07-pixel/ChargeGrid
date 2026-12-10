from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List, Dict
from pydantic import BaseModel
from datetime import datetime

from app.db.session import get_db
from app.models import Session, SessionStatus, Charger, ChargerStatus, Vehicle, PriorityTier, Tenant
from app.api.auth import get_current_tenant_id
from app.core.config import get_settings

router = APIRouter()
settings = get_settings()


class AllocationResult(BaseModel):
    charger_id: int
    vehicle_id: int
    requested_kw: int
    allocated_kw: int
    priority_tier: str
    reason: str


class AllocatorResponse(BaseModel):
    site_power_cap_kw: int
    total_requested_kw: int
    total_allocated_kw: int
    allocations: List[AllocationResult]
    timestamp: datetime


# Priority weights for greedy allocator
PRIORITY_WEIGHTS = {
    PriorityTier.HIGH: 3,
    PriorityTier.MEDIUM: 2,
    PriorityTier.LOW: 1,
}


@router.post("/run", response_model=AllocatorResponse)
async def run_allocator(db: AsyncSession = Depends(get_db), tenant_id: int = Depends(get_current_tenant_id)):
    """Run the greedy priority-based power allocator for the current tenant."""
    # Get tenant's site power cap
    result = await db.execute(select(Tenant).where(Tenant.tenant_id == tenant_id))
    tenant = result.scalar_one_or_none()
    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found")

    site_cap = tenant.site_power_cap_kw

    # Get all active sessions for this tenant
    result = await db.execute(
        select(Session, Charger, Vehicle)
        .join(Charger, Session.charger_id == Charger.charger_id)
        .join(Vehicle, Session.vehicle_id == Vehicle.vehicle_id)
        .where(Session.tenant_id == tenant_id, Session.status == SessionStatus.ACTIVE)
    )
    active_sessions = result.all()

    if not active_sessions:
        return AllocatorResponse(
            site_power_cap_kw=site_cap,
            total_requested_kw=0,
            total_allocated_kw=0,
            allocations=[],
            timestamp=datetime.utcnow(),
        )

    # Build allocation requests with priority
    # NOTE: The allocator intentionally uses a static default request size
    # (min(charger.max_power_kw, 11)) rather than consuming the simulator's
    # live `requested_power_kw` telemetry. This keeps the allocation logic
    # simple and deterministic for the hackathon demo. The simulator's
    # `requested_power_kw` drift is broadcast via WebSocket for display only.
    requests = []
    for session, charger, vehicle in active_sessions:
        requested = min(charger.max_power_kw, 11)  # Default request
        requests.append({
            "session": session,
            "charger": charger,
            "vehicle": vehicle,
            "requested_kw": requested,
            "priority_weight": PRIORITY_WEIGHTS.get(vehicle.priority_tier, 1),
            "priority_tier": vehicle.priority_tier.value,
        })

    # Sort by priority (highest first), then by start_time (earliest first)
    requests.sort(key=lambda x: (-x["priority_weight"], x["session"].start_time))

    # Greedy allocation
    remaining_capacity = site_cap
    allocations = []

    for req in requests:
        if remaining_capacity <= 0:
            allocated = 0
            reason = "site_limit_exhausted"
        else:
            allocated = min(req["requested_kw"], remaining_capacity)
            remaining_capacity -= allocated
            if allocated < req["requested_kw"]:
                reason = "site_limit_reached"
            else:
                reason = "fully_allocated"

        # Update session
        req["session"].allocated_power_kw = allocated
        req["session"].peak_allocated_power_kw = max(
            req["session"].peak_allocated_power_kw, allocated
        )

        allocations.append(AllocationResult(
            charger_id=req["charger"].charger_id,
            vehicle_id=req["vehicle"].vehicle_id,
            requested_kw=req["requested_kw"],
            allocated_kw=allocated,
            priority_tier=req["priority_tier"],
            reason=reason,
        ))

    await db.commit()

    total_requested = sum(a.requested_kw for a in allocations)
    total_allocated = sum(a.allocated_kw for a in allocations)

    return AllocatorResponse(
        site_power_cap_kw=site_cap,
        total_requested_kw=total_requested,
        total_allocated_kw=total_allocated,
        allocations=allocations,
        timestamp=datetime.utcnow(),
    )


@router.get("/status", response_model=AllocatorResponse)
async def get_allocator_status(db: AsyncSession = Depends(get_db), tenant_id: int = Depends(get_current_tenant_id)):
    """Get current allocation status without running allocator."""
    result = await db.execute(select(Tenant).where(Tenant.tenant_id == tenant_id))
    tenant = result.scalar_one_or_none()
    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found")

    result = await db.execute(
        select(Session, Charger, Vehicle)
        .join(Charger, Session.charger_id == Charger.charger_id)
        .join(Vehicle, Session.vehicle_id == Vehicle.vehicle_id)
        .where(Session.tenant_id == tenant_id, Session.status == SessionStatus.ACTIVE)
    )
    active_sessions = result.all()

    allocations = []
    for session, charger, vehicle in active_sessions:
        allocations.append(AllocationResult(
            charger_id=charger.charger_id,
            vehicle_id=vehicle.vehicle_id,
            requested_kw=min(charger.max_power_kw, 11),
            allocated_kw=session.allocated_power_kw,
            priority_tier=vehicle.priority_tier.value,
            reason="current_allocation",
        ))

    total_requested = sum(a.requested_kw for a in allocations)
    total_allocated = sum(a.allocated_kw for a in allocations)

    return AllocatorResponse(
        site_power_cap_kw=tenant.site_power_cap_kw,
        total_requested_kw=total_requested,
        total_allocated_kw=total_allocated,
        allocations=allocations,
        timestamp=datetime.utcnow(),
    )