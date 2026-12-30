import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.config import settings


def _derive_fernet_key(passphrase: str) -> bytes:
    digest = hashlib.sha256(passphrase.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


_fernet = Fernet(_derive_fernet_key(settings.switch_credentials_key))


def encrypt_secret(value: str) -> str:
    return _fernet.encrypt(value.encode("utf-8")).decode("utf-8")


def decrypt_secret(value: str) -> str:
    return _fernet.decrypt(value.encode("utf-8")).decode("utf-8")


def decrypt_saved(value: str) -> str:
    """For the passwords of switches, which outlive a change of the key."""
    try:
        return decrypt_secret(value)
    except InvalidToken as exc:
        raise RuntimeError("a senha salva não pode ser lida: SWITCH_CREDENTIALS_KEY do .env mudou. Volte a chave antiga ou digite a senha de novo no cadastro do switch") from exc
