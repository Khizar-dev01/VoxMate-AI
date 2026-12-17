"""GUI smoke tests - skipped automatically when no display is available.

These tests exercise the real Tkinter window with the real assistant
pipeline (microphone and speakers are never touched).
"""

from __future__ import annotations

import time

import pytest

tkinter = pytest.importorskip("tkinter")


def _display_available() -> bool:
    try:
        import tkinter as tk

        root = tk.Tk()
        root.withdraw()
        root.destroy()
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(
    not _display_available(), reason="no graphical display available"
)


@pytest.fixture
def window():
    import tkinter as tk

    from src.assistant.voice_assistant import VoiceAssistant
    from src.ui.main_window import MainWindow

    root = tk.Tk()
    root.withdraw()
    assistant = VoiceAssistant(speak_enabled=False)
    main = MainWindow(root, assistant)
    try:
        yield root, main
    finally:
        try:
            main.on_close()
        except Exception:
            pass


def pump(root, seconds=1.5):
    """Run the Tk event loop long enough for queued events to be handled."""
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            root.update()
        except tkinter.TclError:
            return
        time.sleep(0.02)


def test_window_builds_with_branding(window):
    root, main = window
    assert "VoxMate AI" in root.title()
    assert main._mic_canvas is not None
    assert main._history is not None
    pump(root, 0.3)


def test_typed_command_flows_through_pipeline(window):
    root, main = window
    main._submit_typed("what time is it")
    pump(root, 2.0)
    history = main._history.get("1.0", "end")
    assert "You:" in history
    assert re_time(history)


def re_time(history: str) -> bool:
    import re

    return bool(re.search(r"The time is \d{1,2}:\d{2} (AM|PM)", history))


def test_unknown_command_shows_helpful_message(window):
    root, main = window
    main._submit_typed("make me a sandwich")
    pump(root, 2.0)
    history = main._history.get("1.0", "end")
    assert "help" in history.lower()


def test_clear_conversation(window):
    root, main = window
    main._submit_typed("hello")
    pump(root, 1.0)
    main._clear_conversation()
    assert main._history.get("1.0", "end").strip() == ""


# ------------------------------------------------------- confirmation dialog
def test_confirmation_callback_returns_answer_on_main_thread(window, monkeypatch):
    root, main = window
    from tkinter import messagebox

    asked = []

    def fake_askyesno(*args, **kwargs):
        asked.append(args[1] if len(args) > 1 else kwargs.get("message", ""))
        return True

    monkeypatch.setattr(messagebox, "askyesno", fake_askyesno)
    assert main.confirm_action("Command Prompt") is True
    assert asked and "Command Prompt" in asked[0]

    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: False)
    assert main.confirm_action("Command Prompt") is False


def test_confirmation_from_worker_thread_blocks_until_answer(window, monkeypatch):
    """The handler calls confirm_action on worker threads; the dialog must
    be marshalled to the Tk main thread and the worker must block until the
    user answers."""
    root, main = window
    import threading

    from tkinter import messagebox

    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: True)
    result = {}

    def worker():
        result["value"] = main.confirm_action("Command Prompt")

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    deadline = time.time() + 5.0
    while thread.is_alive() and time.time() < deadline:
        root.update()  # pump the Tk loop so the scheduled dialog runs
        time.sleep(0.01)
    thread.join(timeout=1.0)
    assert result.get("value") is True
