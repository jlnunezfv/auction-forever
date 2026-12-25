# Auction Forever downloader

A Windows app that downloads the WoW: Forever auction houses every 15
minutes, keeps their price and sales history, and helps you buy and sell:
item sheets with charts, a posting assistant, opportunities, a watchlist with
price alerts. It keeps running in the system tray (next to the clock). You
choose which kinds of servers (PvE, PvP, RP, RP-PvP) and which factions
(Alliance, Horde, neutral/Blackwater) to download.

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

1. Double-click `AuctionForever.exe`. It opens the Auction Forever window
   on the **Settings** page (and creates `config.json` next to itself).
2. Paste your Client ID and Client secret, pick your region (`eu`, `us`,
   `kr` or `tw`) and click **Save settings**. The first download starts.

Closing the window does not stop the app: it keeps running as a gold coin
icon in the tray (next to the clock). Double-click the coin to open the
window again. To stop the app, right-click the coin → **Quit**. Tip: to start
it with Windows, press `Win + R`, type `shell:startup` and put a shortcut to
the .exe there.

**After updating from a version before auction houses were combined by
server type:** on the first start the app reads the server type of every
stored realm house from its raw files and combines the whole history again
by auction house (server type and faction). It can take a few minutes; the
progress bar in the status bar shows how far it got.

## The window

![Home](docs/home.png)

One window with a **sidebar** on the left (2.0) built around the daily work:

| Destination | Its sub pages (tabs above the page) |
| --- | --- |
| **Today** | what to do now |
| **Sell** | My auctions · In your bags · Sell queue |
| **Buy** | Flips (with Vendor and Between auction houses) · Buy list · Crafting · Crafting Shuffle · Watchlist |
| **Results** | Profit · Gold · My flips · App accuracy (Checks of the method) |
| **Explore** | Market · Auction browser |
| **Data & health** | Downloads · In-game scans · Log · Database (Maintenance) |
| **Settings** | Settings |
| **Help** | Formulas & methodology |

Portfolio and Opportunities are split between destinations: each shows only
its own inner tabs there (Holdings in Sell, Buy list and Purchases in Buy,
Profit by item, Profit by day and Paper trades in Results; Flips in Buy, My
flips in Results). Counts beside a destination: auctions that need attention
(Sell), flips that pass and price alerts (Buy), new in-game scans (Data &
health). Ctrl+1 ... Ctrl+8 open the destinations; a destination reopens the
sub page you used last. There is a **bar at the top** with the **search**:
type part of an item name (Blizzard's or Wowhead's) or an item ID and pick the
item to open its sheet (Ctrl+F).

**Which auction house the pages show** is named at the foot of the sidebar
("Showing: PvE Horde auction house"). It is your own house by default (found
by itself from your in-game scans); switch it in Settings → Window →
"Auction house shown now". In WoW: Forever every realm of the same server type
and faction trades in the same auction house; the separate realm houses only
appear in Maintenance → Database management (and Download status), for
administration. **Item names** (Blizzard's or Wowhead's) are chosen in
Settings → Window too.

**Simple view and Pro columns (2.0).** Opportunities and My auctions open in
a Simple view: a **Decision** column first (+ Buy / – Skip for flips; ✓ Keep,
! Repost lower, ↓ Priced low, ‖ Wait, ↻ Let it expire, ? Not enough data for
your auctions; an icon so the advice does not rest on colour alone) and only
the columns needed to act. Tick **Pro columns** (page head, a table header's
right-click menu or Settings → Window) to see every analyst column too
(signal, fair value, stake, bad case...). Each page has a one-line
explanation under its title; **More ▸** shows the rest.

**Download API and Import in-game** are pinned to the bottom of the sidebar,
always visible. Each shows the time its data last came in (HH:MM), what comes
next (the next automatic download or addon check) and, while it runs, what it
is doing with a thin progress bar. Its dot says how fresh the data is (green,
orange, red; thresholds in Settings > Background work; see Formulas &
methodology). Click to start it (Download API: Ctrl+D); while it runs a click
opens Download status or In-game scans; right-click for more. With no AddOns
folder chosen, Import in-game opens Settings.

The **status bar** at the bottom shows **⚠ Old data** in red when the newest
data is older than the "Data is old after" setting (90 minutes by default):
the prices and chances may then be out of date. It also shows the last message of the downloader,
the time of the latest data, the API
requests of the last hour and, while it runs, how many Wowhead names were
found.

**Long tasks** show a progress bar on the left of the status bar, with
what is being done, how far it got (for example "removing their prices (50
of 120)") and how long it has been running, so you can see the app is
working: a download, deleting downloads, Clear database, Unify auction houses,
preparing the database after an update, the in-game addon file check and
installing the addon. When the steps cannot be counted, the bar moves back
and forth. If a task must wait for a download to finish, it says so. Hover
it to see every task running, click it to open the **Log**. Tasks that end in
less than a second do not show up.

