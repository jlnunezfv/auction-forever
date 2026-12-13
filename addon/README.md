# Auction Forever Scanner (WoW addon)

An in-game addon for **World of Warcraft: Forever** that downloads every auction
of the auction house you are visiting and saves it so the Auction Forever
desktop app can import it.

- With Price Broker Forever (2.0.0+) the scanner is a strip of its tab
  ("Full scan: 14 min ago [Scan now] [Send to the app]"); without it, a window
  opens next to the auction house. `/afs` opens the window at any time.
- **Scan all auctions** downloads the whole auction house in one request.
- The window lists the recent scans: start time, end time, number of auctions,
  house (Alliance, Horde or Blackwater) and status.
- **Send to the app (reloads the game UI)** makes the game write the data to
  disk at once (renamed from "Write file (reload UI)" in 1.8.0).
- When you open a mailbox it records your auction mails (sold, expired,
  cancelled, outbid, won) so the app knows your real sales.

## Target client

Checked on 2026-11-30 against the Blizzard UI source of the live Forever
client, build **1.60.1.71139** (internal game type `camelot`):

- TOC `## Interface: 16001`.
- Forever uses the *modern* auction house UI (`Blizzard_AuctionHouseUI`,
  `AuctionHouseFrame`) and the `C_AuctionHouse` API. The classic
  `QueryAuctionItems(..., getAll)` scan is not the Forever path.
- The full scan is `C_AuctionHouse.ReplicateItems()`; the data arrives with the
  `REPLICATE_ITEM_LIST_UPDATE` event and is read with
  `C_AuctionHouse.GetNumReplicateItems`, `GetReplicateItemInfo`,
  `GetReplicateItemLink` and `GetReplicateItemTimeLeft`.

Not yet confirmed in game: the exact server cooldown of a full scan on Forever
(the addon assumes 15 minutes, as on other clients) and how long the server
takes to answer on a busy house.

## How throttling works

1. **Server limit.** The server sends one full scan every 15 minutes per
   account (all characters and addons share it). The addon remembers when full
   scan data last arrived (`lastReplicateAt`, `lastReplicateBy` = `self` or
   `other`) and disables the button until the cooldown ends. Shift-click the
   button (or type `/afs scan force`) to ask anyway.
2. **No answer.** The addon asks again every minute; if no data arrives within
   16 minutes the scan is saved as `failed`.
3. **Reading.** Rows are read in batches of about 8 ms per frame, so the game
   does not freeze on a large house.
4. **Item cache.** Rows whose item data is not cached yet are re-read every
   second for up to 20 seconds while the game loads the items. Rows still
   incomplete are saved with `item:<itemID>` as item string, and the count is
   stored in `missingInfoCount`.
5. **Closing the auction house** during a scan discards it (`aborted`),
   because the game drops the scan data when the window closes.

## Install

