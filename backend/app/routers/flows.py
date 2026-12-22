import ipaddress
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.analytics.flows import build_flow_overview
from app.auth import get_current_user
from app.database import get_db
from app.models import User

router = APIRouter(prefix="/api/flows", tags=["flows"])


@router.get("/overview")
def flows_overview(
    hours: int = Query(24, ge=1, le=2160),
    switch_id: Optional[int] = None,
    ip: Optional[str] = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    if ip:
        try:
            ip = str(ipaddress.ip_address(ip.strip()))
        except ValueError:
            raise HTTPException(status_code=400, detail="IP inválido")
    return build_flow_overview(db, hours, switch_id, ip)
