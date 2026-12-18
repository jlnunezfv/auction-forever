"""App accuracy (10G.2-G, G2, report 41): the card registry of the App
accuracy page.

The page is a status strip and five tabs (Market data, Forecasts, Strategy,
Economic performance, Model Lab), plus Learn for the existing explanations
(report 39 §6.2, PO decisions Q2 and Q5 of 17-12-2026). Every card declares
here, not on the page:

- its source (the module and call it reads; only current sources in G2);
- its evidence class (report 39 §5): what kind of claim its number is;
- its freshness limit: past it the card says "[!] Stale" with the age;
- its missing-data text: what it says when there is nothing to show.

`state()` turns a card and the page's data into the status line. Missing data
is never green, a stale card says so, and a card whose source arrives in a
later step (G3 studies, G4 outcomes and accounting, G5 challengers) says when.

This module changes nothing: no number, no advice, no Setting. The numbers
of the cards that existed before are the same readings and tables as before
(checks_guide.verdicts and the page's data tables), only laid out in tabs.
"""
from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass

from . import checks_guide as guide

HOUR = 3600
DAY = 24 * HOUR
STATIC = -1          # freshness of a registry card: it does not age

# -- evidence classes (report 39 §5) --------------------------------------------------
CLASSES = {
    "Confirmatory": "A preregistered design with an approved manifest, evaluated fail-closed"
                    " and reviewed. None exists yet.",
    "Monitoring": "A recurring description of your own results with a fixed definition. It"
                  " describes; it never decides a setting.",
    "Diagnostic": "Computed to find problems; it does not identify the quantity it is named"
                  " after. Never applied.",
    "Exploratory": "A replay or study on one window, possibly with many comparisons. It can"
                   " suggest a hypothesis to register; it cannot decide a setting.",
    "Pilot": "A randomised but underpowered or flawed design, read descriptively.",
    "Operational": "A measurement of the data pipeline that the app uses as an input (not a"
                   " claim about the market).",
    "Measured": "Gold and events recorded by the game, added up: no model in between.",
    "Estimated": "A figure that rests on an assumption the card names.",
    "Registry": "What the app is and what would decide a change: definitions, not a"
                " measurement.",
}

# -- status words (report 39 §5; doc 31 §3.4: word + mark, never colour alone) ----------
OK, ESTIMATED, COLLECTING, ATTENTION, FAILED, UNKNOWN, OFF, STALE = (
    "[OK]", "[i]", "[...]", "[!]", "[X]", "[?]", "[-]", "[!] Stale")
INFO = "[i] "        # a registry card: definitions, not a measurement (same mark)
WORDS = {OK: "[OK] Measured", ESTIMATED: "[i] Estimated", INFO: "[i] Information",
         COLLECTING: "[...] Collecting", ATTENTION: "[!] Attention", FAILED: "[X] Failed",
         UNKNOWN: "[?] Unknown", OFF: "[-] Off", STALE: "[!] Stale"}
# a reading with data is never "fine" (never [OK]) for these classes
NEVER_FINE = ("Diagnostic", "Exploratory", "Pilot")
# and never green for these: an operational input is shown neutral (report 39 §6.4 rev 2)
NEVER_GREEN = NEVER_FINE + ("Operational",)

TABS = (
    ("market", "Market data", "Does the app see the market correctly?"),
    ("forecasts", "Forecasts", "Are the chances right?"),
    ("strategy", "Strategy", "Would other rules have done better?"),
    ("economic", "Economic performance", "What did trading actually produce?"),
    ("lab", "Model Lab", "What is the champion, what challenges it, and what would decide?"),
)


@dataclass(frozen=True)
class Card:
    key: str
    tab: str
    title: str
    source: str          # module and call (shown on the card)
    evidence: str        # a key of CLASSES
    freshness: int       # seconds; STATIC for a registry card
    missing: str         # the status line when there is no data
    block: str = ""      # a checks_guide.BLOCKS key: the reading and table of the old page
    arrives: str = ""    # "G3" / "G4" / "G5": its source is not built yet
    note: str = ""       # one line under the status (kept short)


