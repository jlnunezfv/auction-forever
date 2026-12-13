# 06 — Decision Journal v2: Design

Phase 0 audit, 13-12-2026. **Design only. Not implemented.** Implementation needs the user's approval and goes in small PRs (§12). It changes no price, no rule and no game action: it only records what the addon showed and what the player did.

## 1. Why

Today the project cannot answer "did this rule earn more gold per opportunity?" because:

* only *posts* are logged (`Post.lua:Log:64-80`); Wait, Vendor, Disenchant, Skip and user overrides leave no trace (A3-01);
* the A/B arm, the rule that fired, the chance shown and the policy version are not stored (A3-03, A1-02);
* the auction id is attached LIFO (A5-04), and two pairing algorithms define "truth" (A2-24);
* `rec_journal` stores what the *app* recommended at export, not what the *addon* showed at decision (A3-27).

## 2. Functional design

An **opportunity** is created each time Price Broker evaluates an item for the player: selecting a bag item, opening the next queue item, or the Broker Buy tab selecting an entry. For each opportunity the addon records:

1. Context: time, character, realm, market, item/suffix, quantity in bags, commodity flag, the book summary (cheapest, 3 price levels, units ahead, own units), search state and age, Data.lua `generatedAt`.
2. Every candidate the rules produced, not only the winner: baseline (cheapest − min step), app price, Smart result, wall rule, gear plan (AH/vendor/DE values and EVs), floors, craft floor, with the chance shown for each.
3. The decision shown and its **reason code** (§5), the chance and EV actually displayed, the A/B arm(s) and the policy version.
4. The player's action: POST (price, qty, duration), OVERRIDE (typed price/mode), WAIT, VENDOR, DISENCHANT, SKIP (moved to the next item without acting), and the server result (posted / error).

Outcomes are attached by the app later (§8): mail results, vendor sales and disenchants from the gold ledger and bag snapshots, inventory still held at the horizon.

The player sees nothing new except a status line `journal on (N today)` in the load line (rule [[addon-load-message-rule]]).

## 3. Identifiers

* `decision_id` = `<characterGUID-suffix>:<unix time>:<seq>` built in Lua, unique per character; `seq` is a per-session counter stored in SavedVariables (survives `/reload`).
* `opportunity_id` = the first `decision_id` of an item selection; re-renders of the same selection (search updates) reuse it and bump `revision`.
* Posts carry `decision_id`; the created auction id is attached by **FIFO with a matching (item, qty, price) key** (fixes A5-04), and `NoteAuctionID` records the match method.

## 4. Versioning

* `journal_version` (integer, starts at 1) in every record; the importer accepts versions it knows and stores unknown fields in `extra_json`.
* `policy_version` = addon version + Data.lua `generatedAt` + `settings_hash` (crc32 of the sorted settings that affect pricing).
* `arms` = compact string, e.g. `rules:old;objective:A`; written by Lua at decision time from the Data.lua entry, never recomputed later.

## 5. Reason codes (closed list, extended only by adding)

`BASE_UNDERCUT`, `APP_PRICE`, `WALL`, `WALL_CAPPED_P75`, `FLOOR_WAIT`, `RESERVE_WAIT`, `CRAFT_FLOOR_WAIT`, `CRAFT_FLOOR_RAISE`, `GEAR_POST`, `GEAR_VENDOR`, `GEAR_DE`, `GEAR_WAIT`, `NO_DATA`, `STALE_DATA`, `SEARCH_INCOMPLETE`, `USER_PRICE`, `USER_MODE`, `BUY_FLIP`, `BUY_LIST`, `BUY_CRAFT`, `BUY_CAP_REACHED`.

## 6. Python ↔ Lua contract

SavedVariables `PriceBrokerForeverDB.journal` (Lua table, append-only ring):

```lua
journal = {
  version = 1,
  seq = 1234,            -- next sequence number
  rows = {               -- newest last; capped (§9)
    { v=1, id="A1B2:1734100000:57", opp="A1B2:1734100000:55", rev=2,
      at=1734100000, ch="Name", rl="Realm", mk="pve_horde",
      it=12345, sx="", q=20, cm=1,
      bk={ lo=1520, l2=1530, l3=1600, ah=380, own=0, st="done", age=4 },
      dg=1734090000, pv="2.5.0", sh="9f3a1c2e", arms="rules:new",
      cand={ base={1519,0.62}, app={1600,0.41}, smart={1519,0.62}, wall={1599,0.48} },
      shown={ price=1519, chance=0.62, dur=24, reason="BASE_UNDERCUT" },
      act={ kind="POST", price=1519, q=20, dur=24, res="posted", auc=987654, how="fifo" },
    },
  },
  imported = { through = "A1B2:1734100000:40" },  -- written by the app's Imported note
}
```

