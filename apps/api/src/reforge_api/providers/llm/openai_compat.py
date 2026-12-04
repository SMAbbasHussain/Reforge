"""Any OpenAI-compatible endpoint (Gemini OpenAI-compat, OpenRouter, AI/ML API, OpenAI)."""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any

import httpx
from reforge_observability import get_logger

from reforge_api.providers.llm.base import LLMProviderError
from reforge_api.settings import Settings

log = get_logger(__name__)

_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)
_RETRYABLE_STATUS_CODES = {429, 502, 503, 504}


def _escape_raw_control_chars(text: str) -> str:
    """Escape literal newlines/tabs inside JSON string literals.

    Reasoning models asked to return a large HTML document inside a JSON
    string frequently emit raw newlines instead of ``\\n`` escape sequences,
    which is invalid JSON. Walk the text tracking string state and escape any
    raw control character found inside a string literal.
    """
    out: list[str] = []
    in_string = False
    escaped = False
    for ch in text:
        if in_string:
            if escaped:
                out.append(ch)
                escaped = False
                continue
            if ch == "\\":
                out.append(ch)
                escaped = True
                continue
            if ch == '"':
                in_string = False
                out.append(ch)
                continue
            if ch == "\n":
                out.append("\\n")
                continue
            if ch == "\r":
                out.append("\\r")
                continue
            if ch == "\t":
                out.append("\\t")
                continue
            out.append(ch)
        else:
            if ch == '"':
                in_string = True
            out.append(ch)
    return "".join(out)


def extract_json_object(raw: str) -> dict[str, Any]:
    """Parse a JSON object from model output, tolerating markdown code fences."""
    text = (raw or "").strip()
    if not text:
        raise ValueError("empty response")

    candidates = [text]
    for match in _FENCE_RE.finditer(text):
        fenced = match.group(1).strip()
        if fenced:
            candidates.append(fenced)

    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start : end + 1])

    candidates.extend(_escape_raw_control_chars(candidate) for candidate in list(candidates))

    last_error: Exception | None = None
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
            last_error = ValueError("response is not a JSON object")
        except json.JSONDecodeError as exc:
            last_error = exc
    raise last_error or ValueError("response did not contain a valid JSON object")


