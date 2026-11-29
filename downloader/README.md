# Auction Forever downloader

A small app that sits in the Windows system tray (next to the clock) and
downloads the WoW: Forever auction houses every 15 minutes. You choose which
kinds of servers (PvE, PvP, RP, RP-PvP) and which factions (Alliance, Horde,
neutral/Blackwater) to download.

## Where the data comes from

The official Blizzard Battle.net API. WoW: Forever has no realms; instead it
has **rulesets** (PvP = 1, Normal/PvE = 2, Roleplay = 3, Roleplay PvP = 15) and
**auction houses** (Alliance, Horde, Blackwater). The app uses these endpoints
in the `dynamic-forever-<region>` namespace:

- `/data/wow/ruleset/index`
- `/data/wow/ruleset/{id}/auctions/` (house list, trailing slash required)
- `/data/wow/ruleset/{id}/auctions/{houseId}` and `.../{houseId}/commodities`

Blizzard has not documented these endpoints yet, so they could change. Blizzard
refreshes the data about once an hour; the app asks every 15 minutes and skips
houses that did not change (using `If-Modified-Since`).

## 1. Get Battle.net API credentials (once)

1. Go to <https://develop.battle.net/access/clients> and log in.
2. Click **Create Client**. Any name works. Leave "Redirect URLs" empty.
3. Copy the **Client ID** and **Client Secret**.

## 2. Get the app

