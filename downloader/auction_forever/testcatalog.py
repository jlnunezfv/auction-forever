"""10G.2-B: the versioned test catalog of the guided Test Center
(docs/audit/27 §8.1, §17.3, §17.4; report docs/audit/30).

The source of truth is ``docs/audit/tests/catalog.json`` in the repository.
The Windows app is one file (PyInstaller) without the docs folder, so the
exact text is embedded in ``testcatalog_data.py``; a test keeps the two
identical (``python -m auction_forever.testcatalog --embed`` rewrites it).

The catalog only describes tests: their execution type, prerequisites with
their origin, steps with the reload rule and capture window of each, the
questions for the player and the names of the technical assertions. The
assertions themselves are 10G.2-C. Completing the steps never passes a test,
and nothing here can record a review or an acceptance.

What the game gets (Data.lua ``tests``) is one packed string per test of the
prepared session (``pack``): tab-separated fields, one line per part, so a
test costs one Lua constant. Texts therefore may not hold a tab, a new line
or "|" (the game's escape character), which ``validate`` refuses.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

SCHEMA = 2

# Execution types (27 §17.3), plus manual_visual (27 §17.7: visual and
# manual-only tests, never a technical pass).
TYPES = ("immediate", "multi_step", "reload_expected", "across_logout", "across_characters",
         "wait_event", "wait_maturity", "desktop_only", "external_participant", "manual_visual")
# Tests with nothing to do in the game are never sent to it.
NOT_IN_GAME = ("across_logout", "desktop_only")
RELOAD = ("expected", "allowed", "not_allowed")
WAITS = ("event", "maturity")
# Capture families the addon knows (TestCenter.lua FAMILIES).
FAMILIES = ("ah", "calls", "buy", "merchant", "bags", "mail", "spell", "money")
ORIGINS = ("game", "app", "player", "none")
# Prerequisite checks and how many arguments each takes.
GAME_CHECKS = {"ah_open": 0, "merchant_open": 0, "mailbox_open": 0, "app_data": 0,
               "app_data_age_max_h": 1, "addon_version_min": 1, "journal_capture_on": 0,
               "item_in_bags": 2, "gold_min": 1, "no_open_purchase": 0, "key_not_seen_7d": 1}
APP_CHECKS = {"item_in_last_import": 2}
# Game checks that can only search a bounded history (TestCenter.lua: the
# answer is "not found in the kept history", never a verified absence);
# they name a player statement (assist) that completes them (review P0-99).
BOUNDED_CHECKS = ("key_not_seen_7d",)
PLAYER_CHECKS = {"confirm": 0}
SEVERITIES = ("P0", "P1", "P2")
MAX_STEPS = 8          # a run keeps at most 8 checkpoints (27 §17.2)
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,31}$")
_ASSERTION = re.compile(r"^[a-z][a-z0-9_]*\.[a-z0-9_]{1,60}$")
_BAD_TEXT = re.compile(r"[\t\n\r|]")

SOURCE = Path(__file__).resolve().parents[2] / "docs" / "audit" / "tests" / "catalog.json"


class CatalogError(ValueError):
    pass


def text() -> str:
    """The catalog's exact text (embedded copy of docs/audit/tests/catalog.json)."""
    from . import testcatalog_data
    return testcatalog_data.CATALOG_JSON


def sha256(catalog_text: str | None = None) -> str:
    return hashlib.sha256((catalog_text if catalog_text is not None else text())
                          .encode("utf-8")).hexdigest()


def load(catalog_text: str | None = None) -> dict:
    """The validated catalog, with ``sha256`` of its exact text. Raises
    CatalogError listing every problem."""
    raw = catalog_text if catalog_text is not None else text()
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise CatalogError(f"the test catalog is not valid JSON: {exc}") from exc
    problems = validate(data)
    if problems:
        raise CatalogError("the test catalog is not valid: " + "; ".join(problems))
    data["sha256"] = sha256(raw)
    return data


def _text_ok(value, where: str, problems: list, empty_ok: bool = False) -> None:
    if not isinstance(value, str) or (not value and not empty_ok):
        problems.append(f"{where}: a text is required")
    elif _BAD_TEXT.search(value):
        problems.append(f"{where}: no tab, new line or '|' allowed")


def _int_ok(value, where: str, problems: list) -> None:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        problems.append(f"{where}: a whole number >= 0 is required")


def _bool_ok(value, where: str, problems: list) -> None:
    if not isinstance(value, bool):
        problems.append(f"{where}: true or false is required")


