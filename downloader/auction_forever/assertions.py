"""10G.2-C: versioned technical assertions on the evidence of one Test Center
run (docs/audit/27 §17.2, §17.7; report docs/audit/32).

Each assertion of the catalog (``"assertions"`` of a test, and the ``A``
lines of the exact definition a run started with) is implemented here with
its own version. An assertion answers ``pass``, ``fail``, ``inconclusive``
or ``not_applicable``, with the reasons and the records it used.

Rules (review P0-100b, report 30 §14.1):

* Missing evidence never passes. A **negative** assertion ("nothing of X
  happened") establishes its **own** required coverage first: the steps
  whose capture windows must exist and be complete (every seq inside them
  stored, no buffer overflow, no lost control record, no capture callback
  error, the family captured by the game), the control records (step,
  step_done or the step's end), and the argument values it reads (never
  cut or of an unsupported type). If any of it is missing the answer is
  ``inconclusive``, with the missing parts listed. It never relies on
  ``testcenter.run_evidence()['no_capture_problem_detected']``.
* Positive evidence of the forbidden thing is a ``fail`` even when the
  coverage is incomplete (a post seen is a post).
* Abandoned or expired runs, deviations and contradictions are handled
  explicitly by each assertion; contradictions (conflicting records or
  definitions) make every assertion of the run inconclusive.
* An assertion that is named by the catalog but not implemented is
  ``inconclusive`` ("not implemented in engine <version>"): never a pass.

Nothing here posts, buys, changes a price or records a review.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from typing import Callable

from . import testcenter

ENGINE_VERSION = "10g2c-2"
STATUSES = ("pass", "fail", "inconclusive", "not_applicable")
POST_CALLS = ("PostItem", "PostCommodity", "ConfirmPostItem", "ConfirmPostCommodity")
# the events of each capture family (TestCenter.lua TC.FAMILIES); "ah" is the
# diagnostics trace's list (any event recorded in an ah window counts)
FAMILY_EVENTS = {
    "merchant": ("MERCHANT_SHOW", "MERCHANT_CLOSED", "MERCHANT_UPDATE"),
    "bags": ("BAG_UPDATE_DELAYED",),
    "mail": ("MAIL_SHOW", "MAIL_CLOSED", "MAIL_INBOX_UPDATE", "MAIL_SEND_SUCCESS", "MAIL_FAILED"),
    "spell": ("UNIT_SPELLCAST_SENT", "UNIT_SPELLCAST_START", "UNIT_SPELLCAST_SUCCEEDED",
              "UNIT_SPELLCAST_FAILED", "UNIT_SPELLCAST_INTERRUPTED", "UNIT_SPELLCAST_STOP"),
    "money": ("PLAYER_MONEY",),
}
STEP_ENDS = ("interrupted", "pause", "stop", "expired", "abandoned")


class Result(list):
    """Rows of one query, as a cursor would give them."""
    cols: list = []

    def fetchone(self):
        return self[0] if self else None

    def fetchall(self):
        return list(self)


def _key(sql: str, args) -> str:
    return json.dumps([" ".join(sql.split()), list(args)], ensure_ascii=False, default=str)


class Source:
    """Every database read of the engine goes through a Source (review
    P0-106): the live one reads the database and keeps each query with its
    exact rows (the package's ``raw/inputs.json``: provenance and scope are
    the query itself); a replay Source answers from such a log, so a package
    can be evaluated again without the database."""

    def __init__(self, conn: sqlite3.Connection | None = None, log: dict | None = None):
        self.conn = conn
        self.replay = log is not None
        self.log: dict = dict(log or {})

    def execute(self, sql: str, args=()) -> Result:
        key = _key(sql, args)
        if self.replay:
            if key not in self.log:
                raise LookupError("this query is not in the package's inputs")
            got = self.log[key]
        else:
            assert self.conn is not None
            try:
                cur = self.conn.execute(sql, tuple(args))
                got = {"cols": [d[0] for d in cur.description or []],
                       "rows": [list(r) for r in cur.fetchall()]}
            except sqlite3.OperationalError as exc:
                got = {"error": str(exc)}
            self.log[key] = got
        if "error" in got:
            raise sqlite3.OperationalError(got["error"])
        out = Result(tuple(r) for r in got["rows"])
        out.cols = list(got["cols"])
        return out

    def value(self, name: str, fn: Callable[[], object]):
        key = _key(name, ())
        if self.replay:
            if key not in self.log:
                raise LookupError(f"{name} is not in the package's inputs")
            return self.log[key]["value"]
        val = json.loads(json.dumps(fn(), default=str))
        self.log[key] = {"value": val}
        return val


@dataclass
class Rec:
    session: str
    seq: int
    kind: str
    at: int
    values: list
    flags: dict
    run_id: str

    def v(self, i: int) -> str | None:
        return str(self.values[i]) if len(self.values) > i and self.values[i] is not None \
            else None

    def cut(self, i: int) -> bool:
        return i in (self.flags.get("truncated") or []) \
            or str(i) in (self.flags.get("unsupported") or {})

    @property
    def ref(self) -> str:
        return f"{self.session}:{self.seq}"


@dataclass
class Ctx:
    conn: sqlite3.Connection | None
    region: str
    run_id: str
    install: str
    run: dict
    records: list[Rec]
    steps: list[dict]
    prereqs: list[dict]
    required: list[str]
    observations: list[str]
    evidence: dict
    sessions: list[str] = field(default_factory=list)
    src: Source = field(default_factory=Source)

    def of(self, kind: str, step: int | None = None) -> list[Rec]:
        return [r for r in self.records if r.kind == kind
                and (step is None or r.v(0) == str(step))]

    def stored(self, session: str, lo: int, hi: int) -> int:
        return self.src.execute("SELECT COUNT(*) FROM tc_event WHERE install=? AND session=?"
                                 " AND seq BETWEEN ? AND ?",
                                 (self.install, session, lo, hi)).fetchone()[0]

    def pos(self, r: Rec) -> tuple[int, int]:
        return (self.sessions.index(r.session), r.seq)


@dataclass(frozen=True)
class Assertion:
    id: str
    version: int
    kind: str            # positive / negative / structural
    claim: str           # what a pass means
    requires: str        # the evidence it needs (its coverage contract)
    fn: Callable[[Ctx], dict] | None = None


def result(status: str, reasons: list[str] | None = None, used: list[str] | None = None,
           coverage: dict | None = None) -> dict:
    assert status in STATUSES
    return {"status": status, "reasons": reasons or [], "evidence": used or [],
            "coverage": coverage or {"required": False}}


# -- the run's evidence ---------------------------------------------------------------

def parse_definition(raw: str) -> dict:
    """The exact definition text a run started with (testcatalog.pack)."""
    out: dict = {"steps": [], "prereqs": [], "observations": [], "assertions": []}
    for line in (raw or "").split("\n"):
        f = line.split("\t")
        if f[0] == "T" and len(f) >= 14:
            out["test"], out["version"], out["type"] = f[1], int(f[2]), f[3]
        elif f[0] == "S" and len(f) >= 8:
            out["steps"].append({"id": f[1], "reload": f[2],
                                 "capture": [c for c in f[3].split(",") if c],
                                 "wait": None if f[5] == "-" else f[5],
                                 "minHours": float(f[6] or 0)})
        elif f[0] == "P" and len(f) >= 10:
            out["prereqs"].append({"id": f[1], "origin": f[2], "check": f[3],
                                   "args": [a for a in f[4].split(",") if a],
                                   "required": f[5] == "1"})
        elif f[0] == "O" and len(f) >= 2:
            out["observations"].append(f[1])
        elif f[0] == "A" and len(f) >= 2:
            out["assertions"].append(f[1])
    return out


def context(conn: sqlite3.Connection | None, region: str, run_id: str,
            src: Source | None = None) -> Ctx | None:
    """The run's evidence, read through ``src`` (a live Source on ``conn``
    by default, or a replay of a package's inputs)."""
    src = src or Source(conn)
    res = src.execute("SELECT * FROM tc_run WHERE run_id=?", (run_id,))
    if not res:
        return None
    run = dict(zip(res.cols, res[0]))
    recs = [Rec(s, q, k, a, json.loads(v or "[]"), json.loads(f or "{}"), rid)
            for s, q, k, a, v, f, rid in src.execute(
                "SELECT session, seq, kind, at, values_json, flags_json, run_id FROM tc_event"
                " WHERE run_id=? ORDER BY session, seq", (run_id,))]
    first: dict[str, tuple] = {}
    for r in recs:
        first[r.session] = min(first.get(r.session, (r.at, r.seq)), (r.at, r.seq))
    sessions = sorted(first, key=lambda s: first[s])
    recs.sort(key=lambda r: (sessions.index(r.session), r.seq))
    d = src.execute("SELECT raw FROM tc_def WHERE test_sha=?",
                    (run["test_sha"] or "",)).fetchone()
    definition = parse_definition(d[0]) if d else {"steps": [], "prereqs": [],
                                                   "observations": [], "assertions": []}
    ev = src.value(f"testcenter.run_evidence {run_id}",
                   lambda: testcenter.run_evidence(conn, run_id) if conn is not None else {})
    assert isinstance(ev, dict)
    return Ctx(conn, region, run_id, run["install"], run, recs, definition["steps"],
               definition["prereqs"], definition["assertions"], definition["observations"],
               ev, sessions, src)


