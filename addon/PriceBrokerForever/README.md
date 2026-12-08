# Price Broker Forever

A WoW: Forever addon that adds two tabs to the auction house window, next to
Buy, Sell and Auctions:

* **Price Broker** helps you sell what is in your bags at the prices the
  Auction Forever desktop app recommends;
* **Broker Buy** shows the app's buy list (clear flips, the items you
  added in the app and the reagents of your craft list) and buys them only
  at or under their price limit.

It also records the recipes of the professions you open and the prices of
the vendors you visit, for the app's Crafting page (see Crafting data for the
app below), and saves what your characters hold (bags, bank, mail) and what you buy,
so the app's Portfolio page can show what your stock is worth and what you
made.

```
+---------------------------------------------------------------------------+
|  Market [PvE Horde (auto)]  Sell within [2 h][8 h][24 h]  Duration [Auto][2 h][8 h][24 h]   Prices 24 min old |
|   Price [Smart][App][Undercut][Flip]  Undercut % [0]  [x] Never below floor  [x] Never below cheapest |
+--------------------------+------------------------------------------------+
| Your bags  [x]Priced only [Rescan] | [icon] Linen Cloth                   |
|--------------------------|        In your bags: 27                       |
| - Trade Goods    2 items | $ App prices        PvE Horde, 80 % to sell    |
|   Linen Cloth  x27   10s | [Recommended 10s][Usual][Sold / h][Confidence] |
|   Wool Cloth    x4   30s | Sells within 2 h 13 % | 8 h 27 % | 24 h 30 %   |
| - Weapon         1 items | Floor (lowest worth posting) 8s | Max ... 15s  |
|   Old Sword     no price | | Sell now (for the 8 h price)                 |
|                          | Your auctions [=====green====|=orange=] 6 sold |
|                          | Current auctions  50 on sale         [Refresh] |
|                          | Unit price   Quantity  Time left  Seller       |
|                          |  9s 50c          40    1 h        Bob          |
|                          |  (as many rows as fit; scroll for the rest)    |
|                          |------------------------------------------------|
|                          | Quantity [27][Max]  Unit price [0]g [9]s [49]c  [      ] |
|                          | Use [Suggested][Last price][Flip price]  [ Post ] |
|                          | Suggested: undercut the cheapest auction.      |
|                          | Duration 8 h · total ... · deposit ...         |
+--------------------------+------------------------------------------------+
```

### Layout (since 1.14.0)

The window is laid out so no text runs over another one, whatever the item:

* the settings are two rows, "where and how long" (market, sell within,
  duration, with the age of the app's prices on the right) and "how the
  price is chosen" (price mode, undercut, safety limits); durations are
  short ("8 h") so they fit their buttons; every control has a tooltip;
* the "priced only" filter sits on the bag list it filters; bag rows have a
  name column (cut with "..." when long; the item tooltip has it all), a
  count column and the price column;
* the chance to sell within 2, 8 and 24 hours is one row of three small
  bars; long labels in the card are cut instead of running under values;
* the current auctions list shows only the rows that fit between the card
  and the post box (scroll for the rest), with column titles over their
  columns; hovering a row says a click undercuts it;
* the post box is fixed at the bottom: quantity and price, then the price
  sources (Suggested, Last price, Flip price), then why this price and the
  totals, one line each (hover them for the whole text); **Post** is the big
  button on the right.

### Layout check and Post button (since 1.16.0)

In 1.14.0 several boxes were anchored at a top corner *and* at a side
("TOPLEFT" + "RIGHT"). The game then takes their height from those two
points and ignores the height they ask for, so the info card, the auctions
title and the list ran over each other in game. Every box now uses matching
corners, and `addon/tests/layout.py` lays the mock frames out with the
game's anchor rules: `test_layout.py` fails on such anchors, on any two texts
drawn over each other and on texts sticking out of their box. Run it with
`PREVIEW_DIR=<folder>` to save a picture of each case (a drawing of the
layout, not a game screenshot).

The **Post** button follows the app's advice: green **Post now** when the
app says sell now, orange **Post (wait)** when it says wait, plain **Post**
without advice. The colour never blocks posting: Post works whenever there
is a price and a quantity. When the suggestion itself is Wait (the floor is
above the cheapest auction) the price is left empty on purpose, and since
1.16.1 the button then says **Type a price** (its tooltip says why, also
while it is off) instead of looking like a Post you cannot click.
"Within N h" boxes say "no data" when the app has too few sales for that
price.

### Info cards (since 1.9.0)

What the app knows about an item is drawn as a card, not as lines of text:
a titled section with an icon, boxes for the main numbers (the "sell within"
price you chose is highlighted in gold), label / value pairs in aligned
columns, colours for good (green) and bad (orange / red) values, a coloured
band with the app's advice on when to sell (green sell now, gold wait,
orange sell at the 2 h price) and a bar of how your own auctions of the item
went (green sold, orange expired, grey cancelled). The cards are in
`Card.lua`; the tabs only build the list of blocks to draw
(`UI.SellBlocks`, `Buy.InfoBlocks`).