Short keys keep the file small (A5-13: Data.lua is already at 27 % of Lua's 262,143-constant limit; SavedVariables have the same limit). Every numeric value is an integer copper or a chance with 3 decimals.

## 7. Data model and SQLite schema (addon.db, new migration 21)

```sql
CREATE TABLE IF NOT EXISTS dj_decision (
    region        TEXT NOT NULL,
    decision_id   TEXT NOT NULL,
    opportunity_id TEXT NOT NULL,
    revision      INTEGER NOT NULL DEFAULT 0,
    journal_version INTEGER NOT NULL,
    at            INTEGER NOT NULL,      -- event time (game clock)
    imported_at   INTEGER NOT NULL,      -- availability time
    character     TEXT NOT NULL,
    realm         TEXT,
    market        TEXT,
    item_id       INTEGER NOT NULL,
    suffix        TEXT NOT NULL DEFAULT '',
    quantity      INTEGER,
    commodity     INTEGER,
    book_lowest   INTEGER, book_l2 INTEGER, book_l3 INTEGER,
    units_ahead   INTEGER, own_units INTEGER,
    search_state  TEXT, search_age_s INTEGER,
    data_generated_at INTEGER,
    addon_version TEXT, settings_hash TEXT, arms TEXT,
    shown_price   INTEGER, shown_chance REAL, shown_duration_h INTEGER,
    reason        TEXT NOT NULL,
    action        TEXT,                  -- POST/OVERRIDE/WAIT/VENDOR/DISENCHANT/SKIP/BUY/NONE
    action_price  INTEGER, action_qty INTEGER, action_duration_h INTEGER,
    action_result TEXT,                  -- posted / error text / NULL
    auction_id    INTEGER,
    auction_id_method TEXT,              -- fifo / unique / none
    extra_json    TEXT,
    PRIMARY KEY (region, decision_id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS dj_decision_item ON dj_decision (region, item_id, suffix, at);
CREATE INDEX IF NOT EXISTS dj_decision_opp ON dj_decision (region, opportunity_id);

CREATE TABLE IF NOT EXISTS dj_candidate (
    region      TEXT NOT NULL,
    decision_id TEXT NOT NULL,
    rule        TEXT NOT NULL,           -- base/app/smart/wall/gear_ah/gear_vendor/gear_de/floor/craft_floor
    price       INTEGER,
    chance      REAL,
    ev          INTEGER,                 -- copper, when the rule computes one
    PRIMARY KEY (region, decision_id, rule)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS dj_outcome (
    region      TEXT NOT NULL,
    decision_id TEXT NOT NULL,
    horizon_h   INTEGER NOT NULL,        -- 24 / 72 / 168
    sold_qty    INTEGER, gross INTEGER, cut INTEGER,
    deposit_lost INTEGER, vendor_gold INTEGER, de_value INTEGER,
    held_qty    INTEGER,                 -- still in bags/listed at the horizon
    evidence    TEXT NOT NULL,           -- L1/L2/L3/L4 (02 §6)
    pair_method TEXT,                    -- auction_id / fifo / ledger / none
    computed_at INTEGER NOT NULL,
    PRIMARY KEY (region, decision_id, horizon_h)
) WITHOUT ROWID;
```

`my_posts` gains a nullable `decision_id` column (additive). `rec_journal` stays as is (it is the app-side view; the two are joined by item and time).

## 8. Reconciliation

1. Import (`ownresults.import_broker`): insert `dj_decision` and `dj_candidate` with `INSERT OR IGNORE` (idempotent, test I-09). Post rows also go to `my_posts` with `decision_id`.
2. Outcome job (statistics run, after mails): for each decision older than the horizon, compute `dj_outcome` from: `my_auction_results` by `auction_id` (L1), else FIFO pairing with the single shared algorithm (A2-24 fix), else gold ledger vendor rows for VENDOR, bag snapshots for held quantity. Rows are recomputed until the horizon + 48 h, then frozen.
3. Truncation check: a gap in `seq` between imports raises a warning on the Log page and the data light (A2-27).

## 9. Retention and storage

* Lua ring: 2,000 rows (≈ 2–3 weeks at the observed rate), pruned only after the app's Imported note confirms `through`; rows never pruned before import (fixes the A2-27 pattern for this log).
* Size: ≈ 250–350 bytes per row in SavedVariables (≈ 60–90 Lua constants each) → 2,000 rows ≈ 0.6 MB, ≈ 150 k constants worst case. **This is too close to the 262,143 limit together with the other logs**, so the cap is enforced by constants, not rows: the writer drops `cand` detail beyond the shown candidate when the ring exceeds 1,200 rows, and the load line warns at 80 %. The real-file constant count is checked in test I-04 first.
* SQLite: ≈ 300 B per decision + 4 candidates × 60 B + 3 outcomes × 80 B ≈ 0.8 kB; at 100 decisions/day ≈ 30 MB/year. Kept indefinitely (it is the project's ground truth); excluded from the 30-day retention.

## 10. Migration

Migration 21: additive (`CREATE TABLE IF NOT EXISTS`, `ALTER TABLE my_posts ADD COLUMN decision_id TEXT`). No existing row is changed or deleted. Downgrade: old app versions ignore the new tables and column; old addons simply do not write `journal`. A backup is taken before the migration as today.

## 11. Test plan

* Lua (mock harness): every reason code reachable; a Wait, a Vendor and a Skip produce rows; arm copied from the entry; FIFO auction-id attach with two posts in < 1 s (A5-04 regression); ring cap by constants; `seq` survives `/reload`.
* Python: import idempotent; unknown fields to `extra_json`; seq gap warning; outcome computation per evidence level with fixtures for sold, expired, cancelled, vendor, held; point-in-time invariance (outcome uses only data after the decision).
* In game: S-01, S-10, S-16, S-21 extended with "journal row present and correct".
* Performance: import of 2,000 rows < 1 s; statistics run +< 2 s.

## 12. Incremental implementation (each a separate PR, each reversible)

1. Schema migration 21 + importer + tests (no addon change; tables stay empty).
2. Addon: journal ring for POST and OVERRIDE only, FIFO auction id, arm and reason code (PB 2.5.0).
3. Addon: WAIT / VENDOR / DISENCHANT / SKIP and candidates.
4. App: outcome job and a read-only "Decisions" table on the Checks page.
5. Rules A/B and Checks read arms from the journal instead of the hash (after the current pilot ends).
