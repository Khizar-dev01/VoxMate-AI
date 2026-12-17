"""Small shared helpers: logging, text utilities, URL validation."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from urllib.parse import urlparse

_URL_RE = re.compile(r"https?://\S+")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def setup_logging(log_file: Path | None = None, level: int = logging.INFO) -> None:
    """Configure root logging with a console handler (and an optional file)."""
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if log_file is not None:
        try:
            log_file.parent.mkdir(parents=True, exist_ok=True)
            handlers.append(logging.FileHandler(log_file, encoding="utf-8"))
        except OSError:  # read-only install dir etc. - console logging still works
            pass
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=handlers,
        force=True,
    )


def get_logger(name: str) -> logging.Logger:
    """Return a namespaced logger (root configured by :func:`setup_logging`)."""
    return logging.getLogger(f"voxmate.{name}")


def truncate_text(text: str, max_chars: int, suffix: str = "...") -> str:
    """Shorten ``text`` to ``max_chars`` characters on a word boundary."""
    text = " ".join(text.split())
    if len(text) <= max_chars:
        return text
    cut = text[: max_chars - len(suffix)].rsplit(" ", 1)[0]
    return f"{cut}{suffix}"


def first_sentences(text: str, max_sentences: int = 3, max_chars: int = 320) -> str:
    """Return the first sentences of ``text`` within the given limits."""
    text = " ".join(text.split())
    if not text:
        return ""
    sentences = _SENTENCE_SPLIT_RE.split(text)
    result = ""
    for sentence in sentences[:max_sentences]:
        if len(result) + len(sentence) + 1 > max_chars and result:
            break
        result = f"{result} {sentence}".strip()
    return result or truncate_text(text, max_chars)


def strip_urls(text: str) -> str:
    """Remove http(s) URLs from ``text`` (used to build spoken responses)."""
    return _URL_RE.sub("", text)


def is_safe_http_url(url: str, allowed_hosts: set[str] | None = None) -> bool:
    """Validate that ``url`` is a well-formed http(s) URL.

    When ``allowed_hosts`` is given the hostname must belong to that set -
    VoxMate only ever opens URLs it constructs itself from allowlists.
    """
    if not url or not isinstance(url, str):
        return False
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False
    if allowed_hosts is not None:
        host = (parsed.hostname or "").lower()
        if host not in {h.lower() for h in allowed_hosts}:
            return False
    return True


def title_case(text: str) -> str:
    """Title-case a phrase while keeping short connector words lowercase."""
    small = {"a", "an", "the", "of", "for", "and", "in", "on", "with"}
    words = text.split()
    if not words:
        return text
    cased = [w if i > 0 and w.lower() in small else w.capitalize() for i, w in enumerate(words)]
    cased[0] = cased[0].capitalize()
    return " ".join(cased)
