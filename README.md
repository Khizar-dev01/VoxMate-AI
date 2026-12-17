# VoxMate AI - Personal Voice Assistant

A voice-controlled desktop assistant for Windows: speak into your microphone, VoxMate converts your speech to text, understands what you want, performs the task, and answers out loud with natural text-to-speech.

Built as a Pynexia Technology internship project (medium level). Clean modular architecture, 183 automated tests, graceful error handling, and a modern dark desktop UI - all with **zero API keys required**.

---

## 1. Project Overview

VoxMate AI listens for a spoken command, transcribes it with speech recognition, classifies the user's intent (time, date, weather, Wikipedia, web search, opening apps or websites, help, exit), executes the matching service, and replies both on screen and through the speakers.

- **Push-to-talk by default** - click the mic (or *Start Listening*), speak one command, done. Continuous listening is available as an opt-in toggle with a visible *Stop* control. In continuous mode VoxMate waits until it has finished speaking before capturing again, so the microphone never picks up the assistant's own voice.
- **Fully usable without a microphone** - a text-command box provides the same pipeline (also used by the built-in demo mode).
- **Safe by design** - only allowlisted applications and websites can be opened, all network requests are validated and time-limited, and nothing destructive is ever executed.

## 2. Main Features

| Feature | Details |
| --- | --- |
| Speech recognition | Google Web Speech API via `SpeechRecognition` + `PyAudio` (online, no key). Optional offline **Whisper** engine (separate install). |
| Intent recognition | Text normalisation, keyword + pattern matching, entity extraction (city, topic, app, website, search query) for 10 intents. |
| Weather | Live current conditions from **Open-Meteo** (no API key): temperature, feels-like, humidity, wind, condition - with source shown in the UI. |
| Wikipedia | Topic search via the **MediaWiki API** + REST summary; disambiguation and missing pages handled; article link shown in the UI. |
| Web search | "Search the web for ..." opens DuckDuckGo / Google / Bing with properly encoded queries in the default browser. |
| System automation | Allowlisted launchers: Notepad, Calculator, File Explorer, Paint, Command Prompt (asks for on-screen confirmation first), default browser. |
| Text-to-speech | Offline `pyttsx3` with speech-rate, volume and voice selection; utterances are queued so speech never overlaps, and *Stop* interrupts the current utterance immediately. |
| Conversation history | Timestamped transcript with recognised text, detected intent, response, and clickable source links. Cleared on exit; never stored to disk. |
| Desktop GUI | Dark professional Tkinter/ttk interface with status indicator (Ready / Listening / Processing / Speaking), mic pulse animation, voice settings panel and a built-in command reference. |

## 3. Technologies Used

