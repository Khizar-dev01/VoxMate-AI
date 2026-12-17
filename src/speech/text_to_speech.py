"""Offline text-to-speech via pyttsx3.

Design notes:
- All pyttsx3 calls happen on ONE dedicated worker thread (pyttsx3 engines
  are not thread-safe and ``runAndWait`` must not be called concurrently);
  utterances are serialised through a queue, so speech never overlaps.
- The engine is initialised lazily inside the worker. If the platform speech
  engine is missing (or the audio stack fails), the assistant degrades
  gracefully to text-only responses instead of crashing.
- :meth:`TextToSpeech.stop` is safe to call from ANY thread (e.g. the Tk
  main thread) WHILE the worker sits inside ``runAndWait``: it invokes the
  engine's own ``stop`` directly - pyttsx3 purges the current utterance and
  breaks the driver loop - and bumps a generation counter so every
  utterance still waiting in the queue is skipped. Without this, a queued
  stop command would only be processed after the current utterance had
  finished, i.e. the Stop button would not actually stop anything.
"""

from __future__ import annotations

import queue
import threading
import time

from config import Config
from src.utils.helpers import get_logger

try:
    import pyttsx3
except ImportError:  # pragma: no cover - optional at runtime
    pyttsx3 = None

logger = get_logger("text_to_speech")


class TTSError(Exception):
    """Base class for text-to-speech errors."""


class TTSEngineUnavailableError(TTSError):
    """Raised synchronously when TTS is requested but cannot work."""


