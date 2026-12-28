"""The AI services. Each one keeps the conversation in its own format and
answers with a Turn. They only take Masked text."""

import json
from dataclasses import dataclass, field
from typing import Any, NamedTuple, Optional

import anthropic
import httpx

from app.ai.masking import Masked

MAX_OUTPUT = 16_000


class ProviderError(Exception):
    """What to tell the person about a call that failed."""


class Call(NamedTuple):
    id: str
    name: str
    arguments: Any


class Tool(NamedTuple):
    name: str
    description: str
    schema: dict


@dataclass
class Turn:
    text: str = ""
    calls: list[Call] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0


def _only_masked(*texts: str) -> None:
    if not all(isinstance(t, Masked) for t in texts):
        raise TypeError("text that was not masked")


def _status_error(status: int) -> ProviderError:
    return ProviderError({
        400: "O serviço de IA recusou o pedido. Confira o nome do modelo.",
        401: "Chave de API inválida.",
        402: "A conta no serviço de IA está sem créditos.",
        403: "A chave de API não tem permissão para usar este modelo.",
        404: "Modelo não encontrado no serviço de IA.",
        429: "Limite de uso do serviço de IA atingido. Tente de novo mais tarde.",
    }.get(status, f"O serviço de IA falhou (código {status}). Tente de novo mais tarde."))


def _arguments(raw: Any) -> Any:
    if not isinstance(raw, str):
        return raw
    try:
        return json.loads(raw or "{}")
    except ValueError:
        return None  # the query answers that it did not understand


class Chat:
    """One conversation with a service."""

    url = ""

    def __init__(self, key: str, model: str, system: str, tools: list[Tool]):
        self.key, self.model, self.system, self.tools = key, model, system, tools
        self.messages: list[Any] = []

    def user(self, text: Masked) -> None:
        _only_masked(text)
        self.messages.append({"role": "user", "content": str(text)})

    def assistant(self, text: Masked) -> None:
        _only_masked(text)
        self.messages.append({"role": "assistant", "content": str(text)})

    def results(self, answers: list[tuple[Call, Masked]]) -> None:
        raise NotImplementedError

    def turn(self, timeout: float) -> Turn:
        raise NotImplementedError

    def _post(self, body: dict, timeout: float) -> dict:
        try:
            res = httpx.post(self.url, json=body, headers={"Authorization": f"Bearer {self.key}"}, timeout=httpx.Timeout(timeout, connect=15), follow_redirects=False)
        except httpx.TimeoutException:
            raise ProviderError("O serviço de IA demorou demais para responder.")
        except httpx.HTTPError:
            raise ProviderError("Não foi possível conectar ao serviço de IA. Confira se o servidor tem acesso à internet.")
        except UnicodeEncodeError:
            raise ProviderError("Chave de API inválida.")
        # The body of an error may repeat what was sent, so it is not shown nor logged.
        if res.status_code != 200:
            raise _status_error(res.status_code)
        try:
            data = res.json()
        except ValueError:
            data = None
        if not isinstance(data, dict):
            raise ProviderError("O serviço de IA respondeu em um formato inesperado.")
        return data


class Claude(Chat):
    url = "https://api.anthropic.com"
    # A request declined by the safety filter is tried again, by the service, with another model.
    FALLBACK = ("claude-opus-5-5", "claude-opus-5-6", "claude-sonnet-5-5", "claude-sonnet-5-6", "claude-fable-5-1", "claude-fable-5-2")

    def results(self, answers):
        _only_masked(*(a for _, a in answers))
        self.messages.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": c.id, "content": str(a)} for c, a in answers]})

    def turn(self, timeout):
        extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"} if self.model in self.FALLBACK else {}
        try:
            with anthropic.Anthropic(api_key=self.key, base_url=self.url, timeout=timeout, max_retries=0) as client:
                reply = client.beta.messages.create(
                    model=self.model,
                    max_tokens=MAX_OUTPUT,
                    system=self.system,
                    messages=self.messages,
                    tools=[{"name": t.name, "description": t.description, "input_schema": t.schema} for t in self.tools],
                    cache_control={"type": "ephemeral"},
                    **extra,
                )
        except anthropic.APITimeoutError:
            raise ProviderError("O serviço de IA demorou demais para responder.")
        except anthropic.APIConnectionError:
            raise ProviderError("Não foi possível conectar ao serviço de IA. Confira se o servidor tem acesso à internet.")
        except anthropic.APIStatusError as exc:
            raise _status_error(exc.status_code)
        except (anthropic.AnthropicError, UnicodeEncodeError):
            raise ProviderError("O serviço de IA não aceitou o pedido. Confira a chave e o modelo.")
        if reply.stop_reason == "refusal":
            raise ProviderError("O serviço de IA recusou esta pergunta.")
        self.messages.append({"role": "assistant", "content": reply.content})
        calls = [Call(b.id, b.name, b.input) for b in reply.content if b.type == "tool_use"] if reply.stop_reason == "tool_use" else []
        used = reply.usage
        read = used.input_tokens + (used.cache_read_input_tokens or 0) + (used.cache_creation_input_tokens or 0)
        return Turn("".join(b.text for b in reply.content if b.type == "text"), calls, read, used.output_tokens)


