import logging
import re
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.audit import audit
from app.api.deps import get_current_user, get_db, get_settings_dep, require_roles
from app.core.config import Settings
from app.core.errors import AccountLocked, AuthenticationError, ValidationFailed
from app.core.security import (create_access_token, hash_password, validate_password_strength, verify_password)
from app.db.models import Role, User

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", tags=["auth"])
_USERNAME = re.compile(r"^[A-Za-z0-9_.-]{3,64}$")


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    role: Role


class UserOut(BaseModel):
    id: int
    username: str
    role: Role
    department: str | None
    employee_id: str | None
    is_active: bool

    model_config = {"from_attributes": True}


class CreateUser(BaseModel):
    username: str
    password: str = Field(max_length=128)
    role: Role
    department: str | None = Field(None, max_length=100)
    employee_id: str | None = Field(None, max_length=64)

    @field_validator("username")
    @classmethod
    def _u(cls, v):
        if not _USERNAME.match(v):
            raise ValueError("username must be 3-64 chars: letters, digits, . _ -")
        return v

    @model_validator(mode="after")
    def _scope(self):
        if self.role == Role.MANAGER and not self.department:
            raise ValueError("manager requires a department")
        if self.role == Role.EMPLOYEE and not self.employee_id:
            raise ValueError("employee requires an employee_id")
        return self


class UpdateUser(BaseModel):
    is_active: bool | None = None
    department: str | None = Field(None, max_length=100)
    role: Role | None = None


class ChangePassword(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: str = Field(max_length=128)


@router.post("/auth/login", response_model=TokenResponse)
def login(body: LoginRequest, request: Request, db: Session = Depends(get_db),
          settings: Settings = Depends(get_settings_dep)):
    user = db.scalar(select(User).where(User.username == body.username))
    now = datetime.now(timezone.utc)
    if user and user.locked_until:
        locked = user.locked_until if user.locked_until.tzinfo else user.locked_until.replace(tzinfo=timezone.utc)
        if locked > now:
            audit(db, "login_locked", request, user.id)
            raise AccountLocked("Account temporarily locked; try again later")
    ok = verify_password(body.password, user.password_hash if user else None)
    if not ok or user is None or not user.is_active:
        if user:
            user.failed_attempts += 1
            if user.failed_attempts >= settings.max_failed_logins:
                user.locked_until = now + timedelta(minutes=settings.lockout_minutes)
                user.failed_attempts = 0
            db.commit()
        audit(db, "login_failed", request, user.id if user else None)
        raise AuthenticationError("Invalid credentials")  # same message for every failure cause
    user.failed_attempts, user.locked_until = 0, None
    db.commit()
    token, ttl = create_access_token(user.id, settings)
    audit(db, "login_ok", request, user.id)
    return TokenResponse(access_token=token, expires_in=ttl, role=user.role)


@router.get("/auth/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.post("/auth/change-password", status_code=204)
def change_password(body: ChangePassword, request: Request, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db), settings: Settings = Depends(get_settings_dep)):
    if not verify_password(body.current_password, user.password_hash):
        raise AuthenticationError("Current password is incorrect")
    validate_password_strength(body.new_password, settings.password_min_length)
    user.password_hash = hash_password(body.new_password)
    db.commit()
    audit(db, "password_changed", request, user.id)


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(body: CreateUser, request: Request, admin: User = Depends(require_roles(Role.ADMIN)),
                db: Session = Depends(get_db), settings: Settings = Depends(get_settings_dep)):
    validate_password_strength(body.password, settings.password_min_length)
    if db.scalar(select(User).where(User.username == body.username)):
        raise ValidationFailed("username already exists")
    user = User(username=body.username, password_hash=hash_password(body.password), role=body.role,
                department=body.department, employee_id=body.employee_id)
    db.add(user)
    db.commit()
    audit(db, "user_created", request, admin.id, f"user={user.id} role={user.role.value}")
    return user


@router.get("/users", response_model=list[UserOut])
def list_users(_: User = Depends(require_roles(Role.ADMIN)), db: Session = Depends(get_db)):
    return list(db.scalars(select(User).order_by(User.id)))


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(user_id: int, body: UpdateUser, request: Request, admin: User = Depends(require_roles(Role.ADMIN)),
                db: Session = Depends(get_db)):
    from app.core.errors import NotFound
    user = db.get(User, user_id)
    if not user:
        raise NotFound("user not found")
    if user.id == admin.id and body.is_active is False:
        raise ValidationFailed("you cannot deactivate your own account")
    for field in ("is_active", "department", "role"):
        val = getattr(body, field)
        if val is not None:
            setattr(user, field, val)
    db.commit()
    audit(db, "user_updated", request, admin.id, f"user={user.id}")
    return user
