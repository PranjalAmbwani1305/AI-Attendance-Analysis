from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.ai.assistant import SUPPORTED, Assistant, AssistantAnswer
from app.analytics.service import AttendanceService, Scope
from app.api.audit import audit
from app.api.deps import get_current_user, get_db, get_scope, get_service, require_roles
from app.core.errors import PermissionDenied
from app.db.models import Role, User

router = APIRouter(prefix="/api/v1", tags=["attendance"])


class DateRange:
    """Validated query params; defaults to the last 30 days."""

    def __init__(self, start: Optional[date] = Query(None), end: Optional[date] = Query(None)):
        self.end = end or date.today()
        self.start = start or (self.end - timedelta(days=29))


def _dept(scope: Scope, department: Optional[str]) -> Optional[str]:
    if scope.department and department and department != scope.department:
        raise PermissionDenied("You may only view your own department")
    return department


DeptQuery = Query(None, max_length=100)


@router.get("/attendance/overview")
def overview(rng: DateRange = Depends(), department: Optional[str] = DeptQuery,
             scope: Scope = Depends(get_scope), svc: AttendanceService = Depends(get_service)):
    return svc.overview(rng.start, rng.end, scope, _dept(scope, department))


@router.get("/attendance/employees")
def employees(rng: DateRange = Depends(), department: Optional[str] = DeptQuery,
              limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
              scope: Scope = Depends(get_scope), svc: AttendanceService = Depends(get_service)):
    return svc.employees_report(rng.start, rng.end, scope, _dept(scope, department), limit, offset)


@router.get("/attendance/quality")
def quality(rng: DateRange = Depends(), department: Optional[str] = DeptQuery,
            user: User = Depends(require_roles(Role.ADMIN, Role.HR)),
            scope: Scope = Depends(get_scope), svc: AttendanceService = Depends(get_service)):
    return svc.quality(rng.start, rng.end, scope, department)


@router.get("/reports/employees.csv")
def employees_csv(request: Request, rng: DateRange = Depends(), department: Optional[str] = DeptQuery,
                  user: User = Depends(require_roles(Role.ADMIN, Role.HR, Role.MANAGER)),
                  scope: Scope = Depends(get_scope), svc: AttendanceService = Depends(get_service),
                  db: Session = Depends(get_db)):
    data = svc.employees_csv(rng.start, rng.end, scope, _dept(scope, department))
    audit(db, "report_exported", request, user.id, f"{rng.start}..{rng.end}")
    return Response(data, media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="attendance_{rng.start}_{rng.end}.csv"'})


@router.get("/analytics/forecast")
def forecast(horizon: int = Query(7, ge=1, le=14), history_days: int = Query(90, ge=28, le=366),
             department: Optional[str] = DeptQuery,
             user: User = Depends(require_roles(Role.ADMIN, Role.HR, Role.MANAGER)),
             scope: Scope = Depends(get_scope), svc: AttendanceService = Depends(get_service)):
    return svc.forecast(scope, _dept(scope, department), history_days=history_days, horizon=horizon)


class AssistantQuery(BaseModel):
    question: str = Field(min_length=3, max_length=500)


@router.post("/assistant/query", response_model=AssistantAnswer)
def assistant_query(body: AssistantQuery, request: Request, user: User = Depends(get_current_user),
                    scope: Scope = Depends(get_scope), svc: AttendanceService = Depends(get_service)):
    return Assistant(svc).answer(body.question, scope)


@router.get("/assistant/examples")
def assistant_examples(_: User = Depends(get_current_user)):
    return {"examples": SUPPORTED}
