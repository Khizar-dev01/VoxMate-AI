"""Microphone capture and speech-to-text.

Primary engine: Google Web Speech API via ``SpeechRecognition`` (online, no
API key needed). Optional engine: OpenAI Whisper (offline) - it is loaded
lazily and clearly reports an installation hint when the package is missing,
so Whisper is never a mandatory dependency.

All recogniser/microphone objects are injectable, which keeps automated
tests free of real audio hardware.
"""

from __future__ import annotations

import importlib.util
import tempfile
from pathlib import Path

from config import Config
from src.utils.helpers import get_logger

try:
    import speech_recognition as _sr
except ImportError:  # pragma: no cover - only when requirements are missing
    _sr = None

logger = get_logger("speech_recognizer")


class SpeechError(Exception):
    """Base class for speech pipeline errors (carries a user-facing message)."""

    friendly_message = "Speech input failed."


class MicrophoneUnavailableError(SpeechError):
    friendly_message = (
        "No microphone was detected. Connect a microphone and check Windows "
        "privacy settings, or type your command instead."
    )


class PyAudioUnavailableError(MicrophoneUnavailableError):
    friendly_message = (
        "The microphone library (PyAudio) is not installed. Run "
        "'pip install PyAudio' (see the README for help), or type your "
        "command instead."
    )


class NoSpeechDetectedError(SpeechError):
    friendly_message = (
        "I didn't hear anything. Make sure your microphone is unmuted and "
        "try again."
    )


class SpeechNotUnderstoodError(SpeechError):
    friendly_message = (
        "I couldn't understand that speech. Speak a little louder and "
        "clearer, then try again."
    )


class SpeechNetworkError(SpeechError):
    friendly_message = (
        "Speech recognition needs the internet but the service couldn't be "
        "reached. Check your connection, or install the optional Whisper "
        "engine for offline recognition."
    )


class RecognitionEngineError(SpeechError):
    friendly_message = "The speech recognition engine failed unexpectedly."


class WhisperUnavailableError(RecognitionEngineError):
    friendly_message = (
        "Offline Whisper recognition is not installed. Run "
        "'pip install -U openai-whisper' (and install ffmpeg), or switch "
        "back to the Google engine."
    )


def _pyaudio_installed() -> bool:
    return importlib.util.find_spec("pyaudio") is not None


class WhisperEngine:
    """Thin wrapper around the optional openai-whisper package."""

    def __init__(self, model_name: str = "base", transcribe_fn=None) -> None:
        self.model_name = model_name
        self._transcribe_fn = transcribe_fn  # injectable for tests
        self._model = None

    @property
    def available(self) -> bool:
        if self._transcribe_fn is not None:
            return True
        return importlib.util.find_spec("whisper") is not None

    def transcribe(self, audio) -> str:
        """Transcribe a ``speech_recognition.AudioData`` buffer to text."""
        if self._transcribe_fn is not None:
            return str(self._transcribe_fn(audio, self.model_name)).strip()
        try:
            import whisper  # heavy optional import, done only when needed
        except ImportError as exc:
            raise WhisperUnavailableError(
                "The openai-whisper package is not installed."
            ) from exc
        if self._model is None:
            logger.info("Loading Whisper model '%s' (first use only)", self.model_name)
            self._model = whisper.load_model(self.model_name)
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as handle:
            handle.write(audio.get_wav_data())
            wav_path = Path(handle.name)
        try:
            result = self._model.transcribe(str(wav_path), language="en")
            return str(result.get("text", "")).strip()
        finally:
            try:
                wav_path.unlink()
            except OSError:
                pass


