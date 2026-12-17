"""Intent classification and entity extraction tests."""

from __future__ import annotations

import pytest

from src.assistant.intent_parser import Intent, IntentParser

# (utterance, expected intent, expected entity or None)
CASES = [
    # greeting
    ("hello", Intent.GREETING, None),
    ("hi there", Intent.GREETING, None),
    ("good morning", Intent.GREETING, None),
    ("hey voxmate hello", Intent.GREETING, None),
    ("hi who is tesla", Intent.WIKIPEDIA, "tesla"),  # question beats greeting
    # time
    ("what time is it", Intent.TIME, None),
    ("what's the time", Intent.TIME, None),
    ("tell me the time", Intent.TIME, None),
    ("current time please", Intent.TIME, None),
    ("hey voxmate what time is it", Intent.TIME, None),
    # date
    ("tell me today's date", Intent.DATE, None),
    ("what day is it", Intent.DATE, None),
    ("what is the date today", Intent.DATE, None),
    ("current date", Intent.DATE, None),
    # weather
    ("what's the weather in Islamabad", Intent.WEATHER, "Islamabad"),
    ("what is the weather", Intent.WEATHER, None),
    ("weather in karachi", Intent.WEATHER, "Karachi"),
    ("temperature in london", Intent.WEATHER, "London"),
    ("is it raining in paris", Intent.WEATHER, "Paris"),
    ("how hot is it in dubai", Intent.WEATHER, "Dubai"),
    # wikipedia
    ("who is alan turing", Intent.WIKIPEDIA, "alan turing"),
    ("who was Nikola Tesla", Intent.WIKIPEDIA, "nikola tesla"),
    ("what is python", Intent.WIKIPEDIA, "python"),
    ("tell me about machine learning", Intent.WIKIPEDIA, "machine learning"),
    ("search wikipedia for nikola tesla", Intent.WIKIPEDIA, "nikola tesla"),
    ("define gravity", Intent.WIKIPEDIA, "gravity"),
    # web search
    ("search the web for machine learning tutorials", Intent.WEB_SEARCH, "machine learning tutorials"),
    ("search for python programming", Intent.WEB_SEARCH, "python programming"),
    ("find machine learning tutorials", Intent.WEB_SEARCH, "machine learning tutorials"),
    ("google latest technology news", Intent.WEB_SEARCH, "latest technology news"),
    ("look up python lambda examples", Intent.WEB_SEARCH, "python lambda examples"),
    ("help me find python tutorials", Intent.WEB_SEARCH, "python tutorials"),
    # open website / app
    ("open youtube", Intent.OPEN_WEBSITE, "youtube"),
    ("go to github", Intent.OPEN_WEBSITE, "github"),
    ("open gmail", Intent.OPEN_WEBSITE, "gmail"),
    ("open notepad", Intent.OPEN_APP, "notepad"),
    ("open the calculator", Intent.OPEN_APP, "calculator"),
    ("open file explorer", Intent.OPEN_APP, "file explorer"),
    ("launch paint", Intent.OPEN_APP, "paint"),
    # help / exit / unknown
    ("what can you do", Intent.HELP, None),
    ("help", Intent.HELP, None),
    ("available commands", Intent.HELP, None),
    ("goodbye", Intent.EXIT, None),
    ("exit", Intent.EXIT, None),
    ("quit the assistant", Intent.EXIT, None),
    ("buy groceries", Intent.UNKNOWN, None),
    ("make me a sandwich", Intent.UNKNOWN, None),
    ("open chrome", Intent.UNKNOWN, "chrome"),
    # robustness
    ("WHO IS ALAN TURING?!", Intent.WIKIPEDIA, "alan turing"),
    ("  what   time   is   it?  ", Intent.TIME, None),
    ("stop listening", Intent.UNKNOWN, None),
]


@pytest.fixture
def parser() -> IntentParser:
    return IntentParser()


@pytest.mark.parametrize(("text", "expected_intent", "expected_entity"), CASES)
def test_intent_classification(parser, text, expected_intent, expected_entity):
    result = parser.parse(text)
    assert result.intent == expected_intent, f"{text!r} -> {result.intent}"
    if expected_entity is not None:
        assert (result.entity or "").lower() == expected_entity.lower()
    else:
        assert result.entity is None


def test_unknown_carries_no_confidence(parser):
    result = parser.parse("plan my wedding")
    assert result.intent == Intent.UNKNOWN
    assert result.confidence == 0.0


def test_empty_input_is_unknown(parser):
    assert parser.parse("").intent == Intent.UNKNOWN
    assert parser.parse("   ").intent == Intent.UNKNOWN


def test_confidence_high_for_exact_patterns(parser):
    result = parser.parse("open notepad")
    assert result.confidence >= 0.9


def test_every_supported_intent_is_reachable(parser):
    seen = {parser.parse(text).intent for text, _, _ in CASES}
    missing = set(Intent) - seen - {Intent.UNKNOWN}
    assert not missing, f"intents never matched by test corpus: {missing}"
