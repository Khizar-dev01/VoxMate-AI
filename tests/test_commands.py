"""Command handler dispatch tests (services faked via conftest fixtures)."""

from __future__ import annotations

import re

from src.assistant import response_builder as rb
from src.assistant.command_handler import CommandHandler
from src.assistant.voice_assistant import VoiceAssistant
from src.automation.system_tasks import AppLaunchError
from src.speech.text_to_speech import TextToSpeech
from tests.conftest import FakeRecognizer, FakeSystemTasks, FakeTTS


def test_time_response_format(handler):
    response = handler.handle("what time is it")
    assert response.success
    assert re.match(r"^The time is \d{1,2}:\d{2} (AM|PM)\.$", response.text)


def test_date_response_format(handler):
    response = handler.handle("tell me today's date")
    assert response.success
    assert response.text.startswith("Today is ")


def test_greeting_mentions_assistant(handler):
    response = handler.handle("hello")
    assert "VoxMate" in response.text


def test_weather_success(handler, fake_weather):
    response = handler.handle("what's the weather in Islamabad")
    assert response.success
    assert "Islamabad" in response.text
    assert "22" in response.text and "clear sky" in response.text
    assert response.data["source_url"] == "https://open-meteo.com/"
    assert "Open-Meteo" in response.data["source_label"]
    assert fake_weather.calls == ["Islamabad"]


def test_weather_uses_default_city_when_no_location(handler, fake_weather):
    from config import Config

    response = handler.handle("what's the weather")
    assert response.success
    assert fake_weather.calls == [Config.DEFAULT_CITY]


def test_weather_location_error(handler):
    from src.services.weather_service import LocationNotFoundError

    handler.weather.error = LocationNotFoundError("no such place")
    response = handler.handle("weather in atlantis")
    assert not response.success
    assert "couldn't find that location" in response.text


def test_weather_service_unreachable(handler):
    from src.services.weather_service import WeatherServiceError

    handler.weather.error = WeatherServiceError("down")
    response = handler.handle("what is the weather")
    assert not response.success
    assert "unreachable" in response.text


def test_wikipedia_success(handler):
    response = handler.handle("who is alan turing")
    assert response.success
    assert response.text.startswith("Alan Turing:")
    assert "Turing machine" in response.text
    assert response.data["source_url"] == "https://en.wikipedia.org/wiki/Alan_Turing"


def test_wikipedia_not_found(handler):
    from src.services.wikipedia_service import TopicNotFoundError

    handler.wikipedia.error = TopicNotFoundError("missing")
    response = handler.handle("who is xyznotaperson")
    assert not response.success
    assert "couldn't find a Wikipedia article" in response.text


def test_wikipedia_disambiguation_lists_options(handler):
    from src.services.wikipedia_service import DisambiguationError

    handler.wikipedia.error = DisambiguationError("mercury", ["Mercury (planet)", "Mercury (element)"])
    response = handler.handle("what is mercury")
    assert not response.success
    assert "Mercury (planet)" in response.text and "more specific" in response.text


def test_wikipedia_service_unreachable(handler):
    from src.services.wikipedia_service import WikipediaServiceError

    handler.wikipedia.error = WikipediaServiceError("offline")
    response = handler.handle("who is tesla")
    assert not response.success
    assert "Wikipedia is unreachable" in response.text


def test_web_search_success(handler, fake_web_search):
    response = handler.handle("search the web for python tutorials")
    assert response.success
    assert "python tutorials" in response.text
    assert "duckduckgo.com" in response.data["source_url"]
    assert fake_web_search.queries == ["python tutorials"]


def test_web_search_browser_failure(handler):
    from tests.conftest import FakeWebSearchService

    handler.web_search = FakeWebSearchService(opened=False)
    response = handler.handle("search for kittens")
    assert not response.success
    assert "couldn't open your browser" in response.text


def test_open_app_dispatches_to_automation(handler, fake_automation):
    response = handler.handle("open notepad")
    assert response.success
    assert "Notepad" in response.text
    assert fake_automation.launched == ["notepad"]


def test_open_website_dispatches_to_automation(handler, fake_automation):
    response = handler.handle("open youtube")
    assert response.success
    assert "opening" in response.text.lower()
    assert "youtube" in response.text.lower()
    assert fake_automation.opened_sites == ["youtube"]


