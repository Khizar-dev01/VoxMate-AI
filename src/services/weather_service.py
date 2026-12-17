"""Weather lookups via the free Open-Meteo API.

Open-Meteo (https://open-meteo.com) requires no API key for non-commercial
use, which keeps VoxMate key-free. Two calls are made:

1. Geocoding  - convert a city name into latitude/longitude.
2. Forecast   - fetch the current weather block for those coordinates.

All network access is wrapped in timeouts and converted into a small set of
domain exceptions so callers never see raw ``requests`` errors.
"""

from __future__ import annotations

from dataclasses import dataclass

import requests

from config import Config
from src.utils.helpers import get_logger

logger = get_logger("weather")

# WMO weather interpretation codes used by Open-Meteo
WMO_WEATHER_CODES = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    56: "Light freezing drizzle",
    57: "Dense freezing drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    66: "Light freezing rain",
    67: "Heavy freezing rain",
    71: "Slight snowfall",
    73: "Moderate snowfall",
    75: "Heavy snowfall",
    77: "Snow grains",
    80: "Slight rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    85: "Slight snow showers",
    86: "Heavy snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm with slight hail",
    99: "Thunderstorm with heavy hail",
}

DEFAULT_DESCRIPTION = "Changeable conditions"


class WeatherServiceError(Exception):
    """Raised when the weather service cannot deliver usable data."""


class LocationNotFoundError(WeatherServiceError):
    """Raised when the geocoding service finds no match for a city."""


@dataclass
class WeatherResult:
    """Normalised current-weather snapshot."""

    location: str
    country: str | None
    temperature_c: float
    description: str
    feels_like_c: float | None = None
    humidity: int | None = None
    wind_kmh: float | None = None
    source_label: str = "Open-Meteo"
    source_url: str = "https://open-meteo.com/"


class WeatherService:
    """Fetch current weather from Open-Meteo with safe error handling."""

    def __init__(self, config: type[Config] | None = None, session=None) -> None:
        self.config = config or Config
        self._session = session or requests  # injectable for tests

    # ------------------------------------------------------------------ API
    def get_weather(self, city: str) -> WeatherResult:
        """Return the current weather for ``city``.

        Raises:
            LocationNotFoundError: if the city cannot be geocoded.
            WeatherServiceError: on network, timeout or malformed responses.
        """
        city = (city or "").strip()
        if not city:
            raise LocationNotFoundError("No location was provided.")
        if len(city) > 100 or any(ch in city for ch in "\r\n\t"):
            raise LocationNotFoundError("Invalid location text.")

        latitude, longitude, name, country = self._geocode(city)
        current = self._fetch_current(latitude, longitude)

        try:
            temperature = float(current["temperature_2m"])
        except (KeyError, TypeError, ValueError) as exc:
            raise WeatherServiceError("Weather response was missing temperature data.") from exc

        code = current.get("weather_code")
        description = WMO_WEATHER_CODES.get(_as_int(code), DEFAULT_DESCRIPTION)

        return WeatherResult(
            location=name,
            country=country,
            temperature_c=temperature,
            description=description,
            feels_like_c=_as_float(current.get("apparent_temperature")),
            humidity=_as_int(current.get("relative_humidity_2m")),
            wind_kmh=_as_float(current.get("wind_speed_10m")),
            source_label="Open-Meteo",
            source_url=self.config.WEATHER_HOME_URL,
        )

    # ------------------------------------------------------------- internals
    def _geocode(self, city: str) -> tuple[float, float, str, str | None]:
        params = {"name": city, "count": 1, "language": "en", "format": "json"}
        data = self._request(self.config.OPEN_METEO_GEOCODING_URL, params, city)
        results = data.get("results") or []
        if not results:
            raise LocationNotFoundError(f"No place named '{city}' was found.")
        first = results[0]
        try:
            latitude = float(first["latitude"])
            longitude = float(first["longitude"])
        except (KeyError, TypeError, ValueError) as exc:
            raise WeatherServiceError("Geocoding response was malformed.") from exc
        name = str(first.get("name") or city)
        country = first.get("country")
        return latitude, longitude, name, country

    def _fetch_current(self, latitude: float, longitude: float) -> dict:
        params = {
            "latitude": latitude,
            "longitude": longitude,
            "current": (
                "temperature_2m,apparent_temperature,relative_humidity_2m,"
                "weather_code,wind_speed_10m"
            ),
            "temperature_unit": self.config.TEMPERATURE_UNIT,
            "wind_speed_unit": self.config.WIND_SPEED_UNIT,
            "timezone": "auto",
        }
        data = self._request(self.config.OPEN_METEO_FORECAST_URL, params)
        current = data.get("current")
        if not isinstance(current, dict):
            raise WeatherServiceError("Weather response did not include current conditions.")
        return current

    def _request(self, url: str, params: dict, city: str | None = None) -> dict:
        try:
            response = self._session.get(
                url,
                params=params,
                headers={"User-Agent": self.config.USER_AGENT},
                timeout=self.config.REQUEST_TIMEOUT,
            )
        except requests.exceptions.Timeout as exc:
            logger.warning("Weather request timed out: %s", url)
            raise WeatherServiceError("The weather service took too long to respond.") from exc
        except requests.exceptions.ConnectionError as exc:
            logger.warning("Weather service unreachable: %s", url)
            raise WeatherServiceError("Could not connect to the weather service.") from exc
        except requests.exceptions.RequestException as exc:
            logger.warning("Weather request failed: %s", exc)
            raise WeatherServiceError("The weather request failed.") from exc

        if response.status_code != 200:
            logger.warning("Weather API HTTP %s for %s", response.status_code, url)
            if response.status_code == 404 and city:
                raise LocationNotFoundError(f"No place named '{city}' was found.")
            raise WeatherServiceError(
                f"The weather service returned HTTP {response.status_code}."
            )
        try:
            return response.json()
        except ValueError as exc:
            raise WeatherServiceError("The weather service sent an invalid response.") from exc


def _as_float(value) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _as_int(value) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None
