"""Read the scans saved by the Auction Forever Scanner addon.

The only copy: addon/reader/scan_reader.py loads this file (the addon tests
and the command line use it from there).

The game writes the addon's data to
``<WoW>/_forever_/WTF/Account/<ACCOUNT>/SavedVariables/AuctionForeverScanner.lua``
when the player reloads the UI, logs out or exits. That file is plain Lua:

    AuctionForeverScannerDB = {
        ["formatVersion"] = 1,
        ["rowFormat"] = "itemID;itemString;count;...",
        ["scans"] = { { ["id"] = "...", ["auctions"] = { "row", ... }, ... }, ... },
        ...
    }

This module has no dependencies so the desktop app can import it as is.
See addon/README.md for the meaning of every field.

Usage::

    from scan_reader import load_scans
    for scan in load_scans(path):
        if scan.is_complete and scan.auctions is not None:
            for auction in scan.auctions:
                print(auction.item_id, auction.buyout)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator, Optional

SUPPORTED_FORMAT_VERSION = 2
# Layouts this reader understands: 1 = one string per row (scan.auctions),
# 2 = rows packed in strings joined by newlines (scan.auctionChunks, addon
# 1.3.0+: the game could not load version 1 files of two full scans).
READABLE_FORMAT_VERSIONS = (1, 2)
VARIABLE_NAME = "AuctionForeverScannerDB"
TIME_LEFT_NAMES = {0: "short", 1: "medium", 2: "long", 3: "very_long"}


class LuaParseError(ValueError):
    """The SavedVariables file is not valid Lua table data."""


# --------------------------------------------------------------------------
# Minimal parser for the Lua subset that WoW writes to SavedVariables files:
# assignments of nil, booleans, numbers, strings and nested tables.
# --------------------------------------------------------------------------

_TOKEN_RE = re.compile(
    r"""
    (?P<ws>\s+)
  | (?P<comment>--\[(?P<eq>=*)\[.*?\](?P=eq)\]|--[^\n]*)
  | (?P<number>-?(?:0[xX][0-9a-fA-F]+|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?))
  | (?P<string>"[^"\\\n]*(?:\\.[^"\\\n]*)*"|'[^'\\\n]*(?:\\.[^'\\\n]*)*')
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<punct>[{}\[\]=,;])
    """,
    re.VERBOSE | re.DOTALL,
)

_ESCAPES = {
    "n": "\n", "t": "\t", "r": "\r", "a": "\a", "b": "\b",
    "f": "\f", "v": "\v", "\\": "\\", '"': '"', "'": "'", "\n": "\n",
}


_ESCAPE_RE = re.compile(r"\\(\d{1,3}|.)", re.DOTALL)


def _escape(match: re.Match) -> str:
    code = match.group(1)
    return chr(int(code)) if code.isdigit() else _ESCAPES.get(code, code)


def _unescape(body: str) -> str:
    # One regular expression pass, and none for the many strings without a
    # backslash (character by character took about half of reading a file).
    # The scanner's row chunks hold only "\n" escapes (rows joined by
    # newlines): those are replaced in one step. Any backslash left after it
    # (another escape, or "\\" before an n) takes the general pass.
    if "\\" not in body:
        text = body
    else:
        text = body.replace("\\n", "\n")
        if "\\" in text:
            text = _ESCAPE_RE.sub(_escape, body)
    # WoW strings are UTF-8 bytes; \ddd escapes produce single bytes.
    try:
        return text.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text


# A run of plain strings in a table, as the game writes the rows of a scan:
#     "row", -- [1]
#     "row", -- [2]
# Hundreds of thousands of them make nearly all of a scanner file, so a run
# is read in one step ("strings" token: the list of their texts) instead of
# five tokens per row. Strings with a backslash and the last value of a
# table without its comma are left to the general tokens.
_STRING_ITEM = r"""\s*"([^"\\\n]*)"\s*,(?:[ \t]*--(?!\[=*\[)[^\n]*)?"""
_STRING_ITEM_RE = re.compile(_STRING_ITEM)
_STRING_RUN_RE = re.compile(f"(?:{_STRING_ITEM.replace('(', '(?:', 1)})+")
_RUN_AFTER = ("{", ",", ";")


