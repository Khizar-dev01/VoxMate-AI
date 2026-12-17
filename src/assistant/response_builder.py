"""Human-friendly response texts.

Every assistant reply the user sees or hears is assembled here, keeping the
command handler free of string formatting noise. ``spoken_form`` converts a
display string into something pleasant to listen to (symbols expanded, URLs
and source lines removed).
"""

from __future__ import annotations

from config import Config
from src.utils.helpers import first_sentences, strip_urls
from src.utils.time_utils import current_date_text, current_time_text, greeting_word


def greeting_text(config: type[Config] | None = None) -> str:
    config = config or Config
    return (
        f"Good {greeting_word()}! I'm {config.APP_NAME}, your personal voice "
        "assistant. Ask me for the time, date, weather, Wikipedia facts, web "
        "searches - or say 'help' to hear everything I can do."
    )


def time_text() -> str:
    return f"The time is {current_time_text()}."


def date_text() -> str:
    return f"Today is {current_date_text()}."


def weather_text(
    location: str,
    temperature_c: float,
    description: str,
    feels_like_c: float | None = None,
    humidity: int | None = None,
    wind_kmh: float | None = None,
    country: str | None = None,
) -> str:
    place = f"{location}, {country}" if country else location
    summary = (
        f"In {place}, it's currently {temperature_c:.0f}°C with "
        f"{description.lower()}."
    )
    if feels_like_c is not None:
        summary += f" Feels like {feels_like_c:.0f}°C."
    if humidity is not None:
        summary += f" Humidity {humidity}%."
    if wind_kmh is not None:
        summary += f" Wind {wind_kmh:.0f} km/h."
    return summary


def wikipedia_text(title: str, summary: str, max_chars: int = 320) -> str:
    short = first_sentences(summary, max_sentences=3, max_chars=max_chars)
    return f"{title}: {short}"


def web_search_text(query: str) -> str:
    return (
        f"Here's what I found for \"{query}\" - I'm opening the results in "
        "your browser now."
    )


def open_app_text(display_name: str) -> str:
    return f"Opening {display_name} for you."


def open_website_text(display_name: str) -> str:
    return f"Opening {display_name} in your browser."


def help_text(config: type[Config] | None = None) -> str:
    config = config or Config
    apps = ", ".join(
        details["display"] for details in config.APP_ALLOWLIST.values()
    )
    sites = ", ".join(name.title() for name in list(config.WEBSITE_ALLOWLIST)[:8])
    return (
        "Here is what I can do:\n"
        "- Time and date: \"What time is it?\", \"Tell me today's date\"\n"
        "- Weather: \"What's the weather in Islamabad?\" (live via Open-Meteo)\n"
        "- Wikipedia: \"Who is Alan Turing?\" or \"Tell me about machine learning\"\n"
        "- Web search: \"Search the web for python tutorials\"\n"
        f"- Websites: \"Open YouTube\", \"Open GitHub\" ({sites}...)\n"
        f"- Desktop apps: \"Open Notepad\", \"Open Calculator\" ({apps})\n"
        "- Voice settings: adjust speed and volume in the settings panel\n"
        "- Exit: say \"Goodbye\" to close the assistant"
    )


def unknown_text(heard: str | None = None) -> str:
    prefix = (
        f"I heard \"{heard}\", but I'm not sure what you'd like me to do."
        if heard else "Sorry, I didn't understand that."
    )
    return (
        f"{prefix} You can ask for the time, date, weather or Wikipedia info, "
        "request a web search, or open a website or app. Say 'help' to see "
        "everything I can do."
    )


def unsupported_open_text(target: str, config: type[Config] | None = None) -> str:
    config = config or Config
    apps = ", ".join(details["display"] for details in config.APP_ALLOWLIST.values())
    sites = ", ".join(name.title() for name in list(config.WEBSITE_ALLOWLIST)[:8])
    return (
        f"I can't open \"{target}\" - I only launch trusted, allowlisted apps "
        f"and websites for security. Supported apps: {apps}. Supported "
        f"websites: {sites}."
    )


def exit_text(config: type[Config] | None = None) -> str:
    config = config or Config
    return f"Goodbye! Shutting down {config.APP_NAME}. Have a great day."


def cancelled_text(display_name: str) -> str:
    return f"Okay, I cancelled opening {display_name}."


def error_text(kind: str, detail: str | None = None) -> str:
    messages = {
        "weather_location": (
            "I couldn't find that location. Please check the spelling and try "
            "again, for example \"What's the weather in Islamabad?\""
        ),
        "weather_service": (
            "The weather service is unreachable right now. Please check your "
            "internet connection and try again in a moment."
        ),
        "wikipedia_not_found": (
            "I couldn't find a Wikipedia article about that. Try rephrasing, "
            "or say \"search the web for ...\" instead."
        ),
        "wikipedia_disambiguation": (
            "That topic matches several Wikipedia articles. Please be more "
            "specific - for example \"Who is Alan Turing the mathematician?\""
        ),
        "wikipedia_service": (
            "Wikipedia is unreachable right now. Please check your internet "
            "connection and try again."
        ),
        "speech_not_understood": (
            "I couldn't understand that speech. Please speak a little louder "
            "and clearer, then try again."
        ),
        "no_speech": (
            "I didn't hear anything. Make sure your microphone is unmuted and "
            "try again."
        ),
        "speech_network": (
            "Speech recognition needs the internet but the service couldn't "
            "be reached. Check your connection, or install the optional "
            "Whisper engine for offline recognition."
        ),
        "microphone_unavailable": (
            "No microphone was detected. Connect a microphone, check Windows "
            "privacy settings, or type your command in the input box instead."
        ),
        "pyaudio_unavailable": (
            "The microphone library (PyAudio) is not installed. See the "
            "README troubleshooting section, or type your command instead."
        ),
        "recognition_engine": (
            "The speech recognition engine failed unexpectedly. Please try "
            "again."
        ),
        "browser_failed": (
            "I couldn't open your browser. Please check your default browser "
            "settings and try again."
        ),
        "app_launch_failed": (
            "I couldn't launch that application on this system."
        ),
        "tts_unavailable": (
            "Voice output is unavailable on this system, so I'll reply with "
            "text only."
        ),
        "unexpected": (
            "Something went wrong while handling that command. Please try "
            "again."
        ),
    }
    base = messages.get(kind, messages["unexpected"])
    if detail:
        base = f"{base} ({detail})"
    return base


# ---------------------------------------------------------------------------
# Spoken form
# ---------------------------------------------------------------------------

_SPOKEN_REPLACEMENTS = (
    ("°C", " degrees Celsius"),
    ("°F", " degrees Fahrenheit"),
    ("%", " percent"),
    ("km/h", " kilometers per hour"),
    (" - ", ", "),
)


def spoken_form(text: str) -> str:
    """Convert a display string into a natural spoken sentence."""
    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.lower().startswith(("source:", "sources:")):
            continue  # attribution is shown in the GUI, not spoken
        lines.append(stripped)
    spoken = "\n".join(lines)
    spoken = strip_urls(spoken)
    for symbol, words in _SPOKEN_REPLACEMENTS:
        spoken = spoken.replace(symbol, words)
    return " ".join(spoken.split())
