"""Speech recognition and text-to-speech error handling tests.

Real microphones, speakers and audio libraries are mocked throughout; the
exception classes from ``speech_recognition`` are real but raised on demand.
"""

from __future__ import annotations

import threading
import time

import pytest

import speech_recognition as sr

from config import Config
from src.speech.speech_recognizer import (
    MicrophoneUnavailableError,
    NoSpeechDetectedError,
    PyAudioUnavailableError,
    RecognitionEngineError,
    SpeechNetworkError,
    SpeechNotUnderstoodError,
    SpeechRecognizer,
    WhisperEngine,
    WhisperUnavailableError,
    _pyaudio_installed,
)
from src.speech.text_to_speech import TextToSpeech


class FakeSource:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def make_recognizer(microphone_factory, recognizer_mock, config=None):
    return SpeechRecognizer(
        config=config or Config,
        recognizer=recognizer_mock,
        microphone_factory=microphone_factory,
    )


def make_recognizer_mock():
    mock = sr.Recognizer.__new__(sr.Recognizer)  # bypass __init__ audio setup
    return mock


# ---------------------------------------------------------------- google stt
def test_successful_recognition():
    calls = {}

    def fake_listen(source, timeout=None, phrase_time_limit=None):
        calls["timeout"] = timeout
        calls["phrase_time_limit"] = phrase_time_limit
        return "AUDIO"

    mock = make_recognizer_mock()
    mock.recognize_google = lambda audio, language=None: "hello world"
    mock.listen = fake_listen
    mock.adjust_for_ambient_noise = lambda source, duration=None: None

    recognizer = make_recognizer(lambda: FakeSource(), mock)
    assert recognizer.listen_once() == "hello world"
    assert calls["timeout"] == Config.LISTEN_TIMEOUT
    assert calls["phrase_time_limit"] == Config.PHRASE_TIME_LIMIT


def test_ambient_noise_calibration_runs():
    calibrated = []

    mock = make_recognizer_mock()
    mock.recognize_google = lambda audio, language=None: "hi"
    mock.listen = lambda source, timeout=None, phrase_time_limit=None: "AUDIO"
    mock.adjust_for_ambient_noise = lambda source, duration=None: calibrated.append(duration)

    recognizer = make_recognizer(lambda: FakeSource(), mock)
    recognizer.listen_once()
    assert calibrated == [Config.AMBIENT_CALIBRATION_SECONDS]


def test_unclear_speech_raises_not_understood():
    mock = make_recognizer_mock()
    mock.recognize_google = lambda audio, language=None: (_ for _ in ()).throw(
        sr.UnknownValueError()
    )
    mock.listen = lambda source, timeout=None, phrase_time_limit=None: "AUDIO"
    mock.adjust_for_ambient_noise = lambda source, duration=None: None

    recognizer = make_recognizer(lambda: FakeSource(), mock)
    with pytest.raises(SpeechNotUnderstoodError):
        recognizer.listen_once()


def test_network_failure_raises_speech_network_error():
    mock = make_recognizer_mock()
    mock.recognize_google = lambda audio, language=None: (_ for _ in ()).throw(
        sr.RequestError("api down")
    )
    mock.listen = lambda source, timeout=None, phrase_time_limit=None: "AUDIO"
    mock.adjust_for_ambient_noise = lambda source, duration=None: None

    recognizer = make_recognizer(lambda: FakeSource(), mock)
    with pytest.raises(SpeechNetworkError):
        recognizer.listen_once()


def test_silence_timeout_raises_no_speech():
    mock = make_recognizer_mock()
    mock.listen = lambda source, timeout=None, phrase_time_limit=None: (
        (_ for _ in ()).throw(sr.WaitTimeoutError())
    )
    mock.adjust_for_ambient_noise = lambda source, duration=None: None

    recognizer = make_recognizer(lambda: FakeSource(), mock)
    with pytest.raises(NoSpeechDetectedError):
        recognizer.listen_once()