def required_assertions(ctx: Ctx) -> list[str]:
    """The assertions that decide this run: those of the exact definition it
    started with (never the catalog's current text)."""
    return list(ctx.required)


def _contradicted(ctx: Ctx) -> list[str]:
    return list(ctx.evidence["classes"].get("contradictions") or [])


def _run_end(ctx: Ctx) -> Rec | None:
    ends = [r for r in ctx.records if r.kind in ("stop", "expired", "abandoned")]
    return ends[0] if ends else None


def _span(ctx: Ctx) -> tuple[int, int] | None:
    """Wall time from the run's start to its end (None while it is open)."""
    end = _run_end(ctx)
    starts = ctx.of("run_start")
    if not starts or end is None:
        return None
    return starts[0].at, end.at


def _step_window(ctx: Ctx, n: int) -> tuple[Rec | None, Rec | None]:
    """The step record that entered step n and the record that ended it
    (its step_done, else the interruption, pause or end that followed)."""
    entered = [r for r in ctx.of("step", n) if r.v(3) == "running"] or ctx.of("step", n)
    if not entered:
        return None, None
    start = entered[0]
    done = [r for r in ctx.of("step_done", n) if ctx.pos(r) > ctx.pos(start)]
    if done:
        return start, done[0]
    later = [r for r in ctx.records if r.kind in STEP_ENDS and ctx.pos(r) > ctx.pos(start)]
    return start, (later[0] if later else None)


# record kinds that may stand between the start of an active interval and its
# capture_on (written by the same handler before UpdateCapture runs)
CONTROL = ("step", "step_done", "checkpoint", "load_kind", "continuation", "resume",
           "prereq", "prereq_check", "said", "deviation", "reload_seen", "session",
           "character_change", "trace_on", "restored", "restore_conflict", "capture_off",
           "observing", "save_requested", "mark", "screenshot")
DETAIL = ("ev", "call", "buy")


@dataclass
class Interval:
    """One stretch of a run during which a step that captures a family was
    active: from the record that made it run (step, resume, continuation)
    to the record that ended it (step_done, pause, interrupted, end, a
    continuation that did not continue) or the end of its session (a load)."""
    step: int
    session: str
    start: Rec
    end: Rec | None = None            # None: ended by the end of its session
    on: Rec | None = None             # the capture_on that covered it
    problems: list = field(default_factory=list)

    @property
    def label(self) -> str:
        hi = self.end.seq if self.end else "end of session"
        return f"step {self.step} {self.session}:{self.start.seq}-{hi}"


