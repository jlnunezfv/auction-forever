# 05 — In-Game Test Plan

Phase 0 audit, 13-12-2026. Addons under test: **Price Broker Forever 2.4.0**, **Auction Forever Scanner 1.8.0**, **OribosExchange bridge 1.1.0** (Interface 16001, WoW Forever, modern `C_AuctionHouse`). Source of the cases: `specialist/A5_ADDONS_IN_GAME.md` §(e), re-checked by the lead against the code.

## 1. Status

* **No in-game test has been executed.** Every row below has Status **Not executed** and an empty Actual column. They must be filled by the player during a manual session; nothing may be marked Passed without being run.
* Automated tests executed on 13-12-2026: app **450 passed** (pytest, after installing the missing libEGL for the GUI tests), addons **199 OK** (Lua mock harness), ruff clean, mypy clean (36 files), coverage 85 %. The mocks prove the Lua logic against a simulated `C_AuctionHouse`; they do **not** prove event order, server confirmations, taint, throttling, quote semantics, partial scans or SavedVariables limits (A5-30).
* Rules for every session: the player does every click; no macro, no automation, no unattended retries (A5-10 is observed, not induced); use cheap items; never test a buy above a few silver.

## 2. P0 go/no-go list (run first)

Eight cases plus B-15 (added after the review of PR 2), one short session (≈ 45 minutes), cheap items only. Total gold at risk: a few silver plus deposits of two cheap items. Do **not** run anything else from this plan before these.

| Order | Test | What it decides | Gold at risk | Needs |
|---|---|---|---|---|
| 1 | I-03 | Data.lua loads in game (no Data change ships otherwise) | none | today's export |
| 2 | I-04 | Room left in the SavedVariables constant budget (sets the Decision Journal cap) | none | Claude reads a **copy** of the file (read access to the SavedVariables folder) |
| 3 | B-01 + B-07 | One purchase is recorded correctly; the unit limit of a buy-list entry goes down after buying | ≈ 2 units of a commodity under 20 copper | the app |
| 4 | B-03 | Commodity quote above the limit: is Confirm allowed? | none (you **do not** confirm) | a commodity with 2+ price levels |
| 5 | B-05 | Price change between quote and Confirm | a few copper | a second account or a friend; otherwise "Not executed" |
| 6 | S-12 | The confirmed post is the item you selected | deposit of a cheap item | two cheap items |
| 7 | S-14 | A Blizzard-tab confirmation never posts the Price Broker item | deposits of two cheap items | two cheap items |
| 8 | B-15 | A commodity quote older than 30 s is never confirmed (2.4.1) | none (nothing is bought) | a cheap commodity |

**When to run them (update with PR 2, Price Broker 2.4.1):** part A now on 2.4.0 — I-03, I-04, S-12, S-14; part B after PR 2 is reviewed and 2.4.1 installed — B-01, B-07, B-03, B-05, B-15, each preceded by `/pbf mark <test>` and followed by `/pbf trace`. With 2.4.1, B-03 passes when Buy refuses with "Only N listed at or under your limit". A Spanish copy of these instructions is kept with the project files (`phase0/P0_pruebas_en_juego.md`).

Go/no-go rule: a **Fail** in B-03, B-05, B-07 or B-15 means "do not use Broker Buy for commodities / buy-list entries" until the fix of roadmap PR 2 is installed and the case passes; a Fail in S-12 or S-14 means "post only through one tab at a time" until fixed; a Fail in I-03 blocks any Data.lua format change. On today's version 2.4.0, **B-07 is expected to fail** (the defect A5-01 is confirmed in code); running it once with 2 cheap units shows it safely.

### 2.1 Simple instructions

Before you start: in the app press **Download API** and **Import in-game**; in game type `/reload` at the auction house; write down your gold.

**I-03 — Data loads.** After `/reload`, read the chat line that starts with "Price Broker Forever v2.4.0 loaded". *Pass* if it shows the data age and item counts and there is no red line. Copy the line into the Actual column.

