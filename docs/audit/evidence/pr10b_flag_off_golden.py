"""PR 10B (review P1-58): the golden digests of the old-versus-new flag-off
equivalence test, made by the code of the previous main commit.

    git worktree add /tmp/main fd7a9a2
    python docs/audit/evidence/pr10b_flag_off_golden.py /tmp/main/downloader \
        > downloader/tests/data/flag_off_golden.json

The scenario (downloader/tests/flag_off_scenario.py) is taken from this
checkout and run with the OLD package first on sys.path, in a fresh
process; tests/test_flag_off_equivalence.py runs the same scenario with this
code (history.REAPPEAR_FIX off) and compares every digest."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[3] / "downloader" / "tests"

CHILD = """
import sys, json
sys.path[:0] = [{old!r}, {tests!r}]
import auction_forever
assert auction_forever.__file__.startswith({old!r}), auction_forever.__file__
import flag_off_scenario
print(json.dumps(flag_off_scenario.run({db!r}), indent=1, sort_keys=True))
"""


def main(old: str) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        code = CHILD.format(old=str(Path(old).resolve()), tests=str(HERE),
                            db=str(Path(tmp) / "history.db"))
        out = subprocess.run([sys.executable, "-I", "-c", code], check=True,
                             capture_output=True, text=True, cwd=tmp).stdout
    digests = json.loads(out)
    commit = subprocess.run(["git", "-C", old, "rev-parse", "HEAD"], capture_output=True,
                            text=True).stdout.strip()
    print(json.dumps({"commit": commit, "digests": digests}, indent=1, sort_keys=True))


if __name__ == "__main__":
    main(sys.argv[1])
