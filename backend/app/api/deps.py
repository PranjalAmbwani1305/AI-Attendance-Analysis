"""FastAPI dependencies: DB session, authentication, role-based access control, data scope."""
from typing import Callable, Iterator

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.analytics.service import AttendanceService, Scope
from app.core.config import Settings
from app.core.errors import AuthenticationError, PermissionDenied
from app.core.security import decode_access_token
from app.db.models import Role, User

bearer = HTTPBearer(auto_error=False)


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def get_db(request: Request) -> Iterator[Session]:
    db = request.app.state.session_factory()
    try:
        yield db
    finally:
        db.close()


def get_service(request: Request) -> AttendanceService:
    return request.app.state.service


def get_current_user(request: Request, creds: HTTPAuthorizationCredentials | None = Depends(bearer),
                     db: Session = Depends(get_db)) -> User:
    if creds is None or creds.scheme.lower() != "bearer":
        raise AuthenticationError("Authentication required")
    user_id = decode_access_token(creds.credentials, request.app.state.settings)
    user = db.get(User, user_id)  # role/active are re-read from DB on every request
    if user is None or not user.is_active:
        raise AuthenticationError("Invalid or expired token")
    request.state.user_id = user.id
    return user


def require_roles(*roles: Role) -> Callable:
    allowed = set(roles)

    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in allowed:
            raise PermissionDenied("Your role is not allowed to perform this action")
        return user
    return checker


def scope_for(user: User) -> Scope:
    """Server-side data scoping: the client can never widen what it may see."""
    if user.role in (Role.ADMIN, Role.HR):
        return Scope()
    if user.role == Role.MANAGER:
        if not user.department:
            raise PermissionDenied("Manager account has no department assigned")
        return Scope(department=user.department)
    if not user.employee_id:
        raise PermissionDenied("Employee account is not linked to an employee id")
    return Scope(employee_id=user.employee_id)


def get_scope(user: User = Depends(get_current_user)) -> Scope:
    return scope_for(user)
