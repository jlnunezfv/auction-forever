"""Disenchanting and vendor tables read from your own TradeSkillMaster install.

TradeSkillMaster (TSM) is "All Rights Reserved": none of its files or data
are copied into this project or shipped with the app. When you have TSM
installed, the app reads three of its data files from your AddOns folder, on
your computer, and keeps what it needs in history.db (tables
disenchant_rules, vendor_prices with source 'tsm' and tsm_not_disenchantable):

* LibTSMData/Destroy/Disenchant.lua, table DATA.Forever: for every
  disenchanting material, the item class (armor, weapon, profession), the
  quality and item level range of the items that give it, and the average
  number of units one item gives (amountOfMats, the chance already counted);
* LibTSMData/Item/VendorSell.lua, table VendorSell.Retail (the one TSM uses
  for WoW: Forever): what vendors ask for common crafting reagents;
* LibTSMData/Item/NonDisenchantable.lua, table NonDisenchantable.All: items
  that cannot be disenchanted although their class and quality could.

The files are parsed as text (no Lua is run). When TSM is not installed or
its layout changes, the tables stay as they were and the Crafting page says
so; the vendor prices the Price Broker Forever addon records in the game are
used either way (they win over TSM's).
"""

from __future__ import annotations

import logging
import re
import sqlite3
import time
from pathlib import Path

log = logging.getLogger(__name__)

FOLDER = "TradeSkillMaster"
DISENCHANT = ("LibTSMData", "Destroy", "Disenchant.lua")
VENDOR = ("LibTSMData", "Item", "VendorSell.lua")
NOT_DE = ("LibTSMData", "Item", "NonDisenchantable.lua")
DISENCHANT_TABLE = "DATA.Forever"
VENDOR_TABLE = "VendorSell.Retail"
NOT_DE_TABLE = "NonDisenchantable.All"
STATUS_KEY = "tsm_data_status"

# TSM's item class names -> WoW item class IDs.
CLASS_IDS = {"ARMOR": 4, "WEAPON": 2, "PROFESSION": 19}

_ITEM = re.compile(r'\[\s*"i:(\d+)"\s*\]\s*=\s*')
_RULE = re.compile(r"\{\s*class\s*=\s*[\w.]*ITEM_CLASSES\.(\w+)\s*,([^{}]*)\}")
_FIELD = re.compile(r"(\w+)\s*=\s*([-\d.]+)")


def folder(wow_addons_path: str, tsm_path: str = "") -> Path | None:
    """TSM's addon folder: the setting, else <AddOns>/TradeSkillMaster."""
    if tsm_path:
        return Path(tsm_path)
    if wow_addons_path:
        return Path(wow_addons_path) / FOLDER
    return None


def table_text(text: str, name: str) -> str | None:
    """The body of `name = { ... }` (top level of the file), or None."""
    m = re.search(r"^" + re.escape(name) + r"\s*=\s*\{", text, re.M)
    if not m:
        return None
    depth, start = 0, m.end() - 1
    i = start
    in_comment = False
    while i < len(text):
        c = text[i]
        if in_comment:
            if c == "\n":
                in_comment = False
        elif c == "-" and text.startswith("--", i):
            in_comment = True
        elif c == '"':
            end = text.find('"', i + 1)
            i = end if end > 0 else len(text)
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return text[start + 1:i]
        i += 1
    return None


def _strip_comments(text: str) -> str:
    return re.sub(r"--[^\n]*", "", text)


def parse_disenchant(text: str) -> list[tuple]:
    """(mat_item_id, item_class, quality, min_level, max_level, amount) rows."""
    body = table_text(text, DISENCHANT_TABLE)
    if body is None:
        return []
    body = _strip_comments(body)
    rows = []
    marks = list(_ITEM.finditer(body))
    for n, m in enumerate(marks):
        chunk = body[m.end():marks[n + 1].start() if n + 1 < len(marks) else len(body)]
        mat = int(m.group(1))
        for rule in _RULE.finditer(chunk):
            klass = CLASS_IDS.get(rule.group(1))
            fields = {k: float(v) for k, v in _FIELD.findall(rule.group(2))}
            if klass is None or not {"quality", "minItemLevel", "maxItemLevel",
                                     "amountOfMats"} <= fields.keys():
                continue
            rows.append((mat, klass, int(fields["quality"]), int(fields["minItemLevel"]),
                         int(fields["maxItemLevel"]), fields["amountOfMats"]))
    return rows