def _capability(rec: Rec, family: str, needs: tuple[str, ...]) -> list[str]:
    """What the capture_on record says the game could not capture of
    ``family``. Unknown and none are never enough; partial is enough only
    when the missing names are recorded and none of them is needed (an empty
    or absent list of names is not proof)."""
    parts = {p.split(":", 1)[1] for p in str(rec.v(2) or "").split()
             if p.split(":", 1)[0] == family and ":" in p}
    if "unknown" in parts:
        return [f"{rec.ref}: the game's capability for {family} is unknown"]
    if "none" in parts:
        return [f"{rec.ref}: the game offers none of the {family} hooks"]
    if "partial" not in parts:
        return []
    if len(rec.values) <= 3 or rec.values[3] is None:
        return [f"{rec.ref}: the game could not fully capture {family}:partial (the missing"
                " names are not recorded)"]
    absent = {p.split(":", 1)[1] for p in str(rec.v(3) or "").split()
              if p.split(":", 1)[0] == family and ":" in p}
    if not absent:
        return [f"{rec.ref}: {family} is partial but no missing name is recorded"]
    if not needs:
        return [f"{rec.ref}: the game does not offer {', '.join(sorted(absent))} ({family})"]
    hit = sorted(absent & set(needs))
    return [f"{rec.ref}: the game does not offer {', '.join(hit)} ({family})"] if hit else []


def capture_intervals(ctx: Ctx, family: str, needs: tuple[str, ...] = ()) -> list[Interval]:
    """Reconstructs, from the run's own records in seq order, every interval
    in which a step capturing ``family`` was active, and checks that a
    capture_on naming the family covered it from its start to its end with
    a sufficient capability (review P0-104). Paused, waiting, held and
    interrupted periods are not active and are outside the scope."""
    captures = {n for n, st in enumerate(ctx.steps, 1) if family in st["capture"]}
    out: list[Interval] = []
    later_session = {s: i < len(ctx.sessions) - 1 for i, s in enumerate(ctx.sessions)}
    for session in ctx.sessions:
        cur: Interval | None = None
        window: Rec | None = None         # the open capture_on of this session
        recs = [r for r in ctx.records if r.session == session]

        def close(end: Rec | None) -> None:
            nonlocal cur
            if cur is not None:
                cur.end = end
                if cur.on is None:
                    cur.problems.append(f"{cur.label}: no capture window naming {family}")
                out.append(cur)
            cur = None

        for r in recs:
            k = r.kind
            n = int(r.v(0) or 0) if (r.v(0) or "").isdigit() else None
            if k == "step":
                close(r)
                if r.v(3) == "running" and n in captures:
                    cur = Interval(n, session, r)
            elif k == "resume":
                close(r)
                if r.v(3) == "running" and n in captures:
                    cur = Interval(n, session, r)
            elif k == "continuation":
                close(r)
                if r.v(1) == "continued" and n in captures:
                    cur = Interval(n, session, r)
            elif k in ("step_done", "pause", "interrupted", "stop", "expired", "abandoned",
                       "waiting_event", "waiting_time"):
                close(r)
            elif k == "capture_on":
                window = r
                if cur is not None and cur.on is None and n == cur.step:
                    fams = str(r.v(1) or "").split()
                    if family not in fams:
                        cur.problems.append(f"{cur.label}: the capture window {r.ref} does not"
                                            f" capture {family} ({' '.join(fams) or 'nothing'})")
                    cur.problems += _capability(r, family, needs)
                    cur.on = r
            elif k == "capture_off":
                window = None
                if cur is not None and cur.on is not None:
                    cur.problems.append(f"{cur.label}: capture stopped at {r.ref} before the"
                                        " step ended")
            elif k in DETAIL:
                if cur is not None and cur.on is None:
                    cur.problems.append(f"{cur.label}: {r.kind} record {r.ref} before the"
                                        " capture window opened")
            elif k == "overflow" and cur is not None:
                cur.problems.append(f"{cur.label}: buffer full at {r.ref}, capture stopped")
        if cur is not None:
            if not later_session[session]:
                cur.problems.append(f"{cur.label}: its end is not recorded (no later load of"
                                    " the run is stored)")
            close(None)
        del window
    for iv in out:
        hi = iv.end.seq if iv.end else max(r.seq for r in ctx.records
                                           if r.session == iv.session)
        have = ctx.stored(iv.session, iv.start.seq, hi)
        if have < hi - iv.start.seq + 1:
            iv.problems.append(f"{iv.label}: {hi - iv.start.seq + 1 - have} record(s) missing"
                               " inside it")
    return out


def missing_sessions(ctx: Ctx) -> list[dict]:
    """Stretches of the run in which the game was played but no session of
    the install is stored (a crash: the saved file of that session was never
    written). Between two consecutive stored sessions of the install, within
    the run, the player is offline unless evidence says otherwise: a post,
    a gold ledger row or a journal decision of the run's character there
    means a session is missing (review B1)."""
    span = _span(ctx)
    lo, hi = (span or (ctx.run.get("started_at") or 0, ctx.run.get("updated_at") or 0))
    rows = ctx.src.execute("SELECT session, MIN(at), MAX(at) FROM tc_event WHERE install=?"
                           " GROUP BY session ORDER BY 2", (ctx.install,)).fetchall()
    bounds = sorted((a, b) for _s, a, b in rows if b >= lo and a <= hi)
    char = ctx.run.get("character") or ""
    out = []
    for (_a0, end), (start, _b1) in zip(bounds, bounds[1:]):
        if start <= end + 1:
            continue
        found: list[str] = []
        posts: list = []
        for sql, what in (
                ("SELECT posted_at, item_id, quantity, market FROM my_posts WHERE region=? AND"
                 " character=? AND posted_at > ? AND posted_at < ?", "post(s)"),
                ("SELECT at, source, amount FROM gold_ledger WHERE region=? AND character=?"
                 " AND at > ? AND at < ?", "gold ledger row(s)"),
                ("SELECT at, decision_id FROM dj_decision WHERE region=? AND character=? AND"
                 " at > ? AND at < ?", "journal decision(s)")):
            try:
                got = ctx.src.execute(sql, (ctx.region, char, end, start)).fetchall()
            except sqlite3.OperationalError:
                got = []
            if got:
                found.append(f"{len(got)} {what}")
                if what == "post(s)":
                    posts = list(got)
        if found:
            out.append({"from": end, "to": start, "evidence": found, "posts": posts,
                        "text": f"the game was played between {end} and {start} ("
                                + ", ".join(found) + ") but no session of the install is"
                                " stored there: a session is missing (a crash?)"})
    return out


