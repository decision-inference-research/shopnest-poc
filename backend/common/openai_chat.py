"""Minimal OpenAI Chat Completions client that returns schema-constrained JSON.

Uses httpx directly so tests can inject a fake transport (httpx.MockTransport)
and never touch the network.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Optional, Protocol

import httpx

from .envelope import ProviderError
from .http_errors import post_json


@dataclass(frozen=True)
class ModelReply:
    content: dict
    model: str  # actual model/version reported by the provider


class JsonChatModel(Protocol):
    provider_id: str

    def complete_json(
        self,
        *,
        system: str,
        user: str,
        schema_name: str,
        schema: dict,
        temperature: float,
        max_tokens: int,
    ) -> ModelReply: ...


class OpenAIChatModel:
    provider_id = "openai"

    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        base_url: str = "https://api.openai.com/v1",
        timeout: float = 30.0,
        transport: Optional[httpx.BaseTransport] = None,
    ):
        if not api_key:
            raise ValueError("OpenAI API key is required")
        self.model = model
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self._client = httpx.Client(timeout=timeout, transport=transport)

    def complete_json(
        self,
        *,
        system: str,
        user: str,
        schema_name: str,
        schema: dict,
        temperature: float,
        max_tokens: int,
    ) -> ModelReply:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": temperature,
            "max_completion_tokens": max_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "strict": True, "schema": schema},
            },
        }
        body = post_json(self._client, self._url, headers=self._headers, payload=payload, provider="openai")

        try:
            choice = body["choices"][0]
            message = choice["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError("provider_malformed_output", "openai response has no choices[0].message") from exc

        if message.get("refusal"):
            raise ProviderError("model_refusal", f"model refused: {message['refusal']}", refused=True)
        if choice.get("finish_reason") == "length":
            raise ProviderError("provider_truncated_output", "model output hit the token limit before finishing")

        raw = message.get("content")
        if not isinstance(raw, str) or not raw.strip():
            raise ProviderError("provider_malformed_output", "model returned empty content")
        try:
            content = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ProviderError("provider_malformed_output", "model content is not valid JSON") from exc
        if not isinstance(content, dict):
            raise ProviderError("provider_malformed_output", "model content is not a JSON object")

        return ModelReply(content=content, model=str(body.get("model") or self.model))
