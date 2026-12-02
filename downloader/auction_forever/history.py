"""Price and sales history in a local SQLite database (data/history.db).

Every time Blizzard publishes new data for an auction house (about once an
hour) one "snapshot" is recorded:

* item_snapshots: per item, what was listed at that moment (lowest price,
  median price, quantity, number of auctions). This is the price history and
  "how many are on the AH" history, at intraday resolution.
* auctions: every individual auction, with when it was first and last seen.
  When an auction disappears before its time ran out, it was most likely
  bought (it can also have been cancelled; the API cannot tell them apart).
  When a commodity auction shrinks in quantity, the difference was bought.
* sales_hourly: estimated units sold per item per hour, filled from the above.

Views (v_*) roll this up per day, week and month. Open the file with
"DB Browser for SQLite" (https://sqlitebrowser.org) to explore it.
"""

from __future__ import annotations

import hashlib
import logging
import sqlite3
import time
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import background, dbfiles, markets, migrations, perflog
from .suffixes import bonus_ids, modifiers_text, suffix_of

log = logging.getLogger(__name__)

SCHEMA_VERSION = migrations.latest()  # versions: migrations.py

# Remaining time (min, max) in hours for each time_left value of the API.
TIME_LEFT_HOURS = {
    "SHORT": (0, 0.5),
    "MEDIUM": (0.5, 2),
    "LONG": (2, 12),
    "VERY_LONG": (12, 48),
}


def guess_outcome(time_left: str | None, gap_hours: float) -> str:
    """What a disappeared auction most likely means.

    `time_left` is what the API showed the last time we saw the auction and
    `gap_hours` the time between that snapshot and this one.
      - it had more time left than the gap  -> it could not have expired: sold
      - it had less time left than the gap  -> it most likely expired
      - otherwise                           -> unknown
    With hourly snapshots: SHORT = expired, MEDIUM = unknown, LONG and
    VERY_LONG = sold. After a long pause (PC off) most become unknown, so the
    pause does not show up as a fake burst of sales.
    """
    low, high = TIME_LEFT_HOURS.get(time_left or "", (0, 48))
    if gap_hours <= low:
        return "sold"
    if gap_hours >= high:
        return "expired"
    return "unknown"

TIME_LEFT_RANGE_TEXT = {
    "SHORT": "less than 30 minutes",
    "MEDIUM": "30 minutes to 2 hours",
    "LONG": "2 to 12 hours",
    "VERY_LONG": "12 to 48 hours",
}


def _hours_text(hours: float) -> str:
    if hours < 1:
        return f"{hours * 60:.0f} minutes"
    text = f"{hours:.1f}".removesuffix(".0")
    return "1 hour" if text == "1" else f"{text} hours"


CANCEL_UNDERCUT = 0.95  # "a listing at least 5 % cheaper stayed on the AH"


def cancel_reason(signal: str | None, other: tuple | None = None) -> list[str]:
    """The cancellation check of a 'sold' auction, explained (see record())."""
    ref = f" (auction {other[1]})" if other else ""
    if signal == "relist":
        return ["Re-posted: in the same scan a new auction of the same item" + ref +
                " appeared with exactly the quantity that was left, at the same or a lower"
                " price. The seller most likely cancelled it and posted it again, so the"
                " price statistics count it as CANCELLED, not sold."]
    if signal == "undercut":
        return ["Cheaper listing present: a listing of the same item at least 5 % cheaper"
                + ref + " was there before and is still there after it disappeared. Buyers"
                " take the cheapest first, so a purchase is unlikely: the price statistics"
                " count it as CANCELLED, not sold."]
    if signal == "":
        return ["No sign of cancellation (not posted again, and no listing 5 % cheaper"
                " stayed on the AH): the price statistics count it as a genuine sale."]
    return []


def outcome_reason(outcome: str, time_left: str | None, gap_hours: float,
                   cancel_signal: str | None = None, other: tuple | None = None) -> str:
    """Why guess_outcome() decided `outcome`, one step per line."""
    low, high = TIME_LEFT_HOURS.get(time_left or "", (0, 48))
    shown = TIME_LEFT_RANGE_TEXT.get(time_left or "", "unknown (taken as 0 to 48 hours)")
    gap = _hours_text(gap_hours)
    lines = [
        f"The last scan that listed it showed time left {time_left or '?'}: {shown}.",
        f"The next scan, {gap} later, no longer listed it.",
    ]
    if outcome == "sold":
        lines.append(f"It still had at least {_hours_text(low)} left, more than the {gap}"
                     " between the scans, so it cannot have run out: it was bought.")
        lines.append("The API cannot tell a purchase from a seller cancelling the auction,"
                     " so two signs of a cancellation are checked.")
        lines += cancel_reason(cancel_signal, other)
    elif outcome == "expired":
        lines.append(f"It had at most {_hours_text(high)} left, no more than the {gap}"
                     " between the scans, so it most likely ran out without being bought.")
    else:
        lines.append(f"It had between {_hours_text(low)} and {_hours_text(high)} left and"
                     f" {gap} passed, so it could have been bought or have run out:"
                     " the result is unknown.")
        lines.append("The price statistics count it partly as sold and partly as expired,"
                     " by the chance it had not run out yet.")
    if gap_hours > 2:
        lines.append(f"The gap of {gap} is longer than 2 hours (the PC was off or downloads"
                     " were missed), so the price statistics leave this auction out.")
    return "\n".join(lines)


SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE IF NOT EXISTS houses (
    region   TEXT    NOT NULL,
    house_id INTEGER NOT NULL,
    name     TEXT,
    faction  TEXT,
    server_type TEXT,  -- pve, pvp, rp, rp_pvp, other (markets.py)
    PRIMARY KEY (region, house_id)
);

-- One row per new data set published by Blizzard for a house.
CREATE TABLE IF NOT EXISTS snapshots (
    id            INTEGER PRIMARY KEY,
    region        TEXT    NOT NULL,
    house_id      INTEGER NOT NULL,
    taken_at      INTEGER NOT NULL,  -- unix time (UTC) of the data
    last_modified TEXT,              -- API Last-Modified header
    auctions      INTEGER NOT NULL,
    items         INTEGER,  -- distinct items listed
    total_value   INTEGER,  -- copper, sum of unit price x quantity of priced auctions
    new_auctions  INTEGER,  -- auctions not seen in the previous snapshot
    ended_auctions INTEGER, -- auctions of the previous snapshot that are gone
    content_hash  TEXT,     -- fingerprint of the data, to skip repeated downloads
    download_seconds REAL,  -- how long downloading this house took
    UNIQUE (region, house_id, taken_at)
);
CREATE INDEX IF NOT EXISTS ix_snapshots_house ON snapshots (region, house_id, taken_at);

