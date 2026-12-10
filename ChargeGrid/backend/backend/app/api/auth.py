from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from datetime import timedelta

from app.core.config import get_settings
from app.core.security import create_access_token, verify_password, get_password_hash, verify_token
from app.db.session import get_db
from app.models import Tenant, User, UserRole
from app.schemas import Token, UserLogin
from fastapi import Security
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

router = APIRouter()

settings = get_settings()

security = HTTPBearer(auto_error=False)


async def get_current_tenant_id(credentials: HTTPAuthorizationCredentials = Security(security)) -> int:
    """Extract tenant_id from JWT token. Raises 401 if missing or invalid."""
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = verify_token(credentials.credentials)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    tenant_id = payload.get("tenant_id")
    if not tenant_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token missing tenant_id claim",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return tenant_id


async def get_current_user(credentials: HTTPAuthorizationCredentials = Security(security)) -> User:
    """Extract user from JWT token. Raises 401 if missing or invalid."""
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = verify_token(credentials.credentials)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token missing user_id claim",
            headers={"WWW-Authenticate": "Bearer"},
        )
    from app.db.session import AsyncSessionLocal
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(User).where(User.user_id == int(user_id)))
        user = result.scalar_one_or_none()
        if not user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User not found",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return user


@router.post("/login", response_model=Token)
async def login(form_data: OAuth2PasswordRequestForm = Depends(), db: AsyncSession = Depends(get_db)):
    """Login with username and password. Returns JWT with tenant_id and role."""
    result = await db.execute(select(User).where(User.username == form_data.username))
    user = result.scalar_one_or_none()

    if not user or not verify_password(form_data.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    access_token_expires = timedelta(minutes=settings.access_token_expire_minutes)
    access_token = create_access_token(
        data={"sub": str(user.user_id), "tenant_id": user.tenant_id, "role": user.role.value},
        expires_delta=access_token_expires,
    )
    return {"access_token": access_token, "token_type": "bearer"}


@router.post("/register", response_model=Token)
async def register(tenant_data: UserLogin, db: AsyncSession = Depends(get_db)):
    """Register a new tenant with an initial tenant_manager user."""
    # Check if site_id already exists
    result = await db.execute(select(Tenant).where(Tenant.site_id == tenant_data.username))
    if result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Site ID already registered")

    # Check if username already exists
    result = await db.execute(select(User).where(User.username == tenant_data.username))
    if result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Username already registered")

    # Create tenant
    tenant = Tenant(
        name=tenant_data.username,
        site_id=tenant_data.username,
        billing_plan="standard",
        site_power_cap_kw=50,
    )
    db.add(tenant)
    await db.flush()  # Get tenant_id without committing

    # Create initial tenant_manager user
    user = User(
        username=tenant_data.username,
        password_hash=get_password_hash(tenant_data.password),
        tenant_id=tenant.tenant_id,
        role=UserRole.TENANT_MANAGER,
    )
    db.add(user)
    await db.commit()
    await db.refresh(tenant)
    await db.refresh(user)

    access_token = create_access_token(
        data={"sub": str(user.user_id), "tenant_id": user.tenant_id, "role": user.role.value}
    )
    return {"access_token": access_token, "token_type": "bearer"}