CARDS: tuple[Card, ...] = (
    # 1. Market data
    Card("sale_check", "market", "Sale check (D1)", "checks.rows(sale_check), kpi_checks",
         "Diagnostic", 48 * HOUR,
         "[?] Not measurable yet: needs own Price Broker posts in the last 30 days",
         block="sale_check",
         note="Never applied: the demand factor used is 1 (D1 neutral)."),
    Card("hidden_flow", "market", "Hidden flow (D4, off)", "checks.rows(hidden_flow),"
         " kpi_checks (cached)", "Diagnostic", 48 * HOUR,
         "[-] Off: no cached value yet", block="hidden_flow",
         note="Off: shown only, never added to the demand (D4 disabled)."),
    Card("intrahour", "market", "In-game timing and API delay", "intrahour.stats (meta)",
         "Operational", 24 * HOUR, "[?] No in-game scans matched yet", block="intrahour"),
    Card("dataquality", "market", "Data completeness, labels L1-L4", "dataquality",
         "Monitoring", STATIC, "[?] Arrives in G3", arrives="G3"),
    Card("studies_market", "market", "Reappearing auctions, truth set, label integrity",
         "study reports 10B, 10C, 10E", "Exploratory", STATIC,
         "[?] Study not imported (G3)", arrives="G3"),
    # 2. Forecasts
    Card("recorded", "forecasts", "Recorded forecasts (journal, Tracks C and D)",
         "readiness10g via validationcenter.readiness (on demand)", "Monitoring", 7 * DAY,
         "[?] Not computed yet: press Compute readiness in Model Lab",
         note="Unknown until the journal records a forecast with its source and quantity"
              " basis; then Monitoring."),
    Card("holdout", "forecasts", "Market replay: kept-aside chances", "holdout.report,"
         " kpi_checks", "Exploratory", 48 * HOUR,
         "[?] Not enough replay cases yet", block="holdout"),
    Card("tiers", "forecasts", "Market replay: grades by sales a day", "holdout.report"
         " (tiers), kpi_checks", "Exploratory", 48 * HOUR,
         "[?] Not enough replay cases yet", block="tiers"),
    Card("promised", "forecasts", "Promised vs achieved", "ownresults.promised (your posts)",
         "Monitoring", 48 * HOUR, "[?] No own posts with a promise yet", block="promised",
         note="Target C (own calibration); your posts are self-selected (report 23), so it"
              " describes, it does not grade the model."),
    Card("selection", "forecasts", "Selection bias (10D)", "study report 10D", "Exploratory",
         STATIC, "[?] Study not imported (G3)", arrives="G3"),
    # 3. Strategy
    Card("backtest", "strategy", "Settings replay (T5)", "checks.rows(backtest), kpi_checks",
         "Exploratory", 48 * HOUR, "[?] Not run yet", block="backtest"),
    Card("abr", "strategy", "Rules A/B pilot", "checks.rows(abr), kpi_checks", "Pilot",
         8 * DAY, "[...] Collecting: no posts in the test yet", block="abr"),
    Card("ab", "strategy", "Objective A/B", "checks.rows(ab), kpi_checks", "Pilot", 8 * DAY,
         "[?] No arm B posts yet", block="ab"),
    Card("by_mode", "strategy", "By price mode", "sellresults.by_mode (your posts)",
         "Monitoring", 48 * HOUR, "[?] No posts yet", block="by_mode",
         note="Self-selected: you chose the mode, so the modes are not comparable groups."),
    Card("review", "strategy", "Reconfigure review", "readiness10g.RECONFIGURE_REVIEW,"
         " reconfigure.rule_kind", "Registry", STATIC, ""),
    Card("studies_strategy", "strategy", "Point-in-time replay (7A), correction impact (7B)",
         "study reports 7A, 7B", "Exploratory", STATIC, "[?] Study not imported (G3)",
         arrives="G3"),
    # 4. Economic performance
    Card("gold", "economic", "Gold by source", "goldledger (gold_ledger, gold_characters)",
         "Measured", 24 * HOUR, "[?] No ledger data for this region yet",
         note="Every character of this region; the Gold page has the breakdown."),
    Card("selling", "economic", "Selling results (older pairing until G4)",
         "sellresults.by_mode (your posts)", "Monitoring", 24 * HOUR, "[?] No sales yet",
         note="Pairs posts with mailbox results the older way; G4 replaces it with the"
              " unified outcomes."),
    Card("realized", "economic", "Realized AH contribution, proxy north star, guardrails",
         "outcomes, accounting", "Measured", STATIC, "[?] Arrives in G4", arrives="G4"),
    Card("ingpah", "economic", "In-game gold per active hour (INGPAH)", "-", "Estimated",
         STATIC, "[?] Needs instrumentation: logged-in time per character, the gold of every"
         " source, and costs linked to the items sold", arrives="instrumentation"),
    # 5. Model Lab
    Card("champion", "lab", "Champion (the production policy)", "kpi_snapshot_runs (last"
         " statistics run of any market), settings", "Registry", 24 * HOUR,
         "[?] No snapshot yet"),
    Card("tracks", "lab", "Tracks A-E and preregistration", "readiness10g.TRACKS,"
         " PREREG_DESIGN_SHA256, APPROVED_MANIFESTS", "Registry", 7 * DAY,
         "[?] Not computed yet"),
    Card("readiness", "lab", "Readiness gate", "validationcenter.readiness (live database,"
         " display only)", "Registry", 7 * DAY,
         "[?] Not computed yet: press Compute readiness (about 15 s)"),
    Card("challengers", "lab", "Challengers", "-", "Registry", STATIC, "[?] Arrives in G5",
         arrives="G5"),
)
BY_KEY = {c.key: c for c in CARDS}


