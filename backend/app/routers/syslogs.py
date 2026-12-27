from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy import func, insert
from sqlalchemy.orm import Session

from app.auth import get_current_user, require_admin
from app.database import get_db
from app.models import Switch, SyslogMessage, User
from app.schemas import SyslogOut, SyslogStatsOut
from app.syslog.correlate import match_switch_by_hostname
from app.syslog.parser import parse_syslog_line

router = APIRouter(prefix="/api/syslogs", tags=["syslogs"])

MAX_UPLOAD_BYTES = 20 * 1024 * 1024


@router.get("", response_model=list[SyslogOut])
def list_syslogs(
    severity: Optional[int] = Query(None, ge=0, le=7),
    source_ip: Optional[str] = None,
    mnemonic: Optional[str] = None,
    search: Optional[str] = None,
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    q = db.query(SyslogMessage)
    if severity is not None:
        q = q.filter(SyslogMessage.severity <= severity)
    if source_ip:
        q = q.filter(SyslogMessage.source_ip == source_ip)
    if mnemonic:
        q = q.filter(SyslogMessage.mnemonic.ilike(f"%{mnemonic}%"))
    if search:
        q = q.filter(SyslogMessage.message.ilike(f"%{search}%"))
    return q.order_by(SyslogMessage.received_at.desc()).limit(limit).all()


@router.get("/stats", response_model=SyslogStatsOut)
def syslog_stats(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    total = db.query(func.count(SyslogMessage.id)).scalar() or 0
    sev_rows = (
        db.query(SyslogMessage.severity_label, func.count(SyslogMessage.id))
        .group_by(SyslogMessage.severity_label)
        .all()
    )
    by_severity = {label: count for label, count in sev_rows}

    mnem_rows = (
        db.query(SyslogMessage.mnemonic, func.count(SyslogMessage.id).label("cnt"))
        .filter(SyslogMessage.mnemonic.isnot(None))
        .group_by(SyslogMessage.mnemonic)
        .order_by(func.count(SyslogMessage.id).desc())
        .limit(10)
        .all()
    )
    top_mnemonics = [{"mnemonic": m, "count": c} for m, c in mnem_rows]

    src_rows = (
        db.query(SyslogMessage.source_ip, func.count(SyslogMessage.id).label("cnt"))
        .group_by(SyslogMessage.source_ip)
        .order_by(func.count(SyslogMessage.id).desc())
        .limit(10)
        .all()
    )
    top_sources = [{"source_ip": s, "count": c} for s, c in src_rows]

    return SyslogStatsOut(
        total=total,
        by_severity=by_severity,
        top_mnemonics=top_mnemonics,
        top_sources=top_sources,
    )


@router.post("/upload")
def upload_syslog_file(
    file: UploadFile = File(...),
    source_ip: str = Form("0.0.0.0", max_length=64),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    content = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Arquivo maior que 20 MB. Divida-o e importe em partes.")
    switches = db.query(Switch).all()
    known = next((s for s in switches if s.ip_address == source_ip), None)
    now = datetime.utcnow()
    rows = []
    for line in content.decode("utf-8", errors="replace").splitlines():
        if line.strip("\x00 \t"):
            sw = known or match_switch_by_hostname(switches, line)
            rows.append({**parse_syslog_line(line, source_ip=source_ip), "switch_id": sw.id if sw else None, "source_type": "file", "received_at": now})
    if rows:
        db.execute(insert(SyslogMessage), rows)
        db.commit()
    return {"filename": file.filename, "inserted": len(rows)}
