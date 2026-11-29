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

1. Double-click `AuctionForever.exe`. It creates `config.json` next to itself
   and opens it in Notepad.
2. Paste your `client_id` and `client_secret`, pick your `region`
   (`eu`, `us`, `kr` or `tw`) and save.
3. Right-click the gold coin icon in the tray → **Reload settings**.

Tray menu: **Download now**, **Open data folder**, **Edit settings**,
**Reload settings**, **Open log**, **Quit**. The first line shows the result
of the last download. Tip: to start it with Windows, press `Win + R`, type
`shell:startup` and put a shortcut to the .exe there.

## Settings (`config.json`)

| Setting | Meaning | Default |
| --- | --- | --- |
| `client_id`, `client_secret` | Battle.net API credentials | empty |
| `region` | `eu`, `us`, `kr` or `tw` | `eu` |
| `interval_minutes` | Minutes between downloads | `15` |
| `rulesets` | `pve`, `pvp`, `rp`, `rp_pvp`: `true` to download | PvE and PvP |
| `factions` | `alliance`, `horde`, `neutral`: `true` to download | all |
| `data_dir` | Where data is saved | `data` (next to the .exe) |
| `keep_snapshots_days` | Delete raw snapshots older than this (0 = never) | `3` |
| `addon_export_path` | Optional extra path for the Lua file (for the future addon) | empty |

Note: the community reports that all rulesets of a region share the same
auction houses. The app downloads each house only once even if several
selected rulesets list it.

## What gets saved

```
data/
  snapshots/eu/2026-11-29/1145_house_110.json.gz   full raw data, one file per house per run
  latest/eu_prices.json                            per item: lowest price, total quantity, auction count
  latest/AuctionForeverData.lua                    the same summary as a Lua table for the addon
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
}
```

WoW addons cannot read files from your disk while the game runs; they can
only load `.lua` files inside their own addon folder when you log in or
`/reload`. That is why the app writes this Lua file. Later the addon can ship
an empty `Data.lua`, and `addon_export_path` will point at it.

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