class OpenAI(Chat):
    """Responses API, asking not to keep the conversation there."""

    url = "https://api.openai.com/v1/responses"

    def results(self, answers):
        _only_masked(*(a for _, a in answers))
        self.messages += [{"type": "function_call_output", "call_id": c.id, "output": str(a)} for c, a in answers]

    def turn(self, timeout):
        body = {
            "model": self.model, "instructions": self.system, "input": self.messages, "store": False, "max_output_tokens": MAX_OUTPUT * 2,
            "tools": [{"type": "function", "name": t.name, "description": t.description, "parameters": t.schema, "strict": False} for t in self.tools],
        }
        data = self._post(body, timeout)
        turn = Turn(input_tokens=(data.get("usage") or {}).get("input_tokens") or 0, output_tokens=(data.get("usage") or {}).get("output_tokens") or 0)
        for item in data.get("output") or []:
            self.messages.append(item)
            if item.get("type") == "function_call" and data.get("status") != "incomplete":
                turn.calls.append(Call(item["call_id"], item["name"], _arguments(item.get("arguments"))))
            elif item.get("type") == "message":
                turn.text += "".join(p.get("text") or "" for p in item.get("content") or [] if p.get("type") == "output_text")
        return turn


class _Completions(Chat):
    """The chat/completions format, that more than one service speaks."""

    extra: dict = {}

    def results(self, answers):
        _only_masked(*(a for _, a in answers))
        self.messages += [{"role": "tool", "tool_call_id": c.id, "content": str(a)} for c, a in answers]

    def turn(self, timeout):
        body = {"model": self.model, "messages": [{"role": "system", "content": self.system}, *self.messages], "max_tokens": MAX_OUTPUT, **self.extra}
        if self.tools:
            body["tools"] = [{"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.schema}} for t in self.tools]
        data = self._post(body, timeout)
        if data.get("error"):
            code = data["error"].get("code") if isinstance(data["error"], dict) else None
            raise _status_error(code if isinstance(code, int) else 502)
        choice = (data.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        # Back exactly as it came: Gemini puts a signature of its own in the calls.
        self.messages.append(message)
        used = data.get("usage") or {}
        calls = [Call(c["id"], c["function"]["name"], _arguments(c["function"].get("arguments"))) for c in message.get("tool_calls") or []]
        return Turn(message.get("content") or "", calls if choice.get("finish_reason") != "length" else [], used.get("prompt_tokens") or 0, used.get("completion_tokens") or 0)


class Gemini(_Completions):
    url = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"


class OpenRouter(_Completions):
    url = "https://openrouter.ai/api/v1/chat/completions"
    # Only through companies that do not keep the text to train their models.
    extra = {"provider": {"data_collection": "deny"}}


class Provider(NamedTuple):
    label: str
    chat: type[Chat]
    model: str  # suggested
    key_url: str


PROVIDERS: dict[str, Provider] = {
    "claude": Provider("Claude (Anthropic)", Claude, "claude-opus-5-6", "https://platform.claude.com/settings/keys"),
    "gemini": Provider("Gemini (Google)", Gemini, "gemini-3.6-flash", "https://aistudio.google.com/apikey"),
    "openai": Provider("GPT (OpenAI)", OpenAI, "gpt-6.2-sol", "https://platform.openai.com/api-keys"),
    "openrouter": Provider("OpenRouter", OpenRouter, "anthropic/claude-opus-5.6", "https://openrouter.ai/settings/keys"),
}


def open_chat(kind: str, key: str, model: str, system: str, tools: Optional[list[Tool]] = None) -> Chat:
    return PROVIDERS[kind].chat(key, model, system, tools or [])
