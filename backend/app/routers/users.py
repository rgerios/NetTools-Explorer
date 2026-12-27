from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.applog import log_event
from app.auth import hash_password, require_admin
from app.database import get_db
from app.models import User
from app.schemas import PasswordReset, UserCreate, UserOut

router = APIRouter(prefix="/api/users", tags=["users"])


@router.get("", response_model=list[UserOut])
def list_users(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return db.query(User).order_by(User.username).all()


@router.post("", response_model=UserOut, status_code=201)
def create_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    current: User = Depends(require_admin),
):
    if db.query(User).filter(User.username == payload.username).first():
        raise HTTPException(status_code=400, detail="Já existe um usuário com este nome")
    user = User(
        username=payload.username,
        password_hash=hash_password(payload.password),
        role=payload.role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    log_event(level="info", source="auth", message=f"{current.username} criou o usuário {user.username} ({user.role})")
    return user


@router.put("/{user_id}/password", status_code=204)
def reset_password(user_id: int, payload: PasswordReset, db: Session = Depends(get_db), current: User = Depends(require_admin)):
    """For who forgot it. Ends the sessions of that user."""
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")
    if user.id == current.id:
        raise HTTPException(status_code=400, detail="Para a sua própria senha, use Trocar senha")
    user.password_hash = hash_password(payload.password)
    db.commit()
    log_event(level="info", source="auth", message=f"{current.username} redefiniu a senha de {user.username}")


@router.delete("/{user_id}", status_code=204)
def delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    current: User = Depends(require_admin),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")
    if user.id == current.id:
        raise HTTPException(status_code=400, detail="Você não pode remover seu próprio usuário")
    if user.role == "admin" and db.query(User).filter(User.role == "admin").count() <= 1:
        raise HTTPException(status_code=400, detail="Não é possível remover o último administrador")
    name = user.username
    db.delete(user)
    db.commit()
    log_event(level="info", source="auth", message=f"{current.username} removeu o usuário {name}")