### Recommended price and its chances (since 1.10.0)

The sell tab shows one **Recommended** price (what the app's objective in
Settings > Price algorithm aims for: the 8 h price, the most gold per hour or
balanced) with its chance to sell within 2, 8 and 24 hours (one row of three bars since
1.14.0). A
note says when the price follows a market dearer than recent sales, when some
of the units listed are your own (they are not counted as competition), and a
warning appears when you post more units than about a day of sales. The
**App** price mode uses the recommended price when the objective is not
"chance". The floor shown is now the lowest price worth posting at (the
reserve price of the app). Broker Buy notes for each search whether the flip
was still there (`buyTries`, used by the app as the fill share of flips),
each post keeps the auction id the game gives it (`auctionID`, to pair it with
its mail exactly) and the inventory keeps each character's gold (`money`).

## How to use it

1. In the desktop app: **Settings > WoW: Forever addon**, set the AddOns
   folder; then **Settings > Price Broker Forever addon > Install / update
   Price Broker Forever** and **Send prices now** (later the prices are sent
   after every download by themselves).
2. In the game, log in (or type `/reload`), open the auction house and click
   the **Price Broker** tab.
3. On the left, your bags grouped by kind of item (click a heading to fold
   it). Click an item: its current auctions are read from the auction house
   and the price is filled in. Change the price or the quantity if you want,
   then click **Post**.

Click a row of the current auctions to undercut that auction. Under the
price, **Suggested** puts the suggested price back, **Last price** the price
you used last time for that item and **Flip price** the resale price of a
flip.

## The settings at the top

