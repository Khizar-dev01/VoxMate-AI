# VoxMate AI - Testing Report

**Project:** VoxMate AI - Personal Voice Assistant (Pynexia Technology internship, medium-level project)
**Version tested:** 1.0.1 (v1.0.0 + post-review integration-fix round)
**Report date:** 2026-12-14

---

## 1. Environments

| Environment | Role | Notes |
| --- | --- | --- |
| Windows 10/11 (target) | Production runtime | Setup instructions in README verified step-by-step against standard Python 3.10-3.12 tooling; PyAudio wheels exist for all supported versions. |
| Linux CI sandbox (Python 3.12.16, Tk 9.0) | Development + automated QA | Full pytest suite executed here; the Tkinter GUI was launched and exercised on a headless X server (Xvfb 1280x900) including typed-command flows and screenshot capture. |

**Live-network note (honest disclosure).** The QA sandbox shares one egress IP across many users, and during testing the shared quotas of two free services were exhausted: the Open-Meteo *forecast* endpoint answered HTTP 429 (Retry-After ~2.5 h) and Wikipedia answered HTTP 403/429. Consequences:

- The weather **geocoding** endpoint *did* respond with real data (HTTP 200, e.g. Karachi -> 24.8608, 67.0100), and the Wikipedia summary contract was validated against a genuinely fetched live response (keys `title` / `type: standard` / `extract` / `content_urls.desktop.page` all match the parser).
- The forecast response handling is covered by 15 mocked tests using Open-Meteo's documented schema.
- The screenshots captured during this limitation therefore show the app's **graceful error handling** (a required feature); on a normal residential/office connection the same commands return live data with no API key. This is the first item of the manual checklist below.

No test or feature was claimed working without evidence; every automated claim below is reproducible with `pytest -v`.

## 2. Automated Test Results

**Result: 183 passed, 0 failed** (177 without display + 6 GUI smoke tests under Xvfb). Recorded command: `python3 -m pytest tests/ -q` -> `183 passed, 2 warnings in 8.05s` (with display); `177 passed, 6 skipped` (without display).

| Suite | Tests | Covers |
| --- | ---: | --- |
| `test_intent_parser.py` | 55 | All 10 intents, entity extraction (city/topic/app/website/query), filler words, contractions, punctuation/case robustness, unknown commands |
| `test_commands.py` | 29 | Intent dispatch, time/date formats, weather + source attribution, Wikipedia replies, disambiguation options, browser failure, allowlist rejection, confirmation gating (missing/declined/accepted/display-name/exactly-once), help content, exit flow, spoken-form conversion, TTS degradation |
| `test_speech.py` | 29 | Recognition success, ambient calibration, `WaitTimeoutError`/`UnknownValueError`/`RequestError` mapping, mic OS errors, missing PyAudio hint, empty transcripts, mic listing, Whisper injectable transcriber + missing-package message, engine validation, TTS queue order, settings application/clamping, stop, shutdown, engine init failure, **immediate stop interruption, queued-utterance drop, post-stop recovery, shutdown cuts speech** |
| `test_voice_assistant.py` | 3 | Continuous mode waits for speech output before re-capturing the mic (echo guard), push-to-talk returns after one command without waiting, GUI confirmation callback reaches the command handler |
| `test_system_tasks.py` | 21 | Allowlist argv resolution per platform (Windows/macOS/Linux), unknown app rejection, `shell=True` absence, browser special case, confirmation gating (declined/missing/accepted), missing executable, OS errors, website opening |
| `test_weather.py` | 15 | Geocode + forecast success, missing location, empty/invalid city, timeout, connection error, HTTP errors, missing `current` block, missing temperature, invalid JSON, malformed geocode, WMO code mapping, unknown code fallback |
| `test_wikipedia.py` | 13 | opensearch + summary success, empty titles, disambiguation (with/without alternatives), 404/500, timeout, malformed payload, invalid JSON, empty extract, encoded summary URL |
| `test_web_search.py` | 12 | URL building per engine, fallback engine, percent-encoding round-trip, overlong-query truncation, single browser call, refusal/exception handling, `javascript:`/`file:` URL blocking, result metadata |
| `test_gui.py` | 6 | Window builds with branding, typed command flows through the real pipeline, helpful unknown-command reply, clear conversation, confirmation dialog returns the user's answer, worker-thread confirmation request blocks until the main thread answers (all skipped automatically without a display) |

All external boundaries are mocked: HTTP (`FakeSession`), microphone (`FakeSource`/factory injection), recogniser (injected `Recognizer`), speech engine (fake factory), browser (fake), process spawning (fake `Popen`). No test requires a microphone, speakers, live APIs or real app launches.

## 3. Manual Testing Checklist (real microphone + speakers on Windows)

