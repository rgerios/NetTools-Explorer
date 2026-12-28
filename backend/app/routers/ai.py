from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.ai.masking import LeakError
from app.ai.providers import PROVIDERS
from app.ai.service import AskError, ask, get_settings, masker_for, test_provider, used_today
from app.applog import log_event
from app.auth import get_current_user, require_admin
from app.crypto import decrypt_secret, encrypt_secret
from app.database import get_db
from app.models import AiProvider, AiQuestion, User

router = APIRouter(prefix="/api/ai", tags=["ai"])

Kind = Literal["claude", "gemini", "openai", "openrouter"]


class SettingsIn(BaseModel):
    enabled: bool
    provider: Kind
    analysts_can_ask: bool
    daily_limit: int = Field(ge=1, le=10_000)
    max_steps: int = Field(ge=1, le=20)
    timeout_seconds: int = Field(ge=30, le=280)  # nginx gives up at 300
    retention_days: int = Field(ge=0, le=3650)


class ProviderIn(BaseModel):
    api_key: Optional[str] = Field(default=None, max_length=500)  # None keeps the current one
    model: str = Field(min_length=1, max_length=120, pattern=r"^[\w./:@-]+$")

    @field_validator("api_key")
    @classmethod
    def _key(cls, v):
        v = (v or "").strip()
        if v and (not v.isascii() or not v.isprintable() or " " in v):
            raise ValueError("chave de API inválida")
        return v or None


class QuestionIn(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    conversation: UUID


def _allowed(db: Session, user: User) -> bool:
    return user.role == "admin" or get_settings(db).analysts_can_ask


def _status(db: Session, user: User) -> dict:
    s = get_settings(db)
    row = db.get(AiProvider, s.provider)
    return {
        "enabled": s.enabled, "allowed": _allowed(db, user), "ready": s.enabled and row is not None,
        "provider": PROVIDERS[s.provider].label, "model": row.model if row else None, "used_today": used_today(db), "daily_limit": s.daily_limit,
    }


@router.get("/status")
def status(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return _status(db, user)


def _settings_out(db: Session) -> dict:
    s, saved = get_settings(db), {p.kind: p for p in db.query(AiProvider)}
    return {f: getattr(s, f) for f in SettingsIn.model_fields} | {
        "providers": [
            {"kind": k, "label": p.label, "key_url": p.key_url, "suggested_model": p.model, "model": saved[k].model if k in saved else p.model, "has_key": k in saved}
            for k, p in PROVIDERS.items()
        ]
    }


@router.get("/settings")
def read_settings(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return _settings_out(db)


@router.put("/settings")
def save_settings(payload: SettingsIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    s = get_settings(db)
    if payload.enabled and db.get(AiProvider, payload.provider) is None:
        raise HTTPException(422, "Cadastre a chave de API do serviço escolhido antes de ligar")
    if payload.enabled != s.enabled or payload.provider != s.provider:
        log_event(level="info", source="audit", message=f"{user.username} {'ligou' if payload.enabled else 'desligou'} as perguntas à IA ({PROVIDERS[payload.provider].label}).")
    for field, value in payload.model_dump().items():
        setattr(s, field, value)
    db.commit()
    return _settings_out(db)


@router.put("/providers/{kind}")
def save_provider(kind: Kind, payload: ProviderIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    row = db.get(AiProvider, kind)
    if row is None:
        if not payload.api_key:
            raise HTTPException(422, "Informe a chave de API")
        row = AiProvider(kind=kind)
        db.add(row)
    if payload.api_key:
        row.api_key = encrypt_secret(payload.api_key)
    row.model = payload.model
    db.commit()
    log_event(level="info", source="audit", message=f"{user.username} salvou o acesso à IA {PROVIDERS[kind].label} (modelo {payload.model}{', chave nova' if payload.api_key else ''}).")
    return _settings_out(db)


@router.delete("/providers/{kind}")
def remove_provider(kind: Kind, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    s = get_settings(db)
    if db.query(AiProvider).filter_by(kind=kind).delete():
        if s.provider == kind:
            s.enabled = False
        db.commit()
        log_event(level="info", source="audit", message=f"{user.username} removeu a chave da IA {PROVIDERS[kind].label}.")
    return _settings_out(db)


@router.post("/providers/{kind}/test")
def try_provider(kind: Kind, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    row = db.get(AiProvider, kind)
    if row is None:
        raise HTTPException(422, "Informe a chave de API")
    try:
        key = decrypt_secret(row.api_key)
    except Exception:
        raise HTTPException(409, "Não foi possível ler a chave guardada. Cadastre a chave de novo.")
    model = row.model
    db.close()  # gives the connection back while waiting for the network
    if error := test_provider(kind, key, model):
        raise HTTPException(502, error)
    return {"ok": True}


def _question_out(q: AiQuestion) -> dict:
    fields = ("id", "conversation", "created_at", "model", "status", "question", "answer", "queries", "sent", "input_tokens", "output_tokens")
    return {f: getattr(q, f) for f in fields} | {"provider": PROVIDERS[q.provider].label if q.provider in PROVIDERS else q.provider}


@router.post("/preview")
def preview(payload: QuestionIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """How the question would leave. Sends nothing."""
    if not _allowed(db, user):
        raise HTTPException(403, "O administrador não liberou as perguntas à IA para analistas.")
    try:
        return {"text": masker_for(db).question(payload.question)}
    except LeakError:
        raise HTTPException(422, "Um dado da rede não pôde ser mascarado. A pergunta não seria enviada.")


@router.post("/ask")
def ask_question(payload: QuestionIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    who = user.id, user.username, user.role == "admin"
    db.close()  # gives the connection back while waiting for the network
    try:
        question_id = ask(*who, payload.question.strip(), str(payload.conversation))
    except AskError as exc:
        raise HTTPException(exc.status, str(exc))
    return _question_out(db.get(AiQuestion, question_id))


@router.get("/questions")
def history(limit: int = Query(30, ge=1, le=100), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Each person sees only their own."""
    rows = db.query(AiQuestion).filter(AiQuestion.user_id == user.id, AiQuestion.status.in_(("done", "failed"))).order_by(AiQuestion.id.desc()).limit(limit)
    return [_question_out(q) for q in rows]


@router.delete("/questions", status_code=204)
def clear_history(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    # The empty rows stay for the daily limit.
    db.query(AiQuestion).filter(AiQuestion.user_id == user.id, AiQuestion.status.in_(("done", "failed"))).update({"question": "", "answer": "", "queries": [], "sent": [], "status": "removed"})
    db.commit()
