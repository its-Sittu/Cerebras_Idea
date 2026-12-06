"""Starlette API and static frontend server for PulseGuard."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, ValidationError
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from backend.analyzer import PulseGuardAnalyzer
from backend.cerebras_client import CerebrasClient, CerebrasError
from backend.config import FRONTEND_DIR, get_settings
from backend.scenarios import CALL_SCENARIOS, DECOY_PERSONAS, MESSAGE_PRESETS

client = CerebrasClient()
analyzer = PulseGuardAnalyzer(client=client)


class TranscriptTurn(BaseModel):
    speaker: str = "Caller"
    text: str = Field(..., min_length=1, max_length=4000)


class CallAnalyzeRequest(BaseModel):
    transcript: list[TranscriptTurn] = Field(..., min_length=1)
    model: str | None = None
    language: str = "english"


class FrameAnalyzeRequest(BaseModel):
    image_data_url: str = Field(..., min_length=20)
    context_text: str = ""
    vision_model: str | None = None
    language: str = "english"


class AudioTranscribeRequest(BaseModel):
    audio_data_url: str = Field(..., min_length=20)
    model: str | None = None


class XRayAnalyzeRequest(BaseModel):
    text: str = ""
    image_data_url: str | None = None
    trace_network: bool = False
    text_model: str | None = None
    vision_model: str | None = None
    language: str = "english"


class DecoyMessage(BaseModel):
    role: str
    content: str = Field(..., min_length=1, max_length=4000)


class DecoyReplyRequest(BaseModel):
    persona_id: str = "sharma_uncle"
    history: list[DecoyMessage] = Field(..., min_length=1)
    model: str | None = None
    language: str = "english"


def _header_key(request: Request) -> str | None:
    return request.headers.get("x-cerebras-api-key")


async def _parse_json(request: Request, model_cls: type[BaseModel]) -> Any:
    raw = await request.json()
    return model_cls.model_validate(raw)


async def index_page(request: Request) -> Response:
    index_file = FRONTEND_DIR / "index.html"
    if not index_file.is_file():
        return JSONResponse({"error": "Frontend index.html not found in bundle", "dir": str(FRONTEND_DIR)}, status_code=404)
    return HTMLResponse(index_file.read_text(encoding="utf-8"), headers={"Cache-Control": "no-store"})


async def styles_asset(request: Request) -> Response:
    css_file = FRONTEND_DIR / "styles.css"
    if not css_file.is_file():
        return Response("/* not found */", status_code=404, media_type="text/css")
    return Response(css_file.read_text(encoding="utf-8"), media_type="text/css", headers={"Cache-Control": "no-store"})


async def app_js_asset(request: Request) -> Response:
    js_file = FRONTEND_DIR / "app.js"
    if not js_file.is_file():
        return Response("// not found", status_code=404, media_type="application/javascript")
    return Response(js_file.read_text(encoding="utf-8"), media_type="application/javascript", headers={"Cache-Control": "no-store"})


async def health(request: Request) -> JSONResponse:
    settings = get_settings()
    active_provider = (
        "cerebras"
        if settings.api_key
        else ("gemini" if settings.gemini_api_key else "demo")
    )
    return JSONResponse({
        "status": "ok",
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
    })


async def get_scenarios(request: Request) -> JSONResponse:
    return JSONResponse({
        "call_scenarios": CALL_SCENARIOS,
        "message_presets": MESSAGE_PRESETS,
        "decoy_personas": [
            {"id": pid, "name": p["name"], "tagline": p["tagline"]}
            for pid, p in DECOY_PERSONAS.items()
        ],
    })


async def sync_models(request: Request) -> JSONResponse:
    try:
        info = await client.list_models(api_key=_header_key(request))
        return JSONResponse({"ok": True, **info})
    except CerebrasError as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)


async def call_analyze(request: Request) -> JSONResponse:
    try:
        payload: CallAnalyzeRequest = await _parse_json(request, CallAnalyzeRequest)
        result = await analyzer.analyze_call(
            [t.model_dump() for t in payload.transcript],
            api_key=_header_key(request),
            model=payload.model,
            language=payload.language,
        )
        return JSONResponse(result)
    except ValidationError as exc:
        return JSONResponse({"error": "Invalid request payload", "details": exc.errors()}, status_code=422)
    except CerebrasError as exc:
        return JSONResponse({"error": str(exc)}, status_code=502)


async def call_frame(request: Request) -> JSONResponse:
    try:
        payload: FrameAnalyzeRequest = await _parse_json(request, FrameAnalyzeRequest)
        result = await analyzer.analyze_frame(
            payload.image_data_url,
            payload.context_text,
            api_key=_header_key(request),
            vision_model=payload.vision_model,
            language=payload.language,
        )
        return JSONResponse(result)
    except ValidationError as exc:
        return JSONResponse({"error": "Invalid frame payload", "details": exc.errors()}, status_code=422)
    except CerebrasError as exc:
        return JSONResponse({"error": str(exc)}, status_code=502)


async def call_audio(request: Request) -> JSONResponse:
    try:
        payload: AudioTranscribeRequest = await _parse_json(request, AudioTranscribeRequest)
        result = await analyzer.transcribe_audio(
            payload.audio_data_url,
            api_key=_header_key(request),
            model=payload.model,
        )
        return JSONResponse(result)
    except ValidationError as exc:
        return JSONResponse({"error": "Invalid audio payload", "details": exc.errors()}, status_code=422)
    except CerebrasError as exc:
        return JSONResponse({"error": str(exc)}, status_code=502)


async def xray_analyze(request: Request) -> JSONResponse:
    try:
        payload: XRayAnalyzeRequest = await _parse_json(request, XRayAnalyzeRequest)
        if not payload.text.strip() and not payload.image_data_url:
            return JSONResponse({"error": "Provide message/URL text or an image screenshot."}, status_code=400)
        result = await analyzer.analyze_xray(
            payload.text,
            image_data_url=payload.image_data_url,
            trace_network=payload.trace_network,
            api_key=_header_key(request),
            text_model=payload.text_model,
            vision_model=payload.vision_model,
            language=payload.language,
        )
        return JSONResponse(result)
    except ValidationError as exc:
        return JSONResponse({"error": "Invalid X-Ray payload", "details": exc.errors()}, status_code=422)
    except CerebrasError as exc:
        return JSONResponse({"error": str(exc)}, status_code=502)


async def decoy_reply(request: Request) -> JSONResponse:
    try:
        payload: DecoyReplyRequest = await _parse_json(request, DecoyReplyRequest)
        result = await analyzer.decoy_respond(
            payload.persona_id,
            [m.model_dump() for m in payload.history],
            api_key=_header_key(request),
            model=payload.model,
            language=payload.language,
        )
        return JSONResponse(result)
    except ValidationError as exc:
        return JSONResponse({"error": "Invalid decoy payload", "details": exc.errors()}, status_code=422)
    except CerebrasError as exc:
        return JSONResponse({"error": str(exc)}, status_code=502)


routes = [
    Route("/", index_page, methods=["GET"]),
    Route("/styles.css", styles_asset, methods=["GET"]),
    Route("/app.js", app_js_asset, methods=["GET"]),
    Route("/api/health", health, methods=["GET"]),
    Route("/api/scenarios", get_scenarios, methods=["GET"]),
    Route("/api/models/sync", sync_models, methods=["POST"]),
    Route("/api/call/analyze", call_analyze, methods=["POST"]),
    Route("/api/call/frame", call_frame, methods=["POST"]),
    Route("/api/call/audio", call_audio, methods=["POST"]),
    Route("/api/xray/analyze", xray_analyze, methods=["POST"]),
    Route("/api/decoy/reply", decoy_reply, methods=["POST"]),
]

if FRONTEND_DIR.is_dir():
    routes.append(Mount("/static", app=StaticFiles(directory=str(FRONTEND_DIR)), name="static"))

middleware = [
    Middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
]

app = Starlette(debug=False, routes=routes, middleware=middleware)


def main() -> None:
    import uvicorn

    settings = get_settings()
    uvicorn.run("backend.app:app", host="127.0.0.1", port=settings.port, reload=False)


if __name__ == "__main__":
    main()