class OpenAICompatibleProvider:
    name = "openai_compatible"

    def __init__(
        self,
        settings: Settings,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        extra_headers: dict[str, str] | None = None,
        model_overrides: dict[str, str] | None = None,
        fallback_models: list[str] | None = None,
        max_retries: int | None = None,
        provider_name: str | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        resolved_key = api_key if api_key is not None else settings.llm_api_key
        resolved_url = (base_url or settings.llm_base_url).rstrip("/")
        if not resolved_key:
            raise LLMProviderError(
                "LLM_API_KEY is not configured; set it in .env or use LLM_PROVIDER=fake"
            )
        if provider_name:
            self.name = provider_name
        self._settings = settings
        self._model_overrides = dict(model_overrides or {})
        self._fallback_models = list(fallback_models or [])
        self._unavailable_models: set[str] = set()
        self._max_retries = (
            max(0, max_retries) if max_retries is not None else max(0, settings.llm_max_retries)
        )
        headers = {
            "Authorization": f"Bearer {resolved_key}",
            "Content-Type": "application/json",
            **(extra_headers or {}),
        }
        self._client = client or httpx.AsyncClient(
            base_url=resolved_url,
            headers=headers,
            timeout=settings.llm_timeout_seconds,
        )

    def _model(self, task: str) -> str:
        return self._model_overrides.get(task) or self._settings.model_for_task(task)

    def _candidate_models(self, task: str) -> list[str]:
        primary = self._model(task)
        models = [primary]
        for fallback in self._fallback_models:
            if fallback and fallback not in models:
                models.append(fallback)
        available = [m for m in models if m not in self._unavailable_models]
        return available or models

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
        if self._settings.llm_disable_thinking:
            payload["chat_template_kwargs"] = {"enable_thinking": False}
        content = await self._chat(payload, task=task)
        try:
            return extract_json_object(content)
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
                },
                task=task,
            )
            try:
                return extract_json_object(repaired)
            except (ValueError, json.JSONDecodeError) as exc:
                raise LLMProviderError(
                    "model returned invalid JSON after one repair attempt",
                    details={"task": task},
                ) from exc

    async def _chat(self, payload: dict[str, Any], *, task: str = "") -> str:
        models = self._candidate_models(task) if task else [str(payload.get("model") or "")]
        last_error: LLMProviderError | None = None

        for idx, model_name in enumerate(models):
            request_payload = {**payload, "model": model_name}
            has_more_models = idx < len(models) - 1
            model_max_retries = min(self._max_retries, 1) if has_more_models else self._max_retries
            attempt = 0
            while attempt <= model_max_retries:
                try:
                    response = await self._client.post("/chat/completions", json=request_payload)
                except httpx.HTTPError as exc:
                    last_error = LLMProviderError(f"LLM request failed: {exc}")
                    if attempt < model_max_retries:
                        await asyncio.sleep(0.25 * (2**attempt))
                        attempt += 1
                        continue
                    break

                if response.status_code == 400 and "response_format" in request_payload:
                    body_lower = response.text.lower()
                    if "response_format" in body_lower or "json_object" in body_lower:
                        request_payload = {
                            k: v for k, v in request_payload.items() if k != "response_format"
                        }
                        # Retry immediately without consuming a transient-error retry slot.
                        continue

                if response.status_code in _RETRYABLE_STATUS_CODES:
                    last_error = LLMProviderError(
                        f"LLM provider returned HTTP {response.status_code}",
                        details={"body": response.text[:500], "model": model_name},
                    )
                    if attempt < model_max_retries:
                        retry_after = response.headers.get("retry-after", "").strip()
                        delay = 0.5 * (2**attempt)
                        if retry_after.isdigit():
                            delay = min(5.0, max(delay, float(retry_after)))
                        await asyncio.sleep(delay)
                        attempt += 1
                        continue
                    break

                if response.status_code == 404 and has_more_models:
                    self._unavailable_models.add(model_name)
                    last_error = LLMProviderError(
                        f"LLM model {model_name} not found (HTTP 404)",
                        details={"body": response.text[:500], "model": model_name},
                    )
                    break

                if response.status_code >= 400:
                    raise LLMProviderError(
                        f"LLM provider returned HTTP {response.status_code}",
                        details={"body": response.text[:500], "model": model_name},
                    )

                data = response.json()
                try:
                    message = data["choices"][0]["message"]
                    content = message["content"]
                except (KeyError, IndexError, TypeError) as exc:
                    raise LLMProviderError("unexpected LLM response shape") from exc
                finish_reason = (
                    data.get("choices", [{}])[0].get("finish_reason") or ""
                )
                if not (content or "").strip():
                    reasoning = str(message.get("reasoning_content") or "").strip()
                    if reasoning:
                        # A reasoning model consumed the whole budget thinking
                        # without emitting the final answer — retry rather than
                        # treating the reasoning text as the answer.
                        last_error = LLMProviderError(
                            "LLM returned reasoning without final content"
                            + (" (truncated)" if finish_reason == "length" else ""),
                            details={"model": model_name},
                        )
                        if attempt < model_max_retries:
                            attempt += 1
                            continue
                        break
                if finish_reason == "length" and (content or "").strip():
                    # The output budget ran out mid-response: for JSON tasks the
                    # result is truncated (e.g. a server.mjs cut mid-handler).
                    # Retry once — a fresh attempt usually fits — instead of
                    # silently returning a truncated artifact.
                    last_error = LLMProviderError(
                        "LLM response truncated (finish_reason=length)",
                        details={"model": model_name, "task": task},
                    )
                    if attempt < model_max_retries:
                        attempt += 1
                        continue
                    break
                log.info(
                    "llm_call",
                    provider=self.name,
                    model=model_name,
                    task=task or model_name,
                    prompt_tokens=data.get("usage", {}).get("prompt_tokens"),
                    completion_tokens=data.get("usage", {}).get("completion_tokens"),
                )
                return content or ""

        raise last_error or LLMProviderError("LLM request failed across all candidate models")

    async def embed(self, texts: list[str], *, task: str = "embedding") -> list[list[float]]:
        if not texts:
            return []
        model_name = self._model(task)
        last_error: LLMProviderError | None = None
        for attempt in range(self._max_retries + 1):
            try:
                response = await self._client.post(
                    "/embeddings", json={"model": model_name, "input": texts}
                )
            except httpx.HTTPError as exc:
                last_error = LLMProviderError(f"embedding request failed: {exc}")
                if attempt < self._max_retries:
                    await asyncio.sleep(0.25 * (2**attempt))
                    continue
                raise last_error from exc
            if response.status_code in _RETRYABLE_STATUS_CODES and attempt < self._max_retries:
                last_error = LLMProviderError(
                    f"embedding provider returned HTTP {response.status_code}",
                    details={"body": response.text[:500]},
                )
                await asyncio.sleep(0.35 * (2**attempt))
                continue
            if response.status_code >= 400:
                raise LLMProviderError(
                    f"embedding provider returned HTTP {response.status_code}",
                    details={"body": response.text[:500]},
                )
            data = response.json()
            rows = sorted(data.get("data", []), key=lambda row: row.get("index", 0))
            return [list(row["embedding"]) for row in rows]
        raise last_error or LLMProviderError("embedding request failed")

    async def aclose(self) -> None:
        await self._client.aclose()