The **Log** page (last in the sidebar) lists what the app is doing:
when each task starts and ends, and while a long task runs one line every 5
seconds with what it is doing, how far it got and for how long (for example
"Preparing the database: selling statistics: PvE Horde auction house:
sell-time model, 4,000 of 22,000 items (6 of 9) · 12:41"), plus the
messages of the app (downloads, statistics, errors). If the lines keep
coming, the app is working. **Clear** empties the page, **Open log file**
opens `auction_forever.log`, which keeps everything.

**Activate profiling** (Log page) records where every task spends its time:
while it is on, each run of the download, the statistics, the addon import,
the backup, My auctions and the page reads writes one text report to the
`profiling` folder of the data folder (**Open profiling folder**): its steps
with the time each took, the app lines where the time went (slow database
queries included) and Python's profiler counts. It also reaches tasks that
are already running, so a task that seems stuck can be looked at; a running
report is rewritten every 30 seconds. It is off when the app starts. Send
the reports to find what makes the app slow (Settings > Background work has
its settings).

Colours mean the same everywhere: **green** = sells soon / alert reached /
new, **orange** = the auction you opened, a cancellation or a download in
progress, **red** = a problem. **Theme** in Settings switches between
light, dark or the same as Windows (Ctrl+L switches light / dark).

![Dark theme](docs/dark.png)

**Every table:** click a column title to sort (again to reverse);
**right-click a column title** to choose the columns shown or to export;
**drag a column title** to move its column. Column widths, the columns you
choose and their order are remembered (in `prefs.json`, next to
`config.json`) and come back the next time the app opens. Right-click a
column title > Columns > **Default column order** puts one table back;
**Settings > Window > Reset column order of every table** puts them all back. **Export to Excel / CSV** (also Ctrl+E) saves the
rows and columns as shown: an Excel workbook (`.xlsx`) or a CSV file; money
is written in gold as a number, so Excel can add it up. Right-click a row for
its actions (open the item sheet, order book, follow, add to the buy list,
record a purchase). An empty table says why it is empty and what to do.

### Today

What to do now, most valuable first (2.0). One list, **What to do now**, with
a **Decision** for each row: your auctions to fix first (**! Repost lower**,
**↓ Priced low**, **↻ Let it expire, then repost**, from My auctions), then
the **★ Alerts** of your watchlist, then what pays most, sorted by expected
gold after the cut: items in your bags to **$ Sell** and flips to
**+ Buy**. Each row says why, the price to post at (or to pay at most) and
the gold to expect; double-click acts on it (My auctions, the posting
assistant or the item sheet). Above it, five cards: **To fix**, **Worth
selling**, **Flips to buy**, **Cash flow, 7 d** (gold in minus gold out; it
was "Made in 7 days", renamed while the accounting fix of the costs is not
finished) and **In game** (the latest in-game scan; orange when it is more than
6 hours old); click one to open its page. Old data, new or vanished auction houses and settings problems are
shown at the top. The market totals and best sellers are in Explore, Market.

### The new layout (optional)

The classic window above stays the default. To try the new layout, click
**Try the new layout** in Settings (the Simple view, or Advanced › Window,
row "Interface"), or in the tray menu. The app asks first, sends list changes
still waiting, saves the choice and restarts in the new layout; your lists,
settings and data stay as they are. **Back to the classic layout** (top bar,
Settings › Preferences, More, or the tray menu) switches back the same way.
If the new layout cannot open, the classic window opens instead and the
choice goes back to classic (the reason is kept in prefs.json).

Its **Today** is an operations centre with the same rows as the classic
Today, in cards: a header with the sync stage and the **next safe action**
(on two lines when narrow), **Priority actions** (Recover and /reload first,
posts postponed while the game does not have the new Data.lua), Risks you can
act on, **Sell opportunities** (3, 5 or 8 rows by window height; below 500 px
of height the figures go under it), a Buy summary and Sync status. When Data.lua
could not be written, Priority actions with **Recover** comes first. See Help ›
Formulas & methodology, sections 49 and 50.

### Sell queue

Sell, Sell queue lists the items Price Broker Forever will open first in the
game, in order. Add items with **Add to sell queue (Price Broker)**: right-click
a row in Today, My auctions or In your bags, or use the button on the item
sheet (**Add the Sell rows to the sell queue** in Today adds every $ Sell row).
The page can remove entries, clear the queue and send it to Price Broker now;
every change is sent with the prices. Type /reload in the game to read it. An
entry leaves the queue once Price Broker posted it.

### Gold

The gold of every character and of the account, from Price Broker Forever's
gold ledger (1.11.0 or newer): every change of gold with its source. Filters
at the top: period (24 hours to a year, everything, or custom dates),
characters (tick one or several: they are added together), realm, faction
and source (a group such as Auction house, or one source such as Repairs).
Cards: gold now, change in the period, earned, spent, net and net per hour
played. Tabs: **Overview** (gold over time, each character and the Total;
earned and spent per hour, day or week with the net), **By source** (where
the gold comes from and goes, with shares), **Characters**, **Top items**
(sold and bought the most), **Zones** (loot and quest gold), **By day** and
the **Ledger** itself. Gold mailed or traded between your own characters is a
transfer, not income (Settings > Gold).

### Portfolio

What you hold and what you made, from Price Broker Forever (it saves your
bags, bank and mailbox and logs your purchases in its Broker Buy tab) and
your mailbox results. Cards: holdings worth, not yet made (worth minus cost),
profit made, cash flow and the result of your paper trades, over 7, 30, 90
or 365 days.

A line under the period says what the app last found in the Price Broker
Forever file (when it was read, how many posts and purchases, and how many
characters have an inventory). The page stays empty until Price Broker Forever
1.1.1 or newer is installed and WoW has written its file: type `/reload` or log
out, and the app reads it at the next check (every 5 minutes, or **Check
now** on the In-game page). Sales need the mailbox results of the scanner
addon. Tabs:

- **Holdings:** units in bags, bank and mail, the 24 h price of their auction
  house, worth after the cut, cost (first in, first out) and not yet made.
- **Profit by item** and **Profit by day:** sales after the cut, cost of the
  units sold, profit and return; deposits lost and purchases per day.
- **Paper trades:** flips you follow without spending gold (right-click a
  flip, Follow on paper). Each closes after the flip's listing time and is
  counted as sold only if the market really bought that many units at the
  resale price or more.
- **Buy list:** what is sent to the Broker Buy tab of Price Broker Forever
  (most to pay, units, resale price). Clear flips are added by themselves
  (setting "Send clear flips to the buy list").
- **Purchases:** from the Broker Buy tab or typed with **Record a
  purchase...**. Right-click to delete one.

### Market

![Market](docs/market.png)

**Items:** every item listed now in the chosen auction house, with
its totals (auctions, units, lowest price, total value) and its **selling
statistics**. **Overview:** the totals of every auction house (auctions,
items, value, sold today) and the best sellers here (sales per hour x
price). **One row per modifier** gives each suffix ("of the Bear") its
own row. Double-click an item to open its sheet.

**Selling statistics**, as explained in the **Formulas & methodology** page
([docs/methodology.md](docs/methodology.md)): after every download
that saved new data (never after a download skipped because nothing had
changed), Auction Forever analyses the last 14 days of every **market**: an
item and its suffix ("of the Bear" gear is its own market), per auction house
(server type and faction, all its realm houses together) and for the whole
region.
Cancellations are left out (see **Result** below). The pages show the
statistics of the auction house chosen at the top:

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
so the time does not grow with the number of auctions.

### Item sheet

Opened from the search, or by double-clicking an item anywhere. **← Back**
(Alt+Left) returns to the page you came from. At the top: the name (and the
other name, Blizzard's or Wowhead's), the **modifier** (all modifiers
together or one of them), **Follow** (adds it to the watchlist), **Alert...**,
**Buy / track** (add it to the buy list of Price Broker Forever, follow a
flip on paper or record a purchase, prefilled with its flip) and **Open on
Wowhead**. Under the name, **one line says what to do** (2.0): "Sell at
9s 49c each · 80 % chance within 8 h · post for 8 h" (green), "Wait: ..."
(orange) or "Not enough sales yet", and a second line about buying ("Buy: up
to 40 units at 12s or less pays ... net (a flip)" or the fair price). With
**Pro columns** on, the cards follow: the 2 / 8 / 24 h prices (with their interval),
**When to sell** (sell now or wait for a better hour or day, the listing time
for the 8 h price and your unsold auctions in a row), the price to buy a few
units now against usual, sales per hour and the flip of
the item when there is one. The tabs, in this order (2.0: Sell first): Sell, Price chart,
Order book, Analysis,
Compare auction houses and All statistics:

- **Analysis**: the full picture of the item in **one auction
  house** (server type and faction, the market a player really buys in). It
  opens on the auction house chosen at the top and the list at the top
  switches to any other one: every auction house is analysed after each
  download. Top to bottom:

  1. **Verdict:** sell now or wait, and the **price to type to sell within
     2, 8 and 24 hours with an 80 % chance**, with the chance, the expected
     time, the listing duration to choose (the one with the lowest expected
     cost of posting again when it does not sell), the net gold per unit and for the
     usual stack (after the 5 % cut, 15 % at Blackwater), and the
     confidence. "wait" means only a price under the min price (P25 of the
     sales) would sell that fast. Each price has an **interval**: the low end
     sells almost surely, the high end may still sell (from how many past
     windows the chance rests on). The row **Most gold / hour** gives the
     price and listing time that make the most gold per hour when unsold
     stacks are posted again (after the deposits). **My price** (typed in
     gold, silver and copper) gives, live, the chance to sell your own price
     and quantity within 2, 8 and 24 hours and the chance to be undercut.
  2. **Price:** lowest now against usual, the range buyers paid (P25 –
     P90), the normal daily swing, the trend of 7, 30 and 90 days (in % per
     week, a robust slope) and whether the price jumped and stayed; a chart
     of the lowest price with its 7-day median, the units sold and the
     weekly resets and your own events.
  3. **Demand:** units bought in 2, 8 and 24 hours starting at this hour
     (pessimistic – normal – optimistic) and the chance to sell the usual
     stack at each price.
  4. **Competition:** the wall (units at the lowest price) and the gap to
     the next price, new cheap units per hour, how often the lowest price is
     undercut, sellers and the share of the 3 largest (from your latest
     in-game scan), and the order book marked with the 2 / 8 / 24 h prices.
     Your own auctions (sellers that are your characters) are left out of
     the queue.
  5. **Time patterns** in your time zone: price by hour of the day (and by
     weekday and hour from 4 weeks of history) against the trend, and the
     buyers by hour. Only effects that repeat (bootstrap 90 % interval) and
     are large enough (3 % price, 15 % buyers) are coloured strongly; hours
     need 14 days of history, weekdays 28.
  6. **Other auction houses:** lowest price, median sale, sales per hour, 8 h
     and 24 h prices of the item in every auction house.
  7. **Flipping:** fair value, signal, half-life of a gap, units to buy,
     most to pay, resale price, net profit, bad case and why it is (or is
     not) a flip.
  8. **Data quality and my results:** history, unknown and cancelled shares,
     share seen in the game and of "sales" that were re-posts, how often the
     80 % really sold in time (checked on the last 4 weeks), your own
     auctions used as ground truth (cases, sold, expected by the model, and
     the correction they apply to the chances), survival of your auctions by
     price band (Kaplan-Meier) and your sales, expiries and net gold from the
     mailbox.

  ![Item analysis](docs/item-analysis.png)

  How the prices are found: if you post `q` units at price `p`, they are
  bought once buyers have taken every unit listed at that price or cheaper,
  plus yours, while competitors keep posting cheaper units that jump ahead.
  For each of the last 28 days the app takes the window of 2, 8 or 24 hours
  that started at about this hour (busy evenings bring both more buyers and
  more sellers), counts what was bought and what was posted cheaper, and
  the chance is the share of those windows in which your stack would have
  sold (recent days weigh more). The price shown is the highest one (1
  copper under a listed price, or a usual sale price) that reaches 80 %,
  never above P90 of the sales. Thin auction houses lean on the whole
  region. The chances are then corrected with what really sold: an isotonic
  map fitted on past auctions replayed through the model (yours weigh more),
  and a correction per auction house and per item fitted on your own
  auctions (posts of Price Broker Forever paired with their mailbox
  results). See Formulas & methodology for the details.
- **Price chart:** lowest and median listed price (lines) and the units sold
  (bars), for the last 24 hours, 7, 30 or 90 days (daily values beyond 7
  days). Hover to read the values.

  ![Chart](docs/item-chart.png)
- **Order book:** every auction of the item listed now in the chosen auction
  house (all its realm houses), cheapest first. **Cheaper units** is how many units are listed at
  a lower price (they sell before this one), **Units up to here** adds this
  row. From the item's sales per hour, the page says how many units are
  expected to be bought in the next 1, 2, 8 and 24 hours, and **Sells
  within** / the green shading (darker = sooner) mark which rows those sales
  reach, buyers taking the cheapest first ("part in 2 h": only part of the
  row).

  ![Order book](docs/item-book.png)
- **Sell** (posting assistant): type how many units you want to sell. For
  2, 8 and 24 hours it shows the price to type (from the same corrected
  sell-time model as the Analysis tab), its interval, the chance, the
  expected time, the listing duration and the net gold, plus the row **Most
  gold per hour**. **Try a price** (gold / silver / copper or the slider)
  shows its chance to sell in 2, 8 and 24 hours, and the curve below shows
  the chance and the gold per hour across prices.

  ![Posting assistant](docs/item-assistant.png)
- **Compare auction houses:** every selling statistic for the Alliance, Horde
  and neutral auction house of the chosen server type and the whole region
  side by side, with where it is cheapest to buy now,
  where it sells best, and what buying in one and selling in another leaves
  per unit (before the auction house cut).

  ![Compare auction houses](docs/item-compare.png)
- **All statistics:** every selling statistic with what it means.

### Opportunities

![Opportunities](docs/opportunities.png)

Three tabs, for the auction house chosen at the top (the sidebar shows how
many flips pass every check):

- **Flips:** listings well under their **fair value** (a Kalman filter of the
  lowest price) whose gap usually closes, bought from the cheapest up while
  the next units still pay, and posted again at the price that sells them
  all in time. Columns: units to buy, most to pay, cost, resale price,
  chance to sell in time, **net profit** after the cut, the deposits and the
  unsold units, return, **bad case** (CVaR), time to exit, signal (z) and
  sales per hour. **Show near misses** adds the flips that fail one check,
  greyed, with the reason in "Why not". Tick the confidence grades to show.
- **Vendor:** listings cheaper than what a vendor pays.
- **Between auction houses:** buy here, sell in another auction house of the
  same server type (after its cut, and the neutral cut to move goods between
  factions).

Right-click a row: **Add to the buy list...** (sent to Price Broker
Forever's Broker Buy tab), **Follow on paper...**, **Record a purchase...**,
open the item sheet or its order book, follow it. All thresholds are in
Settings, Flipping.

### Crafting

Which recipes pay at the current prices. One row per recipe: what one craft
is worth at the auction house (at the app's price that sells within the
hours set in Settings, Crafting, after the cut and the deposit you lose when
it does not sell), at a vendor and disenchanted,
the cost of its reagents (the cheapest units of the order book now, or a
vendor when it sells the reagent for less), the **Profit** of the best use
and the **Margin**. The **Known** column shows a green dot when one
of your characters knows the recipe and a red one when none does; point at
the dot to see who knows it and their skill. Filter by **Profession**,
**Known** (known and unknown, known by any of your characters, by none of them, or by one character) and **Only profitable**: *Profit in gold* (profit
per craft at least the minimum of Settings, Crafting) or *Margin %* (profit /
material cost at least the minimum %); both count the auction house cut and
the deposit. Below them, **Material cost from / to** and **Profit at least**
take amounts like `12g 50s` (empty = no limit): material cost per craft and
profit per craft after the cut and the deposit. Double-click opens the
item sheet. Green rows make a profit; grey rows miss a price. The order book
of what you make counts too: **Lowest listed** is its cheapest auction now,
**Listed at or below** the units listed at or below the price used (they sell
before yours) and **Sells in (days)** how long one craft takes to sell after
them at the usual pace; **Best batch** gives your units only the sales left
after those listings.
**Learn from** says how an unknown recipe is learnt: at a trainer (seen
there by Price Broker Forever 1.13.0+ when you talk to a profession trainer,
with its cost and skill; *likely* when no item teaches it), with a recipe
sold on the auction house (with its cheapest auction now when listed) or
with a soulbound recipe (drop, quest, reputation). **Learn cost** and
**Pays back after** (crafts) go with it, and the **Known** filter picks each
kind. "Download recipes from Battle.net" (Settings) also reads the binding
of the recipe items.

Pick a recipe and set **Crafts**: the reagents below are priced by walking
the order book unit by unit for that many crafts (the **Last unit** column is
the dearest unit you would buy; **Missing in the book** the units nobody
sells now). Select one or several recipes (Ctrl / Shift + click), choose
*this many each* or *best batch each* and click **Add to craft list**: they
go on the **Craft list** tab (change a number there with **Crafts** + **Set**), which
adds up the reagents of every recipe of the list, subtracts what your
characters hold and splits them into vendor reagents and auction house
reagents. The auction house ones go to the **Broker Buy** tab of Price
Broker Forever, with the units to buy and a price limit (last unit + the
slack in Settings, Crafting). **Buy list for** picks the characters whose
Broker Buy tab shows them (none ticked = every character). **Send to addon** (at the top of the page and
on the Craft list tab) writes the whole craft list for the addon at once (it
is also written after every download), then `/reload` in the game: Broker
Buy shows the auction house reagents to buy, the chat names the vendor
reagents when you talk to a vendor that sells them, and opening a profession
window prints what to craft with it (`/pbf crafting` prints the whole list).

Where the data comes from:

* **Recipes**: Price Broker Forever (1.2.0 or newer) records every recipe of
  a profession window you open in the game, learned or not, with its reagents
  and how many items it makes, and which character learned it. Open the
  window of each profession of each character once (again after learning
  new recipes); the app reads the file within 5 minutes after `/reload` or
  log out. Professions none of your characters has are not seen.
* **Download recipes from Battle.net** (Settings, Battle.net API) reads every
  recipe of every profession from the Battle.net Profession API, in the
  background with its progress in the status bar, if Blizzard offers that
  data for WoW: Forever (it is documented for retail; the app says so when
  Forever has none). Recipes seen in the game are kept as they are.
* **Vendor prices and item details**: the addon records what a vendor asks
  when you talk to it, and each recipe item's vendor sell price, quality,
  item level and bind type.
* **Disenchanting**: TradeSkillMaster's tables, read from **your own**
  TradeSkillMaster folder (Settings, Price Broker Forever addon,
  TradeSkillMaster folder; empty = `AddOns\TradeSkillMaster`). TSM's license
  does not allow copying its data, so nothing of it is in this app: without
  TSM installed there is no disenchanting value. Its list of vendor prices is
  read too; prices seen in the game win.

The formulas are in Formulas & methodology, section 12.

### Crafting Shuffle

Buy > Crafting Shuffle lists every recipe that makes an item with its **craft
cost** (the same reagent prices as the Crafting page), its **disenchant value**
(the average materials the item gives, from the disenchanting table of your own
TradeSkillMaster install, at the app's price that sells within the Crafting
hours, after the auction house cut) and the **shuffle margin** = disenchant
value - craft cost, best first. Green rows pay; orange rows pay but their
materials need more days to sell than Settings, Crafting allows. **Crafts**
prices that many crafts (the order book walked further). The panel below shows
the reagents and the disenchanting materials of the selected recipe. Formulas:
Formulas & methodology, section 19.

### Watchlist and price alerts

![Watchlist](docs/watchlist.png)

The items you follow (**Follow** in the item sheet, or right-click an item
in any list), with their prices now in the chosen auction house.
**Alert...** sets a price ("lowest price at or below 12g") and / or a
percentage below the usual price ("30 % below usual"). After every download
the app checks the alerts in the auction house chosen at the top; an
alert reached shows on Home, as a number next to Watchlist in the sidebar
and as a Windows notification (click it to open the watchlist). Each alert
is shown once per download. Rows whose alert is reached are green. The
watchlist is kept in `history.db` (table `watchlist`) and survives **Clear
database**.

### My auctions

The auctions of your own characters and whether their price is right. The
game only names the seller of **your own** auctions, so they come from your
in-game scans (Auction Forever Scanner: scan at the auction house after you
post); each one matched to the API is then followed in every download (still
listed, sold, expired, cancelled). Characters are the ones of your scans and
mailbox. **Analyse again** reads them again (a task with progress).

- Cards: auctions listed now and their value, how many need attention,
  the gold you can expect from them (price x chance to sell in their time
  left, after the cut), gold made in 7 and 30 days and the share of your
  auctions that sold (mailbox).
- **Listed now:** per auction the **advice** (Keep, Repost lower, Priced low,
  Wait, Let it expire then repost), your price, the lowest price of other
  sellers, how far above it you are, the units of others cheaper than yours
  (bought first), the time left, the chance to sell in the time left and
  within 24 h at your price (the item's sell-time model, your own auctions
  left out of the queue), the **suggested price** (highest price that sells
  within 24 h with 80 %), the usual sale price, the expected gold and the
  expected gold if reposted at the suggested price (after a new deposit), the
  listing time to post it for, **when to sell** (now, or wait for a better hour
  or day) and how many of your auctions of the item came back unsold in a row.
  Red = repost lower, orange = check it, green = fine. Select a row to read
  why. Double-click opens the item sheet.
- **Ended lately:** your auctions that ended since they were scanned (sold,
  expired, cancelled, or gone when an unmatched one is no longer listed).
- **My results (30 days):** per item from your mailbox: sold, expired,
  cancelled, share sold, **unsold in a row** since the last sale, units,
  average price and net gold. Items that sold
  less than half the time are orange: post them lower or less often.

### Auction browser

![Auctions](docs/auctions.png)

- **Downloads list** (top): one row per auction house (server type and
  faction) per hour: all its realm houses combined, each at its latest scan
  of that hour, with realm houses, auctions, items, total value, new and
  disappeared auctions (each realm house compared with its previous hour,
  added up) and the longest download time.
  **Show: Latest download / Last X downloads / All:** by default only the
  latest download is shown, and only the downloads shown are read from
  `history.db` and kept in memory (the rest stay on disk and are only read
  to update data or recalculate statistics).
- **Auctions of the selected download:** choose **All listed**, **New** or
  **Disappeared**. Type one or more auction IDs or item IDs (separated by
  commas), or part of an item name (e.g. `silk` or `cloth linen`), and press
  **Filter** or Enter. The result list shows only the auctions with that
  result (sold, reposted, cancelled, expired, unknown, or listed = still on
  the auction house). New auctions are green. A line above the list says
  which earlier scan New and Disappeared are compared with. Lists show at
  most 2,000 rows (sorted by the database); the counter says how many
  matched. **Result** shows how a disappeared auction most likely ended:

  | Result | Meaning |
  | --- | --- |
  | sold | it vanished while it still had more time left than the time between the scans: bought |
  | reposted | it vanished as "sold", but in the same scan a new auction of the same item (and suffix) appeared with exactly the quantity left, at the same or a lower price: cancelled and posted again |
  | cancelled | it vanished as "sold" while a listing of the same item at least 5 % cheaper was there before and after: buyers take the cheapest first, so it was most likely cancelled |
  | expired | its time had run out |
  | unknown | it could have been bought or have run out |

  Reposted and cancelled auctions are shown in orange and are not counted as
  sales in the selling statistics. The reasoning behind every result is
  written when the auction is shown (`history.outcome_reason`), from what is
  stored with it (`cancel_signal` = `relist` / `undercut` / empty, and
  `cancel_ref`, the auction that showed it); the stored `outcome` stays
  `sold`, and `sales_hourly` is not cleaned for cancellations.
- **Auction details** (right panel, shows the selected auction): the API
  fields as last seen (item, quantity, unit price, time left), the item name
  and quality, the house, what Auction Forever tracked (first and last seen,
  scans it was listed in, time listed, starting quantity, partial sales,
  whether it disappeared and the estimated result), the item's market in
  that scan, its estimated sales in the hour the auction disappeared, the
  item's selling statistics in that house, the raw auction exactly as
  Blizzard sent it (read from the raw scan file while it is in the data
  folder; after `keep_snapshots_days` it is in the archive, and **Restore from
  archive** puts it back), and at the end **Why this result**: step by step,
  how the result was decided. **Copy** copies it as text, **Item sheet**
  opens the item, **Book at that time** (or double-click the auction) opens
  the order book of the item in that house in the scan the auction was last
  listed in, with the auction you opened in orange and the same green bands.

  ![Book at that time](docs/book-dialog.png)

**Name on Wowhead:** Wowhead has no API or item list to download (and its
`robots.txt` does not allow bulk downloads), so when you open an auction or
an item sheet the app asks Wowhead's WoW Forever section for the name of that
one item (`https://www.wowhead.com/forever/item=<id>`), only if it does not
have it yet, and keeps it in `wowhead_names`.

### In-game scans

![In-game scans](docs/ingame.png)

What the **Auction Forever Scanner** addon saw in the game's auction house,
crossed with the API downloads. The API does not say who sells an auction
and the game does; matching the two gives the seller of each API auction.

**How the file gets here.** The game saves the addon's scans in
`_forever_\WTF\Account\<ACCOUNT>\SavedVariables\AuctionForeverScanner.lua`
only when you log out or type `/reload`. Every **5 minutes** (and right after
every download) the window looks for that file in the **SavedVariables
folder** chosen in Settings or, when that is empty, in every account of the
WoW: Forever installation of the **AddOns folder**. When the file
is different from the last one read (same content = not copied and not read
again), it is **copied** to
`data\addon-files\<ACCOUNT>-AuctionForeverScanner-<date>-<time>.lua` (the 10
newest copies are kept), its new scans are stored in `history.db` (tables
`addon_scans`, `addon_auctions`). The file stays in SavedVariables: it is
the addon's own data (its scan list, settings and the mailbox results it
recorded), and the addon trims it itself. A file whose modification time did
not change is not even read again. The **mailbox results** the addon
recorded (auction sold, expired or cancelled, with the gold, cut and deposit)
are stored too (table `my_auction_results`, each mail once) and show in the
Item analysis of the item. Scans already stored are never added twice (they are known by their start
time and house). If the file cannot be read (for example the game was still
writing it) it is left where it is and read at the next check. While a
download is running the check waits for it to end instead of blocking the
window. **Check now** (or the tray menu) looks at once; **Copied
files** opens that folder. A tray message says when new scans were read.

The top of the page shows the file read, the last and the next check, and
cards with **when the last file was copied**, how many scans are stored, the
**latest scan** (date, time, house and auctions) and how much of the
selected scan matched.

**Scans** (upper table): one row per in-game scan, newest first: when it
started, how long it took, house (Alliance, Horde or Blackwater), realm,
character, status (complete, failed, aborted), **auctions**, how many were
**matched**, **ambiguous** or not matched, and the API download used. The
addon keeps the auctions of its 10 newest complete scans; older ones have
the summary only. The sidebar shows "(N new)" until you open the page.

**Auctions** (lower table) of the selected scan, each marked:

| Mark | Match | Meaning |
| --- | --- | --- |
| ✓ (green) | Matched | exactly one API auction has the same item, modifier, stack size and buyout per unit (or exactly one with the same time left): it is that auction. Also identical stacks of **one seller** when the game and the API have the same number of them: each of those API auctions is that seller's. Its API auction ID and seller are kept. |
| ≈ (orange) | Ambiguous | several identical API auctions fit (the same stack posted more than once), so it is not known which one it is |
| – | Not in the API | no API auction fits: posted after the API download, or already gone |
| … | Waiting for API | no API download of that faction within 3 hours of the scan yet; tried again at every check |

The addon has no auction ID, so the match compares the auction with the API
auctions of every house of the same faction (Blackwater = neutral) that may
have been listed at the time of the scan (seen by the API download before
it and first seen by the one after it), and keeps the house with the most
matches. A scan of the last 12 hours is matched again when a new API
download arrives, until there is an API download after it, so auctions
posted after the last download are found by the next one. The table shows
the first 5,000 auctions of the scan; filter to narrow it. Filter
by match or by item, modifier or seller; double-click to open the item
sheet; right-click for the order book or the details of the API auction.
**In the API now** says what happened to a matched auction since (still
listed, sold, expired).

The seller also shows up in the **Seller** column of the item sheet's order
book and in the auction details of the Auction browser ("Seen in the game").

### Download status

![Downloads](docs/downloads.png)

A live view of the running download (or the last one when none is running),
refreshed every second: state, houses done, megabytes downloaded and speed,
auctions read and API requests used (last download, last hour, last 24
hours). One row per house shows its stage (waiting, downloading auctions,
downloading commodities, saving, saved, no new data, empty, failed), when it
started, elapsed time, download time, megabytes and auctions, and the error
if it failed. Houses being downloaded are orange, finished ones green, failed
ones red. Below: the auction houses the API listed (new or vanished houses
are reported) and how many item names are loaded.

### Checks of the method

The app's report card: what it said (prices, chances, sales it believed it
saw) against what really happened, for the auction house you look at. At the
top, **At a glance** has one tile per check with its main number and a
coloured reading (● fine, ▲ worth a look, ■ a problem, ○ no data yet); click a
tile to jump to the check. **Before you read** explains the six ideas the
page rests on (Brier score, calibration error, kept-aside cases, margin of
error...). Then every check (Sale check, Hidden flow, Backtest of the price
settings, Chances on auctions kept aside, Grade by measured accuracy, A/B
test, In-game timing, Promised vs achieved, By price mode) shows the question
it answers, a short explanation, what it means now, its data and what the
columns are; the **(i)** button opens the long explanation with a worked
example and what to do. At the end, the **decision guide** marks the rows
that apply now, followed by a weekly routine and a glossary. Formulas &
methodology, sections 15 and 16, has the formulas.

### Maintenance

- **Get all Wowhead names: Start / Stop** asks Wowhead for the names of all
  items in the background, one item every 15 seconds by default (about 240
  per hour; **Seconds between requests** in Settings, at least 2): first the
  items without a Blizzard name, then the rest, skipping the ones already
  looked up. Items Wowhead does not know are saved with an empty name and
  not asked again. The line under the button shows the progress and the time
  left. If Wowhead answers with an error or asks to slow down (429), it
  pauses (1 minute, doubling up to 30 minutes, or as long as Wowhead asks);
  if Wowhead refuses the requests (403), it stops. It continues where it
  left off after Stop or a restart (press Start again). Wowhead offers no
  official way to download its data, so use it at a gentle pace and at your
  own discretion.
- **Events on the item charts:** add a day and what happened (a patch, a new
  content phase...) and it is marked on the price chart of every Item
  analysis, next to the weekly resets (Wednesday in Europe, Tuesday in the
  Americas), so you can see what moved a price. **Remove selected** deletes
  one.
- **Unify auction houses...** combines all downloads already stored by
  auction house (server type and faction): for every hour, the latest scan of
  each realm house is taken and all realm houses of the same auction house
  are added up into `faction_item_hourly` and `faction_hourly` (their
  `faction` column holds the auction house key, such as `pve_horde`). It asks for confirmation first. It also removes duplicate
  scans (newer copies identical to the previous scan of the same house),
  checks every stored auction again for cancellations and recalculates the
  selling statistics. New downloads get all of this automatically, so the
  button is only needed for history saved by older versions.
- **Open data folder**, **Open log**.
- **Database management:** every download stored in the database, one row
  per realm house and scan: date and time, auction house, realm house, auctions,
  items, new and gone auctions, value, how long it took, its estimated size
  in `history.db`, the size of its raw `.json.gz` file and the total. Filter
  by auction house or realm house, select rows (Ctrl+click, Shift+click, **Select all
  shown**, or **Select older than** N days) and **Delete selected...**: it
  first shows the real scope (downloads per region and market, and for each
  raw `.json.gz` file whether it is in the data folder, already in the
  archive, or missing) and asks twice. Then, download by download, its raw
  file is copied to the archive folder, checked (sha256) and recorded in the
  archive's `manifest.jsonl` (or its archived copy is checked again) BEFORE
  its prices are removed from the history (the auction house totals of those
  hours are combined again). A download whose raw file cannot be archived
  (no space, no permission, archive drive missing, failed check, file changed
  meanwhile) is not deleted: its rows and its file stay. A download with no
  raw file anywhere loses only its rows (the preview says how many). If the
  app stops in the middle, **Finish interrupted deletion...** runs it again:
  files already archived are recognised, nothing is copied twice. The
  auctions they saw are kept (they were also in the scans before and after),
  so the selling statistics do not change. If a download is running, it
  waits for it to finish. The status bar shows how far it got; the delete
  and Clear database buttons wait until it ends.
- **Raw downloads and the archive:** raw downloads are never deleted by the
  app. **Archive raw downloads after** (Settings, `keep_snapshots_days`)
  moves those older than that many days, of every auction house (yours
  included), to the archive folder after each download, one file at a time
  with the same checked copy and manifest record; only day folders left
  empty are removed. 0 keeps them in the data folder. The archiving never
  changes the database. Files it could not move are tried again at most once
  a day (the others go first); leftover `.tmp`/`.part` files are only
  reported. **Archive historical market data** moves the raw downloads of
  the other houses of your faction on demand. **Restore from archive...**
  copies archived files back to the data folder (checked, never
  overwriting); restored files stay there for 7 days before the automatic
  archiving may move them again. Restoring puts back **files only**: it
  does not rebuild database records removed with Delete selected....
  **Verify archive** checks every archived file against the manifest.
- **Clear database...** deletes all price, auction and sales history after
  asking twice. Item names, the watchlist and API request counts are kept.
  If a download is running, it waits for it to finish.

### Settings

![Settings, Simple view](docs/settings-simple.png)

Two views (the switch at the top, remembered). **Simple** shows the settings
most players need: your auction house and the characters found, the WoW AddOns
folder and the addons installed (one button installs or updates both), sell
within, the chance to sell aimed at, never selling a craft below its cost, the
flipping budget, a **Risk** preset (Careful / Normal / Bold, which moves
several Flipping settings together; Custom when changed by hand), theme and
item names. They are the same settings as in **Advanced**, not copies.

**Advanced** has a search box over every setting's name and description (the
tabs and boxes without a match are hidden), a **●** on every value changed
from the recommended one and on its tab's title, and **Reset to recommended**
on every tab.