def _decode(body: str) -> str:
    """A string without escapes as text (see _unescape)."""
    if body.isascii():
        return body
    try:
        return body.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return body


def _tokenize(text: str) -> list[tuple[str, Any]]:
    tokens: list[tuple[str, Any]] = []
    pos = 0
    size = len(text)
    match_token, match_run = _TOKEN_RE.match, _STRING_RUN_RE.match
    after = ""  # the last token when a run of strings may follow it
    while pos < size:
        if after:
            run = match_run(text, pos)
            if run:
                end = run.end()
                bodies = _STRING_ITEM_RE.findall(text, pos, end)
                tokens.append(("strings", bodies if text.isascii()
                               else [_decode(b) for b in bodies]))
                pos = end
                continue  # the run ended with a comma: another may follow
        match = match_token(text, pos)
        if not match:
            raise LuaParseError(f"unexpected character {text[pos]!r} at offset {pos}")
        pos = match.end()
        kind = match.lastgroup
        if kind in ("ws", "comment", "eq"):
            continue
        value = match.group(kind)
        tokens.append((kind, value))
        after = value if kind == "punct" and value in _RUN_AFTER else ""
    return tokens


class PartialDict(dict):
    """A table the file ends inside of (salvage mode): its content is cut."""


class PartialList(list):
    """A table the file ends inside of (salvage mode): its content is cut."""


def is_partial(value: Any) -> bool:
    return isinstance(value, (PartialDict, PartialList))


class _Parser:
    def __init__(self, tokens: list[tuple[str, str]], salvage: bool = False):
        self.tokens = tokens
        self.pos = 0
        # PR 5 (A5-16): salvage = a cut file (a crash while the game wrote
        # it) gives the tables it ends inside of as Partial*, with only their
        # complete entries; cut = whether that happened
        self.salvage = salvage
        self.cut = False

    def peek(self) -> Optional[tuple[str, str]]:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def take(self, value: Optional[str] = None) -> tuple[str, str]:
        token = self.peek()
        if token is None or (value is not None and token[1] != value):
            raise LuaParseError(f"expected {value!r}, got {token!r}")
        self.pos += 1
        return token

    def assignments(self) -> dict[str, Any]:
        result = {}
        while self.peek() is not None:
            kind, name = self.take()
            if kind != "name":
                raise LuaParseError(f"expected a variable name, got {name!r}")
            try:
                self.take("=")
                result[name] = self.value()
            except LuaParseError:
                if not (self.salvage and self.peek() is None):
                    raise
                self.cut = True
                break
            if self.peek() and self.peek()[1] == ";":
                self.take()
        return result

    def value(self) -> Any:
        kind, text = self.take()
        if kind == "number":
            number = float.fromhex(text) if "x" in text.lower() else float(text)
            return int(number) if number.is_integer() and "." not in text and "e" not in text.lower() else number
        if kind == "string":
            return _unescape(text[1:-1])
        if kind == "name":
            if text == "true":
                return True
            if text == "false":
                return False
            if text == "nil":
                return None
            raise LuaParseError(f"unexpected name {text!r}")
        if text == "{":
            return self.table()
        raise LuaParseError(f"unexpected token {text!r}")

    def table(self) -> Any:
        array: list[Any] = []
        mapping: dict[Any, Any] = {}
        partial = False
        while True:
            token = self.peek()
            if token is None:
                if not self.salvage:
                    raise LuaParseError("unterminated table")
                self.cut = partial = True
                break
            if token[0] == "strings":   # a run of positional strings (_tokenize)
                array.extend(token[1])
                self.pos += 1
                continue
            if token[1] == "}":
                self.take()
                break
            try:
                if token[1] == "[":
                    self.take()
                    key = self.value()
                    self.take("]")
                    self.take("=")
                    value = self.value()
                    if is_partial(value) and is_partial(key):
                        raise LuaParseError("cut key")
                    mapping[key] = value
                elif token[0] == "name" and self.pos + 1 < len(self.tokens) and self.tokens[self.pos + 1][1] == "=":
                    self.take()
                    self.take("=")
                    mapping[token[1]] = self.value()
                else:
                    array.append(self.value())
            except LuaParseError:
                if not (self.salvage and self.peek() is None):
                    raise
                self.cut = partial = True   # the entry the file ends in is left out
                break
            if self.peek() and self.peek()[1] in (",", ";"):
                self.take()
        # Merge explicit integer keys [1], [2], ... with positional values.
        for index, item in enumerate(array, start=1):
            mapping[index] = item
        if mapping and all(isinstance(k, int) for k in mapping) and set(mapping) == set(range(1, len(mapping) + 1)):
            out: Any = [mapping[i] for i in range(1, len(mapping) + 1)]
        elif not mapping:
            out = []
        else:
            out = mapping
        if partial:
            return PartialList(out) if isinstance(out, list) else PartialDict(out)
        return out