def window_coverage(ctx: Ctx, family: str, needs: tuple[str, ...] = ()) -> dict:
    """Coverage of an assertion over ``family`` (review P0-104): every step
    of the definition that captures it was reached; every interval in which
    such a step was active is covered by a capture_on that names the family,
    with a sufficient capability, from its start to its end, with every seq
    inside stored; nothing of the run's capture failed. Returns {required,
    established, missing, windows, intervals, scope}."""
    missing: list[str] = []
    steps = [n for n, s in enumerate(ctx.steps, 1) if family in s["capture"]]
    if not ctx.steps:
        missing.append("the definition the run started with is not stored")
    elif not steps:
        missing.append(f"no step of this test captures {family}")
    run = ctx.run
    if run.get("overflow"):
        missing.append(f"{run['overflow']} detail record(s) not captured (buffer full)")
    if run.get("lost"):
        missing.append(f"{run['lost']} control record(s) lost (buffer full)")
    if run.get("capture_errors"):
        missing.append(f"{run['capture_errors']} capture callback error(s)")
    for r in ctx.of("capture_off"):
        if r.v(2) not in (None, "", "0"):
            missing.append(f"{r.v(2)} capture callback error(s) reported at {r.ref}")
    missing += [f"contradiction: {c}" for c in _contradicted(ctx)]
    ivs = capture_intervals(ctx, family, needs) if steps else []
    for n in steps:
        if not any(iv.step == n for iv in ivs):
            missing.append(f"step {n} was never active: it was never captured")
    for iv in ivs:
        missing += iv.problems
    if _run_end(ctx) is None:
        missing.append("the run is not finished: a later interval may still come")
    missing += [m["text"] for m in missing_sessions(ctx)]
    scope = (f"the intervals in which step(s) {', '.join(map(str, steps))} were active"
             " (paused, waiting, held and interrupted periods are outside the scope)"
             if steps else "none")
    return {"required": True, "established": not missing, "missing": missing,
            "windows": [iv.label for iv in ivs], "scope": scope,
            "intervals": [{"step": iv.step, "session": iv.session, "from_seq": iv.start.seq,
                           "to_seq": iv.end.seq if iv.end else None,
                           "from_at": iv.start.at,
                           "to_at": iv.end.at if iv.end else max(
                               r.at for r in ctx.records if r.session == iv.session),
                           "capture_on": iv.on.ref if iv.on else None,
                           "problems": iv.problems} for iv in ivs]}


def _in_intervals(cov: dict, at: int) -> bool:
    for iv in cov.get("intervals") or []:
        if iv["from_at"] <= at <= iv["to_at"]:
            return True
    return False


# -- the assertions of the Test Center itself (TC-02, TC-03, TC-05) ---------------------------

def a_run_record_complete(ctx: Ctx) -> dict:
    if ctx.run["state"] != "done":
        return result("inconclusive", [f"the run is {ctx.run['state']}, not done: the record"
                                       " of a complete run cannot be judged"])
    if _contradicted(ctx):
        return result("inconclusive", _contradicted(ctx))
    cls = ctx.evidence["classes"]
    if cls["missing_records"] or ctx.run.get("lost"):
        return result("inconclusive", cls["missing_records"]
                      + ([f"{ctx.run['lost']} control record(s) lost"]
                         if ctx.run.get("lost") else []),
                      coverage={"required": True, "established": False,
                                "missing": cls["missing_records"]})
    problems = list(cls["missing_control_records"])
    used = [r.ref for r in ctx.records if r.kind in ("run_start", "step", "step_done", "stop")]
    if problems:
        return result("fail", problems, used)
    return result("pass", ["start, every step, every step completion and the end are stored,"
                           " with no seq missing"], used)


def a_checkpoint_at_expected_reload(ctx: Ctx) -> dict:
    exp = [n for n, s in enumerate(ctx.steps, 1) if s["reload"] == "expected"]
    if not exp:
        return result("not_applicable", ["the definition has no step that ends with a reload"])
    if _contradicted(ctx):
        return result("inconclusive", _contradicted(ctx))
    n = exp[0]
    start, _end = _step_window(ctx, n)
    if start is None:
        return result("inconclusive", [f"step {n} was not reached"])
    done = [r for r in ctx.of("step_done", n) if ctx.pos(r) > ctx.pos(start)]
    cps = [r for r in ctx.of("checkpoint", n) if r.v(1) == "expected_reload"]
    kinds = [r for r in ctx.of("load_kind") if ctx.pos(r) > ctx.pos(start)]
    used = [r.ref for r in done + cps + kinds]
    if not done:
        if ctx.evidence["classes"]["missing_records"] or ctx.run.get("lost"):
            return result("inconclusive", ["the step's completion is not stored and records"
                                           " are missing"], used)
        return result("fail" if ctx.run["state"] in testcenter.TERMINAL else "inconclusive",
                      [f"step {n} was never completed by a reload"], used)
    basis = done[0].v(2)
    if basis != "reload_observed":
        return result("fail", [f"step {n} was completed by {basis}, not by an observed reload"],
                      used)
    if not kinds or kinds[0].v(0) != "reload":
        return result("fail" if kinds else "inconclusive",
                      ["the load after the step was " + (kinds[0].v(0) or "?") if kinds
                       else "the kind of load after the step is not stored"], used)
    if not cps:
        return result("fail", ["no expected_reload checkpoint for the step"], used)
    return result("pass", [f"step {n}: reload observed, load kind reload, checkpoint"
                           f" {cps[0].ref}"], used)