| Setting | What it does |
| --- | --- |
| **Market** | Which prices to use. *Auto* = this realm's server type (learnt by the app from the Auction Forever Scanner's scans; otherwise the server type of the app's "My auction house") and the auctioneer's faction (goblin auctioneers = Neutral). Click to pick another market. |
| **Sell within** | Use the app's price that sells within 2, 8 or 24 hours with an 80 % chance. |
| **Duration** | Auction duration. *Auto* = the listing time the app recommends for the price used (lowest expected cost of posting again, the app's Formulas & methodology section 13), else the shortest one that covers "Sell within". The totals line shows "(app)" when the app chose it. |
| **Price** | *Smart*: the app's price, but undercut the cheapest other auction when it is cheaper. *App*: always the app's price. *Undercut*: always undercut the cheapest other auction. *Flip*: the resale price the app calculated for the flip (see "Selling a flip" below); items that are not a flip get the Smart price. Your own auctions are never undercut. |
| **Undercut %** | How much cheaper than the cheapest auction (0 = by the smallest step, 1 copper or 1 silver). |
| **Never below floor** | The suggested price is never under the app's floor price (the lowest price worth posting at: the reserve price of the app). Since 1.15.0, when that floor is above the cheapest other auction no price is suggested ("Wait"): posting at it would sit behind cheaper units and hardly sell (on real data such posts almost never sold). Type a price to post anyway, or `/pbf floorwait` to go back to posting at the floor. |
| **Never below cheapest** | In every price mode, when the cheapest other auction on sale now is dearer than the suggested price (cheaper auctions sold since the app's last download, which is up to an hour old), the price undercuts that auction instead, raising it by at most 50 % (`maxRaisePercent` in the saved settings). On by default. |
| **Priced only** (on the bag list, since 1.14.0) | Hide bag items the app has no price for. |

Without an app price the suggestion is an undercut of the cheapest auction;
with no auctions either, type the price yourself.

When it loads, the addon prints in chat its version and settings, when the
app exported the prices (and how long ago, with a warning past one day), how
many items have a price per market, this realm's server type and how it was
found, and the app's home market. Opening the auction house prints which
market's prices are used.

## Selling a flip at its resale price

Every flip on the app's buy list (the clear flips, and the ones you add from
Opportunities or its Budget picker) comes with the **resale price** the app
calculated ("Resell at"). That price follows the item to the Price Broker
tab:

- When you buy in the Broker Buy tab the resale price is kept with the
  purchase, so it is still there after the app drops the entry from the buy
  list (for 14 days, `flipPriceDays` in the saved settings).
- Items still on the buy list use the price of the list.

Select such an item in the Price Broker tab: the line under its name shows
"Flip: resell at ...", and you choose the price to post at:

- **Flip price** button: fills in the flip's resale price for this post.
- **Price: Flip** at the top: flips always get their resale price (never
  below the cheapest auction when "Never below cheapest" is on); other items
  get the Smart price.
- **Price: Smart / App / Undercut** work as before; **Suggested** puts the
  price of the chosen mode back.

## Broker Buy

```
+------------------------------+--------------------------------------------+
| Buy list: PvE Horde (2)      | Linen Cloth                       Refresh  |
| Your buy list             1  | Pay at most 9s each · up to 30 · resell 12s|
| ---------------------------- | Listed at or under the limit: 22 units ... |
|   Wool Cloth      <= 20s     | Units [22]  [Buy]                          |
| Flips found by the app    1  | [Confirm 22 for 1g 85s 90c]  [Cancel]      |
| ---------------------------- |                                            |
|   Linen Cloth     <= 9s      | What the app knows (PvE Horde, 35 min old) |
|                              | Cheapest listed: 8s 50c · units listed: 340|
|                              | Usual sale price: 10s · floor: 8s · max 15s|
|                              | Sells within 2 h: 12s · 8 h: 10s · 24 h: 9s|
|                              | Sales per hour: 12.50 · confidence: A      |
|                              | This entry (flip found by the app)         |
|                              | Pay at most: 9s · target resale: 12s · ... |
+------------------------------+--------------------------------------------+
```

The list has a section per kind of entry, each under its title: **Your buy
list** (what you added in the app; it stays until you remove it there),
**Craft materials** and **Flips found by the app** (the clear flips of the
last download; they change with every download). Craft materials show only
on the characters chosen in the app (Crafting page, **Buy list for**; none
chosen = every character); on the others the load message counts them.

The card under the buttons shows **what the app knows** about the selected
item: boxes with the cheapest listing (green when it is at or under your
limit, orange when above), the units listed at its last download, the usual
sale price, the sales per hour (green fast, yellow, orange slow) and the
confidence (A green, B, C orange); a price bar from the floor to the maximum
with coloured marks for the usual price, your limit, the cheapest listing
and the resale price; the prices that sell within 2, 8 and 24 hours; then
the entry itself: the most to pay, the target resale price, the profit per
unit after the cut (green or red) and the units still wanted.

**"Not listed" on an item you added yourself** usually means the cheap
listing you added it for was sold or has expired: your own entries are not
removed when that happens. The info box says so ("The app did not see it at
or under your limit at its last download either"); remove the entry in the
app (Portfolio, Buy list) when you no longer want it. For gear with a random
suffix the tab also says when other variants of the item are listed but not
yours.

How items get here: in the app, **Add to the buy list...** (Opportunities,
Item, Lists) saves the item with its price limit; the app writes it into
`AddOns\PriceBrokerForever_Data\Data.lua` with the prices after each
download. The game reads that file only when it loads the UI, so type
`/reload` (or log in again) and the item shows in this tab, under the market
it was added for.

Click an item of the list: the auction house is searched and the units
listed at or under the limit are counted. The search goes by item ID first;
when that finds nothing (gear with a random suffix, like "of the Bandit",
has other item keys) the item is looked up by name and its variants listed
are searched (the entry's own suffix first, up to 12 variants), keeping the
listings of the entry's suffix. Each
step has a time limit, so the tab never stays on "Searching...": it says
"Not listed in this auction house right now" or "The auction house did not
answer" (click Refresh).

* **Stackable goods (commodities)**: **Buy** asks the game for the real
  price of that many units; **Confirm** buys them, and only when that price
  is at most the limit (otherwise the purchase is cancelled and you are told
  why).
* **Other items (gear, recipes...)**: **Buy** picks the cheapest listing at
  or under the limit; **Buy out** buys it. Click Buy again for the next one.

Buy stays grey while searching, when nothing is listed, or when every
listing costs more than the limit (the tab says which). Every purchase is
logged for the app.

### Tabs next to other addons

The two tabs go after the right-most tab of the row (the game's or another
addon's, like Auctionator or TSM). When the row is full and ours would stick
out of the window, they go on a second row, under Buy / Sell / Auctions.
Our pages are opaque and drawn above other addons' pages, and clicking
another addon's tab closes ours, so two pages never mix.

Chat commands: `/pbf` shows whether the app's prices are loaded and how old
they are; `/pbf crafting` shows the recipes and vendor prices recorded; `/pbf inventory` reads your bags now and says how many items it
found for the app (the same line is printed a few seconds after login);
`/pbf reset` puts the settings back to their defaults.

## Crafting data for the app

The app's **Crafting** page shows which recipes pay at the current prices.
Price Broker Forever records what it needs while you play:

* **Recipes**: when you open a profession window, every recipe of that
  profession (learned or not), what it makes and its required reagents,
  and which recipes this character learned. Each profession of each character
  is read once per game session (since version 1.7.1): the first time you
  open it after logging in or `/reload`. Opening it again in the same session
  does not read it again. After learning new recipes, type `/pbf crafting`
  with the profession window open to read it again at once, or wait for the
  next session. Recipes of another player's profession link are kept, but not
  as learned.
* **Vendor prices**: when you talk to a vendor, what it asks for one unit of
  each item it sells without limit for gold.
* **Item details**: vendor sell price, quality, item level, class and bind
  type of the recipe items and reagents.

The chat prints how many recipes were recorded. `/pbf crafting` shows what is
recorded. The app's craft list sends its auction house reagents to **Broker
Buy** (marked *(craft)*, with the units still to buy: what you bought there
since the list last changed is subtracted), and its vendor reagents are named
in chat when you talk to a vendor that sells them. **Send to addon** on the
app's Crafting page also sends what to craft: when you open a profession
window, the chat prints the recipes of the list for that profession and how
many times to craft each (`/pbf crafting` prints the whole list).

## Never sell a craft below its cost (since 1.18.0)

Price Broker Forever never suggests selling an item you craft for less than
what it cost to make plus the auction house costs:

    floor = (cost x (1 + margin) + deposit of one unit) / (1 - auction house cut)

* **Cost when you crafted it.** Every craft is recorded (the game's crafting
  result: item and units made, multicraft included) with the price of the
  recipe's reagents at that moment: what you paid for them in **Broker Buy**
  in the last 30 days, else the app's material price, else the vendor price
  seen in the game. Farmed reagents count at their market price (what you
  could have sold them for). The cost of an item is the average of your crafts
  of the last 30 days, for every character of the account (mailing the item
  to another character keeps it). The recipe must have been recorded once
  (open the profession window).
* **Else today's material cost**, sent by the app, for items with no recorded
  craft (made before this version, or given to you) that one of your
  characters can craft.

When the suggested price is below the floor it is raised to it, and the
reason line says so. When the floor is above the cheapest other auction,
Price Broker suggests **Wait** (no price) instead, since your item would sit
behind cheaper ones. You can always type a price yourself. The rules (on/off,
which cost, days, minimum profit, deposit, Wait) are in the app: **Settings >
Crafting**. `/pbf craftfloor` shows what is recorded, `/pbf craftfloor off`
switches the floor off in this addon. The crafts are saved in
`PriceBrokerForeverDB.craftCosts[itemID]` (`at`, `units`, `cost` per unit,
`recipe`; the last 50 per item).

Since 1.19.0 the item card shows it: **Craft cost (when crafted)** or **Craft
cost (today's mats)** is the cost per unit, and **Break-even (+ AH costs)** is
the floor above, the lowest price the add-on will suggest. When the break-even
is above the app's floor, the **Floor** line becomes **Floor (your craft
cost)** in orange. Items you do not craft show neither line. **Max (rarely
sells above)** is the ceiling: this item has almost never sold above it in your
auction house.

## Selling results in the app

Since version 1.8.0 every post made in the Price Broker tab also records the
cheapest auction of the other sellers at that moment (read from the search the
tab makes when you select the item; your own auctions are left out). The
Auction Forever app pairs each post with its mailbox result (sold, expired or
cancelled, read by Auction Forever Scanner) and shows on **My auctions >
Selling results** how many items you posted, the deposits paid, recovered and
lost, the auction house cut, the gold earned and the extra margin over the
cheapest auction you got by selling at the app's prices. Wait until the
auction list has loaded before you press Post, or the post has no cheapest
price to compare with.

## Gold ledger (since 1.11.0)

Every time the gold of a character changes, Price Broker Forever writes one
row with what caused it, for the app's **Gold** page: loot (split into mobs,
objects such as chests, and containers such as lockboxes), quest rewards,
vendor sales and purchases, buybacks, repairs, auction sales (split into the
sale price, the auction house cut and the deposit returned), auction
deposits, auction purchases, outbid refunds, mail (gold sent and received,
postage, cash on delivery), trade, flights, training, the guild bank, the
barber, transmogrification and talent resets. Vendor and auction trades also
keep the item and units, and every row the zone. How a change is linked to
its cause is explained in the app (Formulas & methodology, section 17).

`/pbf gold` prints the gold earned and spent this session, by source. The
rows are saved as a variable of their own, `PriceBrokerForeverGold`, in the
same SavedVariables file (so `/pbf reset` never touches them), packed 200 per
string so the file stays small. The app reads them at /reload or logout and
keeps its own copy; the game's file drops rows older than the app's Settings
> Gold limits (sent with the prices).

The game already answers 0 gold during logout, so since 1.13.1 the logout row
keeps the gold of the last change (1.11.0-1.13.0 saved 0 there; the app
repairs those rows when it reads them).

## TradeSkillMaster posts at the app's prices (since 1.17.0)

TradeSkillMaster (TSM) has no way for another addon to add a price source of
its own. It only reads prices from a few addons it knows, by calling a
function with a fixed name. One of them is Oribos Exchange, so the small
addon **OribosExchange** in this repository (`addon/OribosExchange`, the
"TSM bridge") has that name and that function, and answers with Price
Broker Forever's prices. It is not the real Oribos Exchange addon.

TSM then has two price sources for every item the app prices:

| TSM source | Value |
|---|---|
| `OERealm` | the app's recommended price, the same one the sell tab starts from ("Sell within" and the app's objective, without undercutting) |
| `OERegion` | the app's floor price (the lowest price worth posting at) |

Use them in a TSM Auctioning operation, for example:

- Normal price: `first(OERealm, DBMarket)`
- Minimum price: `OERegion`
- Maximum price: `OERealm * 1.5`

TSM does its own undercutting between the minimum and maximum price.

Install: the app's **Install / update Price Broker Forever** button installs
the bridge too (Settings, "Also install the TSM bridge", on by default). The
bridge needs Price Broker Forever (it does not load without it) and prints
one line in chat at login.

Things to know:

- TSM keeps every price it reads until the next `/reload`, so the bridge
  uses the market of **your own faction** (server type from the app, as the
  sell tab), not the one of the auctioneer you stand at. `/pbf tsm pve_neutral`
  (any market key) chooses another one, `/pbf tsm auto` goes back.
- `/pbf tsm off` gives TSM no prices (`/pbf tsm on` again); `/pbf tsm` shows
  what TSM gets. Type `/reload` after a change.
- Nothing of TSM is read, copied or changed: only the global function
  `OEMarketInfo` that TSM itself calls. A TSM update that drops Oribos
  Exchange support would stop the bridge.

## Where the data is

There are two separate files, so neither side can overwrite the other:

| | Written by | Holds |
| --- | --- | --- |
| `WTF\Account\<ACCOUNT>\SavedVariables\PriceBrokerForever.lua` (`PriceBrokerForeverDB`) | WoW, for this addon | the settings above, the recipes, learned recipes, vendor prices and item details seen in the game (`recipes`, `known`, `vendorPrices`, `items`, see Crafting data above), the last price per item, the log of your last 500 posts (time, item, quantity, price, duration, deposit, market, suggested price and, since version 1.8.0, what the auction house showed at that moment: the cheapest unit price of the other sellers `lowest`, their units `others`, whether the search had answered `ahState`, the app price `appPrice`, `sellWithin` and `priceMode`), the log of your last 500 purchases in Broker Buy (`buyLog`) and what each character holds (`inventory`, by "Name-Realm": bags at every bag change and logout, the bank while it is open, the mailbox while it is open; soulbound items left out; a reading with no item at all, as while logging out, is ignored so the last one is kept) |
| same file, `PriceBrokerForeverDB.trainerRecipes` | WoW, for the app (since 1.13.0) | per profession and recipe name the trainer's cost, required skill, time and trainer name, recorded when you talk to a profession trainer |
| same file, `PriceBrokerForeverGold` | WoW, for this addon (since 1.11.0) | the gold ledger: per "Name-Realm" the realm, faction, class, level, gold, and every change of gold as rows `seq;time;source;amount;balance;itemID;count;zone;detail` |
| `Interface\AddOns\PriceBrokerForever_Data\Data.lua` (`PriceBrokerForever_AppData`) | the desktop app | the recommended prices, per market, the buy list, the gold ledger settings (`ledger`) and the crafting floor rules and today's crafting costs (`craftFloor`) |

WoW addons cannot read files while the game runs; WoW loads both files when
you log in or type `/reload`, and writes the SavedVariables file when you log
out or type `/reload`. That is why the app writes its prices as a tiny addon
of their own, `PriceBrokerForever_Data`, which Price Broker Forever lists as an
optional dependency. The app only **reads** the SavedVariables file (every 5
minutes, when it changed): your posts and their mailbox results correct the
app's sell chances, your purchases give the cost of your stock, and the
inventory feeds the Portfolio page. It never writes it, and installing a new
version of Price Broker Forever never deletes the prices.

`Data.lua` layout (`formatVersion = 1`):

```lua
PriceBrokerForever_AppData = {
  formatVersion = 1, generatedAt = <unix time>, region = "eu",
  homeMarket = "pve_horde",                 -- the app's "My auction house"
  realms = { ["Realm"] = "pve" },           -- realm -> server type
  suffixes = { [12722] = "of the Bear" },   -- bonus ID -> random suffix
  fields = { "p2", "p8", "p24", "floor", "p50", "max", "grade", "vel", "stack", "minNow",
             "l2", "l8", "l24", "when", "waitH", "at", "gain", "then", "unsold", "expired",
             "cancelled", "sold", "p25", "rec", "recL", "c2", "c8", "c24", "why", "up",
             "mine", "d8", "d24", "res" },
  objective = "chance",                     -- or "gold per hour" / "balanced"
  timingHours = 8,                          -- the price the "when" advice is about
  markets = {
    ["pve_horde"] = { name = "PvE Horde", dataAt = <unix time>,
      items = { [2589] = { 1200, 1000, 900, 800, 1000, 1500, "A", 12.5, 20, 950 } },
      variants = { [15000] = { ["of the Bear"] = { ... } } } },
  },
  shopping = {                              -- the buy list (Broker Buy)
    { market = "pve_horde", itemID = 2589, suffix = "", maxPrice = 900, units = 30,
      resell = 1200, name = "Linen Cloth", source = "flip" },   -- or "list"
    { market = "pve_horde", itemID = 2589, suffix = "", maxPrice = 105, units = 40,
      name = "Linen Cloth", source = "craft", since = <unix time>,
      chars = { "Name-Realm" } },           -- craft list reagent (chars: only these, 1.12.0+)
  },
  craftVendor = {                           -- craft list reagents to buy from vendors
    { market = "pve_horde", itemID = 2320, units = 6, price = 10, name = "Coarse Thread" },
  },
  craftList = {                             -- what to craft (app's craft list)
    { market = "pve_horde", recipeID = 2963, crafts = 4, itemID = 2996,
      name = "Bolt of Linen Cloth", profession = "Tailoring" },
  },
}
```

Prices are copper per unit. `p2` / `p8` / `p24`: sell within 2 / 8 / 24 h with
80 % chance; `floor`: cheapest sensible price; `p50`: usual sale price;
`max`: recommended maximum; `grade`: confidence A / B / C; `vel`: units sold
per hour; `stack`: usual stack; `minNow`: lowest price at the last download;
`l2` / `l8` / `l24`: listing time (hours) recommended for each price; `when`:
sell `now`, wait (`later` today, some `days`, or `queue`: too many units under
the min price) or `stuck` (sell now at the 2 h price: your last auctions came
back unsold), for the `timingHours` price; `waitH` / `at`: how long and until
when to wait; `gain` / `then`: expected price change and price then; `unsold`:
your auctions back unsold in a row since the last sale; `expired` /
`cancelled` / `sold`: your mailbox results of the item. Trailing missing
values are left out of an item's list. The detail panel shows the advice under
the prices ("Sell now", "Wait 6 h, until 18:00: about +7 %", ...) and your
results of the item. Since 1.10.0: `floor` is the lowest price worth posting
at (reserve price), `p25` the min price of recent sales, `rec` / `recL` the
recommended price and its listing hours, `c2` / `c8` / `c24` its chances,
`why` the reason when the app says wait, `up` = 1 when the price follows a
dearer market, `mine` your own units listed, `d8` / `d24` the usual units sold
in 8 / 24 h and `res` the reserve price.
See the app's **Formulas & methodology** page (or `downloader/docs/methodology.md`)
for how they are computed.

## Tests

From the repository root (needs `pip install lupa`):

```
python -m unittest discover -s addon/tests
```

They run the addon's Lua against a fake WoW API (`addon/tests/broker_mock.lua`).
Nothing has been tried in the real game yet: the tab, the posting and the
game's confirmation dialog follow Blizzard's auction house code of WoW:
Forever (Interface 16001) but need a first check in game.