def test_microphone_os_error_is_wrapped():
    def boom():
        raise OSError("device disconnected")

    mock = make_recognizer_mock()
    recognizer = make_recognizer(boom, mock)
    with pytest.raises(MicrophoneUnavailableError):
        recognizer.listen_once()


def test_missing_pyaudio_raises_hint_error(monkeypatch):
    monkeypatch.setattr("src.speech.speech_recognizer._pyaudio_installed", lambda: False)

    def boom():
        raise AttributeError("'NoneType' object has no attribute 'PyAudio'")

    mock = make_recognizer_mock()
    recognizer = make_recognizer(boom, mock)
    with pytest.raises(PyAudioUnavailableError) as excinfo:
        recognizer.listen_once()
    assert "pip install PyAudio" in excinfo.value.friendly_message


def test_empty_transcription_raises_not_understood():
    mock = make_recognizer_mock()
    mock.recognize_google = lambda audio, language=None: "   "
    mock.listen = lambda source, timeout=None, phrase_time_limit=None: "AUDIO"
    mock.adjust_for_ambient_noise = lambda source, duration=None: None

    recognizer = make_recognizer(lambda: FakeSource(), mock)
    with pytest.raises(SpeechNotUnderstoodError):
        recognizer.listen_once()


def test_unexpected_engine_error_is_wrapped():
    mock = make_recognizer_mock()
    mock.recognize_google = lambda audio, language=None: (_ for _ in ()).throw(
        RuntimeError("socket exploded")
    )
    mock.listen = lambda source, timeout=None, phrase_time_limit=None: "AUDIO"
    mock.adjust_for_ambient_noise = lambda source, duration=None: None

    recognizer = make_recognizer(lambda: FakeSource(), mock)
    with pytest.raises(RecognitionEngineError):
        recognizer.listen_once()


def test_recognizer_without_library_is_unavailable(monkeypatch):
    monkeypatch.setattr("src.speech.speech_recognizer._sr", None)
    recognizer = SpeechRecognizer(recognizer=None)
    assert recognizer.available is False
    with pytest.raises(RecognitionEngineError):
        recognizer.listen_once()


def test_microphone_listing():
    names = ["USB Microphone", "Realtek Audio"]

    mock = make_recognizer_mock()
    recognizer = make_recognizer(lambda: FakeSource(), mock)
    import speech_recognition as real_sr

    original = real_sr.Microphone.list_microphone_names
    real_sr.Microphone.list_microphone_names = staticmethod(lambda: names)
    try:
        assert recognizer.list_microphones() == names
        real_sr.Microphone.list_microphone_names = staticmethod(
            lambda: (_ for _ in ()).throw(OSError("no device"))
        )
        assert recognizer.list_microphones() == []
    finally:
        real_sr.Microphone.list_microphone_names = original


# ---------------------------------------------------------------- whisper
def test_whisper_success_with_injected_transcriber():
    engine = WhisperEngine("tiny", transcribe_fn=lambda audio, model: "offline text")
    assert engine.available
    assert engine.transcribe("AUDIO") == "offline text"


def test_whisper_unavailable_message():
    engine = WhisperEngine("tiny", transcribe_fn=None)
    if engine.available:  # whisper actually installed - force the error path
        engine._transcribe_fn = lambda audio, model: (_ for _ in ()).throw(
            WhisperUnavailableError("missing")
        )
        with pytest.raises(WhisperUnavailableError):
            engine.transcribe("AUDIO")
    else:
        with pytest.raises(WhisperUnavailableError) as excinfo:
            engine.transcribe("AUDIO")
        assert "pip install -U openai-whisper" in excinfo.value.friendly_message


def test_whisper_transcriber_error_propagates():
    def boom(audio, model):
        raise WhisperUnavailableError("not installed")

    engine = WhisperEngine("base", transcribe_fn=boom)
    recognizer = SpeechRecognizer(recognizer=make_recognizer_mock(), whisper_engine=engine)
    recognizer.set_engine("whisper")
    with pytest.raises(WhisperUnavailableError):
        recognizer._transcribe("AUDIO")