**I-04 — Room in the saved file.** Nothing to do in game. Log out once (so the game writes the file), then tell Claude; Claude counts the constants on a copy of `WTF\Account\<account>\SavedVariables\PriceBrokerForever.lua` (read-only). *Pass* if the count is below 150,000.

**B-01 + B-07 — One purchase, and the limit goes down.**
1. In the app open the item page of a commodity that costs **under 20 copper** (a common cloth or herb). Add it to the **Buy list** with **units = 2** and a max price a little above today's cheapest. Wait for the export (or press Import in-game).
2. In game, `/reload`, open the AH, tab **Broker Buy**, select that item. Note "Units still wanted" (should be 2).
3. Click **Buy** with quantity 2, read the quote, click **Confirm**. Check that your gold went down by the quoted total (B-01).
4. Select the item again. *Pass B-07* if "Units still wanted" is **0** (or the entry is gone). If it still says 2, that is the known defect: **write "Fail" and do not buy again.**

**B-03 — A quote above the limit (no purchase).**
1. Pick a cheap commodity whose AH list shows at least two prices, e.g. 5 units at 10c and more at 12c. In the app set it on the Buy list with max price **11c** and units 20.
2. In Broker Buy select it and type quantity **10** (more than the 5 units under 11c). Click **Buy**.
3. Read the quote: total and price per unit. Note whether the **Confirm** button is enabled. **Do not click Confirm** — press Cancel / close.
4. *Pass* if the addon refuses (Confirm disabled or an error) or limits the quantity to 5. *Fail* if Confirm is offered for 10 units.