def a_no_seq_gap(ctx: Ctx) -> dict:
    """Negative: no record of the run's sessions was lost between its start
    and its end (first session from the start, later sessions from seq 1)."""
    starts, end = ctx.of("run_start"), _run_end(ctx)
    missing: list[str] = []
    if not starts:
        missing.append("the run's start record is not stored")
    if end is None:
        missing.append("the run's end record is not stored (run not finished)")
    if ctx.run.get("lost"):
        missing.append(f"{ctx.run['lost']} control record(s) lost (buffer full)")
    rejected = ctx.src.execute(
        "SELECT COUNT(*) FROM tc_rejected r JOIN tc_file_state f ON f.last_ok_sha256 ="
        " r.file_sha256 WHERE r.part='tev' AND f.installs LIKE ?",
        (f'%"{ctx.install}"%',)).fetchone()[0]
    if rejected:
        missing.append(f"{rejected} unreadable record(s) in files of this install: a missing"
                       " seq may be one of them")
    missing += [f"contradiction: {c}" for c in _contradicted(ctx)]
    missing += [m["text"] for m in missing_sessions(ctx)]
    cov = {"required": True, "established": not missing, "missing": list(missing),
           "scope": "the whole run: every record of its sessions from its start to its end"
                    " (it says nothing about which families were captured)"}
    gaps: list[str] = []
    for i, session in enumerate(ctx.sessions):
        mine = [r.seq for r in ctx.records if r.session == session]
        lo = starts[0].seq if (starts and session == starts[0].session) else 1
        hi = max(mine)
        have = ctx.stored(session, lo, hi)
        if have < hi - lo + 1:
            gaps.append(f"session {session}: {hi - lo + 1 - have} seq(s) missing between"
                        f" {lo} and {hi}")
    if not cov["established"]:
        return result("inconclusive", missing + gaps, coverage=cov)
    if gaps:
        return result("fail", gaps, coverage=cov)
    return result("pass", [f"{len(ctx.sessions)} session(s) contiguous from the start to the"
                           " end"], coverage=cov)


def a_no_post_sent(ctx: Ctx) -> dict:
    """Negative: no posting call in the steps that capture calls; the post
    log of the character over the run is a second, independent check that
    can only fail the assertion."""
    cov = window_coverage(ctx, "calls", POST_CALLS)
    calls = ctx.of("call")
    posts = [r for r in calls if r.v(0) in POST_CALLS]
    unnamed = [r for r in calls if r.cut(0) or r.v(0) is None]
    used = [r.ref for r in posts]
    logged: list = []
    unrelated = 0
    try:
        rows = ctx.src.execute(
            "SELECT posted_at, item_id, quantity, market FROM my_posts WHERE region=? AND"
            " character=? AND posted_at BETWEEN ? AND ?",
            (ctx.region, ctx.run.get("character") or "", *(_span(ctx) or (0, -1)))).fetchall()
    except sqlite3.OperationalError:
        rows = []
    gap_posts = [p for m in missing_sessions(ctx) for p in m["posts"]
                 if not ctx.run.get("market") or p[3] in (None, ctx.run.get("market"))]
    gap_keys = {tuple(p) for p in gap_posts}
    for row in rows:
        if tuple(row) in gap_keys:
            continue
        # only a post of the run's character and market inside an active
        # interval is attributed to the test (review P0-104: never a post
        # made during a long wait or on another market)
        same_market = not ctx.run.get("market") or row[3] in (None, ctx.run.get("market"))
        if same_market and _in_intervals(cov, row[0]):
            logged.append(row)
        else:
            unrelated += 1
    if posts or logged or gap_posts:
        return result("fail", [f"{len(posts)} posting call(s) captured"] * bool(posts)
                      + [f"{len(logged)} post(s) of the character and market in the post log"
                         " inside the active intervals"] * bool(logged)
                      + [f"{len(gap_posts)} post(s) of the character and market during a"
                         " session of the run that was not stored"] * bool(gap_posts), used, cov)
    if unrelated:
        cov["unattributed_posts"] = unrelated
    if unnamed:
        cov["established"] = False
        cov["missing"].append(f"{len(unnamed)} call record(s) whose function name is cut or"
                              " unsupported")
    if not cov["established"]:
        return result("inconclusive", cov["missing"], used, cov)
    return result("pass", ["no posting call in the capture windows " + ", ".join(cov["windows"])
                           + "; scope: " + cov["scope"]]
                  + [f"{unrelated} post(s) of the character outside the active intervals or on"
                     " another market: not attributed to the test"] * bool(unrelated), used, cov)


def _unallowed_step(ctx: Ctx) -> int | None:
    na = [n for n, s in enumerate(ctx.steps, 1) if s["reload"] == "not_allowed"]
    return na[0] if na else None


def a_interrupted_after_unallowed_reload(ctx: Ctx) -> dict:
    n = _unallowed_step(ctx)
    if n is None:
        return result("not_applicable", ["the definition has no step that forbids a reload"])
    if _contradicted(ctx):
        return result("inconclusive", _contradicted(ctx))
    seen = [r for r in ctx.of("reload_seen", n) if r.v(1) == "not_allowed"]
    if not seen:
        return result("inconclusive", [f"no reload during step {n} was observed: the procedure"
                                       " was not done"])
    r0 = seen[0]
    after = [r for r in ctx.records if ctx.pos(r) > ctx.pos(r0) and r.session == r0.session]
    inter = [r for r in after if r.kind == "interrupted" and r.v(0) == str(n)]
    dev = [r for r in after if r.kind == "deviation" and r.v(0) == "reload_not_allowed"]
    cont = [r for r in after if r.kind == "step_done" and r.v(0) == str(n)
            and r.v(2) in ("reload_observed", "login_observed")]
    used = [r.ref for r in [r0] + inter + dev + cont]
    if cont:
        return result("fail", [f"step {n} was continued by the reload instead of interrupted"],
                      used)
    if inter and dev:
        return result("pass", [f"interrupted at {inter[0].ref} with deviation"
                               " reload_not_allowed"], used)
    if ctx.evidence["classes"]["missing_records"] or ctx.run.get("lost"):
        return result("inconclusive", ["records are missing after the reload"], used)
    return result("fail", ["the reload was seen but " + " and ".join(
        x for x, ok in (("no interruption", inter), ("no deviation", dev)) if not ok)
        + " was recorded"], used)


