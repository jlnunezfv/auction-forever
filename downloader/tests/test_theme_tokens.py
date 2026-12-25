"""Design tokens and the generated stylesheet (UX N-02, plan 25 §3.1, UX-030).

The classic interface must look the same after N-02 except for the light
contrast fixes. The reference is a frozen copy of theme.py before N-02
(tests/data/theme_before_n02.json, taken from main beec461).
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from auction_forever.gui import theme  # noqa: E402

BEFORE = json.loads((Path(__file__).parent / "data" / "theme_before_n02.json").read_text("utf-8"))
OLD_STYLE = BEFORE["style_template"]
OLD_LIGHT = {k: tuple(v) if isinstance(v, list) else v for k, v in BEFORE["light"].items()}
OLD_DARK = {k: tuple(v) if isinstance(v, list) else v for k, v in BEFORE["dark"].items()}
GUI = Path(theme.__file__).parent


# -- the classic look is kept --------------------------------------------------------
def test_dark_stylesheet_is_byte_identical_to_before():
    assert theme.stylesheet(theme.DARK) == OLD_STYLE.format(**OLD_DARK)


def test_dark_colours_are_unchanged():
    for key, value in OLD_DARK.items():
        assert theme.DARK[key] == value, key


# Every line of the light stylesheet that changes, with the only colour change on it.
LIGHT_STYLE_CHANGES = [
    ("#Sidebar QListWidget::item:selected {", "#c8922a", "#e0a93b"),
    ("#SyncTime {", "#c8922a", "#e0a93b"),
    ("QTabBar#SubNav::tab {", "#6b7280", "#5f6673"),
    ("#Muted, QLabel[muted=", "#6b7280", "#5f6673"),
    ("#MoreButton {", "#c8922a", "#8a5a00"),
    ("#CardTitle {", "#6b7280", "#5f6673"),
    ("#CardSub {", "#6b7280", "#5f6673"),
    ("#Big {", "#c8922a", "#8a5a00"),
    ("#Notice {", "#b45309", "#a14a00"),
    ("#Plain {", "#6b7280", "#5f6673"),
    ("#GroupHead {", "#c8922a", "#8a5a00"),
    ("QToolButton#InfoButton {", "#c8922a", "#8a5a00"),
    ("QToolButton#InfoButton:hover {", "#ffffff", "#1d2129"),
    ("QPushButton {", "#d9dce1", "#8c929c"),
    ("QPushButton#Primary {", "#ffffff", "#1d2129"),
    ("QPushButton#Primary:disabled {", "#6b7280", "#5f6673"),
    ("QPushButton:checked {", "#c8922a", "#e0a93b"),
    ("QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {", "#d9dce1", "#8c929c"),
    ("QLineEdit:focus, QComboBox:focus, QSpinBox:focus {", "#c8922a", "#8a5a00"),
    ("    selection-background-color:", "#ffffff", "#1d2129"),
    ("QTabBar::tab:selected {", "#c8922a", "#8a5a00"),
    ("QStatusBar QLabel {", "#6b7280", "#5f6673"),
]

HEX = re.compile(r"#[0-9a-fA-F]{6}\b")


def test_light_stylesheet_differs_only_in_the_listed_contrast_colours():
    old = OLD_STYLE.format(**OLD_LIGHT).splitlines()
    new = theme.stylesheet(theme.LIGHT).splitlines()
    assert len(old) == len(new)
    changes = []
    for a, b in zip(old, new):
        if a == b:
            continue
        # outside the colours the two lines are identical
        assert HEX.sub("#", a) == HEX.sub("#", b), (a, b)
        pairs = {(x, y) for x, y in zip(HEX.findall(a), HEX.findall(b)) if x != y}
        assert len(pairs) == 1, (a, b)
        (x, y), = pairs
        prefix = next(p for p, _o, _n in LIGHT_STYLE_CHANGES if a.startswith(p))
        changes.append((prefix, x, y))
    assert changes == LIGHT_STYLE_CHANGES


LIGHT_DICT_CHANGES = {
    "muted": "#5f6673",
    "accent_text": "#1d2129",
    "orange": "#a14a00",
    "chart_lines": ("#8a5a00", "#2563eb", "#7c3aed"),
    "chart_bars": "#5c9a6b",
    "series": ("#257de0", "#c2410c", "#0f766e", "#9a6700", "#be185d", "#008a17", "#6a4ce2",
               "#ec4647"),
}


def test_light_colours_change_only_for_contrast():
    for key, value in OLD_LIGHT.items():
        assert theme.LIGHT[key] == LIGHT_DICT_CHANGES.get(key, value), key


def test_the_list_of_contrast_fixes_matches_the_tokens():
    for name, old, new, _why in theme.LIGHT_CONTRAST_FIXES:
        m = re.fullmatch(r"(\w+)(?:\[(\d)\])?", name)
        value = theme.LIGHT_TOKENS[m.group(1)]
        if m.group(2) is not None:
            value = value[int(m.group(2))]
        assert value == new, name
        assert old != new
    # every changed light colour is listed
    listed = {new for _n, _o, new, _w in theme.LIGHT_CONTRAST_FIXES}
    for _p, _old, new in LIGHT_STYLE_CHANGES:
        assert new in listed


def test_tokens_aliases_and_both_themes_have_the_same_names():
    assert set(theme.LIGHT_TOKENS) == set(theme.DARK_TOKENS)
    for t, tokens in ((theme.LIGHT, theme.LIGHT_TOKENS), (theme.DARK, theme.DARK_TOKENS)):
        for old, token in theme.ALIASES.items():
            assert t[old] == tokens[token]
        assert set(t) == set(tokens) | set(theme.ALIASES)
    assert set(OLD_LIGHT) <= set(theme.LIGHT)


def test_stylesheet_uses_points_for_fonts_and_only_token_colours():
    for t in (theme.LIGHT, theme.DARK):
        css = theme.stylesheet(t)
        assert not re.search(r"font-size:\s*[\d.]+px", css)
        flat = {v for v in t.values() if isinstance(v, str)}
        assert set(HEX.findall(css)) <= flat
    sizes = set(re.findall(r"font-size: \{(\w+)\}pt", theme.STYLE_TEMPLATE))
    assert sizes <= set(theme.FONT_PT)
    for role, size in theme.FONT_PT.items():
        assert role.startswith("fs_") and 8 <= size <= 18


def test_palette_matches_before_for_dark():
    from PySide6.QtGui import QPalette

    pal = theme.palette(theme.DARK)
    c = OLD_DARK
    expected = {
        QPalette.Window: c["window"], QPalette.WindowText: c["text"], QPalette.Base: c["base"],
        QPalette.AlternateBase: c["alt"], QPalette.Text: c["text"],
        QPalette.Button: c["button"], QPalette.ButtonText: c["text"],
        QPalette.ToolTipBase: c["card"], QPalette.ToolTipText: c["text"],
        QPalette.Highlight: c["accent"], QPalette.HighlightedText: c["accent_text"],
        QPalette.PlaceholderText: c["muted"], QPalette.Link: c["blue"],
        QPalette.Mid: c["border"], QPalette.Midlight: c["border"],
    }
    for role, value in expected.items():
        assert pal.color(QPalette.Active, role).name() == value, role
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        assert pal.color(QPalette.Disabled, role).name() == c["muted"]
    light = theme.palette(theme.LIGHT)
    assert light.color(QPalette.HighlightedText).name() == "#1d2129"
    assert light.color(QPalette.PlaceholderText).name() == "#5f6673"


def test_apply_theme_sets_style_palette_and_stylesheet():
    from PySide6.QtGui import QPalette

    class FakeApp:   # the real QApplication is shared by every test: leave it alone
        def __init__(self):
            self.calls = {}

        def setStyle(self, s):  # noqa: N802
            self.calls["style"] = s

        def setPalette(self, p):  # noqa: N802
            self.calls["palette"] = p

        def setStyleSheet(self, s):  # noqa: N802
            self.calls["sheet"] = s

    keep = dict(theme.colors())
    try:
        app = FakeApp()
        theme.apply_theme(app, "dark")
        assert app.calls["style"] == "Fusion"
        assert app.calls["sheet"] == OLD_STYLE.format(**OLD_DARK)
        assert app.calls["palette"].color(QPalette.Window).name() == OLD_DARK["window"]
        assert theme.colors() == theme.DARK
        theme.apply_theme(app, "light")
        assert app.calls["sheet"] == theme.stylesheet(theme.LIGHT)
        assert theme.colors() == theme.LIGHT
    finally:
        theme._current.clear()
        theme._current.update(keep)


# -- WCAG 2.1 contrast -----------------------------------------------------------------
def luminance(colour: str) -> float:
    r, g, b = (int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5))

    def lin(v):
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


TEXT, UI = 4.5, 3.0   # WCAG 1.4.3 (normal text) and 1.4.11 (UI parts, graphics, large text)
# (foreground, background, minimum): the pairs the stylesheet and the pages draw.
PAIRS = [
    ("text", "bg_window", TEXT), ("text", "bg_surface", TEXT), ("text", "bg_surface_alt", TEXT),
    ("text", "bg_card", TEXT), ("text", "bg_control", TEXT), ("text", "pick_bg", TEXT),
    ("text", "selection_bg", TEXT), ("selection_fg", "selection_bg", TEXT),
    ("text", "positive_bg", TEXT), ("text", "warning_bg", TEXT), ("text", "negative_bg", TEXT),
    ("text_muted", "bg_window", TEXT), ("text_muted", "bg_surface", TEXT),
    ("text_muted", "bg_surface_alt", TEXT), ("text_muted", "bg_card", TEXT),
    ("text_on_sidebar", "bg_sidebar", TEXT), ("text_on_sidebar", "bg_sidebar_sel", TEXT),
    ("accent", "bg_sidebar", TEXT),
    ("accent_on_sidebar_sel", "bg_sidebar_sel", TEXT),
    ("accent_fg", "accent", TEXT),
    ("text_accent", "bg_window", TEXT), ("text_accent", "bg_surface", TEXT),
    ("text_accent", "bg_card", TEXT),
    ("positive", "positive_bg", TEXT), ("warning", "warning_bg", TEXT),
    ("negative", "negative_bg", TEXT), ("info", "info_bg", TEXT),
    ("positive", "bg_surface", TEXT), ("warning", "bg_surface", TEXT),
    ("negative", "bg_surface", TEXT), ("negative", "bg_control", TEXT),
    ("info", "bg_surface", TEXT), ("positive", "bg_window", TEXT),
    ("warning", "bg_window", TEXT), ("negative", "bg_window", TEXT),
    # UI components and graphics
    ("control_border", "bg_surface", UI), ("focus", "bg_surface", UI),
    ("border_strong", "bg_surface", UI), ("chart_bars", "bg_surface", UI),
]
# Known failures kept on purpose, with the reason. Only the dark theme may have
# them: N-02 must leave dark byte-identical. Follow-up: a later design PR.
EXCEPTIONS = {
    ("dark", "control_border", "bg_surface"):
        "dark field outline 1.42:1 is the historical look; N-02 keeps dark unchanged",
}


def _ratio_cases():
    for name, tokens in (("light", theme.LIGHT_TOKENS), ("dark", theme.DARK_TOKENS)):
        for fg, bg, minimum in PAIRS:
            yield name, tokens, fg, tokens[fg], bg, tokens[bg], minimum
        for key in ("series", "chart_lines"):
            for i, colour in enumerate(tokens[key]):
                yield name, tokens, f"{key}[{i}]", colour, "bg_surface", tokens["bg_surface"], UI
        for i, band in enumerate(tokens["bands"]):
            yield name, tokens, "text", tokens["text"], f"bands[{i}]", band, TEXT


@pytest.mark.parametrize("case", list(_ratio_cases()),
                         ids=lambda c: f"{c[0]}:{c[2]}/{c[4]}")
def test_wcag_contrast(case):
    name, _tokens, fg, fg_value, bg, bg_value, minimum = case
    ratio = contrast(fg_value, bg_value)
    if (name, fg, bg) in EXCEPTIONS:
        assert ratio < minimum, "exception no longer needed: remove it"
        return
    assert ratio >= minimum, f"{name} {fg} on {bg}: {ratio:.2f}:1 < {minimum}:1"


def test_light_fixes_raise_contrast_above_the_minimum():
    # the old light values failed; the new ones pass (documents UX-030)
    assert contrast(OLD_LIGHT["accent_text"], OLD_LIGHT["accent"]) < TEXT
    assert contrast(OLD_LIGHT["muted"], OLD_LIGHT["window"]) < TEXT
    assert contrast(OLD_LIGHT["orange"], OLD_LIGHT["orange_bg"]) < TEXT
    assert contrast(OLD_LIGHT["accent"], OLD_LIGHT["base"]) < UI
    assert contrast(OLD_LIGHT["border"], OLD_LIGHT["base"]) < UI
    assert contrast(OLD_LIGHT["accent"], OLD_LIGHT["sidebar_sel"]) < TEXT
    assert contrast(OLD_LIGHT["chart_bars"], OLD_LIGHT["base"]) < UI
    assert sum(contrast(s, OLD_LIGHT["base"]) < UI for s in OLD_LIGHT["series"]) == 4


# -- no colours or px font sizes outside theme.py (plan §3.1) -----------------------
# Inline colours that existed before N-02 in classic pages (UX-043). Changing them
# would change the classic look, so they are listed here and may only go away.
# Any NEW hex colour or px font size in gui/ fails this test.
LEGACY_INLINE = {
    "page_myauctions.py": {"#2e9d4f", "#d9822b", "#d64545"},
    "page_home.py": {"#d9822b"},
    "settings_pricing.py": {"#2563eb"},
}
LEGACY_PX = {"item_analysis.py": 1}


def test_no_hex_colours_or_px_font_sizes_outside_theme():
    found_hex: dict = {}
    found_px: dict = {}
    for path in GUI.rglob("*.py"):
        if path.name == "theme.py" and path.parent == GUI:
            continue
        text = path.read_text("utf-8")
        rel = path.relative_to(GUI).as_posix()
        hexes = set(re.findall(r"#[0-9a-fA-F]{6}\b", text))
        if hexes:
            found_hex[rel] = hexes
        px = len(re.findall(r"font-size:\s*[\d.]+px", text))
        if px:
            found_px[rel] = px
    for rel, hexes in found_hex.items():
        assert hexes <= LEGACY_INLINE.get(rel, set()), f"{rel}: colours {hexes} outside theme.py"
    for rel, n in found_px.items():
        assert n <= LEGACY_PX.get(rel, 0), f"{rel}: font size in px"
