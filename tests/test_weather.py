"""Weather service tests - Open-Meteo requests are fully mocked."""

from __future__ import annotations

import pytest
import requests

from config import Config
from src.services.weather_service import (
    LocationNotFoundError,
    WeatherService,
    WeatherServiceError,
    WMO_WEATHER_CODES,
)


class FakeResponse:
    def __init__(self, status_code=200, json_data=None, bad_json=False):
        self.status_code = status_code
        self._json = json_data
        self._bad_json = bad_json

    def json(self):
        if self._bad_json:
            raise ValueError("not JSON")
        return self._json


class FakeSession:
    """Returns queued responses/exceptions in call order and records kwargs."""

    def __init__(self, queue):
        self.queue = list(queue)
        self.calls = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append({"url": url, "params": params, "headers": headers, "timeout": timeout})
        item = self.queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


GEOCODE_OK = FakeResponse(200, {
    "results": [{
        "latitude": 33.6844, "longitude": 73.0479,
        "name": "Islamabad", "country": "Pakistan",
    }]
})
FORECAST_OK = FakeResponse(200, {
    "current": {
        "temperature_2m": 22.4,
        "apparent_temperature": 23.1,
        "relative_humidity_2m": 56,
        "weather_code": 2,
        "wind_speed_10m": 9.7,
    }
})


def make_service(queue):
    return WeatherService(session=FakeSession(queue))


def test_full_lookup_success():
    service = make_service([GEOCODE_OK, FORECAST_OK])
    result = service.get_weather("Islamabad")
    assert result.location == "Islamabad"
    assert result.country == "Pakistan"
    assert result.temperature_c == pytest.approx(22.4)
    assert result.feels_like_c == pytest.approx(23.1)
    assert result.humidity == 56
    assert result.wind_kmh == pytest.approx(9.7)
    assert result.description == "Partly cloudy"
    assert result.source_label == "Open-Meteo"
    assert result.source_url.startswith("https://open-meteo.com")


def test_request_timeout_is_enforced():
    service = make_service([GEOCODE_OK, FORECAST_OK])
    service.get_weather("Islamabad")
    session = service._session
    assert session.calls[0]["timeout"] == Config.REQUEST_TIMEOUT
    assert session.calls[0]["headers"]["User-Agent"] == Config.USER_AGENT


def test_geocode_unknown_location():
    service = make_service([FakeResponse(200, {"results": []})])
    with pytest.raises(LocationNotFoundError):
        service.get_weather("Nowhereland")


def test_empty_city_rejected():
    service = make_service([])
    with pytest.raises(LocationNotFoundError):
        service.get_weather("   ")


def test_invalid_city_text_rejected():
    service = make_service([])
    with pytest.raises(LocationNotFoundError):
        service.get_weather("Is\tlamabad")


def test_geocode_timeout():
    service = make_service([requests.exceptions.Timeout()])
    with pytest.raises(WeatherServiceError) as excinfo:
        service.get_weather("Islamabad")
    assert "took too long" in str(excinfo.value)


def test_geocode_connection_error():
    service = make_service([requests.exceptions.ConnectionError("dns")])
    with pytest.raises(WeatherServiceError):
        service.get_weather("Islamabad")


def test_geocode_http_error():
    service = make_service([FakeResponse(500)])
    with pytest.raises(WeatherServiceError) as excinfo:
        service.get_weather("Islamabad")
    assert "500" in str(excinfo.value)


def test_forecast_http_error():
    service = make_service([GEOCODE_OK, FakeResponse(503)])
    with pytest.raises(WeatherServiceError) as excinfo:
        service.get_weather("Islamabad")
    assert "503" in str(excinfo.value)


def test_forecast_missing_current_block():
    service = make_service([GEOCODE_OK, FakeResponse(200, {"timezone": "auto"})])
    with pytest.raises(WeatherServiceError):
        service.get_weather("Islamabad")


def test_forecast_missing_temperature():
    payload = FakeResponse(200, {"current": {"weather_code": 0}})
    service = make_service([GEOCODE_OK, payload])
    with pytest.raises(WeatherServiceError):
        service.get_weather("Islamabad")


def test_invalid_json_response():
    service = make_service([GEOCODE_OK, FakeResponse(200, bad_json=True)])
    with pytest.raises(WeatherServiceError) as excinfo:
        service.get_weather("Islamabad")
    assert "invalid" in str(excinfo.value)


def test_geocode_malformed_result():
    payload = FakeResponse(200, {"results": [{"name": "X"}]})  # no coordinates
    service = make_service([payload])
    with pytest.raises(WeatherServiceError):
        service.get_weather("X")


def test_weather_code_mapping():
    assert WMO_WEATHER_CODES[0] == "Clear sky"
    assert WMO_WEATHER_CODES[3] == "Overcast"
    assert WMO_WEATHER_CODES[61] == "Slight rain"
    assert WMO_WEATHER_CODES[95] == "Thunderstorm"
    assert WMO_WEATHER_CODES[99] == "Thunderstorm with heavy hail"


def test_unknown_weather_code_falls_back():
    payload = FakeResponse(200, {"current": {
        "temperature_2m": 10.0, "weather_code": 1234,
    }})
    service = make_service([GEOCODE_OK, payload])
    result = service.get_weather("Islamabad")
    assert result.description == "Changeable conditions"