**First-time setup...** (it opens by itself on the first start, while the
Battle.net API keys are missing) walks through four steps: the WoW AddOns
folder, installing both addons, the Battle.net API keys, and one scan in the
game that finds your auction house.

![Settings](docs/settings.png)

Advanced: every setting of `config.json` as a form, in tabs: **General** (API,
downloads, what to download, Wowhead), **Files and addons** (data folder and
both addons), **Window** (theme, names, My auction house, shortcuts), then one
tab per group of **analysis settings**: Price algorithm, Duration and timing,
Market statistics,
Calibration and my results, Flipping, My auctions and alerts, Patterns and
events, Crafting, Background work. Every threshold, weight and behaviour the
analyses use is there, with its recommended value and what it does; **Reset to
recommended** puts them back.

**Price algorithm** lists every factor of the 2 / 8 / 24 h sell prices,
grouped by what it does (what you aim for, the live order book, limits from
past sales, how the history is weighted, learning from what really sold,
costs). Each row has the factor's name with an **ⓘ** (hover it: what the
factor does, its range and its recommended value), a slider and a box for the
value, the possible range, the recommended value and **↺** to put the
recommended value back. Changed factors turn orange and the top of the tab
counts them; **Reset all to recommended** puts every one back. **Try it on an
item** recomputes one item's prices in your auction house with the recommended
values and with the values on the tab, side by side, before you save.

