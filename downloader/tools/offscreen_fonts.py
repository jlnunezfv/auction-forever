"""Real fonts for Qt's offscreen platform on Windows (tests and tools/ui_matrix.py).

On Windows the offscreen platform plugin (qoffscreen.dll) uses Qt's FreeType
font database, which reads fonts only from QT_QPA_FONTDIR (by default
<Qt libraries>/fonts, a folder PySide6 does not ship). With no font at all
Qt draws every character as a box one em wide, so a 9 pt text measures about
1.5-2x its real width: the width rules of the new window (tests/test_sizes.py,
ui_matrix --shell new) then measure boxes, not text. Linux offscreen uses
fontconfig and is not affected; the real `windows` platform uses Segoe UI 9 pt
(the system's message font) and is not affected either.

``apply()`` points the font database at the system's fonts and makes the
offscreen default family ("Sans Serif") resolve to Segoe UI, the family the
windows platform uses, so offscreen measures what a Windows user sees. The
logical DPI is unchanged (the offscreen screen reports 96, as Windows at
100 %). It does nothing on other systems or other platforms.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

WINDOWS_FAMILY = "Segoe UI"     # QWindowsTheme's system font (NONCLIENTMETRICS message font)
OFFSCREEN_FAMILY = "Sans Serif"  # QOffscreenIntegration's default font family


def needed() -> bool:
    """Windows with the offscreen platform (also when it is about to be chosen)."""
    return sys.platform == "win32" and \
        os.environ.get("QT_QPA_PLATFORM", "offscreen").split(":")[0] == "offscreen"


def apply() -> str | None:
    """Call before the QApplication exists. Returns the font folder used, or None."""
    if not needed():
        return None
    fonts = Path(os.environ.get("WINDIR") or r"C:\Windows") / "Fonts"
    if not os.environ.get("QT_QPA_FONTDIR") and fonts.is_dir():
        os.environ["QT_QPA_FONTDIR"] = str(fonts)   # inherited by child processes too
    try:
        from PySide6.QtGui import QFont
    except ImportError:      # no Qt here: nothing to measure
        return os.environ.get("QT_QPA_FONTDIR")
    if WINDOWS_FAMILY not in QFont.substitutes(OFFSCREEN_FAMILY):
        QFont.insertSubstitution(OFFSCREEN_FAMILY, WINDOWS_FAMILY)
    return os.environ.get("QT_QPA_FONTDIR")


def real_text(font=None) -> bool:
    """True when text is drawn with a real font: Qt's last-resort box engine
    gives every character the same advance (one em)."""
    from PySide6.QtGui import QFontMetrics
    from PySide6.QtWidgets import QApplication
    metrics = QFontMetrics(font if font is not None else QApplication.font())
    return metrics.horizontalAdvance("i" * 10) < metrics.horizontalAdvance("W" * 10)
