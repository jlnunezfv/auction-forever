"""Checks a Lua data file before the app replaces the one the game loads.

The game loads Price Broker Forever's Data.lua as one Lua 5.1 chunk. Lua
refuses a chunk that does not compile, or whose main function has more than
262,143 different constants (strings, numbers, true/false/nil); the game then
starts the addon with no app data at all. `check` reads the text the app is
about to write, without running it, so the app can keep the file already on
disk instead (Phase 0 PR 3, docs/audit/10 §3).

What it guarantees: the text is a data file in a strict subset of Lua 5.1 -
assignments `Name = value` where a value is nil, true, false, a number (a
minus sign allowed), a string or a table constructor of such values (fields
`[value] = value`, `Name = value` or `value`, separated by `,` or `;`), with
at most 150 nested tables and at most 262,143 different values. Every text in
that subset compiles in Lua 5.1, so a file that passes loads unless the game
runs out of memory. Anything outside the subset is refused, even when Lua
would accept it (a function, an expression, a local): the app never writes
those. The check does not run Lua (the app ships no Lua compiler).

The count is the one Lua's compiler makes for such a file: every different
string (field names and global names included), every different number (a
minus sign before a number is part of it), and true, false and nil. Two
spellings of the same string ("a" and 'a') count twice here: the count can
only be too high, never too low.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Lua 5.1: MAXARG_Bx = 2^18 - 1 ("constant table overflow" above it).
MAX_CONSTANTS = 262_143
# Lua 5.1: LUAI_MAXCCALLS = 200 nested levels (C stack overflow above it).
MAX_DEPTH = 150

KEYWORDS = {"and", "break", "do", "else", "elseif", "end", "false", "for", "function",
            "if", "in", "local", "nil", "not", "or", "repeat", "return", "then", "true",
            "until", "while"}

_TOKEN = re.compile(r"""
    (?P<space>\s+)
  | (?P<lcomment>--\[(?P<lce>=*)\[.*?\](?P=lce)\])
  | (?P<comment>--[^\n]*)
  | (?P<lstring>\[(?P<lse>=*)\[.*?\](?P=lse)\])
  | (?P<string>"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')
  | (?P<number>0[xX][0-9a-fA-F]+|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)
  | (?P<name>[A-Za-z_][A-Za-z_0-9]*)
  | (?P<punct>\.\.\.|\.\.|==|~=|<=|>=|[-+*/%^\#<>=(){}\[\];:,.])
""", re.VERBOSE | re.DOTALL)



@dataclass
class Result:
    constants: int
    problem: str = ""

    @property
    def ok(self) -> bool:
        return not self.problem


def _number(text: str) -> float:
    if text[:2].lower() == "0x":
        return float(int(text, 16))
    return float(text)


class _Refused(Exception):
    pass


def _tokens(text: str):
    """(kind, value, line) of every token: kind is "number", "string",
    "name", "keyword" or the punctuation itself."""
    line = 1
    pos = 0
    size = len(text)
    match = _TOKEN.match
    while pos < size:
        m = match(text, pos)
        if m is None:
            snippet = text[pos:pos + 20].split("\n", 1)[0]
            raise _Refused(f"Line {line}: Lua cannot read {snippet!r}"
                           " (an unclosed string or a character Lua does not know).")
        kind = m.lastgroup
        token = m.group(0)
        pos = m.end()
        if kind in ("space", "comment", "lcomment"):
            line += token.count("\n")
            continue
        if kind == "number":
            yield "number", _number(token), line
        elif kind == "string":
            yield "string", token[1:-1], line
        elif kind == "lstring":
            yield "string", token, line
            line += token.count("\n")
        elif kind == "name":
            yield ("keyword" if token in KEYWORDS else "name"), token, line
        else:
            yield token, token, line
    yield "end", "", line


class _Parser:
    def __init__(self, text: str):
        self.tokens = _tokens(text)
        self.constants: set = set()
        self.kind, self.value, self.line = next(self.tokens)

    def advance(self):
        self.kind, self.value, self.line = next(self.tokens)

    def refuse(self, wanted: str):
        shown = "the end of the file" if self.kind == "end" else repr(self.value)
        raise _Refused(f"Line {self.line}: {wanted} expected near {shown}.")

    def expect(self, kind: str):
        if self.kind != kind:
            self.refuse(repr(kind))
        self.advance()

    def chunk(self):
        while self.kind != "end":
            if self.kind != "name":
                self.refuse("a global name")
            self.constants.add(("s", self.value))
            self.advance()
            self.expect("=")
            self.expr(0)
            if self.kind == ";":
                self.advance()

    def expr(self, depth: int):
        kind = self.kind
        if kind == "number":
            self.constants.add(("n", self.value))
        elif kind == "string":
            self.constants.add(("s", self.value))
        elif kind == "keyword" and self.value in ("true", "false", "nil"):
            self.constants.add(("k", self.value))
        elif kind == "-":
            self.advance()
            if self.kind != "number":
                self.refuse("a number after '-'")
            self.constants.add(("n", -self.value))
        elif kind == "{":
            self.table(depth + 1)
            return
        else:
            self.refuse("a value")
        self.advance()

    def table(self, depth: int):
        if depth > MAX_DEPTH:
            raise _Refused(f"Line {self.line}: more than {MAX_DEPTH} nested levels"
                           " (Lua refuses the file).")
        opened = self.line
        self.advance()
        while self.kind != "}":
            if self.kind == "end":
                raise _Refused(f"Line {opened}: '{{' is never closed.")
            if self.kind == "[":
                self.advance()
                self.expr(depth)
                self.expect("]")
                self.expect("=")
                self.expr(depth)
            elif self.kind == "name":
                self.constants.add(("s", self.value))
                self.advance()
                self.expect("=")
                self.expr(depth)
            else:
                self.expr(depth)
            if self.kind in (",", ";"):
                self.advance()
            elif self.kind == "end":
                raise _Refused(f"Line {opened}: '{{' is never closed.")
            elif self.kind != "}":
                self.refuse("',' or '}'")
        self.advance()


def check(text: str, limit: int | None = None) -> Result:
    """Parses `text` as a Lua data file (see the module text for what that
    covers) and counts its different constants. The result's problem is
    empty when the file is in the subset and under the limit."""
    limit = MAX_CONSTANTS if limit is None else limit
    parser = None
    try:
        parser = _Parser(text)
        parser.chunk()
    except _Refused as exc:
        return Result(len(parser.constants) if parser else 0, str(exc))
    count = len(parser.constants)
    if count > limit:
        return Result(count, f"The file has {count:,} different values;"
                      f" the game refuses more than {limit:,} in one file.")
    return Result(count)
