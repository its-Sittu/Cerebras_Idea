"""Configuration helpers for PulseGuard."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "public"

# Load .env if present without overriding explicit environment variables
load_dotenv(BASE_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    """Runtime configuration for PulseGuard."""

    api_key: str
    gemini_api_key: str
    base_url: str
    gemini_base_url: str
    default_text_model: str
    default_vision_model: str
    default_gemini_model: str
    port: int


def get_settings() -> Settings:
    """Return current settings from environment."""
    return Settings(
        api_key=os.getenv("CEREBRAS_API_KEY", "").strip(),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        base_url=os.getenv("CEREBRAS_BASE_URL", "https://api.cerebras.ai/v1").rstrip("/"),
        gemini_base_url=os.getenv(
            "GEMINI_BASE_URL",
            "https://generativelanguage.googleapis.com/v1beta",
        ).rstrip("/"),
        default_text_model=os.getenv("CEREBRAS_TEXT_MODEL", "gpt-oss-120b").strip(),
        default_vision_model=os.getenv("CEREBRAS_VISION_MODEL", "qwen-3.8-27b").strip(),
        default_gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip(),
        port=int(os.getenv("PORT", "8000")),
    )