def parse_saved_variables(text: str) -> dict[str, Any]:
    """Parses a SavedVariables file into {variable name: value}."""
    return _Parser(_tokenize(text)).assignments()


def salvage_saved_variables(text: str) -> tuple[dict[str, Any], bool]:
    """PR 5 (A5-16): reads what a cut SavedVariables file still holds (the
    game crashed while writing it). The text is read up to where it stops
    making sense; every table the file ends inside of comes back as a
    PartialDict / PartialList with only its complete entries (is_partial).
    Returns (variables, cut)."""
    try:
        tokens = _tokenize(text)
    except LuaParseError as exc:
        at = int(str(exc).rsplit(" ", 1)[-1]) if str(exc)[-1:].isdigit() else len(text)
        tokens = _tokenize(text[:at])
    parser = _Parser(tokens, salvage=True)
    return parser.assignments(), parser.cut


# --------------------------------------------------------------------------
# Scan objects
# --------------------------------------------------------------------------

@dataclass
class Auction:
    item_id: int
    item_string: str      # e.g. "item:2589:0:0:0:0:0:0:0:..." (has suffix / bonus IDs)
    count: int            # stack size
    min_bid: int          # copper, whole stack
    min_increment: int    # copper
    buyout: int           # copper, whole stack; 0 = bid only
    bid_amount: int       # copper, current bid; 0 = no bids
    time_left: Optional[int]  # 0 short, 1 medium, 2 long, 3 very long
    quality: Optional[int]
    level: Optional[int]
    owner: str            # "" when the game hides it
    sale_status: int

    @property
    def unit_buyout(self) -> Optional[float]:
        if not self.buyout or not self.count:
            return None
        return self.buyout / self.count


@dataclass
class Scan:
    id: str
    status: str               # complete, failed, aborted
    region: str               # us, eu, kr, tw, cn
    realm: str
    house: str                # Alliance, Horde, Blackwater
    house_source: str         # auctioneer, manual, player
    character: str
    player_faction: str
    started_at: int           # Unix time (seconds, UTC)
    finished_at: Optional[int]
    auction_count: int
    missing_info_count: int
    addon_version: str
    reason: Optional[str] = None
    auctions: Optional[list[Auction]] = field(default=None, repr=False)
    # PR 5 (A5-12, A5-16): rows that could not be read (skipped, not fatal),
    # and whether the addon dropped the rows to keep its last full scans
    bad_rows: int = 0
    rows_dropped: bool = False
    # review P0-14: the place of each auction in the file's row list (a bad row
    # leaves a gap, so a later copy can fill it), how many rows the file held,
    # and whether the file was cut inside this scan (then the count is unknown)
    row_nos: Optional[list[int]] = field(default=None, repr=False)
    rows_in_file: Optional[int] = None      # rows the scan has (auctionCount)
    rows_cut: bool = False
    rows_placed: bool = True                # every row's place is certain
    rows_lost: int = 0                      # rows in missing / unreadable chunks

    @property
    def damaged(self) -> bool:
        """Something of this scan could not be read from the file."""
        return bool(self.bad_rows or self.rows_cut or self.rows_lost or not self.rows_placed)

    @property
    def is_complete(self) -> bool:
        return self.status == "complete"


