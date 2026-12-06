"""Vercel serverless Python API handler using BaseHTTPRequestHandler."""

from __future__ import annotations

import asyncio
import json
import sys
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.analyzer import PulseGuardAnalyzer
from backend.cerebras_client import CerebrasClient, CerebrasError
from backend.config import get_settings
from backend.scenarios import CALL_SCENARIOS, DECOY_PERSONAS, MESSAGE_PRESETS

_client = CerebrasClient()
_analyzer = PulseGuardAnalyzer(client=_client)


def _json_response(status: int, payload: Any) -> tuple[int, bytes]:
    return status, json.dumps(payload).encode("utf-8")


async def _dispatch_async(
    method: str,
    path: str,
    body: dict[str, Any],
    api_key: str | None,
) -> tuple[int, Any]:
    clean_path = path.rstrip("/") or "/"

    if method == "GET" and clean_path in {"/api/health", "/api"}:
        settings = get_settings()
        active_provider = (
            "cerebras"
            if settings.api_key
            else ("gemini" if settings.gemini_api_key else "demo")
        )
        return 200, {
            "status": "ok",
            "runtime": "vercel-python",
            "active_provider": active_provider,
            "has_env_api_key": bool(settings.api_key or settings.gemini_api_key),
            "default_text_model": (
                settings.default_gemini_model
                if active_provider == "gemini"
                else settings.default_text_model
            ),
            "default_vision_model": (
                settings.default_gemini_model
                if active_provider == "gemini"
                else settings.default_vision_model
            ),
        }

    if method == "GET" and clean_path == "/api/scenarios":
        return 200, {
            "call_scenarios": CALL_SCENARIOS,
            "message_presets": MESSAGE_PRESETS,
            "decoy_personas": [
                {"id": pid, "name": p["name"], "tagline": p["tagline"]}
                for pid, p in DECOY_PERSONAS.items()
            ],
        }

    if method == "POST" and clean_path == "/api/models/sync":
        try:
            info = await _client.list_models(api_key=api_key)
            return 200, {"ok": True, **info}
        except CerebrasError as exc:
            return 400, {"ok": False, "error": str(exc)}

    if method == "POST" and clean_path == "/api/call/analyze":
        transcript = body.get("transcript") or []
        if not isinstance(transcript, list) or not transcript:
            return 422, {"error": "transcript must be a non-empty list"}
        res = await _analyzer.analyze_call(
            transcript,
            api_key=api_key,
            model=body.get("model"),
            language=str(body.get("language") or "english"),
        )
        return 200, res

    if method == "POST" and clean_path == "/api/call/frame":
        image_data_url = str(body.get("image_data_url") or "")
        if len(image_data_url) < 20:
            return 422, {"error": "Invalid image_data_url"}
        res = await _analyzer.analyze_frame(
            image_data_url,
            str(body.get("context_text") or ""),
            api_key=api_key,
            vision_model=body.get("vision_model"),
            language=str(body.get("language") or "english"),
        )
        return 200, res

    if method == "POST" and clean_path == "/api/call/audio":
        audio_data_url = str(body.get("audio_data_url") or "")
        if len(audio_data_url) < 20:
            return 422, {"error": "Invalid audio_data_url"}
        res = await _analyzer.transcribe_audio(
            audio_data_url,
            api_key=api_key,
            model=body.get("model"),
        )
        return 200, res

    if method == "POST" and clean_path == "/api/xray/analyze":
        text = str(body.get("text") or "")
        image_data_url = body.get("image_data_url")
        if not text.strip() and not image_data_url:
            return 400, {"error": "Provide message/URL text or an image screenshot."}
        res = await _analyzer.analyze_xray(
            text,
            image_data_url=image_data_url,
            trace_network=bool(body.get("trace_network", False)),
            api_key=api_key,
            text_model=body.get("text_model"),
            vision_model=body.get("vision_model"),
            language=str(body.get("language") or "english"),
        )
        return 200, res

    if method == "POST" and clean_path == "/api/decoy/reply":
        history = body.get("history") or []
        if not isinstance(history, list) or not history:
            return 422, {"error": "history must be a non-empty list"}
        res = await _analyzer.decoy_respond(
            str(body.get("persona_id") or "sharma_uncle"),
            history,
            api_key=api_key,
            model=body.get("model"),
            language=str(body.get("language") or "english"),
        )
        return 200, res

    return 404, {"error": f"Unknown route: {method} {clean_path}"}


def handle_api_request(
    method: str,
    raw_path: str,
    raw_body: bytes,
    headers: dict[str, str],
) -> tuple[int, bytes]:
    """Synchronously dispatch an API request for Vercel BaseHTTPRequestHandler."""
    parsed_url = urlparse(raw_path)
    query_params = parse_qs(parsed_url.query)
    route_override = query_params.get("route", [None])[0]
    path = route_override if route_override else parsed_url.path
    api_key = next(
        (v for k, v in headers.items() if k.lower() == "x-cerebras-api-key"),
        None,
    )

    parsed_body: dict[str, Any] = {}
    if raw_body:
        try:
            loaded = json.loads(raw_body.decode("utf-8"))
            if isinstance(loaded, dict):
                parsed_body = loaded
        except Exception:
            return _json_response(400, {"error": "Invalid JSON body"})

    try:
        status, payload = asyncio.run(_dispatch_async(method, path, parsed_body, api_key))
        return _json_response(status, payload)
    except CerebrasError as exc:
        return _json_response(502, {"error": str(exc)})
    except Exception as exc:
        return _json_response(500, {"error": f"{type(exc).__name__}: {exc}"})


class handler(BaseHTTPRequestHandler):
    """Vercel serverless Python HTTP entrypoint."""

    def _send_cors_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Cerebras-Api-Key")

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._send_cors_headers()
        self.end_headers()

    def do_GET(self) -> None:
        status, body = handle_api_request("GET", self.path, b"", dict(self.headers))
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self._send_cors_headers()
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        raw_body = self.rfile.read(length) if length > 0 else b""
        status, body = handle_api_request("POST", self.path, raw_body, dict(self.headers))
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self._send_cors_headers()
        self.end_headers()
        self.wfile.write(body)
