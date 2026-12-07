from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from database import get_db
from models import AuditLog, Transaction, User
from core.security import require_roles

router = APIRouter(prefix="/api/audit", tags=["Auditoría y Reportes"])

@router.get("/logs")
def get_audit_logs(
    limit: int = Query(100, ge=1, le=500),
    action: Optional[str] = Query(None),
    username: Optional[str] = Query(None),
    current_user: User = Depends(require_roles(["directivo", "administradora"])),
    db: Session = Depends(get_db)
):
    q = db.query(AuditLog)
    if action and action.strip():
        q = q.filter(AuditLog.action.ilike(f"%{action.strip()}%"))
    if username and username.strip():
        q = q.filter(AuditLog.username.ilike(f"%{username.strip()}%"))
    logs = q.order_by(AuditLog.timestamp.desc()).limit(limit).all()
    return [{
        "id": l.id,
        "timestamp": l.timestamp.isoformat(),
        "username": l.username,
        "action": l.action,
        "entity_type": l.entity_type,
        "entity_id": l.entity_id,
        "details": l.details_json,
        "ip_address": l.ip_address
    } for l in logs]
