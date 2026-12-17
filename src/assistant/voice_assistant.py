"""VoiceAssistant: orchestrates recognition, intents, services and speech.

Threading model
---------------
- Microphone capture and recognition run on a dedicated listener thread.
- Typed commands run on short-lived worker threads (network calls must never
  block the Tk main loop).
- Text-to-speech runs on the single pyttsx3 worker thread inside
  :class:`TextToSpeech`.
- No worker ever touches Tk widgets directly; everything reaches the GUI as
  plain dict events via the ``on_event`` callback (the GUI funnels them
  through a ``queue.Queue`` and ``root.after``).
"""

from __future__ import annotations

import re
import threading
import time

from config import Config
from src.assistant.command_handler import AssistantResponse, CommandHandler
from src.assistant.intent_parser import IntentParser, normalize_text
from src.assistant.response_builder import spoken_form
from src.speech.speech_recognizer import (
    MicrophoneUnavailableError,
    NoSpeechDetectedError,
    PyAudioUnavailableError,
    RecognitionEngineError,
    SpeechError,
    SpeechNetworkError,
    SpeechNotUnderstoodError,
    SpeechRecognizer,
)
from src.speech.text_to_speech import TextToSpeech
from src.utils.helpers import get_logger

logger = get_logger("assistant")

_STOP_PHRASES_RE = re.compile(
    r"^(?:stop|stop listening|cancel|never mind|stop please)$"
)


