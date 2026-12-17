"""Intent recognition and entity extraction.

Converts a raw voice transcript into a structured :class:`IntentResult`.
The implementation is deliberately dependency-free (regex + keyword rules
only) so it is fast, easy to test and beginner friendly.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum

from config import Config
from src.utils.helpers import get_logger

logger = get_logger("intent_parser")


class Intent(str, Enum):
    """Intents supported by VoxMate AI."""

    GREETING = "greeting"
    TIME = "time"
    DATE = "date"
    WEATHER = "weather"
    WIKIPEDIA = "wikipedia"
    WEB_SEARCH = "web_search"
    OPEN_WEBSITE = "open_website"
    OPEN_APP = "open_app"
    HELP = "help"
    EXIT = "exit"
    UNKNOWN = "unknown"


@dataclass
class IntentResult:
    """Outcome of parsing one spoken/typed command."""

    intent: Intent
    entity: str | None = None
    confidence: float = 0.0
    normalized_text: str = ""
    meta: dict = field(default_factory=dict)

    @property
    def intent_name(self) -> str:
        return self.intent.value.replace("_", " ")


# --------------------------------------------------------------------------
# Text normalisation
# --------------------------------------------------------------------------

_CONTRACTIONS = {
    "what's": "what is",
    "whats": "what is",
    "where's": "where is",
    "who's": "who is",
    "how's": "how is",
    "it's": "it is",
    "that's": "that is",
    "today's": "today",
    "let's": "let us",
}

_LEADING_FILLER_RE = re.compile(
    r"^(?:hey|hi|hello|okay|ok|yo|please|could\s+you|can\s+you|would\s+you)"
    r"(?:\s+(?:voxmate|assistant))?\s+",
    re.IGNORECASE,
)
_VOXMATE_PREFIX_RE = re.compile(r"^voxmate[,\s]+", re.IGNORECASE)
_TRAILING_FILLER_RE = re.compile(
    r"[\s,]*(?:please|thanks|thank\s+you|right\s+now|now|today|currently|"
    r"for\s+me|for\s+us)[\s,.!]*$",
    re.IGNORECASE,
)


def normalize_text(text: str) -> str:
    """Lower-case, expand common contractions and strip punctuation/fillers."""
    text = (text or "").strip().lower()
    for contraction, expansion in _CONTRACTIONS.items():
        text = re.sub(
            rf"\b{re.escape(contraction)}\b", expansion, text, flags=re.IGNORECASE
        )
    text = re.sub(r"[^a-z0-9\s'-]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()

    changed = True
    while changed and text:
        changed = False
        stripped = _LEADING_FILLER_RE.sub("", text)
        if stripped != text:
            text, changed = stripped, True
        stripped = _VOXMATE_PREFIX_RE.sub("", text)
        if stripped != text:
            text, changed = stripped, True
        stripped = _TRAILING_FILLER_RE.sub("", text)
        if stripped != text:
            text, changed = stripped, True
    return text.strip()


# --------------------------------------------------------------------------
# Per-intent patterns (checked in priority order)
# --------------------------------------------------------------------------

_EXIT_RE = re.compile(
    r"^(?:goodbye|good\s+bye|bye\s*bye|bye|exit|quit|shut\s*down|shutdown|"
    r"see\s+you|that\s+is\s+all|end\s+session|close\s+the\s+app)\b",
)
_HELP_SEARCH_RE = re.compile(r"^help\s+me\s+(?:find|search(?:\s+for)?|look\s+up)\s+(.+)$")
_HELP_RE = re.compile(
    r"\b(?:what\s+can\s+you\s+do|help|available\s+commands|commands|"
    r"what\s+do\s+you\s+support|your\s+features|how\s+do\s+you\s+work|"
    r"what\s+are\s+you)\b"
)
_TIME_RE = re.compile(
    r"\b(?:what\s+time|what\s+is\s+the\s+time|current\s+time|time\s+is\s+it|"
    r"tell\s+me\s+the\s+time|time\s+now|time\s+kya)\b"
)
_DATE_RE = re.compile(
    r"\b(?:what\s+date|what\s+is\s+the\s+date|date\s+today|today\s+date|"
    r"current\s+date|tell\s+me\s+(?:the\s+|today\s+)?date|what\s+day"
    r"(?:\s+is\s+it)?)\b"
)
_WEATHER_RE = re.compile(
    r"\b(?:weather|temperature|forecast|raining|rain|humid|humidity|"
    r"how\s+(?:hot|cold|warm)\s+is\s+it)\b"
)
_WEATHER_LOCATION_RE = re.compile(r"\b(?:in|for|at|of)\s+([a-z][a-z\s-]{1,49})\s*$")

_WIKIPEDIA_PATTERNS: list[tuple[re.Pattern[str], int]] = [
    (re.compile(r"^search\s+wikipedia\s+for\s+(.+)$"), 1),
    (re.compile(r"^wikipedia\s+(.+)$"), 1),
    (re.compile(r"^who\s+(?:is|was|are|were)\s+(.+)$"), 1),
    (re.compile(r"^what\s+(?:is|was|are|were)\s+(?:a|an|the)?\s*(.+)$"), 1),
    (re.compile(r"^(?:tell\s+me\s+|explain\s+|give\s+me\s+|share\s+)?(?:info(?:rmation)?\s+|details?\s+)?about\s+(.+)$"), 1),
    (re.compile(r"^define\s+(.+)$"), 1),
]

_WEB_SEARCH_PATTERNS: list[tuple[re.Pattern[str], int]] = [
    (re.compile(r"^(?:search|search\s+the\s+web|search\s+the\s+internet|search\s+online|search\s+google)\s+(?:the\s+web\s+for\s+|the\s+internet\s+for\s+|the\s+web\s+|for\s+|about\s+|up\s+)?(.+)$"), 1),
    (re.compile(r"^(?:find|look\s+up|google|browse)\s+(?:for\s+)?(.+)$"), 1),
]

_OPEN_RE = re.compile(r"^(?:open|launch|start|run|go\s+to|visit|show\s+me)\s+(.+)$")

_GREETING_RE = re.compile(
    r"^(?:hello|hi|hiya|hey|yo|greetings|good\s+(?:morning|afternoon|evening)|"
    r"assalam(?:\s*o|\s*o)?\s*alaikum|salam)\b",
)
_GREETING_KEYWORDS_RE = re.compile(
    r"\b(?:time|date|weather|who|search|open|help|exit|define|about|find|"
    r"temperature|launch|start|run|visit|quit|tell)\b"
)

_WIKI_ENTITY_TAIL_RE = re.compile(
    r"[\s,]*(?:on|from|via|in)?\s*wikipedia[\s,.!]*$|[\s,.!]*$", re.IGNORECASE
)


def _clean_wiki_entity(entity: str) -> str:
    entity = _WIKI_ENTITY_TAIL_RE.sub("", entity.strip()).strip()
    return entity


def _clean_search_entity(entity: str) -> str:
    entity = re.sub(r"[\s,]*(?:on\s+the\s+web|online|please)[\s,.!]*$", "", entity.strip())
    return entity.strip()


class IntentParser:
    """Rule based intent classifier and entity extractor."""

    def __init__(self, config: type[Config] | None = None) -> None:
        self.config = config or Config
        self._app_lookup: dict[str, str] = {}
        for key in self.config.APP_ALLOWLIST:
            self._app_lookup[key] = key
        for alias, key in self.config.APP_ALIASES.items():
            self._app_lookup[alias] = key
        self._website_lookup: dict[str, str] = {}
        for key in self.config.WEBSITE_ALLOWLIST:
            self._website_lookup[key] = key
        for alias, key in self.config.WEBSITE_ALIASES.items():
            self._website_lookup[alias] = key

    # ------------------------------------------------------------------ API
    def parse(self, text: str) -> IntentResult:
        """Classify ``text`` and extract the relevant entity."""
        # Standalone greetings are matched on the raw text first, because the
        # filler stripper would otherwise eat the greeting word itself.
        if self._raw_greeting(text):
            return IntentResult(
                Intent.GREETING, confidence=0.9,
                normalized_text=normalize_text(text),
            )

        normalized = normalize_text(text)
        if not normalized:
            return IntentResult(Intent.UNKNOWN, confidence=0.0, normalized_text="")

        # 1. exit ----------------------------------------------------------
        if _EXIT_RE.match(normalized):
            return IntentResult(Intent.EXIT, confidence=0.95, normalized_text=normalized)

        # 2. "help me search ..." routes to web search, plain help next ------
        match = _HELP_SEARCH_RE.match(normalized)
        if match:
            entity = _clean_search_entity(match.group(1))
            return IntentResult(
                Intent.WEB_SEARCH, entity=entity or None, confidence=0.85,
                normalized_text=normalized,
            )
        if _HELP_RE.search(normalized):
            return IntentResult(Intent.HELP, confidence=0.9, normalized_text=normalized)

        # 3. time -----------------------------------------------------------
        if _TIME_RE.search(normalized):
            return IntentResult(Intent.TIME, confidence=0.92, normalized_text=normalized)

        # 4. date -----------------------------------------------------------
        if _DATE_RE.search(normalized):
            return IntentResult(Intent.DATE, confidence=0.92, normalized_text=normalized)

        # 5. weather (before wikipedia so "what is the weather" wins) --------
        if _WEATHER_RE.search(normalized):
            location = self._extract_weather_location(normalized)
            confidence = 0.9 if location else 0.8
            return IntentResult(
                Intent.WEATHER, entity=location, confidence=confidence,
                normalized_text=normalized,
            )

        # 6. wikipedia -------------------------------------------------------
        result = self._match_wikipedia(normalized)
        if result:
            return result

        # 7. web search ------------------------------------------------------
        for pattern, group in _WEB_SEARCH_PATTERNS:
            match = pattern.match(normalized)
            if match:
                entity = _clean_search_entity(match.group(group))
                if entity:
                    return IntentResult(
                        Intent.WEB_SEARCH, entity=entity, confidence=0.85,
                        normalized_text=normalized,
                    )

        # 8. open application / website --------------------------------------
        open_target = None
        match = _OPEN_RE.match(normalized)
        if match:
            open_target = match.group(1)
            result = self._match_open_target(match.group(1), normalized)
            if result:
                return result

        # 9. greeting (checked late so questions beat it) ---------------------
        if _GREETING_RE.match(normalized):
            return IntentResult(Intent.GREETING, confidence=0.9, normalized_text=normalized)

        # 10. unknown ---------------------------------------------------------
        return IntentResult(
            Intent.UNKNOWN,
            entity=open_target,
            confidence=0.0,
            normalized_text=normalized,
            meta={"open_target": True} if open_target else {},
        )

    # ------------------------------------------------------------- internals
    @staticmethod
    def _raw_greeting(text: str) -> bool:
        """True for short standalone greetings such as 'hello' or 'hi there'."""
        raw = re.sub(r"[^a-z\s']", " ", (text or "").strip().lower())
        raw = re.sub(r"\s+", " ", raw).strip()
        if not raw or len(raw.split()) > 4:
            return False
        if _GREETING_KEYWORDS_RE.search(raw):
            return False
        return bool(_GREETING_RE.match(raw))

    @staticmethod
    def _extract_weather_location(normalized: str) -> str | None:
        match = _WEATHER_LOCATION_RE.search(normalized)
        if not match:
            return None
        location = match.group(1).strip()
        location = re.sub(r"\s+(?:today|tomorrow|now)$", "", location).strip()
        return location.title() if location else None

    def _match_wikipedia(self, normalized: str) -> IntentResult | None:
        for pattern, group in _WIKIPEDIA_PATTERNS:
            match = pattern.match(normalized)
            if match:
                entity = _clean_wiki_entity(match.group(group))
                if entity:
                    return IntentResult(
                        Intent.WIKIPEDIA, entity=entity, confidence=0.9,
                        normalized_text=normalized,
                    )
        return None

    def _match_open_target(self, target: str, normalized: str) -> IntentResult | None:
        target = re.sub(r"^(?:the|my|up|in)\s+", "", target.strip()).strip()
        if not target:
            return None
        # applications first (e.g. "file explorer"), then websites
        app_key = self._lookup(self._app_lookup, target)
        if app_key:
            return IntentResult(
                Intent.OPEN_APP, entity=app_key, confidence=0.95,
                normalized_text=normalized,
            )
        website_key = self._lookup(self._website_lookup, target)
        if website_key:
            return IntentResult(
                Intent.OPEN_WEBSITE, entity=website_key, confidence=0.95,
                normalized_text=normalized,
            )
        return None

    @staticmethod
    def _lookup(table: dict[str, str], target: str) -> str | None:
        if target in table:
            return table[target]
        # tolerate a trailing qualifier such as "open youtube app"
        for name, key in table.items():
            if " " in target and target.startswith(name):
                return key
        return None