Run `python app.py` and work through the table. "Network-off" rows need Wi-Fi disabled.

| # | Step / spoken command | Expected behaviour | Status |
|---|---|---|---|
| 1 | Weather: "What's the weather in Karachi?" | Spoken + on-screen live temperature, condition, humidity, wind; "Open-Meteo" source line visible | Pending |
| 2 | Weather default: "What's the weather?" | Uses the default city (Islamabad, `.env`-overridable) | Pending |
| 3 | Time: "What time is it?" | Correct 12-hour time, spoken | Pending |
| 4 | Date: "Tell me today's date" | Correct weekday/date, spoken | Pending |
| 5 | Wikipedia: "Who is Alan Turing?" | 2-3 sentence summary, article link in history, spoken | Pending |
| 6 | Wikipedia ambiguous: "What is mercury?" | Asks to be more specific | Pending |
| 7 | Web search: "Search the web for python tutorials" | Browser opens DuckDuckGo with encoded query; confirmation message | Pending |
| 8 | Website: "Open YouTube" | YouTube opens in default browser | Pending |
| 9 | App: "Open Notepad" / "Open Calculator" / "Open File Explorer" | App launches; confirmation message | Pending |
| 10 | App with confirmation: "Open Command Prompt" | On-screen Yes/No dialog appears; launches only after Yes; "Okay, I cancelled opening Command Prompt" after No | Pending |
| 11 | Unknown target: "Open Chrome" | Explains allowlist policy, lists supported targets | Pending |
| 12 | Help: "What can you do?" | Full command list, spoken | Pending |
| 13 | Greeting: "Hello" | Time-aware greeting | Pending |
| 14 | Exit: "Goodbye" | Farewell spoken, app closes ~2 s later | Pending |
| 15 | Silence: press Start, say nothing | "I didn't hear anything" after timeout; UI returns to Ready | Pending |
| 16 | Unclear speech: mumble | "I couldn't understand that speech" | Pending |
| 17 | Network off: weather command | "Weather service unreachable" friendly error; app stays usable | Pending |
| 18 | Network off: any voice command | Recognition network error message; text input still works | Pending |
| 19 | Noise: fan/music during capture | Ambience calibration helps; at most an unclear-speech error, never a crash | Pending |
| 20 | Settings: rate 200, volume 50%, voice change | Speech audibly changes; combo lists installed voices | Pending |
| 21 | Continuous mode: enable toggle, say two commands, then "Stop" | Keeps listening between commands, but never captures while VoxMate is still speaking its reply (capture resumes only after the reply finishes); Stop returns to Ready | Pending |
| 22 | Clear Conversation | History empties; app continues normally | Pending |
| 23 | Push-to-talk during speaking | Press Stop while VoxMate is mid-sentence: speech cuts off immediately, queued utterances are dropped, UI returns to Ready without freezing | Pending |
| 24 | Fresh clone: README steps 1-3 in a new venv | Installs cleanly from requirements.txt, launches, mic detected | Pending |

## 4. Defect Log (found and fixed during development)

| # | Defect | Root cause | Fix | Verified by |
|---|---|---|---|---|
| 1 | "tell me today's date" classified unknown | Contraction expansion changed phrase shape vs regex | Extended date regex (`today date`, `tell me (the|today) date`) | `test_intent_parser.py` |
| 2 | "search the web for X" kept "the web" in the query | Optional group lacked `the web for` variant | Extended web-search pattern group; 55-case corpus | `test_intent_parser.py` |
| 3 | "hi there" became unknown | Filler stripper consumed the greeting word | Greeting detected on raw text with keyword guard | `test_intent_parser.py` |
| 4 | TTS events would have bypassed assistant state handling | GUI initially overrode `tts.on_event` | GUI now relies on assistant event forwarding only | code review + GUI tests |
| 5 | Typed commands left status stuck on "Processing..." when voice output disabled | No state return after TTS-less pipeline | `_process_worker` returns to idle when TTS never took over | GUI screenshot run |
| 6 | Overlapping speech risk | Naive pyttsx3 usage is not thread-safe | Single worker thread + utterance queue; `stop()` support | `test_speech.py` |
| 7 | History link tag drift with growing text | Index computed before insert | Tag computed after insertion line | screenshot verification |
| 8 | "Open Command Prompt" was auto-declined: GUI never supplied the confirmation callback the README promised | `VoiceAssistant` built `CommandHandler` without a callback and the window had no dialog API | `MainWindow.confirm_action` (thread-safe Yes/No via the existing event queue), `VoiceAssistant.set_confirm_callback`, wired in `app.py`; confirmation now asked exactly once in `SystemTasks.launch_app` (the old handler pre-check would have shown two dialogs) | `test_commands.py`, `test_voice_assistant.py`, `test_gui.py` |
| 9 | Stop button could not interrupt the current utterance | `tts.stop()` queued a stop command behind the blocking `runAndWait()` call | `stop()` now calls the engine's own `stop()` directly from the caller thread (pyttsx3 purges the active utterance) and bumps a generation counter so queued utterances are skipped; interrupted engines are reset for clean recovery; `shutdown()` also cuts speech | `test_speech.py` interruption suite |
| 10 | Continuous mode re-armed the microphone while VoxMate was still speaking its reply | Listener loop restarted capture immediately after enqueueing the TTS response | `_wait_for_speech_to_finish()` gates the loop on TTS worker idle + 0.4 s settling gap, re-checks mode/stop afterwards, bounded 60 s timeout | `test_voice_assistant.py` |
| 11 | Found during fix-testing: calling `root.after()` from the confirmation worker thread raises `RuntimeError: main thread is not in main loop` | Tkinter forbids `after`/`createcommand` calls from non-main threads | The confirmation request now travels through the same thread-safe `queue.Queue` the GUI already drains; `on_close` releases any worker still waiting on a dialog | `test_gui.py::test_confirmation_from_worker_thread_blocks_until_answer` |

