# Price Broker Forever

A WoW: Forever addon that adds a **Price Broker** tab to the auction house
window, next to Buy, Sell and Auctions. It helps you sell what is in your bags
at the prices the Auction Forever desktop app recommends.

```
+---------------------------------------------------------------------------+
| Market [PvE Horde (auto)]  Sell within [2 h][8 h][24 h]  Duration [Auto]..|
| Price [Smart][App][Undercut]  Undercut % [0]  [x] Never below floor  ...  |
+--------------------------+------------------------------------------------+
| Your bags        Rescan  | [icon] Linen Cloth          In your bags: 27   |
| - Trade Goods         2  | App prices to sell with 80 % chance (PvE Horde)|
|   Linen Cloth x27  10s   |  2 h: 12s   8 h: 10s   24 h: 9s                |
|   Wool Cloth x4    30s   |  floor 8s  usual 10s  confidence A  12.5 sold/h|
| - Weapon              1  | Current auctions                     Refresh   |
|   Old Sword     no price |  9s 50c   40   1 h   Bob                       |
|                          |  9s 90c   10   ...   You                       |
|                          | Quantity [27] [Max]  Unit price [0]g [9]s [49]c|
|                          | Suggested: the cheapest auction is below the   |
|                          | app price: undercut it.                        |
|                          | Duration 8 h  total ...  deposit ...           |
|                          |              [Last price] [Suggested] [ Post ] |
+--------------------------+------------------------------------------------+
```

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

Click a row of the current auctions to undercut that auction. **Suggested**
puts the suggested price back, **Last price** the price you used last time
for that item.

## The settings at the top

| Setting | What it does |
| --- | --- |
| **Market** | Which prices to use. *Auto* = this realm's server type (learnt by the app from the Auction Forever Scanner's scans; otherwise the server type of the app's "My auction house") and the auctioneer's faction (goblin auctioneers = Neutral). Click to pick another market. |
| **Sell within** | Use the app's price that sells within 2, 8 or 24 hours with an 80 % chance. |
| **Duration** | Auction duration. *Auto* = the shortest one that covers "Sell within". |
| **Price** | *Smart*: the app's price, but undercut the cheapest other auction when it is cheaper. *App*: always the app's price. *Undercut*: always undercut the cheapest other auction. Your own auctions are never undercut. |
| **Undercut %** | How much cheaper than the cheapest auction (0 = by the smallest step, 1 copper or 1 silver). |
| **Never below floor** | The suggested price is never under the app's floor price (the 25th percentile of real sales). |
| **Only items with app price** | Hide bag items the app has no price for. |

Without an app price the suggestion is an undercut of the cheapest auction;
with no auctions either, type the price yourself.

When it loads, the addon prints in chat its version and settings, when the
app exported the prices (and how long ago, with a warning past one day), how
many items have a price per market, this realm's server type and how it was
found, and the app's home market. Opening the auction house prints which
market's prices are used.

Chat commands: `/pbf` shows whether the app's prices are loaded and how old
they are; `/pbf reset` puts the settings back to their defaults.

## Where the data is

There are two separate files, so neither side can overwrite the other:

| | Written by | Holds |
| --- | --- | --- |
| `WTF\Account\<ACCOUNT>\SavedVariables\PriceBrokerForever.lua` (`PriceBrokerForeverDB`) | WoW, for this addon | the settings above, the last price per item, the log of your last 500 posts (time, item, quantity, price, duration, market, suggested price) |
| `Interface\AddOns\PriceBrokerForever_Data\Data.lua` (`PriceBrokerForever_AppData`) | the desktop app | the recommended prices, per market |

WoW addons cannot read files while the game runs; WoW loads both files when
you log in or type `/reload`. That is why the app writes its prices as a tiny
addon of their own, `PriceBrokerForever_Data`, which Price Broker Forever lists
as an optional dependency. The app never opens the SavedVariables file, and
installing a new version of Price Broker Forever never deletes the prices.

`Data.lua` layout (`formatVersion = 1`):

```lua
PriceBrokerForever_AppData = {
  formatVersion = 1, generatedAt = <unix time>, region = "eu",
  homeMarket = "pve_horde",                 -- the app's "My auction house"
  realms = { ["Realm"] = "pve" },           -- realm -> server type
  suffixes = { [12722] = "of the Bear" },   -- bonus ID -> random suffix
  fields = { "p2", "p8", "p24", "floor", "p50", "max", "grade", "vel", "stack", "minNow" },
  markets = {
    ["pve_horde"] = { name = "PvE Horde", dataAt = <unix time>,
      items = { [2589] = { 1200, 1000, 900, 800, 1000, 1500, "A", 12.5, 20, 950 } },
      variants = { [15000] = { ["of the Bear"] = { ... } } } },
  },
}
```

Prices are copper per unit. `p2` / `p8` / `p24`: sell within 2 / 8 / 24 h with
80 % chance; `floor`: cheapest sensible price; `p50`: usual sale price;
`max`: recommended maximum; `grade`: confidence A / B / C; `vel`: units sold
per hour; `stack`: usual stack; `minNow`: lowest price at the last download.
See `docs/price-analysis.md` for how they are computed.

## Tests

From the repository root (needs `pip install lupa`):

```
python -m unittest discover -s addon/tests
```

They run the addon's Lua against a fake WoW API (`addon/tests/broker_mock.lua`).
Nothing has been tried in the real game yet: the tab, the posting and the
game's confirmation dialog follow Blizzard's auction house code of WoW:
Forever (Interface 16001) but need a first check in game.