-- What was listed per item in each snapshot. Prices are copper per unit.
CREATE TABLE IF NOT EXISTS item_snapshots (
    snapshot_id  INTEGER NOT NULL REFERENCES snapshots(id),
    item_id      INTEGER NOT NULL,
    min_price    INTEGER,
    median_price INTEGER,  -- quantity-weighted median of buyout prices
    quantity     INTEGER NOT NULL,
    auctions     INTEGER NOT NULL,
    total_value  INTEGER,  -- copper, unit price x quantity of priced auctions
    PRIMARY KEY (snapshot_id, item_id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS ix_item_snapshots_item ON item_snapshots (item_id, snapshot_id);

-- Like item_snapshots, split by suffix ("of the Bear"...). Only items with at
-- least one suffixed auction in the scan; suffix '' is the plain item.
CREATE TABLE IF NOT EXISTS variant_snapshots (
    snapshot_id  INTEGER NOT NULL REFERENCES snapshots(id),
    item_id      INTEGER NOT NULL,
    suffix       TEXT    NOT NULL,
    min_price    INTEGER,
    median_price INTEGER,
    quantity     INTEGER NOT NULL,
    auctions     INTEGER NOT NULL,
    total_value  INTEGER,
    PRIMARY KEY (snapshot_id, item_id, suffix)
) WITHOUT ROWID;

-- Individual auctions, used to estimate sales.
CREATE TABLE IF NOT EXISTS auctions (
    region         TEXT    NOT NULL,
    house_id       INTEGER NOT NULL,
    auction_id     INTEGER NOT NULL,
    item_id        INTEGER NOT NULL,
    unit_price     INTEGER,
    start_quantity INTEGER NOT NULL,
    quantity       INTEGER NOT NULL,       -- quantity left the last time seen
    sold_quantity  INTEGER NOT NULL DEFAULT 0,
    time_left      TEXT,
    first_seen     INTEGER NOT NULL,
    last_seen      INTEGER NOT NULL,
    ended_at       INTEGER,                -- NULL while still listed
    outcome        TEXT,                   -- sold / expired / unknown
    suffix         TEXT,                   -- e.g. "of the Bear" ('' = none)
    bonus_lists    TEXT,                   -- item bonus IDs from the API, "12722,1485"
    modifiers      TEXT,                   -- other item fields from the API (JSON)
    outcome_reason TEXT,                   -- why the outcome was chosen (one step per line)
    cancel_signal  TEXT,                   -- for 'sold': 'relist' / 'undercut' = really a
                                           -- cancellation, '' = genuine sale, NULL = not checked
    PRIMARY KEY (region, house_id, auction_id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS ix_auctions_active ON auctions (region, house_id, ended_at);
-- The auctions of one item listed now (order book, item sheet): small, only
-- the auctions not ended.
CREATE INDEX IF NOT EXISTS ix_auctions_open_item ON auctions (region, house_id, item_id)
    WHERE ended_at IS NULL;
-- Per item, for the selling statistics (kpis.py).
CREATE INDEX IF NOT EXISTS ix_auctions_item ON auctions (region, house_id, item_id, first_seen);
-- The auctions listed in one scan (dashboard): last_seen >= scan time, and
-- first_seen <= scan time read from the index itself.
CREATE INDEX IF NOT EXISTS ix_auctions_seen ON auctions (region, house_id, last_seen, first_seen);

-- Estimated sales per item per hour.
CREATE TABLE IF NOT EXISTS sales_hourly (
    region    TEXT    NOT NULL,
    house_id  INTEGER NOT NULL,
    item_id   INTEGER NOT NULL,
    hour      INTEGER NOT NULL,  -- unix time of the start of the hour (UTC)
    sold      INTEGER NOT NULL DEFAULT 0,  -- units, likely bought
    sold_value INTEGER NOT NULL DEFAULT 0, -- copper, for units with a known price
    unknown   INTEGER NOT NULL DEFAULT 0,  -- units that vanished near expiry
    expired   INTEGER NOT NULL DEFAULT 0,  -- units that most likely expired
    PRIMARY KEY (region, house_id, item_id, hour)
) WITHOUT ROWID;

-- Item names from the Battle.net item API (cached; name is '' if unknown).
CREATE TABLE IF NOT EXISTS items (
    item_id    INTEGER PRIMARY KEY,
    name       TEXT,
    quality    TEXT,
    fetched_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_items_name ON items (name COLLATE NOCASE);
-- Item names from Wowhead (WoW Forever section), imported from a file the
-- user provides (see import_wowhead_names); shown next to Blizzard's names.
CREATE TABLE IF NOT EXISTS wowhead_names (
    item_id     INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    imported_at INTEGER NOT NULL
);

-- Pre-computed totals for the dashboard, refreshed after every download.
-- Per faction and item, added up over the latest scan of every house of
-- that faction (all Alliance houses together, all Horde, all neutral).
-- The whole region is the sum of its factions.
CREATE TABLE IF NOT EXISTS latest_item_totals (
    region      TEXT    NOT NULL,
    faction     TEXT    NOT NULL,
    item_id     INTEGER NOT NULL,
    auctions    INTEGER NOT NULL,
    quantity    INTEGER NOT NULL,
    total_value INTEGER,
    min_price   INTEGER,
    PRIMARY KEY (region, faction, item_id)
) WITHOUT ROWID;

-- Same per item and suffix (items with suffixes only).
CREATE TABLE IF NOT EXISTS latest_variant_totals (
    region      TEXT    NOT NULL,
    faction     TEXT    NOT NULL,
    item_id     INTEGER NOT NULL,
    suffix      TEXT    NOT NULL,
    auctions    INTEGER NOT NULL,
    quantity    INTEGER NOT NULL,
    total_value INTEGER,
    min_price   INTEGER,
    PRIMARY KEY (region, faction, item_id, suffix)
) WITHOUT ROWID;

-- Per faction, the latest scan of each of its houses added up.
CREATE TABLE IF NOT EXISTS latest_faction_totals (
    region      TEXT    NOT NULL,
    faction     TEXT    NOT NULL,
    data_time   INTEGER,
    houses      INTEGER NOT NULL,
    auctions    INTEGER NOT NULL,
    items       INTEGER NOT NULL,
    total_value INTEGER,
    PRIMARY KEY (region, faction)
);

-- Per region, the latest scan of every house added up.
CREATE TABLE IF NOT EXISTS latest_totals (
    region      TEXT PRIMARY KEY,
    data_time   INTEGER,
    houses      INTEGER NOT NULL,
    auctions    INTEGER NOT NULL,
    items       INTEGER NOT NULL,
    total_value INTEGER
);

-- Downloads unified by faction: per hour, the latest scan of every house of
-- the faction added up (all Alliance houses together, all Horde, all
-- neutral). Filled after every download; "Unify by faction" rebuilds it
-- for all stored downloads.
CREATE TABLE IF NOT EXISTS faction_item_hourly (
    region       TEXT    NOT NULL,
    faction      TEXT    NOT NULL,
    hour         INTEGER NOT NULL,  -- unix time (UTC) of the start of the hour
    item_id      INTEGER NOT NULL,
    houses       INTEGER NOT NULL,  -- houses of the faction listing the item
    min_price    INTEGER,           -- lowest unit price in any of them
    median_price INTEGER,           -- quantity-weighted average of their medians
    quantity     INTEGER NOT NULL,
    auctions     INTEGER NOT NULL,
    total_value  INTEGER,
    PRIMARY KEY (region, faction, hour, item_id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS ix_faction_item_hourly_item
    ON faction_item_hourly (item_id, region, faction, hour);

CREATE TABLE IF NOT EXISTS faction_hourly (
    region      TEXT    NOT NULL,
    faction     TEXT    NOT NULL,
    hour        INTEGER NOT NULL,
    data_time   INTEGER NOT NULL,  -- newest scan used
    houses      INTEGER NOT NULL,  -- houses of the faction scanned in that hour
    auctions    INTEGER NOT NULL,
    items       INTEGER NOT NULL,  -- distinct items over all those houses
    total_value INTEGER,
    new_auctions   INTEGER,        -- vs. the previous unified hour of each house
    ended_auctions INTEGER,
    download_seconds REAL,         -- longest house download
    PRIMARY KEY (region, faction, hour)
) WITHOUT ROWID;

-- Selling statistics per market, refreshed after every download that saved
-- new data (kpis.py; section 11 of Formulas & methodology (methodology.py)). A market is
-- (region, scope, item_id, suffix): scope = a faction ('alliance', 'horde',
-- 'neutral': all its houses together), 'house:<id>' or 'all' (the region).
-- Prices in copper, chances 0..1, velocity in units per hour.
CREATE TABLE IF NOT EXISTS item_kpis (
    region TEXT NOT NULL, scope TEXT NOT NULL,
    item_id INTEGER NOT NULL, suffix TEXT NOT NULL DEFAULT '',
    computed_at INTEGER NOT NULL, window_hours REAL NOT NULL,
    -- core: exported to the addon
    max_price INTEGER,          -- recommended maximum sell price
    floor_price INTEGER,        -- minimum price (P25 of genuine sales)
    sell_prob_8h REAL, sell_prob_24h REAL,  -- chance a unit sells in 8 / 24 h
    grade TEXT NOT NULL,        -- confidence A / B / C
    velocity_per_hour REAL,     -- genuine units sold per hour
    days_of_supply REAL,        -- units listed now / (velocity x 24)
    units_below_max INTEGER,    -- units listed now below max_price
    min_price_now INTEGER,      -- lowest unit price listed now
    price_vs_normal REAL,       -- min_price_now / normal_min_price - 1
    -- analysis: shown in the app
    p25 INTEGER, p50 INTEGER, p75 INTEGER, p90 INTEGER,  -- genuine sale prices
    cancel_share REAL,          -- share of units stored as sold that were cancelled
    trend_3d_vs_14d REAL, trend_alert INTEGER,           -- 3-day P50 / 14-day P50 - 1
    best_hours_utc TEXT,        -- the 3 UTC hours with most sales ("18,19,20")
    median_hours_to_sell REAL,
    -- supporting
    ended_auctions INTEGER, auctions_with_sale INTEGER,
    sold_units REAL, expired_units REAL, cancelled_units INTEGER,
    str_low REAL, str_high REAL, listed_units INTEGER, normal_min_price INTEGER,
    curve_max INTEGER, queue_max INTEGER,
    PRIMARY KEY (region, scope, item_id, suffix)
) WITHOUT ROWID;

-- 12.5: real results of the user's auctions, from the mailbox (read by the addon).
CREATE TABLE IF NOT EXISTS my_auction_results (
    region      TEXT NOT NULL,
    house_id    INTEGER,          -- from the character's in-game scans, when known
    house_label TEXT,             -- Alliance / Horde / Blackwater (the addon's name)
    realm       TEXT,
    character   TEXT NOT NULL,
    mail_key    TEXT NOT NULL,    -- the addon's de-duplication key
    received_at INTEGER NOT NULL, -- unix time the mail arrived (estimated from days left)
    outcome     TEXT NOT NULL,    -- sold / expired / cancelled
    item_id     INTEGER, item_name TEXT, quantity INTEGER,
    unit_price  INTEGER,          -- copper; gross / quantity for sales
    gross       INTEGER, cut INTEGER, deposit INTEGER, net INTEGER,
    buyer       TEXT,
    auction_id  INTEGER,          -- API auction matched to it, when found
    imported_at INTEGER NOT NULL,
    PRIMARY KEY (region, character, mail_key)
);
CREATE INDEX IF NOT EXISTS ix_my_results_item ON my_auction_results (item_id, received_at);

-- Items you follow in the window (Watchlist), with optional price alerts:
-- a tray notice when the lowest price listed is at or below alert_price, or
-- at least alert_below_normal (0.2 = 20 %) under its usual lowest price.
CREATE TABLE IF NOT EXISTS watchlist (
    item_id            INTEGER NOT NULL,
    suffix             TEXT    NOT NULL DEFAULT '',
    added_at           INTEGER NOT NULL,
    alert_price        INTEGER,
    alert_below_normal REAL,
    last_alert         INTEGER,   -- data time of the last notice (one per download)
    PRIMARY KEY (item_id, suffix)
);

-- Battle.net API requests made by this app, per minute (UTC unix time).
CREATE TABLE IF NOT EXISTS api_requests (
    minute INTEGER PRIMARY KEY,
    count  INTEGER NOT NULL
);

-- In-game scans read from the Auction Forever Scanner addon (ingame.py),
-- each matched against the API download of the same house closest in time.
CREATE TABLE IF NOT EXISTS addon_scans (
    scan_id       TEXT PRIMARY KEY,   -- the addon's id, "1767225600-Alliance"
    region        TEXT,
    realm         TEXT,
    house_label   TEXT,               -- Alliance / Horde / Blackwater (the addon's name)
    character     TEXT,
    started_at    INTEGER,            -- unix time (UTC)
    finished_at   INTEGER,
    status        TEXT,               -- complete / failed / aborted
    auction_count INTEGER,            -- auctions the addon counted
    rows_stored   INTEGER,            -- auctions kept in the file (newest scans only)
    source_file   TEXT,
    imported_at   INTEGER,
    api_house_id  INTEGER,            -- API house the scan was matched against
    api_taken_at  INTEGER,            -- time of the API download used
    matched       INTEGER NOT NULL DEFAULT 0,
    ambiguous     INTEGER NOT NULL DEFAULT 0,
    unmatched     INTEGER NOT NULL DEFAULT 0,
    note          TEXT,               -- why nothing was matched, if so
    api_final     INTEGER NOT NULL DEFAULT 0,  -- 1 = API downloads before and after it used
    api_checked_at INTEGER            -- newest API download when it was last matched
);

-- Every auction of an in-game scan and how it matched the API.
-- match: matched (one API auction fits) / ambiguous (several identical ones fit)
--        / not_found / no_api (no API download close enough in time yet)
CREATE TABLE IF NOT EXISTS addon_auctions (
    scan_id     TEXT    NOT NULL,
    row_no      INTEGER NOT NULL,
    item_id     INTEGER NOT NULL,
    item_string TEXT,
    suffix      TEXT    NOT NULL DEFAULT '',
    quantity    INTEGER NOT NULL,
    min_bid     INTEGER,
    bid         INTEGER,
    buyout      INTEGER,               -- whole stack, 0 = bid only
    unit_price  INTEGER,               -- buyout / quantity
    time_left   INTEGER,               -- 0 short, 1 medium, 2 long, 3 very long
    seller      TEXT,
    match       TEXT    NOT NULL DEFAULT 'no_api',
    auction_id  INTEGER,               -- API auction, when matched
    candidates  INTEGER NOT NULL DEFAULT 0,  -- API auctions that fit
    PRIMARY KEY (scan_id, row_no)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS ix_addon_auctions_api ON addon_auctions (auction_id);

-- Sellers learnt from matched in-game scans (the API has no seller).
CREATE TABLE IF NOT EXISTS addon_sellers (
    region     TEXT    NOT NULL,
    house_id   INTEGER NOT NULL,
    auction_id INTEGER NOT NULL,
    seller     TEXT    NOT NULL,
    seen_at    INTEGER NOT NULL,
    PRIMARY KEY (region, house_id, auction_id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS ix_addon_sellers_seller ON addon_sellers (region, house_id, seller);

-- Auctions posted with Price Broker Forever (its postLog, read from its
-- SavedVariables): price, stack and listing time of your own posts, matched
-- with their mailbox results to correct the chances (ownresults.py).
CREATE TABLE IF NOT EXISTS my_posts (
    region      TEXT NOT NULL,
    character   TEXT NOT NULL,
    posted_at   INTEGER NOT NULL,
    item_id     INTEGER NOT NULL,
    suffix      TEXT NOT NULL DEFAULT '',
    name        TEXT,
    quantity    INTEGER NOT NULL,
    unit_price  INTEGER NOT NULL,
    duration_h  INTEGER,          -- 2 / 8 / 24
    deposit     INTEGER,          -- copper, the whole stack, when the addon knew it
    suggested   INTEGER,
    market      TEXT,             -- market key the addon used, e.g. pve_horde
    realm       TEXT,
    imported_at INTEGER NOT NULL,
    PRIMARY KEY (region, character, posted_at, item_id, quantity, unit_price)
) WITHOUT ROWID;
-- What your characters carry (bags, bank, mail), saved by Price Broker Forever.
CREATE TABLE IF NOT EXISTS my_inventory (
    region      TEXT NOT NULL,
    character   TEXT NOT NULL,
    realm       TEXT,
    market      TEXT,
    item_id     INTEGER NOT NULL,
    suffix      TEXT NOT NULL DEFAULT '',
    name        TEXT,
    location    TEXT NOT NULL,    -- bags / bank / mail
    count       INTEGER NOT NULL,
    updated_at  INTEGER NOT NULL,
    PRIMARY KEY (region, character, item_id, suffix, location)
) WITHOUT ROWID;
-- Purchases: bought with the Buy tab of Price Broker Forever, typed by hand
-- or simulated (paper = 1: a flip followed without spending gold).
CREATE TABLE IF NOT EXISTS my_buys (
    id          INTEGER PRIMARY KEY,
    region      TEXT NOT NULL,
    market      TEXT,
    character   TEXT,
    bought_at   INTEGER NOT NULL,
    item_id     INTEGER NOT NULL,
    suffix      TEXT NOT NULL DEFAULT '',
    quantity    INTEGER NOT NULL,
    unit_price  INTEGER NOT NULL,
    source      TEXT NOT NULL,    -- buy tab / manual / paper
    paper       INTEGER NOT NULL DEFAULT 0,
    target_price INTEGER,         -- resale price planned when bought
    note        TEXT,
    closed_at   INTEGER,          -- paper trades: when the simulation ended
    paper_result INTEGER          -- paper trades: simulated net copper
);
CREATE UNIQUE INDEX IF NOT EXISTS ix_my_buys_key
    ON my_buys (region, character, bought_at, item_id, quantity, unit_price, source);

-- Buy list sent to the Buy tab of Price Broker Forever: the most to pay per
-- unit and how many to buy (added from Opportunities or by hand).
CREATE TABLE IF NOT EXISTS my_shopping (
    region      TEXT NOT NULL,
    market      TEXT NOT NULL,
    item_id     INTEGER NOT NULL,
    suffix      TEXT NOT NULL DEFAULT '',
    max_price   INTEGER NOT NULL,     -- copper per unit
    units       INTEGER,              -- NULL = no limit
    resell      INTEGER,              -- planned resale price per unit
    note        TEXT,
    added_at    INTEGER NOT NULL,
    PRIMARY KEY (region, market, item_id, suffix)
) WITHOUT ROWID;

-- ---------------------------------------------------------------- views
-- Prices and listings with readable times.
CREATE VIEW IF NOT EXISTS v_item_prices AS
SELECT s.region, s.house_id, h.faction, i.item_id,
       datetime(s.taken_at, 'unixepoch') AS taken_at_utc,
       i.min_price, i.median_price, i.quantity, i.auctions
FROM item_snapshots i
JOIN snapshots s ON s.id = i.snapshot_id
LEFT JOIN houses h ON h.region = s.region AND h.house_id = s.house_id;

CREATE VIEW IF NOT EXISTS v_item_prices_daily AS
SELECT region, house_id, faction, item_id, date(taken_at_utc) AS day,
       MIN(min_price) AS lowest_price, MAX(min_price) AS highest_min_price,
       CAST(AVG(min_price) AS INTEGER) AS avg_min_price,
       CAST(AVG(median_price) AS INTEGER) AS avg_median_price,
       CAST(AVG(quantity) AS INTEGER) AS avg_quantity_listed,
       MAX(quantity) AS max_quantity_listed, COUNT(*) AS snapshots
FROM v_item_prices GROUP BY region, house_id, item_id, day;

CREATE VIEW IF NOT EXISTS v_item_prices_weekly AS
SELECT region, house_id, faction, item_id, strftime('%Y-W%W', day) AS week,
       MIN(lowest_price) AS lowest_price, CAST(AVG(avg_min_price) AS INTEGER) AS avg_min_price,
       CAST(AVG(avg_median_price) AS INTEGER) AS avg_median_price,
       CAST(AVG(avg_quantity_listed) AS INTEGER) AS avg_quantity_listed
FROM v_item_prices_daily GROUP BY region, house_id, item_id, week;

CREATE VIEW IF NOT EXISTS v_item_prices_monthly AS
SELECT region, house_id, faction, item_id, strftime('%Y-%m', day) AS month,
       MIN(lowest_price) AS lowest_price, CAST(AVG(avg_min_price) AS INTEGER) AS avg_min_price,
       CAST(AVG(avg_median_price) AS INTEGER) AS avg_median_price,
       CAST(AVG(avg_quantity_listed) AS INTEGER) AS avg_quantity_listed
FROM v_item_prices_daily GROUP BY region, house_id, item_id, month;

CREATE VIEW IF NOT EXISTS v_sales_hourly AS
SELECT region, house_id, item_id, datetime(hour, 'unixepoch') AS hour_utc,
       sold, sold_value, unknown, expired
FROM sales_hourly;

CREATE VIEW IF NOT EXISTS v_sales_daily AS
SELECT region, house_id, item_id, date(hour, 'unixepoch') AS day,
       SUM(sold) AS sold, SUM(sold_value) AS sold_value,
       SUM(unknown) AS unknown, SUM(expired) AS expired
FROM sales_hourly GROUP BY region, house_id, item_id, day;

CREATE VIEW IF NOT EXISTS v_sales_weekly AS
SELECT region, house_id, item_id, strftime('%Y-W%W', day) AS week,
       SUM(sold) AS sold, SUM(sold_value) AS sold_value,
       SUM(unknown) AS unknown, SUM(expired) AS expired
FROM v_sales_daily GROUP BY region, house_id, item_id, week;

CREATE VIEW IF NOT EXISTS v_sales_monthly AS
SELECT region, house_id, item_id, strftime('%Y-%m', day) AS month,
       SUM(sold) AS sold, SUM(sold_value) AS sold_value,
       SUM(unknown) AS unknown, SUM(expired) AS expired
FROM v_sales_daily GROUP BY region, house_id, item_id, month;

-- ------------------------------------------------- per market (all houses
-- of the same server type and faction together, e.g. 'pve_horde'; the
-- column is called faction for history: it holds the market key)
-- Each hour, the latest scan of every house of the market added up.
CREATE VIEW IF NOT EXISTS v_faction_item_prices_hourly AS
SELECT region, faction, item_id, datetime(hour, 'unixepoch') AS hour_utc, houses,
       min_price, median_price AS avg_median_price, quantity, auctions, total_value
FROM faction_item_hourly;

CREATE VIEW IF NOT EXISTS v_faction_hourly AS
SELECT region, faction, datetime(hour, 'unixepoch') AS hour_utc, houses, auctions, items,
       total_value, new_auctions, ended_auctions
FROM faction_hourly;

CREATE VIEW IF NOT EXISTS v_faction_item_prices_daily AS
SELECT region, faction, item_id, date(hour_utc) AS day,
       MIN(min_price) AS lowest_price, MAX(min_price) AS highest_min_price,
       CAST(AVG(min_price) AS INTEGER) AS avg_min_price,
       CAST(AVG(avg_median_price) AS INTEGER) AS avg_median_price,
       CAST(AVG(quantity) AS INTEGER) AS avg_quantity_listed,
       MAX(quantity) AS max_quantity_listed, COUNT(*) AS hours
FROM v_faction_item_prices_hourly GROUP BY region, faction, item_id, day;

CREATE VIEW IF NOT EXISTS v_faction_item_prices_weekly AS
SELECT region, faction, item_id, strftime('%Y-W%W', day) AS week,
       MIN(lowest_price) AS lowest_price, CAST(AVG(avg_min_price) AS INTEGER) AS avg_min_price,
       CAST(AVG(avg_median_price) AS INTEGER) AS avg_median_price,
       CAST(AVG(avg_quantity_listed) AS INTEGER) AS avg_quantity_listed
FROM v_faction_item_prices_daily GROUP BY region, faction, item_id, week;

CREATE VIEW IF NOT EXISTS v_faction_item_prices_monthly AS
SELECT region, faction, item_id, strftime('%Y-%m', day) AS month,
       MIN(lowest_price) AS lowest_price, CAST(AVG(avg_min_price) AS INTEGER) AS avg_min_price,
       CAST(AVG(avg_median_price) AS INTEGER) AS avg_median_price,
       CAST(AVG(avg_quantity_listed) AS INTEGER) AS avg_quantity_listed
FROM v_faction_item_prices_daily GROUP BY region, faction, item_id, month;

CREATE VIEW IF NOT EXISTS v_faction_sales_hourly AS
SELECT x.region, COALESCE(h.server_type, 'pve') || '_' || COALESCE(NULLIF(h.faction, ''),
       'neutral') AS faction, x.item_id, datetime(x.hour, 'unixepoch') AS hour_utc,
       SUM(x.sold) AS sold, SUM(x.sold_value) AS sold_value,
       SUM(x.unknown) AS unknown, SUM(x.expired) AS expired
FROM sales_hourly x JOIN houses h ON h.region = x.region AND h.house_id = x.house_id
GROUP BY 1, 2, x.item_id, x.hour;

CREATE VIEW IF NOT EXISTS v_faction_sales_daily AS
SELECT x.region, COALESCE(h.server_type, 'pve') || '_' || COALESCE(NULLIF(h.faction, ''),
       'neutral') AS faction, x.item_id, date(x.hour, 'unixepoch') AS day,
       SUM(x.sold) AS sold, SUM(x.sold_value) AS sold_value,
       SUM(x.unknown) AS unknown, SUM(x.expired) AS expired
FROM sales_hourly x JOIN houses h ON h.region = x.region AND h.house_id = x.house_id
GROUP BY 1, 2, x.item_id, day;

CREATE VIEW IF NOT EXISTS v_faction_sales_weekly AS
SELECT region, faction, item_id, strftime('%Y-W%W', day) AS week,
       SUM(sold) AS sold, SUM(sold_value) AS sold_value,
       SUM(unknown) AS unknown, SUM(expired) AS expired
FROM v_faction_sales_daily GROUP BY region, faction, item_id, week;

CREATE VIEW IF NOT EXISTS v_faction_sales_monthly AS
SELECT region, faction, item_id, strftime('%Y-%m', day) AS month,
       SUM(sold) AS sold, SUM(sold_value) AS sold_value,
       SUM(unknown) AS unknown, SUM(expired) AS expired
FROM v_faction_sales_daily GROUP BY region, faction, item_id, month;

-- Sales by hour of the day (0-23 UTC), to see when things sell.
CREATE VIEW IF NOT EXISTS v_sales_by_hour_of_day AS
SELECT region, house_id, item_id, CAST(strftime('%H', hour, 'unixepoch') AS INTEGER) AS hour_of_day,
       SUM(sold) AS sold, COUNT(DISTINCT date(hour, 'unixepoch')) AS days
FROM sales_hourly GROUP BY region, house_id, item_id, hour_of_day;
"""


def unit_price(auction: dict) -> int | None:
    """Price per single item in copper (buyout split by quantity)."""
    if auction.get("unit_price"):
        return int(auction["unit_price"])
    if auction.get("buyout"):
        return int(auction["buyout"]) // max(int(auction.get("quantity") or 1), 1)
    return None


def item_id_of(auction: dict) -> int | None:
    item = auction.get("item")
    if isinstance(item, dict) and "id" in item:
        return int(item["id"])
    return None


def fingerprint(pairs) -> str:
    """Hash of (auction id, quantity) pairs: the same when two downloads hold
    the same auctions (an auction's price never changes)."""
    h = hashlib.sha1()
    for key in sorted(pairs):
        h.update(b"%d:%d;" % key)
    return h.hexdigest()


def fingerprint_auctions(auctions: list) -> str:
    return fingerprint((int(a.get("id") or 0), int(a.get("quantity") or 1))
                       for a in auctions)


def _weighted_median(prices: list[tuple[int, int]]) -> int | None:
    """prices: list of (price, quantity)."""
    if not prices:
        return None
    prices.sort()
    half = sum(q for _, q in prices) / 2
    running = 0
    for price, qty in prices:
        running += qty
        if running >= half:
            return price
    return prices[-1][0]


@dataclass
class PreparedScan:
    """What record() needs of a scan, computed from the auctions alone (no
    database): done before the write transaction, so the database is locked
    only for the reads and writes themselves."""
    content_hash: str
    count: int
    item_rows: list          # (item_id, min, median, quantity, auctions, total_value)
    variant_rows: list       # (item_id, suffix, min, median, quantity, auctions, value)
    current: dict            # auction id -> (item_id, unit price, quantity, time_left)
    details: dict            # auction id -> (suffix, bonus_lists, modifiers)


def prepare_scan(auctions: list) -> PreparedScan:
    per_item: dict[int, dict] = {}
    per_variant: dict[tuple[int, str], dict] = {}
    suffixed_items: set[int] = set()
    current: dict[int, tuple] = {}
    details: dict[int, tuple] = {}
    for a in auctions:
        item_id = item_id_of(a)
        if item_id is None or "id" not in a:
            continue
        qty = int(a.get("quantity") or 1)
        price = unit_price(a)
        suffix = suffix_of(a)
        for e in (per_item.setdefault(item_id, {"prices": [], "qty": 0, "n": 0}),
                  per_variant.setdefault((item_id, suffix), {"prices": [], "qty": 0, "n": 0})):
            e["qty"] += qty
            e["n"] += 1
            if price is not None:
                e["prices"].append((price, qty))
        if suffix:
            suffixed_items.add(item_id)
        current[int(a["id"])] = (item_id, price, qty, a.get("time_left"))
        bonuses = bonus_ids(a)
        details[int(a["id"])] = (suffix, ",".join(map(str, bonuses)) or None,
                                 modifiers_text(a))

    def summary(e):
        return (min((p for p, _ in e["prices"]), default=None),
                _weighted_median(e["prices"]), e["qty"], e["n"],
                sum(p * q for p, q in e["prices"]))

    return PreparedScan(
        content_hash=fingerprint_auctions(auctions), count=len(auctions),
        item_rows=[(item_id, *summary(e)) for item_id, e in per_item.items()],
        variant_rows=[(item_id, suffix, *summary(e))
                      for (item_id, suffix), e in per_variant.items()
                      if item_id in suffixed_items],
        current=current, details=details)


def begin_write(conn: sqlite3.Connection) -> None:
    """Start a transaction holding history.db's write lock from its start.

    BEGIN IMMEDIATE would take the write lock of every attached file, so
    with stats.db attached (dbfiles.py) a download would wait for the
    statistics job. Instead a write that changes nothing takes history.db's
    lock alone; stats.db's is taken only if the transaction writes there."""
    started = time.monotonic()
    if not dbfiles.attached(conn):
        conn.execute("BEGIN IMMEDIATE")
    else:
        conn.execute("BEGIN")
        try:
            conn.execute("DELETE FROM main.meta WHERE key = ' takes the write lock'")
        except BaseException:
            conn.rollback()
            raise
    perflog.waited(time.monotonic() - started)  # the job's lock wait (Download status)


@contextmanager
def write_tx(conn: sqlite3.Connection):
    """One write transaction that takes the database write lock at its
    start (BEGIN IMMEDIATE), waiting for another process's write to end.

    Read-then-write work inside it sees no other writer's changes between
    its reads and its writes. Not nestable: a transaction left open on the
    connection (an implicit one) is committed first.
    """
    if conn.in_transaction:
        conn.commit()
    begin_write(conn)
    try:
        yield conn
    except BaseException:
        conn.rollback()
        raise
    conn.commit()


@contextmanager
def stats_tx(conn: sqlite3.Connection):
    """A write transaction that only writes computed tables (and reads
    anything). With the database split (dbfiles.py) it takes only stats.db's
    write lock, at its first write: downloads and addon imports keep writing
    history.db meanwhile, and its reads see history.db as it was at the first
    read (one consistent snapshot, WAL). Only the statistics job writes
    stats.db, so the late lock never finds a newer stats.db. Without the
    split it is write_tx.
    """
    if not dbfiles.attached(conn):
        with write_tx(conn) as tx:
            yield tx
        return
    if conn.in_transaction:
        conn.commit()
    conn.execute("BEGIN DEFERRED")
    try:
        yield conn
    except BaseException:
        conn.rollback()
        raise
    conn.commit()


STATS_PENDING_KEY = "stats_pending"
OWN_RESULTS_KEY = "own_results_new"  # new results of your own auctions to calibrate with


def mark_own_results(conn: sqlite3.Connection, count: int) -> None:
    """New results of the user's own auctions were imported (in the
    caller's transaction): the statistics job recalibrates with them."""
    row = conn.execute("SELECT value FROM meta WHERE key=?", (OWN_RESULTS_KEY,)).fetchone()
    total = (int(row[0]) if row and str(row[0]).isdigit() else 0) + int(count)
    conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (OWN_RESULTS_KEY, str(total)))


def own_results_new(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT value FROM meta WHERE key=?", (OWN_RESULTS_KEY,)).fetchone()
    return int(row[0]) if row and str(row[0]).isdigit() else 0


def stats_pending(conn: sqlite3.Connection) -> dict | None:
    """{"gen": n, "hours": {region: [hour, ...]}} of the saved scans whose
    statistics were not computed yet, or None."""
    import json

    row = conn.execute("SELECT value FROM meta WHERE key=?", (STATS_PENDING_KEY,)).fetchone()
    if not row:
        return None
    try:
        value = json.loads(row[0])
        return {"gen": int(value.get("gen", 0)),
                "hours": {str(r): sorted({int(h) for h in hs})
                          for r, hs in (value.get("hours") or {}).items()}}
    except (ValueError, TypeError, AttributeError):
        return {"gen": 0, "hours": {}}


def mark_stats_pending(conn: sqlite3.Connection, region: str, hours) -> None:
    """Add hours to the pending statistics (in the caller's transaction)."""
    import json

    pending = stats_pending(conn) or {"gen": 0, "hours": {}}
    known = set(pending["hours"].get(region, []))
    known.update(int(h) for h in hours)
    pending["hours"][region] = sorted(known)
    pending["gen"] += 1
    conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)",
                 (STATS_PENDING_KEY, json.dumps(pending)))


def consume_stats_pending(conn: sqlite3.Connection, done: dict) -> dict | None:
    """Clear the pending statistics after a run that computed `done` (as
    read when it started), in the caller's transaction. When a download
    marked more hours meanwhile (another generation), everything pending
    stays for the next run: an hour can get a newer scan, and combining an
    hour again is cheap. Returns what is still pending (or None)."""
    now = stats_pending(conn)
    if now is None or now["gen"] == done["gen"]:
        conn.execute("DELETE FROM meta WHERE key=?", (STATS_PENDING_KEY,))
        return None
    return now


class HistoryDB:
    def __init__(self, path: Path, split_new: bool = True):
        """split_new: a new database is made as two files (dbfiles.py); False
        makes it in the old one-file layout (tests of the migration)."""
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        new = not path.exists() or path.stat().st_size == 0
        # Several processes write to this file (downloads, statistics, addon
        # imports): a writer waits up to BUSY_SECONDS for another one's write
        # to end, and every write transaction takes the write lock at its
        # start (IMMEDIATE), so it never fails half way because another
        # process wrote in between (background.py).
        self.conn = sqlite3.connect(path, check_same_thread=False,
                                    timeout=background.BUSY_SECONDS,
                                    isolation_level="IMMEDIATE")
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.execute("PRAGMA cache_size=-131072")  # 128 MB: big downloads and statistics
        self.conn.execute("PRAGMA temp_store=MEMORY")
        # Computed data in stats.db (dbfiles.py): new databases, and old ones
        # once split at start-up. An old one-file database keeps working as
        # it is until then.
        self.split = (new and split_new) or dbfiles.is_split(self.conn)
        if self.split:
            dbfiles.attach(self.conn, path)
            self.conn.execute("PRAGMA stats.cache_size=-65536")  # 64 MB
        self._schema(SCHEMA)
        if new and split_new:
            self.conn.execute("INSERT OR REPLACE INTO meta VALUES (?, '1')", (dbfiles.SPLIT_KEY,))
        from .kpis import ROLLUP_SCHEMA, migrate_rollups
        self._schema(ROLLUP_SCHEMA)
        migrate_rollups(self.conn)
        self._migrate()
        self.conn.commit()
        migrations.apply(self.conn)

    def _schema(self, script: str) -> None:
        """Create the missing tables, indexes and views (computed tables in
        stats.db when split)."""
        self.conn.executescript(dbfiles.schema_script(script, self.split))

    def _migrate(self) -> None:
        """Add columns introduced after version 1 to an existing database."""
        latest_columns = {r[1] for r in self.conn.execute("PRAGMA table_info(latest_item_totals)")}
        variant_columns = {r[1] for r in
                           self.conn.execute("PRAGMA table_info(latest_variant_totals)")}
        if "faction" not in latest_columns or "faction" not in variant_columns:
            # Pre-computed tables only: rebuilt per faction from the scans.
            self.conn.execute("DROP TABLE IF EXISTS latest_item_totals")
            self.conn.execute("DROP TABLE IF EXISTS latest_variant_totals")
            self.conn.execute("DELETE FROM latest_totals")  # triggers a refresh
            self._schema(SCHEMA)
        house_columns = {r[1] for r in self.conn.execute("PRAGMA table_info(houses)")}
        if "server_type" not in house_columns:
            self.conn.execute("ALTER TABLE houses ADD COLUMN server_type TEXT")
        columns = {row[1] for row in self.conn.execute("PRAGMA table_info(snapshots)")}
        for name, kind in (("items", "INTEGER"), ("total_value", "INTEGER"),
                           ("new_auctions", "INTEGER"), ("ended_auctions", "INTEGER"),
                           ("content_hash", "TEXT"), ("download_seconds", "REAL")):
            if name not in columns:
                self.conn.execute(f"ALTER TABLE snapshots ADD COLUMN {name} {kind}")
        row = self.conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        if row and int(row[0]) < 10:
            # v9 computed this view from the scans; it now reads faction_item_hourly.
            self.conn.execute("DROP VIEW IF EXISTS v_faction_item_prices_hourly")
            self._schema(SCHEMA)
        fh_columns = {r[1] for r in self.conn.execute("PRAGMA table_info(faction_hourly)")}
        if "new_auctions" not in fh_columns:
            # v10 table without new/disappeared: rebuilt by unify_factions().
            self.conn.execute("DROP VIEW IF EXISTS v_faction_hourly")
            self.conn.execute("DROP TABLE faction_hourly")
            self.conn.execute("DELETE FROM faction_item_hourly")
            self._schema(SCHEMA)
        kpi_columns = {r[1] for r in self.conn.execute("PRAGMA table_info(item_kpis)")}
        if "suffix" not in kpi_columns:
            # first version of the statistics: rebuilt after the next download
            self.conn.execute("DROP TABLE item_kpis")
            self._schema(SCHEMA)
            kpi_columns = {r[1] for r in self.conn.execute("PRAGMA table_info(item_kpis)")}
        from .kpis import V2_TYPES
        for name, kind in V2_TYPES.items():  # methodology v2 (section 12)
            if name not in kpi_columns:
                self.conn.execute(f"ALTER TABLE item_kpis ADD COLUMN {name} {kind}")
        auction_columns = {r[1] for r in self.conn.execute("PRAGMA table_info(auctions)")}
        for name in ("suffix", "bonus_lists", "modifiers", "outcome_reason", "cancel_signal"):
            if name not in auction_columns:
                self.conn.execute(f"ALTER TABLE auctions ADD COLUMN {name} TEXT")
        scan_columns = {r[1] for r in self.conn.execute("PRAGMA table_info(addon_scans)")}
        if "api_final" not in scan_columns:
            self.conn.execute("ALTER TABLE addon_scans ADD COLUMN api_final INTEGER NOT NULL"
                              " DEFAULT 0")
        if "api_checked_at" not in scan_columns:
            self.conn.execute("ALTER TABLE addon_scans ADD COLUMN api_checked_at INTEGER")
        items_cols = {r[1] for r in self.conn.execute("PRAGMA table_info(items)")}
        for name in ("sell_price", "item_class", "item_subclass", "item_level"):
            if name not in items_cols:
                self.conn.execute(f"ALTER TABLE items ADD COLUMN {name} INTEGER")
        item_columns = {r[1] for r in self.conn.execute("PRAGMA table_info(item_snapshots)")}
        if "total_value" not in item_columns:
            self.conn.execute("ALTER TABLE item_snapshots ADD COLUMN total_value INTEGER")
        row = self.conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        if row and int(row[0]) < 13:
            self._to_markets()
        if row and int(row[0]) < 3:
            self._remove_repeated_snapshots()
        if row and int(row[0]) < 5:
            self._remove_empty_snapshots()
        if row and int(row[0]) < 7:
            fixed = self.repair_scan_references()
            if fixed:
                log.info("Repaired %d auction(s) that pointed at deleted scans", fixed)
        # New database: made current, no step to run (migrations.py).
        self.conn.execute("INSERT OR REPLACE INTO meta VALUES ('schema_version', ?)",
                          (str(migrations.latest() if row is None
                               else max(int(row[0]), migrations.BASELINE)),))

    def _to_markets(self) -> None:
        """v13: houses are combined by server type and faction (markets.py).
        Find the server type of the stored houses in their raw files, then
        empty what was combined per faction: it is combined again per market
        at the next start (needs_unify / needs_kpis)."""
        self.backfill_server_types()
        for view in ("v_faction_sales_hourly", "v_faction_sales_daily"):
            self.conn.execute(f"DROP VIEW IF EXISTS {view}")
        self._schema(SCHEMA)
        for table in ("faction_item_hourly", "faction_hourly", "latest_item_totals",
                      "latest_variant_totals", "latest_faction_totals", "latest_totals"):
            self.conn.execute(f"DELETE FROM {table}")
        self.conn.execute("DELETE FROM item_kpis")
        self.conn.execute("DELETE FROM meta WHERE key = 'kpis_v2_computed_at'")
        try:
            self.conn.execute("DROP TABLE IF EXISTS kpi_calibration")
            from .kpis import ROLLUP_SCHEMA
            self._schema(ROLLUP_SCHEMA)
        except sqlite3.OperationalError:
            pass
        self.conn.commit()

    def backfill_server_types(self) -> int:
        """Server type of the houses saved before it was stored, read from the
        start of their latest raw file ('rulesets'); PvE when none is left.
        Returns how many houses were set."""
        import gzip
        import json
        import re

        from . import markets

        done = 0
        rows = self.conn.execute(
            "SELECT h.region, h.house_id, (SELECT MAX(taken_at) FROM snapshots s"
            " WHERE s.region = h.region AND s.house_id = h.house_id) FROM houses h"
            " WHERE h.server_type IS NULL").fetchall()
        for region, house_id, taken_at in rows:
            server_type = None
            if taken_at:
                path = raw_file(self.path.parent, region, house_id, taken_at)
                try:
                    with gzip.open(path, "rt", encoding="utf-8") as fh:
                        head = fh.read(4096)
                    found = re.search(r'"rulesets":\s*(\[[^\]]*\])', head)
                    if found:
                        server_type = markets.server_type_of(json.loads(found.group(1)))
                except (OSError, ValueError, EOFError):
                    pass
            self.conn.execute("UPDATE houses SET server_type = ? WHERE region = ?"
                              " AND house_id = ?",
                              (server_type or markets.DEFAULT_TYPE, region, house_id))
            done += 1
        return done

    def _remove_repeated_snapshots(self) -> None:
        """Version 2 stored the same Blizzard data again when it was downloaded
        twice (every 15 minutes, while Blizzard publishes about once an hour).
        Those copies show 0 new and 0 disappeared auctions. Remove them."""
        with self.conn:
            self.conn.execute("""
                CREATE TEMP TABLE repeated AS
                SELECT s.id FROM snapshots s
                WHERE s.new_auctions = 0 AND s.ended_auctions = 0 AND s.auctions > 0
                  AND EXISTS (SELECT 1 FROM snapshots p WHERE p.region = s.region
                              AND p.house_id = s.house_id AND p.taken_at < s.taken_at)""")
            self.conn.execute("DELETE FROM item_snapshots WHERE snapshot_id IN"
                              " (SELECT id FROM repeated)")
            self.conn.execute("DELETE FROM snapshots WHERE id IN (SELECT id FROM repeated)")
            self.conn.execute("DROP TABLE repeated")

    def _remove_empty_snapshots(self) -> None:
        """Older versions stored scans of houses that have no auctions at all."""
        with self.conn:
            self.conn.execute("DELETE FROM item_snapshots WHERE snapshot_id IN"
                              " (SELECT id FROM snapshots WHERE auctions = 0)")
            self.conn.execute("DELETE FROM snapshots WHERE auctions = 0")
            self.conn.execute("DELETE FROM latest_totals")  # rebuilt by backfill_totals

    def close(self) -> None:
        self.conn.close()

    # -- one download = one transaction ---------------------------------------
    @contextmanager
    def run_transaction(self):
        """Everything written inside is saved together at the end, or not at all.

        The write lock is taken at the start: keep what runs inside short
        (no network, no heavy work that does not need the database)."""
        if self.conn.in_transaction:
            self.conn.commit()
        begin_write(self.conn)
        self._in_run = True
        try:
            yield
            self.conn.commit()
        except BaseException:
            self.conn.rollback()
            raise
        finally:
            self._in_run = False

    def _tx(self):
        # Inside run_transaction the outer block commits; otherwise commit now.
        return nullcontext() if getattr(self, "_in_run", False) else write_tx(self.conn)

    def _stats_tx(self):
        """_tx for work that writes only computed tables (stats_tx)."""
        return nullcontext() if getattr(self, "_in_run", False) else stats_tx(self.conn)

    # -- statistics waiting to be computed (statsjob.py) ----------------------
    def mark_stats_pending(self, region: str, hours) -> None:
        """New scans of these hours wait for the statistics job. Written in
        the caller's transaction, so it is saved together with the scans."""
        mark_stats_pending(self.conn, region, hours)

    def stats_pending(self) -> dict | None:
        return stats_pending(self.conn)

    def last_auction_count(self, region: str, house_id: int) -> int | None:
        row = self.conn.execute(
            "SELECT auctions FROM snapshots WHERE region=? AND house_id=?"
            " ORDER BY taken_at DESC LIMIT 1", (region, house_id)).fetchone()
        return row[0] if row else None

    def last_modified(self, region: str, house_id: int) -> str | None:
        row = self.conn.execute(
            "SELECT last_modified FROM snapshots WHERE region=? AND house_id=? "
            "ORDER BY taken_at DESC LIMIT 1", (region, house_id)).fetchone()
        return row[0] if row else None

    def has_snapshot(self, region: str, house_id: int, taken_at: int) -> bool:
        return self.conn.execute(
            "SELECT 1 FROM snapshots WHERE region=? AND house_id=? AND taken_at=?",
            (region, house_id, taken_at)).fetchone() is not None

    def record(self, region: str, house, auctions: list | None, taken_at: datetime,
               last_modified: str | None = None,
               download_seconds: float | None = None,
               prepared: "PreparedScan | None" = None) -> bool:
        """Store one snapshot.

        Returns False (and stores nothing) when this snapshot was already
        stored, or when the data is identical to the previous download of the
        house: Blizzard publishes new data about once an hour, so most
        15-minute downloads return the same auctions again.

        prepared (prepare_scan(auctions)) can be computed beforehand, outside
        the write transaction: then auctions is not needed.
        """
        if prepared is None:
            prepared = prepare_scan(auctions or [])
        ts = int(taken_at.timestamp())
        newest = self.conn.execute(
            "SELECT MAX(taken_at) FROM snapshots WHERE region=? AND house_id=?",
            (region, house.id)).fetchone()[0]
        if newest is not None and ts <= newest:
            return False  # already stored, or older than what we have
        content_hash = prepared.content_hash
        latest = self.conn.execute(
            "SELECT content_hash FROM snapshots WHERE region=? AND house_id=?"
            " ORDER BY taken_at DESC LIMIT 1", (region, house.id)).fetchone()
        if latest:
            previous_hash = latest[0]
            if previous_hash is None:  # stored by an older version: rebuild it
                previous_hash = fingerprint(self.conn.execute(
                    "SELECT auction_id, quantity FROM auctions"
                    " WHERE region=? AND house_id=? AND ended_at IS NULL", (region, house.id)))
            if previous_hash == content_hash:
                return False
        hour = ts - ts % 3600
        row = self.conn.execute(
            "SELECT MAX(taken_at) FROM snapshots WHERE region=? AND house_id=?",
            (region, house.id)).fetchone()
        gap_hours = (ts - row[0]) / 3600 if row and row[0] else 0.0
        current, details = prepared.current, prepared.details
        with self._tx():
            c = self.conn
            server_type = markets.server_type_of(getattr(house, "rulesets", None))
            before = c.execute("SELECT server_type FROM houses WHERE region=? AND house_id=?",
                               (region, house.id)).fetchone()
            if before and before[0] and before[0] != server_type:
                # Its market changed: everything is combined again at the next start.
                c.execute("INSERT OR REPLACE INTO meta VALUES ('markets_changed', '1')")
            c.execute("INSERT INTO houses VALUES (?,?,?,?,?) ON CONFLICT(region, house_id) "
                      "DO UPDATE SET name=excluded.name, faction=excluded.faction,"
                      " server_type=excluded.server_type",
                      (region, house.id, house.name, house.faction, server_type))
            cur = c.execute("INSERT INTO snapshots (region, house_id, taken_at, last_modified,"
                            " auctions, content_hash, download_seconds) VALUES (?,?,?,?,?,?,?)",
                            (region, house.id, ts, last_modified, prepared.count, content_hash,
                             download_seconds))
            snapshot_id = cur.lastrowid

            # 1. Per item listing summary (computed in prepare_scan).
            c.executemany(
                "INSERT INTO item_snapshots (snapshot_id, item_id, min_price, median_price,"
                " quantity, auctions, total_value) VALUES (?,?,?,?,?,?,?)",
                [(snapshot_id, *r) for r in prepared.item_rows])
            c.executemany(
                "INSERT INTO variant_snapshots (snapshot_id, item_id, suffix, min_price,"
                " median_price, quantity, auctions, total_value) VALUES (?,?,?,?,?,?,?,?)",
                [(snapshot_id, *r) for r in prepared.variant_rows])

            # 2. Compare with the auctions that were listed last time.
            previous = {row[0]: row[1:] for row in c.execute(
                "SELECT auction_id, item_id, unit_price, quantity, time_left,"
                " COALESCE(suffix, '') FROM auctions "
                "WHERE region=? AND house_id=? AND ended_at IS NULL", (region, house.id))}
            # For the cancellation checks (Formulas & methodology (methodology.py) 4.2): per item
            # and suffix, the new auctions by quantity, and the cheapest auction
            # that was listed before and is still listed now.
            reposted: dict[tuple, tuple[int, int]] = {}   # (item, suffix, qty) -> (price, id)
            stayed: dict[tuple, tuple[int, int]] = {}     # (item, suffix) -> (price, id)
            for auction_id, (item_id, price, qty, _tl) in current.items():
                if price is None:
                    continue
                suffix = details[auction_id][0] or ""
                if auction_id in previous:
                    key = (item_id, suffix)
                    if key not in stayed or price < stayed[key][0]:
                        stayed[key] = (price, auction_id)
                else:
                    key = (item_id, suffix, qty)
                    if key not in reposted or price < reposted[key][0]:
                        reposted[key] = (price, auction_id)
            sales: dict[int, list[int]] = {}  # item_id -> [sold, sold_value, unknown, expired]

            def add(item_id, kind, qty, price):
                s = sales.setdefault(item_id, [0, 0, 0, 0])
                if kind == "sold":
                    s[0] += qty
                    s[1] += qty * (price or 0)
                elif kind == "unknown":
                    s[2] += qty
                else:
                    s[3] += qty

            ended = []
            for auction_id, (item_id, price, qty, time_left, suffix) in previous.items():
                if auction_id in current:
                    continue
                outcome = guess_outcome(time_left, gap_hours)
                add(item_id, outcome, qty, price)
                signal = other = None
                if outcome == "sold" and price is not None:
                    signal = ""
                    hit = reposted.get((item_id, suffix, qty))
                    if hit and hit[0] <= price:
                        signal, other = "relist", hit
                    else:
                        hit = stayed.get((item_id, suffix))
                        if hit and hit[0] <= price * CANCEL_UNDERCUT:
                            signal, other = "undercut", hit
                ended.append((ts, outcome, qty if outcome == "sold" else 0,
                              outcome_reason(outcome, time_left, gap_hours, signal, other),
                              signal, region, house.id, auction_id))
            c.executemany(
                "UPDATE auctions SET ended_at=?, outcome=?, sold_quantity=sold_quantity+?,"
                " outcome_reason=?, cancel_signal=? "
                "WHERE region=? AND house_id=? AND auction_id=?", ended)

            upserts = []
            for auction_id, (item_id, price, qty, time_left) in current.items():
                old = previous.get(auction_id)
                if old is not None and qty < old[2]:
                    add(item_id, "sold", old[2] - qty, price)  # partial purchase
                upserts.append((region, house.id, auction_id, item_id, price, qty, qty,
                                time_left, ts, ts, *details[auction_id]))
            c.executemany(
                "INSERT INTO auctions (region, house_id, auction_id, item_id, unit_price,"
                " start_quantity, quantity, time_left, first_seen, last_seen,"
                " suffix, bonus_lists, modifiers)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)"
                " ON CONFLICT(region, house_id, auction_id) DO UPDATE SET"
                " sold_quantity = sold_quantity + MAX(quantity - excluded.quantity, 0),"
                " quantity = excluded.quantity, time_left = excluded.time_left,"
                " last_seen = excluded.last_seen, suffix = excluded.suffix,"
                " bonus_lists = excluded.bonus_lists, modifiers = excluded.modifiers", upserts)

            new_count = sum(1 for auction_id in current if auction_id not in previous)
            total_value = sum((e[1] or 0) * e[2] for e in current.values())
            c.execute("UPDATE snapshots SET items=?, total_value=?, new_auctions=?,"
                      " ended_auctions=? WHERE id=?",
                      (len(prepared.item_rows), total_value, new_count, len(ended),
                       snapshot_id))

            # 3. Hourly sales totals. Sales are counted in the hour of the
            # snapshot that noticed them. The first snapshot of a house has no
            # "previous" to compare with, so it never produces sales.
            c.executemany(
                "INSERT INTO sales_hourly VALUES (?,?,?,?,?,?,?,?)"
                " ON CONFLICT(region, house_id, item_id, hour) DO UPDATE SET"
                " sold=sold+excluded.sold, sold_value=sold_value+excluded.sold_value,"
                " unknown=unknown+excluded.unknown, expired=expired+excluded.expired",
                [(region, house.id, item_id, hour, *s) for item_id, s in sales.items()])
        return True

    def items_without_name(self, limit: int, now: datetime | None = None) -> list[int]:
        """Item ids seen on the AH that still need a name lookup.

        That is items never looked up (or whose lookup failed, since failures
        are not saved), plus items Blizzard did not know (empty name) once
        their last try is a week old.
        """
        retry_before = int((now or datetime.now()).timestamp()) - 7 * 86400
        rows = self.conn.execute(
            "SELECT item_id FROM (SELECT DISTINCT item_id FROM item_snapshots) a"
            " LEFT JOIN items i USING (item_id)"
            " WHERE i.item_id IS NULL OR (i.name = '' AND i.fetched_at < ?)"
            " OR (i.name != '' AND i.sell_price IS NULL)"  # details added later (vendor price)
            " ORDER BY i.item_id IS NOT NULL LIMIT ?", (retry_before, limit)).fetchall()
        return [r[0] for r in rows]

    def save_items(self, items: list[tuple], now: datetime) -> None:
        """items: (item_id, name, quality[, sell_price, item_class, item_subclass,
        item_level])."""
        ts = int(now.timestamp())
        rows = []
        for it in items:
            it = tuple(it) + (None,) * (7 - len(it))
            item_id, name, quality, sell, klass, sub, level = it[:7]
            rows.append((item_id, name, quality, ts, sell, klass, sub, level))
        with self.conn:
            self.conn.executemany(
                "INSERT OR REPLACE INTO items (item_id, name, quality, fetched_at, sell_price,"
                " item_class, item_subclass, item_level) VALUES (?,?,?,?,?,?,?,?)", rows)

    # -- pre-computed totals ---------------------------------------------------
    # Totals per scan (snapshots.items / total_value / new_auctions /
    # ended_auctions) and per item per scan (item_snapshots) are written by
    # record(). The two latest_* tables hold the "all houses" totals.

    def unify_factions(self, region: str | None = None,
                       hours: list[int] | None = None) -> int:
        """Combine the stored downloads by market, hour by hour.

        For every hour, the latest scan of each house in that hour is taken
        and the houses of the same market (server type and faction,
        markets.py) are added up into faction_item_hourly and faction_hourly
        (their faction column holds the market key). With `hours` only those
        hours (unix time of their start) are rebuilt, else everything.
        Returns the number of (market, hour) rows written.
        """
        where, args = ["1=1"], []
        if region:
            where.append("s.region = ?")
            args.append(region)
        if hours is not None:
            if not hours:
                return 0
            where.append(f"(s.taken_at - s.taken_at % 3600) IN ({','.join('?' * len(hours))})")
            args += list(hours)
        c = self.conn
        with self._tx():
            if hours is None and region is None:
                c.execute("DELETE FROM meta WHERE key = 'markets_changed'")
            c.execute("DROP TABLE IF EXISTS temp.unify_scans")
            c.execute(
                "CREATE TEMP TABLE unify_scans AS SELECT id, region, house_id, faction, hour,"
                " taken_at, auctions, total_value, download_seconds FROM (SELECT s.id, s.region,"
                f" s.house_id, {markets.MARKET_SQL} AS faction,"
                " s.taken_at - s.taken_at % 3600 AS hour, s.taken_at, s.auctions,"
                " s.total_value, s.download_seconds,"
                " ROW_NUMBER() OVER (PARTITION BY s.region, s.house_id,"
                "   s.taken_at - s.taken_at % 3600 ORDER BY s.taken_at DESC) AS rn"
                " FROM snapshots s LEFT JOIN houses h"
                " ON h.region = s.region AND h.house_id = s.house_id"
                f" WHERE {' AND '.join(where)}) WHERE rn = 1", args)
            # New / disappeared since the previous unified hour of each house:
            # the scans of the house after its last scan of an earlier hour.
            c.execute("ALTER TABLE temp.unify_scans ADD COLUMN new_auctions INTEGER")
            c.execute("ALTER TABLE temp.unify_scans ADD COLUMN ended_auctions INTEGER")
            c.execute(
                "UPDATE temp.unify_scans SET (new_auctions, ended_auctions) = ("
                " SELECT SUM(s.new_auctions), SUM(s.ended_auctions) FROM snapshots s"
                " WHERE s.region = unify_scans.region AND s.house_id = unify_scans.house_id"
                " AND s.taken_at <= unify_scans.taken_at AND s.taken_at > COALESCE("
                "  (SELECT MAX(p.taken_at) FROM snapshots p WHERE p.region = unify_scans.region"
                "   AND p.house_id = unify_scans.house_id AND p.taken_at < unify_scans.hour),"
                "  -1))")
            keys = "SELECT DISTINCT region, faction, hour FROM temp.unify_scans"
            for table in ("faction_item_hourly", "faction_hourly"):
                if hours is None and region is None:
                    c.execute(f"DELETE FROM {table}")
                else:
                    c.execute(f"DELETE FROM {table} WHERE (region, faction, hour) IN ({keys})")
            c.execute(
                "INSERT INTO faction_item_hourly SELECT u.region, u.faction, u.hour, i.item_id,"
                " COUNT(*), MIN(i.min_price),"
                " CAST(SUM(i.median_price * i.quantity) / NULLIF(SUM(CASE WHEN i.median_price"
                "   IS NOT NULL THEN i.quantity END), 0) AS INTEGER),"
                " SUM(i.quantity), SUM(i.auctions), SUM(i.total_value)"
                " FROM temp.unify_scans u JOIN item_snapshots i ON i.snapshot_id = u.id"
                " GROUP BY u.region, u.faction, u.hour, i.item_id")
            written = c.execute(
                "INSERT INTO faction_hourly SELECT u.region, u.faction, u.hour, MAX(u.taken_at),"
                " COUNT(*), SUM(u.auctions), (SELECT COUNT(*) FROM faction_item_hourly f"
                "   WHERE f.region = u.region AND f.faction = u.faction AND f.hour = u.hour),"
                " SUM(u.total_value), SUM(u.new_auctions), SUM(u.ended_auctions),"
                " MAX(u.download_seconds) FROM temp.unify_scans u"
                " GROUP BY u.region, u.faction, u.hour").rowcount
            c.execute("DROP TABLE temp.unify_scans")
        return written

    def compute_kpis(self, region: str | None = None, progress=None) -> int:
        """Refresh the per item selling statistics (see kpis.py).
        progress(done, total, text) tells how far it got (see kpis.compute_kpis)."""
        from . import kpis
        written = kpis.compute_kpis(self.conn, region, progress=progress)
        self.set_meta("kpis_v2_computed_at", str(int(datetime.now().timestamp())))
        return written

    def needs_kpis(self) -> bool:
        """True when there are scans but the statistics were never computed."""
        return (self.get_meta("kpis_v2_computed_at") is None
                and self.conn.execute("SELECT 1 FROM snapshots LIMIT 1").fetchone() is not None)

    def needs_unify(self) -> bool:
        """True when stored scans are not combined by market yet."""
        if self.get_meta("markets_changed"):
            return True
        return bool(self.conn.execute(
            "SELECT 1 FROM snapshots s WHERE NOT EXISTS (SELECT 1 FROM faction_hourly f"
            " WHERE f.region = s.region AND f.hour = s.taken_at - s.taken_at % 3600) LIMIT 1"
        ).fetchone())

    def refresh_latest_totals(self, region: str | None = None) -> None:
        """Totals of the latest scan of every house, per faction and per region."""
        regions = [region] if region else [r[0] for r in self.conn.execute(
            "SELECT DISTINCT region FROM snapshots")]
        # The latest scan of every house of the region, with its faction.
        latest = (f"SELECT s.id, {markets.MARKET_SQL} AS faction, s.taken_at,"
                  " s.auctions, s.total_value FROM snapshots s"
                  " LEFT JOIN houses h ON h.region = s.region AND h.house_id = s.house_id"
                  " WHERE s.region = ? AND s.taken_at = (SELECT MAX(taken_at) FROM snapshots l"
                  " WHERE l.region = s.region AND l.house_id = s.house_id)")
        with self._stats_tx():
            for reg in regions:
                for table in ("latest_item_totals", "latest_variant_totals",
                              "latest_faction_totals", "latest_totals"):
                    self.conn.execute(f"DELETE FROM {table} WHERE region = ?", (reg,))
                self.conn.execute(
                    "INSERT INTO latest_item_totals SELECT ?, l.faction, i.item_id,"
                    " SUM(i.auctions), SUM(i.quantity), SUM(i.total_value), MIN(i.min_price)"
                    f" FROM item_snapshots i JOIN ({latest}) l ON l.id = i.snapshot_id"
                    " GROUP BY l.faction, i.item_id", (reg, reg))
                self.conn.execute(
                    "INSERT INTO latest_variant_totals SELECT ?, l.faction, v.item_id, v.suffix,"
                    " SUM(v.auctions), SUM(v.quantity), SUM(v.total_value), MIN(v.min_price)"
                    f" FROM variant_snapshots v JOIN ({latest}) l ON l.id = v.snapshot_id"
                    " GROUP BY l.faction, v.item_id, v.suffix", (reg, reg))
                self.conn.execute(
                    "INSERT INTO latest_faction_totals SELECT ?, l.faction, MAX(l.taken_at),"
                    " COUNT(*), COALESCE(SUM(l.auctions), 0),"
                    " (SELECT COUNT(*) FROM latest_item_totals t WHERE t.region = ?"
                    "  AND t.faction = l.faction), SUM(l.total_value)"
                    f" FROM ({latest}) l GROUP BY l.faction", (reg, reg, reg))
                self.conn.execute(
                    "INSERT INTO latest_totals SELECT ?, MAX(data_time), COALESCE(SUM(houses), 0),"
                    " COALESCE(SUM(auctions), 0),"
                    " (SELECT COUNT(DISTINCT item_id) FROM latest_item_totals WHERE region = ?),"
                    " SUM(total_value) FROM latest_faction_totals WHERE region = ?",
                    (reg, reg, reg))

    def backfill_totals(self) -> int:
        """Compute totals for scans stored without them (older versions).

        Uses the auctions table, so for scans whose ended auctions were
        already pruned (keep_auction_days) the values are approximate.
        Returns the number of scans that were completed.
        """
        c = self.conn
        missing = c.execute(
            "SELECT id, region, house_id, taken_at FROM snapshots"
            " WHERE items IS NULL OR total_value IS NULL OR new_auctions IS NULL"
            " OR ended_auctions IS NULL OR EXISTS (SELECT 1 FROM item_snapshots i"
            " WHERE i.snapshot_id = snapshots.id AND i.total_value IS NULL)").fetchall()
        for snapshot_id, region, house_id, ts in missing:
            listed = ("FROM auctions WHERE region = ? AND house_id = ?"
                      " AND first_seen <= ? AND last_seen >= ?")
            args = (region, house_id, ts, ts)
            with c:
                values = dict(c.execute(
                    f"SELECT item_id, SUM(unit_price * quantity) {listed} GROUP BY item_id",
                    args))
                c.executemany(
                    "UPDATE item_snapshots SET total_value = ?"
                    " WHERE snapshot_id = ? AND item_id = ? AND total_value IS NULL",
                    [(v, snapshot_id, item_id) for item_id, v in values.items()])
                c.execute(
                    "UPDATE snapshots SET"
                    " items = COALESCE(items, (SELECT COUNT(*) FROM item_snapshots"
                    "   WHERE snapshot_id = :id)),"
                    " total_value = COALESCE(total_value, (SELECT SUM(total_value)"
                    "   FROM item_snapshots WHERE snapshot_id = :id)),"
                    " new_auctions = COALESCE(new_auctions, (SELECT COUNT(*) FROM auctions"
                    "   WHERE region = :r AND house_id = :h AND first_seen = :ts)),"
                    " ended_auctions = COALESCE(ended_auctions, (SELECT COUNT(*) FROM auctions"
                    "   WHERE region = :r AND house_id = :h AND ended_at = :ts))"
                    " WHERE id = :id",
                    {"id": snapshot_id, "r": region, "h": house_id, "ts": ts})
        has_latest = c.execute("SELECT 1 FROM latest_totals LIMIT 1").fetchone()
        if missing or not has_latest:
            self.refresh_latest_totals()
        return len(missing)

    # -- Database Cleanup ------------------------------------------------------
    def _scan_signature(self, snapshot_id: int) -> str:
        """Fingerprint of a stored scan from its per-item totals."""
        h = hashlib.sha1()
        for row in self.conn.execute(
                "SELECT item_id, quantity, auctions, COALESCE(min_price, -1)"
                " FROM item_snapshots WHERE snapshot_id = ? ORDER BY item_id", (snapshot_id,)):
            h.update(b"%d:%d:%d:%d;" % row)
        return h.hexdigest()

    def find_duplicate_scans(self) -> list[int]:
        """Scans identical to the previous scan of the same house (the newer copies).

        Two scans are identical when they have the same data fingerprint, or,
        for scans saved without one, the same number of auctions and exactly
        the same per-item quantities, auction counts and lowest prices, with
        no new and no disappeared auctions in between.
        """
        duplicates = []
        houses = self.conn.execute("SELECT DISTINCT region, house_id FROM snapshots").fetchall()
        for region, house_id in houses:
            scans = self.conn.execute(
                "SELECT id, auctions, content_hash, new_auctions, ended_auctions"
                " FROM snapshots WHERE region = ? AND house_id = ? ORDER BY taken_at",
                (region, house_id)).fetchall()
            kept = None  # (auctions, content_hash, signature) of the last kept scan
            for scan_id, auctions, content_hash, new, ended in scans:
                signature = self._scan_signature(scan_id)
                if kept is not None:
                    same_hash = content_hash is not None and content_hash == kept[1]
                    same_items = (auctions == kept[0] and signature == kept[2]
                                  and not new and not ended)
                    if same_hash or same_items:
                        duplicates.append(scan_id)
                        continue  # compare the next scan with the older kept one
                kept = (auctions, content_hash, signature)
        return duplicates

    def delete_scans(self, scan_ids: list[int], progress=None) -> None:
        """Delete scans and combine the faction totals of their hours again.

        progress(text, done, total) reports each step (done/total = None
        when it cannot be counted)."""
        progress = progress or (lambda *_args: None)
        hours: set[int] = set()
        for i in range(0, len(scan_ids), 500):
            chunk = scan_ids[i:i + 500]
            hours.update(r[0] for r in self.conn.execute(
                "SELECT DISTINCT taken_at - taken_at % 3600 FROM snapshots"
                f" WHERE id IN ({','.join('?' * len(chunk))})", chunk))
        step = 50
        with self._tx():
            for i in range(0, len(scan_ids), step):
                progress("removing their prices", i, len(scan_ids))
                chunk = scan_ids[i:i + step]
                marks = ",".join("?" * len(chunk))
                for table in ("item_snapshots", "variant_snapshots"):
                    self.conn.execute(f"DELETE FROM {table} WHERE snapshot_id IN ({marks})",
                                      chunk)
                self.conn.execute(f"DELETE FROM snapshots WHERE id IN ({marks})", chunk)
            # Auctions seen in a deleted copy were also in the older scan it
            # copied: point them back at a scan that still exists.
            progress("updating the auctions that pointed at them", None, None)
            self._repair_scan_references()
        ordered = sorted(hours)
        for i in range(0, len(ordered), 24):
            progress("combining the faction totals of those hours again", i, len(ordered))
            self.unify_factions(hours=ordered[i:i + 24])
        progress("refreshing the latest totals", None, None)
        self.refresh_latest_totals()

    def repair_scan_references(self) -> int:
        """Point auction times that name a deleted scan at a scan that exists.

        Returns how many auctions were changed.
        """
        with self._tx():
            return self._repair_scan_references()

    def _repair_scan_references(self) -> int:
        def scan_exists(column: str) -> str:
            return (f"EXISTS (SELECT 1 FROM snapshots s WHERE s.region = auctions.region"
                    f" AND s.house_id = auctions.house_id AND s.taken_at = auctions.{column})")

        def nearest(column: str, op: str, agg: str) -> str:
            return (f"(SELECT {agg}(s.taken_at) FROM snapshots s WHERE s.region = auctions.region"
                    f" AND s.house_id = auctions.house_id AND s.taken_at {op} auctions.{column})")

        changed = 0
        # Last seen in a deleted copy: the scan it copied (the latest one before).
        # First seen / ended in a deleted scan: the next scan that exists.
        for column, op, agg in (("last_seen", "<=", "MAX"), ("first_seen", ">=", "MIN"),
                                ("ended_at", ">=", "MIN")):
            target = nearest(column, op, agg)
            changed += self.conn.execute(
                f"UPDATE auctions SET {column} = {target}"
                f" WHERE {column} IS NOT NULL AND NOT {scan_exists(column)}"
                f" AND {target} IS NOT NULL").rowcount
        # Keep first_seen <= last_seen.
        self.conn.execute("UPDATE auctions SET last_seen = first_seen WHERE last_seen < first_seen")
        return changed

    def add_api_requests(self, timestamps: list[float]) -> None:
        per_minute: dict[int, int] = {}
        for t in timestamps:
            minute = int(t) - int(t) % 60
            per_minute[minute] = per_minute.get(minute, 0) + 1
        with self.conn:
            self.conn.executemany(
                "INSERT INTO api_requests VALUES (?, ?) ON CONFLICT(minute)"
                " DO UPDATE SET count = count + excluded.count", per_minute.items())

    def get_meta(self, key: str) -> str | None:
        row = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else None

    def set_meta(self, key: str, value: str) -> None:
        with self._tx():
            self.conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, value))

    def set_last_run_requests(self, count: int, when: datetime) -> None:
        with self.conn:
            self.conn.executemany("INSERT OR REPLACE INTO meta VALUES (?, ?)", [
                ("last_run_requests", str(count)),
                ("last_run_at", str(int(when.timestamp())))])

    def api_request_times(self, since: float) -> list[float]:
        """Approximate request times since `since` (one per request, at its minute)."""
        out: list[float] = []
        for minute, count in self.conn.execute(
                "SELECT minute, count FROM api_requests WHERE minute >= ?", (int(since) - 60,)):
            out.extend([float(minute)] * count)
        return out

    def prune_auctions(self, keep_days: int, now: datetime) -> None:
        """Delete individual ended auctions older than keep_days.

        The summaries (item_snapshots, sales_hourly) are kept forever.
        """
        if keep_days <= 0:
            return
        cutoff = int(now.timestamp()) - keep_days * 86400
        with self.conn:
            self.conn.execute("DELETE FROM auctions WHERE ended_at IS NOT NULL AND ended_at < ?",
                              (cutoff,))
            self.conn.execute("DELETE FROM api_requests WHERE minute < ?",
                              (int(now.timestamp()) - 90 * 86400,))



# -- Database management (Maintenance page) -------------------------------------------------
# Average bytes of one stored row, used when SQLite cannot measure its tables
# (the dbstat table is not in every SQLite build).
ITEM_ROW_BYTES = 40
VARIANT_ROW_BYTES = 55


def raw_file(data_dir: Path, region: str, house_id: int, taken_at: int) -> Path:
    """Where storage.save_snapshot wrote the raw data of a download."""
    when = datetime.fromtimestamp(taken_at, timezone.utc)
    return (data_dir / "snapshots" / region / when.strftime("%Y-%m-%d")
            / f"{when.strftime('%H%M')}_house_{house_id}.json.gz")


def _row_bytes(conn, table: str, rows: int, fallback: int) -> float:
    if rows <= 0:
        return fallback
    try:
        size = conn.execute("SELECT SUM(pgsize) FROM dbstat WHERE name = ?", (table,)).fetchone()[0]
    except sqlite3.OperationalError:
        return fallback
    return size / rows if size else fallback


def list_downloads(conn, data_dir: Path | None = None) -> list[dict]:
    """Every stored download (one scan of one house), newest first.

    size_db is an estimate of the space its rows take in history.db; size_raw
    is the size of its raw .json.gz file (0 when it was already deleted).
    """
    rows = conn.execute(
        "SELECT s.id, s.region, s.house_id, COALESCE(h.name, '') AS house,"
        " COALESCE(h.faction, '') AS faction, s.taken_at, s.auctions, s.items,"
        " s.total_value, s.new_auctions, s.ended_auctions, s.download_seconds,"
        " COALESCE(h.server_type, 'pve') AS server_type"
        " FROM snapshots s LEFT JOIN houses h ON h.region = s.region AND h.house_id = s.house_id"
        " ORDER BY s.taken_at DESC, s.region, s.house_id").fetchall()
    cols = ("id", "region", "house_id", "house", "faction", "taken_at", "auctions", "items",
            "total_value", "new_auctions", "ended_auctions", "download_seconds", "server_type")
    variants = dict(conn.execute(
        "SELECT snapshot_id, COUNT(*) FROM variant_snapshots GROUP BY snapshot_id").fetchall())
    item_rows = sum(r[7] or 0 for r in rows)
    item_bytes = _row_bytes(conn, "item_snapshots", item_rows, ITEM_ROW_BYTES)
    variant_bytes = _row_bytes(conn, "variant_snapshots", sum(variants.values()),
                               VARIANT_ROW_BYTES)
    out = []
    for r in rows:
        d = dict(zip(cols, r))
        d["variants"] = variants.get(d["id"], 0)
        d["size_db"] = int((d["items"] or 0) * item_bytes + d["variants"] * variant_bytes)
        d["size_raw"] = 0
        if data_dir is not None:
            try:
                d["size_raw"] = raw_file(data_dir, d["region"], d["house_id"],
                                         d["taken_at"]).stat().st_size
            except OSError:
                pass
        out.append(d)
    return out


def delete_raw_files(data_dir: Path, scans: list[tuple[str, int, int]]) -> int:
    """Delete the raw files of (region, house_id, taken_at) downloads; returns
    how many were deleted."""
    deleted = 0
    for region, house_id, taken_at in scans:
        try:
            raw_file(data_dir, region, house_id, taken_at).unlink()
            deleted += 1
        except OSError:
            pass
    return deleted


# Tables emptied by "Clear database". Item names and API request counts are
# kept: names would cost thousands of API requests to look up again, and the
# request counts are needed to stay under Blizzard's hourly limit.
CLEARED_TABLES = ("item_snapshots", "variant_snapshots", "snapshots", "auctions",
                  "sales_hourly", "latest_item_totals", "latest_variant_totals",
                  "latest_faction_totals", "latest_totals", "faction_item_hourly",
                  "faction_hourly", "item_kpis", "kpi_rollup_state", "kpi_daily", "kpi_hours",
                  "kpi_to_sell", "kpi_listed", "kpi_posted", "kpi_price_daily", "kpi_calibration",
                  "addon_scans", "addon_auctions", "addon_sellers", "my_auction_results")


def clear_history_file(path: Path, progress=None) -> None:
    """Delete all price, auction and sales history from the database file.
    progress(text, done, total) reports each step."""
    progress = progress or (lambda *_args: None)
    if not path.exists():
        return
    conn = sqlite3.connect(path, timeout=60)
    try:
        split = dbfiles.stats_path(path).exists()
        if split:
            dbfiles.attach(conn, path)
        existing = {r[0] for r in conn.execute("SELECT name FROM main.sqlite_master")}
        if split:
            existing |= {r[0] for r in conn.execute("SELECT name FROM stats.sqlite_master")}
        tables = [t for t in CLEARED_TABLES if t in existing]
        with conn:
            for i, table in enumerate(tables):
                progress(f"emptying {table}", i, len(tables))
                conn.execute(f"DELETE FROM {table}")
        progress("giving the disk space back (can take a few minutes)", None, None)
        conn.execute("VACUUM main")  # give the disk space back
        if split:
            conn.execute("VACUUM stats")
    finally:
        conn.close()
