"""Price Broker Forever: the app's verdicts shown read-only in the game
(10G.2-C, TestVerdicts.lua; report docs/audit/32). Needs lupa.

The verdicts field is written by the app's own code
(downloader/auction_forever/verdicts.py verdicts_lua), so both sides are
tested against the same format."""

import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "downloader"))

from auction_forever import verdicts  # noqa: E402
from test_price_broker import BrokerTestCase  # noqa: E402

RUNS = {
    "i1:s1:r1": "Technically passed — awaiting independent review|done|complete|pass|as_expected|"
                "none|none|0123456789ab|tc.no_post_sent=P;tc.no_seq_gap=P",
    "i1:s1:r2": "Inconclusive: evidence or assertion missing|done|incomplete|inconclusive|unsure|"
                "none|none||tc.no_post_sent=I",
    "i1:s2:r3": "Technically failed|done|complete|fail|as_expected|none|none||tc.capture_restored=F",
}


def verdicts_lua(runs=RUNS):
    lines = verdicts.verdicts_lua({"v": 1, "engine": "10g2c-1", "at": 1767225600, "runs": runs})
    return "AF_V = {\n" + "\n".join(lines) + "\n}\nPriceBrokerForever_AppData.verdicts = AF_V.verdicts"


class VerdictsTest(BrokerTestCase):
    def load(self, extra):
        self.app_extra = extra
        self.setUp()
        return self.ns.TestVerdicts

    def test_runs_are_read_and_shown_with_six_dimensions(self):
        tv = self.load(verdicts_lua())
        self.assertEqual(tv.state, "ok")
        self.assertEqual(len(tv.order), 3)
        v = tv.For("i1:s1:r1")
        self.assertEqual((v.execution, v.technical, v.review, v.acceptance),
                         ("done", "pass", "none", "none"))
        self.assertEqual(len(v.list), 2)
        text = re.sub(r"\|c[0-9a-f]{8}|\|r", "", "\n".join(tv.PageLines().values()))
        for word in ("Execution: done", "Evidence: complete", "Technical: pass",
                     "Your observation: as expected", "Independent review: none",
                     "Acceptance: none", "[X] fail tc.capture_restored",
                     "[?] inconclusive tc.no_post_sent"):
            self.assertIn(word, text)
        self.assertIn("Passed only after its independent review and your acceptance", text)
        self.assertNotIn("Passed\n", text)

    def test_status_is_never_shown_by_colour_alone(self):
        tv = self.load(verdicts_lua())
        text = "\n".join(tv.PageLines().values())
        # the shared Style colours the status; the mark and the word stay
        spans = re.findall(r"\|c[0-9a-f]{8}(.*?)\|r", text)
        self.assertEqual(len(spans), 4)
        for span in spans:
            self.assertRegex(span, r"^\[(OK|X|\?|-)\] (pass|fail|inconclusive|not applicable)$")

    def test_design_system_status_keeps_mark_and_word_with_the_colour(self):
        # with the shared shell's ns.Style (docs/audit/31) the colour is added,
        # the mark and the word stay
        tv = self.load(verdicts_lua())
        self.ns.Style = self.lua.eval("""{ StatusText = function(kind, word)
            local m = ({ ok = "OK", error = "X", unknown = "?", disabled = "-" })[kind]
            return "|cff" .. kind .. "[" .. m .. "] " .. word .. "|r" end }""")
        text = "\n".join(tv.PageLines().values())
        self.assertIn("|cfferror[X] fail|r tc.capture_restored", text)
        self.assertIn("|cffunknown[?] inconclusive|r tc.no_post_sent", text)
        self.assertIn("|cffok[OK] pass|r", text)

    def test_v2_shows_test_title_first_publication_time_and_stale_results(self):
        runs = {"i1:s1:r1": RUNS["i1:s1:r1"] + "|TC-02|Guided run across an expected reload|3|"
                "0.0.old|outdated|build the evidence package"}
        tv = self.load(verdicts_lua(runs))
        self.assertEqual(tv.state, "ok")
        text = re.sub(r"\|c[0-9a-f]{8}|\|r", "", "\n".join(tv.PageLines().values()))
        first = [l for l in text.split("\n") if l.startswith("TC-02")][0]
        self.assertTrue(first.startswith("TC-02  Guided run across an expected reload:"))
        self.assertLess(text.index("TC-02  Guided"), text.index("Run i1:s1:r1"))
        self.assertIn("Results published by the app at", text)
        self.assertIn("made on Price Broker 0.0.old, not on this release", text)
        self.assertIn("evidence package is outdated", text)
        self.assertIn("Next: build the evidence package", text)

    def test_older_app_and_malformed_field(self):
        tv = self.load(None)
        self.assertEqual(tv.state, "none")
        self.assertIn("No results from the app yet", tv.PageLines()[1])
        tv = self.load("PriceBrokerForever_AppData.verdicts = 5")
        self.assertEqual(tv.state, "malformed")
        tv = self.load(verdicts_lua({"i1:s1:r1": "only|three|fields", **{
            "i1:s1:r2": RUNS["i1:s1:r2"]}}))
        self.assertEqual((tv.state, len(tv.order), tv.bad), ("ok", 1, 1))

    def test_results_page_is_registered_and_never_acts(self):
        self.load(verdicts_lua())
        self.assertIsNotNone(self.ns.AF.sections.results)
        self.assertEqual(self.ns.DataExt.errors, 0)
        self.assertEqual(len(self.mock.posts), 0)
        self.assertEqual(len(self.mock.confirms), 0)
        self.assertEqual(len(self.mock.purchases), 0)


if __name__ == "__main__":
    unittest.main()
