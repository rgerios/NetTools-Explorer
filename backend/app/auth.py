import base64
import hashlib
import hmac
import json
import time
from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import InstanceKey, User

security = HTTPBearer(auto_error=False)
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return pwd_context.verify(password, password_hash)


def _sign(db: Session, text: str) -> str:
    key = f"{settings.jwt_secret_key}:{db.get(InstanceKey, 1).key}"
    return hmac.new(key.encode(), text.encode(), hashlib.sha256).hexdigest()


def create_token(db: Session, username: str, role: str, expires_in: int = 86400) -> str:
    payload = {"sub": username, "role": role, "exp": int(time.time()) + expires_in}
    b64 = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    sig = _sign(db, b64)
    return f"{b64}.{sig}"


def decode_token(db: Session, token: str) -> Optional[dict]:
    try:
        b64, sig = token.split(".", 1)
        if not hmac.compare_digest(sig, _sign(db, b64)):
            return None
        padded = b64 + "=" * (-len(b64) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded))
        if payload.get("exp", 0) < time.time():
            return None
        return payload
    except Exception:
        return None


def get_current_user(
    creds: Optional[HTTPAuthorizationCredentials] = Depends(security),
    db: Session = Depends(get_db),
) -> User:
    if not creds:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Não autenticado")
    payload = decode_token(db, creds.credentials)
    if not payload:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token inválido ou expirado")
    user = db.query(User).filter(User.username == payload["sub"]).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Usuário não encontrado")
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Acesso restrito a administradores")
    return user


_login_attempts: dict[str, list[float]] = {}


def check_login_rate_limit(key: str) -> None:
    now = time.time()
    window_start = now - settings.login_lockout_seconds
    attempts = [t for t in _login_attempts.get(key, []) if t > window_start]
    _login_attempts[key] = attempts
    if len(attempts) >= settings.login_max_attempts:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Muitas tentativas de login. Tente novamente mais tarde.",
        )


def register_failed_login(key: str) -> None:
    _login_attempts.setdefault(key, []).append(time.time())


def clear_login_attempts(key: str) -> None:
    _login_attempts.pop(key, None)
