"""New password for the admin user, for who lost it: ./deploy.sh password"""

import secrets

from app.applog import log_event
from app.auth import hash_password
from app.database import SessionLocal
from app.models import User


def reset_admin() -> str:
    password = secrets.token_urlsafe(18)
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.username == "admin").first()
        if user is None:
            user = User(username="admin", role="admin")
            db.add(user)
        user.role, user.password_hash = "admin", hash_password(password)
        db.commit()
    finally:
        db.close()
    log_event(level="warning", source="auth", message="Senha do admin redefinida no servidor")
    return password


if __name__ == "__main__":
    print(reset_admin())