def _int_or_none(text: str) -> Optional[int]:
    return int(text) if text not in ("", None) else None


def _money(text: str) -> int:
    # whole copper as the game writes it; "1.5e+06" and the like the long way
    return int(text) if text.isdigit() else int(float(text))


def parse_row(row: str) -> Auction:
    parts = row.split(";")
    if len(parts) != 12:
        raise ValueError(f"expected 12 fields, got {len(parts)}: {row!r}")
    (item_id, item_string, count, min_bid, min_increment, buyout, bid_amount, time_left,
     quality, level, owner, sale_status) = parts
    return Auction(
        int(item_id), item_string, int(count), _money(min_bid), _money(min_increment),
        _money(buyout), _money(bid_amount),
        int(time_left) if time_left else None,
        int(quality) if quality else None,
        int(level) if level else None,
        owner, int(sale_status or 0))


CHUNK_ROWS = 500   # Scanner Core.lua ns.CHUNK_ROWS: rows per packed string (format 2)


@dataclass
class _Rows:
    """The rows of a scan table with their place in the scan (review P0-14)."""
    rows: list            # (row_no, raw row) in order
    expected: Optional[int]   # rows the scan has (auctionCount), None: unknown
    placed: bool          # every row_no is certain
    lost: int             # rows in chunks that are missing or not a string


def _slots(table: Any) -> Optional[dict[int, Any]]:
    """A Lua array as {1-based index: value}: a list, or a dict when it has holes."""
    if isinstance(table, list):
        return {i + 1: v for i, v in enumerate(table)}
    if isinstance(table, dict):
        return {k: v for k, v in table.items() if isinstance(k, int)}
    return None


def _count(data: dict[str, Any]) -> Optional[int]:
    n = data.get("auctionCount")
    return n if isinstance(n, int) and not isinstance(n, bool) and n >= 0 else None