def a_capture_restored(ctx: Ctx) -> dict:
    """After an interruption no detail record of the run is captured until
    it resumes; after the resume, the resumed step's capture window opens
    again; a trace switched on by the run is put back."""
    inters = ctx.of("interrupted")
    if not inters:
        return result("inconclusive", ["the run was never interrupted"])
    if _contradicted(ctx):
        return result("inconclusive", _contradicted(ctx))
    i0 = inters[0]
    resumes = [r for r in ctx.of("resume") if ctx.pos(r) > ctx.pos(i0)]
    stop = resumes[0] if resumes else _run_end(ctx)
    lim = ctx.pos(stop) if stop else (len(ctx.sessions), 10 ** 12)
    leaked = [r for r in ctx.records if r.kind in ("ev", "call", "buy")
              and ctx.pos(i0) < ctx.pos(r) < lim]
    used = [i0.ref] + [r.ref for r in leaked]
    if leaked:
        return result("fail", [f"{len(leaked)} detail record(s) captured while the run was"
                               " interrupted"], used)
    reasons = ["no detail record while interrupted"]
    if resumes:
        n = int(resumes[0].v(0) or 0)
        fam = ctx.steps[n - 1]["capture"] if 0 < n <= len(ctx.steps) else []
        if fam:
            on = [r for r in ctx.of("capture_on", n) if ctx.pos(r) > ctx.pos(resumes[0])]
            if not on:
                return result("fail", [f"step {n} resumed without its capture window"],
                              used + [resumes[0].ref])
            reasons.append(f"capture of step {n} opened again at {on[0].ref}")
            used.append(on[0].ref)
    else:
        reasons.append("not resumed (no capture expected again)")
    if ctx.of("trace_on"):
        if ctx.of("restore_conflict"):
            return result("inconclusive", ["the trace was already off when it was put back"],
                          used)
        if not ctx.of("restored"):
            return result("fail", ["the event trace the run switched on was not put back"],
                          used)
        reasons.append("event trace put back")
    if ctx.evidence["classes"]["missing_records"] or ctx.run.get("lost"):
        return result("inconclusive", reasons + ["records are missing: a captured record may"
                                                 " be among them"], used)
    return result("pass", reasons, used)


def _receipts_after(ctx: Ctx, rec: Rec) -> list[Rec]:
    """Receipt records (written without a run) of the run's install in
    sessions after the one of ``rec``."""
    t0 = rec.at
    rows = ctx.src.execute("SELECT session, seq, kind, at, values_json, flags_json, run_id FROM"
                            " tc_event WHERE install=? AND kind='receipt' AND at>=? AND"
                            " session<>? ORDER BY at, seq", (ctx.install, t0, rec.session))
    return [Rec(s, q, k, a, json.loads(v), json.loads(f), rid) for s, q, k, a, v, f, rid in rows]


def a_receipt_matches_install(ctx: Ctx) -> dict:
    marks = ctx.of("mark") or ctx.of("run_start")
    if not marks:
        return result("inconclusive", ["no record of the run to look for a receipt after"])
    rs = _receipts_after(ctx, marks[0])
    if not rs:
        return result("inconclusive", ["no receipt record of a later load of this install is"
                                       " stored yet"])
    files = {f for (f,) in ctx.src.execute("SELECT DISTINCT file_sha256 FROM tc_event WHERE"
                                            " install=?", (ctx.install,))}
    files |= {f for (f,) in ctx.src.execute("SELECT last_ok_sha256 FROM tc_file_state WHERE"
                                             " installs LIKE ?", (f'%"{ctx.install}"%',)) if f}
    for r in rs:
        state, sha, mism = r.v(0), r.v(2) or "", r.v(6) or "0"
        if state == "ok" and sha:
            if sha not in files:
                return result("fail", [f"the receipt at {r.ref} names a file {sha[:12]} the app"
                                       " never read for this install"], [r.ref])
            if mism not in ("0", ""):
                return result("fail", [f"the receipt at {r.ref} left {mism} record(s) with"
                                       " another content"], [r.ref])
            return result("pass", [f"receipt at {r.ref}: state ok, this install, file"
                                   f" {sha[:12]} imported by the app, no content mismatch"],
                          [r.ref])
    return result("inconclusive", [f"{len(rs)} later load(s) had no receipt for this install"
                                   " (state " + ", ".join(sorted({r.v(0) or '?' for r in rs}))
                                   + ")"], [r.ref for r in rs])


def a_acked_records_removed(ctx: Ctx) -> dict:
    """The run's records stored by the app before a load that applied a
    receipt are gone from the newest saved file of the install."""
    marks = ctx.of("mark") or ctx.of("run_start")
    if not marks:
        return result("inconclusive", ["no record of the run"])
    rs = [r for r in _receipts_after(ctx, marks[0]) if r.v(0) == "ok" and r.v(2)]
    if not rs:
        return result("inconclusive", ["no applied receipt of this install is stored yet"])
    r = rs[0]
    try:
        received = int(r.v(4) or 0)
    except ValueError:
        received = 0
    before = [x for x in ctx.records if ctx.sessions.index(x.session)
              < (ctx.sessions.index(r.session) if r.session in ctx.sessions
                 else len(ctx.sessions))]
    newest = ctx.src.execute("SELECT present FROM tc_file_state WHERE installs LIKE ? AND"
                              " last_ok_at IS NOT NULL ORDER BY last_ok_at DESC LIMIT 1",
                              (f'%"{ctx.install}"%',)).fetchone()
    if not newest or not newest[0]:
        return result("inconclusive", ["no saved file of this install imported after the"
                                       " receipt"], [r.ref])
    present = json.loads(newest[0]).get("tev", {}).get(ctx.install, {})
    if r.session not in present:
        return result("inconclusive", ["the newest imported file was saved before the load that"
                                       " applied the receipt"], [r.ref])
    still = [x.ref for x in before if any(int(s) == x.seq for s, _h in present.get(x.session, []))]
    if still:
        return result("fail", [f"{len(still)} record(s) the app stored are still in the game's"
                               " file after the receipt"], [r.ref] + still[:20])
    if received <= 0:
        return result("fail", [f"the receipt at {r.ref} removed no record"], [r.ref])
    return result("pass", [f"{len(before)} record(s) of the run stored before the receipt are"
                           f" gone from the newest file; the game reported {received} removed"],
                  [r.ref])


def a_spell_sent_and_succeeded_seen(ctx: Ctx) -> dict:
    """Positive: in a step that captures spells, the player's cast was sent
    and succeeded."""
    evs = [r for r in ctx.of("ev") if r.v(0) in FAMILY_EVENTS["spell"]]
    sent = [r for r in evs if r.v(0) == "UNIT_SPELLCAST_SENT"]
    ok = [r for r in evs if r.v(0) == "UNIT_SPELLCAST_SUCCEEDED"
          and any(ctx.pos(s) < ctx.pos(r) for s in sent)]
    if sent and ok:
        return result("pass", ["cast sent and succeeded"], [sent[0].ref, ok[0].ref])
    cov = window_coverage(ctx, "spell")
    if not cov["established"]:
        return result("inconclusive", cov["missing"], [r.ref for r in evs], cov)
    return result("fail", ["no cast " + ("success" if sent else "sent") + " in the capture"
                           " windows"], [r.ref for r in evs], cov)


