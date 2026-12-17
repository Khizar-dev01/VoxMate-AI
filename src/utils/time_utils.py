"""Time and date helpers used by the time/date intents."""

from __future__ import annotations

from datetime import datetime


def now_local() -> datetime:
    """Return the current local datetime."""
    return datetime.now()


def current_time_text(dt: datetime | None = None) -> str:
    """Human readable 12-hour clock, e.g. ``3:45 PM`` (leading zero removed)."""
    dt = dt or now_local()
    return dt.strftime("%I:%M %p").lstrip("0")


def current_date_text(dt: datetime | None = None) -> str:
    """Human readable date, e.g. ``Monday, December 14, 2026``.

    Uses ``dt.day`` instead of ``%-d`` so the format works on Windows too.
    """
    dt = dt or now_local()
    return f"{dt.strftime('%A, %B')} {dt.day}, {dt.year}"


def greeting_word(dt: datetime | None = None) -> str:
    """Return ``morning`` / ``afternoon`` / ``evening`` for the given time."""
    dt = dt or now_local()
    if dt.hour < 12:
        return "morning"
    if dt.hour < 17:
        return "afternoon"
    return "evening"
