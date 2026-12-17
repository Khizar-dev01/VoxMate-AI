"""VoiceAssistant orchestration tests.

Focus of this suite:
- Continuous listening must NEVER capture the microphone while the
  assistant is still speaking its previous response (the mic would hear
  VoxMate's own voice) - regression for the review finding.
- The GUI confirmation callback must reach the command handler so risky
  actions (Command Prompt) actually ask the user instead of being declined
  silently.
"""

from __future__ import annotations

import threading

from src.assistant.command_handler import CommandHandler
from src.assistant.voice_assistant import VoiceAssistant
from src.speech.speech_recognizer import NoSpeechDetectedError
from tests.conftest import FakeRecognizer, FakeSystemTasks, FakeTTS


class ScriptedRecognizer:
    """listen #1 returns a command; listen #2 only happens after the TTS
    gate was released (asserted), then ends the loop with no speech."""

    def __init__(self, log: list[str], tts_gate: threading.Event) -> None:
        self.available = True
        self.whisper_available = False
        self.engine = "google"
        self._log = log
        self._tts_gate = tts_gate
        self.calls = 0

    def set_engine(self, engine: str) -> None:
        self.engine = engine

    def list_microphones(self):
        return []

    def listen_once(self) -> str:
        self.calls += 1
        self._log.append(f"listen-{self.calls}")
        if self.calls == 1:
            return "what time is it"
        assert self._tts_gate.is_set(), (
            "continuous mode captured the microphone before speech finished"
        )
        raise NoSpeechDetectedError()


class GatedTTS(FakeTTS):
    """FakeTTS that logs the moment the assistant waits for speech to end."""

    def __init__(self, log: list[str], gate: threading.Event) -> None:
        super().__init__()
        self._log = log
        self._gate = gate
        self.wait_calls = 0

    def wait_until_idle(self, timeout: float = 5.0) -> bool:
        self.wait_calls += 1
        self._log.append("tts-idle")
        self._gate.set()
        return True


def _make_assistant(recognizer, tts) -> VoiceAssistant:
    return VoiceAssistant(
        handler=CommandHandler(),
        recognizer=recognizer,
        tts=tts,
        speak_enabled=True,
    )


def test_continuous_mode_waits_for_speech_before_next_capture():
    log: list[str] = []
    gate = threading.Event()
    recognizer = ScriptedRecognizer(log, gate)
    tts = GatedTTS(log, gate)
    assistant = _make_assistant(recognizer, tts)

    assert assistant.start_listening(continuous=True)
    thread = assistant._listener_thread
    thread.join(timeout=10.0)
    assert not thread.is_alive()

    # Two captures happened, and the TTS wait sat between them.
    assert recognizer.calls == 2
    assert tts.wait_calls >= 1
    assert log.index("tts-idle") < log.index("listen-2"), (
        f"capture order wrong - mic started before speech finished: {log}"
    )


def test_push_to_talk_returns_after_single_command_without_waiting():
    log: list[str] = []
    gate = threading.Event()
    recognizer = ScriptedRecognizer(log, gate)
    tts = GatedTTS(log, gate)
    assistant = _make_assistant(recognizer, tts)

    assert assistant.start_listening(continuous=False)
    thread = assistant._listener_thread
    thread.join(timeout=10.0)
    assert not thread.is_alive()
    assert recognizer.calls == 1
    assert tts.wait_calls == 0  # outside continuous mode no wait is needed


def test_assistant_confirm_callback_reaches_handler():
    handler = CommandHandler(automation=FakeSystemTasks())
    assistant = VoiceAssistant(
        handler=handler,
        recognizer=FakeRecognizer(),
        tts=FakeTTS(),
        speak_enabled=False,
    )
    assert handler.confirm_callback is None  # default: declined

    answers = [True]
    assistant.set_confirm_callback(lambda display: answers[0])

    accepted = assistant.process_command("open command prompt")
    answers[0] = False
    declined = assistant.process_command("open command prompt")

    assert accepted.success
    assert not declined.success
    assert "cancelled" in declined.text.lower()
