from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

APP_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = APP_ROOT / "data"
DB_PATH = DATA_DIR / "veridoc.db"
SAMPLES_DIR = DATA_DIR / "samples"
EXPORTS_DIR = DATA_DIR / "exports"
ORGANIZED_DIR = DATA_DIR / "organized"
SETTINGS_PATH = DATA_DIR / "settings.json"


def ensure_directories() -> None:
    for path in (DATA_DIR, SAMPLES_DIR, EXPORTS_DIR, ORGANIZED_DIR):
        path.mkdir(parents=True, exist_ok=True)


class AppSettings(BaseModel):
    provider: Literal["gemini", "openai", "anthropic", "ollama", "local_rule"] = "gemini"
    gemini_api_key: str = Field(default_factory=lambda: os.environ.get("GEMINI_API_KEY", ""))
    gemini_model: str = "gemini-2.5-flash"
    openai_api_key: str = Field(default_factory=lambda: os.environ.get("OPENAI_API_KEY", ""))
    openai_model: str = "gpt-4o-mini"
    anthropic_api_key: str = Field(default_factory=lambda: os.environ.get("ANTHROPIC_API_KEY", ""))
    anthropic_model: str = "claude-3-5-sonnet-latest"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b"

    theme_mode: Literal["light", "dark"] = "light"
    accent_color: str = "#2563EB"
    auto_approve_threshold: float = 0.95
    require_approval_for_actions: bool = True
    max_reflexion_rounds: int = 2
    enable_long_term_memory: bool = True
    language: Literal["vi", "en"] = "vi"

    def active_model_label(self) -> str:
        if self.provider == "gemini":
            key_state = "API Ready" if self.gemini_api_key.strip() else "Local Fallback"
            return f"Gemini ({self.gemini_model}) · {key_state}"
        if self.provider == "openai":
            key_state = "API Ready" if self.openai_api_key.strip() else "Local Fallback"
            return f"OpenAI ({self.openai_model}) · {key_state}"
        if self.provider == "anthropic":
            key_state = "API Ready" if self.anthropic_api_key.strip() else "Local Fallback"
            return f"Claude ({self.anthropic_model}) · {key_state}"
        if self.provider == "ollama":
            return f"Ollama Local ({self.ollama_model})"
        return "Local Deterministic Engine"

    def has_live_llm(self) -> bool:
        if self.provider == "gemini":
            return bool(self.gemini_api_key.strip())
        if self.provider == "openai":
            return bool(self.openai_api_key.strip())
        if self.provider == "anthropic":
            return bool(self.anthropic_api_key.strip())
        if self.provider == "ollama":
            return bool(self.ollama_base_url.strip())
        return False


def load_settings() -> AppSettings:
    ensure_directories()
    if SETTINGS_PATH.exists():
        try:
            raw = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            return AppSettings.model_validate(raw)
        except Exception:
            pass
    settings = AppSettings()
    save_settings(settings)
    return settings


def save_settings(settings: AppSettings) -> None:
    ensure_directories()
    SETTINGS_PATH.write_text(
        settings.model_dump_json(indent=2),
        encoding="utf-8",
    )
