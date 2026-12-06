"""Async Cerebras & Gemini Inference API client with telemetry and robust JSON parsing."""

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

GEMINI_MODEL_PREFERENCE = (
    "gemini-3.5-flash-lite",
    "gemini-flash-latest",
    "gemini-3.5-flash",
    "gemini-3.8-flash",
)


@dataclass
class InferenceResult:
    """Normalized response + latency/throughput telemetry."""

    content: str
    model: str
    latency_ms: float
    completion_tokens: int
    prompt_tokens: int
    tokens_per_sec: float
    mode: str = "live_cerebras"


class CerebrasError(RuntimeError):
    """Raised when the inference API returns an error or invalid response."""


def detect_provider(api_key: str) -> str:
    """Detect API provider ('gemini' or 'cerebras') from key format."""
    cleaned = api_key.strip()
    if cleaned.startswith(("AIza", "AQ.")):
        return "gemini"
    return "cerebras"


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
            if any(tag in model_id.lower() for tag in ("qwen-3.8", "gemma-4", "vision", "vl", "kimi", "gemini")):
                vision_model = model_id
                break
    if not vision_model:
        vision_model = text_model

    return {"text_model": text_model, "vision_model": vision_model}


def _openai_messages_to_gemini(messages: list[dict[str, Any]]) -> tuple[str | None, list[dict[str, Any]]]:
    """Convert OpenAI chat messages (with optional data-URI images) into Gemini REST payload."""
    system_parts: list[str] = []
    contents: list[dict[str, Any]] = []

    for msg in messages:
        role = msg.get("role", "user")
        content = msg.get("content", "")

        if role == "system":
            if isinstance(content, str):
                system_parts.append(content)
            continue

        gemini_role = "model" if role == "assistant" else "user"
        parts: list[dict[str, Any]] = []

        if isinstance(content, str):
            parts.append({"text": content})
        elif isinstance(content, list):
            for item in content:
                if not isinstance(item, dict):
                    continue
                if item.get("type") == "text":
                    parts.append({"text": str(item.get("text", ""))})
                elif item.get("type") == "image_url":
                    url = str((item.get("image_url") or {}).get("url", ""))
                    match = re.match(r"^data:([^;,]+)(?:;[^,]*)?;base64,(.+)$", url, flags=re.DOTALL)
                    if match:
                        parts.append({
                            "inlineData": {
                                "mimeType": match.group(1),
                                "data": match.group(2),
                            }
                        })

        if parts:
            contents.append({"role": gemini_role, "parts": parts})

    system_text = "\n".join(system_parts).strip() or None
    return system_text, contents


class CerebrasClient:
    """Lightweight async client supporting Cerebras (primary) and Gemini (fallback)."""

    def __init__(self, timeout_seconds: float = 25.0) -> None:
        self._timeout = timeout_seconds

    def resolve_key_and_provider(self, override_key: str | None = None) -> tuple[str, str]:
        """Resolve (api_key, provider) from request override or environment."""
        if override_key and override_key.strip():
            key = override_key.strip()
            return key, detect_provider(key)
        settings = get_settings()
        if settings.api_key:
            return settings.api_key, detect_provider(settings.api_key)
        if settings.gemini_api_key:
            return settings.gemini_api_key, "gemini"
        return "", "cerebras"

    def resolve_key(self, override_key: str | None = None) -> str:
        """Resolve active API key from request override or environment."""
        key, _ = self.resolve_key_and_provider(override_key)
        return key

    async def list_models(self, api_key: str | None = None) -> dict[str, Any]:
        """Query provider models endpoint to validate API key and return available models."""
        settings = get_settings()
        key, provider = self.resolve_key_and_provider(api_key)
        if not key:
            raise CerebrasError("Missing API key (Cerebras or Gemini).")

        if provider == "gemini":
            return await self._list_gemini_models(key, settings.gemini_base_url, settings.default_gemini_model)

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
            "provider": "cerebras",
            "models": models,
            "recommended_text_model": picked["text_model"],
            "recommended_vision_model": picked["vision_model"],
        }

    async def _list_gemini_models(self, key: str, base_url: str, default_model: str) -> dict[str, Any]:
        url = f"{base_url}/models"
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.get(url, headers={"x-goog-api-key": key})

        if resp.status_code >= 400:
            raise CerebrasError(f"Gemini /models failed ({resp.status_code}): {resp.text[:240]}")

        payload = resp.json()
        models = [
            m["name"].replace("models/", "", 1)
            for m in payload.get("models", [])
            if isinstance(m, dict)
            and "name" in m
            and "generateContent" in (m.get("supportedGenerationMethods") or [])
            and "gemini" in m["name"].lower()
            and not any(skip in m["name"].lower() for skip in ("tts", "image", "transcribe", "robotics", "computer-use", "banana"))
        ]
        chosen = default_model if default_model in models else ""
        if not chosen:
            for cand in GEMINI_MODEL_PREFERENCE:
                if cand in models:
                    chosen = cand
                    break
        if not chosen:
            chosen = models[0] if models else default_model

        return {
            "provider": "gemini",
            "models": models or [default_model],
            "recommended_text_model": chosen,
            "recommended_vision_model": chosen,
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
        """Run a chat completion against Cerebras or Gemini and compute telemetry."""
        settings = get_settings()
        key, provider = self.resolve_key_and_provider(api_key)
        if not key:
            raise CerebrasError("Missing API key.")

        if provider == "gemini":
            chosen_gemini = model.strip() if (model and "gemini" in model.lower()) else settings.default_gemini_model
            return await self._gemini_chat_completion(
                messages,
                key=key,
                base_url=settings.gemini_base_url,
                model=chosen_gemini,
                temperature=temperature,
                max_tokens=max_tokens,
                json_mode=json_mode,
            )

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

    async def _gemini_chat_completion(
        self,
        messages: list[dict[str, Any]],
        *,
        key: str,
        base_url: str,
        model: str,
        temperature: float,
        max_tokens: int,
        json_mode: bool,
    ) -> InferenceResult:
        system_text, contents = _openai_messages_to_gemini(messages)
        url = f"{base_url}/models/{model}:generateContent"

        gen_config: dict[str, Any] = {
            "temperature": temperature,
            "maxOutputTokens": max_tokens,
        }
        if json_mode:
            gen_config["responseMimeType"] = "application/json"

        body: dict[str, Any] = {
            "contents": contents,
            "generationConfig": gen_config,
        }
        if system_text:
            body["systemInstruction"] = {"parts": [{"text": system_text}]}

        t0 = time.perf_counter()
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(
                url,
                headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                json=body,
            )
        elapsed_s = max(time.perf_counter() - t0, 0.001)

        if resp.status_code >= 400:
            raise CerebrasError(f"Gemini inference error ({resp.status_code}): {resp.text[:300]}")

        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            raise CerebrasError("Gemini returned empty candidates.")

        parts = (candidates[0].get("content") or {}).get("parts") or []
        content = "".join(
            str(p.get("text", ""))
            for p in parts
            if isinstance(p, dict) and not p.get("thought")
        )

        usage = data.get("usageMetadata") or {}
        completion_tokens = int(usage.get("candidatesTokenCount") or max(len(content.split()) * 1.3, 1))
        prompt_tokens = int(usage.get("promptTokenCount") or 0)

        return InferenceResult(
            content=content,
            model=model,
            latency_ms=round(elapsed_s * 1000.0, 1),
            completion_tokens=completion_tokens,
            prompt_tokens=prompt_tokens,
            tokens_per_sec=round(completion_tokens / elapsed_s, 1),
            mode="live_gemini",
        )