def cards(tab: str) -> list[Card]:
    return [c for c in CARDS if c.tab == tab]


# -- reading a card -------------------------------------------------------------------
@dataclass
class State:
    mark: str                 # OK / ESTIMATED / ... (the word goes with it)
    text: str                 # the status line
    tone: str | None = None   # green / orange / red / None: never green without data
    vintage: str = ""         # "computed 17-12 14:02 (3 h ago)" or ""
    stale: bool = False
    has_data: bool = False
    headline: str = ""        # the main number (the old page's tile)

    @property
    def line(self) -> str:
        """What the card shows: the status word, then the text. A missing-data
        text carries its own mark ("[?] Arrives in G3")."""
        if self.text.startswith("["):
            return self.text
        return f"{WORDS.get(self.mark, self.mark).strip()}: {self.text}"


def _has(card: Card, r: dict) -> bool:
    k = card.key
    if k == "sale_check":
        return any(x.get("part") == "total" and x.get("cases") for x in r.get("sale_check") or [])
    if k == "hidden_flow":
        return any(x.get("cases") for x in r.get("hidden_flow") or [])
    if k == "intrahour":
        return bool((r.get("intrahour") or {}).get("scans"))
    if k == "holdout":
        return bool((r.get("holdout") or {}).get("scores"))
    if k == "tiers":
        return bool((r.get("holdout") or {}).get("tiers"))
    if k in ("backtest", "ab"):
        return bool(r.get(k))
    if k == "abr":
        return any(x.get("part") not in (None, "start") for x in r.get("abr") or [])
    if k == "promised":
        return any(x.get("cases") for x in r.get("promised") or [])
    if k in ("by_mode", "selling"):
        return any(m.get("posts") for m in r.get("by_mode") or [])
    if k == "gold":
        return bool((r.get("gold") or {}).get("rows"))
    if k == "champion":
        return bool(r.get("global_run"))
    if k in ("recorded", "readiness"):
        return bool((r.get("readiness") or {}).get("computed"))
    if k in ("tracks", "review"):
        return True
    return False


# what the date of a card is, when it is not a computation time
VINTAGE_WORD = {"promised": "newest post", "by_mode": "newest post", "selling": "newest post",
                "intrahour": "newest in-game scan", "gold": "newest ledger row"}


def vintage_of(card: Card, r: dict) -> int | None:
    """When the card's figures were computed (or its newest data), if known."""
    k = card.key
    v = r.get("vintage") or {}
    if card.block and card.block in v:
        return v[card.block]
    if k == "selling":
        return v.get("by_mode")
    if k == "gold":
        return (r.get("gold") or {}).get("last_at")
    if k == "champion":
        return (r.get("global_run") or {}).get("published_at")
    if k in ("recorded", "readiness", "tracks"):
        return (r.get("readiness") or {}).get("computed_at")
    return None


def age_text(seconds: float) -> str:
    if seconds < HOUR:
        return f"{max(int(seconds // 60), 0)} min"
    if seconds < 2 * DAY:
        return f"{int(seconds // HOUR)} h"
    return f"{int(seconds // DAY)} days"


def _when(ts: int, now: float) -> str:
    return time.strftime("%d-%m %H:%M", time.localtime(ts)) + f" ({age_text(now - ts)} ago)"


