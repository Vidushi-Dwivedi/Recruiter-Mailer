#!/usr/bin/env python3
"""Launcher so you can run `python rmail.py <command>` from the project root."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from recruiter_mailer.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
