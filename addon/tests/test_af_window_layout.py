"""The Auction Forever window (/af): every page laid out at the window's real
size (layout.py), with wrapped texts as tall as the game draws them.

No text may be drawn over another text or over a button, no button over
another, no button label wider than its button, and nothing outside the page.
Found in game in S1 (rc3, 18-12): the Tests page header ran over its buttons
and "Save evidence (Reload UI)" stuck out of the window.

Set PREVIEW_DIR to also save a picture of each page (a preview drawn from the
layout, not a game screenshot).
"""
import math
import os
import unittest

import layout
from layout import G, Layout, plain
from test_diag_settings import ECase
from test_test_center import TestCenterCase

WINDOW = (720, 480)
PAGES = ("overview", "sync", "tests", "results", "diagnostics", "settings")
BUTTON_FONT = (6.6, 13)   # UIPanelButtonTemplate uses GameFontNormal
BUTTON_PAD = 20           # the template's left + right insets
FONTS = dict(layout.FONT, GameFontHighlight=(6.6, 13))


def wrapped(f, rect):
    """The text's drawn box, wrapped at its width like the game does."""
    cw, lh = FONTS.get(G(f, "font"), layout.SMALL)
    text = plain(G(f, "text"))
    l, t, r, _ = rect
    width = r - l
    if G(f, "wrap") is False or not G(f, "lw") or width <= 0:
        return (l, t, l + min(len(text) * cw, width if G(f, "lw") else len(text) * cw), t + lh)
    lines = 0
    for part in text.split("\n"):
        lines += max(1, math.ceil(len(part) * cw / width))
    h = lines * lh
    ys = set()
    pts = G(f, "points") or {}
    for i in range(1, (len(pts) if pts else 0) + 1):
        ys.add(layout.Y_PART.get(pts[i][1]))
    if "t" in ys or G(f, "allPoints"):
        return (l, t, r, t + h)
    if "b" in ys:          # anchored by its bottom: the text grows upwards
        return (l, rect[3] - h, r, rect[3])
    cy = (t + rect[3]) / 2
    return (l, cy - h / 2, r, cy + h / 2)


def overlap(a, b, tol=1.0):
    return a[0] < b[2] - tol and b[0] < a[2] - tol and a[1] < b[3] - tol and b[1] < a[3] - tol


class Checked:
    def __init__(self, lua, frame, page):
        self.lay = Layout(lua, frame, *WINDOW).run()
        self.page = page
        self.items = []   # (kind, name, rect, object)
        for f in self.lay.objects:
            if not self.lay.shown(f) or not self.under(f, page):
                continue
            r = self.lay.rects.get(self.lay.key(f))
            if not r:
                continue
            if G(f, "kind") == "FontString" and plain(G(f, "text")).strip():
                self.items.append(("text", plain(G(f, "text"))[:40], wrapped(f, r), f))
            elif G(f, "kind") == "Button" and G(f, "template") == "UIPanelButtonTemplate":
                self.items.append(("button", plain(G(f, "text")), r, f))
            elif G(f, "kind") == "EditBox":
                self.items.append(("box", "edit box", r, f))
            elif G(f, "kind") == "CheckButton":
                self.items.append(("check", "check box", r, f))
            elif G(f, "kind") == "ScrollFrame":
                # a scrolling area: what it holds scrolls inside it, but
                # nothing else may be drawn over it (review rc4 P1-1)
                self.items.append(("scroll", "scroll area", r, f))

    @staticmethod
    def under(f, page):
        p = f
        while p is not None:
            if str(p) == str(page):
                return True
            p = G(p, "parent")
        return False

    def inside_scroll(self, f):
        p = G(f, "parent")
        while p is not None and str(p) != str(self.page):
            if G(p, "kind") == "ScrollFrame" or G(G(p, "parent"), "kind") == "ScrollFrame":
                return True
            p = G(p, "parent")
        return False

    def problems(self):
        out = []
        pr = self.lay.rects[self.lay.key(self.page)]
        items = [i for i in self.items if not self.inside_scroll(i[3])]
        for kind, name, r, f in items:
            if r[0] < pr[0] - 1 or r[2] > pr[2] + 1 or r[1] < pr[1] - 1 or r[3] > pr[3] + 1:
                out.append(f"outside the page: {kind} {name!r}")
            if kind == "button" and name:
                need = len(name) * BUTTON_FONT[0] + BUTTON_PAD
                if need > (r[2] - r[0]) + 1:
                    out.append(f"label cut: {name!r} needs {need:.0f} px, button {r[2] - r[0]:.0f}")
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                a, b = items[i], items[j]
                # a button's own label is not another text
                if str(G(a[3], "parent")) == str(b[3]) or str(G(b[3], "parent")) == str(a[3]):
                    continue
                if overlap(a[2], b[2]):
                    out.append(f"overlap: {a[0]} {a[1]!r} / {b[0]} {b[1]!r}")
        return out


