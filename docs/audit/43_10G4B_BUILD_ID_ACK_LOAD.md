# 43. 10G.4-B (2 of 2): addon build id and the journal ack-load record

Status: **implementation PR, unmerged.** It merges only after an independent review and the
Product Owner's authorization of the exact SHA, and after 10G.4-A (report 40). No version bump:
Price Broker stays 2.12.0 and the Scanner 1.10.0 until a release PR.

PO decision (18-12, decision 3, 10G.4-B): include the addons' build identifier and the record of
when the game loads the journal acknowledgement, so both can be verified from the saved files.

Plan reference: `/mnt/project-files/phase0/pr10g4/PLAN_10G4_G2.md` §2.4, gaps **A-2** and **I-1**.

## 1. A-2: build identity

**Gap.** rc1 to rc4 all said 2.12.0. S1 could not prove from files which candidate was
installed.

**Change.**

| Where | What |
|---|---|
| `.toc` of both addons | New line `## X-Build: dev` (a copy not built by the workflow says `dev`). |
| `.github/workflows/build-addon.yml` | New step before packing: writes the short commit (`pull_request.head.sha` or `github.sha`, 7 characters) into `## X-Build` of both `.toc`; fails if the line is missing. After the upload (main and manual runs) it downloads both artifacts again and checks each packed `.toc` says the same build, with a notice per file on the run summary; an error otherwise. |
| Price Broker `Core.lua` | `ns.BUILD` from the `.toc`; `ns.ScannerBuild()` reads the Scanner's version and build. Load line: `Price Broker Forever v2.12.0 (build abc1234) loaded - ...`. |
| Scanner `Core.lua` | `ns.BUILD`; load line `v1.10.0 (build abc1234) loaded`; `/afs diag` "Version 1.10.0 (build abc1234), saved file format 2." |
| Diagnostics (`/pbf diag`, `DiagUI.Report` "Copy report") | Price Broker version with its build; the Scanner's version and build; the journal ack-load line of this load. |
| Test Center records | `run_start` and `session` payloads get the build as their **last** value (new position; earlier values unchanged). |
| App, Sync & health | `_addon_versions` reads the build from those records; Versions says "newest evidence written by 2.12.0 (build abc1234)". |

The journal's own records are unchanged (record v2, 54 fields): the build of each load is in its
ack-load line (§2), which carries the session id the records of that load also carry.

**How to verify from files.** In `PriceBrokerForever.lua` (SavedVariables): the last value of
any `session` or `run_start` tev record, and the last field of each `dj.ackLoads` line. In the
installed addon folder: `## X-Build` of each `.toc`. In chat: the load line.

**Checked in a package produced by the workflow (PO 18-12).** Manual run 50347877701 of
`build-addon.yml` on this branch at `0cde05c`: the step "Check the build id in the packed
addons" read the `.toc` files from the uploaded artifacts (Price Broker artifact 17250136601,
Scanner artifact 17248314411) and reported `packed/PriceBrokerForever/PriceBrokerForever/PriceBrokerForever.toc: ## X-Build: 0cde05c`
and `packed/AuctionForeverScanner/AuctionForeverScanner.toc: ## X-Build: 0cde05c`. An earlier
manual run (50346118139, `82975a4`) packed with the same write step; its zips could not be
opened from the container (download host not allowed), which is why the check now runs inside
the workflow.

## 2. I-1: when the game loads the journal acknowledgement

**Gap.** The game never recorded that it loaded a `journalAck`. The app could only infer it
from records leaving the ring, and the ring also keeps the newest acknowledged records
(`KEEP_ACKED`, 7 days).

**Change.** At each load, `Journal.Start` appends one line to `dj.ackLoads` (newest 50 kept):

```
L|<session>|<at>|<generatedAt>|<acked>|<released>|<ringBefore>|<ringAfter>|<version>|<build>|<state>
```

* `generatedAt`: the Data.lua (app data) the load read; 0 = no app data loaded.
* `state` (PO 18-12: loading Data.lua, loading a valid acknowledgement with no match and
  applying one that acknowledges records must be told apart):

| state | Meaning |
|---|---|
| `no_data` | no app data loaded: nothing could be acknowledged |
| `no_ack` | app data loaded; it holds no journal acknowledgement for this install |
| `ack_invalid` | an acknowledgement for this install that is not a table (unreadable) |
| `no_match` | a valid acknowledgement for this install that named none of the records in the game |
| `applied` | a valid acknowledgement that named at least one record (`acked` > 0) |

