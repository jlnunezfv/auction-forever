# 06 — Decision Journal v2: Design (MVP first)

Phase 0 audit, 13-12-2026; **revised after the user's review** (point 4). **Design only. Not implemented.** It changes no price, no rule and no game action: it records what the addon recommended and what the player did, and lets the app attach the economic outcome later.

## 1. Why

Today only *posts* are logged (`Post.lua:Log:64-80`). Wait, Vendor, Disenchant and "did nothing" leave no trace (A3-01); the A/B arm, the reason, the shown chance and the policy version are not stored (A3-03, A1-02); the auction id is attached LIFO (A5-04); two pairing algorithms define truth (A2-24). Without per-opportunity records the Champion/Challenger comparison of 04 §4.6 cannot be made.

## 2. Things that must not be confused

| Concept | What it is | Logged as |
|---|---|---|
| **UI selection** | The player clicks an item, changes tab, re-selects it, or a search refreshes | **Not logged** (no row) |
| **Price revision** | The recommendation shown for the same opportunity changes (search answered, book moved, settings changed) | Counter `rev` on the opportunity; only the recommendation **at the moment of the action** is stored |
| **Economic opportunity** | One chance to turn a quantity of one item variant into gold: (character, market, item, suffix) while it sits in the bags and the player has evaluated it at the auction house | One opportunity row |
| **Decision** | What the player finally did with that opportunity | One decision row per action (normally one per opportunity) |

### 2.1 Opportunity life cycle (dedupe rules)

* **Opens** the first time Price Broker computes a recommendation for (character, market, item, suffix) with the item in the bags, and no open opportunity exists for that key.
* **Stays the same opportunity** across re-selections, tab switches, search refreshes, `/reload` (it is persisted) and AH re-opens within 6 hours.
* **Closes** when (a) the player posts (decision POST or OVERRIDE), (b) the item leaves the bags by vendor sale or disenchant (decision VENDOR / DISENCHANT, detected from the existing ledger hooks), (c) the recommendation was Wait and 6 hours pass without action (decision WAIT), or (d) otherwise 6 hours pass after the AH closed without action (decision NONE).
* A partial post closes the opportunity for the posted quantity; the remainder opens a new opportunity with `parent` = the old id when next evaluated.

## 3. MVP fields (the user's list; 16–20 added by the user on 13-12-2026)

| # | Field | Lua key | Notes |
|---|---|---|---|
| 1 | Opportunity ID | `o` | `<char>:<sessionStart>:<seq>` of the opening event |
| 2 | Decision ID | `d` | `<char>:<sessionStart>:<seq>`; `sessionStart` = login time, so ids stay unique even if a crash loses unsaved SavedVariables and `seq` rewinds |
| 3 | Timestamp | `t` | decision time (`time()`) |
| 4 | Data availability timestamp | `ta` | Data.lua `generatedAt` and the newest API snapshot time it contains |
| 5 | Market and item variant | `m`, `i`, `s` | market key, item id, suffix |
| 6 | Quantity | `q` | quantity acted on |
| 7 | Baseline candidate | `b` | Champion price (cheapest − minimum step for commodities; gear baseline per 04 §4.6) |
| 8 | Final recommendation | `r` | kind (POST/WAIT/VENDOR/DE), price, duration |
| 9 | Final player action | `a` | POST / OVERRIDE / WAIT / VENDOR / DISENCHANT / NONE, with price, qty, duration |
| 10 | Shown probability | `p` | only when it was estimated **for the price shown**; otherwise empty (never a placeholder) |
| 11 | Reason codes | `rc` | up to 3 from the closed list of §5 |
| 12 | Policy and configuration version | `pv` | addon version + `settings_hash` (crc32 of the pricing settings) |
| 13 | Experiment assignment | `x` | e.g. `rules:old`, written at decision time from the Data.lua entry |
| 14 | Execution reference | `e` | game auction id + attach method (`fifo`/`unique`/`none`), or the error text |
| 15 | Outcome reference and ground-truth level | app side | filled by the app (§8), never by Lua |
| 16 | Units listed below the recommended price | `ub` | from the search already on screen (sum of quantities of the levels below); empty if the search is not complete |
| 17 | Units listed at the same price | `ue` | same source; own units excluded and counted apart if known |
| 18 | Estimated daily demand | `dd` | the `d24` field already in Data.lua (units bought in a usual 24 h); empty if the entry has none |
| 19 | Data age | `ag` | seconds between `time()` and the Data.lua newest snapshot (from field 4); search age in seconds |
| 20 | Effective model and parameter versions | `mv` | Data.lua `formatVersion`, app version that generated it, and a hash of the exported settings blocks (`wall`, `gear`, cuts) |

