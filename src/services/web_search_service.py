"""Web search: build properly encoded search URLs and open them safely.

Security model:
- Only search-engine URLs constructed here are ever opened; results returned
  by a search engine are never fetched, executed or followed.
- URLs are validated (http/https + allowlisted host) before ``webbrowser``
  is invoked, and queries are percent-encoded with ``urllib.parse``.
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote_plus, urlparse

import webbrowser

from config import Config
from src.utils.helpers import get_logger, is_safe_http_url

logger = get_logger("web_search")


class WebSearchError(Exception):
    """Raised when a search URL cannot be built or opened safely."""


@dataclass
class SearchResult:
    """Outcome of one web-search request."""

    query: str
    url: str
    engine: str
    opened: bool


class WebSearchService:
    """Open encoded web-search queries in the user's default browser."""

    def __init__(self, config: type[Config] | None = None, browser=None) -> None:
        self.config = config or Config
        self._browser = browser or webbrowser  # injectable for tests

    # ------------------------------------------------------------------ API
    def build_search_url(self, query: str, engine: str | None = None) -> str:
        """Return a percent-encoded search URL for ``query``."""
        query = (query or "").strip()
        if not query:
            raise WebSearchError("The search query is empty.")
        if len(query) > 300:
            query = query[:300].strip()

        engine = (engine or self.config.SEARCH_ENGINE or "duckduckgo").lower()
        template = self.config.SEARCH_URLS.get(engine)
        if template is None:
            logger.info("Unknown engine '%s', falling back to duckduckgo", engine)
            engine = "duckduckgo"
            template = self.config.SEARCH_URLS[engine]
        return template.format(query=quote_plus(query))

    def search(self, query: str, engine: str | None = None) -> SearchResult:
        """Build the search URL, validate it and open it in the browser."""
        url = self.build_search_url(query, engine)
        engine = (engine or self.config.SEARCH_ENGINE or "duckduckgo").lower()
        opened = self.open_url(url)
        return SearchResult(query=query.strip(), url=url, engine=engine, opened=opened)

    def open_url(self, url: str, allowed_hosts: set[str] | None = None) -> bool:
        """Validate and open ``url`` in the default browser.

        Returns True on success, False when the browser refused the URL.
        Raises WebSearchError for URLs that fail validation.
        """
        allowed = allowed_hosts if allowed_hosts is not None else self._engine_hosts()
        if not is_safe_http_url(url, allowed_hosts=allowed):
            logger.warning("Blocked non-allowlisted URL: %s", url)
            raise WebSearchError("That URL is not on the allowlist.")

        try:
            opened = bool(self._browser.open(url, new=0, autoraise=True))
        except Exception as exc:  # webbrowser raises EnvironmentError variants
            logger.warning("Browser failed to open %s: %s", url, exc)
            raise WebSearchError("The browser could not be opened.") from exc
        if not opened:
            logger.warning("Browser reported failure for %s", url)
        return opened

    # ------------------------------------------------------------- internals
    def _engine_hosts(self) -> set[str]:
        hosts = set()
        for template in self.config.SEARCH_URLS.values():
            parsed = urlparse(template.replace("{query}", "x"))
            if parsed.hostname:
                hosts.add(parsed.hostname)
        return hosts
