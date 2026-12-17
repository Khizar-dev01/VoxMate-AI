"""Allowlisted desktop automation.

VoxMate deliberately supports only a small, explicit set of desktop actions.
Every launch uses an exact argv list resolved from ``config.APP_ALLOWLIST``;
``shell=True`` is never used, user-supplied strings are never passed to a
shell, and no destructive operation (delete, move, write) exists in this
module at all.

Actions flagged ``requires_confirmation`` must receive an explicit ``True``
from a confirmation callback before they run - this is the hook for future
actions with significant system impact.
"""

from __future__ import annotations

import platform
import subprocess
from dataclasses import dataclass
from typing import Callable

import webbrowser

from config import Config
from src.utils.helpers import get_logger

logger = get_logger("system_tasks")


class AutomationError(Exception):
    """Base class for automation failures."""


class UnsupportedAppError(AutomationError):
    """Raised when an application is not on the allowlist."""


class AppLaunchError(AutomationError):
    """Raised when an allowlisted launch fails at the OS level."""


@dataclass
class LaunchResult:
    """Outcome of one automation action."""

    success: bool
    message: str
    display_name: str


def _default_popen(argv: list[str]):
    """Single point where processes are started (argv list, never a shell)."""
    return subprocess.Popen(argv)


class SystemTasks:
    """Launch allowlisted applications and websites."""

    def __init__(
        self,
        config: type[Config] | None = None,
        platform_name: str | None = None,
        popen: Callable[[list[str]], object] | None = None,
        browser=None,
    ) -> None:
        self.config = config or Config
        system = (platform_name or platform.system()).lower()
        self.platform = (
            "windows" if system == "windows"
            else "darwin" if system == "darwin"
            else "linux"
        )
        self._popen = popen or _default_popen
        self._browser = browser or webbrowser  # injectable for tests

    # ------------------------------------------------------------------ API
    def launch_app(
        self,
        key: str,
        confirm_callback: Callable[[str], bool] | None = None,
        allowlist: dict | None = None,
    ) -> LaunchResult:
        """Launch an allowlisted application.

        Args:
            key: allowlist key, e.g. ``notepad`` or ``file explorer``.
            confirm_callback: optional ``bool`` callback; when the entry sets
                ``requires_confirmation`` the action only proceeds if the
                callback returns True for the display name.
            allowlist: optional override (used by automated tests).
        """
        allowlist = allowlist or self.config.APP_ALLOWLIST
        entry = allowlist.get((key or "").strip().lower())
        if not entry:
            raise UnsupportedAppError(f"'{key}' is not an allowlisted application.")
        display = entry.get("display", key)

        if entry.get("requires_confirmation"):
            confirmed = bool(confirm_callback(display)) if confirm_callback else False
            if not confirmed:
                logger.info("User declined confirmation for %s", display)
                return LaunchResult(False, f"Cancelled opening {display}.", display)

        if entry.get("special") == "webbrowser":
            return self._open_browser_home(display)

        argv = entry.get(self.platform) or entry.get("windows")
        if not argv:
            raise AppLaunchError(
                f"{display} has no launch command for this platform."
            )

        logger.info("Launching %s via %s", display, argv)
        try:
            self._popen(list(argv))
        except FileNotFoundError as exc:
            raise AppLaunchError(
                f"{display} is not available on this system."
            ) from exc
        except OSError as exc:
            raise AppLaunchError(f"{display} could not be launched.") from exc
        return LaunchResult(True, f"Launching {display}.", display)

    def open_website(self, key: str) -> LaunchResult:
        """Open an allowlisted website in the default browser."""
        url = self.config.WEBSITE_ALLOWLIST.get((key or "").strip().lower())
        if not url:
            raise UnsupportedAppError(f"'{key}' is not an allowlisted website.")
        display = key.strip().title()
        logger.info("Opening website %s -> %s", display, url)
        try:
            opened = bool(self._browser.open(url, new=0, autoraise=True))
        except Exception as exc:
            raise AppLaunchError("The browser could not be opened.") from exc
        if not opened:
            raise AppLaunchError("The browser refused to open the website.")
        return LaunchResult(True, f"Opening {display}.", display)

    def get_supported_apps(self) -> list[str]:
        """Display names of all allowlisted applications."""
        return [details["display"] for details in self.config.APP_ALLOWLIST.values()]

    def get_supported_websites(self) -> list[str]:
        """Keys of all allowlisted websites."""
        return sorted(self.config.WEBSITE_ALLOWLIST)

    # ------------------------------------------------------------- internals
    def _open_browser_home(self, display: str) -> LaunchResult:
        url = self.config.BROWSER_HOME_URL
        try:
            opened = bool(self._browser.open(url, new=0, autoraise=True))
        except Exception as exc:
            raise AppLaunchError("The browser could not be opened.") from exc
        if not opened:
            raise AppLaunchError("The browser refused to open.")
        return LaunchResult(True, f"Opening the {display}.", display)
