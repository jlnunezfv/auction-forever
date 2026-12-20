# Price Broker Forever

A WoW: Forever addon that adds two tabs to the auction house window, next to
Buy, Sell and Auctions:

* **Price Broker** helps you sell what is in your bags at the prices the
  Auction Forever desktop app recommends;
* **Broker Buy** shows the app's buy list (clear flips, the items you
  added in the app and the reagents of your craft list) and buys them only
  at or under their price limit.

**Automatic flips are locked for now** (report 45 §18, product owner
decision of 20 Dec 2026): the app no longer sends them, and an automatic entry
of an older Data.lua still loaded shows **LOCKED** and cannot be asked for
(Ask price) or confirmed, whatever its data age. A Data.lua cannot lift the
lock (Buy.AUTO_FLIPS_LOCKED). Your own entries, the flips you add yourself in
the app and the craft materials are bought as before.

It also records the recipes of the professions you open and the prices of
the vendors you visit, for the app's Crafting page (see Crafting data for the
app below), and saves what your characters hold (bags, bank, mail) and what you buy,
so the app's Portfolio page can show what your stock is worth and what you
made.

```
+---------------------------------------------------------------------------+
| [Settings] Smart, 8 h, duration Auto          PvE Horde (auto) · prices 24 min old |
| Full scan: 14 min ago (Horde) · next in 1 min  [Scan now] [Send to the app (reloads the game UI)] |
+--------------------------+------------------------------------------------+
| Your bags  [x]Priced only [Rescan] | [icon] Linen Cloth          [Details] |
|--------------------------|        In your bags: 27                       |
| - Sell queue (from the app) 3 items | SELL 27 at 9s 40c · 62 % in 8 h (measured on market data) · ~241g after the cut |
|   1. Wool Cloth  x4  30s | Why: the cheapest auction is below the app price |
|   2. Not In Bags  not in bags | Current auctions  50 on sale     [Refresh] |
|   3. Linen Cloth x27 10s | Unit price   Quantity  Time left  Seller       |
| + Other bag items 3 items|  9s 50c          40    1 h        Bob          |
|                          |  (as many rows as fit; scroll for the rest)    |
|                          |------------------------------------------------|
|                          | Quantity [27][Max]  Unit price [0]g [9]s [49]c  [      ] |
|                          | Use [Suggested][Last price][Flip price] [8 h (auto)] [ Post ] |
|                          | Duration 8 h · total ... · deposit ...         |
+--------------------------+------------------------------------------------+
```

### Redesign (since 2.0.0)

* **Sell queue.** The items you add with *Add to sell queue* in the app reach
  the addon in order (Data.lua `sellQueue`: market, itemID, suffix, units,
  price, added). The list starts with the queue, the rest of your bags folded
  under *Other bag items*; the first item of the queue opens by itself and,
  after each **Post**, the next one opens (turn it off with `autoNext = false`
  in the saved settings). An entry with units posts those units, an entry with
  a price posts at it. An entry is done once its units were posted after the
  app added it (read from the post log; the app takes it off at its next
  export). Without a queue the list starts with *Best to sell now*: the five
  items with the most gold expected (app price x units), leaving out the ones
  the app says to wait for, with the rest of the bags open under them.
* **Settings behind the gear.** The top bar shows the settings in a few words
  ("Smart, 8 h, duration Auto"); **Settings** opens them under the bar.
  Market, price mode, undercut and sell within are kept for each character.
* **One decision line and one Why line.** SELL (green) or WAIT (orange), how
  many, the price, the chance to sell within the "Sell within" time and the
  gold after the auction house cut (5 %, 15 % in the neutral house); under it,
  why this price. Hover them for the app's numbers; **Details** shows the full
  card (the 2 / 8 / 24 h prices, usual price, sales per hour, confidence,
  floor, maximum, craft cost and your auctions).
* **Scanner strip.** With Auction Forever Scanner enabled, its window no longer
  opens: the strip under the bar says when the last full scan was and when
  the next one is possible, with **Scan now** and **Send to the app (reloads
  the game UI)**. After a scan it says "Scan saved. Send it to the app now?".
  The scanner's auction house (normally found by itself) is set in Settings.
  `/afs` still opens the scanner's own window.
* **Broker Buy** shows the budget of the app's budget picker at the top
  ("Budget left today: 1,240g of 5,000g", what Broker Buy bought since
  midnight taken off) and the profit expected from what is left to buy; the
  list says *Not listed*, *Above your limit* or *Bought 30/30*; after a
  purchase that completes an entry, the next item opens by itself.
* **One load line**, the same shape for every addon of Auction Forever:
  "Price Broker Forever v2.1.0 loaded - prices 24 min old (PvE Horde) - sell
  queue 12 items - buy list 3 - Smart, 8 h, duration Auto - /pbf for details".
  `/pbf` prints the details (app data, markets, crafting, TSM, gold ledger).