Fields 16–20 are recorded **only when the data is already available** at decision time; no extra search, no new computation beyond summing the levels already on screen. Explicitly **not** in the MVP: the list of all candidate prices, full order books or price levels, search-state details. They can be added later as optional fields under a new `journal_version`.

## 4. Lua storage and the constant budget

* Each record is **one delimited string**, e.g. `"1|A1:1734090000:57|A1:1734090000:55|1734100000|1734099000,1734098400|pve_horde|12345||20|1519|POST,1519,24|POST,1519,20,24|0.62|BASE_UNDERCUT|2.5.0,9f3a1c2e|rules:new|987654,fifo"`. A SavedVariables file is loaded as one Lua chunk with at most 262,143 constants; one string per record costs **one constant** instead of ≈ 15–25 for a table row. 2,000 records ≈ 2,000 constants and ≈ 0.3–0.4 MB.
* `PriceBrokerForever.lua` also holds the post/buy logs and the gold ledger (`gold_max_rows` = 60,000 rows per character), whose real constant count is unknown: in-game case **I-04** measures it before PR 6 ships, and the journal cap is set from that measurement.
* `seq` and `sessionStart` are stored in SavedVariables; open opportunities are kept in a small table (one entry per open key).

## 5. Reason codes (closed list, extended only by adding)

`BASE_UNDERCUT`, `APP_PRICE`, `WALL`, `WALL_CAPPED_P75`, `FLOOR_WAIT`, `RESERVE_WAIT`, `CRAFT_FLOOR_WAIT`, `CRAFT_FLOOR_RAISE`, `GEAR_POST`, `GEAR_VENDOR`, `GEAR_DE`, `GEAR_WAIT`, `NO_DATA`, `STALE_DATA`, `SEARCH_INCOMPLETE`, `USER_PRICE`, `USER_MODE`.

## 6. Buffer full and loss of sync: no silent loss

| Situation | Behaviour |
|---|---|
| Normal | Records are removed from the ring **only** after the app's Imported note confirms `through = <highest imported id>` for that character. |
| Ring at 75 % (1,500 unimported) | Yellow line in the load message and on the Price Broker tab: "Decision journal 75 % full — run Import in-game in the app". |
| Ring at 100 % (2,000 unimported) | New decisions are **not** written as full records and old unimported records are **not** deleted. Each new decision increments an overflow counter `{from, to, n, byAction}`; `seq` keeps advancing. Red warning on every AH open. Posting is never blocked. |
| App import | The app stores records, then checks `seq` per (character, sessionStart): every missing number must be covered by an overflow counter. Covered gaps are stored as "detail lost: overflow (n decisions)"; **uncovered gaps** as "detail lost: unknown cause (possible crash before save)", shown on the Log page and the data light. |
| Crash or disconnect before SavedVariables are written | The game keeps the previous file; records of that session are lost. The next session has a new `sessionStart`, so ids never collide. The app can report "session with no records" **only when some other evidence of the session reached it** (a later ledger row, a mail, an API-seen auction). |
| Imported note lost or stale | Records stay in the ring (worst case: the overflow path); re-import is idempotent (`INSERT OR IGNORE` on the decision id). |

### 6.1 Limits of loss detection (stated plainly)

WoW writes SavedVariables only at logout, `/reload` or a clean exit. Everything the addon recorded since the last save lives only in memory until then. Therefore:

* Losses before a save **can be undetectable**: if the client crashes and nothing from that session ever reaches the app by another path (ledger row saved later, mail, API snapshot of a posted auction), the app cannot know the session existed.
* The design guarantees that **every loss it can see is reported** (seq gaps, overflow counters, sessions evidenced by other data) and that **nothing already saved is deleted before import**. It does **not** guarantee complete detection, and no report may claim it.
* Reports that use the journal show the share of posts (from mails and the API) that have no decision row, as an indirect measure of undetected loss.

## 7. SQLite schema (addon.db, migration 23, additive)