def state(card: Card, r: dict, verdict: guide.Verdict | None = None,
          now: float | None = None) -> State:
    """The status line of a card. Rules (report 39 §5): no data is never green;
    past the freshness limit the card says Stale with its age; a Diagnostic,
    Exploratory or Pilot reading is never called fine."""
    now = time.time() if now is None else now
    err = (r.get("readiness") or {}).get("error")
    if card.key in ("recorded", "readiness") and err:
        return State(FAILED, f"[X] Failed: {err}")
    if card.arrives or not _has(card, r):
        if card.key == "hidden_flow":
            return State(OFF, card.missing)
        v = verdict or (guide.verdicts(r).get(card.block) if card.block else None)
        if v is not None and v.tone in ("orange", "red") and not card.arrives:
            # a warning about the missing data itself (for example no in-game scans):
            # kept as on the old page, never green
            return State(ATTENTION, v.text, v.tone, headline=v.headline)
        return State(card.missing.split(" ", 1)[0] if card.missing.startswith("[") else
                     UNKNOWN, card.missing)
    ts = vintage_of(card, r)
    when = _when(ts, now) if ts else ""
    stale = bool(ts and card.freshness != STATIC and now - ts > card.freshness)
    st = _reading(card, r, verdict)
    st.has_data = True
    st.vintage = f"{VINTAGE_WORD.get(card.key, 'computed')} {when}" if when else ""
    if card.key == "hidden_flow":
        st.mark, st.tone = OFF, None
        st.text = "D4 disabled. Last cached value: " + st.text
    if stale:
        st.mark, st.stale = STALE, True
        st.tone = "red" if st.tone == "red" else "orange"
        st.text = f"{age_text(now - ts)} old (limit {age_text(card.freshness)}). " + st.text
    return st


def _reading(card: Card, r: dict, verdict: guide.Verdict | None) -> State:
    if card.block:
        v = verdict or guide.verdicts(r).get(card.block) or guide.Verdict()
        tone = v.tone
        if tone == "green" and card.evidence in NEVER_GREEN:
            tone = None
        if tone in ("orange", "red"):
            mark = ATTENTION
        elif card.evidence in ("Measured", "Monitoring", "Operational"):
            mark = OK
        else:
            mark = ESTIMATED
        if card.key == "abr" and "collect" in v.text.lower():
            mark = COLLECTING
        return State(mark, v.text, tone, headline=v.headline)
    k = card.key
    if k == "selling":
        rows = [m for m in r.get("by_mode") or [] if m.get("posts")]
        posts = sum(int(m.get("posts") or 0) for m in rows)
        net = sum(int(m.get("net") or 0) for m in rows)
        from .fmt import format_money
        return State(OK, f"{posts} posts, net {format_money(net)} (all price modes).")
    if k == "gold":
        g = r.get("gold") or {}
        return State(OK, f"{g.get('rows', 0)} ledger rows from {g.get('characters', 0)}"
                         " character(s).")
    if k == "champion":
        run = r.get("global_run") or {}
        same = bool(run.get("settings_hash")) and \
            run.get("settings_hash") == r.get("settings_hash")
        return State(INFO, f"Published by app {run.get('app_version') or '?'}; settings hash"
                         f" {str(run.get('settings_hash') or '?')[:12]}"
                         + (" (the settings in use now)." if same else
                            " (the settings changed since: the next run uses the new ones)."))
    if k in ("recorded", "readiness"):
        rd = r.get("readiness") or {}
        status = rd.get("project_status") or "unknown"
        if k == "readiness":
            ready = (rd.get("gate") or {}).get("project_ready")
            return State(OK if ready else ATTENTION,
                         "READY" if ready else f"NOT READY (project status: {status}).",
                         None)
        c = (rd.get("track_status") or {}).get("C") or {}
        n = c.get("confirmatory_eligible", 0)
        if status != "evaluated":
            return State(UNKNOWN, f"Not measurable yet: {n} confirmatory-eligible"
                                  f" decision(s) recorded (project status: {status}).")
        return State(OK, f"{n} confirmatory-eligible decision(s) recorded.")
    if k == "tracks":
        from . import readiness10g as r10
        n = len(r10.APPROVED_MANIFESTS)
        return State(INFO, f"{len(r10.TRACKS)} tracks; approved manifests:"
                         f" {n if n else 'none'}; design hash"
                         f" {r10.PREREG_DESIGN_SHA256[:12]}.")
    if k == "review":
        from . import readiness10g as r10
        return State(INFO, f"{len(r10.RECONFIGURE_REVIEW)} rules: none proposes an economic or"
                         " calibration change; one proposes operational settings.")
    return State(UNKNOWN, card.missing)