**B-05 — Price changes after the quote** (only with a second account or a friend).
1. Get a quote for 2 units of a cheap commodity (as in B-07, units 2).
2. Before you press Confirm, the friend buys the cheapest units or lists cheaper ones. Then press Confirm.
3. *Pass* if the addon re-quotes or refuses when the new total exceeds the limit; *Fail* if it pays more than the limit allows. Without a second person write **Not executed**. Also copy the `quote` lines of `/pbf trace`: check whether unit price x units equals the total (the game's unit price is then an average; review of PR 2, finding 4). The addon guarantees total ≤ limit x units and total ≤ the search's cost, not that every single unit is under the limit.

**B-15 — A stale quote is not confirmed** (2.4.1; review of PR 2).
1. `/pbf mark B-15`. In Broker Buy select a cheap commodity of the buy list, quantity 1, click **Buy** and read the quote.
2. Wait more than **30 seconds** (count them), then click **Confirm**.
3. *Pass* if nothing is bought (gold unchanged, no "Bought" line) and the addon says the price was asked more than 30 s ago and to click Buy again. *Fail* if the unit is bought. Copy `/pbf trace`.

**S-12 — The posted item is the selected one.**
1. Put two different cheap items in your bags (A and B). In the Price Broker tab select A and click **Post**.
2. If the game asks for confirmation: before accepting, drag item B into the bag slot where A was (swap them). Then accept.
3. Open the Auctions tab. *Pass* if **A** was posted (or the addon refused). *Fail* if B was posted. If no confirmation dialog appears in Forever, write **N/A** ("no dialog"), not Pass.

**S-14 — Two tabs, one confirmation.**
1. In the Price Broker tab select cheap item A and click **Post**; if a confirmation appears, leave it open.
2. Switch to the Blizzard **Sell** tab, put cheap item B, click Post, and accept Blizzard's confirmation within 2 minutes.
3. Open the Auctions tab. *Pass* if only **B** was posted by that click. *Fail* if A was posted (or both).

When finished: `/reload`, let the app import, and send the results (Pass / Fail / Not executed / N/A + what you saw) in the thread. Nothing is marked Passed until you have run it; a case whose confirmation dialog does not exist in Forever is **N/A**, never Passed. Behaviour of the game server that the mock tests cannot show (the order and timing of purchase answers, whether a cancel after Confirm stops a purchase, the meaning of the quote's unit price, whether a purchase made with the Blizzard tab while a Broker Buy purchase is open is seen and makes it UNKNOWN) stays pending until these cases have run. Operational precaution (final review of PR 2): after resolving an UNKNOWN purchase by hand (`/pbf buy bought` or `/pbf buy failed`), type `/reload` before the next purchase. Residual uncertainty: a server answer that arrives after the manual resolution (or after a `/reload`) is not attributed, so a wrong manual answer leaves the unit counter and the log off by that purchase.

## 3. Diagnostics needed before the sessions (proposal, read-only, no game actions)

| Command | What it records | Findings it settles |
|---|---|---|
| `/pbf diag` | versions, Data.lua formatVersion/generatedAt/item counts, market, settings summary, current search state, pending post/buy, log sizes vs caps | A5-13, A5-22, A5-08 |
| `/pbf trace on\|off` | AH events with arguments and `GetTime()`, every protected call made by the addon, ring of 300 in SavedVariables | A5-02, A5-03, A5-04, A5-05, A5-20 |
| `/pbf mark <TestID> [note]` | marker in trace, postLog and buyLog | lines every test up with the logs |
| `/afs diag` | scanner cooldown, retries, `GetNumReplicateItems()`, last scan expected/final/holes, mail counts | A5-10, A5-11, SC-* |
| `/pbf diag post` | dry run of exactly what Post would send (bag/slot, link, qty, price, duration index, deposit) **without calling any API** | A5-06, S-08, S-12 |
| App "Addon diagnostics" view + Data.lua load check (constant count, parse with lupa) | imports the rings next to each Test ID | I-03, I-04 |

The minimum needed by the P0 fixes (`/pbf mark` and a buy-event trace) ships in roadmap PR 2; the rest is PR 3 (10). Until they exist, the player notes Actual by hand from the chat and the Blizzard UI, and the app's Log page.

## 4. Sessions (grouped to minimise time and gold at risk)

| Session | Cases | Time | Gold at risk | Needs |
|---|---|---|---|---|
| 1. Load and read-only checks | I-03, I-04, I-11, I-13, S-20, SC-01, SC-02, SC-03, SC-04, SC-15 | ≈ 30 min | none | main character |
| 2. Selling basics | S-01, S-02, S-03, S-04, S-07, S-08, S-09, S-10, S-11, S-15, S-16, S-19, S-21 | ≈ 45 min | deposits on cheap items | bags with cheap commodities and 2–3 gear pieces |
| 3. Selling edge cases (dialogs, failures) | S-05, S-06, S-12, S-13, S-14, S-17, S-18, S-22 | ≈ 40 min | deposits on cheap items | an alt with little gold for S-17 |
| 4. Broker Buy | B-01 … B-14 | ≈ 45 min | a few silver per buy | an alt on the same faction for B-05, B-06, B-11 |
| 5. Scanner and mail | SC-05 … SC-14 | ≈ 40 min | none | mailbox with mixed results |
| 6. Integration and recovery (mostly app side, on copies) | I-01, I-02, I-05 … I-10, I-12 | ≈ 60 min | none | backup copies only; never the live DB |

These sessions come **after** the P0 go/no-go list of §2. Order: 1 → 2 → 4 → 3 → 5 → 6.

## 5. Shared preconditions

Test character with gold; PBF 2.4.0, Scanner 1.8.0 and a Data.lua exported the same day; optional `/console taintLog 1`; once available, `/pbf trace on` and `/pbf mark <ID>` at the start of every case. After each session: `/reload`, let the app import, and copy the Log page lines for the session into the Actual column.

## 6. Test cases

### Price Broker Sell

| Test ID | Preconditions | Test data | Steps | Expected | Actual | Status | Severity | Regression test required | Exercises |
|---|---|---|---|---|---|---|---|---|---|
| S-01 | Commodity stack ×40 in bags, live competitors | Any cheap commodity (e.g. a common herb or cloth) ×40 | Select it, wait for "done", Post 40 at the suggestion | One post. postLog status posted, auctionID set, deposit equals the Blizzard deposit, `ahState=done`, `lowest` correct |  | Not executed | High | Yes (Lua mock test + this case) | Post.lua, Search.lua |
| S-02 | As S-01 | Same commodity ×40 | Select and click Post **before** the search answers | Record whether the price ignored live data (A5-08); postLog `ahState=searching` |  | Not executed | High | Yes (Lua mock test + this case) | UI.ApplySuggestion |
| S-03 | One gear item without a suffix | One cheap non-suffix green or white gear piece | Select, check the GearPlan line and duration, Post | PostItem with quantity 1, duration index equal to the plan's hours |  | Not executed | High | Yes (Lua mock test + this case) | Data.GearPlan, DurationIndex |
| S-04 | Gear "of the Bear" plus the same base item "of the Eagle" | Two copies of one base item with different suffixes | Select each | Different keys and entries; the search shows only the same suffix; SuffixOf is correct |  | Not executed | High | Yes (Lua mock test + this case) | Data.SuffixOf, Bags.Scan |
| S-05 | Suffix gear | One suffix gear piece | Watch the search state for 30 s | Reaches "done" (else A5-09) |  | Not executed | High | Yes (Lua mock test + this case) | Search.SameKey |
| S-06 | Spam-select 15 items quickly | 15 different low-value items | Observe throttling | Each search finishes or reports; none stuck |  | Not executed | Medium | If it fails | Search Send/throttle |
| S-07 | Stack ×40, post qty 15 | Commodity ×40, quantity typed 15 | Post a partial quantity | 15 posted, 25 remain; Bags refresh; queue keeps the item |  | Not executed | Medium | If it fails | Post.FindLocation, AfterPost |
| S-08 | - | 3 single units of a cheap commodity | Post 1 unit with each duration 2/8/24 h; check the AH "time left" and deposits | Index 1/2/3 = 2/8/24 h; the deposit equals the totals line |  | Not executed | High | Yes (Lua mock test + this case) | DurationIndex, Post.Deposit |
| S-09 | Commodity with a wall of more than 25 % of a day's sales | Commodity where the app shows a wall (check /pbf) | Smart mode | Price = wall − 1c, capped at P75; reason text |  | Not executed | Medium | If it fails | Data.WallPrice |
| S-10 | Floor above the cheapest | Item whose app floor is above the cheapest listing | Smart, respectFloor | WAIT, Post disabled until a price is typed; `/pbf floorwait` toggles to the floor |  | Not executed | Medium | If it fails | Suggest floors |
| S-11 | Crafted item recorded by CraftCost | One crafted item with a recorded cost | Price below cost | WAIT, or raised to the craft floor |  | Not executed | Medium | If it fails | CraftCost.Floor |
| S-12 | Post needing confirmation (if Forever shows it) | Any item that triggers a confirmation | Click Post; before Accept, move or loot items so the slot changes; Accept | The item posted must be the selected one; record what happened (A5-06) |  | Not executed | Critical | Yes (Lua mock test + this case) | Post.Confirm |
| S-13 | Confirmation dialog | Any item, one Blizzard-tab post | Cancel the dialog, then post through the Blizzard Sell tab | Blizzard's post confirms normally; nothing from PBF is posted |  | Not executed | High | Yes (Lua mock test + this case) | HookWarningDialog |
| S-14 | Same | Two different items (one via PBF, one via Blizzard tab) | PBF post pending, then Accept within 120 s on a Blizzard-tab dialog | Must not post the PBF item (A5-07) |  | Not executed | Critical | Yes (Lua mock test + this case) | idem |
| S-15 | Own auction listed | Item with an own auction listed | Re-select the item | Own rows flagged "mine", not undercut; the commodity row with own and others' units is handled correctly |  | Not executed | Medium | If it fails | Search.ReadCommodities |
| S-16 | Sell queue from the app | Sell queue with ≥2 items | Post the first item, autoNext | The next item opens and **does not auto-post**; the search starts |  | Not executed | High | Yes (Lua mock test + this case) | UI.AfterPost |
| S-17 | Gold below the deposit | Character with less gold than the deposit (alt) | Post | Error shown; postLog must not say posted (A5-05) |  | Not executed | High | Yes (Lua mock test + this case) | Post.Log |
| S-18 | Rapid Post clicks on different items (<1 s) | 5 different cheap items | 5 posts | All 5 succeed or are reported; none logged as posted when dropped |  | Not executed | High | Yes (Lua mock test + this case) | throttle |
| S-19 | Undercut % = 5 | Commodity, Undercut mode 5 % | Price vs cheapest | Floor(price×0.95/step)×step; never below 1 step |  | Not executed | Low | No | Data.Undercut |
| S-20 | Data.lua older than 24 h | Data.lua copy older than 24 h (do not export for a day) | Load, select | Age warning; the decision line shows stale data |  | Not executed | Medium | If it fails | LoadReport |
| S-21 | Two posts in under 1 s (queue) | 2 cheap items posted in <1 s | Compare `auctionID` in postLog with the Blizzard Auctions tab | IDs on the correct posts (A5-04) |  | Not executed | High | Yes (Lua mock test + this case) | NoteAuctionID |
| S-22 | Partially sold commodity auction | Commodity auction of ≥10 units that sells partially | After a partial sale, re-search, then check mail | Remaining units shown as mine; the sold mail is recorded with the partial quantity |  | Not executed | Medium | If it fails | Mail.ReadMail |

### Broker Buy

| Test ID | Preconditions | Test data | Steps | Expected | Actual | Status | Severity | Regression test required | Exercises |
|---|---|---|---|---|---|---|---|---|---|
| B-01 | Commodity on the buy list, units under the limit | Cheap commodity added to the buy list | Buy → Confirm | One Start, one Confirm; buyLog row; gold change equals the total |  | Not executed | Critical | Yes (Lua mock test + this case) | Buy:Start/Confirm |
| B-02 | Suffix gear entry | Suffix gear on the buy list | Select | Browse by name, keeps only the suffix, buyout of the cheapest ≤ limit |  | Not executed | High | Yes (Lua mock test + this case) | Buy browse, MatchesSuffix |
| B-03 | Commodity with tiers straddling the limit | Commodity with price tiers around the limit | Type a quantity above the units under the limit; Buy | Record `unitPrice` vs total/qty; check whether units above the limit would be bought (A5-02) |  | Not executed | Critical | Yes (Lua mock test + this case) | COMMODITY_PRICE_UPDATED |
| B-04 | Same | Same as B-03 | Default quantity | The quote's total ≤ the sum of units under the limit |  | Not executed | High | Yes (Lua mock test + this case) | idem |
| B-05 | Second character or friend lists cheaper or dearer units between Buy and Confirm | Alt listing the same commodity | Confirm late | Re-quote handled; never pays above the limit (A5-03) |  | Not executed | Critical | Yes (Lua mock test + this case) | Buy.Confirm |
| B-06 | Item listing bought by someone else first | Single-copy item also bought by an alt | Confirm | Clear failure; state not stuck (A5-20) |  | Not executed | High | Yes (Lua mock test + this case) | SHOW_ERROR |
| B-07 | Flip entry with units=N | Flip entry with units = 2 (cheap) | Buy N, re-select | Shows Bought N/N; no default re-buy (A5-01) |  | Not executed | Critical | Yes (Lua mock test + this case) | Buy.Remaining |
| B-08 | Budget set lower than one purchase | Budget 1 g, item costing more | Buy | Warned or blocked (A5-19) |  | Not executed | Medium | If it fails | Buy.Budget |
| B-09 | Entry whose listings vanished since the export | Entry whose listings are gone | Select | "Not listed"; buyTries=gone |  | Not executed | Low | No | TryResult |
| B-10 | Craft material for another character | Craft material assigned to another character | Log in on character A | Not listed for A; ForOthers count |  | Not executed | Low | No | Buy.ForMe |
| B-11 | COMMODITY_PRICE_UNAVAILABLE (buy the whole supply from an alt first) | Commodity whose whole supply an alt buys first | Buy | Message; no pending |  | Not executed | Medium | If it fails |  |
| B-12 | Confirm, then close the AH immediately | Cheap commodity purchase | Check buyLog after /reload | Purchase logged (A5-17) |  | Not executed | High | Yes (Lua mock test + this case) | AH_CLOSED handling |
| B-13 | Confirm, then `/reload` instantly | Cheap commodity purchase | Same | Same |  | Not executed | High | Yes (Lua mock test + this case) |  |
| B-15 | Commodity quote confirmed more than 30 s after it arrived | 1 unit of a cheap commodity | Buy, wait > 30 s, Confirm | Refused, nothing bought, "click Buy again" (review of PR 2) |  | Not executed | Critical | Yes (Lua mock test + this case) | Buy.Confirm |
| B-14 | Any purchase | Any cheap purchase | Check the ledger row `ah_buy` | Amount equals the total |  | Not executed | Medium | If it fails | Ledger hooks |

### Scanner

| Test ID | Preconditions | Test data | Steps | Expected | Actual | Status | Severity | Regression test required | Exercises |
|---|---|---|---|---|---|---|---|---|---|
| SC-01 | Cooldown free | Normal AH session on the main character | Scan; wait; Send to app | Status complete; count close to the Blizzard browse; the app imports |  | Not executed | High | Yes (Lua mock test + this case) | Scanner, ingame |
| SC-02 | Busy hour | Normal AH session on the main character | Log `GetNumReplicateItems()` at settle and at Finish (diag) | Equal (A5-11) |  | Not executed | High | Yes (Lua mock test + this case) | settle |
| SC-03 | Cold item cache (fresh client) | Normal AH session on the main character | Scan | `missingInfoCount` recorded; rows not dropped |  | Not executed | Medium | If it fails | RetryMissing |
| SC-04 | Auctionator or TSM did a full scan less than 15 min ago | Normal AH session on the main character | Scan | Message "another addon"; reuse within 5 min |  | Not executed | Medium | If it fails | ReusableData |
| SC-05 | Cooldown active | Normal AH session on the main character | Shift-click | Retries every 60 s; record whether the server ever answers; count requests |  | Not executed | Medium | If it fails | OnUpdate retry |
| SC-06 | During reading | Normal AH session on the main character | Close the AH | "aborted"; nothing partial saved |  | Not executed | Medium | If it fails | OnAuctionHouseClosed |
| SC-07 | During reading | Normal AH session on the main character | `/reload` | Scan lost; no corrupt entry; cooldown kept |  | Not executed | Medium | If it fails |  |
| SC-08 | During reading | Normal AH session on the main character | Force a disconnect (pull the network) | Same as SC-07; check that the SavedVariables file is still valid |  | Not executed | High | Yes (Lua mock test + this case) |  |
| SC-09 | 4 scans without /reload (over an hour) | Normal AH session on the main character | Then reload and import | The app warns about the 1 scan whose rows were dropped (A5-12) |  | Not executed | Medium | If it fails | Store |
| SC-10 | Sold, expired, cancelled, outbid and won mails | Mailbox with sold, expired, cancelled, outbid and won mails | Open the mailbox only | Each recorded once; mails stay unread |  | Not executed | High | Yes (Lua mock test + this case) | Mail |
| SC-11 | Take the gold of a sold mail; reopen | One sold mail | - | Not recorded twice |  | Not executed | High | Yes (Lua mock test + this case) | StableSignature |
| SC-12 | More than 50 mails | More than 50 mails (alt mail spam is NOT allowed: use real accumulation) | Open the mailbox | Record how many were read; the rest are read after clearing |  | Not executed | Medium | If it fails | GetInboxNumItems |
| SC-13 | Mail aged several days | One mail at least 3 days old | Compare `receivedAt` with the real time | Within ±1 h (30-day lifetime assumption) |  | Not executed | Medium | If it fails | ReadMail |
| SC-14 | Non-English client (if possible) | Non-English client if available | Mails | Subjects parsed |  | Not executed | Low | No | SUBJECTS |
| SC-15 | App imported; Imported note written | Normal AH session on the main character | `/reload` | Load line "freed N scans / M mails"; file shrinks |  | Not executed | Medium | If it fails | Imported:Prune |

### Integration and recovery

| Test ID | Preconditions | Test data | Steps | Expected | Actual | Status | Severity | Regression test required | Exercises |
|---|---|---|---|---|---|---|---|---|---|
| I-01 | Shared preconditions | Real Data.lua / SavedVariables copies (backups only) | Install an older app with the newest addon, and the reverse | Clear messages; no silent field loss |  | Not executed | High | Yes (Lua mock test + this case) | versions |
| I-02 | Shared preconditions | Real Data.lua / SavedVariables copies (backups only) | Update the addon from the app while WoW runs; lock a file to simulate a failure | Old version restored (A5-23); rollback path documented |  | Not executed | High | Yes (Lua mock test + this case) | addon_install |
| I-03 | Shared preconditions | Real Data.lua / SavedVariables copies (backups only) | Export the real database; load the real Data.lua in lupa and in game | Loads; the addon reports the item counts (A5-13) |  | Not executed | Critical | Yes (Lua mock test + this case) | broker_export |
| I-04 | Shared preconditions | Real Data.lua / SavedVariables copies (backups only) | Count the constants of the real PriceBrokerForever.lua and AuctionForeverScanner.lua | Well under 262,143 |  | Not executed | High | Yes (Lua mock test + this case) | SavedVariables |
| I-05 | Shared preconditions | Real Data.lua / SavedVariables copies (backups only) | Truncate a copy of the scanner file; point the app at it | Clear error; other scans salvaged (A5-16) |  | Not executed | Medium | If it fails | scan_reader |
| I-06 | Shared preconditions | Real Data.lua / SavedVariables copies (backups only) | More than 500 posts in one session, then import | The app warns about the gap |  | Not executed | Medium | If it fails | caps |
| I-07 | Shared preconditions | Real Data.lua / SavedVariables copies (backups only) | Leave a bad file for an hour | Earlier good copies kept (A5-15) |  | Not executed | Medium | If it fails | ingame.check |
| I-08 | Shared preconditions | Real Data.lua / SavedVariables copies (backups only) | Kill the app during an export or import (Task Manager) | The previous Data.lua stays valid; SQLite integrity_check OK |  | Not executed | High | Yes (Lua mock test + this case) | atomic writes, dbtx |
| I-09 | Shared preconditions | Real Data.lua / SavedVariables copies (backups only) | Back up, restore the DB, re-import the same files | Idempotent (no duplicates) |  | Not executed | High | Yes (Lua mock test + this case) | INSERT OR IGNORE |
| I-10 | Shared preconditions | Real Data.lua / SavedVariables copies (backups only) | Windows restart with WoW open, or WoW crash | SavedVariables valid or `.bak` used; the scanner reports loadFailed when it applies |  | Not executed | High | Yes (Lua mock test + this case) | Core.InitDB |
| I-11 | Shared preconditions | Real Data.lua / SavedVariables copies (backups only) | Switch character or faction; neutral AH | Market, house, budget and settings per character correct |  | Not executed | Medium | If it fails | CurrentMarket |
| I-12 | Shared preconditions | Real Data.lua / SavedVariables copies (backups only) | TSM and Auctionator enabled together | Tabs placed; no taint errors; TSM sees OERealm/OERegion |  | Not executed | Medium | If it fails | UI tabs, Bridge |
| I-13 | Shared preconditions | Real Data.lua / SavedVariables copies (backups only) | Prices older than 3 days | Warnings in the load line, the sell tab and TSM |  | Not executed | Medium | If it fails | Data |

## 7. After the sessions

* Every Fail with severity Critical or High becomes a defect with a regression test in the Lua mock harness (`addon/tests`) reproducing the observed event order, before any fix is merged (08 Gate 3).
* Potential defects (PD) confirmed in game move to Confirmed defect in 01 §3; those not reproduced stay PD with the evidence attached.
* The session results are attached to the Phase 0 PR or a follow-up issue, with the date, client build and addon versions.
