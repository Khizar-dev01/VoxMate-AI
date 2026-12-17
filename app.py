#!/usr/bin/env python3
"""VoxMate AI - Personal Voice Assistant (application entry point).

Usage:
    python app.py                 normal launch
    python app.py --no-speak      run with voice output disabled
    python app.py --demo FILE     replay a scripted command list (demo/testing)
"""

from __future__ import annotations

import argparse
import logging
import sys
import tkinter as tk
from pathlib import Path

from config import Config
from src.assistant.voice_assistant import VoiceAssistant
from src.ui.main_window import MainWindow
from src.utils.helpers import setup_logging


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="VoxMate AI", description="Personal voice assistant (Pynexia project)"
    )
    parser.add_argument(
        "--demo",
        metavar="FILE",
        type=Path,
        default=None,
        help="replay scripted commands from a text file (say:/wait: lines)",
    )
    parser.add_argument(
        "--no-speak",
        action="store_true",
        help="disable spoken responses (text only)",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="console logging verbosity (file log is always DEBUG)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    setup_logging(Config.LOG_FILE, getattr(logging, args.log_level))
    logger = logging.getLogger("voxmate.app")
    logger.info("Starting %s v%s", Config.APP_NAME, Config.APP_VERSION)

    try:
        root = tk.Tk()
    except Exception as exc:  # missing display / tkinter build
        print(
            f"ERROR: Could not open the desktop interface ({exc}).\n"
            "Make sure Python's Tkinter support is installed and you are "
            "running inside a graphical session.",
            file=sys.stderr,
        )
        return 1

    assistant = VoiceAssistant(speak_enabled=not args.no_speak)
    window = MainWindow(root, assistant, demo_script=args.demo)
    # Risky actions (Command Prompt) must ask the user: route the handler's
    # confirmation callback to the window's thread-safe Yes/No dialog.
    assistant.set_confirm_callback(window.confirm_action)

    exit_code = 0
    try:
        root.mainloop()
    except KeyboardInterrupt:
        logger.info("Interrupted by user (Ctrl+C).")
    except Exception:
        logger.exception("Fatal error in the interface")
        exit_code = 1
    finally:
        assistant.shutdown()
        logger.info("%s stopped.", Config.APP_NAME)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