def parse_prices(text: str, name: str) -> dict[int, float]:
    """{item_id: value} of a `["i:123"] = 45,` table."""
    body = table_text(text, name)
    if body is None:
        return {}
    body = _strip_comments(body)
    return {int(i): float(v) for i, v in
            re.findall(r'\[\s*"i:(\d+)"\s*\]\s*=\s*([\d.]+)', body)}


def parse_flags(text: str, name: str) -> set[int]:
    body = table_text(text, name)
    if body is None:
        return set()
    body = _strip_comments(body)
    return {int(i) for i in re.findall(r'\[\s*"i:(\d+)"\s*\]\s*=\s*true', body)}


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def refresh(conn: sqlite3.Connection, wow_addons_path: str, tsm_path: str = "",
            force: bool = False) -> str:
    """Reads TSM's tables again when one of the files changed. Returns a line
    for the Log ("" when nothing changed)."""
    import json

    base = folder(wow_addons_path, tsm_path)
    status = {"checked_at": int(time.time()), "folder": str(base or "")}
    if base is None or not base.is_dir():
        status["problem"] = "TradeSkillMaster was not found" + (f" in {base}" if base else "")
        _save_status(conn, status)
        return ""
    paths = [base.joinpath(*p) for p in (DISENCHANT, VENDOR, NOT_DE)]
    stamp = "|".join(str(p.stat().st_mtime_ns) if p.exists() else "-" for p in paths)
    old = _load_status(conn)
    if not force and old.get("stamp") == stamp and not old.get("problem"):
        return ""
    texts = [_read(p) for p in paths]
    rules = parse_disenchant(texts[0] or "")
    vendor = parse_prices(texts[1] or "", VENDOR_TABLE)
    not_de = parse_flags(texts[2] or "", NOT_DE_TABLE)
    status.update(stamp=stamp, rules=len(rules), vendor=len(vendor), not_de=len(not_de),
                  read_at=int(time.time()))
    if not rules:
        status["problem"] = ("the disenchanting table (DATA.Forever in"
                             " LibTSMData/Destroy/Disenchant.lua) was not found")
    now = int(time.time())
    from .history import write_tx
    with write_tx(conn):
        if rules:
            conn.execute("DELETE FROM disenchant_rules WHERE source = 'tsm'")
            conn.executemany("INSERT OR REPLACE INTO disenchant_rules VALUES (?,?,?,?,?,?,'tsm')",
                             rules)
        if vendor:
            conn.execute("DELETE FROM vendor_prices WHERE source = 'tsm'")
            conn.executemany("INSERT INTO vendor_prices VALUES (?, 'tsm', ?, ?)",
                             [(i, p, now) for i, p in vendor.items()])
        if not_de:
            conn.execute("DELETE FROM tsm_not_disenchantable")
            conn.executemany("INSERT INTO tsm_not_disenchantable VALUES (?)",
                             [(i,) for i in sorted(not_de)])
        conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (STATUS_KEY, json.dumps(status)))
    return (f"TradeSkillMaster tables read: {len(rules)} disenchanting rules,"
            f" {len(vendor)} vendor prices, {len(not_de)} items that cannot be disenchanted.")


def _load_status(conn) -> dict:
    import json
    try:
        row = conn.execute("SELECT value FROM meta WHERE key = ?", (STATUS_KEY,)).fetchone()
        return json.loads(row[0]) if row else {}
    except (sqlite3.Error, ValueError):
        return {}


def _save_status(conn, status: dict) -> None:
    import json
    from .history import write_tx
    with write_tx(conn):
        conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (STATUS_KEY, json.dumps(status)))


def status_text(conn) -> str:
    s = _load_status(conn)
    if not s:
        return "TradeSkillMaster: not read yet."
    if s.get("problem") and not s.get("rules"):
        return f"TradeSkillMaster: {s['problem']}."
    return (f"TradeSkillMaster ({s.get('folder')}): {s.get('rules', 0)} disenchanting rules,"
            f" {s.get('vendor', 0)} vendor prices.")
