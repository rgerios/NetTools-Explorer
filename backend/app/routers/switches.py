from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.collectors.switch_collector import collect_switch_data
from app.database import get_db
from app.models import MacEntry, Switch
from app.schemas import SwitchCreate, SwitchDetailOut, SwitchOut, SwitchUpdate

router = APIRouter(prefix="/api/switches", tags=["switches"])


@router.get("", response_model=list[SwitchOut])
def list_switches(db: Session = Depends(get_db)):
    return db.query(Switch).order_by(Switch.name).all()


@router.post("", response_model=SwitchOut, status_code=201)
def create_switch(payload: SwitchCreate, db: Session = Depends(get_db)):
    existing = db.query(Switch).filter(Switch.ip_address == payload.ip_address).first()
    if existing:
        raise HTTPException(status_code=400, detail="Switch with this IP already exists")
    sw = Switch(**payload.model_dump())
    db.add(sw)
    db.commit()
    db.refresh(sw)
    return sw


@router.get("/{switch_id}", response_model=SwitchDetailOut)
def get_switch(switch_id: int, db: Session = Depends(get_db)):
    sw = db.query(Switch).filter(Switch.id == switch_id).first()
    if not sw:
        raise HTTPException(status_code=404, detail="Switch not found")
    return sw


@router.patch("/{switch_id}", response_model=SwitchOut)
def update_switch(switch_id: int, payload: SwitchUpdate, db: Session = Depends(get_db)):
    sw = db.query(Switch).filter(Switch.id == switch_id).first()
    if not sw:
        raise HTTPException(status_code=404, detail="Switch not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(sw, k, v)
    db.commit()
    db.refresh(sw)
    return sw


@router.delete("/{switch_id}", status_code=204)
def delete_switch(switch_id: int, db: Session = Depends(get_db)):
    sw = db.query(Switch).filter(Switch.id == switch_id).first()
    if not sw:
        raise HTTPException(status_code=404, detail="Switch not found")
    db.delete(sw)
    db.commit()


@router.post("/{switch_id}/collect")
def trigger_collect(switch_id: int, db: Session = Depends(get_db)):
    sw = db.query(Switch).filter(Switch.id == switch_id).first()
    if not sw:
        raise HTTPException(status_code=404, detail="Switch not found")
    try:
        return collect_switch_data(sw, db)
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@router.get("/macs/search")
def search_macs(q: str = Query(..., min_length=2), db: Session = Depends(get_db)):
    results = (
        db.query(MacEntry, Switch.name, Switch.ip_address)
        .join(Switch, MacEntry.switch_id == Switch.id)
        .filter(MacEntry.mac_address.ilike(f"%{q}%"))
        .limit(100)
        .all()
    )
    return [
        {
            "switch_id": entry.switch_id,
            "switch_name": sw_name,
            "switch_ip": sw_ip,
            "mac_address": entry.mac_address,
            "vlan_id": entry.vlan_id,
            "port_name": entry.port_name,
            "entry_type": entry.entry_type,
            "last_seen": entry.last_seen,
        }
        for entry, sw_name, sw_ip in results
    ]