**Easiest:** open the repository on GitHub, go to **Actions** → **Build
downloader** → the latest green run → download **AuctionForever-windows**.
Unzip it and put `AuctionForever.exe` in its own folder, e.g.
`C:\AuctionForever\`.

**Or build it yourself** (needs Python 3.10+ from <https://www.python.org>,
tick "Add python.exe to PATH" when installing):

```bat
cd downloader
build_exe.bat
```

The result is `downloader\dist\AuctionForever.exe`.

**Or run it without building:**

```bat
cd downloader
python -m pip install -r requirements.txt
python run.py
```

## 3. First start

1. Double-click `AuctionForever.exe`. It opens the Auction Forever window,
   creates `config.json` next to itself and opens it in Notepad.
2. Paste your `client_id` and `client_secret`, pick your `region`
   (`eu`, `us`, `kr` or `tw`) and save.
3. Click **Reload settings** in the window. The first download starts.

Closing the window does not stop the app: it keeps running as a gold coin
icon in the tray (next to the clock). Double-click the coin to open the
window again. To stop the app, right-click the coin → **Quit**. Tip: to start
it with Windows, press `Win + R`, type `shell:startup` and put a shortcut to
the .exe there.

## The window

![Dashboard](docs/dashboard.png)

- **Top left:** Battle.net API requests made in the last download, the last
  hour and the last 24 hours (see "API limits" below).
- **Top:** when the data was last refreshed, how many auctions and their total
  value, the result of the last download, and buttons (Download now, Refresh
  view, Open data folder, Edit settings, Reload settings, Clear database).
- **Items...** opens a second window with one row per item: item ID, name,
  number of auctions, total quantity, total money and lowest unit price,
  either for the selected scan or added up over the latest scan of every
  house. Filter by item ID or name; click a header to sort.

  ![Items window](docs/items-window.png)
- **Selling statistics** (columns after "Lowest unit price" in the Items
  window), as defined in section 11 of
  [docs/price-analysis.md](../docs/price-analysis.md). After every download
  that saved new data (never after a download skipped because nothing had
  changed), Auction Forever analyses the last 14 days of every **market**:
  an item and its suffix ("of the Bear" gear is its own market), per faction
  (all its houses together, the official key), per house and for the whole
  region. Cancellations are left out (see **Result** below). The Items window
  shows the statistics of what it lists (the selected faction or house scan,
  one faction, or all houses); tick **Split by modifier** to see each suffix:

  | Column | Field in `item_kpis` | Meaning |
  | --- | --- | --- |
  | Max price | `max_price` | the most to ask and still sell within 8 h: lowest of the P90 sale price, the queue of cheaper listings and the price curve |
  | Min price | `floor_price` | P25 of genuine sales: below it you sell cheaper than 3 of 4 buyers paid |
  | Sells in 8 h / 24 h | `sell_prob_8h` / `sell_prob_24h` | chance a listed unit sells in that time |
  | Confidence | `grade` | A reliable, B approximate, C little data (sample size, history, unknown results) |
  | Sales / hour | `velocity_per_hour` | genuine units sold per hour |
  | Days of stock | `days_of_supply` | units listed now / sales per day |
  | Units below max | `units_below_max` | units listed now below the max price (they sell before yours) |
  | Lowest now, Now vs usual | `min_price_now`, `price_vs_normal` | lowest price now, and against its usual lowest price (-20 % = cheaper than usual) |
  | Sale P25-P90 | `p25`..`p90` | prices really paid |
  | Cancelled | `cancel_share` | share of the units stored as sold that were really cancellations |
  | Trend 3d/14d | `trend_3d_vs_14d` | 3-day P50 against the 14-day P50 (▲ ▼ beyond 15 %) |
  | Best hours | `best_hours_utc` | the 3 hours of the day with most sales, in your local time (needs 7 days) |
  | Time to sell | `median_hours_to_sell` | median time from listing to sale |
  | Sample | `ended_auctions` | ended auctions analysed |

  The table also keeps the supporting values of the document (`str_low`,
  `str_high`, `curve_max`, `queue_max`, ...). Speed: the cancellation checks
  are done once per auction when it disappears, and ended auctions and scans
  are added once, incrementally, to small per day summaries (`kpi_daily`,
  `kpi_hours`, `kpi_to_sell`, `kpi_listed`; prices in 1 % steps keeping the
  exact average price of each step). The statistics are computed from those,
  so the time does not grow with the number of auctions. The first start of
  this version checks the auctions stored before it and builds the
  summaries once, in the background (a few minutes with millions of
  auctions).

  ![Selling statistics](docs/items-statistics.png)
- **By faction:** a line at the top adds up all houses of the same faction
  (all Alliance houses together, all Horde, all neutral) using the latest
  scan of each: houses, auctions, items and total value. The scans table has
  a **Faction** filter, and the Items window can show **One faction**: every
  item added up over all houses of that faction (lowest price = the lowest of
  any of its houses). These totals are computed after every download
  (`latest_faction_totals`, and `latest_item_totals` / `latest_variant_totals`
  per faction). For history by faction use the `v_faction_*` views below. The
  exported `<region>_prices.json` and `AuctionForeverData.lua` also contain a
  `factions` section with the same combined prices for the addon.
- **Download status...** opens a live view of the running download (or the
  last one when none is running), refreshed twice a second: elapsed time,
  phase, houses done, parallel downloads, megabytes downloaded and speed,
  auctions read and API requests used. One row per house shows its stage
  (waiting, downloading auctions, downloading commodities, saving, saved, no
  new data, empty, failed), when it started, elapsed time, download time,
  megabytes and auctions, and the error if it failed. Houses being downloaded
  are yellow, finished ones green, failed ones red.

  ![Download status window](docs/download-status.png)
- **All downloads...** opens a window with every stored download (by faction
  or by house, with the same columns as the main list). Double-click one to
  open its auctions in a new window, with the same filters and details as
  the main window. It also has the **Show** switch (see below), set to All.

  ![All downloads](docs/all-downloads.png)
- **Unify by faction...** combines all downloads already stored by faction:
  for every hour, the latest scan of each house is taken and all houses of
  the same faction are added up (all Alliance houses together, all Horde,
  all neutral) into `faction_item_hourly` (per item: houses, lowest price,
  average median, quantity, auctions, money) and `faction_hourly` (per
  faction: houses, auctions, items, money). It asks for confirmation first.
  It also removes duplicate scans (newer copies identical to the previous
  scan of the same house; the older one is kept), which older versions could
  store. It also checks every stored auction again for cancellations (the
  **reposted** and **cancelled** results, with their reasoning) and
  recalculates the selling statistics. New downloads get all of this
  automatically, so the button is only needed for history saved by older
  versions.
- **Clear database...** deletes all price, auction and sales history after
  asking twice. Item names and API request counts are kept (looking names up
  again would cost thousands of requests, and the counts protect the hourly
  limit). If a download is running, it waits for it to finish.
- **Show: Latest download / Last X downloads / All:** the switch above the
  downloads list. By default only the latest download is shown, and only the
  downloads shown are read from `history.db` and kept in memory (the rest
  stay on disk and are only read to update data or recalculate statistics).
  Pick **Last** and type X (Enter) to see the X latest downloads, or **All**.

  ![Show switch](docs/show-switch.png)
- **Downloads, by faction (the default view):** one row per faction per hour:
  all houses of the faction combined (Alliance, Horde, neutral), each at its
  latest scan of that hour. Shows the number of houses, auctions, items,
  total value, new and disappeared auctions (each house compared with its
  previous hour, added up) and the longest download time. Selecting a row
  lists the auctions of all its houses together (with a House ID column);
  New / Disappeared and the green highlight work the same way. Switch to
  **By house** to see one row per house scan as before.
- **Scans, by house:** one row per auction house per data refresh: time, house,
  faction, number of auctions, number of different items, total value (gold,
  silver, copper), new auctions and disappeared auctions compared with the
  previous scan, and how long downloading that house took.
- **Auctions of the selected scan:** choose **All listed**, **New** or
  **Disappeared**. Type one or more auction IDs or item IDs (separated by
  commas), or part of an item name (e.g. `silk` or `cloth linen`), and press
  **Filter** or Enter. **Result** shows only the auctions with that result
  (sold, reposted, cancelled, expired, unknown, or listed = still on the
  auction house). New auctions are highlighted in green. A line above
  the list says which earlier scan New and Disappeared are compared with.
  **Result** shows how a disappeared auction most likely ended:

  | Result | Meaning |
  | --- | --- |
  | sold | it vanished while it still had more time left than the time between the scans: bought |
  | reposted | it vanished as "sold", but in the same scan a new auction of the same item (and suffix) appeared with exactly the quantity left, at the same or a lower price: cancelled and posted again |
  | cancelled | it vanished as "sold" while a listing of the same item at least 5 % cheaper was there before and after: buyers take the cheapest first, so it was most likely cancelled |
  | expired | its time had run out |
  | unknown | it could have been bought or have run out |

  Reposted and cancelled auctions are shown in orange and are not counted as
  sales in the selling statistics. The reasoning behind every result is
  saved with the auction (`outcome_reason`, and `cancel_signal` =
  `relist` / `undercut` / empty); the stored `outcome` stays `sold`, and
  `sales_hourly` is not cleaned for cancellations.

  ![Auctions of one download](docs/download-auctions.png)
- **Double-click an auction** to open a window with everything known about
  it: the API fields as last seen (item, quantity, unit price, time left),
  the item name and quality, the house, what Auction Forever tracked (first
  and last seen, scans it was listed in, time listed, starting quantity,
  partial sales, whether it disappeared and the estimated result), the item's
  market in that scan (auctions, units, lowest and median price, and this
  price compared with them), the item's estimated sales in the hour the
  auction disappeared, and the raw auction exactly as Blizzard sent it (bid,
  buyout, bonus lists, modifiers...), read from the raw scan file while it is
  kept on disk (`keep_snapshots_days`), the item's selling statistics in
  that house, and at the end **Why this result**: step by step, how the
  result was decided (time left when last seen, time until the next scan,
  partial purchases, and whether the price statistics count it as a genuine
  sale or a cancellation). The reasoning is saved with the auction
  (`outcome_reason`) when its result is set. **Copy all** copies it as text.
  **Book** opens the order book of the item: every auction of the same item
  (any modifier) in that house, in the scan the auction was last listed in
  (up to the scan you opened it from), cheapest first. **Cheaper units** is
  how many units are listed at a lower price (they sell before this one),
  **Units up to here** adds this row. From the item's sales per hour in that
  house (selling statistics), the window says how many units are expected
  to be bought in the next 1, 2, 8 and 24 hours, and **Sells within** /
  the green shading (darker = sooner) mark which rows those sales reach,
  buyers taking the cheapest first ("part in 2 h": only part of the row).
  The auction you opened is in orange.

  **Name on Wowhead:** Wowhead has no API or item list to download (and
  its `robots.txt` does not allow bulk downloads), so when you open an
  auction the app asks Wowhead's WoW Forever section for the name of that
  one item (`https://www.wowhead.com/forever/item=<id>`), only if it does not
  have it yet, and keeps it in `wowhead_names`. **Open on Wowhead** opens the
  item page in your browser.

  **Get all Wowhead names: Start / Stop** (at the top of the window) asks
  Wowhead for the names of all items in the background, one item every 15
  seconds by default (about 240 per hour; `wowhead_seconds` in `config.json`,
  at least 2): first the items without a Blizzard name,
  then the rest, skipping the ones already looked up. Items Wowhead does not
  know are saved with an empty name and not asked again. The line under the
  buttons shows the progress and the time left. If Wowhead answers with an
  error or asks to slow down (429), it pauses (1 minute, doubling up to 30
  minutes, or as long as Wowhead asks); if Wowhead refuses the requests
  (403), it stops. It continues where it left off after Stop or a restart
  (press Start again). Wowhead offers no official way to download its data,
  so use it at a gentle pace and at your own discretion.

  ![Book of an item](docs/book.png)

  ![Why this result](docs/auction-reasoning.png)

  ![Auction details window](docs/auction-details.png)
