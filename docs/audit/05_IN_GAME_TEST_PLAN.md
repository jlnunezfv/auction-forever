# 05 — In-Game Test Plan

Phase 0 audit, 13-12-2026. Addons under test: **Price Broker Forever 2.4.0**, **Auction Forever Scanner 1.8.0**, **OribosExchange bridge 1.1.0** (Interface 16001, WoW Forever, modern `C_AuctionHouse`). Source of the cases: `specialist/A5_ADDONS_IN_GAME.md` §(e), re-checked by the lead against the code.

## 1. Status

* **No in-game test has been executed.** Every row below has Status **Not executed** and an empty Actual column. They must be filled by the player during a manual session; nothing may be marked Passed without being run.
* Automated tests executed on 13-12-2026: app **450 passed** (pytest, after installing the missing libEGL for the GUI tests), addons **199 OK** (Lua mock harness), ruff clean, mypy clean (36 files), coverage 85 %. The mocks prove the Lua logic against a simulated `C_AuctionHouse`; they do **not** prove event order, server confirmations, taint, throttling, quote semantics, partial scans or SavedVariables limits (A5-30).
* Rules for every session: the player does every click; no macro, no automation, no unattended retries (A5-10 is observed, not induced); use cheap items; never test a buy above a few silver.

## 2. Diagnostics needed before the sessions (proposal, read-only, no game actions)

| Command | What it records | Findings it settles |
|---|---|---|
| `/pbf diag` | versions, Data.lua formatVersion/generatedAt/item counts, market, settings summary, current search state, pending post/buy, log sizes vs caps | A5-13, A5-22, A5-08 |
| `/pbf trace on\|off` | AH events with arguments and `GetTime()`, every protected call made by the addon, ring of 300 in SavedVariables | A5-02, A5-03, A5-04, A5-05, A5-20 |
| `/pbf mark <TestID> [note]` | marker in trace, postLog and buyLog | lines every test up with the logs |
| `/afs diag` | scanner cooldown, retries, `GetNumReplicateItems()`, last scan expected/final/holes, mail counts | A5-10, A5-11, SC-* |
| `/pbf diag post` | dry run of exactly what Post would send (bag/slot, link, qty, price, duration index, deposit) **without calling any API** | A5-06, S-08, S-12 |
| App "Addon diagnostics" view + Data.lua load check (constant count, parse with lupa) | imports the rings next to each Test ID | I-03, I-04 |

These are PR 2 of the roadmap (10). Until they exist, the player notes Actual by hand from the chat and the Blizzard UI, and the app's Log page.

## 3. Sessions (grouped to minimise time and gold at risk)

| Session | Cases | Time | Gold at risk | Needs |
|---|---|---|---|---|
| 1. Load and read-only checks | I-03, I-04, I-11, I-13, S-20, SC-01, SC-02, SC-03, SC-04, SC-15 | ≈ 30 min | none | main character |
| 2. Selling basics | S-01, S-02, S-03, S-04, S-07, S-08, S-09, S-10, S-11, S-15, S-16, S-19, S-21 | ≈ 45 min | deposits on cheap items | bags with cheap commodities and 2–3 gear pieces |
| 3. Selling edge cases (dialogs, failures) | S-05, S-06, S-12, S-13, S-14, S-17, S-18, S-22 | ≈ 40 min | deposits on cheap items | an alt with little gold for S-17 |
| 4. Broker Buy | B-01 … B-14 | ≈ 45 min | a few silver per buy | an alt on the same faction for B-05, B-06, B-11 |
| 5. Scanner and mail | SC-05 … SC-14 | ≈ 40 min | none | mailbox with mixed results |
| 6. Integration and recovery (mostly app side, on copies) | I-01, I-02, I-05 … I-10, I-12 | ≈ 60 min | none | backup copies only; never the live DB |

Order: 1 → 2 → 4 (B-07, B-03/B-04 first: they test the P0 buy guards) → 3 → 5 → 6. Critical cases (S-12, S-14, B-01, B-03, B-05, B-07, I-03) are the go/no-go list for any economic change.

## 4. Shared preconditions

Test character with gold; PBF 2.4.0, Scanner 1.8.0 and a Data.lua exported the same day; optional `/console taintLog 1`; once available, `/pbf trace on` and `/pbf mark <ID>` at the start of every case. After each session: `/reload`, let the app import, and copy the Log page lines for the session into the Actual column.

## 5. Test cases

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

## 6. After the sessions

* Every Fail with severity Critical or High becomes a defect with a regression test in the Lua mock harness (`addon/tests`) reproducing the observed event order, before any fix is merged (08 Gate 3).
* Potential defects (PD) confirmed in game move to Confirmed defect in 01 §3; those not reproduced stay PD with the evidence attached.
* The session results are attached to the Phase 0 PR or a follow-up issue, with the date, client build and addon versions.
