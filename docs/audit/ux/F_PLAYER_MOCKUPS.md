# 10G.2-F Player UX: mockups for review

**Status:** proposal, 16-12-2026. Mockups only; no Lua is changed until the Product Owner approves them (doc 27 §17.9, doc 29 §3).
**Source:** `f_player_mockups.html` (rendered to the PNGs below). Layout proposals with illustrative values, not game screenshots.

| File | Shows |
|---|---|
| `f01_sell_player.png` | Sell tab, everyday play: chip row, scanner strip, list, decision line with its reason, "Post will send" box, Post, collapsed market evidence |
| `f02_sell_evidence_warnings.png` | Market evidence expanded (live / estimated / not recorded tags), your-price override, warnings next to Post, WAIT |
| `f03_buy_player.png` | Buy tab before a purchase: budget, decision with limits, live listings, "Ask price" |
| `f04_quote_confirm.png` | Quote and Confirm: within limit (checks as rows, countdown), price changed, over limit, gear buy-out, waiting for the game's answer |
| `f05_stale_quote.png` | Stale quote: about to expire, expired (Confirm off, "Ask price again"), refusal at Confirm |
| `f06_unknown_purchase.png` | UNKNOWN purchase: check list, "It arrived" / "It did not arrive", confirmation step, resolved + Send to the app |
| `f07_scanner_strip_states.png` | Scanner strip: sent, saved not sent, scanning, waiting for the server, cooldown, scanner not enabled |
| `f08_scanner_incomplete.png` | Incomplete scan: stopped (AH closed), failed (no server answer), finished with gaps; Scanner window for players without Price Broker |

Basic and advanced Settings are delivery E (`SettingsUI.lua`, its own mockups). The Sell tab keeps its gear as quick settings; both write the same settings.

## Principles applied

1. **Decision first.** Each item opens on one verb (SELL, WAIT, YOUR PRICE, NO PRICE, BUY, UNKNOWN) and one reason.
2. **Recommendation apart from what is sent.** "Post will send" / the quote box show the exact quantity, unit price, total, duration, deposit and net, always visible before the protected click.
3. **Evidence on demand.** Current auctions, app prices and own history sit under "Market evidence"; nothing that changes what Post or Confirm sends is hidden there.
4. **Observed / estimated / not recorded** are tagged everywhere.
5. **No nudge.** A typed price is "Your price" (neutral colour), never an error; "Use app price" is a plain button.
6. **Every protected action stays one player click** (Post, Ask price, Confirm, Buy out). Resolving an UNKNOWN purchase is a deliberate two-step player answer.

## What does not change

Pricing modes and rules, WAIT and override semantics, the craft-cost floor, the 30 s quote limit and its check inside `Buy:Confirm`, the 60 s in-flight wait, one purchase in flight, counting at Confirm, UNKNOWN never becoming "failed" by itself, `/pbf buy bought|failed` (kept as an alias), the scan file format and the app import. Golden tests will prove posting and buying behaviour unchanged.

## Changes visible to the player

* Sell: settings box replaced by a chip row; card, tiles and auctions list move under "Market evidence"; warnings become banners next to Post.
* Buy: the first button is renamed **Ask price** (same call, it only asks the game for a quote); checks shown as ✓/✖ rows; quote countdown (display only); guard messages as banners.
* UNKNOWN: buttons replace the slash command (shown only after the 60 s wait); the answer is recorded as the player's.
* Scanner: one-line strip with a state dot and the one helpful action; incomplete scans say what was saved and what the app keeps using; the house switch moves to Settings (E).

## Facts checked in the code

* `Buy.QUOTE_MAX_AGE = 30`, `Buy.INFLIGHT_WAIT = 60` (`Buy.lua`).
* The craft-cost floor changes the suggestion; it does not block a typed price (`UI.PostBlocker`).
* Only scans with status `complete` keep their rows; `aborted` and `failed` keep a summary; complete scans store `expected`, `holes`, `missingInfoCount` (`Scanner.lua`).
* The bag count before a purchase is not recorded today; F-06 shows it only where available, else "not recorded".
