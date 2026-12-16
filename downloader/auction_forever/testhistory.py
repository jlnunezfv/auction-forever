"""In-game test results recorded before the Test Center (10G.2-A, docs/audit/27
§17.7): historical evidence with its original source and limits.

Transcribed from the project's result documents, as they were written:
`P0_results.md` (Phase 0 part A/B and the Decision Journal 2.8.0 checks) and
the Spanish test sheet `J_pruebas_en_juego_2.10.0.md` version 3 (results of
14-12-2026). Nothing here is upgraded: a result keeps the word it was
recorded with, and its provenance says how it was checked. None of these
rows went through the Test Center, so none has a run id, a package identity,
an independent review or a Product Owner acceptance recorded by the app.

Provenance values:
  hand_recorded              the player's report in the thread, written down
  sv_copy_checked_by_claude  Claude read a copy of the saved file (or the
                             buy trace in it) and wrote the verdict down
"""

from __future__ import annotations

import sqlite3

P0 = "phase0/P0_results.md"
J210 = "phase0/J_pruebas_en_juego_2.10.0.md (version 3)"
HAND = "hand_recorded"
SV = "sv_copy_checked_by_claude"
NO_RUN = ("no run id, no package identity, no independent review or acceptance recorded by"
          " the app; verdict written by hand")