1. Copy the folder `addon/AuctionForeverScanner` into
   `World of Warcraft\_forever_\Interface\AddOns\`
   (the result is `...\AddOns\AuctionForeverScanner\AuctionForeverScanner.toc`).
2. Start the game. On the character screen, open **AddOns** and check that
   *Auction Forever Scanner* is enabled. If it shows as *out of date*, tick
   **Load out of date AddOns**.

## Use

1. Talk to an auctioneer. With Price Broker Forever, use the strip at the top
   of its tab; otherwise the scanner window opens to the right of the
   auction house. `/afs` opens or closes the window at any time.
2. Click **Scan all auctions**, keep the auction house open and wait until the
   status says *Scan saved. Send it to the app now?*. The chat window also
   shows when the scan starts, its progress every 10% and when it ends. On
   login the addon prints one line there: its name, version, what is saved
   and what was freed (the same shape as Price Broker Forever's).
3. Click **Send to the app (reloads the game UI)**, or log out. Only then is
   the file on disk.
4. Import the file with the desktop app.

The window (1.4.0+) shows the last message in a box of up to three lines,
colored by kind: green for a finished scan, red for a failed or aborted one,
yellow for a hint (for example the cooldown). Below it, the next line says when
the next full scan is available (green when it is available now). **Recent
scans** lists each scan with its start time, how long it took, the number of
auctions and a colored status: *Complete* (green), *Failed* (red), *Aborted*
(orange) or *Running* (yellow). Hover a row for the character, finish time and
the reason of a failure.

### The 15-minute limit (1.5.0+)

The server sends a full scan at most **once every 15 minutes per account**.
That limit is shared by all your characters and by every addon that makes full
scans, such as Auctionator or TradeSkillMaster. When one of them used it, the
server silently ignores the next requests until the 15 minutes are over.

- While it waits, the scanner asks the server again every minute
  (`retrySeconds`) for up to 16 minutes (`maxWaitSeconds`). Keep the auction
  house open; the scan continues as soon as the server answers.
- The addon always watches for full scans received by other addons. It prints
  a line in the chat when one arrives, and if you click **Scan all auctions**
  within 5 minutes (`reuseSeconds`, auction house still open) it saves that
  data directly, without a new request.
- The cooldown line counts from the last full scan data that arrived (yours or
  another addon's), not from a request the server ignored.
- Every scan saves what started it (`trigger`: the button, a Shift-click or
  `/afs scan`), shown in the chat and in the tooltip of the scan row.
- `/afs diag` (1.9.0) prints what the scanner holds, without asking the
  server for anything: version and file format, cooldown left, the last scan
  (status, trigger, rows announced / saved / unreadable / without full item
  data), saved scans and mail results against their limits, and whether a
  scan still waits for /reload to reach the disk.

The house is detected from the auctioneer: Alliance and Horde auctioneers give
their faction; neutral (goblin) auctioneers give **Blackwater**. **Change
house** cycles *auto → Alliance → Horde → Blackwater* if detection is wrong.

## Saved file

The game writes the data to

```
World of Warcraft\_forever_\WTF\Account\<ACCOUNT>\SavedVariables\AuctionForeverScanner.lua
```

It is a Lua file with one global table:

```lua
AuctionForeverScannerDB = {
    ["formatVersion"] = 2,           -- layout version (2 since 1.3.0; the reader reads 1 and 2)
    ["rowFormat"] = "itemID;itemString;count;minBid;minIncrement;buyout;bidAmount;timeLeft;quality;level;owner;saleStatus",
    ["lastRequestAt"] = 1767225600,  -- Unix time of the last full scan request
    ["lastReplicateAt"] = 1767225660,  -- last full scan data that arrived (1.5.0+)
    ["lastReplicateBy"] = "self",      -- "self" or "other" (another addon)
    ["settings"] = { cooldownSeconds = 900, keepFullScans = 3, keepHistory = 100, houseOverride = "auto" },
    ["scans"] = {                    -- newest first
        {
            ["id"] = "1767225600-Alliance",   -- unique; use it to skip scans already imported
            ["status"] = "complete",          -- complete | failed | aborted
            ["reason"] = nil,                 -- text when not complete
            ["region"] = "eu",                -- us | kr | eu | tw | cn
            ["realm"] = "...",                -- GetRealmName()
            ["house"] = "Alliance",           -- Alliance | Horde | Blackwater
            ["houseSource"] = "auctioneer",   -- auctioneer | manual | player
            ["character"] = "...",
            ["playerFaction"] = "Alliance",
            ["startedAt"] = 1767225600,       -- Unix time, seconds (UTC)
            ["finishedAt"] = 1767225671,
            ["auctionCount"] = 48213,
            ["missingInfoCount"] = 0,
            ["addonVersion"] = "1.3.0",
            ["auctionChunks"] = { "row\nrow\n...", ... }, -- only complete scans; dropped on old scans
            ["rowsDropped"] = true,           -- set when the rows were trimmed
        },
    },
}
```

The rows are packed: each string of `auctionChunks` holds up to 500 rows
separated by a newline (`\n`). Format 1 (addon 1.2.0 and older) kept one
string per row in `auctions`; the game loads a saved file as one Lua chunk,
and Lua refuses a chunk with more than 262,143 different constants, so a file
with two full scans (about 290,000 different rows) could not be loaded and the
game started the addon with no saved data: every scan and mail result was
lost. Version 1.3.0 packs old scans when it loads them, keeps 3 full scans
instead of 10 (the app imports each scan once it is on disk), and keeps a
small per-character record (`AuctionForeverScannerCheck`) so that it can say
in the chat when the game could not load the saved data.

Each auction row has 12 fields separated by `;`:

| # | Field | Meaning |
|---|-------|---------|
| 1 | itemID | Item ID |
| 2 | itemString | Link payload, e.g. `item:6268::::::12722` (bonus IDs give the suffix such as "of the Bear") |
| 3 | count | Stack size |
| 4 | minBid | Minimum bid, copper, whole stack |
| 5 | minIncrement | Minimum bid increment, copper |
| 6 | buyout | Buyout, copper, whole stack (0 = bid only) |
| 7 | bidAmount | Current bid, copper (0 = no bids) |
| 8 | timeLeft | 0 short, 1 medium, 2 long, 3 very long |
| 9 | quality | Item quality |
| 10 | level | Required level |
| 11 | owner | Seller name (empty when the game hides it) |
| 12 | saleStatus | Sale status from the game |

Only the 3 newest complete scans keep their rows; older ones keep the summary
(up to 100 scans). Both limits are in `settings`.

### Freeing what the app imported (1.6.0+)

The app never edits this file, and addons cannot read other files while the
game runs. So after reading the file the app writes a tiny addon,
`Interface\AddOns\AuctionForeverScanner_Imported` (a `.toc` and
`Imported.lua`), with the global `AuctionForeverScanner_Imported`:

```lua
AuctionForeverScanner_Imported = {
  formatVersion = 1,
  writtenAt = 1767225600,
  prune = true,                               -- false: switched off in the app's Settings
  scans = { "1767225600-Horde", ... },        -- scans the app stored with every auction
  mails = { ["Character"] = { "mailKey", ... } }, -- mail results the app stored
}
```

The scanner loads it first (`## OptionalDeps`) and, when it loads (login or
`/reload`), frees what is listed: an imported scan loses its `auctionChunks`
and gets `rowsImported = true` (the summary stays); an imported mail result
keeps only `mailKey`, `signature`, `receivedAt`, `character`, `realm`,
`region` and `imported = true`, so the same mail is recognised on the next
mailbox visit and never recorded twice under a new key. 31 days after it
arrived (auction mails last 30) that small record is removed. Nothing the app
has not stored is freed. The chat says what was freed on every load.

