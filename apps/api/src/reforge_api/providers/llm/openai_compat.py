"""Any OpenAI-compatible endpoint (AI/ML API, OpenAI, local gateways)."""

from __future__ import annotations

import json
from typing import Any

import httpx
from reforge_observability import get_logger

from reforge_api.providers.llm.base import LLMProviderError
from reforge_api.settings import Settings

log = get_logger(__name__)


class OpenAICompatibleProvider:
    name = "openai_compatible"

    def __init__(self, settings: Settings) -> None:
        if not settings.llm_api_key:
            raise LLMProviderError(
                "LLM_API_KEY is not configured; set it in .env or use LLM_PROVIDER=fake"
            )
        self._settings = settings
        self._client = httpx.AsyncClient(
            base_url=settings.llm_base_url.rstrip("/"),
            headers={
                "Authorization": f"Bearer {settings.llm_api_key}",
                "Content-Type": "application/json",
            },
            timeout=settings.llm_timeout_seconds,
        )

    def _model(self, task: str) -> str:
        return self._settings.model_for_task(task)

    async def complete_json(
        self,
        *,
        task: str,
        system: str,
        user: str,
        schema_hint: dict[str, Any] | None = None,
        max_tokens: int = 4096,
    ) -> dict[str, Any]:
        schema_text = (
            "\nThe JSON object must conform to this JSON schema:\n"
            + json.dumps(schema_hint, indent=2)
            if schema_hint
            else ""
        )
        messages = [
            {
                "role": "system",
                "content": f"{system}{schema_text}\nRespond with a single JSON object and nothing else.",
            },
            {"role": "user", "content": user},
        ]
        payload: dict[str, Any] = {
            "model": self._model(task),
            "messages": messages,
            "temperature": 0.2,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
        }
        content = await self._chat(payload)
        try:
            parsed = json.loads(content)
            if not isinstance(parsed, dict):
                raise ValueError("response is not a JSON object")
            return parsed
        except (ValueError, json.JSONDecodeError):
            repaired = await self._chat(
                {
                    **payload,
                    "messages": [
                        *messages,
                        {"role": "assistant", "content": content},
                        {
                            "role": "user",
                            "content": "That was not valid JSON. Reply with the corrected JSON object only.",
                        },
                    ],
                }
            )
            try:
                parsed = json.loads(repaired)
            except json.JSONDecodeError as exc:
                raise LLMProviderError(
                    "model returned invalid JSON after one repair attempt",
                    details={"task": task},
                ) from exc
            if not isinstance(parsed, dict):
                raise LLMProviderError(
                    "model returned a non-object JSON payload", details={"task": task}
                ) from None
            return parsed

    async def _chat(self, payload: dict[str, Any]) -> str:
        try:
            response = await self._client.post("/chat/completions", json=payload)
        except httpx.HTTPError as exc:
            raise LLMProviderError(f"LLM request failed: {exc}") from exc
        if response.status_code >= 400:
            raise LLMProviderError(
                f"LLM provider returned HTTP {response.status_code}",
                details={"body": response.text[:500]},
            )
        data = response.json()
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMProviderError("unexpected LLM response shape") from exc
        log.info(
            "llm_call",
            task=payload.get("model"),
            prompt_tokens=data.get("usage", {}).get("prompt_tokens"),
            completion_tokens=data.get("usage", {}).get("completion_tokens"),
        )
        return content or ""

    async def embed(self, texts: list[str], *, task: str = "embedding") -> list[list[float]]:
        if not texts:
            return []
        try:
            response = await self._client.post(
                "/embeddings", json={"model": self._model(task), "input": texts}
            )
        except httpx.HTTPError as exc:
            raise LLMProviderError(f"embedding request failed: {exc}") from exc
        if response.status_code >= 400:
            raise LLMProviderError(
                f"embedding provider returned HTTP {response.status_code}",
                details={"body": response.text[:500]},
            )
        data = response.json()
        rows = sorted(data.get("data", []), key=lambda row: row.get("index", 0))
        return [list(row["embedding"]) for row in rows]

    async def aclose(self) -> None:
        await self._client.aclose()