class TextToSpeech:
    """Queue-backed speaker with rate/volume/voice controls."""

    def __init__(
        self,
        config: type[Config] | None = None,
        engine_factory=None,
        on_event=None,
        start_worker: bool = True,
    ) -> None:
        self.config = config or Config
        self._engine_factory = engine_factory or self._default_engine_factory
        self.on_event = on_event
        self._queue: queue.Queue = queue.Queue()
        self._engine = None
        self._initialized = False
        self.available = False
        self.rate = int(self.config.TTS_RATE)
        self.volume = float(self.config.TTS_VOLUME)
        self.voice_id = self.config.TTS_VOICE_ID or ""
        self._voices: list[dict] = []
        self._voices_lock = threading.Lock()
        # Interruption model: each utterance is stamped with the generation
        # current at enqueue time; stop() bumps the generation, so utterances
        # that never started (and the one being cut off) are detected stale.
        self._generation = 0
        self._state_lock = threading.Lock()
        self._thread: threading.Thread | None = None
        if start_worker:
            self._thread = threading.Thread(
                target=self._worker, name="voxmate-tts", daemon=True
            )
            self._thread.start()

    # ------------------------------------------------------------------ API
    @staticmethod
    def _default_engine_factory():
        if pyttsx3 is None:
            raise TTSEngineUnavailableError("pyttsx3 is not installed.")
        return pyttsx3.init()

    def speak(self, text: str) -> bool:
        """Enqueue ``text`` for spoken output (returns False for empty text)."""
        text = (text or "").strip()
        if not text:
            return False
        with self._state_lock:
            generation = self._generation
        self._queue.put(("say", (text, generation)))
        return True

    def set_rate(self, rate: int) -> None:
        self._queue.put(("config", {"rate": int(max(60, min(300, int(rate))))}))

    def set_volume(self, volume: float) -> None:
        self._queue.put(("config", {"volume": float(max(0.0, min(1.0, volume)))}))

    def set_voice(self, voice_id: str) -> None:
        self._queue.put(("config", {"voice_id": voice_id or ""}))

    def refresh_voices(self) -> None:
        self._queue.put(("refresh_voices", None))

    def stop(self) -> None:
        """Interrupt the current utterance NOW and drop queued utterances.

        Thread-safe: designed to be called from the GUI thread while the
        worker is inside ``runAndWait``. ``engine.stop()`` purges the
        active utterance and ends the driver loop immediately (on Windows
        SAPI5 this issues ``Speak("", SVSFPurgeBeforeSpeak)``); the bumped
        generation counter makes every still-queued utterance stale. The
        queued ``("stop", None)`` command is only a fallback for drivers
        whose ``stop`` cannot run on a foreign thread - it is idempotent.
        """
        with self._state_lock:
            self._generation += 1
        engine = self._engine
        if engine is not None:
            try:
                engine.stop()
            except Exception:
                logger.exception("engine.stop() failed")
        self._queue.put(("stop", None))

    def get_voices(self) -> list[dict]:
        """Voices reported by the platform engine (empty until it starts)."""
        with self._voices_lock:
            return list(self._voices)

    def wait_until_idle(self, timeout: float = 5.0) -> bool:
        """Block until the queue drains (test/helper utility)."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._queue.unfinished_tasks == 0:
                return True
            time.sleep(0.02)
        return self._queue.unfinished_tasks == 0

    def shutdown(self) -> None:
        """Cut current speech promptly and stop the worker (app close)."""
        if self._thread is None:
            return
        self.stop()  # invalidate the queue and break any active utterance
        self._queue.put(("quit", None))
        self._thread.join(timeout=2.0)

    # ------------------------------------------------------------- internals
    def _emit(self, event: dict) -> None:
        if self.on_event is None:
            return
        try:
            self.on_event(event)
        except Exception:  # never let a UI callback break the speech worker
            logger.exception("TTS event callback failed")

    def _worker(self) -> None:
        while True:
            try:
                kind, payload = self._queue.get()
            except (queue.Empty, ValueError):  # pragma: no cover - defensive
                continue
            try:
                if kind == "quit":
                    self._shutdown_engine()
                    return
                self._process(kind, payload)
            finally:
                self._queue.task_done()

    def _process(self, kind: str, payload) -> None:
        if kind == "config":
            self._apply_config(payload)
        elif kind == "refresh_voices":
            self._update_voices()
        elif kind == "stop":
            # Fallback only: stop() already called engine.stop() directly.
            # Harmless to repeat - every backend treats it as idempotent.
            if self._engine is not None:
                try:
                    self._engine.stop()
                except Exception:
                    logger.exception("engine.stop() failed")
        elif kind == "say":
            text, generation = payload
            self._speak(text, generation)

    def _speak(self, text: str, generation: int) -> None:
        self._ensure_engine()
        if not self.available or self._engine is None:
            self._emit({"type": "tts_unavailable", "reason": "engine unavailable"})
            return
        with self._state_lock:
            stale = generation != self._generation
        if stale:
            # A stop() happened before this utterance could start. Nothing
            # to speak, but the completion event must still flow so the
            # assistant's state machine does not get stuck on "speaking".
            self._emit({"type": "tts_done", "interrupted": True})
            return
        try:
            self._push_config_to_engine()
            self._engine.say(text)
            self._engine.runAndWait()
            with self._state_lock:
                interrupted = generation != self._generation
            if interrupted:
                # stop() cut the driver loop mid-utterance; start the next
                # utterance from a clean engine state to be safe across
                # every pyttsx3 backend (sapi5/espeak/nsss).
                self._reset_engine()
            self._emit({"type": "tts_done", "interrupted": interrupted})
        except Exception as exc:
            with self._state_lock:
                interrupted = generation != self._generation
            if interrupted:
                # Some backends raise through runAndWait when the loop is
                # cut; that is an interruption, not a failure.
                logger.info("Speech output interrupted; engine reset.")
                self._reset_engine()
                self._emit({"type": "tts_done", "interrupted": True})
            else:
                logger.exception("Speech output failed")
                self._reset_engine()
                self._emit({"type": "tts_unavailable", "reason": str(exc)})

    def _ensure_engine(self) -> None:
        if self._initialized:
            return
        self._initialized = True
        try:
            engine = self._engine_factory()
            if engine is None:
                raise TTSEngineUnavailableError("No speech engine available.")
            self._engine = engine
            self.available = True
            self._update_voices()
            self._push_config_to_engine()
            self._emit({"type": "tts_ready"})
            logger.info("TTS engine initialised (rate=%s volume=%.2f)", self.rate, self.volume)
        except Exception as exc:
            logger.warning("TTS engine unavailable: %s", exc)
            self._engine = None
            self.available = False
            self._emit({"type": "tts_unavailable", "reason": str(exc)})

    def _reset_engine(self) -> None:
        """Drop the engine so the next utterance re-initialises it."""
        self._engine = None
        self._initialized = False
        self.available = False

    def _apply_config(self, values: dict) -> None:
        if "rate" in values:
            self.rate = int(values["rate"])
        if "volume" in values:
            self.volume = float(values["volume"])
        if "voice_id" in values:
            self.voice_id = str(values["voice_id"])
        self._push_config_to_engine()

    def _push_config_to_engine(self) -> None:
        if self._engine is None:
            return
        try:
            self._engine.setProperty("rate", self.rate)
            self._engine.setProperty("volume", self.volume)
            if self.voice_id:
                for voice in self._engine.getProperty("voices") or []:
                    if getattr(voice, "id", "") == self.voice_id:
                        self._engine.setProperty("voice", self.voice_id)
                        break
        except Exception:
            logger.exception("Applying TTS settings failed")

    def _update_voices(self) -> None:
        if self._engine is None:
            return
        try:
            voices = [
                {"id": getattr(v, "id", ""), "name": getattr(v, "name", "")}
                for v in (self._engine.getProperty("voices") or [])
            ]
        except Exception:
            voices = []
        with self._voices_lock:
            self._voices = voices
        self._emit({"type": "tts_voices", "voices": voices})

    def _shutdown_engine(self) -> None:
        try:
            if self._engine is not None:
                self._engine.stop()
        except Exception:
            pass
