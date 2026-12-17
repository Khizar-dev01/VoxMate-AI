"""Shared pytest fixtures.

Every external boundary (weather API, Wikipedia API, browser, microphone,
speech engine, desktop processes) is replaced with a fake here, so the whole
suite runs without network access or audio hardware.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.assistant.command_handler import CommandHandler  # noqa: E402
from src.assistant.intent_parser import IntentParser  # noqa: E402
from src.automation.system_tasks import LaunchResult  # noqa: E402
from src.services.weather_service import WeatherResult  # noqa: E402
from src.services.wikipedia_service import WikiResult  # noqa: E402
from src.services.web_search_service import SearchResult  # noqa: E402


class FakeWeatherService:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls: list[str] = []

    def get_weather(self, city: str) -> WeatherResult:
        self.calls.append(city)
        if self.error is not None:
            raise self.error
        return WeatherResult(
            location="Islamabad",
            country="Pakistan",
            temperature_c=21.5,
            description="Clear sky",
            feels_like_c=20.0,
            humidity=42,
            wind_kmh=9.2,
            source_label="Open-Meteo",
            source_url="https://open-meteo.com/",
        )


class FakeWikipediaService:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls: list[str] = []

    def lookup(self, topic: str) -> WikiResult:
        self.calls.append(topic)
        if self.error is not None:
            raise self.error
        return WikiResult(
            title="Alan Turing",
            summary=(
                "Alan Turing was a pioneering British mathematician and "
                "computer scientist. He is famous for the Turing machine and "
                "for breaking codes during the Second World War."
            ),
            url="https://en.wikipedia.org/wiki/Alan_Turing",
            source_label="Wikipedia",
            source_url="https://en.wikipedia.org/",
        )


class FakeWebSearchService:
    def __init__(self, opened: bool = True) -> None:
        self.opened = opened
        self.queries: list[str] = []

    def search(self, query: str, engine: str | None = None) -> SearchResult:
        self.queries.append(query)
        url = "https://duckduckgo.com/?q=" + query.replace(" ", "+")
        return SearchResult(query=query, url=url, engine="duckduckgo", opened=self.opened)


class FakeSystemTasks:
    """Records launches and mirrors the real confirmation gating of
    ``SystemTasks.launch_app`` (single confirmation point)."""

    def __init__(self) -> None:
        self.launched: list[str] = []
        self.opened_sites: list[str] = []
        self.declined: list[str] = []

    def launch_app(self, key, confirm_callback=None, allowlist=None) -> LaunchResult:
        from config import Config

        entry = (allowlist or Config.APP_ALLOWLIST).get(
            (str(key) or "").strip().lower(), {}
        )
        display = entry.get("display", str(key))
        if entry.get("requires_confirmation"):
            if not (confirm_callback and confirm_callback(display)):
                self.declined.append(key)
                return LaunchResult(False, f"Cancelled opening {display}.", display)
        self.launched.append(key)
        return LaunchResult(True, f"Launching {display}.", display)

    def open_website(self, key: str) -> LaunchResult:
        self.opened_sites.append(key)
        return LaunchResult(True, f"Opening {str(key).title()}.", str(key).title())


class FakeTTS:
    """Records spoken text without any audio hardware."""

    def __init__(self) -> None:
        self.spoken: list[str] = []
        self.available = True
        self.rate = 175
        self.volume = 0.9
        self.on_event = None

    def speak(self, text: str) -> bool:
        self.spoken.append(text)
        return True

    def set_rate(self, rate: int) -> None:
        self.rate = rate

    def set_volume(self, volume: float) -> None:
        self.volume = volume

    def set_voice(self, voice_id: str) -> None:
        pass

    def get_voices(self):
        return []

    def stop(self) -> None:
        pass

    def wait_until_idle(self, timeout: float = 5.0) -> bool:
        return True

    def shutdown(self) -> None:
        pass


class FakeRecognizer:
    def __init__(self, available: bool = True) -> None:
        self.available = available
        self.engine = "google"
        self.whisper_available = False

    def set_engine(self, engine: str) -> None:
        self.engine = engine

    def list_microphones(self):
        return []


@pytest.fixture
def parser() -> IntentParser:
    return IntentParser()


@pytest.fixture
def fake_weather() -> FakeWeatherService:
    return FakeWeatherService()


@pytest.fixture
def fake_wikipedia() -> FakeWikipediaService:
    return FakeWikipediaService()


@pytest.fixture
def fake_web_search() -> FakeWebSearchService:
    return FakeWebSearchService()


@pytest.fixture
def fake_automation() -> FakeSystemTasks:
    return FakeSystemTasks()


@pytest.fixture
def handler(
    parser,
    fake_weather,
    fake_wikipedia,
    fake_web_search,
    fake_automation,
) -> CommandHandler:
    return CommandHandler(
        parser=parser,
        weather=fake_weather,
        wikipedia=fake_wikipedia,
        web_search=fake_web_search,
        automation=fake_automation,
    )
