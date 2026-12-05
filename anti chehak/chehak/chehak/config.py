"""Configuration loader for Chehak voice assistant."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
NOTES_FILE = DATA_DIR / "notes.txt"
HISTORY_FILE = DATA_DIR / "history.json"
COMMANDS_CONFIG_FILE = BASE_DIR / "commands_config.json"
SCREENSHOTS_DIR = Path.home() / "Pictures" / "Chehak_Screenshots"


def _parse_bool(value: str | None, default: bool) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(value: str | None, default: int) -> int:
    if value is None or value.strip() == "":
        return default
    try:
        return int(value.strip())
    except ValueError:
        return default


def _parse_float(value: str | None, default: float) -> float:
    if value is None or value.strip() == "":
        return default
    try:
        return float(value.strip())
    except ValueError:
        return default


@dataclass
class ChehakConfig:
    assistant_name: str = "Chehak"
    wake_words: list[str] = field(
        default_factory=lambda: [
            "chehak",
            "hey chehak",
            "ok chehak",
            "hi chehak",
            "chahak",
            "chahek",
            "chehak ji",
        ]
    )
    active_window_seconds: int = 25
    stt_language: str = "en-IN"
    mic_device_index: int | None = None
    tts_rate: int = 178
    tts_volume: float = 1.0
    tts_voice_pref: str = "Heera"
    confirm_power_actions: bool = True
    allow_shell_commands: bool = True
    confirm_shell_commands: bool = True
    dashboard_host: str = "127.0.0.1"
    dashboard_port: int = 8765
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    custom_apps: dict[str, str] = field(default_factory=dict)
    custom_websites: dict[str, str] = field(default_factory=dict)
    custom_commands: dict[str, dict[str, Any]] = field(default_factory=dict)


def load_config() -> ChehakConfig:
    """Load configuration from .env and commands_config.json."""
    env_path = BASE_DIR / ".env"
    if env_path.exists():
        load_dotenv(env_path)
    else:
        load_dotenv()

    raw_wake = os.getenv(
        "WAKE_WORDS",
        "chehak,hey chehak,ok chehak,hi chehak,chahak,chahek,chehak ji",
    )
    wake_words = [w.strip().lower() for w in raw_wake.split(",") if w.strip()]
    # Longest first so 'hey chehak' matches before 'chehak'
    wake_words.sort(key=len, reverse=True)

    mic_raw = os.getenv("MIC_DEVICE_INDEX", "").strip()
    mic_index = int(mic_raw) if mic_raw.isdigit() else None

    custom_apps: dict[str, str] = {}
    custom_websites: dict[str, str] = {}
    custom_commands: dict[str, dict[str, Any]] = {}

    if COMMANDS_CONFIG_FILE.exists():
        try:
            data = json.loads(COMMANDS_CONFIG_FILE.read_text(encoding="utf-8"))
            custom_apps = {
                k.lower(): v for k, v in data.get("custom_apps", {}).items()
            }
            custom_websites = {
                k.lower(): v for k, v in data.get("custom_websites", {}).items()
            }
            custom_commands = {
                k.lower(): v for k, v in data.get("custom_commands", {}).items()
            }
        except (OSError, json.JSONDecodeError):
            pass

    return ChehakConfig(
        assistant_name=os.getenv("ASSISTANT_NAME", "Chehak").strip() or "Chehak",
        wake_words=wake_words,
        active_window_seconds=_parse_int(os.getenv("ACTIVE_WINDOW_SECONDS"), 25),
        stt_language=os.getenv("STT_LANGUAGE", "en-IN").strip() or "en-IN",
        mic_device_index=mic_index,
        tts_rate=_parse_int(os.getenv("TTS_RATE"), 178),
        tts_volume=_parse_float(os.getenv("TTS_VOLUME"), 1.0),
        tts_voice_pref=os.getenv("TTS_VOICE_PREF", "Heera").strip(),
        confirm_power_actions=_parse_bool(os.getenv("CONFIRM_POWER_ACTIONS"), True),
        allow_shell_commands=_parse_bool(os.getenv("ALLOW_SHELL_COMMANDS"), True),
        confirm_shell_commands=_parse_bool(os.getenv("CONFIRM_SHELL_COMMANDS"), True),
        dashboard_host=os.getenv("DASHBOARD_HOST", "127.0.0.1").strip() or "127.0.0.1",
        dashboard_port=_parse_int(os.getenv("DASHBOARD_PORT"), 8765),
        openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
        openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini",
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash",
        custom_apps=custom_apps,
        custom_websites=custom_websites,
        custom_commands=custom_commands,
    )