def _rows_of(data: dict[str, Any]) -> Optional[_Rows]:
    """The rows of a scan table: packed chunks (format 2) or one string per row
    (format 1). None when the scan has no rows.

    Review P0-14: each row keeps its place in the scan. In format 2 the
    scanner packs CHUNK_ROWS rows per string, so chunk i (1-based) holds rows
    (i-1)*CHUNK_ROWS onwards: a missing or unreadable chunk leaves a gap and
    the rows of the other chunks keep their places. auctionCount (the rows
    the scanner kept, Scanner.lua Finish) is the number expected. When the
    places cannot be told for sure (a chunk of the wrong size, a chunk past
    the count, more rows than the count) placed is False: the rows are then
    kept only as evidence, never stored as the scan's rows."""
    count = _count(data)
    chunks = data.get("auctionChunks")
    if chunks is not None:
        slots = _slots(chunks)
        if slots is None:
            return _Rows([], count, False, 0)
        n = -(-count // CHUNK_ROWS) if count is not None else max(slots, default=0)
        rows: list = []
        placed, lost = True, 0
        if any(i < 1 or i > n for i in slots) or (isinstance(chunks, dict)
                                                  and len(slots) != len(chunks)):
            placed = False
        for i in range(1, n + 1):
            size = CHUNK_ROWS if count is None or i < n else count - (n - 1) * CHUNK_ROWS
            chunk = slots.get(i)
            if not isinstance(chunk, str):
                lost += size if count is not None else 0
                if count is None:
                    placed = False      # the size of a lost chunk is unknown
                continue
            lines = [row for row in chunk.split("\n") if row]
            if count is not None and len(lines) != size or count is None and i < n \
                    and len(lines) != CHUNK_ROWS:
                placed = False
            base = (i - 1) * CHUNK_ROWS
            rows += [(base + j, row) for j, row in enumerate(lines)]
        expected = count if count is not None else (len(rows) if placed and not lost else None)
        return _Rows(rows, expected, placed, lost)
    table = data.get("auctions")
    slots = _slots(table)
    if slots is None:
        return None
    rows = [(i - 1, slots[i]) for i in sorted(slots) if i >= 1]
    placed = len(rows) == len(slots) and (count is None or len(rows) <= count)
    expected = max(count, len(rows)) if count is not None else \
        (max(slots, default=0) if slots else 0)
    return _Rows(rows, expected, placed, 0)


def _scan_from_table(data: dict[str, Any], with_rows: bool = True) -> Scan:
    """with_rows=False leaves the auctions out (None): for a scan that is
    stored already, reading its rows again would be wasted time."""
    # the rows are always placed and counted (cheap), so a damaged copy is told
    # even for a scan stored already (review P0-14: it never becomes a good copy);
    # they are parsed only when wanted
    found = _rows_of(data)
    auctions = None
    row_nos = None
    bad = 0
    if found is not None and with_rows:
        auctions, row_nos = [], []
        for no, r in found.rows:
            try:
                auctions.append(parse_row(r))
                row_nos.append(no)
            except (ValueError, TypeError, AttributeError):
                bad += 1    # one bad row no longer rejects the whole file (A5-16)
    elif found is not None:
        bad = sum(1 for _no, r in found.rows if not isinstance(r, str) or r.count(";") != 11)
    cut = is_partial(data) or is_partial(data.get("auctionChunks")) \
        or is_partial(data.get("auctions"))
    return Scan(
        id=str(data.get("id", "")),
        status=data.get("status", ""),
        region=data.get("region", ""),
        realm=data.get("realm", ""),
        house=data.get("house", ""),
        house_source=data.get("houseSource", ""),
        character=data.get("character", ""),
        player_faction=data.get("playerFaction", ""),
        started_at=int(data.get("startedAt", 0)),
        finished_at=data.get("finishedAt"),
        auction_count=int(data.get("auctionCount", 0)),
        missing_info_count=int(data.get("missingInfoCount", 0)),
        addon_version=data.get("addonVersion", ""),
        reason=data.get("reason"),
        auctions=auctions,
        bad_rows=bad,
        rows_dropped=bool(data.get("rowsDropped")),
        row_nos=row_nos,
        rows_in_file=None if found is None else found.expected,
        rows_cut=bool(cut),
        rows_placed=True if found is None else found.placed,
        rows_lost=0 if found is None else found.lost,
    )


def load_scans_from_text(text: str) -> list[Scan]:
    variables = parse_saved_variables(text)
    db = variables.get(VARIABLE_NAME)
    if not isinstance(db, dict):
        return []
    version = db.get("formatVersion")
    if version not in READABLE_FORMAT_VERSIONS:
        raise ValueError(f"unsupported formatVersion {version!r}")
    scans = db.get("scans") or []
    return [_scan_from_table(s) for s in scans if isinstance(s, dict)]


def load_scans(path: str | Path) -> list[Scan]:
    """Returns every scan in the file, newest first."""
    # Latin-1 maps every byte to one character; strings are turned back into
    # UTF-8 text after their escapes are decoded.
    return load_scans_from_text(Path(path).read_bytes().decode("latin-1"))


@dataclass
class MailResult:
    """One auction house mail recorded by the addon (real result of an auction)."""

    mail_key: str             # stable de-duplication key, unique per realm + character
    outcome: str              # sold, expired, cancelled, outbid, won
    received_at: int          # Unix time the mail arrived (estimated, +- seconds)
    recorded_at: Optional[int]
    region: str
    realm: str
    character: str
    player_faction: str
    house: str                # Alliance, Horde, Blackwater
    sender: str
    subject: str
    item_id: Optional[int]    # None when the game had no link for it
    item_name: str
    item_link: Optional[str]
    quantity: Optional[int]
    money: int                # copper in the mail
    bid: Optional[int] = None       # invoices (sold, won): whole stack, copper
    buyout: Optional[int] = None
    deposit: Optional[int] = None
    cut: Optional[int] = None
    other_player: Optional[str] = None  # buyer (sold) or seller (won)

    @property
    def gross(self) -> Optional[int]:
        """Sale or purchase price of the whole stack (sold and won only)."""
        if self.outcome not in ("sold", "won"):
            return None
        # The bid is what the buyer paid. On WoW Forever the "buyout" field of
        # a commodity invoice holds the unit count, not the price.
        return self.bid or self.buyout or None

    @property
    def net(self) -> Optional[int]:
        """Gold earned by a sale: price minus the cut (the deposit is refunded).
        From the invoice, so a mail whose gold was already taken (money 0)
        still gives the right amount."""
        if self.outcome != "sold":
            return None
        gross = self.gross
        if gross and self.cut is not None:
            return gross - self.cut
        return self.money - (self.deposit or 0)

    @property
    def unit_price(self) -> Optional[float]:
        gross = self.gross
        if gross is None or not self.quantity:
            return None
        return gross / self.quantity


def _mail_from_table(data: dict[str, Any]) -> MailResult:
    return MailResult(
        mail_key=str(data.get("mailKey", "")),
        outcome=data.get("outcome", ""),
        received_at=int(data.get("receivedAt", 0)),
        recorded_at=data.get("recordedAt"),
        region=data.get("region", ""),
        realm=data.get("realm", ""),
        character=data.get("character", ""),
        player_faction=data.get("playerFaction", ""),
        house=data.get("house", ""),
        sender=data.get("sender", ""),
        subject=data.get("subject", ""),
        item_id=data.get("itemID"),
        item_name=data.get("itemName", ""),
        item_link=data.get("itemLink"),
        quantity=data.get("quantity"),
        money=int(data.get("money", 0)),
        bid=data.get("bid"),
        buyout=data.get("buyout"),
        deposit=data.get("deposit"),
        cut=data.get("cut"),
        other_player=data.get("otherPlayer"),
    )


def load_mail_results_from_text(text: str) -> list[MailResult]:
    db = parse_saved_variables(text).get(VARIABLE_NAME)
    if not isinstance(db, dict):
        return []
    records = db.get("mailResults") or []
    return [_mail_from_table(r) for r in records if isinstance(r, dict)]


def load_mail_results(path: str | Path) -> list[MailResult]:
    """Returns every recorded auction house mail in the file, newest first."""
    return load_mail_results_from_text(Path(path).read_bytes().decode("latin-1"))


def find_saved_variables(wow_folder: str | Path) -> Iterator[Path]:
    """Yields every AuctionForeverScanner.lua under <WoW>/_forever_/WTF/Account."""
    accounts = Path(wow_folder) / "_forever_" / "WTF" / "Account"
    yield from sorted(accounts.glob("*/SavedVariables/AuctionForeverScanner.lua"))


def main(paths: list[str]) -> None:
    """Prints a summary of each file (python scan_reader.py <file> ...)."""
    for file_path in paths:
        for scan in load_scans(file_path):
            rows = "summary only" if scan.auctions is None else f"{len(scan.auctions)} rows"
            print(f"{scan.id}: {scan.status}, {scan.house}, {scan.auction_count} auctions ({rows})")
        for mail in load_mail_results(file_path):
            print(f"mail {mail.outcome}: {mail.item_name} x{mail.quantity} gross={mail.gross} net={mail.net}")


if __name__ == "__main__":
    import sys

    main(sys.argv[1:])