class AFWindowLayoutTest(ECase):
    def check(self, section, label=None):
        self.ns.AF.Show(section)
        self.assertIsNone(self.ns.AF.errors, self.ns.AF.lastError)
        frame = self.lua.globals().AuctionForeverFrame
        page = frame.pages[section]
        c = Checked(self.lua, frame, page)
        if os.environ.get("PREVIEW_DIR"):
            c.lay.draw(os.path.join(os.environ["PREVIEW_DIR"], f"af-{label or section}.png"))
        return c.problems()

    def test_every_page_without_a_test_session(self):
        for section in PAGES:
            with self.subTest(section=section):
                self.assertEqual(self.check(section), [])

    def test_tests_page_says_why_the_list_is_empty(self):
        self.check("tests")
        page = self.lua.globals().AuctionForeverFrame.pages["tests"]
        self.assertIn("No tests yet", page.rows[1].text.text)

    def test_window_is_opaque_and_above_the_auction_house(self):
        self.lua.execute("""local create = CreateFrame
            CreateFrame = function(...)
                local f = create(...)
                f.SetFrameStrata = function(self, s) self.strata = s end
                return f
            end""")
        self.ns.AF.Show("tests")
        frame = self.lua.globals().AuctionForeverFrame
        self.assertEqual(frame.bgTex.color[4], 1)
        # above the auction house and Price Broker's panels (DIALOG strata,
        # raised 300 levels), below the confirmation dialogs (FULLSCREEN_DIALOG)
        self.assertEqual(frame.strata, "FULLSCREEN")

    def test_tests_page_with_the_longest_header(self):
        # the S1 screenshot: a receipt and a mismatch warning make the
        # evidence line three lines long; it must stay in its own box
        self.lua.eval("""function(TC)
            TC.SyncLabel = function() return "Recorded - not saved yet (1); Received by the app (9)" end
            TC.ReceiptLine = function() return "App receipt: imported 2026-12-17 16:00, loaded with the app data"
                .. " of 2026-12-17 15:55 |cffff6060(3 record(s) differ from what the app stored: kept)|r." end
        end""")(self.ns.TestCenter)
        self.assertEqual(self.check("tests", "tests-long-header"), [])


class AFWindowTestsPageLayoutTest(TestCenterCase):
    # every test the app may prepare, including the ones with "you said"
    # prerequisites (J-14 and J-15 have two, J-16, J-20 and B-05 one)
    plan = ("TC-01", "TC-02", "TC-03", "TC-04", "TC-05", "J-14", "J-15", "J-16", "J-20", "B-05")

    def problems(self, label):
        frame = self.lua.globals().AuctionForeverFrame
        page = frame.pages["tests"]
        c = Checked(self.lua, frame, page)
        if os.environ.get("PREVIEW_DIR"):
            c.lay.draw(os.path.join(os.environ["PREVIEW_DIR"], f"af-{label}.png"))
        return c.problems()

    def test_prepared_session_with_each_test_selected(self):
        self.ns.AF.Show("tests")
        page = self.lua.globals().AuctionForeverFrame.pages["tests"]
        self.assertEqual(self.problems("tests-session"), [])
        for i in range(1, len(self.plan) + 1):
            row = page.rows[i]
            with self.subTest(test=self.plan[i - 1]):
                row.scripts.OnClick(row)
                self.assertEqual(self.problems(f"tests-{self.plan[i - 1]}"), [])



class AFWindowWholeCatalogLayoutTest(AFWindowTestsPageLayoutTest):
    # the app may prepare the whole catalog: every test gets a row (rc4b P2-c)
    plan = ("TC-01", "TC-02", "TC-03", "TC-04", "TC-05", "J-14", "S-10", "S-16", "J-17", "J-15", "J-16",
            "J-10", "J-20", "B-05", "I-04", "RESTORE")

    def test_every_test_has_a_row(self):
        self.ns.AF.Show("tests")
        page = self.lua.globals().AuctionForeverFrame.pages["tests"]
        shown = [page.rows[i].text.text for i in range(1, len(self.plan) + 1) if page.rows[i].shown]
        self.assertEqual(len(shown), 16)
        self.assertEqual(self.problems("tests-whole-catalog"), [])


if __name__ == "__main__":
    unittest.main()
