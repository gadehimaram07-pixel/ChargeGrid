from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from typing import List
from datetime import datetime

from app.db.session import get_db
from app.models import Invoice, Session, SessionStatus
from app.schemas import InvoiceCreate, InvoiceResponse
from app.api.auth import get_current_tenant_id

router = APIRouter()

# Rates for billing
ENERGY_RATE_PER_KWH = 0.30  # $/kWh
DEMAND_RATE_PER_KW = 15.00  # $/kW (monthly demand charge)


@router.post("", response_model=InvoiceResponse, status_code=status.HTTP_201_CREATED)
async def create_invoice(invoice_in: InvoiceCreate, db: AsyncSession = Depends(get_db), tenant_id: int = Depends(get_current_tenant_id)):
    if invoice_in.tenant_id != tenant_id:
        raise HTTPException(status_code=403, detail="Cannot create invoice for another tenant")

    invoice = Invoice(**invoice_in.model_dump())
    db.add(invoice)
    await db.commit()
    await db.refresh(invoice)
    return invoice


@router.get("", response_model=List[InvoiceResponse])
async def list_invoices(db: AsyncSession = Depends(get_db), tenant_id: int = Depends(get_current_tenant_id)):
    result = await db.execute(select(Invoice).where(Invoice.tenant_id == tenant_id).order_by(Invoice.created_at.desc()))
    return result.scalars().all()


@router.get("/{invoice_id}", response_model=InvoiceResponse)
async def get_invoice(invoice_id: int, db: AsyncSession = Depends(get_db), tenant_id: int = Depends(get_current_tenant_id)):
    result = await db.execute(select(Invoice).where(Invoice.invoice_id == invoice_id, Invoice.tenant_id == tenant_id))
    invoice = result.scalar_one_or_none()
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return invoice


@router.post("/generate/{period}", response_model=InvoiceResponse)
async def generate_invoice(period: str, db: AsyncSession = Depends(get_db), tenant_id: int = Depends(get_current_tenant_id)):
    """Generate invoice for a period (e.g., '2024-01') from completed sessions."""
    try:
        period_start = datetime.strptime(period, "%Y-%m")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="period must use YYYY-MM format") from exc

    if period_start.month == 12:
        period_end = period_start.replace(year=period_start.year + 1, month=1)
    else:
        period_end = period_start.replace(month=period_start.month + 1)

    # Calculate totals from completed sessions in period
    result = await db.execute(
        select(
            func.sum(Session.kwh).label("total_kwh"),
            func.max(Session.peak_allocated_power_kw).label("peak_kw")
        )
        .where(
            Session.tenant_id == tenant_id,
            Session.status == SessionStatus.COMPLETED,
            Session.end_time >= period_start,
            Session.end_time < period_end,
        )
    )
    row = result.one()
    total_kwh = float(row.total_kwh or 0)
    peak_kw = int(row.peak_kw or 0)

    # Calculate amount: energy + demand charge
    energy_cost = total_kwh * ENERGY_RATE_PER_KWH
    demand_cost = peak_kw * DEMAND_RATE_PER_KW
    amount = energy_cost + demand_cost

    invoice = Invoice(
        tenant_id=tenant_id,
        period=period,
        total_kwh=total_kwh,
        peak_kw=peak_kw,
        amount=amount,
    )
    db.add(invoice)
    await db.commit()
    await db.refresh(invoice)
    return invoice


@router.get("/{invoice_id}/breakdown")
async def get_invoice_breakdown(invoice_id: int, db: AsyncSession = Depends(get_db), tenant_id: int = Depends(get_current_tenant_id)):
    """Get detailed breakdown of invoice."""
    result = await db.execute(select(Invoice).where(Invoice.invoice_id == invoice_id, Invoice.tenant_id == tenant_id))
    invoice = result.scalar_one_or_none()
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")

    return {
        "invoice_id": invoice.invoice_id,
        "period": invoice.period,
        "energy": {
            "kwh": float(invoice.total_kwh),
            "rate_per_kwh": ENERGY_RATE_PER_KWH,
            "cost": float(invoice.total_kwh) * ENERGY_RATE_PER_KWH,
        },
        "demand": {
            "peak_kw": invoice.peak_kw,
            "rate_per_kw": DEMAND_RATE_PER_KW,
            "cost": invoice.peak_kw * DEMAND_RATE_PER_KW,
        },
        "total_amount": float(invoice.amount),
        "savings_vs_uncontrolled": float(invoice.peak_kw * 25),  # Estimated savings
    }