![Price algorithm](docs/settings-pricing.png)

Only
the values you change are saved (`config.json`, `analysis`); downloads use
them from the next statistics computation. **Save settings** checks the
values, writes `config.json` (see below) and applies them at once.
**Open config.json** opens the file itself; after editing it by hand, click
**Reload config.json**.

**Data folder:** where the database, the raw downloads and the addon files
are kept, how much they use now (database, raw downloads, other) and the
free space on that drive. **Move data...** copies everything to another
folder (choose an empty or new one, for example on a faster drive or
outside OneDrive): downloads wait meanwhile, the database is copied as it is
at that moment, the copy is checked (every file and its size, the database
opened, checked and holding the same downloads) and only then the app
switches to the new folder and restarts. If anything goes wrong, the copy is
removed and the app goes on with the old folder. The old folder is kept:
**Delete old copy...** (it asks twice) removes it once you have checked
that everything is there. The progress shows in the status bar and in the
Log.

**My auction house:** the auction house (for example PvE Horde) the app
opens on. Choosing one also switches the bar at the top to it. Automatic =
the auction house of your latest in-game scan.

**WoW: Forever addon (Auction Forever Scanner):** installs or updates the
in-game addon with one click.

1. **AddOns folder:** the AddOns folder of WoW: Forever, usually
   `...\World of Warcraft\_forever_\Interface\AddOns`. **Find** looks in the
   usual places, **Browse...** lets you pick it. It is kept in `config.json`
   (`wow_addons_path`).
   **SavedVariables folder** (below it): where WoW saves the addon's scans,
   usually `...\_forever_\WTF\Account\<ACCOUNT>\SavedVariables`. Leave it
   empty to look in every account of the AddOns folder's installation;
   **Find** fills it in from there, **Browse...** lets you pick it (it may
   also be the `WTF` or `Account` folder, or the file itself). It is kept in
   `config.json` (`wow_savedvariables_path`). The line below it says whether
   the addon's file is there.