def test_set_engine_validation():
    recognizer = SpeechRecognizer(recognizer=make_recognizer_mock())
    recognizer.set_engine("whisper")
    assert recognizer.engine == "whisper"
    recognizer.set_engine("google")
    assert recognizer.engine == "google"
    with pytest.raises(ValueError):
        recognizer.set_engine("siri")


def test_pyaudio_detection_helper():
    assert isinstance(_pyaudio_installed(), bool)


# ------------------------------------------------------------------- tts
def test_tts_speaks_through_queue():
    engine_calls = []

    class FakeEngine:
        def say(self, text):
            engine_calls.append(("say", text))

        def runAndWait(self):
            engine_calls.append(("run",))

        def setProperty(self, key, value):
            engine_calls.append(("prop", key, value))

        def getProperty(self, name):
            return [] if name == "voices" else None

        def stop(self):
            engine_calls.append(("stop",))

    tts = TextToSpeech(engine_factory=FakeEngine)
    events = []
    tts.on_event = events.append
    assert tts.speak("hello world") is True
    assert tts.wait_until_idle(timeout=5)
    assert ("say", "hello world") in engine_calls
    assert any(call == ("run",) for call in engine_calls)
    assert any(e["type"] == "tts_done" for e in events)
    assert tts.available
    tts.shutdown()


def test_tts_preserves_utterance_order():
    spoken = []

    class FakeEngine:
        def say(self, text):
            spoken.append(text)

        def runAndWait(self):
            pass

        def setProperty(self, key, value):
            pass

        def getProperty(self, name):
            return []

    tts = TextToSpeech(engine_factory=FakeEngine)
    tts.speak("first")
    tts.speak("second")
    tts.speak("third")
    assert tts.wait_until_idle(timeout=5)
    assert spoken == ["first", "second", "third"]
    tts.shutdown()


def test_tts_engine_init_failure_degrades_gracefully():
    def factory():
        raise RuntimeError("no speech engine")

    tts = TextToSpeech(engine_factory=factory)
    events = []
    tts.on_event = events.append
    assert tts.speak("anything") is True
    assert tts.wait_until_idle(timeout=3)
    assert tts.available is False
    assert any(e["type"] == "tts_unavailable" for e in events)
    tts.shutdown()


def test_tts_settings_applied_before_speaking():
    recorded = []

    class FakeEngine:
        def setProperty(self, key, value):
            recorded.append((key, value))

        def say(self, text):
            recorded.append(("say", text))

        def runAndWait(self):
            pass

        def getProperty(self, name):
            return []

    tts = TextToSpeech(engine_factory=FakeEngine)
    tts.set_rate(200)
    tts.set_volume(0.5)
    tts.speak("test")
    assert tts.wait_until_idle(timeout=5)
    assert recorded[0] == ("rate", 200)
    assert recorded[1] == ("volume", 0.5)
    assert ("say", "test") in recorded
    tts.shutdown()


def test_tts_setting_clamping():
    tts = TextToSpeech(engine_factory=lambda: None)
    tts.set_rate(999)
    tts.set_volume(5.0)
    assert tts.wait_until_idle(timeout=3)
    assert tts.rate == 300
    assert tts.volume == 1.0
    tts.shutdown()


def test_tts_empty_text_is_ignored():
    spoken = []

    class FakeEngine:
        def say(self, text):
            spoken.append(text)

        def runAndWait(self):
            pass

        def setProperty(self, key, value):
            pass

        def getProperty(self, name):
            return []

    tts = TextToSpeech(engine_factory=FakeEngine)
    assert tts.speak("   ") is False
    assert tts.speak("") is False
    assert tts.wait_until_idle(timeout=3)
    assert spoken == []
    tts.shutdown()


def test_tts_stop_reaches_engine():
    stopped = []

    class FakeEngine:
        def say(self, text):
            pass

        def runAndWait(self):
            pass

        def setProperty(self, key, value):
            pass

        def getProperty(self, name):
            return []

        def stop(self):
            stopped.append(True)

    tts = TextToSpeech(engine_factory=FakeEngine)
    tts.speak("warm up")  # ensure engine is initialised
    tts.wait_until_idle(timeout=5)
    tts.stop()
    assert tts.wait_until_idle(timeout=5)
    assert stopped
    tts.shutdown()


