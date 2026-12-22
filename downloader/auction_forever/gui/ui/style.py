"""Token-based styling shared by the components of gui/ui/.

Every colour comes from gui/theme.py (``colors()``); sizes come from its
SPACING / RADIUS / TYPE_SCALE tokens. Components never write a colour of their
own: they format a Qt style sheet template with ``qss()`` and restyle
themselves when the theme changes (``Themed``).
"""

from __future__ import annotations

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QWidget

from .. import theme

# Tone -> (foreground token, background token, border token, glyph).
# Glyphs are the unified status marks of doc 10 §7: no colour is ever alone.
TONES = {
    "ok": ("positive", "positive_bg", "positive", "\u2713"),         # ✓
    "info": ("info", "info_bg", "info", "i"),
    "pending": ("info", "info_bg", "info", "\u2026"),               # …
    "warning": ("warning", "warning_bg", "warning", "!"),
    "error": ("negative", "negative_bg", "negative", "\u2715"),     # ✕
    "unknown": ("text_muted", "bg_surface_alt", "border_strong", "?"),
    "off": ("text_muted", "bg_surface_alt", "border_strong", "\u2013"),  # –
    # grey-blue: written, but the game's load is NOT confirmed (D-06)
    "unconfirmed": ("text_muted", "info_bg", "info", "?"),
}


def tokens() -> dict:
    """Every token usable in a template: colours, fonts, radii, spacing, type scale."""
    out = {k: v for k, v in theme.colors().items() if isinstance(v, str)}
    out.update(theme.FONT_PT)
    out.update({f"r_{k}": v for k, v in theme.RADIUS.items()})
    out.update({k: v for k, v in theme.SPACING.items()})
    out.update({f"ts_{k}": v for k, v in theme.TYPE_SCALE.items()})
    return out


def qss(template: str, **extra) -> str:
    """Format a style sheet template with the tokens of the theme in use."""
    return template.format(**{**tokens(), **extra})


def tone(name: str) -> tuple[str, str, str, str]:
    """(foreground, background, border, glyph) of a tone, colours resolved."""
    fg, bg, border, glyph = TONES[name]
    c = theme.colors()
    return c[fg], c[bg], c[border], glyph


class Themed:
    """Mixin for QWidget subclasses: ``restyle()`` runs now and whenever the
    application palette changes (theme.apply_theme sets a new palette)."""

    _last_qss: str | None = None

    def style_sheet(self) -> str:   # pragma: no cover - overridden
        return ""

    def restyle(self) -> None:
        css = self.style_sheet()
        if css != self._last_qss:
            self._last_qss = css
            QWidget.setStyleSheet(self, css)  # type: ignore[arg-type]

    def changeEvent(self, event) -> None:  # noqa: N802 - Qt name
        if event.type() == QEvent.PaletteChange:
            self.restyle()
        super().changeEvent(event)  # type: ignore[misc]