# -- journal and ledger assertions -----------------------------------------------------------

def _prereq_arg(ctx: Ctx, check: str, i: int = 0) -> str | None:
    for p in ctx.prereqs:
        if p["check"] == check and len(p["args"]) > i:
            return p["args"][i]
    return None


def _journal_coverage(ctx: Ctx, lo: int, hi: int, need_on: bool) -> dict:
    """The journal evidence a negative journal assertion needs over [lo, hi]:
    imported after hi, no unexplained gap in the run's sessions, and (when
    asked) a recorded check that the journal was recording."""
    missing: list[str] = []
    try:
        row = ctx.src.execute("SELECT activated_at, last_imported_at FROM dj_install WHERE"
                               " region=? AND install=?", (ctx.region, ctx.install)).fetchone()
    except sqlite3.OperationalError:
        row = None
    if row is None:
        missing.append("no journal of this install is imported")
    else:
        if row[0] is None or row[0] > lo:
            missing.append("the journal was not active at the start of the window")
        if row[1] is None or row[1] < hi:
            missing.append("the journal was not imported after the window")
    try:
        gaps = ctx.src.execute(
            "SELECT COUNT(*) FROM dj_gap WHERE region=? AND install=? AND resolved_at IS NULL"
            f" AND session IN ({','.join('?' * len(ctx.sessions))})",
            (ctx.region, ctx.install, *ctx.sessions)).fetchone()[0] if ctx.sessions else 0
    except sqlite3.OperationalError:
        gaps = 0
    if gaps:
        missing.append(f"{gaps} unexplained journal gap(s) in the run's sessions")
    if need_on:
        ids = {p["id"] for p in ctx.prereqs if p["check"] == "journal_capture_on"}
        on = [r for r in ctx.records if r.kind in ("prereq", "prereq_check") and r.v(0) in ids]
        if not on or any(r.v(2) != "ok" for r in on):
            missing.append("no recorded check that the journal was recording during the run"
                           " (the test has no journal_capture_on prerequisite)")
    return {"required": True, "established": not missing, "missing": missing}


def a_dj_no_record_for_key(ctx: Ctx) -> dict:
    item = _prereq_arg(ctx, "item_in_bags")
    if item is None:
        return result("inconclusive", ["the definition names no item (item_in_bags)"])
    span = _span(ctx)
    if span is None:
        return result("inconclusive", ["the run is not finished"])
    char = ctx.run.get("character") or ""
    try:
        found = ctx.src.execute(
            "SELECT 'decision', decision_id FROM dj_decision WHERE region=? AND character=? AND"
            " item_id=? AND at BETWEEN ? AND ? UNION ALL SELECT 'opportunity', opportunity_id"
            " FROM dj_opportunity WHERE region=? AND character=? AND item_id=? AND"
            " (opened_at BETWEEN ? AND ? OR last_seen BETWEEN ? AND ?)",
            (ctx.region, char, int(item), *span, ctx.region, char, int(item), *span,
             *span)).fetchall()
    except sqlite3.OperationalError:
        found = []
    if found:
        return result("fail", [f"{len(found)} journal {found[0][0]}(s) for item {item} during"
                               " the run"], [f"{k}:{i}" for k, i in found])
    cov = _journal_coverage(ctx, *span, need_on=True)
    if not cov["established"]:
        return result("inconclusive", cov["missing"], coverage=cov)
    return result("pass", [f"no journal decision or opportunity for item {item} of {char}"
                           " during the run"], coverage=cov)


def a_ledger_vendor_sale_recorded(ctx: Ctx) -> dict:
    item = _prereq_arg(ctx, "item_in_bags")
    need = _prereq_arg(ctx, "item_in_bags", 1)
    span = _span(ctx)
    if item is None or span is None:
        return result("inconclusive", ["the definition names no item" if item is None
                                       else "the run is not finished"])
    char = ctx.run.get("character") or ""
    try:
        rows = ctx.src.execute(
            "SELECT at, amount, count FROM gold_ledger WHERE region=? AND character=? AND"
            " source='vendor_sell' AND item_id=? AND at BETWEEN ? AND ?",
            (ctx.region, char, int(item), span[0], span[1] + 60)).fetchall()
        seen = ctx.src.execute("SELECT updated_at FROM gold_characters WHERE region=? AND"
                                " character=?", (ctx.region, char)).fetchone()
    except sqlite3.OperationalError:
        rows, seen = [], None
    units = sum(int(r[2] or 0) for r in rows)
    used = [f"gold_ledger:{r[0]}" for r in rows]
    if rows and (need is None or units >= int(need)):
        return result("pass", [f"{units} unit(s) sold to a vendor recorded"], used)
    if seen is None or (seen[0] or 0) < span[1]:
        return result("inconclusive", ["the gold ledger of the character was not imported after"
                                       " the run"], used)
    return result("fail", [f"{units} unit(s) of item {item} sold to a vendor recorded, {need}"
                           " expected"], used)


def a_dj_no_new_record_while_off(ctx: Ctx) -> dict:
    start, end = _step_window(ctx, 1)
    if start is None or end is None or end.kind != "step_done":
        return result("inconclusive", ["step 1 (journal off) was not completed"])
    try:
        found = ctx.src.execute(
            "SELECT decision_id FROM dj_decision WHERE region=? AND install=? AND session=? AND"
            " at BETWEEN ? AND ?", (ctx.region, ctx.install, start.session, start.at,
                                    end.at)).fetchall()
    except sqlite3.OperationalError:
        found = []
    if found:
        return result("fail", [f"{len(found)} journal record(s) while the journal was off"],
                      [f"decision:{d}" for (d,) in found])
    cov = _journal_coverage(ctx, start.at, end.at, need_on=False)
    if not cov["established"]:
        return result("inconclusive", cov["missing"], coverage=cov)
    return result("pass", ["no journal decision of this session during step 1"],
                  [start.ref, end.ref], cov)