* `acked`: records of the ring that the acknowledgement named; `released`: records removed from
  the ring at this load; `ringBefore` / `ringAfter`: ring size before and after.

It is **not a journal record**: it is not in the ring, has no sequence number, is never
acknowledged and changes no record's meaning. The ring logic (`IsAcked`, `KEEP_ACKED`) is
unchanged.

**App.** `decisionjournal.import_journal` keeps the lines per install in `meta`
(`dj_ack_loads:<region>:<install>`, newest 200, deduplicated by session + time; no migration).
`Report.ack_loads` counts the new ones; a line with another number of fields or an unknown
state is not kept. Sync & health > Decision Journal shows the newest line of each install in
words of its own for each state (`synchealth.ack_load_text`), with the Price Broker version and
build, or "not observed yet".

Stage 7 for the journal is therefore observed late, as for the Test Center: after the game's
next save and the app's next import.

## 3. Tests

Addon (`addon/tests`, 649 with lupa 2.8):

* `test_build_id.py`: both `.toc` say `dev`; the workflow step writes the commit before packing;
  a copy with `X-Build: abc1234` prints `(build abc1234)` and sets `ns.BUILD`.
* `test_journal.py::test_each_load_records_the_receipt_it_applied`: three posts, an ack of 1
  and 3, a reload 8 days later: the line names the session, the Data.lua `generatedAt`, 2
  acknowledged, 2 released, ring before / after, build `dev`, state `applied`; no line enters
  the ring.
* `test_journal.py::test_ack_load_states_tell_data_ack_and_matches_apart`: app data without
  an acknowledgement (`no_ack`), a valid acknowledgement of another session (`no_match`), an
  unreadable one (`ack_invalid`), one of another install only (`no_ack`).
* Load-line, `/afs diag` and Test Center `run_start` tests updated for the build.

App (`downloader/tests`):

* `test_journal_ack_load.py`: parsing and bad lines (field count, unknown state); repeated
  import keeps each line once; no journal row is created; each of the five states has its own
  words; Sync & health shows the newest line, or "not observed yet".

Local: addon 650 OK; app 1,291 passed, 13 skipped (after merging main with G2); ruff clean.

## 4. Not in this PR

* Won mails (report 42, PR 144).
* Reading `dj.ackLoads` in the 10G.4-A week report (criterion C3, "stage 7 seen for every run"):
  report 40 can read `decisionjournal.ack_loads` once both are merged.
* No release: the build id first appears in the build of main after the merge.

## 5. Independent review

Review of 04a10c3 by a fresh agent: `/mnt/project-files/phase0/pr10g4/reviews/pr146_review.md`.
0 P0, 0 P1, 5 P2. It confirmed that the WoW client returns custom `.toc` fields through
`GetAddOnMetadata` only when they start with `X-` (to be seen in game), that no app reader
depends on the payload length of `run_start` / `session`, and that hashes of existing records
are unchanged.

| Finding | Resolution |
|---|---|
| P2-1 a failure to keep the ack-load lines made the journal import look failed | fixed: caught, reported as a warning, read again next import |
| P2-2 region-less lookup keyed by install only | fixed: "region:install" without a region |
| P2-3 metadata of a missing Scanner could raise on some clients | fixed: `pcall`; text "not installed" |
| P2-4 wording "applied the receipt" when nothing was acknowledged | fixed in game and app; test added |
| P2-5 workflow guard test is text only | fixed later: the workflow checks the packed `.toc` itself (§1, run 50347877701) |

Second review, after the states and the package check (`c0162bf`, reviews/pr146_review2.md):
0 P0, 0 P1, 5 P2. Each of the PO's three cases (Data.lua loaded without an acknowledgement for
this install, a valid acknowledgement with no match, an applied acknowledgement) has its own
state in the saved line and its own words in Sync & health.

| Finding | Outcome |
|---|---|
| P2-1 a line stored without a state read as "applied" | fixed: its own words ("did not record what it found"), test added |
| P2-2 state from `dj.install`, counts from each record's own install | accepted: one install per saved file; cannot differ in practice |
| P2-3 `ack_invalid` is a shallow check | accepted: the app writes the acknowledgement; anything not a table is flagged |
| P2-4 package check detects but does not gate; one `.toc` would pass | partly fixed: every `.toc` in the checkout must be found in the packages; gating stays with the write step before the upload |
| P2-5 Data.lua without `generatedAt` shows 1970 in game | accepted: cosmetic, the app always writes it |
