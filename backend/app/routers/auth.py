from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.applog import log_event
from app.auth import (
    check_login_rate_limit,
    clear_login_attempts,
    client_address,
    create_token,
    get_current_user,
    hash_password,
    password_matches,
    register_failed_login,
)
from app.database import get_db
from app.models import User
from app.schemas import LoginRequest, PasswordChange, TokenOut, UserOut

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _verify(request: Request, username: str, user: User | None, password: str) -> bool:
    address = client_address(request)
    check_login_rate_limit(username, address)
    if password_matches(user, password):
        clear_login_attempts(username, address)
        return True
    if register_failed_login(username, address):
        log_event(level="warning", source="auth", message=f"Acesso bloqueado por alguns minutos após várias senhas erradas para '{username[:64]}', vindas de {address}")
    return False


@router.post("/login", response_model=TokenOut)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == payload.username).first()
    if not _verify(request, payload.username, user, payload.password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuário ou senha inválidos",
        )
    return TokenOut(access_token=create_token(db, user), user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.post("/password", response_model=TokenOut)
def change_password(payload: PasswordChange, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Everyone may change their own. Ends the other sessions of the user."""
    if not _verify(request, user.username, user, payload.current):
        raise HTTPException(status_code=400, detail="A senha atual não confere")
    user.password_hash = hash_password(payload.new)
    db.commit()
    log_event(level="info", source="auth", message=f"{user.username} trocou a própria senha")
    return TokenOut(access_token=create_token(db, user), user=UserOut.model_validate(user))
