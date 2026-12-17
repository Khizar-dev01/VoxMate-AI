"""Dark professional theme: palette, fonts and shared style tokens."""

from __future__ import annotations

import tkinter.font as tkfont


class Theme:
    """Single source of truth for the VoxMate visual language."""

    # surfaces
    BG = "#12141c"          # window background
    PANEL = "#191c27"       # cards / panels
    PANEL_ALT = "#20242f"   # buttons, secondary surfaces
    INPUT_BG = "#232836"    # text inputs
    BORDER = "#2a3040"

    # text
    TEXT = "#e8eaf2"
    TEXT_DIM = "#9aa1b5"

    # accents
    ACCENT = "#4f8cff"
    ACCENT_SOFT = "#7fb0ff"
    ACCENT_DARK = "#3a6fd8"
    SUCCESS = "#3ecf8e"
    WARNING = "#f5b942"
    ERROR = "#f2705f"
    SPEAKING = "#b48cff"

    # assistant states -> status dot colour
    STATE_COLORS = {
        "idle": SUCCESS,
        "listening": WARNING,
        "processing": ACCENT,
        "speaking": SPEAKING,
    }

    FONT_STACK = ("Segoe UI", "DejaVu Sans", "Helvetica", "Arial")


def pick_family(root) -> str:
    """Return the first installed font family from the preferred stack."""
    available = set(tkfont.families(root))
    for family in Theme.FONT_STACK:
        if family in available:
            return family
    return "Helvetica"


def build_fonts(root) -> dict:
    """Create the named font set used across the window."""
    family = pick_family(root)
    return {
        "title": tkfont.Font(family=family, size=18, weight="bold"),
        "tagline": tkfont.Font(family=family, size=10),
        "h2": tkfont.Font(family=family, size=9, weight="bold"),
        "body": tkfont.Font(family=family, size=10),
        "body_bold": tkfont.Font(family=family, size=10, weight="bold"),
        "transcript": tkfont.Font(family=family, size=13),
        "small": tkfont.Font(family=family, size=8),
        "button": tkfont.Font(family=family, size=10, weight="bold"),
        "big_button": tkfont.Font(family=family, size=11, weight="bold"),
    }
