from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.applog import log_event
from app.auth import get_current_user
from app.database import get_db
from app.models import Alert, User
from app.notify.service import get_settings, zone_of
from app.reports.incident import timeline
from app.reports.pdf import month_pdf
from app.reports.summary import build, month_range

router = APIRouter(prefix="/api/reports", tags=["reports"])


@router.get("/summary")
def summary(days: int = Query(30, ge=1, le=90), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    now, s = datetime.utcnow(), get_settings(db)
    report = build(db, now - timedelta(days=days), now, now, s.availability_goal)
    report["incident_list"] = report["incident_list"][:10]
    return {**report, "days": days, "client_name": s.client_name}


@router.get("/month.pdf")
def month(
    month: str = Query(pattern=r"^20\d{2}-(0[1-9]|1[0-2])$"), details: bool = True, db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    if month_range(month, zone_of(db))[0] > datetime.now(timezone.utc).replace(tzinfo=None):
        raise HTTPException(422, "Esse mês ainda não começou")
    content = month_pdf(db, month, details)
    log_event(level="info", source="audit", message=f"{user.username} gerou o relatório de {month}{'' if details else ', sem endereços e nomes'}.")
    return Response(content, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="relatorio-{month}.pdf"'})


@router.get("/incidents/{alert_id}")
def incident(alert_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    row = db.get(Alert, alert_id)
    if row is None:
        raise HTTPException(404, "Alerta não encontrado")
    return timeline(db, row)