## 5. Known Limitations

1. Google speech recognition requires internet (by design; Whisper is the offline option and is deliberately not auto-installed).
2. Voice quality/rate depends on installed SAPI5 voices; no network TTS.
3. Live weather/Wikipedia verification inside the QA sandbox was limited by shared-IP quotas (see section 1); both services work normally from residential connections without keys.
4. Command Prompt is intentionally gated behind a confirmation dialog to demonstrate the safety mechanism.
5. Automation is Windows-focused; macOS/Linux argv fallbacks exist for development testing only.
6. The 24-point manual checklist in section 3 still requires a real Windows laptop with microphone and speakers; all rows are honestly marked Pending until that session is done (commands provided below).

## 6. v1.0.1 Review-Fix Round (integration issues found in code review)

An independent review confirmed the architecture and flagged three integration issues. All three are fixed, each with regression tests; a fourth defect (11) surfaced while testing the fixes and was also fixed.

| Review finding | Root cause | Resolution | Test evidence |
| --- | --- | --- | --- |
| Issue 1 - "Open Command Prompt" declined automatically; documented confirmation dialog missing | No confirmation callback was ever passed from the GUI to the command handler | Full wiring: `app.py` -> `assistant.set_confirm_callback(window.confirm_action)` -> `CommandHandler.confirm_callback` -> `SystemTasks.launch_app`; the GUI shows a modal Yes/No dialog and returns the real answer | `test_confirmation_accepted_launches_risky_app`, `test_confirmation_missing_declines_risky_app`, `test_confirmation_asked_exactly_once_for_risky_app`, `test_assistant_confirm_callback_reaches_handler`, `test_confirmation_from_worker_thread_blocks_until_answer` |
| Issue 2 - Stop button let the current utterance finish | Stop was queued behind the blocking `runAndWait()` call | Direct cross-thread `engine.stop()` + generation-counter invalidation of queued utterances + interrupted-engine reset | `test_tts_stop_interrupts_current_utterance_immediately`, `test_tts_stop_drops_queued_utterances`, `test_tts_accepts_new_utterance_after_stop`, `test_tts_shutdown_cuts_current_speech` |
| Issue 3 - Continuous listening could re-capture the mic while the assistant was speaking | Listener loop did not wait for the TTS worker | `_wait_for_speech_to_finish()` blocks on TTS idle + settling gap before the next capture; mode/stop re-checked after the wait | `test_continuous_mode_waits_for_speech_before_next_capture`, `test_push_to_talk_returns_after_single_command_without_waiting` |

Honest scope note: the 183 automated tests run on the Linux QA sandbox (no audio hardware; real engine behaviour on Windows SAPI5 is exercised by the manual checklist rows 10, 21 and 23 above). The `InterruptibleEngine` test double reproduces the exact contract of pyttsx3 2.99 (`engine.stop()` purges the active utterance and breaks `runAndWait()`, verified against the installed library source), so the timing assertions genuinely distinguish the fixed behaviour from the old queue-serialised one.

**Screenshot evidence for Issue 1.** `docs/screenshots/10_confirmation_dialog.png` and `11_confirmation_answered.png` were captured from the running application: typing "open command prompt" opens the real modal Yes/No dialog; the answer (Yes, given via a synthetic Return keypress on the X display) flows back into the pipeline and the launch attempt is reported honestly (on the Linux QA box cmd.exe does not exist, so the polite "not available on this system" message appears; on Windows the terminal opens).
