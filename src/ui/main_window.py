"""VoxMate AI main window.

All widget access happens on the Tk main thread: worker threads (listening,
commands, speech) only push plain dict events into a ``queue.Queue`` which
``_poll_events`` drains via ``root.after``. This keeps the interface fully
responsive during recognition, network calls and speech output.
"""

from __future__ import annotations

import queue
import threading
import tkinter as tk
import webbrowser
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, ttk

from config import Config
from src.assistant.response_builder import help_text
from src.assistant.voice_assistant import VoiceAssistant
from src.ui.theme import Theme, build_fonts

_BASE_DIR = Path(__file__).resolve().parents[2]
_STATE_LABELS = {
    "idle": "Ready",
    "listening": "Listening...",
    "processing": "Processing...",
    "speaking": "Speaking...",
}


class MainWindow:
    """Builds and drives the entire desktop interface."""

    def __init__(
        self,
        root: tk.Tk,
        assistant: VoiceAssistant,
        demo_script: Path | None = None,
    ) -> None:
        self.root = root
        self.assistant = assistant
        self.config = Config
        self.events: queue.Queue = queue.Queue()
        self.fonts = build_fonts(root)
        self._mic_job: str | None = None
        self._demo_lines: list[tuple[str, str]] = []
        self._link_count = 0
        self._voices: list[dict] = []
        self._closing = False
        self._pending_confirms: set[threading.Event] = set()
        self._pending_confirms_lock = threading.Lock()

        assistant.on_event = self.events.put
        self._configure_window()
        self._build_styles()
        self._build_layout()
        self._welcome()
        self._probe_microphone()
        self.root.after(80, self._poll_events)

        if demo_script is not None:
            self._demo_lines = self._load_demo_script(demo_script)
            if self._demo_lines:
                self.root.after(800, self._run_demo)

    # ---------------------------------------------------------------- setup
    def _configure_window(self) -> None:
        self.root.title(f"{self.config.APP_NAME} - {self.config.APP_TAGLINE}")
        self.root.geometry("1150x760")
        self.root.minsize(980, 640)
        self.root.configure(bg=Theme.BG)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        icon = _BASE_DIR / "static" / "icons" / "voxmate.png"
        if icon.exists():
            try:
                self._icon_image = tk.PhotoImage(file=str(icon))
                self.root.iconphoto(True, self._icon_image)
            except tk.TclError:
                pass

    def _build_styles(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(
            "Vox.TCombobox",
            fieldbackground=Theme.INPUT_BG,
            background=Theme.PANEL_ALT,
            foreground=Theme.TEXT,
            arrowcolor=Theme.TEXT,
            bordercolor=Theme.BORDER,
            lightcolor=Theme.INPUT_BG,
            darkcolor=Theme.INPUT_BG,
            selectbackground=Theme.INPUT_BG,
            selectforeground=Theme.TEXT,
        )
        style.map(
            "Vox.TCombobox",
            fieldbackground=[("readonly", Theme.INPUT_BG)],
            foreground=[("readonly", Theme.TEXT)],
        )
        self.root.option_add("*TCombobox*Listbox.background", Theme.PANEL)
        self.root.option_add("*TCombobox*Listbox.foreground", Theme.TEXT)
        self.root.option_add("*TCombobox*Listbox.selectBackground", Theme.ACCENT)
        self.root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")

    def _make_button(self, parent, text, command, kind="neutral", wide=False, **kwargs):
        colors = {
            "accent": (Theme.ACCENT, "#ffffff", Theme.ACCENT_DARK),
            "neutral": (Theme.PANEL_ALT, Theme.TEXT, Theme.BORDER),
            "danger": (Theme.PANEL_ALT, Theme.ERROR, Theme.BORDER),
        }[kind]
        bg, fg, active = colors
        button = tk.Button(
            parent,
            text=text,
            command=command,
            bg=bg,
            fg=fg,
            activebackground=active,
            activeforeground=fg,
            relief="flat",
            bd=0,
            padx=14 if not wide else 18,
            pady=7,
            cursor="hand2",
            font=self.fonts["button"],
            disabledforeground=Theme.TEXT_DIM,
            **kwargs,
        )
        return button

    def _build_layout(self) -> None:
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=0)
        self.root.rowconfigure(1, weight=1)
        self.root.rowconfigure(2, weight=0)

        self._build_header()
        body = tk.Frame(self.root, bg=Theme.BG)
        body.grid(row=1, column=0, sticky="nsew", padx=18, pady=(12, 6))
        body.columnconfigure(0, weight=3)
        body.columnconfigure(1, weight=2)
        body.rowconfigure(0, weight=1)
        self._build_left_panel(body)
        self._build_right_panel(body)
        self._build_status_bar()

    def _build_header(self) -> None:
        header = tk.Frame(self.root, bg=Theme.PANEL)
        header.grid(row=0, column=0, sticky="nsew")
        header.columnconfigure(0, weight=1)

        title_box = tk.Frame(header, bg=Theme.PANEL)
        title_box.grid(row=0, column=0, sticky="w", padx=20, pady=10)
        tk.Label(
            title_box,
            text=self.config.APP_NAME,
            bg=Theme.PANEL,
            fg=Theme.TEXT,
            font=self.fonts["title"],
        ).pack(anchor="w")
        tk.Label(
            title_box,
            text=f"{self.config.APP_TAGLINE}  -  listen, understand, respond",
            bg=Theme.PANEL,
            fg=Theme.TEXT_DIM,
            font=self.fonts["tagline"],
        ).pack(anchor="w")

        pill = tk.Frame(header, bg=Theme.PANEL)
        pill.grid(row=0, column=1, sticky="e", padx=20)
        self._status_dot = tk.Canvas(
            pill, width=14, height=14, bg=Theme.PANEL, highlightthickness=0
        )
        self._status_dot.pack(side="left", padx=(0, 8))
        self._status_dot_dot = self._status_dot.create_oval(
            2, 2, 12, 12, fill=Theme.SUCCESS, outline=""
        )
        self._status_label = tk.Label(
            pill,
            text="Ready",
            bg=Theme.PANEL,
            fg=Theme.TEXT,
            font=self.fonts["body_bold"],
        )
        self._status_label.pack(side="left")
        self._set_status("Ready", Theme.SUCCESS)

    def _build_left_panel(self, body) -> None:
        left = tk.Frame(body, bg=Theme.BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        left.columnconfigure(0, weight=1)
        left.rowconfigure(5, weight=1)

        # -- microphone -----------------------------------------------------
        mic_area = tk.Frame(left, bg=Theme.BG)
        mic_area.grid(row=0, column=0, pady=(2, 6))
        self._mic_canvas = tk.Canvas(
            mic_area, width=150, height=150, bg=Theme.BG, highlightthickness=0, cursor="hand2"
        )
        self._mic_canvas.pack()
        self._mic_canvas.bind("<Button-1>", lambda _e: self._start_listening())
        self._draw_mic(Theme.PANEL_ALT, Theme.ACCENT)
        tk.Label(
            mic_area,
            text="Push to talk - click the mic or press Start",
            bg=Theme.BG,
            fg=Theme.TEXT_DIM,
            font=self.fonts["small"],
        ).pack(pady=(2, 8))

        controls = tk.Frame(left, bg=Theme.BG)
        controls.grid(row=1, column=0, pady=(0, 10))
        self._start_button = self._make_button(
            controls, "Start Listening", self._start_listening, kind="accent"
        )
        self._start_button.pack(side="left", padx=4)
        self._stop_button = self._make_button(
            controls, "Stop", self._stop_listening, kind="danger", state="disabled"
        )
        self._stop_button.pack(side="left", padx=4)
        self._clear_button = self._make_button(
            controls, "Clear Conversation", self._clear_conversation
        )
        self._clear_button.pack(side="left", padx=4)
        self._help_button = self._make_button(
            controls, "Help", lambda: self._submit_typed("what can you do")
        )
        self._help_button.pack(side="left", padx=4)

        # -- transcript -----------------------------------------------------
        tk.Label(
            left, text="YOU SAID", bg=Theme.BG, fg=Theme.TEXT_DIM, font=self.fonts["h2"]
        ).grid(row=2, column=0, sticky="w", pady=(2, 4))
        self._transcript = tk.Text(
            left, height=2, wrap="word", bg=Theme.PANEL, fg=Theme.TEXT,
            font=self.fonts["transcript"], relief="flat", padx=12, pady=10,
            insertbackground=Theme.TEXT, selectbackground=Theme.ACCENT,
        )
        self._transcript.grid(row=3, column=0, sticky="ew", pady=(0, 8))
        self._transcript.tag_configure("dim", foreground=Theme.TEXT_DIM)
        self._transcript.insert("1.0", "Your recognised speech will appear here.", "dim")
        self._transcript.configure(state="disabled")

        # -- conversation history -------------------------------------------
        tk.Label(
            left, text="CONVERSATION", bg=Theme.BG, fg=Theme.TEXT_DIM,
            font=self.fonts["h2"],
        ).grid(row=4, column=0, sticky="w", pady=(0, 4))
        history_wrap = tk.Frame(left, bg=Theme.BG)
        history_wrap.grid(row=5, column=0, sticky="nsew")
        history_wrap.columnconfigure(0, weight=1)
        history_wrap.rowconfigure(0, weight=1)

        self._history = tk.Text(
            history_wrap, wrap="word", bg=Theme.PANEL, fg=Theme.TEXT,
            font=self.fonts["body"], relief="flat", padx=14, pady=10,
            insertbackground=Theme.TEXT, selectbackground=Theme.ACCENT,
            state="disabled",
        )
        self._history.grid(row=0, column=0, sticky="nsew")
        scroll = tk.Scrollbar(history_wrap, command=self._history.yview, width=10)
        scroll.grid(row=0, column=1, sticky="ns")
        self._history.configure(yscrollcommand=scroll.set)
        for tag, fg, font in (
            ("meta", Theme.TEXT_DIM, self.fonts["small"]),
            ("user_name", Theme.ACCENT, self.fonts["body_bold"]),
            ("user_msg", Theme.TEXT, self.fonts["body"]),
            ("bot_name", Theme.SUCCESS, self.fonts["body_bold"]),
            ("bot_msg", Theme.TEXT, self.fonts["body"]),
            ("error_msg", Theme.ERROR, self.fonts["body"]),
        ):
            self._history.tag_configure(tag, foreground=fg, font=font)

        # -- typed-command fallback ------------------------------------------
        input_row = tk.Frame(left, bg=Theme.BG)
        input_row.grid(row=6, column=0, sticky="ew", pady=(10, 0))
        input_row.columnconfigure(0, weight=1)
        self._entry = tk.Entry(
            input_row, bg=Theme.INPUT_BG, fg=Theme.TEXT, relief="flat",
            insertbackground=Theme.ACCENT, font=self.fonts["body"],
        )
        self._entry.grid(row=0, column=0, sticky="ew", ipady=8, padx=(0, 8))
        self._entry.bind("<Return>", lambda _e: self._submit_typed(self._entry.get()))
        send = self._make_button(input_row, "Send", lambda: self._submit_typed(self._entry.get()))
        send.grid(row=0, column=1)
        tk.Label(
            left, text="No microphone? Type a command and press Enter.",
            bg=Theme.BG, fg=Theme.TEXT_DIM, font=self.fonts["small"],
        ).grid(row=7, column=0, sticky="w", pady=(4, 0))

    def _build_right_panel(self, body) -> None:
        right = tk.Frame(body, bg=Theme.PANEL)
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(2, weight=1)

        tk.Label(
            right, text="VOICE SETTINGS", bg=Theme.PANEL, fg=Theme.TEXT_DIM,
            font=self.fonts["h2"], anchor="w",
        ).grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 8))

        settings = tk.Frame(right, bg=Theme.PANEL)
        settings.grid(row=1, column=0, sticky="ew", padx=16)
        settings.columnconfigure(1, weight=1)

        tk.Label(settings, text="Speech rate", bg=Theme.PANEL, fg=Theme.TEXT,
                 font=self.fonts["body"]).grid(row=0, column=0, sticky="w")
        self._rate_value = tk.Label(settings, text=str(self.assistant.tts.rate),
                                    bg=Theme.PANEL, fg=Theme.ACCENT_SOFT,
                                    font=self.fonts["body_bold"], width=4)
        self._rate_value.grid(row=0, column=2, sticky="e")
        self._rate_scale = tk.Scale(
            settings, from_=80, to=240, orient="horizontal", showvalue=False,
            bg=Theme.PANEL, fg=Theme.TEXT_DIM, troughcolor=Theme.INPUT_BG,
            highlightthickness=0, bd=0, activebackground=Theme.ACCENT,
            command=self._on_rate_change, resolution=5,
        )
        self._rate_scale.set(self.assistant.tts.rate)
        self._rate_scale.grid(row=1, column=0, columnspan=3, sticky="ew")

        tk.Label(settings, text="Volume", bg=Theme.PANEL, fg=Theme.TEXT,
                 font=self.fonts["body"]).grid(row=2, column=0, sticky="w", pady=(8, 0))
        self._volume_value = tk.Label(
            settings, text=f"{self.assistant.tts.volume:.0%}", bg=Theme.PANEL,
            fg=Theme.ACCENT_SOFT, font=self.fonts["body_bold"], width=4)
        self._volume_value.grid(row=2, column=2, sticky="e", pady=(8, 0))
        self._volume_scale = tk.Scale(
            settings, from_=0.0, to=1.0, orient="horizontal", showvalue=False,
            bg=Theme.PANEL, fg=Theme.TEXT_DIM, troughcolor=Theme.INPUT_BG,
            highlightthickness=0, bd=0, activebackground=Theme.ACCENT,
            command=self._on_volume_change, resolution=0.05,
        )
        self._volume_scale.set(self.assistant.tts.volume)
        self._volume_scale.grid(row=3, column=0, columnspan=3, sticky="ew")

        tk.Label(settings, text="Voice", bg=Theme.PANEL, fg=Theme.TEXT,
                 font=self.fonts["body"]).grid(row=4, column=0, sticky="w", pady=(10, 2))
        self._voice_combo = ttk.Combobox(
            settings, state="readonly", font=self.fonts["body"], style="Vox.TCombobox"
        )
        self._voice_combo["values"] = ["System default"]
        self._voice_combo.current(0)
        self._voice_combo.grid(row=5, column=0, columnspan=3, sticky="ew")
        self._voice_combo.bind("<<ComboboxSelected>>", self._on_voice_change)

        tk.Label(settings, text="Recognition engine", bg=Theme.PANEL, fg=Theme.TEXT,
                 font=self.fonts["body"]).grid(row=6, column=0, sticky="w", pady=(10, 2))
        self._engine_combo = ttk.Combobox(
            settings, state="readonly", font=self.fonts["body"], style="Vox.TCombobox"
        )
        self._engine_combo["values"] = [
            "Google (online, default)", "Whisper (offline, optional)"
        ]
        self._engine_combo.current(0)
        self._engine_combo.grid(row=7, column=0, columnspan=3, sticky="ew")
        self._engine_combo.bind("<<ComboboxSelected>>", self._on_engine_change)

        self._autospeak_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            settings, text="Speak responses aloud", variable=self._autospeak_var,
            command=self._on_autospeak_change, bg=Theme.PANEL, fg=Theme.TEXT_DIM,
            selectcolor=Theme.INPUT_BG, activebackground=Theme.PANEL,
            activeforeground=Theme.TEXT, relief="flat", bd=0, font=self.fonts["body"],
            highlightthickness=0, cursor="hand2",
        ).grid(row=8, column=0, columnspan=3, sticky="w", pady=(12, 0))

        self._continuous_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            settings, text="Continuous listening (advanced)", variable=self._continuous_var,
            command=self._on_continuous_change, bg=Theme.PANEL, fg=Theme.TEXT_DIM,
            selectcolor=Theme.INPUT_BG, activebackground=Theme.PANEL,
            activeforeground=Theme.TEXT, relief="flat", bd=0, font=self.fonts["body"],
            highlightthickness=0, cursor="hand2",
        ).grid(row=9, column=0, columnspan=3, sticky="w", pady=(4, 8))

        tk.Label(
            right, text="AVAILABLE COMMANDS", bg=Theme.PANEL, fg=Theme.TEXT_DIM,
            font=self.fonts["h2"], anchor="w",
        ).grid(row=2, column=0, sticky="ew", padx=16, pady=(16, 4))
        help_box = tk.Text(
            right, wrap="word", bg=Theme.PANEL, fg=Theme.TEXT_DIM,
            font=self.fonts["body"], relief="flat", padx=14, pady=8,
            height=14, state="disabled", selectbackground=Theme.ACCENT,
        )
        help_box.grid(row=3, column=0, sticky="nsew", padx=8, pady=(0, 12))
        right.rowconfigure(3, weight=1)
        help_box.configure(state="normal")
        help_box.insert("1.0", help_text(self.config))
        help_box.configure(state="disabled")

    def _build_status_bar(self) -> None:
        bar = tk.Frame(self.root, bg=Theme.PANEL)
        bar.grid(row=2, column=0, sticky="nsew")
        bar.columnconfigure(0, weight=1)
        self._mic_status = tk.Label(
            bar, text="Microphone: checking...", bg=Theme.PANEL, fg=Theme.TEXT_DIM,
            font=self.fonts["small"], anchor="w",
        )
        self._mic_status.grid(row=0, column=0, sticky="w", padx=20, pady=6)
        tk.Label(
            bar,
            text=f"v{self.config.APP_VERSION}  -  Weather: Open-Meteo  -  "
                 "Knowledge: Wikipedia  -  Speech: Google / Whisper",
            bg=Theme.PANEL, fg=Theme.TEXT_DIM, font=self.fonts["small"], anchor="e",
        ).grid(row=0, column=1, sticky="e", padx=20, pady=6)

    # ------------------------------------------------------------ mic visual
    def _draw_mic(self, circle_fill: str, glyph_color: str) -> None:
        canvas = self._mic_canvas
        canvas.delete("all")
        canvas.create_oval(10, 10, 140, 140, fill=circle_fill, outline=Theme.ACCENT, width=2)
        canvas.create_oval(62, 38, 88, 88, fill=glyph_color, outline="")
        canvas.create_arc(52, 62, 98, 106, start=15, extent=150, style="arc",
                          outline=glyph_color, width=3)
        canvas.create_line(75, 106, 75, 116, fill=glyph_color, width=3)
        canvas.create_line(60, 116, 90, 116, fill=glyph_color, width=3, capstyle="round")

    def _animate_mic(self, phase: int = 0) -> None:
        fills = (Theme.ACCENT, Theme.ACCENT_SOFT)
        self._draw_mic(fills[phase % 2], "#ffffff")
        self._mic_job = self.root.after(420, lambda: self._animate_mic(phase + 1))

    def _stop_mic_animation(self) -> None:
        if self._mic_job is not None:
            try:
                self.root.after_cancel(self._mic_job)
            except Exception:
                pass
            self._mic_job = None
        self._draw_mic(Theme.PANEL_ALT, Theme.ACCENT)

    # ------------------------------------------------------------- settings
    # NOTE: TTS events are forwarded by VoiceAssistant._on_tts_event into the
    # same event queue - the GUI never overrides tts.on_event directly.

    def _on_rate_change(self, raw_value: str) -> None:
        rate = int(float(raw_value))
        self._rate_value.configure(text=str(rate))
        self.assistant.tts.set_rate(rate)

    def _on_volume_change(self, raw_value: str) -> None:
        volume = float(raw_value)
        self._volume_value.configure(text=f"{volume:.0%}")
        self.assistant.tts.set_volume(volume)

    def _on_voice_change(self, _event=None) -> None:
        index = self._voice_combo.current()
        if index <= 0 or index > len(self._voices):
            self.assistant.tts.set_voice("")
            return
        voice = self._voices[index - 1]
        self.assistant.tts.set_voice(voice.get("id", ""))

    def _on_engine_change(self, _event=None) -> None:
        choice = self._engine_combo.current()
        if choice == 1:
            if not self.assistant.recognizer.whisper_available:
                self._engine_combo.current(0)
                self._set_status("Whisper not installed", Theme.ERROR)
                self._append_history(
                    "VoxMate",
                    "The offline Whisper engine is not installed. Run "
                    "'pip install -U openai-whisper' (and install ffmpeg) to "
                    "enable it. Continuing with Google recognition.",
                    error=True,
                )
                return
            self.assistant.recognizer.set_engine("whisper")
            self._set_status("Engine: Whisper (offline)", Theme.SUCCESS)
        else:
            self.assistant.recognizer.set_engine("google")
            self._set_status("Engine: Google (online)", Theme.SUCCESS)

    def _on_autospeak_change(self) -> None:
        self.assistant.set_speak_enabled(self._autospeak_var.get())

    def _on_continuous_change(self) -> None:
        self.assistant.set_continuous(self._continuous_var.get())

    # ------------------------------------------------------------ UI helpers
    def _set_status(self, text: str, color: str) -> None:
        self._status_label.configure(text=text)
        self._status_dot.itemconfigure(self._status_dot_dot, fill=color)

    def _append_history(
        self,
        who: str,
        text: str,
        user: bool = False,
        error: bool = False,
        intent: str | None = None,
        source: tuple[str, str] | None = None,
    ) -> None:
        box = self._history
        box.configure(state="normal")
        timestamp = datetime.now().strftime("%H:%M:%S")
        box.insert("end", f"{timestamp}  ", "meta")
        if intent:
            box.insert("end", f"[{intent}]  ", "meta")
        box.insert("end", f"{who}: ", "user_name" if user else "bot_name")
        box.insert("end", f"{text}\n", "user_msg" if user else "error_msg" if error else "bot_msg")
        if source and source[0]:
            self._link_count += 1
            tag = f"link_{self._link_count}"
            label, url = source[1], source[0]
            box.insert("end", f"        {label}\n", "meta")
            line_no = int(box.index("end-1c").split(".")[0]) - 1
            box.tag_add(tag, f"{line_no}.8", f"{line_no}.{8 + len(label)}")
            box.tag_configure(tag, foreground=Theme.ACCENT, underline=True)
            box.tag_bind(tag, "<Button-1>", lambda _e, u=url: self._open_link(u))
            box.tag_bind(tag, "<Enter>", lambda _e: box.configure(cursor="hand2"))
            box.tag_bind(tag, "<Leave>", lambda _e: box.configure(cursor=""))
        # keep the widget bounded during long sessions
        if int(box.index("end-1c").split(".")[0]) > 400:
            box.delete("1.0", "50.0")
        box.see("end")
        box.configure(state="disabled")

    def _open_link(self, url: str) -> None:
        url = (url or "").strip()
        if url.startswith(("http://", "https://")):
            try:
                webbrowser.open(url)
            except Exception:
                self._set_status("Browser could not be opened", Theme.ERROR)

    def _submit_typed(self, text: str) -> None:
        text = (text or "").strip()
        if not text or self._closing:
            return
        self._entry.delete(0, "end")
        self.assistant.process_command_async(text)

    def _start_listening(self) -> None:
        if self._closing or self.assistant.listening:
            return
        started = self.assistant.start_listening(
            continuous=self._continuous_var.get()
        )
        if not started:
            self._set_status("Microphone unavailable", Theme.ERROR)

    def _stop_listening(self) -> None:
        self.assistant.stop_listening()
        # Stop() now interrupts the current utterance immediately: it calls
        # the engine's stop from this thread and invalidates queued speech
        # (see TextToSpeech.stop for the interruption model).
        self.assistant.tts.stop()
        self._set_status("Ready", Theme.SUCCESS)

    def _clear_conversation(self) -> None:
        self._history.configure(state="normal")
        self._history.delete("1.0", "end")
        self._history.configure(state="disabled")
        self._set_status("Conversation cleared", Theme.SUCCESS)

    # ------------------------------------------------------- confirmations
    def confirm_action(self, display_name: str) -> bool:
        """Yes/No dialog for risky actions (e.g. Command Prompt).

        This is the callback the command handler invokes for allowlist
        entries flagged ``requires_confirmation``. It runs on WORKER
        threads, where Tkinter calls are forbidden (``root.after`` raises
        "main thread is not in main loop"), so the request is handed to the
        Tk main thread through the same thread-safe event queue used for
        all other UI updates, and the worker blocks until the user answers
        (bounded by a 30 s safety timeout). On the main thread it asks
        directly. A closing window releases pending workers immediately.
        """
        if self._closing:
            return False
        if threading.current_thread() is threading.main_thread():
            return self._ask_confirmation(display_name)
        done = threading.Event()
        result = {"confirmed": False}
        with self._pending_confirms_lock:
            self._pending_confirms.add(done)
        self.events.put(
            {
                "type": "confirm_request",
                "display": display_name,
                "done": done,
                "result": result,
            }
        )
        done.wait(timeout=30.0)
        with self._pending_confirms_lock:
            self._pending_confirms.discard(done)
        return result["confirmed"]

    def _on_confirm_request_event(self, event: dict) -> None:
        """Main thread: show the dialog for a queued worker request."""
        confirmed = self._ask_confirmation(event.get("display", "that"))
        result = event.get("result") or {}
        result["confirmed"] = confirmed
        done = event.get("done")
        if done is not None:
            done.set()

    def _ask_confirmation(self, display_name: str) -> bool:
        try:
            return bool(
                messagebox.askyesno(
                    "Confirm action",
                    f"Open {display_name} now?",
                    parent=self.root,
                )
            )
        except Exception:  # never break a worker thread over a dialog
            return False

    def _probe_microphone(self) -> None:
        recognizer = self.assistant.recognizer
        if not recognizer.available:
            text = "Microphone: speech recognition library missing"
        else:
            names = recognizer.list_microphones()
            text = (
                f"Microphone: ready - {len(names)} device(s) detected"
                if names
                else "Microphone: not detected - use the text input below"
            )
        self._mic_status.configure(text=text)

    def _welcome(self) -> None:
        self._append_history(
            "VoxMate",
            f"Welcome to {self.config.APP_NAME}! Click the microphone and "
            "speak, or type a command below. Say 'help' any time.",
        )

    # -------------------------------------------------------------- events
    def _poll_events(self) -> None:
        try:
            while True:
                event = self.events.get_nowait()
                self._handle_event(event)
        except queue.Empty:
            pass
        except tk.TclError:
            return  # window destroyed
        if not self._closing:
            self.root.after(80, self._poll_events)

    def _handle_event(self, event: dict) -> None:
        kind = event.get("type")
        if kind == "state":
            self._on_state_event(event["value"])
        elif kind == "transcript":
            self._on_transcript_event(event["text"])
        elif kind == "response":
            self._on_response_event(event)
        elif kind == "speech_error":
            self._on_speech_error_event(event)
        elif kind == "exit":
            self._on_exit_event()
        elif kind == "listening_stopped":
            self._append_history("VoxMate", "Listening stopped.")
        elif kind == "confirm_request":
            self._on_confirm_request_event(event)
        elif kind == "tts_voices":
            self._on_tts_voices_event(event.get("voices") or [])
        elif kind == "tts_unavailable":
            self._set_status("Voice output unavailable (text only)", Theme.WARNING)
        elif kind == "tts_ready":
            self._set_status("Ready", Theme.SUCCESS)

    def _on_state_event(self, value: str) -> None:
        color = Theme.STATE_COLORS.get(value, Theme.SUCCESS)
        self._set_status(_STATE_LABELS.get(value, value.title()), color)
        listening = value == "listening"
        if listening:
            if self._mic_job is None:
                self._animate_mic()
        else:
            self._stop_mic_animation()
        self._start_button.configure(state="disabled" if listening else "normal")
        self._stop_button.configure(
            state="normal" if listening or value == "processing" else "disabled"
        )

    def _on_transcript_event(self, text: str) -> None:
        self._transcript.configure(state="normal")
        self._transcript.delete("1.0", "end")
        self._transcript.insert("1.0", text)
        self._transcript.configure(state="disabled")
        self._append_history("You", text, user=True)

    def _on_response_event(self, event: dict) -> None:
        data = event.get("data") or {}
        source = None
        if data.get("source_url"):
            source = (data["source_url"], data.get("source_label") or "Source")
        self._append_history(
            "VoxMate",
            event.get("text", ""),
            error=not event.get("success", True),
            intent=event.get("intent_name"),
            source=source,
        )
        if not event.get("success", True):
            self._set_status("Something went wrong", Theme.ERROR)
        if event.get("exit_requested"):
            self._mic_canvas.unbind("<Button-1>")
            self._start_button.configure(state="disabled")

    def _on_speech_error_event(self, event: dict) -> None:
        self._append_history("VoxMate", event.get("message", "Speech error."), error=True)
        self._set_status("Speech problem", Theme.ERROR)

    def _on_exit_event(self) -> None:
        self._set_status("Session ended - goodbye", Theme.SUCCESS)
        self._closing = True
        self.root.after(1800, self.on_close)

    def _on_tts_voices_event(self, voices: list[dict]) -> None:
        self._voices = voices
        names = ["System default"] + [
            str(v.get("name") or v.get("id") or "Voice").strip() for v in voices
        ]
        self._voice_combo.configure(state="readonly")
        self._voice_combo["values"] = names
        if self._voice_combo.current() == -1:
            self._voice_combo.current(0)

    # ---------------------------------------------------------------- demo
    @staticmethod
    def _load_demo_script(path: Path) -> list[tuple[str, str]]:
        lines = []
        try:
            for raw in path.read_text(encoding="utf-8").splitlines():
                raw = raw.strip()
                if not raw or raw.startswith("#"):
                    continue
                command, _, value = raw.partition(":")
                lines.append((command.strip().lower(), value.strip()))
        except OSError:
            return []
        return lines

    def _run_demo(self, index: int = 0) -> None:
        if self._closing or index >= len(self._demo_lines):
            return
        command, value = self._demo_lines[index]
        next_step = lambda: self._run_demo(index + 1)  # noqa: E731
        if command == "wait":
            delay_ms = max(100, int(float(value or 1) * 1000))
            self.root.after(delay_ms, next_step)
        elif command == "say":
            self._submit_typed(value)
            self.root.after(900, next_step)
        else:
            next_step()

    # ---------------------------------------------------------------- close
    def on_close(self) -> None:
        if getattr(self, "_close_done", False):
            return
        self._close_done = True
        self._closing = True
        # Release any worker still blocked in a confirmation wait.
        with self._pending_confirms_lock:
            pending = list(self._pending_confirms)
        for done_event in pending:
            done_event.set()
        try:
            self.assistant.shutdown()
        finally:
            try:
                self.root.destroy()
            except tk.TclError:
                pass
