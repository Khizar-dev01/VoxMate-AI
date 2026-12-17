"""Central configuration for VoxMate AI.

Every user-tweakable value lives here so the rest of the code base stays free
of magic numbers. Machine specific values can be overridden through a local
``.env`` file (see ``.env.example``). No secret API key is required for the
standard feature set.
"""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

try:  # python-dotenv is optional; the application runs fine without it.
    from dotenv import load_dotenv

    load_dotenv(BASE_DIR / ".env")
except ImportError:  # pragma: no cover - dotenv is a small convenience only
    pass


def _env_str(key: str, default: str) -> str:
    value = os.getenv(key)
    return value if value not in (None, "") else default


def _env_int(key: str, default: int) -> int:
    try:
        return int(os.getenv(key, "").strip() or default)
    except (TypeError, ValueError):
        return default


def _env_float(key: str, default: float) -> float:
    try:
        return float(os.getenv(key, "").strip() or default)
    except (TypeError, ValueError):
        return default


class Config:
    """Application-wide settings. Values marked ``env`` can be overridden."""

    APP_NAME = "VoxMate AI"
    APP_TAGLINE = "Personal Voice Assistant"
    APP_VERSION = "1.0.1"
    LOG_FILE = BASE_DIR / "logs" / "voxmate.log"

    # ------------------------------------------------------------------ speech
    # "google"  -> free Google Web Speech API (requires internet, no key).
    # "whisper" -> fully offline, needs the optional openai-whisper package
    #              (pip install -U openai-whisper) plus ffmpeg on PATH.
    RECOGNITION_ENGINE = _env_str("VOXMATE_RECOGNITION_ENGINE", "google")  # env
    SPEECH_LANGUAGE = _env_str("VOXMATE_SPEECH_LANGUAGE", "en-US")  # env
    LISTEN_TIMEOUT = _env_float("VOXMATE_LISTEN_TIMEOUT", 6.0)  # env (seconds)
    PHRASE_TIME_LIMIT = _env_float("VOXMATE_PHRASE_TIME_LIMIT", 12.0)  # env
    AMBIENT_CALIBRATION_SECONDS = _env_float("VOXMATE_AMBIENT_CALIBRATION", 0.8)  # env
    ENERGY_THRESHOLD = _env_int("VOXMATE_ENERGY_THRESHOLD", 300)  # env
    WHISPER_MODEL = _env_str("VOXMATE_WHISPER_MODEL", "base")  # env

    # --------------------------------------------------------------------- tts
    TTS_RATE = _env_int("VOXMATE_TTS_RATE", 175)  # env, words per minute
    TTS_VOLUME = _env_float("VOXMATE_TTS_VOLUME", 0.9)  # env, 0.0 - 1.0
    TTS_VOICE_ID = _env_str("VOXMATE_TTS_VOICE_ID", "")  # env, optional

    # ----------------------------------------------------------------- network
    REQUEST_TIMEOUT = _env_int("VOXMATE_REQUEST_TIMEOUT", 10)  # env, seconds
    USER_AGENT = "VoxMateAI/1.0 (personal voice assistant; educational project)"
    DEFAULT_CITY = _env_str("VOXMATE_DEFAULT_CITY", "Islamabad")  # env
    TEMPERATURE_UNIT = "celsius"
    WIND_SPEED_UNIT = "kmh"

    OPEN_METEO_GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
    OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
    WEATHER_HOME_URL = "https://open-meteo.com/"

    WIKIPEDIA_OPENSEARCH_URL = "https://en.wikipedia.org/w/api.php"
    WIKIPEDIA_SUMMARY_URL = "https://en.wikipedia.org/api/rest_v1/page/summary/{title}"
    WIKIPEDIA_HOME_URL = "https://en.wikipedia.org/"

    # -------------------------------------------------------------- web search
    SEARCH_ENGINE = _env_str("VOXMATE_SEARCH_ENGINE", "duckduckgo")  # env
    SEARCH_URLS = {
        "duckduckgo": "https://duckduckgo.com/?q={query}",
        "google": "https://www.google.com/search?q={query}",
        "bing": "https://www.bing.com/search?q={query}",
    }

    # -------------------------------------------------------------- automation
    # Voice-launchable desktop applications. Each entry maps to the exact argv
    # list used with subprocess.Popen; shell=True is never used anywhere.
    # Platforms other than windows exist only so developers can test on
    # Linux/macOS - the production target is Windows.
    APP_ALLOWLIST = {
        "notepad": {
            "display": "Notepad",
            "windows": ["notepad.exe"],
            "darwin": ["open", "-a", "TextEdit"],
            "linux": ["gedit"],
            "requires_confirmation": False,
        },
        "calculator": {
            "display": "Calculator",
            "windows": ["calc.exe"],
            "darwin": ["open", "-a", "Calculator"],
            "linux": ["gnome-calculator"],
            "requires_confirmation": False,
        },
        "file explorer": {
            "display": "File Explorer",
            "windows": ["explorer.exe"],
            "darwin": ["open", "."],
            "linux": ["xdg-open", "."],
            "requires_confirmation": False,
        },
        "paint": {
            "display": "Paint",
            "windows": ["mspaint.exe"],
            "darwin": ["open", "-a", "Preview"],
            "linux": ["gimp"],
            "requires_confirmation": False,
        },
        "command prompt": {
            "display": "Command Prompt",
            "windows": ["cmd.exe"],
            "darwin": ["open", "-a", "Terminal"],
            "linux": ["x-terminal-emulator"],
            "requires_confirmation": True,  # significant impact -> confirm first
        },
        "browser": {
            "display": "Default Browser",
            "special": "webbrowser",  # launched via the webbrowser module
            "requires_confirmation": False,
        },
    }
    APP_ALIASES = {
        "explorer": "file explorer",
        "files": "file explorer",
        "calc": "calculator",
        "cmd": "command prompt",
        "terminal": "command prompt",
        "text editor": "notepad",
        "paintbrush": "paint",
    }

    # Voice-openable websites (opened in the user's default browser).
    WEBSITE_ALLOWLIST = {
        "youtube": "https://www.youtube.com/",
        "google": "https://www.google.com/",
        "gmail": "https://mail.google.com/",
        "github": "https://github.com/",
        "wikipedia": "https://www.wikipedia.org/",
        "linkedin": "https://www.linkedin.com/",
        "twitter": "https://twitter.com/",
        "facebook": "https://www.facebook.com/",
        "instagram": "https://www.instagram.com/",
        "reddit": "https://www.reddit.com/",
        "stackoverflow": "https://stackoverflow.com/",
        "amazon": "https://www.amazon.com/",
        "netflix": "https://www.netflix.com/",
        "maps": "https://maps.google.com/",
    }
    WEBSITE_ALIASES = {
        "x": "twitter",
        "mail": "gmail",
        "stack overflow": "stackoverflow",
        "google maps": "maps",
        "git hub": "github",
    }

    # Browser page opened for the "open browser" command.
    BROWSER_HOME_URL = "https://www.google.com/"
