import enum
from datetime import datetime
from sqlalchemy import (
    Column, Integer, String, DateTime, Enum, ForeignKey, Numeric, Boolean
)
from sqlalchemy.orm import relationship
from app.db.base import Base


class UserRole(str, enum.Enum):
    TENANT_MANAGER = "tenant_manager"
    DRIVER = "driver"


class User(Base):
    __tablename__ = "users"

    user_id = Column(Integer, primary_key=True, index=True)
    username = Column(String(100), nullable=False, unique=True, index=True)
    password_hash = Column(String(100), nullable=False)  # bcrypt hash fits in 100
    tenant_id = Column(Integer, ForeignKey("tenants.tenant_id"), nullable=False, index=True)
    role = Column(Enum(UserRole), default=UserRole.DRIVER, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    tenant = relationship("Tenant", back_populates="users")


class Tenant(Base):
    __tablename__ = "tenants"

    tenant_id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    site_id = Column(String(50), nullable=False, unique=True, index=True)
    billing_plan = Column(String(50), nullable=False, default="standard")
    site_power_cap_kw = Column(Integer, nullable=False, default=50)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    chargers = relationship("Charger", back_populates="tenant", foreign_keys="Charger.tenant_id")
    sessions = relationship("Session", back_populates="tenant")
    vehicles = relationship("Vehicle", back_populates="tenant")
    invoices = relationship("Invoice", back_populates="tenant")
    users = relationship("User", back_populates="tenant")


class ChargerStatus(str, enum.Enum):
    AVAILABLE = "available"
    CHARGING = "charging"
    UNAVAILABLE = "unavailable"
    FAULTED = "faulted"


class Charger(Base):
    __tablename__ = "chargers"

    charger_id = Column(Integer, primary_key=True, index=True)
    site_id = Column(String(50), ForeignKey("tenants.site_id"), nullable=False, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.tenant_id"), nullable=False, index=True)
    max_power_kw = Column(Integer, nullable=False, default=11)
    status = Column(Enum(ChargerStatus), default=ChargerStatus.AVAILABLE, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    tenant = relationship("Tenant", back_populates="chargers", foreign_keys=[tenant_id])
    sessions = relationship("Session", back_populates="charger")


class SessionStatus(str, enum.Enum):
    ACTIVE = "active"
    COMPLETED = "completed"
    INTERRUPTED = "interrupted"


class Session(Base):
    __tablename__ = "sessions"

    session_id = Column(Integer, primary_key=True, index=True)
    charger_id = Column(Integer, ForeignKey("chargers.charger_id"), nullable=False, index=True)
    vehicle_id = Column(Integer, ForeignKey("vehicles.vehicle_id"), nullable=False, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.tenant_id"), nullable=False, index=True)
    start_time = Column(DateTime, default=datetime.utcnow, nullable=False)
    end_time = Column(DateTime, nullable=True)
    kwh = Column(Numeric(10, 3), default=0)
    allocated_power_kw = Column(Integer, default=0)
    peak_allocated_power_kw = Column(Integer, default=0)
    status = Column(Enum(SessionStatus), default=SessionStatus.ACTIVE, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    charger = relationship("Charger", back_populates="sessions")
    vehicle = relationship("Vehicle", back_populates="sessions")
    tenant = relationship("Tenant", back_populates="sessions")


class PriorityTier(str, enum.Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class Vehicle(Base):
    __tablename__ = "vehicles"

    vehicle_id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.tenant_id"), nullable=False, index=True)
    battery_capacity = Column(Integer, nullable=False)
    driver = Column(String(100), nullable=False)
    priority_tier = Column(Enum(PriorityTier), default=PriorityTier.MEDIUM, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    tenant = relationship("Tenant", back_populates="vehicles")
    sessions = relationship("Session", back_populates="vehicle")


class Invoice(Base):
    __tablename__ = "invoices"

    invoice_id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.tenant_id"), nullable=False, index=True)
    period = Column(String(20), nullable=False)
    total_kwh = Column(Numeric(10, 3), default=0)
    peak_kw = Column(Integer, default=0)
    amount = Column(Numeric(10, 2), default=0)
    created_at = Column(DateTime, default=datetime.utcnow)

    tenant = relationship("Tenant", back_populates="invoices")


__all__ = [
    "Tenant",
    "Charger",
    "Session",
    "Vehicle",
    "Invoice",
    "User",
    "UserRole",
    "ChargerStatus",
    "SessionStatus",
    "PriorityTier",
]