- **Python 3.10+**
- [SpeechRecognition](https://pypi.org/project/SpeechRecognition/) - speech-to-text (Google Web Speech API)
- [PyAudio](https://pypi.org/project/PyAudio/) - microphone capture
- [pyttsx3](https://pypi.org/project/pyttsx3/) - offline text-to-speech (SAPI5 on Windows)
- **Tkinter / ttk** - desktop interface
- [Requests](https://pypi.org/project/requests/) - Open-Meteo + Wikipedia APIs
- **Open-Meteo** - free weather API (non-commercial, no key)
- **MediaWiki API** - Wikipedia search and summaries
- **datetime** - time/date intents; **webbrowser** - safe URL opening
- [pytest](https://pypi.org/project/pytest/) - automated tests
- [python-dotenv](https://pypi.org/project/python-dotenv/) - optional `.env` configuration

## 4. Project Architecture

```text
VoxMate-AI/
├── app.py                     # entry point (GUI bootstrap, --demo / --no-speak)
├── config.py                  # centralised settings + allowlists (.env override)
├── requirements.txt
├── README.md
├── .env.example               # documented optional environment overrides
├── .gitignore
│
├── src/
│   ├── assistant/
│   │   ├── voice_assistant.py     # orchestration, worker threads, event bus
│   │   ├── intent_parser.py       # normalisation, classification, entities
│   │   ├── command_handler.py     # intent -> service dispatch, error mapping
│   │   └── response_builder.py    # display + spoken response texts
│   ├── speech/
│   │   ├── speech_recognizer.py   # mic capture, Google/Whisper engines
│   │   └── text_to_speech.py      # queued pyttsx3 worker, interruptible stop
│   ├── services/
│   │   ├── weather_service.py     # Open-Meteo geocoding + forecast
│   │   ├── wikipedia_service.py   # opensearch + REST summary
│   │   └── web_search_service.py  # encoded search URLs, safe opening
│   ├── automation/
│   │   └── system_tasks.py        # allowlisted app/website launching
│   ├── ui/
│   │   ├── main_window.py         # Tkinter window, event queue + root.after
│   │   └── theme.py               # dark theme tokens and fonts
│   └── utils/
│       ├── time_utils.py          # time/date/greeting formatting
│       └── helpers.py             # logging, text + URL validation helpers
│
├── static/icons/                  # generated app icon (PNG + ICO)
├── demo/demo_commands.txt         # scripted demo for presentations/tests
├── tests/                         # 183 pytest cases (all I/O mocked)
├── docs/
│   ├── screenshots/               # captured from the running application
│   └── testing_report.md          # automated results + manual checklist
└── logs/                          # runtime log (git-ignored)
```

**Threading model.** Microphone capture, typed commands and network calls run on worker threads; speech output runs on a dedicated pyttsx3 worker. No worker ever touches Tkinter - everything reaches the GUI as dict events through a thread-safe `queue.Queue` drained with `root.after()`, so the interface stays responsive. Confirmation dialogs for risky actions (Command Prompt) are requested from a worker thread and answered on the main thread through the same queue.

**Error handling.** Every foreseeable failure - missing microphone, missing PyAudio, unclear speech, silence, recognition network errors, article not found, disambiguation, invalid location, API timeouts, browser failures, TTS unavailability - is converted into a calm, helpful message. Ordinary mistakes never crash the app.

## 5. Installation Instructions

Prerequisites: **Windows 10/11**, **Python 3.10+** (check with `python --version`), internet connection for speech recognition, weather and Wikipedia.

Open **PowerShell** in the folder containing this project (e.g. `cd C:\Users\you\Downloads\VoxMate-AI`) and run:

```powershell
# 1. create and activate a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. upgrade pip and install dependencies
python -m pip install --upgrade pip
pip install -r requirements.txt

# 3. launch VoxMate AI
python app.py
```

If `Activate.ps1` is blocked, run first:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

Optional one-click helper: `powershell -ExecutionPolicy Bypass -File setup_and_run.ps1` (creates the venv, installs requirements and starts the app).

## 6. Windows Setup Notes

- **Python from python.org** is recommended; tick "Add python.exe to PATH" during installation.
- **PyAudio** ships official Windows wheels for Python 3.8-3.13, so `pip install -r requirements.txt` normally just works. If it fails (older Python builds), install a prebuilt wheel:
  ```powershell
  pip install pipwin
  pipwin install pyaudio
  ```
- **Microphone permission**: Settings -> Privacy & security -> Microphone -> allow desktop apps.
- The **Microsoft David/Zira** SAPI5 voices are used automatically for speech output.
- Antivirus occasionally flags first launches of scripts from venvs; allow `python.exe` once.

## 7. Microphone Configuration

1. Connect a headset or webcam microphone (USB or 3.5 mm).
2. Settings -> System -> Sound -> Input: choose your device and test it.
3. Launch VoxMate - the status bar at the bottom reports `Microphone: ready - N device(s) detected`.
4. Click the mic (or press *Start Listening*). VoxMate calibrates ambient noise for ~1 second, then listens; speak after the status turns amber.
5. In noisy rooms, speak clearly within ~1 metre, or raise `VOXMATE_ENERGY_THRESHOLD` in a `.env` file.

No microphone? Type commands in the input box - the pipeline is identical.

## 8. Running the Application

```powershell
.\.venv\Scripts\Activate.ps1
python app.py
```

Other launch options:

```powershell
python app.py --no-speak                       # text-only responses
python app.py --demo demo\demo_commands.txt    # scripted demo (no mic needed)
python app.py --log-level DEBUG                # verbose console logging
```

- **Start Listening** begins one push-to-talk capture (auto-stops after you finish speaking).
- **Stop** cancels listening and interrupts the current spoken reply immediately (the speech engine is purged and queued utterances are dropped); **Clear Conversation** empties the history.
- **Continuous listening** (settings toggle): after each reply VoxMate waits for its own speech to finish (plus a short settling gap) before capturing again, so it never hears itself. Toggle it off or press Stop to end the loop.
- Sliders adjust speech rate (80-240 wpm) and volume (0-100 %); the Voice dropdown lists installed system voices.
- The Recognition engine dropdown switches between Google (online) and Whisper (offline, if installed).
- Saying **"goodbye"** ends the session and closes the app after the farewell is spoken.

## 9. Supported Voice Commands

| Say... | Result |
| --- | --- |
| "What time is it?" | Current time (12-hour clock) |
| "Tell me today's date" | Current date |
| "What's the weather in Islamabad?" | Live weather + source (default city when no location given) |
| "Who is Alan Turing?" / "Tell me about machine learning" | Wikipedia summary + article link |
| "Search the web for machine learning tutorials" | Browser search results |
| "Open YouTube" / "Open GitHub" / "Open Gmail" | Website in default browser |
| "Open Notepad" / "Open Calculator" / "Open File Explorer" / "Open Paint" | Allowlisted app launch |
| "Open Command Prompt" | Asks for explicit Yes/No confirmation on screen first, then launches (safety demo) |
| "Open Browser" | Default browser |
| "What can you do?" | Full command list (also always visible in the right panel) |
| "Goodbye" | Speaks farewell and exits |
| "Stop" / "Stop listening" | Cancels an active capture |

Unknown commands get a polite "I'm not sure what you'd like me to do..." with suggestions - never a crash.

## 10. Troubleshooting

| Problem | Fix |
| --- | --- |
| `pip install PyAudio` fails | Use Python 3.10-3.12 from python.org, or `pip install pipwin; pipwin install pyaudio`. |
| "Microphone: not detected" | Check USB/port, pick the device in Windows Sound settings, allow mic access in Privacy settings. |
| Speech not recognised / "I couldn't understand" | Reduce background noise, speak 20-50 cm from the mic, or plug in a headset. |
| "Speech recognition needs the internet..." | Google speech recognition is an online service - check connectivity. For offline use install Whisper (below). |
| Weather / Wikipedia errors | The services need internet; corporate proxies may block them. Rate-limited networks return friendly in-app errors. |
| No voice output | Verify audio output; Windows SAPI5 voices are used automatically. If `pyttsx3` cannot initialise, VoxMate continues with text only. |
| Whisper option disabled | `pip install -U openai-whisper` and install [ffmpeg](https://ffmpeg.org) on PATH; first run downloads the model. |
| GUI does not open | Confirm a desktop session (not SSH), and that Tkinter is available: `python -c "import tkinter"`. |
| Browser does not open | Set a default browser in Windows Settings -> Default apps. |
| App slow on first Whisper use | Normal - the model loads once into memory (RAM ~1 GB for `base`). |

## 11. Testing Instructions

Automated (no microphone, no internet, no real apps needed):

```powershell
.\.venv\Scripts\Activate.ps1
pytest -v                    # full suite
pytest tests\test_intent_parser.py -v   # one suite
```

All **183 tests** pass (see `docs/testing_report.md` for the actual recorded run, environment notes and per-suite breakdown). GUI smoke tests run only when a display is present and auto-skip otherwise.

Manual microphone/speaker verification: follow the 20-point checklist in `docs/testing_report.md` (voice tests for every intent, noise handling, network-off tests, settings).

## 12. Screenshots

Captured from the running application (see `docs/screenshots/`):

| File | Content |
| --- | --- |
| `01_main_window_idle.png` | Full interface, Ready state |
| `02_listening_state.png` | Listening status, pulsing mic, Stop enabled |
| `03_greeting_and_time.png` | Greeting + time intents with history and tags |
| `04_weather_error_handling.png` | Weather service outage handled gracefully (captured while the test network was rate-limited; on a normal connection the same command shows live Open-Meteo data) |
| `05_wikipedia_error_handling.png` | Wikipedia unavailable - friendly message (same network limitation during capture) |
| `06_help_and_commands.png` | Help intent and built-in command reference |
| `07_invalid_location_handling.png` | Unknown city - polite correction with example |
| `08_settings_and_whisper_hint.png` | Voice settings in use; Whisper-not-installed guidance |
| `09_goodbye_exit.png` | Exit intent farewell |
| `10_confirmation_dialog.png` | "Open Command Prompt" triggers the real on-screen Yes/No confirmation dialog (v1.0.1 fix) |
| `11_confirmation_answered.png` | The dialog's answer flows back into the pipeline; the launch attempt result is reported politely (on Windows, cmd.exe opens) |

## 13. Future Improvements

- Wake-word ("Hey VoxMate") continuous listening with silence detection.
- Local Whisper.cpp/Sherpa for fully offline recognition without heavy PyTorch.
- More intents: reminders, timers, notes, music control, system volume.
- Conversation memory for follow-up questions ("...and tomorrow?").
- Urdu/English code-switching recognition for regional users.
- Packaging as a single `.exe` with PyInstaller for non-Python users.
- Optional encrypted local history with user consent.

## Security and Privacy

- Only **allowlisted** apps and websites can be opened; user text is never passed to a shell (`shell=True` is never used; launches use exact argv lists).
- All URLs are validated (scheme + host allowlist) before the browser opens; search-result content is never executed.
- No API keys are required or stored; `.env` is git-ignored and `.env.example` documents every optional override.
- Microphone audio is streamed to the recognition service per command and never written to disk; conversation history lives in memory only and is wiped on exit.
- All network requests use timeouts and a descriptive User-Agent.

---

*VoxMate AI v1.0.1 - built for the Pynexia Technology internship programme.*
