""".github/workflows/clean-artifacts.yml: the jq filter that picks the artifacts
to delete (PO decision of 23-12: ui-captures kept 14 days, every other
artifact keeps the rule of before: the 3 newest of main per name). Runs the
filter of the workflow file itself on sample artifacts (dry run: nothing is
deleted, no network). Needs the jq program (on the CI's ubuntu runner)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "clean-artifacts.yml"
JQ = shutil.which("jq")
pytestmark = pytest.mark.skipif(JQ is None, reason="jq is not installed")

# The rule before 23-12, verbatim: kept to prove the other artifacts are unchanged.
BEFORE = """
(map(select(.expired | not)) | group_by(.name)
 | map(map(select(.workflow_run.head_branch == "main"))
       | sort_by(.created_at) | reverse | .[:$keep] | map(.id)) | add // []) as $kept
| map(select(.expired | not) | select(.id as $id | $kept | index($id) | not) | .id) | .[]
"""
SINCE = "2026-12-09T09:00:00Z"   # "now" 23-12-2026 09:00 UTC minus 14 days


def _art(i, name, created, branch, expired=False):
    return {"id": i, "name": name, "created_at": created, "expired": expired,
            "workflow_run": {"head_branch": branch}}


SAMPLE = [
    _art(1, "AuctionForever-windows", "2026-12-22T10:00:00Z", "main"),
    _art(2, "AuctionForever-windows", "2026-12-21T10:00:00Z", "main"),
    _art(3, "AuctionForever-windows", "2026-12-20T10:00:00Z", "main"),
    _art(4, "AuctionForever-windows", "2026-12-19T10:00:00Z", "main"),        # 4th of main
    _art(5, "AuctionForever-windows", "2026-12-23T09:00:00Z", "claude/x"),    # not main
    _art(6, "addon", "2026-12-23T08:00:00Z", "main"),
    _art(7, "addon", "2026-12-01T08:00:00Z", "feature"),
    _art(8, "ui-captures", "2026-12-23T07:00:00Z", "claude/ux-n13-sizes"),    # 2 h old
    _art(9, "ui-captures", "2026-12-14T07:00:00Z", "claude/ux-n00-captures"),  # 9 days
    _art(10, "ui-captures", "2026-12-05T07:00:00Z", "claude/ux-n00-captures"),  # 18 days
    _art(11, "ui-captures", "2026-11-01T07:00:00Z", "claude/x", expired=True),
    _art(12, "AuctionForever-windows", "2026-12-01T10:00:00Z", "main", expired=True),
    _art(13, "ui-captures", "2026-12-20T07:00:00Z", "main"),   # (never made on main) 3 days
]


def workflow_filter() -> str:
    """The FILTER: | block of the workflow (its more indented lines)."""
    lines = WORKFLOW.read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip() == "FILTER: |")
    indent = len(lines[start]) - len(lines[start].lstrip())
    body = []
    for line in lines[start + 1:]:
        if line.strip() and len(line) - len(line.lstrip()) <= indent:
            break
        body.append(line)
    return "\n".join(body)


def _run(program: str, artifacts, *args: str) -> list[int]:
    text = "\n".join(json.dumps(a) for a in artifacts)
    out = subprocess.run([JQ, "-s", "--argjson", "keep", "3", *args, program], input=text,
                         capture_output=True, text=True, check=True).stdout
    return [int(x) for x in out.split()]


def _new(artifacts) -> list[int]:
    return _run(workflow_filter(), artifacts, "--arg", "ui_name", "ui-captures",
                "--arg", "ui_since", SINCE)


def test_ui_captures_are_kept_for_14_days():
    deleted = _new(SAMPLE)
    assert deleted == [4, 5, 7, 10]
    # before: every ui-captures (never on main) went at the next clean
    assert _run(BEFORE, SAMPLE) == [4, 5, 7, 8, 9, 10]


def test_every_other_artifact_keeps_the_rule_of_before():
    others = [a for a in SAMPLE if a["name"] != "ui-captures"]
    assert _new(others) == _run(BEFORE, others) == [4, 5, 7]
    # and in the full sample the non-ui-captures deletions are the same
    names = {a["id"]: a["name"] for a in SAMPLE}
    assert [i for i in _new(SAMPLE) if names[i] != "ui-captures"] == \
        [i for i in _run(BEFORE, SAMPLE) if names[i] != "ui-captures"]


def test_the_workflow_passes_the_arguments_and_the_upload_keeps_14_days():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "UI_NAME: ui-captures" in text and "UI_DAYS: 14" in text
    assert '--arg ui_name "$UI_NAME" --arg ui_since "$since"' in text
    assert 'date -u -d "-$UI_DAYS days" +%Y-%m-%dT%H:%M:%SZ' in text
    build = (WORKFLOW.parent / "build-downloader.yml").read_text(encoding="utf-8")
    job = build.split("\n  ui-captures:", 1)[1]
    assert "name: ui-captures" in job and "retention-days: 14" in job
    # the exe keeps its own 14 days, unchanged
    assert "name: AuctionForever-windows" in build.split("\n  ui-captures:", 1)[0]


def test_nothing_to_delete_and_empty_list():
    assert _new([]) == []
    assert _new([a for a in SAMPLE if a["expired"]]) == []