### Every Wait has a time (since 2.1.0)

* **WAIT says how long and until when.** "WAIT  Wait about 3 h, until 14:00:
  the app's floor is above the cheapest auction". When the app's floor (or
  your crafting cost + AH costs) is above the cheapest auction, the addon
  counts the other sellers' units listed under it in the live search and
  divides them by the app's sales per hour (else a usual day of sales / 24).
  The Why line gives the numbers ("9,000 units are listed under 47c; buyers
  take about 3,000 an hour"). Without live auctions it uses the app's own
  time; when nothing can be counted it says to look again in the app's
  *Wait when the time cannot be counted* (Settings > Duration and timing, 6 h).
  A wait is shown at most *Waiting for cheaper units: at most* (72 h) long.
* **The app's "too many units under the min price" wait** is counted again
  from the live auctions; when none of them is under the floor any more, the
  advice turns to Sell now. Before 2.1.0 a wait of this kind without a time
  turned into "Sell now" by mistake.
* **The bag list price** is the same price the tab fills in first (the app's
  price for *Sell within*, or its recommended price): white = the app's
  price; orange = the app's price, but the app advises to wait; grey = the
  app has only the usual sale price (no price sells in time above its floor).
  Hover a row: one line says which. The live auctions can still change the
  price in the tab (undercut, floor, Wait).
* **"Type a price"** on the Post button means the price field is empty on
  purpose: the addon advises to Wait (the floor is above an auction on sale
  now). With no auctions on sale at all the field is always filled (the app
  price, or the floor when it is higher).

### Gear by item and suffix (since 2.2.0)

Weapons, armour and items with a random suffix ("of the Gorilla", "of Fire
Protection") get their own plan from the app (Formulas & methodology,
section 21): a price per item + suffix (just under the cheapest auction of
the same suffix, never above the P75 of its sales, never following a dump,
a step lower after two of your auctions came back unsold) and its chance to
sell in a 2, 8 and 24 h listing. In Smart and App mode Price Broker adds the
game's real deposit of each listing time, picks the listing time with the
most expected gold (chance x price after the cut - chance of no sale x
deposit; Duration Auto uses it) and shows it in the reason line. When
selling the piece to a vendor or disenchanting it is worth more, the price is
left empty with "Sell it to a vendor" / "Disenchant it" and the numbers:
type a price to post anyway. Settings of the app: Price algorithm, "Gear:
item + suffix".

### Materials: post under the wall (since 2.3.0)

In Smart mode a commodity is no longer always posted 1c under the cheapest
auction. Price Broker looks at the first 10 price levels of the other
sellers; when the units before the biggest level (the wall) are few (at most
a quarter of what the market buys in a day) it posts just under the wall,
never above the P75 of the sales. Duration Auto takes the shortest listing
time that covers the expected wait, and the reason line warns when you post
more than the market buys in that time. App: Formulas & methodology section
22; Settings > Price algorithm, "Live order book".

### A/B test of the new rules (since 2.4.0)

For two weeks the app draws half of your items at random into an "old" arm
(field abOld): Price Broker prices them the old way, just under the cheapest
auction, without the gear plan or the wall, so the app can compare the net
gold per post of both ways with your own posts (app: Checks of the method,
"A/B test of the new sell rules"; Settings > Price algorithm to change or
stop it).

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
you used last time for that item and **Flip price** the original target
of a flip (its resale price when you bought it; your choice, see below).

## The settings (Settings button at the top)

| Setting | What it does |
| --- | --- |
| **Market** | Which prices to use. *Auto* = this realm's server type (learnt by the app from the Auction Forever Scanner's scans; otherwise the server type of the app's "My auction house") and the auctioneer's faction (goblin auctioneers = Neutral). Click to pick another market. |
| **Sell within** | Use the app's price for selling within 2, 8 or 24 hours (its model aims at an 80 % chance; a chance is shown only where the app estimated it). |
| **Duration** | Auction duration. *Auto* = the listing time the app recommends for the price used (lowest expected cost of posting again, the app's Formulas & methodology section 13), else the shortest one that covers "Sell within". The totals line shows "(app advice)" when the app chose it. Applies to every post; to change it for one post only, use the duration button in the post box (below). |
| **Price** | *Smart*: the app's price, but undercut the cheapest other auction when it is cheaper. *App*: always the app's price. *Undercut*: always undercut the cheapest other auction. *Flip*: the flip's original target, only while the app's recent sales still support it (see "Selling a flip" below); otherwise, and for items that are not a flip, the Smart price. Your own auctions are never undercut. |
| **Undercut %** | How much cheaper than the cheapest auction (0 = by the smallest step, 1 copper or 1 silver). |
| **Never below floor** | The suggested price is never under the app's floor price (the lowest price worth posting at: the reserve price of the app). Since 1.15.0, when that floor is above the cheapest other auction no price is suggested ("Wait"): posting at it would sit behind cheaper units and hardly sell (on real data such posts almost never sold). Type a price to post anyway, or `/pbf floorwait` to go back to posting at the floor. |
| **Never below cheapest** | In every price mode, when the cheapest other auction on sale now is dearer than the suggested price (cheaper auctions sold since the app's last download, which is up to an hour old), the price undercuts that auction instead, raising it by at most 50 % (`maxRaisePercent` in the saved settings). On by default. |
| **Priced only** (on the bag list, since 1.14.0) | Hide bag items the app has no price for. |

Without an app price the suggestion is an undercut of the cheapest auction;
with no auctions either, type the price yourself.

When it loads, the addon prints one line in chat: its version, how old the
app's prices are and for which market (orange past one day), the sell queue,
the buy list and the settings. `/pbf` prints the rest: when the app exported
the prices, how many items have a price per market, this realm's server type
and how it was found, the app's home market, crafting, TSM and the gold
ledger. Opening the auction house prints which market's prices are used.

## Choosing the duration of one post (since 2.9.0)

The post box has a duration button next to **Flip price**. It shows the
duration this post will use: "8 h (auto)" = the Settings duration (with
*Auto*, the app's advice), "24 h (yours)" = the one you chose.

- **Click**: the next duration (2 h -> 8 h -> 24 h -> 2 h; reaching the Settings one shows "(auto)" again).
- **Right-click**: back to the Settings duration at once.
- Choosing another item starts again from the Settings duration.

The deposit and the totals line ("Duration 24 h (your choice)") follow it, and
so do the chances shown (a chance the app estimated for 24 h does not hold for
a 2 h auction). The decision journal records a post with another duration than
the recommended one as USER_DURATION.

## Selling a flip at its resale price

Every flip on the app's buy list (the clear flips, and the ones you add from
Opportunities or its Budget picker) comes with the **resale price** the app
calculated ("Resell at"). That price follows the item to the Price Broker
tab:

- When you buy in the Broker Buy tab the resale price is kept with the
  purchase, so it is still there after the app drops the entry from the buy
  list (for 14 days, `flipPriceDays` in the saved settings).
- Items still on the buy list use the price of the list.

That resale price is the flip's **original target**: a reference of the
investment, not by itself the price to post at now (report 45, decision 12).
The app sends with every item the evidence of its recent support check (did
the target's volume sell at that price or above in the flip's listing time,
from the scans) and when it was made. Select such an item in the Price
Broker tab: the line under its name shows "Original target of the flip: ..."
with "selling recently" (green), "not selling recently" or "cannot be
checked" (no check for the item, an older app, the app's data out of date,
or a check older than the app's setting, 6 h by default). Then you choose
the price to post at:

- **Flip price** button: fills in the original target for this post, whatever
  the check says. It is your choice: the ticket names it and the decision
  journal records it as USER_FLIP_TARGET.
- **Price: Flip** at the top: flips get their original target only while it
  is "selling recently" (never below the cheapest auction when "Never below
  cheapest" is on); otherwise the Smart price with its floor and Wait, and
  the reason says that the original target was not used and why (journal
  code FLIP_TARGET_UNSUPPORTED). Other items get the Smart price.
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
last download; they change with every download; locked for now, see above). Craft materials show only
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

Truthful display (2.6.0): the SELL line shows a chance only when the app
estimated it for that exact decision: the app's recommended price, its usual
stack (one piece for gear) and a listing at least as long as "Sell within".
Any other price, quantity or listing shows "Chance not estimated": a chance
is never carried over and no fixed 80 % is shown. Each chance says what it
rests on (the queue model at that price, measured at that price's place in
the queue on market sales, or also adjusted to your own results). Gear
figures are the history of the item + suffix (share sold within 2 / 8 / 24 h)
and do not depend on the price: they are shown as "Chance not estimated for
this price; this item + suffix sold N % within H h in its history (not a
chance at a price)", never as a chance at a price; the gear plan itself is
unchanged. Net, profit and expected gold use the cut of the market: 5 % on
faction houses, 15 % on the neutral house (values sent by the app). The id of
a created auction goes to the oldest post waiting for one, and each post
records how sure that is (`idMatch`: single, same, fifo, foreign); the app
pairs mails by id only for the sure ones. Every logged post also carries
`seq`, a post number kept in the saved file, so two posts in the same second
stay apart when the app imports them.

Measurement (2.7.0): the gold ledger writes a `resume` row when the game
comes back from a /reload (the game writes a logout at every /reload, so
the app no longer ends the session there), and `ah_open` / `ah_close` /
`mail_open` / `mail_close` rows (no gold) when the auction house and the
mailbox open and close, so the app can count their minutes.

Decision journal (2.8.0): every post made from the Price Broker tab is
written down as one decision (one string per record in
`PriceBrokerForeverDB.dj`): the recommendation as it was produced (frozen),
what you did (POST at the recommendation or OVERRIDE), whether the post call
was sent, and which app data and settings the recommendation came from. "Sent"
is never a listing seen: later execution records say confirmed (a created
auction that can only be this post), failed (an auction house error that can
only be this post) or unknown. Its id is `<install>:<session>:<seq>`: a random
id of the saved file, a new session at every login or /reload, and a number
per session (never the auction id); it is made before the post is sent and
written into the post log entry, so the app links each post to its decision. The
app imports the decisions with Import in-game and lists in its next price file
the ones it has stored (`journalAck`); only those are ever removed here (the
newest 500 stay 7 days more). At most 2,000 wait for import: the load line
warns at 75 %, and when full a post is never blocked and nothing is removed;
the decision is counted as overflow instead. The journal never changes a
price and never stops a post: any error inside it is caught and counted.
`/pbf journal` shows how many wait, overflow lines, open opportunities and
errors. `/pbf journal off` stops recording new posts only (rollback): records
already waiting are kept and still imported; `/pbf journal on` resumes.

Full decision coverage (2.10.0, Phase 0 PR 8): every item you look at in
the tab opens one opportunity (per character, market, item and suffix) that
stays the same across re-selection, search refresh, tab switch, closing and
reopening the auction house and /reload, and ends with exactly one record.
Explicit attempts: POST / OVERRIDE, VENDOR (you sold the stack at a merchant)
and DISENCHANT (the Disenchant spell sent on the one item clicked for it). An
attempt is not a disposition: a vendor sale is confirmed only when the gold of
exactly the expected amount was expected by nothing else, came while the
merchant was open and the units left the bags; a buyback reverses it only once
its gold went and the units came back, when one sale fits (each buyback its
own attempt, a sale reversed at most once); a disenchant could be confirmed
only when the cast succeeded, the clicked item left its slot and the count fell
(a bag move never confirms), but that confirmation is OFF until in-game test
J-15 passes, so every disenchant stays unknown (a cast with no clicked item, a
stale one or two items is counted as not attributable, never recorded). VENDOR
and DISENCHANT evidence is operationally unvalidated until J-12..J-16 pass. Inferred, never a choice: WAIT / NONE when
nobody acted for 6 h since the last look (or 24 h since it opened) and the
units are still in the bags (NONE when no recommendation could be given;
`timeout_changed` when units came or went meanwhile). Unknown: UNRESOLVED when
the units left the bags with no action seen (mail, bank, trade, crafting or
destroying are never called a sale), observation was interrupted (`/pbf
journal off`, or an older addon ran), another character's opportunity was
unseen for 7 days, or one was evicted from the table of open ones (400 at
most). Each record keeps the units when it opened, added, returned (units of
an attempt that failed, was not confirmed or was bought back: never new
inventory), gone with no action, and at its end, plus the recommendation as it
was shown; acting on part of them opens the rest as a child opportunity
(parent link), and each opportunity names the previous one of the same item.
VENDOR and DISENCHANT are recorded only for items looked at in the tab.
Records are version 2 (54 fields); overflow lines name the action
(`full:WAIT`, `unsupported:DISENCHANT`). `/pbf journal` shows the counts.

Diagnostics (2.5.0, read only: they never post, buy, cancel or search):
`/pbf diag` prints versions, the app data (age, markets, items), market,
settings, a pending post or purchase and every saved log against its limit;
`/pbf diag post` is a dry run of Post for the selected item (what would be
sent, or why nothing would); `/pbf trace on` keeps a ring of the last 300
auction house events and calls (Blizzard tabs and other addons included),
`/pbf events` prints it, `/pbf trace off` stops it; `/pbf mark <text>` adds a
marker to the traces.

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
  snapshotTimes = true,                     -- markets state their scan time (app with PR A0)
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
      marketSnapshotAt = <unix time>,       -- newest auction scan behind the prices (age);
                                            -- absent = unknown age, never shown as fresh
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
80 % chance as a model target, not a measured chance; `floor`: cheapest sensible price; `p50`: usual sale price;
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
in 8 / 24 h and `res` the reserve price. Since 2.6.0: `cs` says what the
chances rest on (`model`, `market`, `market+own`, or for gear `variant`,
`variant+own`, with `+default-timing` when the timing was assumed) and the top-level
`cut = { faction = 0.05, neutral = 0.15 }` is the auction house cut by market.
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
