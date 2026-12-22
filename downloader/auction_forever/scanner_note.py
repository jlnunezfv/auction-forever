"""Tells the Auction Forever Scanner addon what the app already imported.

The addon's SavedVariables file (AuctionForeverScanner.lua) grows with every
scan and mailbox result, and the app reads and parses the whole file every
time it changes. The app must never edit that file (only the game writes it,
it overwrites it on logout, and the addon keeps mail keys stable in it), and
addons cannot read other files while the game runs. So, after every addon
check, the app writes a tiny separate addon, AuctionForeverScanner_Imported
(a .toc and Imported.lua in the AddOns folder), that defines the global table
AuctionForeverScanner_Imported:

    formatVersion = 1, writtenAt = unix time, prune = true,
    scans = { "<scan id>", ... },                 -- stored with every auction
    mails = { ["Character"] = { "<mailKey>", ... } },  -- mail results stored

The scanner lists it as an optional dependency, so WoW loads it first. When
the scanner loads (login or /reload) it frees what is listed: the auction rows
of those scans (their summary stays) and the details of those mail results
(a small record stays while the mail can still be in the mailbox, so that it
is not recorded twice; then it is removed). The next file the game writes is
smaller, and the app reads it faster. Settings > In-game scanner switches it
off (prune = false).

Only what the database really holds is listed, so nothing the app has not
stored is ever freed.
"""

from __future__ import annotations

import os
import re
import sqlite3
import tempfile
import time
from pathlib import Path

NOTE_ADDON = "AuctionForeverScanner_Imported"
SCANNER = "AuctionForeverScanner"
FORMAT_VERSION = 1
DEFAULT_INTERFACE = "16001"
# Scans listed: the addon keeps the rows of its 3 newest scans only, so the
# scans of the last weeks are plenty.
SCAN_DAYS = 30
MAX_SCANS = 500
# Mail keys listed (newest first). The addon keeps at most 5,000 results, and
# Lua refuses a file with more than 262,143 different constants.
MAX_MAIL_KEYS = 10_000


def addons_dir(addons_path: str, saved_path: str = "") -> Path | None:
    """The AddOns folder of the installation: the setting, else found from the
    SavedVariables setting (<_forever_>/WTF/... -> <_forever_>/Interface/AddOns)."""
    if addons_path:
        return Path(addons_path)
    if saved_path:
        p = Path(saved_path)
        for parent in (p, *p.parents):
            if parent.name.lower() == "wtf":
                return parent.parent / "Interface" / "AddOns"
    return None


def collect(conn: sqlite3.Connection, region: str, prune: bool = True,
            now: float | None = None) -> dict:
    now = int(time.time() if now is None else now)
    scans = [sid for (sid,) in conn.execute(
        "SELECT scan_id FROM addon_scans WHERE rows_stored > 0 AND region=?"
        " AND started_at >= ? ORDER BY started_at DESC LIMIT ?",
        (region, now - SCAN_DAYS * 86400, MAX_SCANS))]
    mails: dict[str, list[str]] = {}
    try:  # the mails stored (won mails too, 10G.4-B), and the second reads skipped
        rows = conn.execute(
            "SELECT character, mail_key FROM (SELECT character, mail_key, received_at"
            " FROM my_auction_results WHERE region=? UNION ALL SELECT character, mail_key,"
            " CAST(substr(mail_key, 1, instr(mail_key, ':') - 1) AS INTEGER)"
            " FROM my_mail_skipped WHERE region=? UNION ALL SELECT character, mail_key,"
            " received_at FROM my_won_mails WHERE region=?)"
            " WHERE mail_key IS NOT NULL AND mail_key != '' AND character IS NOT NULL"
            " ORDER BY received_at DESC LIMIT ?",
            (region, region, region, MAX_MAIL_KEYS)).fetchall()
    except sqlite3.OperationalError:
        rows = conn.execute(
            "SELECT character, mail_key FROM my_auction_results WHERE region=?"
            " AND mail_key IS NOT NULL AND mail_key != '' AND character IS NOT NULL"
            " ORDER BY received_at DESC LIMIT ?", (region, MAX_MAIL_KEYS)).fetchall()
    for character, key in rows:
        mails.setdefault(character, []).append(key)
    return {"formatVersion": FORMAT_VERSION, "writtenAt": now, "prune": bool(prune),
            "scans": scans, "mails": mails}