## Mailbox results (real sales)

When the mailbox is open, the addon records every auction house mail once in
`mailResults` (newest first, up to 5000). It only reads the mails: it never
opens, takes or deletes them, so they stay unread. The chat window says how
many new results were recorded.

| Field | Meaning |
|-------|---------|
| mailKey | Stable de-duplication key, unique per realm + character. A mail keeps its key as long as the file is kept |
| outcome | `sold`, `expired`, `cancelled`, `outbid` or `won` |
| receivedAt | Unix time the mail arrived, estimated from its days left (auction mails last 30 days); accurate to seconds |
| recordedAt | Unix time the addon first saw it |
| region, realm, character, playerFaction | Who received it |
| house | `Blackwater` when the sender is a neutral auction house, else the character's faction |
| sender, subject | Mail sender and subject as shown in game |
| itemName, itemID, itemLink | Item; `itemID` is nil when the game had no link or cached item |
| quantity | Stack size (may be nil) |
| money | Copper in the mail. Sold: price + deposit - cut. Outbid: your bid back |
| attachments | Number of attached items (expired, cancelled, won) |
| bid, buyout, deposit, cut, otherPlayer | Only for `sold` and `won` (from the invoice). Copper, whole stack. `otherPlayer` is the buyer (sold) or seller (won) |

A sale's gross price is `bid`, what the buyer paid (`buyout` when the bid is
0): on WoW Forever the `buyout` field of a commodity invoice holds the unit
count, not a price. Its net gold is `bid - cut` (`money - deposit` while the
gold is still in the mail). Pending sales ("Sale pending", money not yet
delivered) are skipped; the final "Auction successful" mail is recorded.

Since 1.7.0 a mail is recognised by its signature without the money and the
quantity, so taking its gold or items does not record it again. Versions
before recorded such a mail a second time; the app keeps only the key of
those second reads (not counted as results) and lists it in the import note,
so the addon frees it.

Keep the file in place after importing: the addon de-duplicates mails against
the records it holds, so deleting the file would record mails still in the
mailbox again under new keys.

## Reading the file from Python

The reader is `downloader/auction_forever/scan_reader.py` (no dependencies;
the desktop app uses it). `addon/reader/scan_reader.py` loads that file, so
there is only one copy to keep up to date:

```python
from scan_reader import load_scans, find_saved_variables

for path in find_saved_variables(r"C:\Program Files (x86)\World of Warcraft"):
    for scan in load_scans(path):
        if scan.is_complete and scan.auctions is not None:
            print(scan.id, scan.house, len(scan.auctions))
```

`load_mail_results(path)` returns the mailbox results the same way.
`python addon/reader/scan_reader.py <file>` prints a summary of a file.

## Tests

```
pip install lupa
python -m unittest discover -s addon/tests
```

`test_addon.py` runs the real addon Lua files against a fake WoW API
(`wow_mock.lua`); `test_scan_reader.py` covers the Python reader.