# test_id, session, recorded_on, addon_version, result, evidence, source, provenance
RESULTS: tuple = (
    ("I-03", "P0 part A", "2026-12-13", "Price Broker 2.4.0", "pass",
     "load line OK, no red line (player, 13:40)", P0, HAND),
    ("I-04", "P0 part A", "2026-12-13", "Price Broker 2.4.0", "pass",
     "11,278 unique constants in a read-only copy of PriceBrokerForever.lua (threshold"
     " < 150,000)", P0, SV),
    ("I-04", "P0 re-measure before PR 6", "2026-12-13", "Price Broker 2.7.0", "pass",
     "11,427 unique constants in a fresh read-only copy (saved 14:39)", P0, SV),
    ("S-12", "P0 part A", "2026-12-13", "Price Broker 2.4.0", "n/a",
     "Forever shows no confirmation dialog when posting from Price Broker (player,"
     " screenshot)", P0, HAND),
    ("S-14", "P0 part A", "2026-12-13", "Price Broker 2.4.0", "n/a",
     "the Price Broker post went out directly, nothing pending a Blizzard confirmation could"
     " take over (player)", P0, HAND),
    ("B-01", "P0 part B", "2026-12-13", "Price Broker 2.4.1 rc", "pass",
     "trace quote? -> quote -> confirm -> bought 14:22; buyLog 2 x Silverleaf at 14c; gold"
     " down by the shown amount (player)", P0, SV),
    ("B-07", "P0 part B", "2026-12-13", "Price Broker 2.4.1 rc", "pass",
     "counter pve_horde:765::list n = 2, 0 units still wanted", P0, SV),
    ("B-03", "P0 part B", "2026-12-13", "Price Broker 2.4.1 rc", "pass",
     "1500 units of Linen refused (refused underLimit 14:20:06), nothing sent", P0, SV),
    ("B-05", "P0 part B", "2026-12-13", "Price Broker 2.4.1 rc", "not_executed",
     "needs a second person", P0, HAND),
    ("B-15", "P0 part B", "2026-12-13", "Price Broker 2.4.1 rc", "pass",
     "quote 14:20:50, Confirm 68 s later refused, quote cancelled, nothing bought", P0, SV),
    ("J-01", "Journal 2.8.0", "2026-12-14", "Price Broker 2.8.0", "pass",
     "journal installed, 3 loads, 0 errors in the records", P0, SV),
    ("J-02", "Journal 2.8.0", "2026-12-14", "Price Broker 2.8.0", "pass",
     "POST at the recommendation, link explicit, confirmed auction (single)", P0, SV),
    ("J-03", "Journal 2.8.0", "2026-12-14", "Price Broker 2.8.0", "pass",
     "OVERRIDE USER_PRICE, recommendation kept, confirmed", P0, SV),
    ("J-04", "Journal 2.8.0", "2026-12-14", "Price Broker 2.8.0", "pass",
     "two posts 2 s apart: two decisions, each explicit and confirmed single", P0, SV),
    ("J-05", "Journal 2.8.0", "2026-12-14", "Price Broker 2.8.0", "n/a",
     "no confirmation dialog in Forever: no not_sent record", P0, SV),
    ("J-06", "Journal 2.8.0", "2026-12-14", "Price Broker 2.8.0", "not_verified",
     "Blizzard-tab posts leave no record; absence cannot be proven from the file", P0, SV),
    ("J-07", "Journal 2.8.0", "2026-12-14", "Price Broker 2.8.0", "pass",
     "opportunity opened in one session, decision after /reload in another", P0, SV),
    ("J-08", "Journal 2.8.0", "2026-12-14", "Price Broker 2.8.0", "pass",
     "Data.lua journalAck with the exact stored ranges; waiting 2 after /reload (player)",
     P0, SV),
    ("J-09", "Journal 2.8.0", "2026-12-14", "Price Broker 2.8.0", "deferred",
     "deferred by the Product Owner: needs another character", P0, HAND),
    ("J-10", "Journal 2.8.0", "2026-12-14", "Price Broker 2.8.0", "pending",
     "needs 1-2 days of play", P0, HAND),
    ("J-11", "Journal 2.8.0", "2026-12-14", "Price Broker 2.8.0", "pass",
     "post with journal = 0 and no decision; capture back on; earlier records kept", P0, SV),
    ("J-19", "Journal 2.10.0 v3", "2026-12-14", "Price Broker 2.10.0", "pass",
     "20 open opportunities of the older version closed UNRESOLVED interrupted; the app"
     " import check was still pending", J210, SV),
    ("S-01", "Journal 2.10.0 v3", "2026-12-14", "Price Broker 2.10.0", "pass",
     "one Linen opportunity through every step, one OVERRIDE post record confirmed", J210, SV),
    ("S-01b", "Journal 2.10.0 v3", "2026-12-14", "Price Broker 2.10.0", "pass",
     "second record links to the same opportunity, nothing counted as new", J210, SV),
    ("J-12", "Journal 2.10.0 v3", "2026-12-14", "Price Broker 2.10.0", "pass",
     "VENDOR Stag Meat x7 confirmed with exact gold (2s 10c), bags 7 -> 0", J210, SV),
    ("J-13", "Journal 2.10.0 v3", "2026-12-14", "Price Broker 2.10.0", "pass",
     "VENDOR Wildvine x5 confirmed then reversed at buyback", J210, SV),
    ("J-13b", "Journal 2.10.0 v3", "2026-12-14", "Price Broker 2.10.0", "pass",
     "two identical sales and buybacks both unknown (ambiguous), none guessed", J210, SV),
    ("J-14", "Journal 2.10.0 v3", "2026-12-14", "Price Broker 2.10.0", "n/a_repeat",
     "the item had been looked at within 7 days: wrong item chosen in the plan", J210, SV),
    ("S-16", "Journal 2.10.0 v3", "2026-12-14", "Price Broker 2.10.0", "not_executed",
     "the planned item was not in the bags", J210, SV),
    ("S-10", "Journal 2.10.0 v3", "2026-12-14", "Price Broker 2.10.0", "repeat",
     "spoiled: journal off (J-20) interrupted every open opportunity", J210, SV),
    ("J-17", "Journal 2.10.0 v3", "2026-12-14", "Price Broker 2.10.0", "repeat",
     "spoiled by the same journal off: will end interrupted, not left_bags", J210, SV),
    ("J-20", "Journal 2.10.0 v3", "2026-12-14", "Price Broker 2.10.0", "partial",
     "no VENDOR with the journal off (correct); closing of the 27 interrupted openings not"
     " yet seen", J210, SV),
)

LIMITS = {
    HAND: "the player's report only; " + NO_RUN,
    SV: "checked by Claude on a copy of the saved file (not by the app's own import of a"
        " test run); " + NO_RUN,
}


def seed(conn: sqlite3.Connection) -> int:
    """Store RESULTS in test_result_hist. Idempotent: existing rows are kept
    as they are (never overwritten). Returns the number of new rows."""
    before = conn.execute("SELECT COUNT(*) FROM test_result_hist").fetchone()[0]
    conn.executemany(
        "INSERT OR IGNORE INTO test_result_hist (test_id, session, recorded_on, addon_version,"
        " result, evidence, source, provenance, limits) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [(*r, LIMITS[r[7]]) for r in RESULTS])
    return conn.execute("SELECT COUNT(*) FROM test_result_hist").fetchone()[0] - before


def rows(conn: sqlite3.Connection) -> list[dict]:
    """The historical results, oldest session first."""
    try:
        cur = conn.execute("SELECT test_id, session, recorded_on, addon_version, result,"
                           " evidence, source, provenance, limits FROM test_result_hist"
                           " ORDER BY recorded_on, session, test_id")
    except sqlite3.OperationalError:
        return []
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]