# -- the status strip (report 41 §3.2) ------------------------------------------------
def strip(r: dict, market_name: str = "", now: float | None = None) -> list[tuple[str, str]]:
    """[(label, text)]: the strip above the tabs."""
    from . import readiness10g as r10
    now = time.time() if now is None else now
    run = r.get("run") or {}
    if run.get("published_at"):
        cut = run.get("computed_at")
        stats = ((f"{market_name}: " if market_name else "")
                 + f"last statistics run {_when(run['published_at'], now)}"
                 + (f", figures computed {time.strftime('%d-%m %H:%M', time.localtime(cut))}"
                    if cut else ""))
    else:
        stats = "[?] No statistics run yet for this market" + \
            (f" ({market_name})" if market_name else "")
    glob = r.get("global_run") or {}
    if glob.get("published_at"):
        global_text = f"newest run of any market {_when(glob['published_at'], now)}"
    else:
        global_text = "[?] No statistics run yet"
    rd = r.get("readiness") or {}
    if rd.get("error"):
        recorded = readiness = f"[X] Failed: {rd['error']}"
    elif rd.get("computed"):
        c = (rd.get("track_status") or {}).get("C") or {}
        recorded = f"{c.get('confirmatory_eligible', 0)} confirmatory-eligible (journal)"
        ready = (rd.get("gate") or {}).get("project_ready")
        readiness = ("READY" if ready else "NOT READY") + \
            f" (project status: {rd.get('project_status') or 'unknown'})"
    else:
        recorded = "[?] Not computed yet: open Model Lab"
        readiness = "[?] Not computed yet"
    confirm = "none" if not r10.APPROVED_MANIFESTS else \
        f"none evaluated ({len(r10.APPROVED_MANIFESTS)} approved manifest(s))"
    return [("Statistics", stats), ("Global", global_text), ("Recorded forecasts", recorded),
            ("Confirmatory evaluations", confirm), ("Readiness", readiness)]


# -- the extra sources of the page (read only) -----------------------------------------
def vintages(conn: sqlite3.Connection, region: str, scope: str) -> dict:
    """{kind: newest computed_at} of the stored checks (kpi_checks) of a market."""
    out: dict = {}
    try:
        for kind, at in conn.execute(
                "SELECT kind, MAX(computed_at) FROM kpi_checks WHERE region=? AND scope=?"
                " GROUP BY kind", (region, scope)):
            if at:
                out[kind] = int(at)
    except sqlite3.OperationalError:
        return out
    if "grade_tier" in out:
        out["tiers"] = out["grade_tier"]
    try:
        row = conn.execute("SELECT MAX(started_at) FROM addon_scans WHERE region=? AND"
                           " status='complete'", (region,)).fetchone()
        if row and row[0]:
            out["intrahour"] = int(row[0])
    except sqlite3.OperationalError:
        pass
    try:
        row = conn.execute("SELECT MAX(posted_at) FROM my_posts WHERE region=?",
                           (region,)).fetchone()
        if row and row[0]:
            out["promised"] = out["by_mode"] = int(row[0])
    except sqlite3.OperationalError:
        pass
    return out


_RUN_KEYS = ("run_id", "started_at", "computed_at", "published_at", "app_version",
             "settings_hash")


def last_run(conn: sqlite3.Connection, region: str, scope: str) -> dict:
    """The newest published statistics run of ONE market: its kpi_market_runs
    record joined to kpi_snapshot_runs (without the settings). {} when the
    market has no record of its own, also when other markets have runs or
    when the runs are older than the per-market records: a run of another
    market is never shown as this market's (review R1 of PR 143)."""
    try:
        row = conn.execute(
            "SELECT r.run_id, r.started_at, m.computed_at, m.published_at, r.app_version,"
            " r.settings_hash FROM kpi_market_runs m JOIN kpi_snapshot_runs r"
            " ON r.run_id = m.run_id WHERE m.region=? AND m.scope=?"
            " ORDER BY m.published_at DESC LIMIT 1", (region, scope)).fetchone()
    except sqlite3.OperationalError:
        return {}
    return dict(zip(_RUN_KEYS, row)) if row else {}


def global_run(conn: sqlite3.Connection) -> dict:
    """The newest published statistics run of any market (kpi_snapshot_runs):
    global context, shown apart and labelled global, and the production policy
    of the Champion card."""
    try:
        row = conn.execute(
            "SELECT run_id, started_at, computed_at, published_at, app_version, settings_hash"
            " FROM kpi_snapshot_runs ORDER BY published_at DESC LIMIT 1").fetchone()
    except sqlite3.OperationalError:
        return {}
    return dict(zip(_RUN_KEYS, row)) if row else {}


def gold(conn: sqlite3.Connection, region: str) -> dict:
    """{rows, characters, last_at} of the gold ledger of a region."""
    try:
        n, chars, last = conn.execute(
            "SELECT COUNT(*), COUNT(DISTINCT character), MAX(at) FROM gold_ledger"
            " WHERE region=?", (region,)).fetchone()
    except sqlite3.OperationalError:
        return {}
    return {"rows": int(n or 0), "characters": int(chars or 0),
            "last_at": int(last) if last else None}
