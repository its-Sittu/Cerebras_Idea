"""Async Cerebras Inference API client with telemetry and robust JSON parsing."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Any

import httpx

from backend.config import get_settings

TEXT_MODEL_PREFERENCE = (
    "gpt-oss-120b",
    "qwen-3.8-27b",
    "llama-3.3-70b",
    "llama3.1-8b",
)

VISION_MODEL_PREFERENCE = (
    "qwen-3.8-27b",
    "gemma-4-31b",
    "kimi-k3.1-pro",
    "kimi-k3",
    "kimi-k2.7-code",
)


@dataclass
class InferenceResult:
    """Normalized response + latency/throughput telemetry from Cerebras."""

    content: str
    model: str
    latency_ms: float
    completion_tokens: int
    prompt_tokens: int
    tokens_per_sec: float
    mode: str = "live_cerebras"


class CerebrasError(RuntimeError):
    """Raised when the Cerebras API returns an error or invalid response."""


def extract_json_object(raw_text: str) -> dict[str, Any]:
    """Extract a JSON object from raw LLM text, stripping markdown fences if needed."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)

    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
    if match:
        try:
            parsed = json.loads(match.group(0))
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

    raise CerebrasError("Model returned non-JSON output.")


def pick_best_models(available_ids: list[str], preferred_text: str, preferred_vision: str) -> dict[str, str]:
    """Select the best available text and vision model IDs from /v1/models."""
    if not available_ids:
        return {"text_model": preferred_text, "vision_model": preferred_vision}

    available_set = set(available_ids)

    text_model = preferred_text if preferred_text in available_set else ""
    if not text_model:
        for candidate in TEXT_MODEL_PREFERENCE:
            if candidate in available_set:
                text_model = candidate
                break
    if not text_model:
        text_model = available_ids[0]

    vision_model = preferred_vision if preferred_vision in available_set else ""
    if not vision_model:
        for candidate in VISION_MODEL_PREFERENCE:
            if candidate in available_set:
                vision_model = candidate
                break
    if not vision_model:
        for model_id in available_ids:
            if any(tag in model_id.lower() for tag in ("qwen-3.8", "gemma-4", "vision", "vl", "kimi")):
                vision_model = model_id
                break
    if not vision_model:
        vision_model = text_model

    return {"text_model": text_model, "vision_model": vision_model}


class CerebrasClient:
    """Lightweight async client for Cerebras OpenAI-compatible inference API."""

    def __init__(self, timeout_seconds: float = 25.0) -> None:
        self._timeout = timeout_seconds

    def resolve_key(self, override_key: str | None = None) -> str:
        """Resolve Cerebras API key from request override or environment."""
        if override_key and override_key.strip():
            return override_key.strip()
        return get_settings().api_key

    async def list_models(self, api_key: str | None = None) -> dict[str, Any]:
        """Query /v1/models to validate API key and return available models."""
        settings = get_settings()
        key = self.resolve_key(api_key)
        if not key:
            raise CerebrasError("Missing Cerebras API key.")

        url = f"{settings.base_url}/models"
        headers = {"Authorization": f"Bearer {key}"}

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.get(url, headers=headers)

        if resp.status_code >= 400:
            raise CerebrasError(f"Cerebras /models failed ({resp.status_code}): {resp.text[:240]}")

        payload = resp.json()
        models = [item["id"] for item in payload.get("data", []) if isinstance(item, dict) and "id" in item]
        picked = pick_best_models(models, settings.default_text_model, settings.default_vision_model)
        return {
            "models": models,
            "recommended_text_model": picked["text_model"],
            "recommended_vision_model": picked["vision_model"],
        }

    async def chat_completion(
        self,
        messages: list[dict[str, Any]],
        *,
        api_key: str | None = None,
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 900,
        json_mode: bool = False,
    ) -> InferenceResult:
        """Run a chat completion against Cerebras and compute throughput telemetry."""
        settings = get_settings()
        key = self.resolve_key(api_key)
        if not key:
            raise CerebrasError("Missing Cerebras API key.")

        selected_model = (model or settings.default_text_model).strip()
        url = f"{settings.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }

        body: dict[str, Any] = {
            "model": selected_model,
            "messages": messages,
            "temperature": temperature,
            "max_completion_tokens": max_tokens,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}

        t0 = time.perf_counter()
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(url, headers=headers, json=body)

            # Fallback cleanly if response_format is unsupported by a specific model
            if resp.status_code == 400 and json_mode and "response_format" in resp.text.lower():
                body.pop("response_format", None)
                t0 = time.perf_counter()
                resp = await client.post(url, headers=headers, json=body)

        elapsed_s = max(time.perf_counter() - t0, 0.001)

        if resp.status_code >= 400:
            raise CerebrasError(f"Cerebras inference error ({resp.status_code}): {resp.text[:300]}")

        data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            raise CerebrasError("Cerebras returned empty choices.")

        content = choices[0].get("message", {}).get("content", "")
        if isinstance(content, list):
            content = "".join(part.get("text", "") for part in content if isinstance(part, dict))

        usage = data.get("usage") or {}
        completion_tokens = int(usage.get("completion_tokens") or max(len(str(content).split()) * 1.3, 1))
        prompt_tokens = int(usage.get("prompt_tokens") or 0)

        time_info = data.get("time_info") or {}
        completion_time = float(time_info.get("completion_time") or 0.0)
        total_time = float(time_info.get("total_time") or 0.0)

        effective_gen_time = completion_time if completion_time > 0 else elapsed_s
        latency_ms = round((total_time * 1000.0) if total_time > 0 else (elapsed_s * 1000.0), 1)
        tokens_per_sec = round(completion_tokens / max(effective_gen_time, 0.001), 1)

        return InferenceResult(
            content=str(content),
            model=data.get("model", selected_model),
            latency_ms=latency_ms,
            completion_tokens=completion_tokens,
            prompt_tokens=prompt_tokens,
            tokens_per_sec=tokens_per_sec,
            mode="live_cerebras",
        )
