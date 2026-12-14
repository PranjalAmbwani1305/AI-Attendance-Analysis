from fastapi import Request
from sqlalchemy.orm import Session

from app.core.logging_config import request_id_var
from app.core.middleware import client_ip
from app.db.models import AuditLog


def audit(db: Session, event: str, request: Request, user_id: int | None = None, detail: str = "") -> None:
    ip = client_ip(request, request.app.state.settings.trust_forwarded_for)
    db.add(AuditLog(user_id=user_id, event=event, detail=detail[:500], ip=ip, request_id=request_id_var.get()))
    db.commit()