- Click any column header to sort by it; click again to reverse. Lists show
  at most 2,000 rows; the counter says how many matched.

**New** and **Disappeared** come from comparing each scan of a house with the
previous scan of the same house. Because Blizzard publishes new data about
once an hour and repeated downloads are not stored, that is the scan of the
previous hour (unless the PC was off in between): new = auction IDs that were not in
the previous download; disappeared = auction IDs of the previous download that
are missing now. The very first download of a house has nothing to compare
with, so all its auctions show as new. Blizzard publishes new data about once
an hour, so most 15-minute downloads bring exactly the same auctions; those
are recognised and not stored again (the status line then says "without new
data yet"), so a scan row always means real new data.

**Item suffixes** ("of the Bear", "of the Monkey"...): in WoW: Forever an
item's random suffix comes as a bonus ID in the auction (`item.bonus_lists`).
The Battle.net API has no endpoint for bonus names, so the app has a built-in
list of the known suffix bonus IDs (`auction_forever/suffixes.py`). Every
auction stores its suffix, its bonus IDs and its other item fields
(`modifiers`...) in `history.db`, so unknown bonus IDs are kept as numbers.
The auction lists and the Items window have these name columns: **Item +
modifier** ("Bandit Cloak of the Monkey"), **Item** ("Bandit Cloak"),
**Wowhead name** (once looked up, see the auction details) and **Modifier**
("of the Monkey"); each one sorts on its own. **Item names: Blizzard /
Wowhead** at the top of the window chooses which names the Item columns,
the name filter and the Book use (Wowhead's where known, else Blizzard's).

![Item and modifier columns](docs/item-modifier.png)

Item names include the suffix,
the name filter also matches the suffix (`cloak monkey`), the auction details
window shows the suffix, bonus IDs and modifiers plus the market of that
exact variant, and the Items window has **Split by modifier** to get one row
per item and suffix. Variant totals are stored in `variant_snapshots` and
`latest_variant_totals`. Auctions saved before this version get their suffix
at the next download while they are still listed.

Item names come from the Battle.net item API (`static-forever-<region>`
namespace, in the language set by `locale`, e.g. `es_ES`). They are looked up
once and cached in `history.db` (table `items`), up to 3,000 new items per
download, so on the first runs some rows say "name not loaded yet".

Times in the window are in your PC's time zone. Quantity is the quantity the
last time the auction was seen.

## Settings (`config.json`)

Every time the app starts (and on **Reload settings**), it checks
`config.json` and writes it back complete: settings that are missing (for
example ones added by a newer version) are added with their default value,
and every setting is followed by a `// comment` that explains it. Your values
are never changed. If a setting appears twice (e.g. an empty `client_id` at
the top and a filled one at the bottom), the one that is not empty is kept.
Before rewriting, the previous file is saved as `config.json.bak`. Settings
this version does not know are kept as written. Your own comments are not
kept (they stay in the `.bak` copy). If the file cannot be read (a typo), it
is left untouched and the window says where the problem is.

Because of the comments the file is "JSON with comments". VS Code may
underline them; choose "JSON with Comments" in the language picker at the
bottom right to stop that.

| Setting | Meaning | Default |
| --- | --- | --- |
| `client_id`, `client_secret` | Battle.net API credentials | empty |
| `region` | `eu`, `us`, `kr` or `tw` | `eu` |
| `interval_minutes` | Minutes between downloads | `15` |
| `parallel_downloads` | How many houses to download at the same time: `1` = one after the other, `0` or `"all"` = all at once. Lower it if downloads fail or the PC runs short of memory (each house in flight can take a few hundred MB). The API rate limit is respected whatever the value | `3` |
| `rulesets` | `pve`, `pvp`, `rp`, `rp_pvp`, `other` (any new kind of ruleset Blizzard adds later): `true` to download | PvE, PvP and other |
| `factions` | `alliance`, `horde`, `neutral`: `true` to download | all |
| `data_dir` | Where data is saved | `data` (next to the .exe) |
| `keep_snapshots_days` | Delete raw snapshots older than this (0 = never) | `3` |
| `history_enabled` | Keep price and sales history in `data/history.db` | `true` |
| `keep_auction_days` | Delete single ended auctions from the history after this many days (summaries are kept forever, 0 = never) | `30` |
| `addon_export_path` | Optional extra path for the Lua file (for the future addon) | empty |
| `wowhead_seconds` | Seconds between two requests to Wowhead in **Get all Wowhead names** (at least 2; a change applies after **Reload settings**, even while it runs) | `15` |

Note: the community reports that all rulesets of a region share the same
auction houses. The app downloads each house only once even if several
selected rulesets list it.

## What gets saved

```
data/
  snapshots/eu/2026-11-29/1145_house_110.json.gz   full raw data, one file per house per run
  latest/eu_prices.json                            per item: lowest price, total quantity, auction count
  latest/AuctionForeverData.lua                    the same summary as a Lua table for the addon
  history.db                                       price and sales history (SQLite database)
```

Prices are in copper (1 gold = 10000 copper). The Lua file looks like:

```lua
AUCTION_FOREVER_DATA = {
  updated = 1796038200,
  region = "eu",
  houses = {
    [110] = {
      name = "Alliance Auction House",
      faction = "alliance",
      items = {
        [2589] = {150, 26, 3},  -- lowest unit price, total quantity, auctions
      },
    },
  },
  factions = { ... },  -- the same, all houses of a faction together
  -- Selling statistics (see above), per faction, for the region, and per
  -- suffix for gear with random suffixes:
  stats = {
    factions = {
      ["alliance"] = {
        [3858] = {max = 1363, floor = 1170, p8 = 0.79, p24 = 0.99, grade = "C",
                  vel = 3393.4, dos = 0.3, below = 16186, min = 1000, vsn = -0.07},
      },
    },
    region = { ... },
    variants = { ["alliance"] = { [15000] = { ["of the Bear"] = {...} } } },
  },
}
```

max = recommended max price, floor = min price (copper), p8 / p24 = chance
to sell in 8 / 24 h, grade = A/B/C, vel = genuine units sold per hour, dos =
days of stock, below = units listed below max, min = lowest price now, vsn
= lowest price now against its usual level (-0.07 = 7 % below). The JSON
file has the same `stats` section. Only markets with at least one genuine
sale are exported; empty values are left out.

WoW addons cannot read files from your disk while the game runs; they can
only load `.lua` files inside their own addon folder when you log in or
`/reload`. That is why the app writes this Lua file. Later the addon can ship
an empty `Data.lua`, and `addon_export_path` will point at it.

## Reliable downloads

A download is saved **all or nothing**. All selected houses are downloaded
and written in one database transaction; the raw files are written under a
temporary name and only renamed at the end. If any house fails (network or
API error) or looks wrong, nothing from that download is saved and the next
scheduled download tries again. The status line then says "Download
incomplete, nothing was saved" and why. A house counts as looking wrong when:

- it returns 0 auctions although it had auctions in its last scan, or
- more than 1% of its auctions are malformed (no id or item).

**New auction houses are picked up automatically.** Nothing is hard-coded:
at every download the app asks the API for the list of rulesets and the
houses of each, so a house Blizzard adds is downloaded at the next download
if your `rulesets`/`factions` settings include it. The app remembers the list
from the previous download and, when it changes, says so in the status line,
in the log and on the "Auction houses" line at the top of the window (shown
in orange for a week): which houses are new (and whether your settings leave
them out) and which are no longer listed. A newly listed house whose auction
data Blizzard has not published yet (HTTP 404) is skipped with a note instead
of blocking the other houses; once it has had data, a failure aborts the
download as usual.

Houses that simply have no auctions (Blizzard lists a few empty houses) are
skipped and never stored as scans. Data older than the newest scan of a house
is ignored. The scans table shows the **House ID**, because several houses
share the same name (e.g. more than one "Alliance Auction House").

Item names: every download first saves the auctions, then looks up the names
that are still missing (up to 10,000 per download, within the API budget).
Failed lookups are not saved, so they are retried at the next download until
every name is loaded; items Blizzard does not know are retried weekly. The
"Item names" line at the top of the window shows how many are loaded and how
many are still missing.

## API limits

Blizzard allows each client 100 requests per second and 36,000 per hour. The
app stays well below that:

- at most 50 requests per second and 30,000 per hour (it waits if needed);
- item name lookups are optional and pause once 20,000 requests were made in
  the last hour, so auction downloads always have room;
- requests made before a restart still count (they are saved in
  `history.db`, table `api_requests`).

A normal download takes about 2 requests per auction house plus a few for the
house lists (around 25 for 9 houses). The first downloads also look up item
names, up to 3,000 per download, until all names are cached. Logging in
(`oauth.battle.net/token`, about once a day) is not counted.

## Price and sales history (`history.db`)

Every time Blizzard publishes new data for a house (about once an hour), the
app adds it to `data/history.db`, a SQLite database (a single file, no server
to install). To look inside, install
[DB Browser for SQLite](https://sqlitebrowser.org), open the file and use the
"Browse Data" or "Execute SQL" tabs. Times are in UTC; prices are copper per
unit.

**Tables**

| Table | One row per | Contains |
| --- | --- | --- |
| `snapshots` | house per data refresh | time of the data, number of auctions |
| `item_snapshots` | item per snapshot | lowest price, median price, quantity listed, number of auctions |
| `auctions` | single auction | item, unit price, quantity, first/last seen, how it ended |
| `sales_hourly` | item per house per hour | estimated units sold, their value, and units that expired |
| `wowhead_names` | item | its name on Wowhead (WoW Forever), looked up when you open one of its auctions |

**How sales are estimated.** The API does not report sales, so the app
compares each snapshot with the previous one:

- A commodity auction whose quantity went down: the difference was bought.
- An auction that disappeared: the app looks at how much time it had left.
  If it could not have expired yet (for example it said 2-12 h left an hour
  ago), it counts as **sold**. If its time had run out, it counts as
  **expired**. Otherwise it counts as **unknown**.
- Cancelled auctions look exactly like sales, so `sold` is an upper estimate.
- The very first snapshot of a house produces no sales (nothing to compare
  with). If the PC was off for hours, most vanished auctions become `unknown`
  instead of fake sales.

**Pre-computed totals.** Everything the window shows as a total is computed
once, when the scan is downloaded, and saved: per scan in `snapshots`
(`items`, `total_value`, `new_auctions`, `ended_auctions`), per item per scan
in `item_snapshots`, and the "latest scan of every house" totals in
`latest_totals` and `latest_item_totals` (refreshed after every download),
and the selling statistics per item in `item_kpis` (refreshed after every
download that saved new data). Opening the app does not recompute them. When the app starts, it checks for
scans saved by older versions without totals and fills them in, in the
background (rebuilt from the `auctions` table, so very old scans whose ended
auctions were already pruned get approximate values).

**How the data is organized for speed.** The window never adds up raw
auctions to show a list; it reads ready-made rows, and only the ones it shows:

- Download lists read only the downloads the **Show** switch asks for
  (`faction_hourly` and `snapshots`); older ones stay on disk.
- Item lists read the pre-computed totals above plus `item_kpis` (a few
  thousand rows per house or faction).
- Auction lists use the index `ix_auctions_seen (region, house_id,
  last_seen, first_seen)`. The auctions listed in a scan at time T are the
  ones with `last_seen >= T` and `first_seen <= T`; as an auction lasts 48
  hours at most, the search is also limited to `last_seen < T + 72 h`, so
  only a few days of the index are read whatever the size of the history.
  Each house of a faction is a separate indexed query (`UNION ALL`); only
  the 2,000 rows shown are then read from the table, and the count comes
  from the index alone. Disappeared auctions use `ix_auctions_active
  (region, house_id, ended_at)` and the selling statistics use
  `ix_auctions_item`.
- The selling statistics are computed after a saved download from small
  per-day summaries (`kpi_daily`, `kpi_hours`, `kpi_to_sell`, `kpi_listed`)
  that are updated with only the new auctions, never at display time.

With 4 million auctions (4 houses, 14 days), showing the auctions of a
faction went from about 2 seconds to 0.05-0.2 seconds. The index is created
the first time the new version opens the database (a few seconds once).

**Ready-made views** (use them like tables):

| View | What |
| --- | --- |
| `v_item_prices` | price and quantity per item per snapshot (intraday) |
| `v_item_prices_daily` / `_weekly` / `_monthly` | lowest, average lowest and average median price, average quantity listed |
| `v_sales_hourly` / `_daily` / `_weekly` / `_monthly` | estimated units sold, value, unknown, expired |
| `v_sales_by_hour_of_day` | units sold per hour of the day (0-23 UTC), to see when items sell |
| `v_faction_item_prices_hourly` | per faction (all its houses together) and item, each hour: lowest price, average median, quantity, auctions, total value (from `faction_item_hourly`) |
| `v_faction_hourly` | per faction and hour: houses, auctions, items, total value |
| `v_faction_item_prices_daily` / `_weekly` / `_monthly` | the same per day, week, month |
| `v_faction_sales_hourly` / `_daily` / `_weekly` / `_monthly` | estimated sales per faction and item |

Example queries (item 2589 is Linen Cloth):

```sql
-- Price during the last 7 days, every snapshot
SELECT taken_at_utc, faction, min_price, median_price, quantity
FROM v_item_prices
WHERE item_id = 2589 AND taken_at_utc >= datetime('now', '-7 days')
ORDER BY taken_at_utc;

-- Best sellers yesterday
SELECT item_id, SUM(sold) AS units, SUM(sold_value) / 10000 AS gold
FROM v_sales_daily
WHERE day = date('now', '-1 day')
GROUP BY item_id ORDER BY units DESC LIMIT 20;
```

Expect the database to grow by very roughly 50-150 MB per week, depending on
how many houses you download. The future addon will not read this database
(addons cannot); it keeps using the Lua file.

## Console mode (for testing)

```bat
python run.py --once      :: download once and exit
python run.py --no-tray   :: keep running in the console window
```

## Tests

```bat
python -m pip install pytest
python -m pytest -q tests
```
