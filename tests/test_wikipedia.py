"""Wikipedia service tests - MediaWiki/REST calls are fully mocked."""

from __future__ import annotations

import pytest
import requests

from config import Config
from src.services.wikipedia_service import (
    DisambiguationError,
    TopicNotFoundError,
    WikipediaService,
    WikipediaServiceError,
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
    def __init__(self, queue):
        self.queue = list(queue)
        self.calls = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append({"url": url, "params": params, "headers": headers, "timeout": timeout})
        item = self.queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


OPENSEARCH_OK = FakeResponse(200, [
    "alan turing",
    ["Alan Turing", "Alan Turing (film)"],
    ["mathematician", "film"],
    ["https://en.wikipedia.org/wiki/Alan_Turing"],
])
SUMMARY_OK = FakeResponse(200, {
    "title": "Alan Turing",
    "type": "standard",
    "extract": "Alan Turing was a pioneering mathematician and computer scientist.",
    "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Alan_Turing"}},
})


def make_service(queue):
    return WikipediaService(session=FakeSession(queue))


def test_lookup_success():
    service = make_service([OPENSEARCH_OK, SUMMARY_OK])
    result = service.lookup("alan turing")
    assert result.title == "Alan Turing"
    assert "mathematician" in result.summary
    assert result.url == "https://en.wikipedia.org/wiki/Alan_Turing"
    assert result.source_label == "Wikipedia"


def test_request_carries_timeout_and_user_agent():
    service = make_service([OPENSEARCH_OK, SUMMARY_OK])
    service.lookup("alan turing")
    call = service._session.calls[0]
    assert call["timeout"] == Config.REQUEST_TIMEOUT
    assert call["headers"]["User-Agent"] == Config.USER_AGENT


def test_empty_topic_rejected():
    service = make_service([])
    with pytest.raises(TopicNotFoundError):
        service.lookup("   ")


def test_no_matching_titles():
    service = make_service([FakeResponse(200, ["topic", [], [], []])])
    with pytest.raises(TopicNotFoundError):
        service.lookup("zzzqqq")


def test_disambiguation_lists_alternatives():
    summary = FakeResponse(200, {
        "title": "Mercury", "type": "disambiguation", "extract": "... may refer to ..."
    })
    service = make_service([OPENSEARCH_OK, summary])
    with pytest.raises(DisambiguationError) as excinfo:
        service.lookup("mercury")
    assert "Alan Turing (film)" in excinfo.value.options


def test_disambiguation_without_alternatives_uses_extract():
    opensearch = FakeResponse(200, ["mercury", ["Mercury"], [""], ["u"]])
    summary = FakeResponse(200, {
        "title": "Mercury", "type": "disambiguation",
        "extract": "Mercury commonly refers to:\n - Mercury (planet)\n - Mercury (element)",
    })
    service = make_service([opensearch, summary])
    with pytest.raises(DisambiguationError) as excinfo:
        service.lookup("mercury")
    assert "Mercury (planet)" in excinfo.value.options


def test_summary_404_is_topic_not_found():
    service = make_service([OPENSEARCH_OK, FakeResponse(404)])
    with pytest.raises(TopicNotFoundError):
        service.lookup("alan turing")


def test_summary_server_error():
    service = make_service([OPENSEARCH_OK, FakeResponse(500)])
    with pytest.raises(WikipediaServiceError) as excinfo:
        service.lookup("alan turing")
    assert "500" in str(excinfo.value)


def test_timeout_raises_service_error():
    service = make_service([requests.exceptions.Timeout()])
    with pytest.raises(WikipediaServiceError) as excinfo:
        service.lookup("alan turing")
    assert "too long" in str(excinfo.value)


def test_malformed_opensearch_payload():
    service = make_service([FakeResponse(200, {"error": "bad"})])
    with pytest.raises(WikipediaServiceError):
        service.lookup("alan turing")


def test_invalid_json():
    service = make_service([FakeResponse(200, bad_json=True)])
    with pytest.raises(WikipediaServiceError):
        service.lookup("alan turing")


def test_empty_extract_is_not_found():
    summary = FakeResponse(200, {"title": "X", "type": "standard", "extract": ""})
    service = make_service([OPENSEARCH_OK, summary])
    with pytest.raises(TopicNotFoundError):
        service.lookup("alan turing")


def test_summary_url_contains_encoded_title():
    service = make_service([OPENSEARCH_OK, SUMMARY_OK])
    service.lookup("alan turing")
    second_call = service._session.calls[1]
    assert "Alan_Turing" in second_call["url"]
