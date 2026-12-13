"""Checks a Lua data file before the app replaces the one the game loads.

The game loads Price Broker Forever's Data.lua as one Lua 5.1 chunk. Lua
refuses a chunk whose main function has more than 262,143 different constants
(strings, numbers, true/false/nil), or that does not parse; the game then
starts the addon with no app data at all. `check` reads the text the app is
about to write, without running it, and says what is wrong, so the app can
keep the file already on disk instead (Phase 0 PR 3, docs/audit/10 §3).

The count is the one Lua's compiler makes for a data file (a table
constructor of literals): every different string (field names and global
names included), every different number (a minus sign before a number is
part of it), and true, false and nil. Two spellings of the same string
("a" and 'a') count twice here: the count can only be too high, never too
low. Code with functions, loops or locals is not what this checks.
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

_OPEN = {"(": ")", "{": "}", "[": "]"}
_CLOSE = {")", "}", "]"}
# After one of these a minus sign starts a negative number, not a subtraction.
_BEFORE_VALUE = {"=", ",", "{", "(", "[", ";", None}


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


def check(text: str, limit: int | None = None) -> Result:
    """Parses `text` as a Lua data file: tokens, strings closed, brackets
    balanced, nesting depth, and the number of different constants. The
    result's problem is empty when Lua would load it."""
    limit = MAX_CONSTANTS if limit is None else limit
    constants: set = set()
    stack: list[tuple[str, int]] = []
    line = 1
    pos = 0
    prev: str | None = None   # last punctuation token (None at the start / after a value)
    minus = False
    size = len(text)
    match = _TOKEN.match
    while pos < size:
        m = match(text, pos)
        if m is None:
            snippet = text[pos:pos + 20].split("\n", 1)[0]
            return Result(len(constants), f"Line {line}: Lua cannot read {snippet!r}"
                          " (an unclosed string or a character Lua does not know).")
        kind = m.lastgroup
        if kind in ("lce", "lse"):
            kind = "lcomment" if m.group("lcomment") else "lstring"
        token = m.group(0)
        pos = m.end()
        if kind in ("space", "comment", "lcomment"):
            line += token.count("\n")
            continue
        if kind == "number":
            constants.add(("n", -_number(token) if minus else _number(token)))
            minus = False
            prev = "value"
        elif kind in ("string", "lstring"):
            constants.add(("s", token[1:-1] if kind == "string" else token))
            line += token.count("\n")
            prev = "value"
        elif kind == "name":
            if token in ("true", "false", "nil"):
                constants.add(("k", token))
            elif token not in KEYWORDS:
                constants.add(("s", token))
            prev = "value"
        else:  # punctuation
            if minus:
                constants.add(("n", 0.0))  # "- name": no folding; count it conservatively
                minus = False
            if token == "-" and prev in _BEFORE_VALUE:
                minus = True
                continue
            if token in _OPEN:
                stack.append((token, line))
                if len(stack) > MAX_DEPTH:
                    return Result(len(constants), f"Line {line}: more than {MAX_DEPTH}"
                                  " nested levels (Lua refuses the file).")
            elif token in _CLOSE:
                if not stack or _OPEN[stack[-1][0]] != token:
                    return Result(len(constants), f"Line {line}: {token!r} closes nothing"
                                  " (brackets do not match).")
                stack.pop()
            prev = token
    if stack:
        opener, at = stack[-1]
        return Result(len(constants), f"Line {at}: {opener!r} is never closed.")
    if len(constants) > limit:
        return Result(len(constants), f"The file has {len(constants):,} different values;"
                      f" the game refuses more than {limit:,} in one file.")
    return Result(len(constants))