class SpeechRecognizer:
    """Capture one spoken command from the microphone and convert to text."""

    def __init__(
        self,
        config: type[Config] | None = None,
        recognizer=None,
        microphone_factory=None,
        whisper_engine: WhisperEngine | None = None,
    ) -> None:
        self.config = config or Config
        self.engine = (self.config.RECOGNITION_ENGINE or "google").lower()
        self._sr = _sr
        self._microphone_factory = microphone_factory
        self._whisper = whisper_engine or WhisperEngine(self.config.WHISPER_MODEL)

        if recognizer is not None:
            self._recognizer = recognizer
        elif self._sr is not None:
            self._recognizer = _sr.Recognizer()
            self._recognizer.energy_threshold = self.config.ENERGY_THRESHOLD
            self._recognizer.dynamic_energy_threshold = True
        else:
            self._recognizer = None

    # ------------------------------------------------------------------ API
    @property
    def available(self) -> bool:
        """True when the recognition stack can be used at all."""
        return self._sr is not None and self._recognizer is not None

    @property
    def whisper_available(self) -> bool:
        return self._whisper.available

    def set_engine(self, engine: str) -> None:
        engine = (engine or "google").lower()
        if engine not in ("google", "whisper"):
            raise ValueError(f"Unknown recognition engine '{engine}'.")
        self.engine = engine
        logger.info("Recognition engine set to %s", engine)

    def list_microphones(self) -> list[str]:
        """Return available microphone names (empty list when none work)."""
        if not self.available:
            return []
        try:
            names = _sr.Microphone.list_microphone_names()
            return [str(name) for name in names]
        except Exception as exc:
            logger.warning("Microphone enumeration failed: %s", exc)
            return []

    def listen_once(self) -> str:
        """Listen for one utterance and return the recognised text.

        Raises the :class:`SpeechError` subclasses documented above for every
        foreseeable failure (no mic, no PyAudio, silence, unclear speech,
        network problems, engine failure).
        """
        if not self.available:
            raise RecognitionEngineError(
                "The SpeechRecognition library is not installed."
            )
        sr = self._sr
        microphone_factory = self._microphone_factory or sr.Microphone

        try:
            with microphone_factory() as source:
                self._recognizer.adjust_for_ambient_noise(
                    source, duration=self.config.AMBIENT_CALIBRATION_SECONDS
                )
                audio = self._recognizer.listen(
                    source,
                    timeout=self.config.LISTEN_TIMEOUT,
                    phrase_time_limit=self.config.PHRASE_TIME_LIMIT,
                )
        except sr.WaitTimeoutError as exc:
            logger.info("No speech within the listen timeout.")
            raise NoSpeechDetectedError("No speech detected in time.") from exc
        except AttributeError as exc:
            if not _pyaudio_installed():
                raise PyAudioUnavailableError("PyAudio is not installed.") from exc
            raise MicrophoneUnavailableError(f"Microphone unavailable: {exc}") from exc
        except OSError as exc:
            logger.warning("Microphone OS error: %s", exc)
            raise MicrophoneUnavailableError(f"Microphone error: {exc}") from exc
        except Exception as exc:
            if not _pyaudio_installed():
                raise PyAudioUnavailableError("PyAudio is not installed.") from exc
            raise MicrophoneUnavailableError(f"Microphone unavailable: {exc}") from exc

        return self._transcribe(audio)

    # ------------------------------------------------------------- internals
    def _transcribe(self, audio) -> str:
        try:
            if self.engine == "whisper":
                text = self._whisper.transcribe(audio)
            else:
                text = self._recognizer.recognize_google(
                    audio, language=self.config.SPEECH_LANGUAGE
                )
        except self._sr.UnknownValueError as exc:
            raise SpeechNotUnderstoodError("Speech was not understood.") from exc
        except self._sr.RequestError as exc:
            logger.warning("Recognition request error: %s", exc)
            raise SpeechNetworkError(f"Recognition service error: {exc}") from exc
        except SpeechError:
            raise
        except Exception as exc:
            logger.warning("Recognition failed unexpectedly: %s", exc)
            raise RecognitionEngineError(f"Recognition failed: {exc}") from exc

        text = (text or "").strip()
        if not text:
            raise SpeechNotUnderstoodError("Recognition returned empty text.")
        logger.info("Recognised: %s", text)
        return text