class VoiceAssistant:
    """Facade the GUI talks to; owns the full voice interaction pipeline."""

    def __init__(
        self,
        config: type[Config] | None = None,
        parser: IntentParser | None = None,
        handler: CommandHandler | None = None,
        recognizer: SpeechRecognizer | None = None,
        tts: TextToSpeech | None = None,
        speak_enabled: bool = True,
        on_event=None,
        confirm_callback=None,
    ) -> None:
        self.config = config or Config
        self.parser = parser or IntentParser(self.config)
        self.handler = handler or CommandHandler(
            config=self.config, confirm_callback=confirm_callback
        )
        self.recognizer = recognizer or SpeechRecognizer(config=self.config)
        self.tts = tts or TextToSpeech(config=self.config, on_event=self._on_tts_event)
        self.speak_enabled = speak_enabled
        self.on_event = on_event or (lambda event: None)
        self.continuous = False

        self._listener_thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._state = "idle"
        self._tts_busy = False

    # ------------------------------------------------------------------ API
    @property
    def state(self) -> str:
        return self._state

    @property
    def listening(self) -> bool:
        return self._listener_thread is not None and self._listener_thread.is_alive()

    def set_speak_enabled(self, enabled: bool) -> None:
        self.speak_enabled = bool(enabled)

    def set_continuous(self, enabled: bool) -> None:
        self.continuous = bool(enabled)

    def set_confirm_callback(self, callback) -> None:
        """Wire the GUI's Yes/No dialog for risky actions (Command Prompt).

        Called once after the window exists: app.py builds the assistant
        before the window, so the callback can only be attached afterwards.
        The callback runs on worker threads and must marshal dialogs onto
        the Tk main thread itself (see ``MainWindow.confirm_action``).
        """
        self.handler.confirm_callback = callback

    def start_listening(self, continuous: bool | None = None) -> bool:
        """Begin push-to-talk (or continuous) listening on a worker thread."""
        if self.listening:
            logger.info("start_listening ignored - already listening")
            return False
        if not self.recognizer.available:
            self._emit(
                {
                    "type": "speech_error",
                    "kind": "microphone_unavailable",
                    "message": "Speech recognition is unavailable on this system.",
                }
            )
            return False
        if continuous is not None:
            self.continuous = bool(continuous)
        self._stop_event.clear()
        self._listener_thread = threading.Thread(
            target=self._listen_loop, name="voxmate-listener", daemon=True
        )
        self._listener_thread.start()
        return True

    def stop_listening(self) -> None:
        """Request the listener loop to finish after the current attempt."""
        self._stop_event.set()

    def process_command(self, text: str) -> AssistantResponse:
        """Full pipeline for one command (blocking; call from a worker thread)."""
        logger.info("Processing command: %s", text)
        result = self.parser.parse(text)
        response = self.handler.handle_result(result, original_text=text)
        if self.speak_enabled and self.tts is not None:
            spoken = spoken_form(response.text)
            if spoken and self.tts.speak(spoken):
                self._tts_busy = True
                self._set_state("speaking")
        return response

    def process_command_async(self, text: str) -> None:
        """Run :meth:`process_command` on a worker thread (GUI entry point)."""
        threading.Thread(
            target=self._process_worker, args=(text,), name="voxmate-command", daemon=True
        ).start()

    def shutdown(self) -> None:
        """Stop listening and speech threads cleanly."""
        self.stop_listening()
        try:
            self.tts.shutdown()
        except Exception:
            logger.exception("TTS shutdown failed")

    # ------------------------------------------------------------- internals
    def _emit(self, event: dict) -> None:
        try:
            self.on_event(event)
        except Exception:
            logger.exception("Assistant event callback failed")

    def _set_state(self, value: str) -> None:
        if self._state != value:
            self._state = value
            self._emit({"type": "state", "value": value})

    def _process_worker(self, text: str) -> None:
        self._emit({"type": "transcript", "text": text})
        self._set_state("processing")
        response = self.process_command(text)
        self._emit_response(response)
        if response.exit_requested:
            self._emit({"type": "exit"})
        elif self._state == "processing":
            # TTS was disabled/unavailable and never took over the state.
            self._set_state("idle")

    def _emit_response(self, response: AssistantResponse) -> None:
        self._emit(
            {
                "type": "response",
                "intent": response.intent.value,
                "intent_name": response.intent_name,
                "text": response.text,
                "entity": response.entity,
                "success": response.success,
                "exit_requested": response.exit_requested,
                "data": dict(response.data),
            }
        )

    def _listen_loop(self) -> None:
        self._set_state("listening")
        while not self._stop_event.is_set():
            try:
                text = self.recognizer.listen_once()
            except NoSpeechDetectedError:
                logger.info("Listener finished: no speech detected.")
                break
            except PyAudioUnavailableError as exc:
                self._emit_speech_error("pyaudio_unavailable", exc)
                break
            except MicrophoneUnavailableError as exc:
                self._emit_speech_error("microphone_unavailable", exc)
                break
            except SpeechNotUnderstoodError as exc:
                self._emit_speech_error("speech_not_understood", exc)
                break
            except SpeechNetworkError as exc:
                self._emit_speech_error("speech_network", exc)
                break
            except RecognitionEngineError as exc:
                self._emit_speech_error("recognition_engine", exc)
                break
            except SpeechError as exc:
                self._emit_speech_error("unexpected", exc)
                break
            except Exception as exc:  # defensive: never let the thread die silently
                logger.exception("Listener crashed")
                self._emit_speech_error("unexpected", exc)
                break

            self._emit({"type": "transcript", "text": text})

            if _STOP_PHRASES_RE.match(normalize_text(text)):
                self._emit({"type": "listening_stopped"})
                break

            self._set_state("processing")
            response = self.process_command(text)
            self._emit_response(response)

            if response.exit_requested:
                self._stop_event.set()
                self._emit({"type": "exit"})
                break
            if not self.continuous or self._stop_event.is_set():
                break
            # Continuous mode: NEVER capture the microphone while VoxMate is
            # still speaking its previous response - the mic would pick up
            # the assistant's own voice. Wait for the speech worker to idle
            # (and a short settling gap) before listening again.
            self._wait_for_speech_to_finish()
            if not self.continuous or self._stop_event.is_set():
                break
            self._set_state("listening")

        if not self._tts_busy:
            self._set_state("idle")

    def _wait_for_speech_to_finish(
        self, timeout: float = 60.0, settle_seconds: float = 0.4
    ) -> None:
        """Block until the TTS worker is idle (continuous-mode guard).

        Returns early when speech output is disabled, when nothing is queued
        or when the user presses Stop. The bounded timeout keeps the loop
        alive even if the speech worker wedged unexpectedly.
        """
        if self.tts is None or not self.speak_enabled or not self._tts_busy:
            return
        logger.info("Waiting for speech output to finish before next capture")
        deadline = time.monotonic() + timeout
        while not self._stop_event.is_set() and time.monotonic() < deadline:
            if self.tts.wait_until_idle(timeout=0.25):
                break
        # Short settling gap: lets the audio device release fully so the
        # first syllable of the reply is not captured as user input.
        settle_end = time.monotonic() + settle_seconds
        while not self._stop_event.is_set() and time.monotonic() < settle_end:
            time.sleep(0.05)

    def _emit_speech_error(self, kind: str, exc: Exception) -> None:
        message = getattr(exc, "friendly_message", None) or str(exc)
        logger.warning("Speech error (%s): %s", kind, exc)
        self._emit({"type": "speech_error", "kind": kind, "message": message})

    def _on_tts_event(self, event: dict) -> None:
        event_type = event.get("type")
        if event_type == "tts_done":
            self._tts_busy = False
            if self._state == "speaking":
                self._set_state("idle")
        elif event_type == "tts_unavailable":
            self._tts_busy = False
            if self._state == "speaking":
                self._set_state("idle")
            self._emit(
                {
                    "type": "speech_error",
                    "kind": "tts_unavailable",
                    "message": "Voice output is unavailable; continuing with text only.",
                }
            )
        # forward voices/ready events to the GUI as well
        self._emit(event)