def _not_implemented(why: str) -> Callable[[Ctx], dict]:
    def fn(_ctx: Ctx) -> dict:
        return result("inconclusive", [f"not implemented in engine {ENGINE_VERSION}: {why}"])
    return fn


_NI = {
    "tc.slot_emptied_seen": "the bags family records BAG_UPDATE_DELAYED without slot contents",
    "dj.wait_inferred_after_6h": "needs the WAIT inference rows (PR 8) bound to the run's key",
    "dj.post_record_from_queue": "needs the sell queue origin of a decision (not recorded)",
    "dj.next_queue_item_not_posted": "needs the queue order at the post (not recorded)",
    "dj.unresolved_left_bags": "needs the opportunity key of the run (not named by the test)",
    "dj.disenchant_attempt_recorded": "needs the item of the run (not named by the test)",
    "dj.disenchant_attempt_failed": "needs the item of the run (not named by the test)",
    "dj.move_never_confirms_disenchant": "needs the item of the run (not named by the test)",
    "dj.units_returned_not_new": "needs the item of the run (not named by the test)",
    "dj.acked_ranges_cover_imports": "needs the journal receipt history (10G.2-D)",
    "dj.waiting_records_kept": "needs the waiting records before and after (not named)",
    "buy.quote_guard_respected": "needs the quote and limit of the purchase in the evidence",
    "buy.unit_limit_respected": "needs the quote and limit of the purchase in the evidence",
    "file.constants_within_budget": "measured from the saved file, not from the run (I-04)",
    "backup.restore_integrity_ok": "a desktop procedure: the backup check's own report",
}

REGISTRY: dict[str, Assertion] = {a.id: a for a in [
    Assertion("tc.run_record_complete", 1, "structural",
              "a finished run has its start, each step, each step completion and its end",
              "run state done; no seq missing; no lost control record", a_run_record_complete),
    Assertion("tc.checkpoint_at_expected_reload", 1, "positive",
              "the step that ends with a reload was completed by an observed reload",
              "step_done basis reload_observed, load_kind reload, expected_reload checkpoint",
              a_checkpoint_at_expected_reload),
    Assertion("tc.no_seq_gap", 1, "negative",
              "no record of the run's sessions was lost between its start and its end",
              "start and end records; no lost control record; no unreadable record of the"
              " install; no contradiction", a_no_seq_gap),
    Assertion("tc.no_post_sent", 1, "negative",
              "no posting call in the steps that capture calls (and no post in the post log)",
              "every calls step entered and ended, a capture window in each session it spans,"
              " every seq inside stored, no overflow, lost record or callback error, calls fully"
              " capturable, function names not cut", a_no_post_sent),
    Assertion("tc.interrupted_after_unallowed_reload", 1, "positive",
              "a reload in a step that forbids it interrupts the run with a deviation",
              "reload_seen of that step, then interrupted and deviation reload_not_allowed",
              a_interrupted_after_unallowed_reload),
    Assertion("tc.capture_restored", 1, "positive",
              "nothing is captured while interrupted; capture opens again on resume; a trace"
              " set by the run is put back", "interrupted, resume and capture_on records; no"
              " seq missing", a_capture_restored),
    Assertion("tc.receipt_matches_install", 1, "positive",
              "a later load applied a receipt of this install for a file the app read",
              "a receipt record of a later session", a_receipt_matches_install),
    Assertion("tc.acked_records_removed", 1, "positive",
              "records the app stored are removed from the game's file after the receipt",
              "an applied receipt and a file saved after it", a_acked_records_removed),
    Assertion("tc.spell_sent_and_succeeded_seen", 1, "positive",
              "the player's cast was sent and succeeded", "spell capture windows",
              a_spell_sent_and_succeeded_seen),
    Assertion("dj.no_record_for_key", 1, "negative",
              "no journal decision or opportunity for the test's item during the run",
              "journal active and imported over the run, no unexplained gap, a recorded"
              " journal_capture_on check", a_dj_no_record_for_key),
    Assertion("ledger.vendor_sale_recorded", 1, "positive",
              "the gold ledger records the vendor sale of the test's units",
              "the ledger imported after the run", a_ledger_vendor_sale_recorded),
    Assertion("dj.no_new_record_while_off", 1, "negative",
              "no journal decision in the session while the journal was off (step 1)",
              "journal imported after the step, no unexplained gap", a_dj_no_new_record_while_off),
] + [Assertion(k, 0, "unknown", "not implemented", why, _not_implemented(why))
     for k, why in _NI.items()]}


def implemented(aid: str) -> bool:
    a = REGISTRY.get(aid)
    return a is not None and a.version > 0


def evaluate(ctx: Ctx, aid: str) -> dict:
    a = REGISTRY.get(aid)
    if a is None:
        out = result("inconclusive", [f"unknown assertion in engine {ENGINE_VERSION}"])
        version = 0
    else:
        assert a.fn is not None
        try:
            out = a.fn(ctx)
        except Exception as exc:  # an assertion error is never a pass
            out = result("inconclusive", [f"the assertion failed to evaluate: {exc}"])
        version = a.version
        if a.kind == "negative" and out["status"] == "pass" and not out["coverage"].get(
                "established"):
            out = result("inconclusive", ["negative assertion without established coverage"],
                         out["evidence"], out["coverage"])
    return {"id": aid, "version": version, "engine": ENGINE_VERSION,
            "kind": a.kind if a else "unknown", **out}


def evaluate_ctx(ctx: Ctx) -> list[dict]:
    return [evaluate(ctx, a) for a in required_assertions(ctx)]


def evaluate_run(conn: sqlite3.Connection, region: str, run_id: str) -> dict:
    """Every required assertion of the run, evaluated now."""
    ctx = context(conn, region, run_id)
    if ctx is None:
        return {"run_id": run_id, "available": False, "results": []}
    return {"run_id": run_id, "available": True, "engine": ENGINE_VERSION,
            "definition_stored": bool(ctx.steps), "results": evaluate_ctx(ctx),
            "inputs": ctx.src.log}


def replay(inputs: dict, region: str, run_id: str) -> list[dict]:
    """The assertions evaluated again from a package's recorded inputs only."""
    ctx = context(None, region, run_id, Source(log=inputs))
    if ctx is None:
        raise ValueError("the run is not in the inputs")
    return evaluate_ctx(ctx)
