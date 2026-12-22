import re
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.auth import get_current_user, require_admin
from app.capacity import cloud
from app.capacity.days import get_settings
from app.capacity.links import link_trend, links_usage
from app.capacity.traffic import traffic_matrix, zone_label
from app.database import get_db
from app.models import SflowInterface, Site, TransferPrice, User

router = APIRouter(prefix="/api/capacity", tags=["capacity"])

_ZONE = re.compile(r"any|internet|site(:\d{1,9})?|aws(:[A-Za-z0-9-]{1,40})?")


class SettingsIn(BaseModel):
    limit_pct: float = Field(ge=10, le=100)
    idle_pct: float = Field(ge=0, le=50)
    min_history_days: int = Field(ge=28, le=365)
    trend_days: int = Field(ge=28, le=730)
    horizon_days: int = Field(ge=30, le=1095)
    horizon_factor: float = Field(ge=0.5, le=5)
    min_day_coverage_pct: float = Field(ge=10, le=100)
    currency: str = Field(min_length=1, max_length=8)


class CapacityIn(BaseModel):
    capacity_mbps: Optional[float] = Field(default=None, gt=0, le=10_000_000)


class CloudIn(BaseModel):
    auto_update: bool


class PriceIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    src: str
    dst: str
    price_per_gb: float = Field(ge=0, le=1_000_000)
    free_gb: float = Field(default=0, ge=0, le=1_000_000_000)

    @field_validator("src", "dst")
    @classmethod
    def _zone(cls, v: str) -> str:
        if not _ZONE.fullmatch(v):
            raise ValueError("origem ou destino inválido")
        return v


def _get(db: Session, model, row_id: int):
    row = db.get(model, row_id)
    if row is None:
        raise HTTPException(404, "Registro não encontrado")
    return row


@router.get("/links")
def links(days: int = Query(30, ge=1, le=90), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return links_usage(db, days)


@router.get("/links/{interface_id}/trend")
def trend(interface_id: int, side: Literal["in", "out"] = "in", db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return link_trend(db, _get(db, SflowInterface, interface_id), side)


@router.patch("/links/{interface_id}", status_code=204)
def set_capacity(interface_id: int, payload: CapacityIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    _get(db, SflowInterface, interface_id).capacity_bps = round(payload.capacity_mbps * 1e6) if payload.capacity_mbps else None
    db.commit()


@router.get("/traffic")
def traffic(days: int = Query(30, ge=1, le=90), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return traffic_matrix(db, days)


@router.get("/settings")
def read_settings(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    row = get_settings(db)
    return {f: getattr(row, f) for f in SettingsIn.model_fields}


@router.put("/settings")
def update_settings(payload: SettingsIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    if payload.trend_days < payload.min_history_days:
        raise HTTPException(422, "O histórico usado na tendência precisa ser maior ou igual ao mínimo")
    row = get_settings(db)
    for field, value in payload.model_dump().items():
        setattr(row, field, value)
    db.commit()
    return read_settings(db, user)


def _cloud_out(db: Session) -> dict:
    row = cloud.cloud_row(db)
    return {
        "auto_update": row.auto_update,
        "updated_at": row.updated_at,
        "published": row.published,
        "error": row.error,
        "count": len(row.ranges),
        "regions": sorted({region for _, region in row.ranges}),
    }


@router.get("/cloud")
def read_cloud(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return _cloud_out(db)


@router.put("/cloud")
def update_cloud(payload: CloudIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    cloud.cloud_row(db).auto_update = payload.auto_update
    db.commit()
    return _cloud_out(db)


@router.post("/cloud/download")
def download_cloud(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    cloud.download(db)
    return _cloud_out(db)


@router.post("/cloud/upload")
def upload_cloud(file: UploadFile = File(...), db: Session = Depends(get_db), _: User = Depends(require_admin)):
    content = file.file.read(cloud.MAX_BYTES + 1)
    try:
        if len(content) > cloud.MAX_BYTES:
            raise ValueError("Arquivo maior que o esperado")
        cloud.store(db, content)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    return _cloud_out(db)


def _prices(db: Session) -> list[dict]:
    names = dict(db.query(Site.id, Site.name))
    return [
        {
            "id": p.id, "name": p.name, "src": p.src, "dst": p.dst, "price_per_gb": p.price_per_gb, "free_gb": p.free_gb,
            "src_label": zone_label(p.src, names), "dst_label": zone_label(p.dst, names),
        }
        for p in db.query(TransferPrice).order_by(TransferPrice.id)
    ]


@router.get("/prices")
def list_prices(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return _prices(db)


@router.post("/prices", status_code=201)
def add_price(payload: PriceIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    if db.query(TransferPrice).filter_by(src=payload.src, dst=payload.dst).first():
        raise HTTPException(409, "Já existe um preço para essa origem e esse destino")
    db.add(TransferPrice(**payload.model_dump()))
    db.commit()
    return _prices(db)


@router.delete("/prices/{price_id}")
def remove_price(price_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    db.delete(_get(db, TransferPrice, price_id))
    db.commit()
    return _prices(db)
