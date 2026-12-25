"""The tables, indexes and views of history.db (created by HistoryDB; the
computed tables go to stats.db, dbfiles.schema_script). A change of an
existing database is a step of migrations.py."""

AUCTIONS_ENDED_INDEX = ("CREATE INDEX IF NOT EXISTS ix_auctions_ended ON auctions"
                        " (region, house_id, ended_at, first_seen);")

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

-- Individual auctions, used to estimate sales. Kept for keep_auction_days
-- (Settings), then only their sums stay (sales_hourly, kpi_* in stats.db).
-- Compact on purpose (about 100 bytes a row with its indexes; ~3 million
-- new auctions a day): the explanation of a result is written when it is
-- shown (history.outcome_reason), and the item's bonus IDs and other API
-- fields, the same few for millions of auctions, are in item_variants.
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
    variant_id     INTEGER,                -- item_variants: bonus IDs and other fields (NULL = none)
    cancel_signal  TEXT,                   -- for 'sold': 'relist' / 'undercut' = really a
                                           -- cancellation, '' = genuine sale, NULL = not checked
    cancel_ref     INTEGER,                -- the auction that showed the cancellation
    expires_lo     INTEGER,                -- D2: it cannot expire before this (unix time)
    listed_h       INTEGER,                -- quant review 1: listing time (2 / 8 / 24 h) from
                                           -- its first sighting, NULL = not known
    posted_after   INTEGER,                -- the house's picture before its first sighting
    p_sold         REAL,                   -- for 'unknown': chance it was bought (saleclock.py)
    PRIMARY KEY (region, house_id, auction_id)
) WITHOUT ROWID;
-- The auctions of one item listed now (order book, item sheet): small, only
-- the auctions not ended.
CREATE INDEX IF NOT EXISTS ix_auctions_open_item ON auctions (region, house_id, item_id)
    WHERE ended_at IS NULL;
-- Per item, for the selling statistics (kpis.py).
CREATE INDEX IF NOT EXISTS ix_auctions_item ON auctions (region, house_id, item_id, first_seen);
-- By end time: ended in a period (statistics, clean-up), and, with
-- first_seen read from the index itself, listed in one scan (first_seen <= T
-- and ended after T or still listed) or new since a time. Both columns are
-- written once per auction, so the index never moves at each download.
CREATE INDEX IF NOT EXISTS ix_auctions_ended ON auctions (region, house_id, ended_at, first_seen);

-- The item's bonus IDs ("12722,1485") and its other API fields (JSON) of an
-- auction; '' = none. One row per different pair.
CREATE TABLE IF NOT EXISTS item_variants (
    variant_id  INTEGER PRIMARY KEY,
    bonus_lists TEXT NOT NULL DEFAULT '',
    modifiers   TEXT NOT NULL DEFAULT '',
    UNIQUE (bonus_lists, modifiers)
);

-- A2-01 (PR 10B, lifecycle.py): every auction re-opened because it was listed
-- again after it had been ended (prevented), every historical repair and every
-- row a repair left alone (historical / skipped, one batch per run), every
-- restore of a repair (restored) and every identity conflict episode (an id
-- listed again with another item, price, variant or more units).
-- Append-only except seen_last (the last picture of an episode) and
-- restored_at: the whole row before and after (before_row / after_row) and the
-- hourly sales taken back or added (sales_delta) are kept, so that restore()
-- can undo a repair exactly or refuse.
CREATE TABLE IF NOT EXISTS auction_reopenings (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    region       TEXT    NOT NULL,
    house_id     INTEGER NOT NULL,
    auction_id   INTEGER NOT NULL,
    kind         TEXT    NOT NULL,   -- prevented / historical / skipped / identity_conflict / restored
    batch        TEXT,               -- the repair run (R...), restore (U...) or picture (P...)
    at           INTEGER NOT NULL,   -- the picture (prevented) or run time
    evidence     TEXT,               -- exact / estimated / unrecoverable:<why> / conflict detail
    ended_before INTEGER,
    ended_after  INTEGER,
    before_row   TEXT    NOT NULL,   -- JSON
    after_row    TEXT,               -- JSON (conflicts: what the picture listed)
    sales_delta  TEXT    NOT NULL,   -- JSON list
    seen_last    INTEGER,            -- conflicts and skips: last picture of the episode
    restores     INTEGER,            -- restored: the id of the record undone
    restored_at  INTEGER
);
CREATE INDEX IF NOT EXISTS ix_auction_reopenings_auction
    ON auction_reopenings (region, house_id, auction_id);
CREATE INDEX IF NOT EXISTS ix_auction_reopenings_batch
    ON auction_reopenings (region, batch);

