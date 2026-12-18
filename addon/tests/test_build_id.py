"""10G.4-B (docs/audit/43): the build id of each addon. The build workflow
writes the short commit into "## X-Build" of each .toc; a copy not built by
the workflow says "dev". The load line, the Test Center records, the
journal's ack-load lines and the Diagnostics reports name it."""

import re
import unittest
from pathlib import Path

from test_addon import AddonTestCase, toc_version

ROOT = Path(__file__).resolve().parents[2]
TOCS = (ROOT / "addon" / "AuctionForeverScanner" / "AuctionForeverScanner.toc",
        ROOT / "addon" / "PriceBrokerForever" / "PriceBrokerForever.toc")


class TocAndWorkflowTest(unittest.TestCase):
    def test_each_toc_says_dev_and_the_workflow_writes_the_commit(self):
        for toc in TOCS:
            lines = toc.read_text().splitlines()
            self.assertEqual([x for x in lines if x.startswith("## X-Build:")],
                             ["## X-Build: dev"], toc.name)
        wf = (ROOT / ".github" / "workflows" / "build-addon.yml").read_text()
        step = wf.index("Write the build id into the addons")
        self.assertLess(step, wf.index("actions/upload-artifact"))
        self.assertIn('sed -i "s/^## X-Build: .*/## X-Build: $BUILD/"', wf)
        self.assertIn('BUILD="${COMMIT:0:7}"', wf)
        # the packed artifacts are read back and their build checked
        check = wf.index("Check the build id in the packed addons")
        self.assertLess(wf.index("actions/download-artifact"), check)
        self.assertGreater(check, wf.rindex("actions/upload-artifact"))


class ScannerBuildTest(AddonTestCase):
    def setUp(self):
        super().setUp()

    def test_a_built_copy_names_its_build(self):
        # reload with the metadata a workflow build has
        self.lua.globals().Mock.metadata = self.lua.table_from(
            {"Version": toc_version(), "X-Build": "abc1234"})
        self.ns = self.lua.table()
        from test_addon import ADDON, toc_files
        self.mock.printed = self.lua.table()
        for name in toc_files():
            chunk = self.lua.eval(
                "function(code, name) return assert(loadstring(code, name)) end"
            )((ADDON / name).read_text(), name)
            chunk("AuctionForeverScanner", self.ns)
        self.lua.execute('Mock.FireEvent("ADDON_LOADED", "AuctionForeverScanner")')
        printed = "\n".join(str(self.mock.printed[i])
                            for i in range(1, len(self.mock.printed) + 1))
        self.assertTrue(re.search(r"v[\d.]+ \(build abc1234\) loaded", printed), printed)
        self.assertEqual(self.ns.BUILD, "abc1234")


if __name__ == "__main__":
    unittest.main()
