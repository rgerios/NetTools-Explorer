import base64
import hashlib
import hmac
import json
import threading
import time
from typing import Optional

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.inventory import history  # noqa: F401  (writes down the changes of who is logged in)
from app.models import InstanceKey, User

MAX_PASSWORD_BYTES = 72  # limit of bcrypt

security = HTTPBearer(auto_error=False)
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    # bcrypt refuses these instead of answering that they are wrong.
    if len(password.encode()) > MAX_PASSWORD_BYTES or "\x00" in password:
        return False
    return pwd_context.verify(password, password_hash)


_NOBODY = hash_password("nobody")


def password_matches(user: Optional[User], password: str) -> bool:
    """Takes as long for a user that does not exist, so the reply time does
    not tell which names are registered."""
    ok = verify_password(password, user.password_hash if user else _NOBODY)
    return ok and user is not None


def _password_mark(user: User) -> str:
    """Changes with the password: sessions opened with the old one stop working."""
    return hashlib.sha256(user.password_hash.encode()).hexdigest()[:16]


def _sign(db: Session, text: str) -> str:
    key = f"{settings.jwt_secret_key}:{db.get(InstanceKey, 1).key}"
    return hmac.new(key.encode(), text.encode(), hashlib.sha256).hexdigest()


def create_token(db: Session, user: User, expires_in: int = 86400) -> str:
    payload = {"sub": user.username, "uid": user.id, "pwd": _password_mark(user), "exp": int(time.time()) + expires_in}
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
    if not user or payload.get("uid") != user.id or payload.get("pwd") != _password_mark(user):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sessão encerrada. Entre novamente.")
    db.info["username"] = user.username
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Acesso restrito a administradores")
    return user


# Failed logins by key. Keys carry the address of who tries, or anyone could
# lock a user out by typing wrong passwords for them.
_login_attempts: dict[str, list[float]] = {}
_attempts_guard = threading.Lock()
ATTEMPTS_PER_ADDRESS = 4  # times the limit of one user, over all names tried from it


def client_address(request: Request) -> str:
    # Set by our nginx, which overwrites whatever the client sends.
    return request.headers.get("x-real-ip") or (request.client.host if request.client else "")


def _keys(username: str, address: str) -> tuple[tuple[str, int], ...]:
    limit = settings.login_max_attempts
    return (f"{username.strip().lower()[:64]}|{address}", limit), (f"|{address}", limit * ATTEMPTS_PER_ADDRESS)


def check_login_rate_limit(username: str, address: str) -> None:
    window_start = time.time() - settings.login_lockout_seconds
    with _attempts_guard:
        for key in [k for k, times in _login_attempts.items() if times[-1] <= window_start]:
            del _login_attempts[key]
        blocked = any(sum(t > window_start for t in _login_attempts.get(key, ())) >= limit for key, limit in _keys(username, address))
    if blocked:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Muitas tentativas de login. Tente novamente mais tarde.",
        )


def register_failed_login(username: str, address: str) -> bool:
    """True when this failure is the one that blocks new attempts."""
    with _attempts_guard:
        reached = False
        for key, limit in _keys(username, address):
            times = _login_attempts.setdefault(key, [])
            times.append(time.time())
            del times[:-limit]
            reached |= len(times) == limit
        return reached


def clear_login_attempts(username: str, address: str) -> None:
    with _attempts_guard:
        _login_attempts.pop(_keys(username, address)[0][0], None)