def validate(data) -> list[str]:
    """Every problem of the catalog (empty when valid). Strict: unknown
    types, checks, families or fields are refused, never ignored."""
    p: list[str] = []
    if not isinstance(data, dict):
        return ["the catalog is not an object"]
    if data.get("schema") != SCHEMA:
        p.append(f"schema must be {SCHEMA}")
    _text_ok(data.get("catalogVersion"), "catalogVersion", p)
    tests = data.get("tests")
    if not isinstance(tests, list) or not tests:
        return p + ["tests: a non-empty list is required"]
    ids = [t.get("id") for t in tests if isinstance(t, dict)]
    known = set(ids)
    if len(known) != len(ids):
        p.append("test ids must be unique")
    fields = {"id", "version", "title", "area", "severity", "type", "effortMin", "goldAtRisk",
              "needsOtherPlayer", "finishInSession", "resumable", "deadlineHours", "conflicts",
              "prereqs", "steps", "observations", "assertions", "acceptance", "risk"}
    for n, t in enumerate(tests):
        if not isinstance(t, dict):
            p.append(f"test {n + 1}: not an object")
            continue
        w = str(t.get("id"))
        if set(t) != fields:
            extra, missing = sorted(set(t) - fields), sorted(fields - set(t))
            p.append(f"{w}: fields differ (unknown {extra}, missing {missing})")
        if not isinstance(t.get("id"), str) or not _ID.match(t["id"]):
            p.append(f"test {n + 1}: bad id {t.get('id')!r}")
        if not isinstance(t.get("version"), int) or isinstance(t.get("version"), bool) \
                or t["version"] < 1:
            p.append(f"{w}: version must be a whole number >= 1")
        for k in ("title", "area", "acceptance", "risk"):
            _text_ok(t.get(k), f"{w}.{k}", p)
        if t.get("severity") not in SEVERITIES:
            p.append(f"{w}: severity must be one of {SEVERITIES}")
        if t.get("type") not in TYPES:
            p.append(f"{w}: unknown type {t.get('type')!r}")
        for k in ("effortMin", "goldAtRisk", "deadlineHours"):
            _int_ok(t.get(k), f"{w}.{k}", p)
        if isinstance(t.get("deadlineHours"), int) and t["deadlineHours"] < 1:
            p.append(f"{w}: deadlineHours must be at least 1")
        for k in ("needsOtherPlayer", "finishInSession", "resumable"):
            _bool_ok(t.get(k), f"{w}.{k}", p)
        if t.get("type") == "external_participant" and t.get("needsOtherPlayer") is not True:
            p.append(f"{w}: an external_participant test needs needsOtherPlayer true")
        conflicts = t.get("conflicts")
        if not isinstance(conflicts, list):
            p.append(f"{w}.conflicts: a list is required")
        else:
            for c in conflicts:
                if c not in known or c == t.get("id"):
                    p.append(f"{w}: conflict with unknown test {c!r}")
        _prereqs(t, w, p)
        _steps(t, w, p)
        for k in ("observations", "assertions"):
            v = t.get(k)
            if not isinstance(v, list):
                p.append(f"{w}.{k}: a list is required")
                continue
            for i, x in enumerate(v):
                _text_ok(x, f"{w}.{k}[{i}]", p)
                if k == "assertions" and isinstance(x, str) and not _ASSERTION.match(x):
                    p.append(f"{w}: bad assertion id {x!r}")
    return p


def _prereqs(t: dict, w: str, p: list) -> None:
    pre = t.get("prereqs")
    if not isinstance(pre, list):
        p.append(f"{w}.prereqs: a list is required")
        return
    seen = set()
    for r in pre:
        if not isinstance(r, dict):
            p.append(f"{w}: a prerequisite is not an object")
            continue
        rid = r.get("id")
        if not isinstance(rid, str) or not _ID.match(rid) or rid in seen:
            p.append(f"{w}: bad or repeated prerequisite id {rid!r}")
        seen.add(rid)
        if set(r) - {"id", "origin", "check", "args", "required", "text", "assist"}:
            p.append(f"{w}.{rid}: unknown prerequisite fields")
        origin = r.get("origin")
        if origin not in ORIGINS:
            p.append(f"{w}.{rid}: unknown origin {origin!r}")
            continue
        checks = {"game": GAME_CHECKS, "app": APP_CHECKS, "player": PLAYER_CHECKS,
                  "none": {"none": 0}}[origin]
        check = r.get("check", "none" if origin == "none" else None)
        args = r.get("args", [])
        if check not in checks:
            p.append(f"{w}.{rid}: unknown {origin} check {check!r}")
        elif not isinstance(args, list) or len(args) != checks[check] \
                or not all(isinstance(a, str) and a and "," not in a
                           and not _BAD_TEXT.search(a) for a in args):
            p.append(f"{w}.{rid}: {check} takes {checks[check]} text argument(s)")
        _bool_ok(r.get("required"), f"{w}.{rid}.required", p)
        _text_ok(r.get("text"), f"{w}.{rid}.text", p)
        if origin == "game" and check in BOUNDED_CHECKS and "assist" not in r:
            p.append(f"{w}.{rid}: {check} can only search a bounded history: name the player"
                     " statement that completes it (assist)")
        if "assist" in r:
            target = next((x for x in pre if isinstance(x, dict) and x.get("id") == r["assist"]),
                          None)
            if origin != "game" or check not in BOUNDED_CHECKS:
                p.append(f"{w}.{rid}: assist is only for {BOUNDED_CHECKS}")
            elif not target or target.get("origin") != "player":
                p.append(f"{w}.{rid}: assist must name a player prerequisite of the test")


