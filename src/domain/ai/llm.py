"""LLM access for Ollama (local) and OpenRouter, configured at call time."""

import json
import logging
import os
import re
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from src.domain import settings

_log = logging.getLogger("pwncortex.llm")
T = TypeVar("T", bound=BaseModel)

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"


class LLMError(Exception):
    """User-facing LLM failure (message is safe to show)."""


class LLMConfig(BaseModel):
    provider: str
    ollama_model: str
    openrouter_model: str
    openrouter_api_key: str | None = None
    timeout: float = 120.0
    offline: bool = False


def load_config(db: Session, **overrides) -> LLMConfig:
    cfg = LLMConfig(
        provider=(settings.get(db, "llm_provider") or "ollama").lower(),
        ollama_model=settings.get(db, "ollama_model") or "qwen2.5:3b",
        openrouter_model=settings.get(db, "openrouter_model") or "anthropic/claude-3.5-haiku",
        openrouter_api_key=settings.get(db, "openrouter_api_key"),
        timeout=float(settings.get(db, "llm_timeout") or 120),
        offline=settings.offline(db),
    )
    for k, v in overrides.items():
        if v not in (None, ""):
            setattr(cfg, k, v)
    return cfg


def ollama_base_url() -> str:
    return (os.environ.get("OLLAMA_BASE_URL") or "http://localhost:11434").rstrip("/")


def chat(cfg: LLMConfig, messages: list[dict], json_mode: bool = False) -> str:
    if cfg.provider == "openrouter":
        return _openrouter(cfg, messages, json_mode)
    return _ollama(cfg, messages, json_mode)


def _ollama(cfg: LLMConfig, messages: list[dict], json_mode: bool) -> str:
    payload = {"model": cfg.ollama_model, "messages": messages, "stream": False}
    if json_mode:
        payload["format"] = "json"
    try:
        r = httpx.post(f"{ollama_base_url()}/api/chat", json=payload, timeout=cfg.timeout)
    except httpx.ConnectError as exc:
        raise LLMError("Ollama inacessível. O container do Ollama está rodando (modo local)?") from exc
    except httpx.TimeoutException as exc:
        raise LLMError(f"O Ollama não respondeu em {int(cfg.timeout)} s. O modelo pode estar carregando.") from exc
    if r.status_code == 404:
        raise LLMError(f"Modelo '{cfg.ollama_model}' não encontrado no Ollama. Rode: ollama pull {cfg.ollama_model}")
    if r.status_code >= 400:
        raise LLMError(f"Ollama retornou erro {r.status_code}: {r.text[:200]}")
    data = r.json()
    return (data.get("message") or {}).get("content") or data.get("response") or ""


def _openrouter(cfg: LLMConfig, messages: list[dict], json_mode: bool) -> str:
    if cfg.offline:
        raise LLMError("Modo offline ativo: o OpenRouter está desabilitado. Use o Ollama.")
    if not cfg.openrouter_api_key:
        raise LLMError("Chave do OpenRouter não configurada.")
    payload: dict = {"model": cfg.openrouter_model, "messages": messages}
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    headers = {
        "Authorization": f"Bearer {cfg.openrouter_api_key}",
        "X-Title": "PwnCortex",
    }
    try:
        r = httpx.post(OPENROUTER_URL, json=payload, headers=headers, timeout=cfg.timeout)
    except httpx.TimeoutException as exc:
        raise LLMError(f"O OpenRouter não respondeu em {int(cfg.timeout)} s.") from exc
    except httpx.HTTPError as exc:
        raise LLMError(f"Falha de rede ao acessar o OpenRouter: {type(exc).__name__}") from exc
    if r.status_code >= 400:
        try:
            msg = (r.json().get("error") or {}).get("message") or r.text
        except ValueError:
            msg = r.text
        low = msg.lower()
        if r.status_code == 401:
            raise LLMError("OpenRouter: chave inválida ou expirada.")
        if r.status_code == 402:
            raise LLMError("OpenRouter: créditos insuficientes.")
        if r.status_code == 429:
            raise LLMError("OpenRouter: limite de requisições atingido. Tente de novo em instantes.")
        if r.status_code in (403, 404) and ("guardrail" in low or "data policy" in low or "restrictions" in low):
            raise LLMError(
                "OpenRouter bloqueou o pedido pelas regras de privacidade da conta. "
                "Ajuste em openrouter.ai/settings/privacy."
            )
        raise LLMError(f"OpenRouter retornou erro {r.status_code}: {msg[:200]}")
    try:
        return r.json()["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, ValueError) as exc:
        raise LLMError("Resposta inesperada do OpenRouter.") from exc


_FENCE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)


def _extract_json(text: str) -> str:
    m = _FENCE.search(text)
    if m:
        return m.group(1)
    start, end = text.find("{"), text.rfind("}")
    return text[start : end + 1] if start != -1 and end > start else text


def complete_json(cfg: LLMConfig, messages: list[dict], model: type[T], retries: int = 2) -> T:
    """Ask for JSON matching ``model``; retry with the validation error on failure."""
    msgs = list(messages)
    last_error = ""
    raw = ""
    for _ in range(retries + 1):
        raw = chat(cfg, msgs, json_mode=True)
        try:
            return model.model_validate(json.loads(_extract_json(raw)))
        except (ValueError, ValidationError) as exc:
            last_error = str(exc)[:500]
            msgs = msgs + [
                {"role": "assistant", "content": raw[:4000]},
                {
                    "role": "user",
                    "content": "A resposta não é um JSON válido para o esquema pedido. "
                    f"Erro: {last_error}. Responda apenas com o JSON corrigido.",
                },
            ]
    raise LLMError(
        "O modelo não produziu uma resposta estruturada válida. Tente um modelo maior (≥ 7B). "
        f"Resposta bruta: {raw[:300]}"
    )


def list_ollama_models() -> list[str]:
    try:
        r = httpx.get(f"{ollama_base_url()}/api/tags", timeout=5)
        r.raise_for_status()
        return sorted(m["name"] for m in r.json().get("models", []))
    except (httpx.HTTPError, ValueError, KeyError):
        return []
