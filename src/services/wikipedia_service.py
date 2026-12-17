"""Wikipedia lookups via the official MediaWiki / REST APIs.

Two calls are made:

1. ``action=opensearch``  - resolve the spoken topic to real article titles
   (fuzzy matching, returns up to five candidates).
2. REST page summary      - fetch a plain-text intro extract for the best
   candidate, plus the desktop article URL.

Disambiguation pages are detected and reported so the assistant can ask the
user to be more specific. No API key is required; a descriptive User-Agent is
sent as requested by the Wikimedia API etiquette.
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote

import requests

from config import Config
from src.utils.helpers import get_logger

logger = get_logger("wikipedia")

_MAX_TITLE_LENGTH = 100


class WikipediaServiceError(Exception):
    """Raised when Wikipedia cannot deliver usable data."""


class TopicNotFoundError(WikipediaServiceError):
    """Raised when no matching Wikipedia article exists."""


class DisambiguationError(WikipediaServiceError):
    """Raised when the topic matches several possible articles."""

    def __init__(self, topic: str, options: list[str]) -> None:
        self.topic = topic
        self.options = options[:5]
        detail = ", ".join(self.options) if self.options else "multiple articles"
        super().__init__(f"'{topic}' matches several articles: {detail}")


@dataclass
class WikiResult:
    """A resolved Wikipedia article summary."""

    title: str
    summary: str
    url: str
    source_label: str = "Wikipedia"
    source_url: str = "https://en.wikipedia.org/"


class WikipediaService:
    """Search and summarise Wikipedia articles with safe error handling."""

    def __init__(self, config: type[Config] | None = None, session=None) -> None:
        self.config = config or Config
        self._session = session or requests  # injectable for tests

    # ------------------------------------------------------------------ API
    def lookup(self, topic: str) -> WikiResult:
        """Return a short summary for ``topic``.

        Raises:
            TopicNotFoundError: if no article matches.
            DisambiguationError: if the topic is ambiguous.
            WikipediaServiceError: on network, timeout or malformed responses.
        """
        topic = (topic or "").strip()
        if not topic:
            raise TopicNotFoundError("No search topic was provided.")
        if len(topic) > _MAX_TITLE_LENGTH:
            topic = topic[:_MAX_TITLE_LENGTH].strip()

        titles = self._search_titles(topic)
        if not titles:
            raise TopicNotFoundError(f"No Wikipedia article matches '{topic}'.")

        primary = titles[0]
        summary_data = self._fetch_summary(primary)
        page_type = summary_data.get("type")

        if page_type == "disambiguation":
            alternatives = [t for t in titles[1:] if t.lower() != primary.lower()]
            if not alternatives:
                alternatives = _options_from_extract(summary_data.get("extract", ""))
            raise DisambiguationError(topic, alternatives)
        if page_type not in (None, "standard"):
            raise TopicNotFoundError(f"'{topic}' does not resolve to a readable article.")

        extract = (summary_data.get("extract") or "").strip()
        if not extract:
            raise TopicNotFoundError(f"No summary is available for '{topic}'.")

        url = (
            summary_data.get("content_urls", {})
            .get("desktop", {})
            .get("page")
            or f"{self.config.WIKIPEDIA_HOME_URL}wiki/{quote(primary.replace(' ', '_'))}"
        )
        return WikiResult(
            title=str(summary_data.get("title") or primary),
            summary=extract,
            url=url,
            source_label="Wikipedia",
            source_url=self.config.WIKIPEDIA_HOME_URL,
        )

    # ------------------------------------------------------------- internals
    def _headers(self) -> dict:
        return {"User-Agent": self.config.USER_AGENT}

    def _search_titles(self, topic: str) -> list[str]:
        params = {
            "action": "opensearch",
            "search": topic,
            "limit": 5,
            "namespace": 0,
            "format": "json",
        }
        try:
            response = self._session.get(
                self.config.WIKIPEDIA_OPENSEARCH_URL,
                params=params,
                headers=self._headers(),
                timeout=self.config.REQUEST_TIMEOUT,
            )
        except requests.exceptions.Timeout as exc:
            raise WikipediaServiceError("Wikipedia took too long to respond.") from exc
        except requests.exceptions.RequestException as exc:
            logger.warning("Wikipedia search failed: %s", exc)
            raise WikipediaServiceError("Could not connect to Wikipedia.") from exc

        if response.status_code != 200:
            raise WikipediaServiceError(
                f"Wikipedia returned HTTP {response.status_code}."
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise WikipediaServiceError("Wikipedia sent an invalid search response.") from exc

        if not isinstance(payload, list) or len(payload) < 2:
            raise WikipediaServiceError("Wikipedia search response was malformed.")
        titles = payload[1]
        if not isinstance(titles, list):
            raise WikipediaServiceError("Wikipedia search response was malformed.")
        return [str(title) for title in titles if title]

    def _fetch_summary(self, title: str) -> dict:
        url = self.config.WIKIPEDIA_SUMMARY_URL.format(
            title=quote(title.strip().replace(" ", "_"), safe="")
        )
        try:
            response = self._session.get(
                url, headers=self._headers(), timeout=self.config.REQUEST_TIMEOUT
            )
        except requests.exceptions.Timeout as exc:
            raise WikipediaServiceError("Wikipedia took too long to respond.") from exc
        except requests.exceptions.RequestException as exc:
            logger.warning("Wikipedia summary failed: %s", exc)
            raise WikipediaServiceError("Could not connect to Wikipedia.") from exc

        if response.status_code == 404:
            raise TopicNotFoundError(f"No Wikipedia article named '{title}' was found.")
        if response.status_code != 200:
            raise WikipediaServiceError(
                f"Wikipedia returned HTTP {response.status_code}."
            )
        try:
            return response.json()
        except ValueError as exc:
            raise WikipediaServiceError("Wikipedia sent an invalid summary response.") from exc


def _options_from_extract(extract: str) -> list[str]:
    """Extract candidate titles from a disambiguation page intro if needed."""
    options = []
    for line in extract.splitlines():
        line = line.strip(" -*.")
        if line and "may refer to" not in line.lower() and len(line) < 80:
            options.append(line.split(" - ")[0].strip())
        if len(options) >= 4:
            break
    return options