```sql
CREATE TABLE IF NOT EXISTS dj_opportunity (
    region TEXT NOT NULL, opportunity_id TEXT NOT NULL,
    parent_id TEXT, character TEXT NOT NULL, market TEXT,
    item_id INTEGER NOT NULL, suffix TEXT NOT NULL DEFAULT '',
    opened_at INTEGER NOT NULL, closed_at INTEGER, close_kind TEXT,
    revisions INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (region, opportunity_id)) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS dj_decision (
    region TEXT NOT NULL, decision_id TEXT NOT NULL, opportunity_id TEXT NOT NULL,
    journal_version INTEGER NOT NULL,
    at INTEGER NOT NULL, data_generated_at INTEGER, data_snapshot_at INTEGER,
    imported_at INTEGER NOT NULL,
    market TEXT, item_id INTEGER NOT NULL, suffix TEXT NOT NULL DEFAULT '', quantity INTEGER,
    baseline_price INTEGER,
    units_below INTEGER, units_same INTEGER, daily_demand REAL,
    data_age_s INTEGER, search_age_s INTEGER, model_versions TEXT,
    rec_kind TEXT, rec_price INTEGER, rec_duration_h INTEGER,
    action TEXT NOT NULL, action_price INTEGER, action_qty INTEGER, action_duration_h INTEGER,
    shown_chance REAL,                     -- NULL when nothing was estimated for the shown price
    reasons TEXT,                          -- comma-separated codes
    addon_version TEXT, settings_hash TEXT, arms TEXT,
    auction_id INTEGER, auction_id_method TEXT, exec_result TEXT,
    raw TEXT NOT NULL,                     -- the original record string (audit trail)
    PRIMARY KEY (region, decision_id)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS dj_decision_item ON dj_decision (region, item_id, suffix, at);

CREATE TABLE IF NOT EXISTS dj_outcome (              -- versioned, append-only
    region TEXT NOT NULL, decision_id TEXT NOT NULL, horizon_h INTEGER NOT NULL,
    version INTEGER NOT NULL,
    sold_qty INTEGER, gross INTEGER, cut INTEGER, deposit_lost INTEGER,
    vendor_gold INTEGER, de_value INTEGER, held_qty INTEGER,
    evidence TEXT NOT NULL,                -- L1/L2/L3/L4 (02 §6)
    pair_method TEXT,                      -- auction_id / fifo / ledger / none
    reason TEXT NOT NULL,                  -- first / late_mail / pairing_fix / label_fix
    computed_at INTEGER NOT NULL, code_version TEXT,
    PRIMARY KEY (region, decision_id, horizon_h, version)) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS dj_gap (
    region TEXT NOT NULL, character TEXT NOT NULL, session_start INTEGER NOT NULL,
    seq_from INTEGER NOT NULL, seq_to INTEGER NOT NULL, cause TEXT NOT NULL, n INTEGER,
    found_at INTEGER NOT NULL,
    PRIMARY KEY (region, character, session_start, seq_from)) WITHOUT ROWID;
```

`my_posts` gains a nullable `decision_id` (additive). `rec_journal` stays (app-side view). Migration 23 changes or deletes no existing row; old app versions ignore the new tables.

## 8. Outcomes and late reconciliation

* The statistics run computes `dj_outcome` at horizons 24 h, 72 h and 168 h after the decision, from: mail result by auction id (L1), the single shared pairing algorithm (L1/L2), ledger vendor/disenchant rows (L1), bag snapshot for held quantity.
* A later mail, a pairing fix or a label correction **adds a new version** with its `reason`; old versions are never updated or deleted. Reports read the latest version and can show the revision history of any outcome.
* Outcomes are recomputed until horizon + 7 days (mail can arrive late), then frozen unless a code change adds a `pairing_fix` / `label_fix` version.

## 9. Retention and size

Lua: ≤ 2,000 records, removed only after import. SQLite: ≈ 400 B per decision + ≈ 100 B per outcome version; at 100 decisions/day ≈ 25–30 MB/year; kept indefinitely (it is the ground truth), excluded from the 30-day history retention.

## 10. Tests

* Lua mock harness: dedupe (re-select, tab switch, search refresh and `/reload` keep one opportunity); every decision kind written; shown chance empty when not estimated; FIFO auction id with two posts in < 1 s (A5-04 regression); 75 % / 100 % warnings; overflow counter; nothing deleted before `through`.
* Python: parser of every record version; idempotent import; seq-gap detection (covered and uncovered); outcome versions append-only; point-in-time rule (an outcome uses only events after the decision).
* In game: S-01, S-10, S-16, S-21 extended with "one opportunity and one decision row" checks; I-04 sets the cap.

## 11. Implementation (see 10)

* **PR 6 — Journal MVP**: migration 23 (21 is PR 4's auction-id evidence, 22 is reserved for PR 5), importer, gap detection; addon writes POST and OVERRIDE decisions with the MVP fields and the FIFO auction id.
* **PR 8 — Full decision coverage**: opportunity life cycle, WAIT / VENDOR / DISENCHANT / NONE, overflow path.
* **PR 9 — Unified outcomes and accounting** builds `dj_outcome` on top.
