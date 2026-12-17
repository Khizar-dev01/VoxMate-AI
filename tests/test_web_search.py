"""Web search tests: URL encoding, allowlist validation, browser mocking."""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

import pytest

from config import Config
from src.services.web_search_service import (
    SearchResult,
    WebSearchError,
    WebSearchService,
)


class FakeBrowser:
    def __init__(self, opened=True, raises=False):
        self.opened_flag = opened
        self.raises = raises
        self.urls = []

    def open(self, url, new=0, autoraise=True):
        self.urls.append(url)
        if self.raises:
            raise OSError("no browser")
        return self.opened_flag


def make_service(browser):
    return WebSearchService(browser=browser)


def test_default_engine_duckduckgo():
    browser = FakeBrowser()
    service = make_service(browser)
    url = service.build_search_url("python programming")
    assert url == "https://duckduckgo.com/?q=python+programming"


def test_google_engine():
    service = make_service(FakeBrowser())
    url = service.build_search_url("python programming", engine="google")
    assert url == "https://www.google.com/search?q=python+programming"


def test_unknown_engine_falls_back_to_default():
    service = make_service(FakeBrowser())
    url = service.build_search_url("kittens", engine="yahoo")
    assert url.startswith("https://duckduckgo.com/")


def test_special_characters_are_percent_encoded():
    service = make_service(FakeBrowser())
    url = service.build_search_url("python & data 100%")
    query = parse_qs(urlparse(url).query)["q"][0]
    assert query == "python & data 100%"
    assert "&" not in urlparse(url).query.split("q=")[1].split("%")[0] + "%"


def test_urlencoded_query_round_trips():
    service = make_service(FakeBrowser())
    url = service.build_search_url("machine learning tutorials")
    result = service.search("machine learning tutorials")
    assert isinstance(result, SearchResult)
    assert result.query == "machine learning tutorials"


def test_empty_query_rejected():
    service = make_service(FakeBrowser())
    with pytest.raises(WebSearchError):
        service.build_search_url("   ")


def test_overlong_query_is_truncated():
    service = make_service(FakeBrowser())
    url = service.build_search_url("x" * 500)
    query = parse_qs(urlparse(url).query)["q"][0]
    assert len(query) <= 300


def test_search_opens_browser_once():
    browser = FakeBrowser()
    service = make_service(browser)
    result = service.search("python tutorials")
    assert result.opened is True
    assert browser.urls == [result.url]
    assert len(browser.urls) == 1


def test_browser_refusal_is_reported():
    service = make_service(FakeBrowser(opened=False))
    result = service.search("python tutorials")
    assert result.opened is False


def test_browser_exception_is_wrapped():
    service = make_service(FakeBrowser(raises=True))
    with pytest.raises(WebSearchError):
        service.search("python tutorials")


def test_non_allowlisted_url_is_blocked():
    browser = FakeBrowser()
    service = make_service(browser)
    with pytest.raises(WebSearchError):
        service.open_url("javascript:alert(1)")
    with pytest.raises(WebSearchError):
        service.open_url("file:///etc/passwd")
    assert browser.urls == []


def test_search_result_carries_query_and_url():
    service = make_service(FakeBrowser())
    result = service.search("latest technology news")
    assert "latest+technology+news" in result.url
    assert result.engine == Config.SEARCH_ENGINE