def _steps(t: dict, w: str, p: list) -> None:
    steps = t.get("steps")
    if not isinstance(steps, list) or not steps:
        p.append(f"{w}.steps: a non-empty list is required")
        return
    if len(steps) > MAX_STEPS:
        p.append(f"{w}: at most {MAX_STEPS} steps")
    seen = set()
    for s in steps:
        if not isinstance(s, dict):
            p.append(f"{w}: a step is not an object")
            continue
        sid = s.get("id")
        if not isinstance(sid, str) or not _ID.match(sid) or sid in seen:
            p.append(f"{w}: bad or repeated step id {sid!r}")
        seen.add(sid)
        if set(s) - {"id", "reload", "capture", "legacyTrace", "wait", "minHours", "text"}:
            p.append(f"{w}.{sid}: unknown step fields")
        if s.get("reload") not in RELOAD:
            p.append(f"{w}.{sid}: reload must be one of {RELOAD}")
        cap = s.get("capture")
        if not isinstance(cap, list) or any(c not in FAMILIES for c in cap):
            p.append(f"{w}.{sid}: capture must list families of {FAMILIES}")
        if "legacyTrace" in s:
            _bool_ok(s["legacyTrace"], f"{w}.{sid}.legacyTrace", p)
        if "wait" in s:
            if s["wait"] not in WAITS:
                p.append(f"{w}.{sid}: wait must be one of {WAITS}")
            elif cap:
                p.append(f"{w}.{sid}: a waiting step captures nothing (27 §17.3)")
            elif s.get("reload") == "not_allowed":
                p.append(f"{w}.{sid}: a waiting step must allow a reload")
        if s.get("wait") == "maturity":
            # review P0-98: maturity is the game's clock, never a click
            mh = s.get("minHours")
            if not isinstance(mh, int) or isinstance(mh, bool) or mh < 1:
                p.append(f"{w}.{sid}: a maturity wait needs minHours >= 1")
        elif "minHours" in s:
            p.append(f"{w}.{sid}: minHours is only for a maturity wait")
        if s.get("reload") == "expected" and s.get("wait"):
            p.append(f"{w}.{sid}: a step that ends with a reload cannot wait")
        _text_ok(s.get("text"), f"{w}.{sid}.text", p)


def in_game(test: dict) -> bool:
    return test["type"] not in NOT_IN_GAME


def _flag(v) -> str:
    return "1" if v else "0"


def pack(test: dict, planning: dict | None = None, planned_at: int | None = None) -> str:
    """The test as one string for Data.lua (TestCenter.lua ParseTest).
    ``planning`` maps an app prerequisite id to "ok" / "fail" / "unknown"."""
    planning = planning or {}
    t = test
    lines = ["\t".join(["T", t["id"], str(t["version"]), t["type"], t["area"], t["severity"],
                        str(t["effortMin"]), str(t["goldAtRisk"]), _flag(t["needsOtherPlayer"]),
                        _flag(t["finishInSession"]), _flag(t["resumable"]),
                        str(t["deadlineHours"]), ",".join(t["conflicts"]), t["title"]])]
    for r in t["prereqs"]:
        check = r.get("check", "none")
        plan = planning.get(r["id"], "unknown") if r["origin"] == "app" else "-"
        lines.append("\t".join(["P", r["id"], r["origin"], check, ",".join(r.get("args", [])),
                                _flag(r["required"]), plan,
                                str(int(planned_at or 0)) if r["origin"] == "app" else "0",
                                r.get("assist", "-"), r["text"]]))
    for s in t["steps"]:
        lines.append("\t".join(["S", s["id"], s["reload"], ",".join(s["capture"]),
                                _flag(s.get("legacyTrace")), s.get("wait", "-"),
                                str(s.get("minHours", 0)), s["text"]]))
    lines += ["O\t" + o for o in t["observations"]]
    lines += ["A\t" + a for a in t["assertions"]]
    lines.append("R\t" + t["risk"])
    return "\n".join(lines)


def conflicts_between(catalog: dict, ids: list[str]) -> list[tuple[str, str]]:
    """Pairs of the given tests that must not share a session (symmetric)."""
    by = {t["id"]: t for t in catalog["tests"]}
    out = []
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            if b in by[a]["conflicts"] or a in by[b]["conflicts"]:
                out.append((a, b))
    return out


def embed(source: Path = SOURCE) -> Path:
    """Rewrites testcatalog_data.py from the repository's catalog.json."""
    raw = source.read_text(encoding="utf-8")
    load(raw)   # never embed an invalid catalog
    target = Path(__file__).with_name("testcatalog_data.py")
    target.write_text(
        '"""Exact text of docs/audit/tests/catalog.json (generated by'
        ' `python -m auction_forever.testcatalog --embed`; do not edit)."""\n'
        f"CATALOG_JSON = {raw!r}\n", encoding="utf-8")
    return target


if __name__ == "__main__":  # pragma: no cover
    import sys
    if "--embed" in sys.argv:
        print(embed())
    else:
        c = load()
        print(f"catalog {c['catalogVersion']} sha256 {c['sha256']}: {len(c['tests'])} tests")
