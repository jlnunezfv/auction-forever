"""PR 10E review P0-71b: engine execution identity apart from report
aggregation identity (codeidentity.py)."""
import shutil
from pathlib import Path

import pytest

from auction_forever import codeidentity as cid

ENGINE = {
    "__init__.py": "",
    "correctionimpact.py": (
        "from . import kpis\n"
        "RUNS = (('S0', ()),)\n"
        "def run_scenario():\n    from . import labelintegrity\n"
        "    return kpis.compute() + len(labelintegrity.LABEL_RUNS) + _helper()\n"
        "def _helper():\n    return 1\n"
        "def load_scenario():\n    return content_sha256()\n"
        "def content_sha256():\n    return 0\n"
        "def compare():\n    return 'report'\n"),
    "kpis.py": "def compute():\n    return 2\ndef unused():\n    return 3\n",
    "labelintegrity.py": (
        "LABEL_RUNS = (('LS', ()),)\n"
        "def apply_rules():\n    return 1\n"
        "def impact_report():\n    return 'report'\n"
        "def run_retention_scenario():\n    return apply_rules()\n"
        "def main():\n    return impact_report()\n"
        "if __name__ == '__main__':\n    main()\n"),
    "migrations/001.sql": "CREATE TABLE t (a);\n",
}


def tree(root: Path, files: dict) -> Path:
    pkg = root / "auction_forever"
    for rel, text in files.items():
        p = pkg / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return pkg


def variant(tmp_path, name, **changes):
    files = dict(ENGINE)
    files.update(changes)
    return tree(tmp_path / name, files)


def test_identical_trees_are_compatible(tmp_path):
    a, b = tree(tmp_path / "a", ENGINE), tree(tmp_path / "b", ENGINE)
    rep = cid.compare_trees(a, b)
    assert rep["compatible"] and rep["closure_sha256_engine"] == rep["closure_sha256_current"]


def test_report_only_changes_are_listed_not_blocking(tmp_path):
    a = tree(tmp_path / "a", ENGINE)
    li = ENGINE["labelintegrity.py"].replace("return 'report'", "return 'report v2'")
    ci = ENGINE["correctionimpact.py"].replace("return 'report'", "return 'r2'")
    b = variant(tmp_path, "b", **{"labelintegrity.py": li, "correctionimpact.py": ci,
                                  "newmod.py": "X = 1\n"})
    rep = cid.compare_trees(a, b)
    assert rep["compatible"]
    assert set(rep["changed_outside_closure"]) == {"labelintegrity.impact_report",
                                                   "correctionimpact.compare"}
    assert "newmod.X" in rep["added_outside_closure"]


@pytest.mark.parametrize("module,old,new,culprit", [
    ("kpis.py", "return 2", "return 5", "kpis.compute"),
    ("correctionimpact.py", "return 1\n", "return 9\n", "correctionimpact._helper"),
    ("labelintegrity.py", "(('LS', ()),)", "(('LS', ()), ('LX', ()))", "labelintegrity.LABEL_RUNS"),
    ("correctionimpact.py", "return 0\n", "return 7\n", "correctionimpact.content_sha256"),
])
def test_scenario_generation_changes_are_refused(tmp_path, module, old, new, culprit):
    a = tree(tmp_path / "a", ENGINE)
    b = variant(tmp_path, "b", **{module: ENGINE[module].replace(old, new, 1)})
    rep = cid.compare_trees(a, b)
    assert not rep["compatible"] and culprit in rep["changed_in_closure"]
    with pytest.raises(cid.CodeIdentityError):
        cid.require_compatible(a, b)


def test_import_time_statement_of_a_reached_module_counts(tmp_path):
    a = tree(tmp_path / "a", ENGINE)
    b = variant(tmp_path, "b", **{"kpis.py": "import os\n" + ENGINE["kpis.py"]})
    assert not cid.compare_trees(a, b)["compatible"]


def test_non_python_files_must_be_identical(tmp_path):
    a = tree(tmp_path / "a", ENGINE)
    b = variant(tmp_path, "b", **{"migrations/001.sql": "CREATE TABLE t (a, b);\n"})
    rep = cid.compare_trees(a, b)
    assert not rep["compatible"] and rep["non_python_files_changed"] == ["migrations/001.sql"]


def test_comments_and_layout_do_not_count(tmp_path):
    a = tree(tmp_path / "a", ENGINE)
    b = variant(tmp_path, "b", **{"kpis.py": "# a comment\ndef compute():\n\n    return  2\n"
                                             "def unused():\n    return 3\n"})
    assert cid.compare_trees(a, b)["compatible"]


def test_retention_roots_cover_the_retention_driver(tmp_path):
    a = tree(tmp_path / "a", ENGINE)
    b = variant(tmp_path, "b", **{"labelintegrity.py": ENGINE["labelintegrity.py"].replace(
        "def apply_rules():\n    return 1", "def apply_rules():\n    return 2")})
    assert not cid.compare_trees(a, b, cid.RETENTION_ROOTS)["compatible"]
    c = variant(tmp_path, "c", **{"labelintegrity.py": ENGINE["labelintegrity.py"].replace(
        "def run_retention_scenario():\n    return apply_rules()",
        "def run_retention_scenario():\n    return apply_rules() + 1")})
    assert cid.compare_trees(a, c)["compatible"]                  # not a 7B root
    assert not cid.compare_trees(a, c, cid.RETENTION_ROOTS)["compatible"]


def test_the_real_package_reaches_the_engine_and_not_the_report():
    mods = cid.modules(Path(cid.__file__).resolve().parent)
    reach = cid.closure(mods)
    for ref in (("labelintegrity", "apply_rules"), ("labelintegrity", "LABEL_RUNS"),
                ("kpis", "compute_kpis"), ("lifecycle", "repair"),
                ("broker_export", "_value")):
        assert ref in reach
    for ref in (("labelintegrity", "impact_report"), ("labelintegrity", "main"),
                ("correctionimpact", "compare"), ("codeidentity", "compare_trees")):
        assert ref not in reach


def test_missing_root_is_refused(tmp_path):
    files = dict(ENGINE)
    files["labelintegrity.py"] = "LABEL_RUNS = ()\n"
    a = tree(tmp_path / "a", files)
    with pytest.raises(cid.CodeIdentityError):
        cid.closure(cid.modules(a), cid.RETENTION_ROOTS)
    shutil.rmtree(a)


def test_new_inert_constant_in_a_reached_module_is_listed_not_blocking(tmp_path):
    a = tree(tmp_path / "a", ENGINE)
    b = variant(tmp_path, "b", **{"labelintegrity.py": ENGINE["labelintegrity.py"]
                                  + "NEW_RUNS = (('R0', LABEL_RUNS),)\n"})
    rep = cid.compare_trees(a, b)
    assert rep["compatible"] and rep["added_inert_constants"] == ["labelintegrity.NEW_RUNS"]
    c = variant(tmp_path, "c", **{"labelintegrity.py": ENGINE["labelintegrity.py"]
                                  + "NEW_RUNS = print('side effect')\n"})
    assert not cid.compare_trees(a, c)["compatible"]
    d = variant(tmp_path, "d", **{"kpis.py": ENGINE["kpis.py"] + "compute_extra = 1\n",
                                  "correctionimpact.py": ENGINE["correctionimpact.py"]})
    assert cid.compare_trees(a, d)["compatible"]
