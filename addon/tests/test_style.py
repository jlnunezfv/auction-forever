"""Shared design tokens (docs/audit/31 §3): both addons carry an identical
Style.lua, it loads first, and every colour used for text has enough
contrast. Needs lupa."""

import unittest
from pathlib import Path

from lupa import lua51

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
COPIES = (ROOT / "PriceBrokerForever" / "Style.lua", ROOT / "AuctionForeverScanner" / "Style.lua")
TOCS = (ROOT / "PriceBrokerForever" / "PriceBrokerForever.toc",
        ROOT / "AuctionForeverScanner" / "AuctionForeverScanner.toc")


def load():
    lua = lua51.LuaRuntime(unpack_returned_tuples=True)
    ns = lua.table()
    chunk = lua.eval("function(code) return assert(loadstring(code, 'Style.lua')) end")(
        COPIES[0].read_text(encoding="utf-8"))
    chunk("PriceBrokerForever", ns)
    return lua, ns.Style


def luminance(hexcolor):
    c = [int(hexcolor[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


class StyleTest(unittest.TestCase):
    def test_copies_are_identical(self):
        self.assertEqual(COPIES[0].read_bytes(), COPIES[1].read_bytes())

    def test_loads_first_in_both_addons(self):
        for toc in TOCS:
            files = [line.strip() for line in toc.read_text().splitlines()
                     if line.strip() and not line.startswith("#")]
            self.assertEqual(files[0], "Style.lua", toc.name)

    def test_text_colours_have_contrast(self):
        _lua, style = load()
        panel = style.hex["panel"]
        for name in ("gold", "text", "muted", "ok", "warning", "error", "info"):
            self.assertGreaterEqual(contrast(style.hex[name], panel), 4.5, name)

    def test_every_status_has_a_mark_and_a_word(self):
        lua, style = load()
        marks = set()
        for kind in ("ok", "info", "pending", "warning", "error", "unknown", "disabled"):
            s = style.status[kind]
            self.assertTrue(s.mark and s.word and s.color in style.hex, kind)
            text = style.StatusText(kind)
            self.assertIn("[" + s.mark + "] " + s.word, text)
            self.assertTrue(text.startswith("|cff" + style.hex[s.color]))
            marks.add(s.mark)
        self.assertGreaterEqual(len(marks), 6)          # states differ without colour
        self.assertEqual(style.StatusText("warning", "Data 3 h old"), "|cfff0a030[!] Data 3 h old|r")

    def test_rgb_and_wrap(self):
        _lua, style = load()
        r, g, b = style.RGB("gold")
        self.assertAlmostEqual(r, 0xf2 / 255)
        self.assertEqual(style.Wrap("nope", "x"), "|cff" + style.hex["text"] + "x|r")


class AdviceTest(unittest.TestCase):
    """Product Owner decision 16-12-2026: WAIT orange, Post button in the
    advice colour; WAIT never uses the warning mark."""

    def test_wait_is_orange_but_not_a_warning_mark(self):
        lua, style = load()
        self.assertEqual(style.advice["WAIT"].color, "warning")
        self.assertEqual(style.advice["SELL"].color, "ok")
        wait = style.AdviceText("WAIT")
        self.assertIn("WAIT", wait)
        self.assertNotIn("[!]", wait)
        self.assertIn("[!]", style.StatusText("warning"))
        self.assertIsNone(style.AdviceText("MAYBE"))


if __name__ == "__main__":
    unittest.main()