-- A2-01 activation baselines (lifecycle.record_baseline, review P0-59): every
-- violation present when a baseline was taken (kind, key = house:auction or
-- house:item:hour, value = how bad), plus one 'audit_max_id' row, so that new,
-- worsened and resolved violations can be told apart from pre-existing ones.
CREATE TABLE IF NOT EXISTS lifecycle_baseline (
    baseline_id INTEGER NOT NULL,
    region      TEXT    NOT NULL,
    kind        TEXT    NOT NULL,
    key         TEXT    NOT NULL,
    value       INTEGER,
    at          INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_lifecycle_baseline
    ON lifecycle_baseline (baseline_id, region);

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
-- PR 5: what the app said about each traded item, one picture a day taken
-- when the day's first statistics run is published and never changed
-- (kpisnapshot.py). Kept kpisnapshot.SNAPSHOT_DAYS days. Review P1-16: every
-- row names the statistics run that computed it (kpi_snapshot_runs) and when
-- it became available (published): a replay never sees it before.
CREATE TABLE IF NOT EXISTS kpi_snapshot_runs (
    run_id       TEXT PRIMARY KEY,     -- "<started_at>-<settings hash>"
    started_at   INTEGER NOT NULL,     -- the run began computing (settings read then)
    computed_at  INTEGER,              -- item_kpis.computed_at of the run's markets
    published_at INTEGER NOT NULL,     -- the statistics were published (available)
    app_version  TEXT, settings_hash TEXT,
    settings     TEXT NOT NULL,        -- every setting in use, JSON (recoverable)
    scopes       TEXT NOT NULL,        -- JSON: the markets the run computed and pictured
    status       TEXT NOT NULL         -- published
) WITHOUT ROWID;
-- PR 6 review P1-22: which statistics run published each market's figures
-- (every run, not only the day's first): the decision journal names the run
-- behind a recommendation through it (kpisnapshot.record_publication).
CREATE TABLE IF NOT EXISTS kpi_market_runs (
    region       TEXT NOT NULL,
    scope        TEXT NOT NULL,
    run_id       TEXT NOT NULL,        -- kpi_snapshot_runs.run_id (settings, app version)
    computed_at  INTEGER NOT NULL,     -- newest item_kpis.computed_at of the market in that run
    published_at INTEGER NOT NULL,
    PRIMARY KEY (region, scope, run_id)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS kpi_snapshots (
    region TEXT NOT NULL, scope TEXT NOT NULL, day INTEGER NOT NULL,  -- day = unix time // 86400
    item_id INTEGER NOT NULL, suffix TEXT NOT NULL DEFAULT '',
    computed_at INTEGER NOT NULL, version TEXT,  -- app version + settings hash
    run_id TEXT, available_at INTEGER,           -- review P1-16: the run, when published
    rec_price INTEGER, rec_listing INTEGER, rec_prob_2h REAL, rec_prob_8h REAL,
    rec_prob_24h REAL, rec_prob_src TEXT, min_price_now INTEGER, p25 INTEGER, p50 INTEGER,
    p75 INTEGER, p90 INTEGER, price_8h_80 INTEGER, floor_price INTEGER, reserve_price INTEGER,
    sell_floor INTEGER, demand_24h_p50 REAL, velocity_per_hour REAL, stack_size INTEGER,
    grade TEXT, engine TEXT, gear_price INTEGER, gear_rate REAL, rules_arm TEXT,
    PRIMARY KEY (region, scope, day, item_id, suffix)
) WITHOUT ROWID;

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
    -- report 45 F9 (PR A0): the newest auction scan the statistics run read for
    -- this market (the age of the data); NULL = unknown (a run before PR A0)
    snapshot_at INTEGER,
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
    suffix      TEXT NOT NULL DEFAULT '',  -- random suffix ("of the Eagle"), from the name
    PRIMARY KEY (region, character, mail_key)
);
CREATE INDEX IF NOT EXISTS ix_my_results_item ON my_auction_results (item_id, received_at);
-- Mails the scanner addon recorded twice (before 1.7.0): the second read of a
-- mail after its gold or items were taken. Kept only so they are not imported
-- again and the addon is told it may free them (scanner_note.py).
CREATE TABLE IF NOT EXISTS my_mail_skipped (
    region      TEXT NOT NULL,
    character   TEXT NOT NULL,
    mail_key    TEXT NOT NULL,
    imported_at INTEGER NOT NULL,
    PRIMARY KEY (region, character, mail_key)
);

-- Purchase evidence (10G.4-B, migration 31, report docs/audit/42): the "Auction
-- won" invoices the Scanner reads in the mailbox. Kept as they came, with the
-- file they came from; never a purchase of its own (my_buys is not written).
-- A mail is linked to a purchase only when exactly one purchase fits it and
-- that purchase fits no other mail (wonmails.py); otherwise link_reason says why.
CREATE TABLE IF NOT EXISTS my_won_mails (
    region        TEXT NOT NULL,
    character     TEXT NOT NULL,
    mail_key      TEXT NOT NULL,     -- the Scanner's stable key (also its acknowledgement)
    received_at   INTEGER NOT NULL,  -- estimated by the game from the days left
    house_label   TEXT,
    realm         TEXT,
    item_id       INTEGER,           -- NULL when neither the link nor the name tells it
    suffix        TEXT NOT NULL DEFAULT '',
    item_name     TEXT,
    quantity      INTEGER,
    gross         INTEGER,           -- copper paid for the whole stack (invoice bid)
    unit_price    INTEGER,           -- gross / quantity, rounded
    seller        TEXT,
    source_sha256 TEXT NOT NULL,     -- the saved file (or kept copy) it was first read from
    source_path   TEXT NOT NULL,
    imported_at   INTEGER NOT NULL,
    link_state    TEXT NOT NULL DEFAULT 'unlinked',  -- linked / unlinked
    link_reason   TEXT,              -- wonmails.REASONS
    buy_id        INTEGER,           -- my_buys.id, only when linked
    candidates    INTEGER,           -- purchases that fit at the last check
    checked_at    INTEGER,           -- last time the link decision changed
    PRIMARY KEY (region, character, mail_key)
);
CREATE INDEX IF NOT EXISTS ix_my_won_mails_buy ON my_won_mails (region, buy_id);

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
    api_checked_at INTEGER,           -- newest API download when it was last matched
    -- review P0-14: the import, apart from the game's status above.
    -- complete = every row of the file stored (only then a full picture of the
    -- house), partial = rows missing (a bad row, a cut file: a later copy fills
    -- them), summary = the file held no rows of it, unplaced = rows whose place
    -- in the scan could not be told for sure (kept as evidence, never used)
    import_state  TEXT,
    rows_expected INTEGER,            -- rows the file held (NULL: cut, unknown)
    rows_rejected INTEGER             -- rows of the last copy read that could not be read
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
-- The few rows with a seller (the user's own auctions, My auctions page).
CREATE INDEX IF NOT EXISTS ix_addon_auctions_seller ON addon_auctions (scan_id) WHERE seller != '';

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
    -- What the auction house showed at the post (addon 1.8.0+, sellresults.py):
    lowest      INTEGER,          -- cheapest unit price of the other sellers
    others      INTEGER,          -- units the other sellers had on sale
    ah_state    TEXT,             -- done (search answered) / searching / none
    app_price   INTEGER,          -- the app's price for "Sell within"
    sell_within INTEGER,          -- hours
    price_mode  TEXT,             -- app / smart / undercut / flip
    commodity   INTEGER,
    auction_id  INTEGER,          -- T4: the game's id of the auction (addon 1.10.0+)
    id_match    TEXT,             -- PR 4: how sure the id is (ownresults.SURE_ID): single /
                                  -- same / fifo / foreign (2.6.0+), legacy / lifo (older)
    seq         INTEGER,          -- PR 4: the addon's number of the post (2.6.0+)
    collided    INTEGER,          -- other posts (and unresolved evidence) sharing the first
                                  -- six key columns: then an id without seq is not trusted
    -- PR 5 (database version 22): which post of those sharing the first six
    -- key columns: "s<seq>.<k>" (2.6.0+) or "n.<k>" (ownresults._ident)
    ident       TEXT NOT NULL DEFAULT 'n.0',
    -- PR 6 (database version 23): the decision behind this post, as the
    -- addon wrote it into the post log (Price Broker 2.8.0+; never guessed)
    decision_id TEXT,
    journal     INTEGER,          -- 1: the journal was recording, 0: switched off, NULL: before 2.8.0
    PRIMARY KEY (region, character, posted_at, item_id, quantity, unit_price, ident)
) WITHOUT ROWID;
-- PR 4 (review P1-11): posts whose my_posts key (one-second resolution, no
-- suffix, duration or deposit) another post already held, kept whole instead
-- of being dropped. PR 5 (version 22) made each a post of its own in my_posts
-- (reconciled = 1, the row stays); since then only evidence whose identity
-- cannot be told (it may be any of several stored posts) is added here.
CREATE TABLE IF NOT EXISTS my_post_collisions (
    region      TEXT NOT NULL,
    character   TEXT NOT NULL,
    posted_at   INTEGER NOT NULL,
    item_id     INTEGER NOT NULL,
    quantity    INTEGER NOT NULL,
    unit_price  INTEGER NOT NULL,
    fingerprint TEXT NOT NULL,    -- suffix|duration|deposit|auction id|seq#n-th identical one
    reason      TEXT,
    detail      TEXT,             -- JSON: post = every field of the logged post
    imported_at INTEGER NOT NULL,
    reconciled  INTEGER,          -- PR 5: 1 = made a post of its own in my_posts
    PRIMARY KEY (region, character, posted_at, item_id, quantity, unit_price, fingerprint)
);
-- PR 6 (database version 23): the decision journal (decisionjournal.py,
-- docs/audit/06 and 15). Price Broker Forever writes one record per post
-- made from its tab and, later, execution records; the app stores each one
-- whole (raw) and never changes what the addon recorded. Ids:
-- "<install>:<session>:<seq>" (records), "<install>:<session>:o<n>"
-- (opportunities); never the auction id.
CREATE TABLE IF NOT EXISTS dj_install (
    region           TEXT NOT NULL,
    install          TEXT NOT NULL,     -- random id of one saved file
    activated_at     INTEGER,           -- first load of an addon with the journal
    first_imported_at INTEGER NOT NULL,
    last_imported_at INTEGER NOT NULL,
    PRIMARY KEY (region, install)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS dj_opportunity (
    region         TEXT NOT NULL,
    opportunity_id TEXT NOT NULL,
    parent_id      TEXT,             -- the opportunity whose rest of a stack this is
    install        TEXT NOT NULL,
    character      TEXT NOT NULL,    -- Name-Realm
    market         TEXT,
    item_id        INTEGER NOT NULL,
    suffix         TEXT NOT NULL DEFAULT '',
    opened_at      INTEGER NOT NULL,
    closed_at      INTEGER,          -- time of the record that ended it
    close_kind     TEXT,             -- sent (a post sent, PR 6) / vendor / de / wait / none /
                                     -- unresolved (PR 8)
    revisions      INTEGER NOT NULL DEFAULT 0,
    -- PR 8 (database version 24): the lifecycle
    prev_id        TEXT,             -- the previous opportunity of the same character, market, item
    state          TEXT,             -- open (in game at the last import) / closed
    close_decision_id TEXT,          -- the record that ended it
    close_evidence TEXT,             -- explicit / inferred / unknown
    last_seen      INTEGER,          -- the last time it was looked at
    rec_kind       TEXT,             -- the last recommendation shown (open ones)
    units_open     INTEGER,          -- units in the bags when it opened
    units          INTEGER,          -- at its end (or at the last look, open ones)
    units_added    INTEGER,          -- came into the bags while open
    units_gone     INTEGER,          -- left the bags while open with no action seen
    snapshot_at    INTEGER,          -- import of the file that last showed it open
    units_returned INTEGER,          -- units of the previous attempt that showed again (review
                                     -- P0-37: failed / unconfirmed / bought back, never new)
    snapshot_conflict INTEGER,       -- 1: two open snapshots with the same last look disagreed
                                     -- (their figures are left unknown, review P0-38)
    PRIMARY KEY (region, opportunity_id)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS dj_decision (
    region            TEXT NOT NULL,
    decision_id       TEXT NOT NULL,
    install           TEXT NOT NULL,
    session           TEXT NOT NULL,
    seq               INTEGER NOT NULL,
    opportunity_id    TEXT,
    journal_version   INTEGER NOT NULL,
    character         TEXT NOT NULL,     -- Name-Realm
    at                INTEGER NOT NULL,  -- the decision (click on Post)
    imported_at       INTEGER NOT NULL,
    market            TEXT,
    item_id           INTEGER NOT NULL,
    suffix            TEXT NOT NULL DEFAULT '',
    baseline_price    INTEGER,           -- cheapest other auction minus the step (search done)
    -- the recommendation: one observation, captured when it was produced
    rec_at            INTEGER,
    rec_kind          TEXT,              -- POST / WAIT / VENDOR / DE / NONE
    rec_price         INTEGER,
    rec_duration_h    INTEGER,
    rec_qty           INTEGER,           -- only when the recommendation had units
    rec_mode          TEXT,
    rec_settings_hash TEXT,              -- the addon's pricing settings then
    reasons           TEXT,              -- comma-separated codes (06 section 5)
    -- what you did
    action            TEXT NOT NULL,     -- POST (as recommended) / OVERRIDE
    action_price      INTEGER,
    action_qty        INTEGER,
    action_duration_h INTEGER,
    action_mode       TEXT,
    settings_hash     TEXT,              -- the addon's pricing settings at the click
    -- execution: what the addon saw at the call, then the evidence (dj_execution)
    dispatch          TEXT,              -- sent / error:<text> / cancelled / expired / replaced
    exec_status       TEXT,              -- not_sent / call_failed / awaiting / confirmed /
                                         -- failed / unknown (derived, never more than seen)
    exec_auction_id   INTEGER,           -- only from a confirmation
    post_seq          INTEGER,           -- the post log's number (my_posts.seq)
    shown_chance      REAL,              -- NULL when nothing was estimated for this decision
    shown_chance_h    INTEGER,
    units_below       INTEGER,           -- from the search on screen only, else NULL
    units_same        INTEGER,
    units_own_same    INTEGER,
    daily_demand      REAL,
    data_age_s        INTEGER,
    search_age_s      INTEGER,
    data_generated_at INTEGER,           -- the price file was written (generatedAt)
    data_snapshot_at  INTEGER,           -- newest statistics of the market in it (dataAt)
    data_computed_at  INTEGER,           -- the market's statistics computed (its own run)
    data_published_at INTEGER,           -- the market's statistics published in the app
    data_loaded_at    INTEGER,           -- the addon loaded the file (its session start)
    addon_version     TEXT,
    model_versions    TEXT,              -- format / app version / exported blocks hash / market run settings hash
    arms              TEXT,              -- experiment arm (rules:old / rules:new)
    -- the post it became (my_posts, persistent identity of version 22)
    link_method       TEXT,              -- explicit (the post log names it) / recovered (one
                                         -- candidate both ways) / ambiguous / none / not_sent
    post_character    TEXT, post_posted_at INTEGER, post_ident TEXT,
    raw               TEXT NOT NULL,     -- the record exactly as the addon wrote it
    -- PR 8 (database version 24, record version 2): evidence and units
    evidence          TEXT,              -- explicit / inferred / unknown (version 1: explicit)
    method            TEXT,              -- post / merchant / spell / timeout /
                                         -- timeout_changed / left_bags / expired / evicted /
                                         -- interrupted
    opp_units_open    INTEGER,           -- the opportunity's units when it opened
    opp_units         INTEGER,           --   at this record (before the action)
    opp_units_added   INTEGER,           --   came into the bags while open
    opp_units_gone    INTEGER,           --   left with no action seen while open
    prev_opportunity_id TEXT,            -- the previous opportunity of the same item
    opp_last_seen     INTEGER,           -- its last look
    opp_units_returned INTEGER,          -- units of the previous attempt that showed again
    continuity        TEXT,              -- NULL / interrupted (journal off or an older addon:
                                         -- no holding inferred across it, review P0-39)
    exec_compatible   INTEGER,           -- 0: an execution record of a method that cannot
                                         -- belong to this action was seen (review P0-38)
    PRIMARY KEY (region, decision_id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS dj_decision_item ON dj_decision (region, item_id, suffix, at);
CREATE INDEX IF NOT EXISTS dj_decision_session ON dj_decision (region, install, session, seq);
-- Later evidence of a sent decision (review P0-17): confirmed only when the
-- game's creation event could be attributed to it alone.
CREATE TABLE IF NOT EXISTS dj_execution (
    region      TEXT NOT NULL,
    record_id   TEXT NOT NULL,       -- its own <install>:<session>:<seq>
    install     TEXT NOT NULL,
    session     TEXT NOT NULL,
    seq         INTEGER NOT NULL,
    decision_id TEXT NOT NULL,
    at          INTEGER NOT NULL,
    result      TEXT NOT NULL,       -- confirmed / failed / unknown
    auction_id  INTEGER,
    method      TEXT,                -- single / same / fifo / foreign / error / timeout / reload
    detail      TEXT,
    imported_at INTEGER NOT NULL,
    raw         TEXT NOT NULL,
    PRIMARY KEY (region, record_id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS dj_execution_decision ON dj_execution (region, decision_id);
-- Every other content seen under an id already stored (review P0-19): the
-- first stored record is never replaced; while a conflict is unresolved the
-- id is left out of the acknowledgement, so the addon keeps it.
CREATE TABLE IF NOT EXISTS dj_conflict (
    region       TEXT NOT NULL,
    record_id    TEXT NOT NULL,
    payload_hash TEXT NOT NULL,      -- sha1 of the raw text
    kind         TEXT NOT NULL,      -- decision / execution / closure (record_id = an
                                     -- opportunity a second record also ended, PR 8)
    raw          TEXT NOT NULL,
    found_at     INTEGER NOT NULL,
    resolved_at  INTEGER,
    PRIMARY KEY (region, record_id, payload_hash)
) WITHOUT ROWID;
-- Outcomes (versioned, append-only): created here, filled by PR 9.
CREATE TABLE IF NOT EXISTS dj_outcome (
    region TEXT NOT NULL, decision_id TEXT NOT NULL, horizon_h INTEGER NOT NULL,
    version INTEGER NOT NULL,
    sold_qty INTEGER, gross INTEGER, cut INTEGER, deposit_lost INTEGER,
    vendor_gold INTEGER, de_value INTEGER, held_qty INTEGER,
    evidence TEXT NOT NULL, pair_method TEXT, reason TEXT NOT NULL,
    computed_at INTEGER NOT NULL, code_version TEXT,
    -- PR 9 (version 25): the rest of the post's outcome and the policy
    expired_qty INTEGER, cancelled_qty INTEGER, pending_qty INTEGER, unresolved_qty INTEGER,
    deposit_returned INTEGER, links TEXT, policy_version TEXT, inputs_hash TEXT,
    -- review P0-43 / P0-46: VENDOR / DISENCHANT 'operationally_unvalidated' until the
    -- in-game tests pass; provisional / mature / frozen; the cutoff (decision + horizon);
    -- the execution status at that cutoff (a later buyback never changes it)
    validation TEXT, state TEXT, cutoff INTEGER, exec_status_at TEXT,
    PRIMARY KEY (region, decision_id, horizon_h, version)
) WITHOUT ROWID;
-- PR 9 (database version 25, outcomes.py, docs/audit/19): the one post <-> mail
-- reconciliation. Append-only: a later mail or a change of the pairing code
-- adds a version (reason first / late_evidence / pairing_fix); none is
-- updated or deleted. match: exact (confirmed identity: one auction id namespace,
-- none today) / unique (heuristic) / ambiguous / unknown.
CREATE TABLE IF NOT EXISTS mail_reconciliation (
    region       TEXT NOT NULL,
    character    TEXT NOT NULL,
    mail_key     TEXT NOT NULL,
    version      INTEGER NOT NULL,
    match        TEXT NOT NULL,
    basis        TEXT,               -- auction_id / expiry_time / price_window /
                                     -- window_no_price (a sale mail without a price) / window
    candidates   TEXT,               -- post keys that fit (comma-separated)
    units        INTEGER,
    reason       TEXT,               -- why ambiguous or unknown
    change       TEXT NOT NULL,      -- first / late_evidence / matured / pairing_fix
    computed_at  INTEGER NOT NULL,
    code_version TEXT NOT NULL,
    PRIMARY KEY (region, character, mail_key, version)
) WITHOUT ROWID;
-- The outcome of every post at 24 / 72 / 168 h, from the mails received by
-- then only (event time). Each post at its own cutoff: never summed across posts
-- for money (accounting.py reconciles once at a common cutoff). Append-only.
CREATE TABLE IF NOT EXISTS post_outcome (
    region        TEXT NOT NULL,
    post_key      TEXT NOT NULL,     -- character|posted_at|item|quantity|unit_price|ident
    horizon_h     INTEGER NOT NULL,
    version       INTEGER NOT NULL,
    character     TEXT, posted_at INTEGER, item_id INTEGER, suffix TEXT,
    quantity      INTEGER, unit_price INTEGER, decision_id TEXT,
    sold_qty      INTEGER, expired_qty INTEGER, cancelled_qty INTEGER,
    pending_qty   INTEGER,           -- still listed at the horizon
    unresolved_qty INTEGER,          -- listing time over, no mail that can be given to it
    gross         INTEGER, cut INTEGER,   -- cut NULL when a sale mail had none
    deposit       INTEGER, deposit_lost INTEGER, deposit_returned INTEGER,  -- NULL: unknown
    deposit_unresolved INTEGER,      -- the deposit of units pending / unresolved: unknown
    deposit_basis TEXT,              -- returned from the sale mails (mail) / proportional / none
    expiry_kind   TEXT,              -- full / residual (after a partial sale) / partial
    evidence      TEXT NOT NULL,     -- exact / unique / ambiguous / unknown / pending
    pair_method   TEXT,
    links         TEXT,              -- mail keys = units : match
    evidence_vintage INTEGER,        -- the latest mail used (event time)
    late_imported_qty INTEGER,       -- units from mails imported after the cutoff
    evidence_available_at INTEGER,   -- the latest import time of a mail used
    state         TEXT,              -- provisional / mature / frozen (review P0-43)
    as_of         INTEGER NOT NULL,  -- the evidence cutoff used (min of cutoff and computation)
    cutoff        INTEGER,           -- posted_at + horizon
    reconstruction TEXT,             -- event_time_retrospective: not what the app knew then
    reason        TEXT NOT NULL,     -- first / late_evidence / matured / pairing_fix
    computed_at   INTEGER NOT NULL,
    code_version  TEXT NOT NULL,
    policy_version TEXT,
    inputs_hash   TEXT,
    PRIMARY KEY (region, post_key, horizon_h, version)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS outcome_runs (
    region         TEXT NOT NULL,
    run_at         INTEGER NOT NULL,
    code_version   TEXT NOT NULL,
    policy_version TEXT,
    inputs_hash    TEXT,
    posts          INTEGER,
    mails          INTEGER,
    summary        TEXT,
    PRIMARY KEY (region, run_at)
) WITHOUT ROWID;
-- What the journal could not record or the app did not receive: overflow
-- (journal full, a record that could not be built), records that did not
-- read, and seq numbers missing with no known cause. Never deleted: a gap
-- later filled gets resolved_at.
CREATE TABLE IF NOT EXISTS dj_gap (
    region      TEXT NOT NULL,
    install     TEXT NOT NULL,
    session     TEXT NOT NULL,       -- '*' = folded overflow lines (session unknown)
    seq_from    INTEGER NOT NULL,
    seq_to      INTEGER NOT NULL,
    cause       TEXT NOT NULL,       -- full / serialize / capture / folded / malformed / unknown
    n           INTEGER,
    character   TEXT,
    detail      TEXT,
    found_at    INTEGER NOT NULL,
    resolved_at INTEGER,             -- unknown gaps filled by a later import
    PRIMARY KEY (region, install, session, seq_from, cause)
) WITHOUT ROWID;
-- 10G.2-A (docs/audit/28, evidence.py): rows of Price Broker's diagnostic rings
-- (eventTrace, buyTrace). Legacy rows carry no install, session or sequence id:
-- identity is a content fingerprint (provenance legacy_ring), never an exact
-- event identity. One row per distinct content; which files held it, where and
-- how often is in ev_trace_members.
CREATE TABLE IF NOT EXISTS ev_trace (
    fingerprint    TEXT PRIMARY KEY,  -- sha256 of source, ring, at, t, ev, payload
    id             INTEGER NOT NULL UNIQUE, -- short local number of the content (members)
    source         TEXT NOT NULL,     -- source key (evidence.source_of): account folder or unknown:<sha>
    ring           TEXT NOT NULL,     -- eventTrace / buyTrace
    at             INTEGER NOT NULL,  -- wall time of the row (whole seconds)
    t              REAL,              -- GetTime() of the client (restarts with it)
    ev             TEXT NOT NULL,
    payload        TEXT NOT NULL,     -- canonical JSON of the other fields
    provenance     TEXT NOT NULL,     -- legacy_ring
    identity       TEXT NOT NULL,     -- content (not exact)
    import_version TEXT NOT NULL,
    first_import   TEXT NOT NULL,     -- ev_trace_import.import_id that first stored it
    first_seen_at  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ev_trace_at ON ev_trace(source, ring, at);
-- One row per (source, ring, saved file content): one observation of a ring.
-- The same content imported again adds nothing (idempotent).
CREATE TABLE IF NOT EXISTS ev_trace_import (
    import_id      TEXT PRIMARY KEY,  -- sha256 of source, ring and the file's sha256
    source         TEXT NOT NULL,
    source_kind    TEXT NOT NULL,     -- wtf_account / unknown
    ring           TEXT NOT NULL,
    file_sha256    TEXT NOT NULL,
    file_path      TEXT,
    file_mtime_ns  TEXT,
    imported_at    INTEGER NOT NULL,
    import_version TEXT NOT NULL,
    ring_state     TEXT NOT NULL,     -- absent / malformed / empty / rows
    positions      INTEGER NOT NULL,  -- array positions seen (valid + malformed)
    valid_rows     INTEGER NOT NULL,
    new_rows       INTEGER NOT NULL,  -- contents stored for the first time
    repeated_any   INTEGER NOT NULL,  -- contents already stored by any earlier import
    overlap_head   INTEGER NOT NULL,  -- positions shared in order with the head observation
    duplicate_positions INTEGER NOT NULL, -- same content at several positions of this file
    malformed      INTEGER NOT NULL,
    holes          INTEGER NOT NULL,  -- missing positions of the Lua array
    collisions     INTEGER NOT NULL,  -- possible content collisions (same at, t, ev)
    order_anomalies INTEGER NOT NULL, -- a row with a wall time older than the row before it
    oldest_at      INTEGER,
    newest_at      INTEGER,
    ring_full      INTEGER NOT NULL,  -- positions >= the ring's cap: the game evicts the oldest
    membership_sha TEXT NOT NULL,     -- sha256 of the ordered membership
    same_membership_as TEXT,          -- import whose ev_trace_members row this one shares
    head_before    TEXT,              -- the head observation compared with
    became_head    INTEGER NOT NULL,  -- 1: now the newest accepted observation of the ring
    continuity     TEXT NOT NULL,     -- evidence.CONTINUITY
    possible_loss  INTEGER NOT NULL,  -- rows may be missing (never a count)
    anomalies      TEXT NOT NULL,     -- JSON list of structural anomalies
    detail         TEXT
);
CREATE INDEX IF NOT EXISTS ev_trace_import_ring ON ev_trace_import(source, ring);
-- Membership: which content sat at which position of one observation, as two
-- JSON arrays (Lua positions, ev_trace ids; null id = rejected row). Stored
-- once per membership_sha and shared by the observations with the same one.
CREATE TABLE IF NOT EXISTS ev_trace_members (
    import_id      TEXT PRIMARY KEY,
    positions      TEXT NOT NULL,
    ids            TEXT NOT NULL
) WITHOUT ROWID;
-- Rejected (malformed) rows of an observation: why, and a bounded text.
CREATE TABLE IF NOT EXISTS ev_trace_rejected (
    import_id      TEXT NOT NULL,
    pos            INTEGER NOT NULL,  -- the Lua array index (1-based)
    problem        TEXT NOT NULL,
    raw            TEXT NOT NULL,
    PRIMARY KEY (import_id, pos)
) WITHOUT ROWID;
-- Two contents with the same source, ring, at, t and event but different
-- values. Legacy rows have no exact identity, so this is a POSSIBLE content
-- collision (two events, or one event changed), never a confirmed conflict.
CREATE TABLE IF NOT EXISTS ev_trace_collision (
    fingerprint_a  TEXT NOT NULL,
    fingerprint_b  TEXT NOT NULL,
    source         TEXT NOT NULL,
    ring           TEXT NOT NULL,
    at             INTEGER NOT NULL,
    ev             TEXT NOT NULL,
    found_at       INTEGER NOT NULL,
    kind           TEXT NOT NULL,     -- possible_content_collision
    PRIMARY KEY (fingerprint_a, fingerprint_b)
) WITHOUT ROWID;
-- Processing state of the evidence import per saved file, independent of the
-- other imports of that file (PR 125 review P0-91): an evidence import that
-- failed is tried again on the same file.
CREATE TABLE IF NOT EXISTS ev_file_state (
    path           TEXT PRIMARY KEY,
    source         TEXT,
    mtime_ns       TEXT NOT NULL,
    file_sha256    TEXT,
    import_version TEXT NOT NULL,
    status         TEXT NOT NULL,     -- never / ok / error / gave_up (of the latest attempt)
    attempts       INTEGER NOT NULL,  -- failed attempts for this mtime and version
    error          TEXT,
    last_attempt_at INTEGER NOT NULL,
    completed_at   INTEGER,           -- the latest attempt, when it was ok
    read_error     TEXT,              -- the file could not be read at the latest check
    read_error_at  INTEGER,
    last_ok_at     INTEGER,           -- the last successful import (kept across failures)
    last_ok_sha256 TEXT,
    last_ok_version TEXT
) WITHOUT ROWID;
-- 10G.2-B (testcenter.py, docs/audit/30): the guided Test Center's evidence.
-- tev records keep their exact identity (install, session, seq): the same
-- identity with other contents is a conflict (tc_conflict), never replaced.
CREATE TABLE IF NOT EXISTS tc_event (
    install      TEXT NOT NULL,
    session      TEXT NOT NULL,
    seq          INTEGER NOT NULL,   -- one per record within the session, from 1
    run_id       TEXT NOT NULL,      -- install:session:r<n> of the run ('' if none)
    kind         TEXT NOT NULL,      -- run_start, step, ev, checkpoint, ... (testcenter.KINDS)
    at           INTEGER NOT NULL,   -- wall time in the game
    t            TEXT,               -- GetTime() (restarts with the client)
    payload      TEXT NOT NULL,      -- as recorded (percent-encoded values)
    values_json  TEXT NOT NULL,      -- the decoded values (null = a missing value)
    flags_json   TEXT NOT NULL,      -- {"truncated": [i], "unsupported": {i: type}, "dropped": n}
    raw_sha256   TEXT NOT NULL,      -- of the whole record string
    chash        TEXT NOT NULL,      -- content hash the receipt sends back (testcenter.content_hash)
    file_sha256  TEXT NOT NULL,      -- the saved file it was first read from
    imported_at  INTEGER NOT NULL,
    PRIMARY KEY (install, session, seq)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS tc_event_run ON tc_event(run_id);
-- The latest revision of each run, and every revision seen.
CREATE TABLE IF NOT EXISTS tc_run (
    run_id        TEXT PRIMARY KEY,
    install       TEXT NOT NULL,
    test_id       TEXT NOT NULL,
    test_version  INTEGER NOT NULL,
    test_sha      TEXT,               -- content hash of the exact definition the run started with
    catalog_sha   TEXT,
    state         TEXT NOT NULL,      -- running, paused, waiting_*, interrupted, done, expired, abandoned
    step          INTEGER NOT NULL,
    rev           INTEGER NOT NULL,
    started_at    INTEGER,
    updated_at    INTEGER,
    character     TEXT,
    market        TEXT,
    data_generated_at INTEGER,        -- the Data.lua loaded when the run started
    trace         TEXT,
    reloads       INTEGER,
    overflow      INTEGER,            -- detail records not captured (buffer full)
    lost          INTEGER,            -- control records not kept (buffer full)
    capture_errors INTEGER,           -- capture callbacks that failed during the run
    deviations    INTEGER,            -- procedure deviations recorded
    coverage      TEXT,               -- families the game could not (fully) capture
    answers       TEXT,               -- "1=a,2=n" (a/n/u), missing ones absent
    deadline      INTEGER,
    adhoc         INTEGER,
    why           TEXT,
    title         TEXT,
    checkpoints   TEXT,               -- JSON list "step:at:session:seq:kind"
    checkpoints_dropped INTEGER,
    file_sha256   TEXT,
    imported_at   INTEGER
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS tc_run_rev (
    run_id       TEXT NOT NULL,
    rev          INTEGER NOT NULL,
    raw          TEXT NOT NULL,
    raw_sha256   TEXT NOT NULL,
    chash        TEXT NOT NULL,
    file_sha256  TEXT NOT NULL,
    imported_at  INTEGER NOT NULL,
    PRIMARY KEY (run_id, rev)
) WITHOUT ROWID;
-- The exact test definitions runs started with (tc.defs), by content hash.
CREATE TABLE IF NOT EXISTS tc_def (
    test_sha     TEXT PRIMARY KEY,
    test_id      TEXT NOT NULL,
    test_version INTEGER NOT NULL,
    raw          TEXT NOT NULL,
    file_sha256  TEXT NOT NULL,
    imported_at  INTEGER NOT NULL
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS tc_conflict (
    part          TEXT NOT NULL,      -- tev / run / run_meta / def
    key           TEXT NOT NULL,      -- install|session|seq, run_id|rev, run_id or test_sha
    run_id        TEXT NOT NULL DEFAULT '',  -- one row per run it concerns ('' none known)
    stored_sha256 TEXT NOT NULL,
    other_sha256  TEXT NOT NULL,
    other_raw     TEXT NOT NULL,
    file_sha256   TEXT NOT NULL,
    found_at      INTEGER NOT NULL,
    PRIMARY KEY (part, key, other_sha256, run_id)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS tc_rejected (
    file_sha256  TEXT NOT NULL,
    path         TEXT NOT NULL,       -- the saved file (its provenance)
    part         TEXT NOT NULL,       -- tc / tev / runs / defs
    position     INTEGER NOT NULL,    -- array position in the file (0: the section)
    raw          TEXT NOT NULL,
    reason       TEXT NOT NULL,
    found_at     INTEGER NOT NULL,
    PRIMARY KEY (file_sha256, part, position)
) WITHOUT ROWID;
-- Processing state of the Test Center import per saved file (as ev_file_state).
CREATE TABLE IF NOT EXISTS tc_file_state (
    path            TEXT PRIMARY KEY,
    mtime_ns        TEXT NOT NULL,
    file_sha256     TEXT,
    import_version  TEXT NOT NULL,
    status          TEXT NOT NULL,    -- ok / error / gave_up
    attempts        INTEGER NOT NULL,
    error           TEXT,
    last_attempt_at INTEGER NOT NULL,
    section         TEXT,             -- the tc section: absent / ok / malformed
    read_error      TEXT,             -- the file could not be read at the latest check
    read_error_at   INTEGER,
    last_ok_at      INTEGER,
    last_ok_sha256  TEXT,
    installs        TEXT,             -- JSON list of the installs in the file
    present         TEXT              -- JSON: what the last good file held (receipt source)
) WITHOUT ROWID;
-- Test sessions prepared in the Validation Center (newest = sent to the game).
CREATE TABLE IF NOT EXISTS tc_plan (
    prepared_at     INTEGER PRIMARY KEY,
    catalog_version TEXT NOT NULL,
    catalog_sha     TEXT NOT NULL,
    test_ids        TEXT NOT NULL,    -- JSON list, in order
    planning        TEXT NOT NULL     -- JSON: test id -> prerequisite id -> ok/fail/unknown
);
-- 10G.2-C (verdicts.py, evidencepkg.py, docs/audit/31): immutable evidence
-- packages of runs, and the reviews and acceptances recorded against the
-- exact package identity (manifest sha256). Append-only: a correction is a
-- new package (supersedes) or a new decision row; nothing is updated.
CREATE TABLE IF NOT EXISTS tc_package (
    package_sha   TEXT PRIMARY KEY,   -- sha256 of the canonical manifest
    run_id        TEXT NOT NULL,
    run_rev       INTEGER NOT NULL,
    created_at    INTEGER NOT NULL,
    folder        TEXT NOT NULL,      -- relative to the evidence root
    engine        TEXT NOT NULL,      -- assertions.ENGINE_VERSION
    supersedes    TEXT,               -- the run's previous package, when any
    technical     TEXT NOT NULL,      -- pass / fail / inconclusive / not_applicable
    manifest      TEXT NOT NULL       -- the manifest as written (JSON)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS tc_package_run ON tc_package(run_id, created_at);
-- Independent review (ChatGPT in this project), recorded by the Product
-- Owner with its source; never recorded by Claude.
CREATE TABLE IF NOT EXISTS tc_review (
    package_sha   TEXT NOT NULL,
    recorded_at   INTEGER NOT NULL,
    run_id        TEXT NOT NULL,
    reviewer      TEXT NOT NULL,      -- who reviewed (e.g. ChatGPT)
    source        TEXT NOT NULL,      -- where the review is (link, document)
    finding       TEXT NOT NULL,      -- approved / changes_requested / rejected
    note          TEXT,
    PRIMARY KEY (package_sha, recorded_at)
) WITHOUT ROWID;
-- Product Owner acceptance of one package.
CREATE TABLE IF NOT EXISTS tc_acceptance (
    package_sha   TEXT NOT NULL,
    recorded_at   INTEGER NOT NULL,
    run_id        TEXT NOT NULL,
    decision      TEXT NOT NULL,      -- accepted / accepted_with_known_failure / rejected / not_applicable
    reason        TEXT,               -- required for not_applicable and known failures
    scope         TEXT,               -- what the decision covers (required for a known failure)
    limitation    TEXT,               -- the known limitation accepted (required for a known failure)
    PRIMARY KEY (package_sha, recorded_at)
) WITHOUT ROWID;
-- 10G.2-D (synchealth.py, docs/audit/33): synchronization history. One row per
-- Test Center import attempt of a saved file and per Data.lua the app writes
-- (or fails to write), so the app can say when each step of the 7 sync states
-- was observed. Bounded (synchealth.prune); never evidence, never a verdict.
CREATE TABLE IF NOT EXISTS sync_import_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    path            TEXT NOT NULL,
    checked_at      INTEGER NOT NULL,
    file_mtime      INTEGER,          -- the saved file's modification time (seconds)
    file_sha256     TEXT,
    outcome         TEXT NOT NULL,    -- ok / error / gave_up / read_error
    error           TEXT,
    records         INTEGER,          -- tev records in the file
    new             INTEGER,
    duplicates      INTEGER,
    conflicts       INTEGER,          -- tev, run, run metadata conflicts
    rejected        INTEGER,
    runs            INTEGER,
    installs        TEXT              -- JSON list
);
CREATE TABLE IF NOT EXISTS sync_publish_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    generated_at    INTEGER NOT NULL, -- Data.lua generatedAt (the data generation)
    written_at      INTEGER NOT NULL,
    outcome         TEXT NOT NULL,    -- written / failed
    error           TEXT,
    app_version     TEXT,
    receipt         TEXT,             -- JSON: install -> what the receipt listed (synchealth)
    receipt_sha256  TEXT              -- of the receipt's Data.lua lines
);
-- Report 45 C1 (listsync.py): revisions of what Data.lua is written from.
-- lists_rev counts every change of the lists sent to Price Broker Forever
-- (triggers on my_sell_queue, my_shopping, buy_exclusions, craft_queue,
-- craft_buyers, tc_plan: listsync.ensure_schema); settings_rev is the newest
-- revision of the window's settings; stats_rev counts the publications of the
-- statistics (a counter, never the clock); written_* is what the last
-- Data.lua written holds. An export whose inputs are older is never written.
CREATE TABLE IF NOT EXISTS list_sync (
    key   TEXT PRIMARY KEY,
    value INTEGER NOT NULL
) WITHOUT ROWID;
-- In-game test results recorded before the Test Center (testhistory.py):
-- project reference data (not tests run on this installation) with their
-- original source and limits, never upgraded, never an acceptance.
CREATE TABLE IF NOT EXISTS test_result_hist (
    test_id        TEXT NOT NULL,
    session        TEXT NOT NULL,     -- the session as the source names it
    recorded_on    TEXT NOT NULL,     -- YYYY-MM-DD
    addon_version  TEXT NOT NULL,
    result         TEXT NOT NULL,     -- as recorded: pass, fail, n/a, not_executed, ...
    evidence       TEXT NOT NULL,
    source         TEXT NOT NULL,     -- the document it was recorded in
    provenance     TEXT NOT NULL,     -- hand_recorded / sv_copy_checked_by_claude
    limits         TEXT NOT NULL,
    scope          TEXT NOT NULL,     -- project_reference (seeded, not run here)
    coverage       TEXT NOT NULL,     -- full / partial / none
    followup       TEXT,              -- what still needs operational verification
    PRIMARY KEY (test_id, session)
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
-- F2: the gold of each character (Price Broker Forever 1.10.0+), for the
-- flip capital taken from your Portfolio.
CREATE TABLE IF NOT EXISTS my_gold (
    region      TEXT NOT NULL,
    character   TEXT NOT NULL,
    money       INTEGER NOT NULL,  -- copper
    updated_at  INTEGER NOT NULL,
    PRIMARY KEY (region, character)
) WITHOUT ROWID;

-- Every change of each character's gold with its source (Price Broker
-- Forever 1.11.0+, Ledger.lua), for the Gold page (goldledger.py). Amount is
-- signed copper, balance the gold after it.
CREATE TABLE IF NOT EXISTS gold_ledger (
    region      TEXT NOT NULL,
    character   TEXT NOT NULL,     -- Name-Realm
    at          INTEGER NOT NULL,  -- unix time
    seq         INTEGER NOT NULL,  -- order of the character's rows in the game
    source      TEXT NOT NULL,     -- loot_mob, quest, vendor_sell, ah_cut... (goldledger.SOURCES)
    amount      INTEGER NOT NULL,
    balance     INTEGER NOT NULL,
    item_id     INTEGER,
    count       INTEGER,
    zone        TEXT,
    detail      TEXT,
    PRIMARY KEY (region, character, at, seq)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS ix_gold_ledger_at ON gold_ledger (region, at);
-- The characters of the gold ledger: realm, faction, class, level, gold now.
CREATE TABLE IF NOT EXISTS gold_characters (
    region      TEXT NOT NULL,
    character   TEXT NOT NULL,
    name        TEXT,
    realm       TEXT,
    faction     TEXT,
    class       TEXT,
    level       INTEGER,
    money       INTEGER,
    updated_at  INTEGER,
    PRIMARY KEY (region, character)
) WITHOUT ROWID;

-- F1: what each search of the Broker Buy tab found (Price Broker Forever
-- 1.10.0+): bought, not listed any more, only above the limit... for the
-- share of flips still there when you came to buy them (fill rate).
CREATE TABLE IF NOT EXISTS my_buy_tries (
    region      TEXT NOT NULL,
    character   TEXT NOT NULL,
    tried_at    INTEGER NOT NULL,
    item_id     INTEGER NOT NULL,
    suffix      TEXT NOT NULL DEFAULT '',
    market      TEXT,
    result      TEXT NOT NULL,     -- bought / gone / above / none
    kind        TEXT,              -- flip / list / craft
    data_at     INTEGER,           -- time of the app data the entry came from
    max_price   INTEGER,
    PRIMARY KEY (region, character, tried_at, item_id, suffix)
) WITHOUT ROWID;

-- T3: what the app told Price Broker Forever at each export, for the items
-- you hold, list or follow: to compare later the advice with what happened.
CREATE TABLE IF NOT EXISTS rec_journal (
    region      TEXT NOT NULL,
    market      TEXT NOT NULL,
    at          INTEGER NOT NULL,  -- time of the data (newest download used)
    item_id     INTEGER NOT NULL,
    suffix      TEXT NOT NULL DEFAULT '',
    rec_price   INTEGER,           -- the recommended price
    rec_prob_8h REAL,              -- its chance to sell within 8 h
    price_8h    INTEGER,           -- the 8 h price at the chance aimed at
    sell_floor  INTEGER,           -- lowest price worth posting at
    min_now     INTEGER,           -- cheapest listing then
    p50         INTEGER,
    sell_when   TEXT,
    flip_ok     INTEGER,
    PRIMARY KEY (region, market, at, item_id, suffix)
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
    paper_result INTEGER,         -- paper trades: simulated net copper
    buy_for     TEXT,             -- PR 5: the Broker Buy list section it was bought from:
                                  -- flip / craft / list; NULL = not known (older imports)
    -- report 45 B2a (autospend.py): the purchase's id "<install>:<seq>" given by
    -- Price Broker at Confirm (NULL before B2a; unique per region when set),
    -- the buy intent it counted for, 1 = an automatic flip, the time of Confirm,
    -- the total paid as the addon recorded it (quantity x unit_price may round)
    buy_uid     TEXT,
    intent_id   TEXT,
    auto        INTEGER,
    sent_at     INTEGER,
    total       INTEGER
);
-- Unique keys (autospend.ensure_schema, report 45 B2a): a purchase with an id
-- by (region, buy_uid); one without (imported before B2a, typed by hand,
-- paper) by (region, character, bought_at, item_id, quantity, unit_price,
-- source): ix_my_buys_key, on every row (an older app opens the database and
-- dedupes against it; report 45 B2a R-07).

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
    intent_id   TEXT,                 -- report 45 B2a: kept while edited, new when added
                                      -- again; NULL = added before B2a (one intent per item)
    PRIMARY KEY (region, market, item_id, suffix)
) WITHOUT ROWID;

-- Report 45 B2a (autospend.py): the state of the automatic spending limit
-- (installation allowed, gold incident and its acknowledgement, conflicts)
-- and the audit of every change of it (never deleted).
CREATE TABLE IF NOT EXISTS auto_spend_state (
    region  TEXT NOT NULL,
    key     TEXT NOT NULL,
    value   TEXT NOT NULL,
    PRIMARY KEY (region, key)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS buy_audit (
    id      INTEGER PRIMARY KEY,
    region  TEXT NOT NULL,
    at      INTEGER NOT NULL,
    action  TEXT NOT NULL,
    before  TEXT,
    after   TEXT,
    detail  TEXT
);

-- Buy list exclusions (buylist.py, report 45 decision 10): removing an entry of
-- the buy list means "I no longer want this trade". The automatic flip of the
-- same market + item + suffix + intent is not sent again until you add the
-- item yourself again or the exclusion runs out (Settings, Flipping).
CREATE TABLE IF NOT EXISTS buy_exclusions (
    region      TEXT NOT NULL,
    market      TEXT NOT NULL,
    item_id     INTEGER NOT NULL,
    suffix      TEXT NOT NULL DEFAULT '',
    intent      TEXT NOT NULL DEFAULT 'resale',  -- resale (manual and flips) or craft
    excluded_at INTEGER NOT NULL,
    reason      TEXT,
    PRIMARY KEY (region, market, item_id, suffix, intent)
) WITHOUT ROWID;

-- Sell queue sent to the sell tab of Price Broker Forever (sellqueue.py): what
-- to post next in the game, in order. Leaves the queue once posted.
CREATE TABLE IF NOT EXISTS my_sell_queue (
    region      TEXT NOT NULL,
    market      TEXT NOT NULL,
    item_id     INTEGER NOT NULL,
    suffix      TEXT NOT NULL DEFAULT '',
    units       INTEGER,              -- NULL = all you hold
    price       INTEGER,              -- stored by versions before report 45; not sent (A1)
    position    INTEGER NOT NULL,
    added_at    INTEGER NOT NULL,
    armed_at    INTEGER,              -- re-added after being posted; NULL = added_at
    PRIMARY KEY (region, market, item_id, suffix)
) WITHOUT ROWID;

-- Crafting (crafting.py). Recipes seen in the game by Price Broker Forever
-- (source 'game'): what each makes and its required reagents.
CREATE TABLE IF NOT EXISTS recipes (
    recipe_id     INTEGER PRIMARY KEY,
    profession    TEXT NOT NULL,
    profession_id INTEGER,
    name          TEXT,
    category      TEXT,
    item_id       INTEGER,          -- NULL: makes no item (enchantments)
    out_min       INTEGER NOT NULL DEFAULT 1,
    out_max       INTEGER NOT NULL DEFAULT 1,
    source        TEXT NOT NULL,
    seen_at       INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_recipes_item ON recipes (item_id);
CREATE TABLE IF NOT EXISTS recipe_reagents (
    recipe_id INTEGER NOT NULL,
    item_id   INTEGER NOT NULL,
    quantity  INTEGER NOT NULL,
    PRIMARY KEY (recipe_id, item_id)
) WITHOUT ROWID;
-- Which of your characters learned each recipe ("Name-Realm").
CREATE TABLE IF NOT EXISTS recipe_known (
    character  TEXT NOT NULL,
    profession TEXT NOT NULL,
    recipe_id  INTEGER NOT NULL,
    skill      INTEGER,
    max_skill  INTEGER,
    scanned_at INTEGER NOT NULL,
    PRIMARY KEY (character, recipe_id)
) WITHOUT ROWID;
-- What a vendor asks for one unit: source 'game' (seen by the addon at a
-- vendor) or 'tsm' (TradeSkillMaster's table, tsm_data.py). 'game' wins.
CREATE TABLE IF NOT EXISTS vendor_prices (
    item_id INTEGER NOT NULL,
    source  TEXT NOT NULL,
    price   REAL NOT NULL,
    seen_at INTEGER NOT NULL,
    PRIMARY KEY (item_id, source)
) WITHOUT ROWID;
-- Item details read in the game (GetItemInfo) for recipe items and reagents.
CREATE TABLE IF NOT EXISTS game_items (
    item_id       INTEGER PRIMARY KEY,
    name          TEXT,
    quality       INTEGER,          -- 0 poor ... 4 epic
    item_level    INTEGER,
    item_class    INTEGER,
    item_subclass INTEGER,
    sell_price    INTEGER,          -- what a vendor pays, copper
    bind_type     INTEGER,          -- 1 = bind on pickup (cannot be sold at the AH)
    equip_loc     TEXT,
    seen_at       INTEGER NOT NULL
);
-- Disenchanting: an item of this class, quality and item level range gives
-- `amount` units of the material on average (tsm_data.py).
CREATE TABLE IF NOT EXISTS disenchant_rules (
    mat_item_id INTEGER NOT NULL,
    item_class  INTEGER NOT NULL,
    quality     INTEGER NOT NULL,
    min_level   INTEGER NOT NULL,
    max_level   INTEGER NOT NULL,
    amount      REAL NOT NULL,
    source      TEXT NOT NULL,
    PRIMARY KEY (mat_item_id, item_class, quality, min_level)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS tsm_not_disenchantable (item_id INTEGER PRIMARY KEY);
-- The craft list: how many times to craft each recipe, per market. Its
-- reagents go to the Buy tab of Price Broker Forever (broker_export.py).
CREATE TABLE IF NOT EXISTS craft_queue (
    region    TEXT NOT NULL,
    market    TEXT NOT NULL,
    recipe_id INTEGER NOT NULL,
    crafts    INTEGER NOT NULL,
    added_at  INTEGER NOT NULL,
    PRIMARY KEY (region, market, recipe_id)
) WITHOUT ROWID;
-- Recipes Price Broker Forever saw at profession trainers (by name: the
-- trainer does not give the recipe ID), with their cost and required skill.
CREATE TABLE IF NOT EXISTS recipe_trainer (
    profession TEXT NOT NULL,     -- '?' when the trainer did not say
    name       TEXT NOT NULL,
    cost       INTEGER,
    skill      INTEGER,
    npc        TEXT,
    seen_at    INTEGER NOT NULL,
    PRIMARY KEY (profession, name)
) WITHOUT ROWID;
-- The characters whose Broker Buy tab gets the craft materials (none = all).
CREATE TABLE IF NOT EXISTS craft_buyers (
    region    TEXT NOT NULL,
    character TEXT NOT NULL,      -- Name-Realm, as Price Broker Forever writes it
    PRIMARY KEY (region, character)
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
