import os
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.auth import get_current_user, require_admin
from app.database import get_db
from app.models import ManualTopology, ManualTopologyEdge, ManualTopologyNode, User
from app.schemas import (
    ManualTopologyCreate,
    ManualTopologyDetailOut,
    ManualTopologyEdgeCreate,
    ManualTopologyEdgeOut,
    ManualTopologyNodeCreate,
    ManualTopologyNodeOut,
    ManualTopologyNodeUpdate,
    ManualTopologyOut,
    ManualTopologyUpdate,
)

router = APIRouter(prefix="/api/manual-topology", tags=["manual-topology"])

UPLOAD_DIR = "uploads/topology"
ALLOWED_IMAGE_TYPES = {"image/png", "image/jpeg", "image/svg+xml", "image/webp"}
ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".svg", ".webp"}
MAX_UPLOAD_BYTES = 8 * 1024 * 1024


def _delete_upload_file(url: str) -> None:
    filename = os.path.basename(url)
    path = os.path.join(UPLOAD_DIR, filename)
    if os.path.isfile(path):
        try:
            os.remove(path)
        except OSError:
            pass


def _get_diagram_or_404(diagram_id: int, db: Session) -> ManualTopology:
    diagram = db.query(ManualTopology).filter(ManualTopology.id == diagram_id).first()
    if not diagram:
        raise HTTPException(status_code=404, detail="Topologia manual não encontrada")
    return diagram


@router.get("", response_model=list[ManualTopologyOut])
def list_diagrams(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return db.query(ManualTopology).order_by(ManualTopology.name).all()


@router.post("", response_model=ManualTopologyOut, status_code=201)
def create_diagram(
    payload: ManualTopologyCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    diagram = ManualTopology(**payload.model_dump())
    db.add(diagram)
    db.commit()
    db.refresh(diagram)
    return diagram


@router.get("/{diagram_id}", response_model=ManualTopologyDetailOut)
def get_diagram(diagram_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return _get_diagram_or_404(diagram_id, db)


@router.patch("/{diagram_id}", response_model=ManualTopologyOut)
def update_diagram(
    diagram_id: int,
    payload: ManualTopologyUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    diagram = _get_diagram_or_404(diagram_id, db)
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(diagram, k, v)
    db.commit()
    db.refresh(diagram)
    return diagram


@router.delete("/{diagram_id}", status_code=204)
def delete_diagram(diagram_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    diagram = _get_diagram_or_404(diagram_id, db)
    image = diagram.background_image_url
    db.delete(diagram)
    db.commit()
    if image:
        _delete_upload_file(image)


@router.get("/{diagram_id}/background")
def read_background(diagram_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    url = _get_diagram_or_404(diagram_id, db).background_image_url
    path = os.path.join(UPLOAD_DIR, os.path.basename(url or ""))
    if not url or not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="Diagrama sem imagem")
    # Uploaded SVG never runs as a page.
    return FileResponse(path, headers={"Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'", "X-Content-Type-Options": "nosniff"})


@router.post("/{diagram_id}/background", response_model=ManualTopologyOut)
def upload_background(
    diagram_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    diagram = _get_diagram_or_404(diagram_id, db)

    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in ALLOWED_EXTENSIONS or file.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(status_code=400, detail="Formato de imagem não suportado (use PNG, JPG, SVG ou WEBP)")

    contents = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(contents) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail="Imagem excede o tamanho máximo de 8MB")

    os.makedirs(UPLOAD_DIR, exist_ok=True)
    previous = diagram.background_image_url

    filename = f"{uuid.uuid4().hex}{ext}"
    with open(os.path.join(UPLOAD_DIR, filename), "wb") as f:
        f.write(contents)

    diagram.background_image_url = f"/uploads/topology/{filename}"
    db.commit()
    if previous:  # only now that the new one is safe
        _delete_upload_file(previous)
    db.refresh(diagram)
    return diagram


@router.post("/{diagram_id}/nodes", response_model=ManualTopologyNodeOut, status_code=201)
def create_node(
    diagram_id: int,
    payload: ManualTopologyNodeCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    _get_diagram_or_404(diagram_id, db)
    node = ManualTopologyNode(diagram_id=diagram_id, **payload.model_dump())
    db.add(node)
    db.commit()
    db.refresh(node)
    return node


@router.patch("/{diagram_id}/nodes/{node_id}", response_model=ManualTopologyNodeOut)
def update_node(
    diagram_id: int,
    node_id: int,
    payload: ManualTopologyNodeUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    node = (
        db.query(ManualTopologyNode)
        .filter(ManualTopologyNode.id == node_id, ManualTopologyNode.diagram_id == diagram_id)
        .first()
    )
    if not node:
        raise HTTPException(status_code=404, detail="Elemento não encontrado")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(node, k, v)
    db.commit()
    db.refresh(node)
    return node


@router.delete("/{diagram_id}/nodes/{node_id}", status_code=204)
def delete_node(
    diagram_id: int,
    node_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    node = (
        db.query(ManualTopologyNode)
        .filter(ManualTopologyNode.id == node_id, ManualTopologyNode.diagram_id == diagram_id)
        .first()
    )
    if not node:
        raise HTTPException(status_code=404, detail="Elemento não encontrado")
    db.delete(node)
    db.commit()


@router.post("/{diagram_id}/edges", response_model=ManualTopologyEdgeOut, status_code=201)
def create_edge(
    diagram_id: int,
    payload: ManualTopologyEdgeCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    _get_diagram_or_404(diagram_id, db)
    if payload.from_node_id == payload.to_node_id:
        raise HTTPException(status_code=400, detail="Não é possível conectar um elemento a ele mesmo")
    for node_id in (payload.from_node_id, payload.to_node_id):
        exists = (
            db.query(ManualTopologyNode)
            .filter(ManualTopologyNode.id == node_id, ManualTopologyNode.diagram_id == diagram_id)
            .first()
        )
        if not exists:
            raise HTTPException(status_code=400, detail="Elemento inválido para a conexão")
    edge = ManualTopologyEdge(diagram_id=diagram_id, **payload.model_dump())
    db.add(edge)
    db.commit()
    db.refresh(edge)
    return edge


@router.delete("/{diagram_id}/edges/{edge_id}", status_code=204)
def delete_edge(
    diagram_id: int,
    edge_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    edge = (
        db.query(ManualTopologyEdge)
        .filter(ManualTopologyEdge.id == edge_id, ManualTopologyEdge.diagram_id == diagram_id)
        .first()
    )
    if not edge:
        raise HTTPException(status_code=404, detail="Conexão não encontrada")
    db.delete(edge)
    db.commit()
