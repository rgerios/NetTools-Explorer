"""Delivers one message through a channel. Only what the message says goes out."""

import hashlib
import hmac
import ipaddress
import json
import smtplib
import socket
import ssl
from dataclasses import dataclass, field
from email.message import EmailMessage
from typing import Any, Optional
from urllib.parse import urlsplit

import httpx

from app.crypto import decrypt_secret
from app.models import NotificationChannel, NotificationSettings

TIMEOUT = 15


class SendError(Exception):
    """What went wrong, in words safe to show."""


@dataclass
class Message:
    subject: str
    lines: list[str]
    url: Optional[str] = None
    events: list[dict[str, Any]] = field(default_factory=list)  # for the generic webhook
    attachment: Optional[tuple[str, bytes]] = None

    @property
    def text(self) -> str:
        return "\n".join([*self.lines, *(["", self.url] if self.url else [])])


def config(channel: NotificationChannel) -> dict[str, Any]:
    return json.loads(decrypt_secret(channel.secret))


def target(channel: NotificationChannel) -> str:
    """Where it goes, without the part of the address that is a password."""
    c = config(channel)
    return ", ".join(c["to"]) if channel.kind == "email" else urlsplit(c["url"]).hostname or ""


def _check_host(url: str) -> None:
    """This server and the metadata service of the cloud are never a destination."""
    parts = urlsplit(url)
    try:
        found = socket.getaddrinfo(parts.hostname, parts.port or 443, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise SendError("Endereço não encontrado")
    for *_, address in found:
        ip = ipaddress.ip_address(address[0].split("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast:
            raise SendError("Endereço não permitido")


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _payload(kind: str, m: Message) -> dict[str, Any]:
    if kind == "slack":
        return {"text": "\n".join([f"*{_escape(m.subject)}*", *map(_escape, m.lines), *([m.url] if m.url else [])])}
    if kind == "teams":
        body = [{"type": "TextBlock", "text": m.subject, "weight": "Bolder", "size": "Medium", "wrap": True}]
        body += [{"type": "TextBlock", "text": line, "wrap": True, "spacing": "Small"} for line in m.lines if line]
        card = {"$schema": "http://adaptivecards.io/schemas/adaptive-card.json", "type": "AdaptiveCard", "version": "1.4", "body": body}
        if m.url:
            card["actions"] = [{"type": "Action.OpenUrl", "title": "Abrir os alertas", "url": m.url}]
        return {"type": "message", "attachments": [{"contentType": "application/vnd.microsoft.card.adaptive", "contentUrl": None, "content": card}]}
    return {"subject": m.subject, "text": m.text, "url": m.url, "events": m.events}


def _post(kind: str, c: dict[str, Any], m: Message) -> None:
    _check_host(c["url"])
    body = json.dumps(_payload(kind, m), ensure_ascii=False).encode()
    headers = {"Content-Type": "application/json"}
    if c.get("key"):
        headers["X-Signature-SHA256"] = hmac.new(c["key"].encode(), body, hashlib.sha256).hexdigest()
    try:
        status = httpx.post(c["url"], content=body, headers=headers, timeout=TIMEOUT, follow_redirects=False).status_code
    except httpx.TimeoutException:
        raise SendError("O destino não respondeu a tempo")
    except httpx.HTTPError as exc:
        raise SendError(f"Falha de conexão ({type(exc).__name__})")
    if not 200 <= status < 300:
        raise SendError(f"O destino recusou a mensagem (HTTP {status})")


def _mail(s: NotificationSettings, to: list[str], m: Message) -> None:
    if not s.smtp_host or not s.smtp_from:
        raise SendError("Configure o servidor de e-mail")
    mail = EmailMessage()
    mail["Subject"], mail["From"], mail["To"] = m.subject, s.smtp_from, ", ".join(to)
    mail.set_content(m.text)
    if m.attachment:
        name, content = m.attachment
        mail.add_attachment(content, maintype="application", subtype="pdf", filename=name)
    context = ssl.create_default_context()
    try:
        if s.smtp_security == "ssl":
            server = smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=TIMEOUT, context=context)
        else:
            server = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=TIMEOUT)
        with server:
            if s.smtp_security == "starttls":
                server.starttls(context=context)
            if s.smtp_user:
                server.login(s.smtp_user, decrypt_secret(s.smtp_password) if s.smtp_password else "")
            refused = server.send_message(mail)
    except smtplib.SMTPAuthenticationError:
        raise SendError("O servidor de e-mail recusou o usuário ou a senha")
    except smtplib.SMTPNotSupportedError:
        raise SendError("O servidor de e-mail não aceita esta segurança ou este login")
    except smtplib.SMTPResponseException as exc:
        raise SendError(f"O servidor de e-mail recusou a mensagem (código {exc.smtp_code})")
    except smtplib.SMTPRecipientsRefused:
        raise SendError("O servidor de e-mail recusou os destinatários")
    except ssl.SSLError:
        raise SendError("O certificado do servidor de e-mail não é válido")
    except (OSError, smtplib.SMTPException) as exc:
        raise SendError(f"Falha ao falar com o servidor de e-mail ({type(exc).__name__})")
    if refused:
        raise SendError(f"Destinatários recusados: {', '.join(refused)}")


def send(channel: NotificationChannel, s: NotificationSettings, m: Message) -> None:
    c = config(channel)
    if channel.kind == "email":
        _mail(s, c["to"], m)
    else:
        _post(channel.kind, c, m)