def test_unknown_open_target_is_rejected_politely(handler, fake_automation):
    response = handler.handle("open chrome")
    assert not response.success
    assert "allowlisted" in response.text
    assert fake_automation.launched == []


def test_confirmation_declined_for_risky_app():
    handler = CommandHandler(confirm_callback=lambda display: False)
    response = handler.handle("open command prompt")
    assert not response.success
    assert "cancelled" in response.text.lower()


def test_confirmation_missing_declines_risky_app(handler, fake_automation):
    # No GUI callback wired: the risky action is declined, never launched.
    response = handler.handle("open command prompt")
    assert not response.success
    assert "cancelled" in response.text.lower()
    assert fake_automation.launched == []
    assert fake_automation.declined == ["command prompt"]


def test_confirmation_accepted_launches_risky_app(handler, fake_automation):
    handler.confirm_callback = lambda display: True
    response = handler.handle("open command prompt")
    assert response.success
    assert "Command Prompt" in response.text
    assert fake_automation.launched == ["command prompt"]


def test_confirmation_callback_receives_display_name(handler):
    seen = []
    handler.confirm_callback = seen.append
    handler.handle("open command prompt")
    assert seen == ["Command Prompt"]


def test_confirmation_asked_exactly_once_for_risky_app(handler, fake_automation):
    # Regression: the handler used to confirm AND launch_app confirmed
    # again - the user would see two identical dialogs.
    calls = []
    handler.confirm_callback = lambda display: calls.append(display) or True
    response = handler.handle("open command prompt")
    assert response.success
    assert calls == ["Command Prompt"]


def test_help_lists_all_capabilities(handler):
    response = handler.handle("what can you do")
    for needle in ("time", "date", "weather", "Wikipedia", "Web search", "Goodbye"):
        assert needle in response.text


def test_exit_requests_shutdown(handler):
    response = handler.handle("goodbye")
    assert response.exit_requested
    assert "Goodbye" in response.text


def test_unknown_command_response_is_helpful(handler):
    response = handler.handle("make me a sandwich")
    assert not response.success
    assert "help" in response.text
    assert "not sure" in response.text


def test_spoken_form_removes_symbols_and_sources():
    display = (
        "In Islamabad, it's currently 21°C with clear sky.\n"
        "Source: https://open-meteo.com/"
    )
    spoken = rb.spoken_form(display)
    assert "°C" not in spoken and "Source" not in spoken
    assert "degrees Celsius" in spoken
    assert "open-meteo" not in spoken


def test_voice_assistant_pipeline_speaks_and_returns_response(fake_weather):
    handler = CommandHandler(weather=fake_weather)
    tts = FakeTTS()
    assistant = VoiceAssistant(
        handler=handler, recognizer=FakeRecognizer(), tts=tts, speak_enabled=True
    )
    response = assistant.process_command("what is the weather in Islamabad")
    assert response.intent.value == "weather"
    assert tts.spoken and "degrees Celsius" in tts.spoken[0]


def test_voice_assistant_respects_speak_disabled(fake_weather):
    handler = CommandHandler(weather=fake_weather)
    tts = FakeTTS()
    assistant = VoiceAssistant(
        handler=handler, recognizer=FakeRecognizer(), tts=tts, speak_enabled=False
    )
    response = assistant.process_command("what time is it")
    assert response.intent.value == "time"
    assert tts.spoken == []


def test_queue_based_tts_runs_without_audio_stack():
    """The real TextToSpeech must degrade gracefully when no engine exists."""
    tts = TextToSpeech(engine_factory=lambda: (_ for _ in ()).throw(RuntimeError("no audio")))
    events = []
    tts.on_event = events.append
    assert tts.speak("hello") is True
    assert tts.wait_until_idle(timeout=3)
    assert not tts.available
    assert tts.speak("again") is True  # never raises, even when unavailable
    tts.shutdown()
    assert any(e["type"] == "tts_unavailable" for e in events)


def test_app_launch_error_is_mapped_to_friendly_message():
    class ExplodingAutomation:
        def launch_app(self, key, confirm_callback=None, allowlist=None):
            raise AppLaunchError("boom")

        def open_website(self, key):
            raise AppLaunchError("boom")

    handler = CommandHandler(automation=ExplodingAutomation())
    response = handler.handle("open notepad")
    assert not response.success
    assert "couldn't launch" in response.text.lower()