2. **GitHub token:** the repository is private, so downloading needs the
   same read-only token as the exe updater (fine-grained, only the
   auction-forever repository, **Actions: Read-only**; see
   `updater/README.md`). It is kept encrypted for your Windows user in
   `updater-token.dat` next to the app, the same file the updater uses, so
   you type it only once for both.
3. **Install / update addon** downloads the newest addon built by GitHub
   Actions (the artifact `AuctionForeverScanner`, made by
   `.github/workflows/build-addon.yml` at every change of `addon/`) and puts
   it in `AddOns\AuctionForeverScanner`. The previous version is moved to
   `data\addon-backup` first. The scans the addon saved are not touched
   (WoW keeps them in `WTF\...\SavedVariables`). In the game type `/reload`
   or restart WoW. **Check for a new version** shows one short line: the version
   in the game, the newest version on GitHub and whether to update; and a
   second line with the same for the app itself. Only builds of `main` count.
   The app's version is `2.0.<build number>`: the number goes up by itself
   with every exe GitHub builds, and the window title shows it. The 2.0
   series is the user interface redesign; the app as it was before it is
   frozen as the GitHub release `v1.0.340`.

The same AddOns folder tells the window where the addon's scans are saved;
see [In-game scans](#in-game-scans).

**Price Broker Forever addon (selling tab in the auction house):** the app
sends its recommended prices to the
[Price Broker Forever](../addon/PriceBrokerForever/README.md) addon, which adds
a **Price Broker** tab to the auction house.

- **Send the prices to the addon after every download** (`broker_enabled`,
  on by default): after each download that saved new data and computed the
  selling statistics, the prices are written.
- **Price data folder** (`broker_data_path`): where they are written. Empty
  (the usual case) = `<AddOns folder>\PriceBrokerForever_Data`. The folder must
  be called `PriceBrokerForever_Data`, because WoW loads it as an addon.
- **Send prices now** writes them at once; the line above the buttons says
  when they were last sent, or why it failed.
- **Check for a new version** shows one short line: the version of Price Broker
  Forever in the game, the newest version on GitHub and whether to update.
- **Install / update Price Broker Forever** works like the scanner's button
  (same GitHub token; artifact `PriceBrokerForever`).

WoW reads the prices only when you log in or type `/reload`.

### Formulas & methodology

The last page of the sidebar explains how every number is computed: market
statistics, sell prices within 2 / 8 / 24 hours, calibration, your own
auctions as ground truth, gold per hour, smoothed sales, flipping, the
advice on your auctions, patterns, the portfolio, crafting and the auction
duration and when to sell (section 13), with the formulas and
the **values of the settings in use** (in colour; hover one to see its
Settings tab). **Save as HTML...** saves it to share. The same text, with the
default values, is in [docs/methodology.md](docs/methodology.md); a test
checks that both stay the same, so it is updated with every new analysis.

### Keyboard shortcuts

| Keys | Does |
| --- | --- |
| Ctrl+F | search an item |
| Ctrl+1 ... Ctrl+8 | go to the destinations of the sidebar (Today ... Help), in order |
| Alt+Left | back (from an item sheet) |
| F5 | read the data again |
| Ctrl+D | download now |
| Ctrl+E | export the table of the page |
| Ctrl+L | switch light / dark theme |
| F1 | list of shortcuts |
| Ctrl+Q | quit |

### More about the data shown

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
The auction lists and the Market page have these name columns: **Item +
modifier** ("Bandit Cloak of the Monkey"), **Item** ("Bandit Cloak"),
**Wowhead name** (once looked up, see the auction details) and **Modifier**
("of the Monkey"); each one sorts on its own. **Item names: Blizzard /
Wowhead names** at the top of the window chooses which names the lists,
the search and the name filters use (Wowhead's where known, else Blizzard's).

Item names include the suffix,
the name filter also matches the suffix (`cloak monkey`), the auction details
show the suffix, bonus IDs and modifiers plus the market of that exact
variant, and the Market page has **One row per modifier** to get one row per
item and suffix. Variant totals are stored in `variant_snapshots` and
`latest_variant_totals`. Auctions saved before this version get their suffix
at the next download while they are still listed.

Item names come from the Battle.net item API (`static-forever-<region>`
namespace, in the language set by `locale`, e.g. `es_ES`). They are looked up
once and cached in `history.db` (table `items`), up to 3,000 new items per
download, so on the first runs some rows say "name not loaded yet".

Times in the window are in your PC's time zone. Quantity is the quantity the
last time the auction was seen.

## Settings (`config.json`)

Every time the app starts (and on **Save settings** / **Reload config.json**), it checks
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
| `data_dir` | Where data is saved (change it with **Move data...** in Settings, which copies the data there first) | `data` (next to the .exe) |
| `keep_snapshots_days` | Archive raw downloads after: move raw snapshots older than this to the archive folder, never deleted (0 = keep them in the data folder) | `3` |
| `history_enabled` | Keep price and sales history in `data/history.db` | `true` |
| `keep_auction_days` | Delete single ended auctions from the history after this many days (summaries are kept forever, 0 = never) | `30` |
| `keep_ingame_days` | Keep in-game scans whole this many days, then only the auctions with a seller (yours); 0 = never trim | `7` |
| `keep_scan_days` | Keep every scan's per-item summary this many days (at least `keep_auction_days` + 2), then only the first scan of each house and UTC day; 0 = keep all | `30` |
| `keep_hourly_days` | Keep the market sums per hour this many days, then one row per day (the average of its hours); 0 = keep all | `90` |
| `broker_enabled` | Send the recommended prices to the Price Broker Forever addon after every download | `true` |
| `broker_data_path` | Folder for those prices (an addon folder named `PriceBrokerForever_Data`); empty = inside `wow_addons_path` | empty |
| `tsm_path` | TradeSkillMaster's addon folder, read (never changed) for its disenchanting and vendor tables on the Crafting page; empty = `wow_addons_path\TradeSkillMaster` | empty |
| `addon_export_path` | Optional extra path for the Lua file (for the future addon) | empty |
| `wowhead_seconds` | Seconds between two requests to Wowhead in **Get all Wowhead names** (at least 2; a change applies at once after saving, even while it runs) | `15` |
| `analysis` | The analysis settings you changed (thresholds, weights and behaviour of the sell prices, calibration, your own results, flipping, advice and patterns), by name, e.g. `{"flip_min_roi": 0.15}`. Values out of range are brought into range. Edit them in Settings, analysis tabs; Formulas & methodology shows every one with its value | `{}` (all defaults) |

Note: the community reports that all rulesets of a region share the same
auction houses. The app downloads each house only once even if several
selected rulesets list it.

## What gets saved

```
data/
  snapshots/eu/2026-11-29/1145_house_110.json.gz   full raw data, one file per house per run
  latest/eu_prices.json                            per item: lowest price, total quantity, auction count
  latest/AuctionForeverData.lua                    the same summary as a Lua table for the addon
  history.db                                       price and sales history (SQLite database: raw data)
  stats.db                                         what is computed from it (selling statistics, latest totals)
  addon.db                                         in-game scans, your own auctions, bags, lists, recipes
  addon-files/<ACCOUNT>-AuctionForeverScanner-<date>-<time>.lua  copies of the in-game addon's file (10 newest)
  price-broker-export.json                         when the prices were last sent to Price Broker Forever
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
  -- Selling statistics (see above), per auction house (server type and
  -- faction), for the region, and per suffix for gear with random suffixes:
  stats = {
    factions = {
      ["pve_alliance"] = {
        [3858] = {max = 1363, floor = 1170, p8 = 0.79, p24 = 0.99, grade = "C",
                  vel = 3393.4, dos = 0.3, below = 16186, min = 1000, vsn = -0.07},
      },
    },
    region = { ... },
    variants = { ["pve_alliance"] = { [15000] = { ["of the Bear"] = {...} } } },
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

## Speed

The window stays responsive while it works:

- **Three background jobs, each in its own process, side by side**
  (`background.py`): the API download (`worker.py`), the statistics
  (`statsjob.py`) and the addon import (`addonjob.py`). None waits for
  another: the addon file is read even while a download or the statistics
  run, and the statistics start as soon as a download is saved (while the
  download process goes on with the files and the item names). Heavy Python
  work never runs in the window's process. Task Manager shows up to four
  AuctionForever processes while the app runs; they end with the app.
- **Statistics are computed aside and published at once** (`sandbox.py`):
  they are computed from one consistent picture of the database into a
  scratch copy (`data/work/stats-work.db`), then replace the old statistics
  in one short transaction. The pages show the previous statistics until
  then, never a mix; a stopped run changes nothing.
- **Three database files, three write locks** (`dbfiles.py`): `history.db`
  keeps the downloaded data (scans, auctions, sales, market sums),
  `stats.db` what is computed from it (the `item_kpis` and `kpi_*` tables and
  the `latest_*totals`) and `addon.db` what the addons and you add (the
  `addon_*` and `my_*` tables, watch list, recipes and crafting tables).
  Every connection attaches `stats.db` and `addon.db`, so the tables keep
  their plain names. The statistics job writes `stats.db` and the addon
  import `addon.db` while a download writes `history.db`, side by side. A database made by an older
  version is split once at start-up, after a checked backup (no backup
  possible, no split: it keeps working as one file and is tried again at the
  next start); the space freed in `history.db` is reused by new downloads.
- **Writers take turns safely**: SQLite in WAL mode lets the window read
  while a job writes. Every write takes the write lock at its start and waits
  for the one going on (up to "A write waits for another one", Settings >
  Background work), so a job never fails half way because another one wrote.
  Long work (downloading, parsing, computing) runs outside write
  transactions; the download is written to temporary files first and only
  then saved, so the database is never locked while waiting for the network.
- **Unchanged realm houses are not read again** (`kpis.HouseCache`): what
  the statistics read of a realm house is kept in `data/work/house-cache`
  and reused while the house has no new scan and its daily sums did not
  change. A new result of your own auctions (Price Broker posts, mailbox
  sales) starts a statistics run at once, to recalibrate with it.
- **Performance history** (`perflog.py`): every run of a background job
  (time, rows, outcome, time waited for the database write lock) is added
  to `data/work/job-runs.jsonl`; Download status sums up the last 24 hours.
- **Versioned database changes** (`migrations.py`): each change of the
  database is a numbered step, run once, in its own transaction together
  with the new version number, and tested from a database of the version
  before (`tests/test_migrations.py`).
- **Settings in one place** (`settings.py`): `config.json` (what the
  downloads, the jobs and the formulas use) and `prefs.json` (what the
  window remembers) are always written whole, never half a file. Settings >
  Files > Export settings / Import settings saves or puts back both in one
  file (without the API client secret), and every backup keeps a copy
  (`settings-<time>.json`). The database holds no settings.
- **Automatic backups** (`backup.py`): every 24 h (Settings > Background
  work) a compact copy of `history.db`, `stats.db` and `addon.db`
  (`history-<time>.db`, `stats-<time>.db` and `addon-<time>.db`) is made with `VACUUM INTO` into
  `data/backups` (or the "Backup folder" of Settings > Files, better on
  another drive), checked with `PRAGMA quick_check`, and the oldest beyond
  the number kept are deleted. It runs in its own process from one
  consistent picture of the database, so downloads go on meanwhile. It is
  skipped (and says why) when the folder lacks free space. To restore: quit
  the app, copy `history-<time>.db` over `history.db`, `stats-<time>.db`
  over `stats.db` and `addon-<time>.db` over `addon.db`, and delete the
  `-wal` and `-shm` files of all of them (without a `stats-` file, delete
  `stats.db`: the statistics are computed again).
- **The window never waits for the database**: a change made in the window
  (watchlist, buy list, events) waits at most half a second when a job is
  writing; then it is saved in the background, in order, as soon as the
  database is free, and the pages read it again.
- **Maintenance runs alone**: Clear, Delete downloads, Unify and Move data
  wait for the three jobs (the Log says so) and hold them back meanwhile.
- **Pages load in the background**: Home, Market, Auctions, In-game scans
  and the item sheet (the item and its Analysis, side by side) read the
  database in a thread ("Loading..." next to the page title) and
  only fill the tables on the window's thread.
- **Tables sort and format in one go** (no per-cell sorting): filling 5,000
  rows takes about 0.1 s and sorting by a column about 0.01 s.
- **Pages are read again only when there is new data** (a download that
  saved something, new in-game scans), not after every check.
- The auctions of an item listed now (order book) are read from a small
  index of the open auctions only (`ix_auctions_open_item`), not from every
  auction stored for the house.
- Reading connections to `history.db` are kept open with a 64 MB cache each,
  so repeated reads come from memory.

## Reliable downloads

A download is saved **all or nothing**. All selected houses are downloaded
to temporary raw files first, then written in one database transaction; the
raw files are only renamed at the end. The hours it saved are marked, in
the same transaction, as waiting for the statistics job, so they are
computed even if the app stops right after. If any house fails (network or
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
app adds it to `data/history.db`, a SQLite database (no server to install);
what is computed from it is in `data/stats.db` next to it, and the in-game
and your own data in `data/addon.db`. To see them in one place, open
`history.db` and run `ATTACH 'stats.db' AS stats` and `ATTACH 'addon.db' AS addon`. To look inside, install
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
| `addon_scans` | in-game scan of the addon | when, house, realm, character, status, auctions, matched / ambiguous / not matched, API download used |
| `addon_auctions` | auction of an in-game scan | item, modifier, stack, bid, buyout, time left, seller, how it matched and the API auction ID |
| `addon_sellers` | API auction matched in the game | its seller |
| `my_auction_results` | mail of the auction house to one of your characters (read by the addon) | sold / expired / cancelled, item, units, price, cut, deposit, net gold, the API auction when found |
| `kpi_posted` | item per house, hour and price step | new units posted, by price relative to the median sale price then (last 4 weeks) |
| `kpi_price_daily` | item per house per day | lowest, highest and average lowest price (90 days) |
| `kpi_calibration` | house and horizon (2, 8, 24 h) | auctions replayed, how often the 80 % prices sold in time, Brier score |
| `events` | day | your own events (patches, phases) shown on the item chart |
| `my_posts` | auction posted with Price Broker Forever | character, item, units, price, listing time, deposit, suggested price, market |
| `my_inventory` | item per character and place | units in bags, bank or mail (Price Broker Forever) |
| `my_buys` | purchase or paper trade | item, units, price, market, from the Broker Buy tab / typed / paper, planned resale price |
| `my_shopping` | buy list entry | most to pay, units, resale price (sent to the Broker Buy tab) |
| `kpi_calib_cases` | replayed auction | the raw chance the model gave and whether it sold in 2 / 8 / 24 h |
| `kpi_recal` | market and horizon | the isotonic map of the chances |
| `kpi_own_offsets` | market or item | the correction fitted on your own auctions |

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
- Auction lists use the index `ix_auctions_ended (region, house_id,
  ended_at, first_seen)`. The auctions listed in a scan at time T are the
  ones still listed or ended after T, with `first_seen <= T`; as an auction
  lasts 48 hours at most, the search is also limited to `ended_at < T + 72 h`
  and `first_seen > T - 72 h`, so only a few days of the index are read
  whatever the size of the history. Each house of a faction is a separate
  indexed query (`UNION ALL`); only the 2,000 rows shown are then read from
  the table, and the count comes from the index alone. Disappeared auctions
  use the same index and the selling statistics use `ix_auctions_item`.
  Both indexed columns are written once per auction, so the index does not
  move at each download (the old `ix_auctions_seen` on `last_seen` did).
- An auction row is about 100 bytes with its indexes (`compact.py`): the
  item's bonus IDs and other API fields are in `item_variants` (one row per
  different pair), and the explanation of the result is not stored. The
  first start of the version with this layout rebuilds an older table in
  place, then shrinks the file.
- The selling statistics are computed after a saved download from small
  per-day summaries (`kpi_daily`, `kpi_hours`, `kpi_to_sell`, `kpi_listed`,
  `kpi_posted`, `kpi_price_daily`) that are updated with only the new
  auctions, never at display time. The 2 / 8 / 24 h prices of every item
  with sales take a few milliseconds each, in the download process.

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

To run the window from the source code: `python -m pip install -r
requirements.txt` (PySide6, the Qt library the window is built with), then
`python run.py`.

## Tests

```bat
python -m pip install -r requirements-dev.txt
python -m pytest -q tests
ruff check auction_forever tests run.py
mypy
```

The build runs the same checks (`.github/workflows/build-downloader.yml`):
the tests on Linux and on Windows, `ruff` (likely bugs, settings in
`pyproject.toml`) and `mypy` on the modules listed in `pyproject.toml` (add
a module there once `mypy` finds nothing in it).