def test_tts_worker_stops_on_shutdown():
    class FakeEngine:
        def say(self, text):
            pass

        def runAndWait(self):
            pass

        def setProperty(self, key, value):
            pass

        def getProperty(self, name):
            return []

        def stop(self):
            pass

    tts = TextToSpeech(engine_factory=FakeEngine)
    thread = tts._thread
    tts.shutdown()
    assert not thread.is_alive()


def test_tts_without_pyttsx3_module(monkeypatch):
    monkeypatch.setattr("src.speech.text_to_speech.pyttsx3", None)
    events = []
    tts = TextToSpeech(on_event=events.append)
    tts.speak("hello")
    assert tts.wait_until_idle(timeout=3)
    assert tts.available is False
    assert any(e["type"] == "tts_unavailable" for e in events)
    tts.shutdown()


# ---------------------------------------------------- tts interruption model
class InterruptibleEngine:
    """Fake engine whose ``runAndWait`` blocks until ``stop()`` breaks the
    loop - mirroring a real pyttsx3 driver while an utterance is playing.
    A queue-serialised stop would only arrive after the 5 s block, so these
    tests genuinely prove that stop() interrupts immediately."""

    def __init__(self) -> None:
        self._stop_event = threading.Event()
        self.spoken: list[str] = []
        self.stop_calls = 0
        self.released = threading.Event()

    def say(self, text):
        self.spoken.append(text)

    def runAndWait(self):
        self._stop_event.wait(timeout=5.0)  # "speaking" until stop() arrives
        self.released.set()

    def setProperty(self, key, value):
        pass

    def getProperty(self, name):
        return []

    def stop(self):
        self.stop_calls += 1
        self._stop_event.set()


def test_tts_stop_interrupts_current_utterance_immediately():
    engine = InterruptibleEngine()
    events = []
    tts = TextToSpeech(engine_factory=lambda: engine, on_event=events.append)
    tts.speak("a fairly long weather response")
    time.sleep(0.3)  # let the worker enter runAndWait
    start = time.monotonic()
    tts.stop()  # called from the "GUI" thread while the worker is speaking
    assert engine.released.wait(timeout=3.0), "runAndWait was not interrupted"
    elapsed = time.monotonic() - start
    assert elapsed < 2.0, f"stop took {elapsed:.2f}s - interruption not immediate"
    done = [e for e in events if e["type"] == "tts_done"]
    assert done and done[0].get("interrupted") is True
    tts.shutdown()


def test_tts_stop_drops_queued_utterances():
    engine = InterruptibleEngine()
    events = []
    tts = TextToSpeech(engine_factory=lambda: engine, on_event=events.append)
    tts.speak("first")
    time.sleep(0.25)  # worker is busy speaking the first utterance
    tts.speak("second")  # queued behind it
    tts.stop()
    assert tts.wait_until_idle(timeout=3.0)
    assert "second" not in engine.spoken, "stale utterance was still spoken"
    assert any(
        e["type"] == "tts_done" and e.get("interrupted") for e in events
    )
    tts.shutdown()


def test_tts_accepts_new_utterance_after_stop():
    engine = InterruptibleEngine()
    tts = TextToSpeech(engine_factory=lambda: engine)
    tts.speak("old answer")
    time.sleep(0.25)
    tts.stop()
    assert tts.wait_until_idle(timeout=3.0)
    tts.speak("new answer")  # the engine must recover and speak again
    assert tts.wait_until_idle(timeout=3.0)
    assert "new answer" in engine.spoken
    tts.shutdown()


def test_tts_shutdown_cuts_current_speech():
    engine = InterruptibleEngine()
    tts = TextToSpeech(engine_factory=lambda: engine)
    tts.speak("goodbye speech")
    time.sleep(0.25)
    tts.shutdown()
    assert not tts._thread.is_alive(), "worker did not stop promptly"
    assert engine.stop_calls >= 1