def lua_string(text: str) -> str:
    """A Lua 5.1 string literal (control characters as \\ddd; other text as UTF-8)."""
    out = []
    for ch in str(text):
        if ch in "\\\"":
            out.append("\\" + ch)
        elif ord(ch) < 32 or ord(ch) == 127:
            out.append(f"\\{ord(ch):03d}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def to_lua(data: dict) -> str:
    lines = [
        "-- Written by the Auction Forever desktop app for Auction Forever Scanner:",
        "-- what the app already imported, so the addon can free it. Do not edit.",
        f"{NOTE_ADDON} = {{",
        f"  formatVersion = {int(data['formatVersion'])},",
        f"  writtenAt = {int(data['writtenAt'])},",
        f"  prune = {'true' if data['prune'] else 'false'},",
        "  scans = {",
    ]
    lines += [f"    {lua_string(s)}," for s in data["scans"]]
    lines.append("  },")
    lines.append("  mails = {")
    for character in sorted(data["mails"]):
        lines.append(f"    [{lua_string(character)}] = {{")
        lines += [f"      {lua_string(k)}," for k in data["mails"][character]]
        lines.append("    },")
    lines.append("  },")
    lines.append("}")
    return "\n".join(lines) + "\n"


def interface_of(addons: Path) -> str:
    """The scanner's `## Interface:`, so both always match the game."""
    try:
        text = (addons / SCANNER / f"{SCANNER}.toc").read_text(encoding="utf-8-sig",
                                                                errors="replace")
    except OSError:
        return DEFAULT_INTERFACE
    m = re.search(r"^##\s*Interface:\s*([\d, ]+?)\s*$", text, re.M)
    return m.group(1) if m else DEFAULT_INTERFACE


def toc_text(interface: str) -> str:
    return (f"## Interface: {interface}\n"
            "## Title: Auction Forever Scanner (imported by the app)\n"
            "## Notes: What the Auction Forever desktop app already imported, so the scanner"
            " can free it from its saved file. The app replaces this folder; do not edit it.\n"
            "## Author: Auction Forever\n"
            "## Version: 1\n"
            "\nImported.lua\n")


def _write_atomic(path: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


_WRITTEN_AT = re.compile(r"^  writtenAt = \d+,$", re.M)


def _same(old: str, new: str) -> bool:
    return _WRITTEN_AT.sub("", old) == _WRITTEN_AT.sub("", new)


def write(conn: sqlite3.Connection, region: str, addons_path: str, saved_path: str = "",
          prune: bool = True, now: float | None = None) -> str:
    """Writes the note when what it says changed. Returns a line for the Log
    ("" when nothing was written)."""
    from . import preview
    if preview.active():   # N-05: never written to the game in preview
        return ""
    addons = addons_dir(addons_path, saved_path)
    if addons is None or not (addons / SCANNER).is_dir():
        return ""  # the scanner is not installed there: nobody would read it
    data = collect(conn, region, prune, now)
    text = to_lua(data)
    folder = addons / NOTE_ADDON
    target = folder / "Imported.lua"
    try:
        if _same(target.read_text(encoding="utf-8"), text):
            return ""
    except OSError:
        pass
    folder.mkdir(exist_ok=True)
    _write_atomic(target, text)
    _write_atomic(folder / f"{NOTE_ADDON}.toc", toc_text(interface_of(addons)))
    mails = sum(len(v) for v in data["mails"].values())
    if not prune:
        return "In-game scanner: told the addon to keep everything (freeing imported data is off)."
    return (f"In-game scanner: told the addon it may free {len(data['scans'])} imported scan(s)"
            f" and {mails} mail result(s) (after the next /reload or login).")
