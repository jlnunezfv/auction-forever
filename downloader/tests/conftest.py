"""Shared test set-up: real fonts for the offscreen platform on Windows.

Qt's offscreen plugin on Windows has no fonts unless told where they are, and
then measures every character as a box one em wide (tools/offscreen_fonts.py);
the width rules of the new window (tests/test_sizes.py, ui_matrix --shell new)
must measure real text, as the windows platform draws it. Nothing changes on
Linux or macOS."""

from __future__ import annotations

import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1] / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import offscreen_fonts  # noqa: E402

offscreen_fonts.apply()   # before any QApplication: test modules create it at import
