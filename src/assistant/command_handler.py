"""Dispatch parsed intents to services and build assistant responses.

This module is the only place where intents touch services, so error
mapping (service exceptions -> friendly replies) is centralised here. The
handler never raises for ordinary user mistakes or service outages: every
problem becomes a calm, helpful :class:`AssistantResponse`.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from config import Config
from src.assistant import response_builder as rb
from src.assistant.intent_parser import Intent, IntentParser, IntentResult
from src.automation.system_tasks import (
    AppLaunchError,
    SystemTasks,
    UnsupportedAppError,
)
from src.services.weather_service import (
    LocationNotFoundError,
    WeatherService,
    WeatherServiceError,
)
from src.services.web_search_service import WebSearchError, WebSearchService
from src.services.wikipedia_service import (
    DisambiguationError,
    TopicNotFoundError,
    WikipediaService,
    WikipediaServiceError,
)
from src.utils.helpers import get_logger

logger = get_logger("command_handler")


@dataclass
class AssistantResponse:
    """Everything the UI and speaker need for one command."""

    intent: Intent
    text: str
    entity: str | None = None
    success: bool = True
    exit_requested: bool = False
    data: dict = field(default_factory=dict)

    @property
    def intent_name(self) -> str:
        return self.intent.value.replace("_", " ")


class CommandHandler:
    """Turn an :class:`IntentResult` into a concrete action and reply."""

    def __init__(
        self,
        config: type[Config] | None = None,
        parser: IntentParser | None = None,
        weather: WeatherService | None = None,
        wikipedia: WikipediaService | None = None,
        web_search: WebSearchService | None = None,
        automation: SystemTasks | None = None,
        confirm_callback=None,
    ) -> None:
        self.config = config or Config
        self.parser = parser or IntentParser(self.config)
        self.weather = weather or WeatherService(self.config)
        self.wikipedia = wikipedia or WikipediaService(self.config)
        self.web_search = web_search or WebSearchService(self.config)
        self.automation = automation or SystemTasks(self.config)
        # GUI injects a callable(display_name) -> bool for actions flagged
        # requires_confirmation (safe default below is "declined").
        self.confirm_callback = confirm_callback

    # ------------------------------------------------------------------ API
    def handle(self, text: str) -> AssistantResponse:
        """Parse raw text and execute the matching intent."""
        return self.handle_result(self.parser.parse(text), original_text=text)

    def handle_result(
        self, result: IntentResult, original_text: str | None = None
    ) -> AssistantResponse:
        dispatch = {
            Intent.GREETING: self._handle_greeting,
            Intent.TIME: self._handle_time,
            Intent.DATE: self._handle_date,
            Intent.WEATHER: self._handle_weather,
            Intent.WIKIPEDIA: self._handle_wikipedia,
            Intent.WEB_SEARCH: self._handle_web_search,
            Intent.OPEN_WEBSITE: self._handle_open_website,
            Intent.OPEN_APP: self._handle_open_app,
            Intent.HELP: self._handle_help,
            Intent.EXIT: self._handle_exit,
        }
        handler = dispatch.get(result.intent)
        if handler is None:
            if result.meta.get("open_target"):
                return self._response(
                    result,
                    rb.unsupported_open_text(result.entity or "that", self.config),
                    success=False,
                )
            return self._response(
                result, rb.unknown_text(original_text or result.entity), success=False
            )

        try:
            return handler(result)
        except (WeatherServiceError, WikipediaServiceError, WebSearchError) as exc:
            logger.warning("Service error for %s: %s", result.intent_name, exc)
            return self._response(
                result, self._service_error_text(result.intent, exc), success=False
            )
        except (UnsupportedAppError, AppLaunchError) as exc:
            logger.warning("Automation error for %s: %s", result.intent_name, exc)
            return self._response(result, rb.error_text("app_launch_failed", str(exc)), success=False)
        except Exception as exc:  # never crash on ordinary user mistakes
            logger.exception("Unhandled command error")
            return self._response(result, rb.error_text("unexpected", str(exc)), success=False)

    # ------------------------------------------------------------- handlers
    def _handle_greeting(self, result: IntentResult) -> AssistantResponse:
        return self._response(result, rb.greeting_text(self.config))

    def _handle_time(self, result: IntentResult) -> AssistantResponse:
        return self._response(result, rb.time_text())

    def _handle_date(self, result: IntentResult) -> AssistantResponse:
        return self._response(result, rb.date_text())

    def _handle_weather(self, result: IntentResult) -> AssistantResponse:
        city = result.entity or self.config.DEFAULT_CITY
        data = self.weather.get_weather(city)
        text = rb.weather_text(
            location=data.location,
            temperature_c=data.temperature_c,
            description=data.description,
            feels_like_c=data.feels_like_c,
            humidity=data.humidity,
            wind_kmh=data.wind_kmh,
            country=data.country,
        )
        return self._response(
            result,
            text,
            entity=data.location,
            data={
                "source_url": data.source_url,
                "source_label": f"Weather source: {data.source_label}",
                "detail_label": data.location,
            },
        )

    def _handle_wikipedia(self, result: IntentResult) -> AssistantResponse:
        if not result.entity:
            return self._response(result, rb.unknown_text())
        data = self.wikipedia.lookup(result.entity)
        text = rb.wikipedia_text(data.title, data.summary)
        return self._response(
            result,
            text,
            entity=result.entity,
            data={
                "source_url": data.url,
                "source_label": f"Wikipedia: {data.title}",
                "detail_label": data.title,
            },
        )

    def _handle_web_search(self, result: IntentResult) -> AssistantResponse:
        if not result.entity:
            return self._response(result, rb.unknown_text())
        search = self.web_search.search(result.entity)
        if not search.opened:
            return self._response(
                result,
                rb.error_text("browser_failed"),
                entity=result.entity,
                success=False,
                data={"source_url": search.url, "source_label": "Search results"},
            )
        return self._response(
            result,
            rb.web_search_text(search.query),
            entity=result.entity,
            data={
                "source_url": search.url,
                "source_label": f"Web search via {search.engine.title()}",
                "detail_label": search.query,
            },
        )

    def _handle_open_website(self, result: IntentResult) -> AssistantResponse:
        launch = self.automation.open_website(result.entity)
        return self._response(
            result,
            rb.open_website_text(launch.display_name),
            entity=result.entity,
            success=launch.success,
        )

    def _handle_open_app(self, result: IntentResult) -> AssistantResponse:
        # Single confirmation point: SystemTasks.launch_app consults the
        # allowlist flag and asks the user exactly once via the GUI-supplied
        # callback (thread-marshalled Yes/No dialog). Without a callback the
        # action is declined, never silently launched.
        launch = self.automation.launch_app(
            result.entity, confirm_callback=self.confirm_callback
        )
        if launch.success:
            return self._response(
                result,
                rb.open_app_text(launch.display_name),
                entity=result.entity,
                success=True,
            )
        return self._response(
            result,
            rb.cancelled_text(launch.display_name),
            entity=result.entity,
            success=False,
        )

    def _handle_help(self, result: IntentResult) -> AssistantResponse:
        return self._response(result, rb.help_text(self.config))

    def _handle_exit(self, result: IntentResult) -> AssistantResponse:
        return self._response(
            result, rb.exit_text(self.config), exit_requested=True
        )

    # ------------------------------------------------------------- internals
    @staticmethod
    def _response(
        result: IntentResult,
        text: str,
        entity: str | None = None,
        success: bool = True,
        exit_requested: bool = False,
        data: dict | None = None,
    ) -> AssistantResponse:
        return AssistantResponse(
            intent=result.intent,
            text=text,
            entity=entity if entity is not None else result.entity,
            success=success,
            exit_requested=exit_requested,
            data=data or {},
        )

    @staticmethod
    def _service_error_text(intent: Intent, exc: Exception) -> str:
        if isinstance(exc, LocationNotFoundError):
            return rb.error_text("weather_location")
        if isinstance(exc, WeatherServiceError):
            return rb.error_text("weather_service")
        if isinstance(exc, DisambiguationError):
            options = getattr(exc, "options", [])
            if options:
                examples = ", ".join(options[:3])
                return (
                    "That topic matches several Wikipedia articles - for "
                    f"example {examples}. Please be more specific."
                )
            return rb.error_text("wikipedia_disambiguation")
        if isinstance(exc, TopicNotFoundError):
            return rb.error_text("wikipedia_not_found")
        if isinstance(exc, WikipediaServiceError):
            return rb.error_text("wikipedia_service")
        if isinstance(exc, WebSearchError):
            return rb.error_text("browser_failed", str(exc))
        return rb.error_text("unexpected", str(exc))
