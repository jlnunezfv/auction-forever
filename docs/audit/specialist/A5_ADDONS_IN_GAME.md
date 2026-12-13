# A5 - Independent audit of the WoW: Forever addons and their Python counterparts

Scope: `addon/AuctionForeverScanner` (toc 1.8.0), `addon/PriceBrokerForever` (toc 2.4.0), `addon/OribosExchange` (toc 1.1.0), Lua test harness `addon/tests`, and the Python side `downloader/auction_forever/{scan_reader,broker_export,ingame,addon_install,addonupdate,scanner_note,goldledger,ownresults}.py`.
Method: read-only static review, plus three scratch experiments outside the repo (`docs/audit/evidence/`). The repo's addon test suite was run once (199 tests, OK). Nothing in the repo was modified. Reference: Auctionator source at `/mnt/project-files/Auctionator/`. Context docs: informe técnico §§2.1, 10, 11, 12, 19, 21 and Auditoría Integral §§10-11. I treated them as claims to check, not as instructions.

Classification legend: **CD** Confirmed defect · **CMW** Confirmed methodological weakness · **PD** Potential defect · **UA** Unvalidated assumption · **TD** Technical debt · **IO** Improvement opportunity · **DI** Documentation inconsistency.

---

## (a) Game API and event inventory, protected actions, and how each is reached

### A.1 Per-file inventory

| File | Game API calls (writes or server requests in **bold**) | Events registered |
|---|---|---|
| Scanner/Core.lua | C_AddOns.GetAddOnMetadata, UnitFactionGroup, UnitExists, GetCurrentRegion, C_Timer.After(0), **ReloadUI** (SendToApp) | ADDON_LOADED, AUCTION_HOUSE_SHOW, AUCTION_HOUSE_CLOSED, PLAYER_LOGOUT, REPLICATE_ITEM_LIST_UPDATE |
| Scanner/Scanner.lua | **C_AuctionHouse.ReplicateItems** (l.151, l.312), GetNumReplicateItems, GetReplicateItemInfo/Link/TimeLeft, C_Item.RequestLoadItemDataByID, debugprofilestop; OnUpdate driver (l.342) | via Core |
| Scanner/Mail.lua | GetInboxNumItems, GetInboxHeaderInfo, GetInboxInvoiceInfo, C_Item.GetItemInfoInstant, C_Timer.After(0.5). It only reads mail. It never calls TakeInbox*, DeleteInboxItem or GetInboxText. | MAIL_SHOW, MAIL_CLOSED, MAIL_INBOX_UPDATE |
| Scanner/Imported.lua | none (reads the global `AuctionForeverScanner_Imported`) | none |
| Scanner/UI.lua, API.lua | buttons → Scanner:Start, SendToApp; IsShiftKeyDown | none |
| PBF/Core.lua | C_AuctionHouse.SupportsCopperValues, metadata | ADDON_LOADED, AUCTION_HOUSE_SHOW/CLOSED |
| PBF/Bags.lua | C_Container.GetContainerNumSlots/ItemInfo, C_AuctionHouse.IsSellItemValid, ItemLocation | - |
| PBF/Search.lua | **SendSearchQuery**, GetItemKeyFromItem, GetItemCommodityStatus, Get(Num)Commodity/ItemSearchResult(s)(Info), HasFull*SearchResults, IsThrottledMessageSystemReady, C_Item.DoesItemExist | COMMODITY_SEARCH_RESULTS_UPDATED, ITEM_SEARCH_RESULTS_UPDATED, AUCTION_HOUSE_THROTTLED_SYSTEM_READY |
| PBF/Post.lua | **PostItem, PostCommodity, ConfirmPostItem, ConfirmPostCommodity** (l.84-93), CalculateItem/CommodityDeposit; overwrites `StaticPopupDialogs.AUCTION_HOUSE_POST_WARNING.OnAccept/OnCancel` (l.147-173) | AUCTION_HOUSE_AUCTION_CREATED |
| PBF/Buy.lua | **StartCommoditiesPurchase** (l.478), **ConfirmCommoditiesPurchase** (l.496), **PlaceBid** (l.494), CancelCommoditiesPurchase (l.505), **SendSearchQuery/SendBrowseQuery** (l.326-328), MakeItemKey, GetBrowseResults, C_Timer.After (search timeouts); hooksecurefunc(AuctionHouseFrame,"SetDisplayMode") | COMMODITY_SEARCH_RESULTS_UPDATED, ITEM_SEARCH_RESULTS_UPDATED, AUCTION_HOUSE_BROWSE_RESULTS_UPDATED, AUCTION_HOUSE_BROWSE_FAILURE, AUCTION_HOUSE_THROTTLED_SYSTEM_READY, AUCTION_HOUSE_PURCHASE_COMPLETED, AUCTION_HOUSE_SHOW_ERROR, COMMODITY_PRICE_UPDATED, COMMODITY_PRICE_UNAVAILABLE, COMMODITY_PURCHASE_SUCCEEDED/FAILED, GET_ITEM_INFO_RECEIVED |
| PBF/Ledger.lua | Only **hooks** (hooksecurefunc) on PostItem, ConfirmPostItem, PostCommodity, ConfirmPostCommodity, PlaceBid, Start/ConfirmCommoditiesPurchase, **CancelAuction**, SendMail, TakeInboxMoney/Item, AutoLootMailItem, UseContainerItem, BuyMerchantItem, RepairAllItems, TakeTaxiNode, etc. It never calls any of them. | PLAYER_MONEY, CHAT_MSG_MONEY, COMMODITY_PRICE_UPDATED, PLAYER_ENTERING_WORLD, PLAYER_LOGOUT, QUEST_TURNED_IN, UPDATE_INVENTORY_DURABILITY, plus window open/close events |
| PBF/CraftCost.lua | hooksecurefunc(C_TradeSkillUI,"CraftRecipe") (observe only) | TRADE_SKILL_ITEM_CRAFTED_RESULT, UNIT_SPELLCAST_SUCCEEDED |
| PBF/Crafting.lua | C_TradeSkillUI.GetAllRecipeIDs/GetCategoryInfo, C_MerchantFrame.GetItemInfo (falls back to GetMerchantItemInfo), C_Trainer.GetTrainerType, GetTrainerServiceInfo | TRADE_SKILL_*, MERCHANT_SHOW/UPDATE, TRAINER_SHOW, GET_ITEM_INFO_RECEIVED |
| PBF/Inventory.lua | C_Container reads, GetInboxItem (bags, bank, mail reads) | BAG_UPDATE_DELAYED, BANKFRAME_*, PLAYERBANKSLOTS_CHANGED, MAIL_INBOX_UPDATE, PLAYER_LOGOUT |
| PBF/UI.lua | button wiring, `stripHover` OnUpdate (calls RefreshScanner once a second, display only), C_Timer for tab layout/refresh | BAG_UPDATE_DELAYED |
| PBF/TSM.lua, Bridge.lua | defines the globals `OEMarketInfo` and `PriceBrokerForever_TSM` | PLAYER_LOGIN |

### A.2 Reachability of every protected or hardware-gated action (verified by tracing callers with grep)

| Action | Only call site | Reached from | Verdict |
|---|---|---|---|
| PostItem / PostCommodity | Post.lua:84/86 `Send` ← `Post:Post` (l.101) | only `UI:DoPost` (UI.lua:1576), the Post button OnClick (UI.lua:1025). `AfterPost`/autoNext (UI.lua:1597-1625) only *selects* the next item and searches. | user click only |
| ConfirmPostItem / ConfirmPostCommodity | Post.lua:91/93 `Confirm` | the StaticPopup OnAccept wrapper (Post.lua:153): the user clicks Accept or presses Enter | user input only |
| StartCommoditiesPurchase | Buy.lua:478 `Buy:Start` | `d.buy` OnClick (Buy.lua:934) | user click only |
| ConfirmCommoditiesPurchase / PlaceBid | Buy.lua:494/496 `Buy:Confirm` | `d.confirm` OnClick (Buy.lua:936) | user click only |
| CancelCommoditiesPurchase | Buy.lua:505 | Cancel button, and also event-driven from COMMODITY_PRICE_UPDATED when the quote is over the limit (Buy.lua:798) | the automated path only *cancels* (safe direction) |
| CancelAuction | never called (hooked only, Ledger.lua:648) | - | no cancel feature exists |
| ReplicateItems | Scanner.lua:151 (Start: Scan button, `/afs scan`, PBF "Scan now" → API.Scan) and **Scanner.lua:312 (OnUpdate retry)** | the retry runs every `retrySeconds`=60 s for up to `maxWaitSeconds`=16 min after the first click, **without further user input** | see A5-10 |
| SendSearchQuery / SendBrowseQuery | Search.lua:258, Buy.lua:326-328 | item selection clicks, plus event-driven re-sends (THROTTLED_SYSTEM_READY), the post-AUCTION_CREATED refresh timer (UI.lua:1905-1912), and Buy auto-next after a purchase (Buy.lua:634-651) | read-only queries, not protected |
| ReloadUI | Core.lua:252 | button or slash | user input |

**Conclusion (a):** No OnUpdate loop, C_Timer or event handler can buy, post, confirm or cancel an auction. The only unattended server traffic is (1) the scanner's `ReplicateItems` retries, (2) the follow-up search queries, and (3) commodity *cancel* on an over-limit quote. Auctionator also starts `ReplicateItems` without a click (autoscan, `FullScan/Mixins/Frame.lua` `IsAutoscanReady`), so this pattern exists in mature addons. It still rests on the unverified server assumptions in A5-10. The repo has no test that checks the "only from a click" property: the mocks have no hardware-event model.

---

## (b) Risks the mocks cannot catch (see A5-30 for what the mocks do and do not prove)

| Risk | Status in code | Notes and findings |
|---|---|---|
| Throttling (AUCTION_HOUSE_THROTTLED_*) | Search and Buy check `IsThrottledMessageSystemReady` and resend on SYSTEM_READY. Nothing handles `THROTTLED_MESSAGE_DROPPED`. Posts and purchases are sent without any throttle check. | Search has no timeout, so a dropped query leaves it stuck "searching" (A5-09). Throttled or dropped posts are still logged as posted (A5-05). |
| Commodity price change between Start and Confirm | COMMODITY_PRICE_UPDATED is handled only in state "quoting". Re-quotes in state "quoted" are ignored, and quotes have no age limit. | A5-02, A5-03 |
| Partial fills | Commodity purchases are treated as all-or-nothing. A partial or failed fill is only known through COMMODITY_PURCHASE_FAILED, and the log records the requested quantity. | UA: whether Forever ever part-fills a commodity purchase |
| Posting dialog flows | The addon overwrites the global StaticPopup OnAccept. Pending posts are confirmed for 120 s. | A5-06, A5-07 |
| Item location after bag changes | `FindLocation` rescans at click time (good). The confirm path reuses the stored location up to 120 s later. | A5-06 |
| Suffix and bonus item keys | Data.SuffixOf reads parts[8] (suffixID) and the bonus list at parts[14..]. Buy falls back to a browse-by-name search. Sell Search uses strict SameKey. | A5-09, A5-26 |
| Owned-auction queries | None (no QueryOwnedAuctions or GetOwnedAuctions). "mine" comes only from `containsOwnerItem`/`numOwnerItems` in search results. | IO: there is no cancel/repost view, and mixed commodity rows (own plus others) count as competitors |
| Mail scanning without opening mail | Relies on `GetInboxInvoiceInfo` without opening the mail, a 30-day mail lifetime, and the first 50 visible mails | A5-18 |
| ReplicateItems 15-min limit shared with TSM/Auctionator | Observes other addons' replicates (count change) and reuses them within 5 min | A5-10, A5-11 |
| SavedVariables size (262,143 constants) | Scanner packs rows (fixed in 1.3.0). Data.lua (an app-written addon file) and PriceBrokerForever.lua are not packed or measured. | A5-13 (verified mechanism), A5-14 |
| /reload, disconnect mid-scan | A running scan is not persisted, so it is lost. Pending posts and purchases are dropped on AH close. | A5-17 |
| Character/faction switch | Scanner cooldown is account-wide (correct). PBF settings are per character. The market follows the auctioneer's faction. Buy budget and `Remaining` are summed over all characters. Mail prune and the app's mail index use the character name without the realm. | A5-24 |
| Taint | Global StaticPopup overwrite; `AuctionHouseFrame:SetDisplayMode({})` with a custom mode, the same technique Auctionator's LibAHTab uses | A5-07 |

---

## (c) Python↔Lua contract

**Data.lua (app → PBF).** `broker_export.FIELDS` (54 short names) is written as `fields = {...}`, and each item is a positional list. `Data.lua:271-281 Named()` maps positions to names through `app.fields`, so **reordering or adding fields is safe**. Unknown fields are ignored, and a field the addon needs but the app no longer sends reads as nil. Trailing nils are trimmed (`collect`, l.304). Version gate: the addon refuses `formatVersion > 1` (Data.lua:37). There is **no minimum version** in either direction and no schema checksum. An old Data.lua (older app) loads silently. Missing newer fields fall back (gear and wall rules simply switch off), and the age is shown (`LoadReport` warns when older than 24 h).
- Partial or corrupt Data.lua: the app writes it atomically (`_write_atomic`, temp file + `os.replace`), Data.lua first and then the toc. A file that fails to load in WoW (syntax error or **constant overflow**, A5-13) leaves `PriceBrokerForever_AppData` nil. The addon then says *"No prices from the Auction Forever app yet"*, which is wrong in that case. The addon cannot tell "never exported" from "failed to load", even though the data addon's toc `Version` is readable through metadata.
- Values: `_lua_scalar` uses Python `repr` for floats, so `nan` or `inf` would become a Lua global name (silently nil). `_value` raises `OverflowError` on an infinite INT field and aborts the export (verified in scratch). SQLite usually stores NaN as NULL, so this risk is low.

**Scanner SavedVariables (game → app).** The row format `itemID;itemString;count;minBid;minIncrement;buyout;bidAmount;timeLeft;quality;level;owner;saleStatus` matches between `ns.ROW_FORMAT` and `scan_reader.parse_row` (12 fields; `;` is stripped from the seller name). `formatVersion` 2 is checked against `READABLE_FORMAT_VERSIONS=(1,2)`, while `SUPPORTED_FORMAT_VERSION` is unused (TD). `rowFormat` is written but never checked by the app.
- Truncated or corrupt file: `LuaParseError`/`ValueError` aborts the whole file. One malformed row also aborts every scan and mail in that file (A5-16). The failure is retried every check, with a copy-churn side effect (A5-15).
- `rowsDropped` (rows trimmed because more than 3 full scans were taken between imports) is not read by the app, so the loss is silent (A5-12).

**PriceBrokerForever.lua (game → app).** `ownresults.import_broker` reads postLog, buyLog, buyTries and inventory. `goldledger.import_gold` reads the `seq;time;...` rows. `db.version` and the gold `formatVersion` are ignored. All imports are idempotent (INSERT OR IGNORE, and delete+insert for inventory).

**Log caps and data-loss detection.** postLog 500, buyLog 500, buyTries 500 (`table.remove(log,1)`), mailResults 5000 (oldest dropped, including entries not yet imported), full-scan rows 3, ledger 60,000 rows per character or 400 days. **No cap carries a sequence number or drop counter the app can check, except the ledger's `seq`, which the app stores but never checks for gaps.** Truncation before import cannot be detected today (A5-12).

**Imported note (app → scanner).** formatVersion 1 on both sides. It lists scans with `rows_stored>0` from the last 30 days (max 500) and mail keys (max 10,000, keyed by character name only). Prune is safe: only rows the DB holds are freed. Won and outbid mail records are never imported, so they are never trimmed and accumulate toward the 5000 cap.

---

## (d) Version inventory and compatibility rules

| Component | .toc `Version` | Code constants | App expectation |
|---|---|---|---|
| AuctionForeverScanner | 1.8.0 (Interface 16001) | `ns.VERSION` read from the toc; `FORMAT_VERSION=2`; `Imported.FORMAT_VERSION=1`; `CHUNK_ROWS=500` | scan_reader reads formats (1,2); the `SUPPORTED_FORMAT_VERSION=2` constant is unused; scanner_note `FORMAT_VERSION=1` |
| PriceBrokerForever | 2.4.0 | `DB_VERSION=1`; `Data.FORMAT_VERSION=1`; `Ledger.FORMAT_VERSION=1`; `MAX_LOG=500` | broker_export `FORMAT_VERSION=1`; ownresults ignores `version`; goldledger ignores `formatVersion` |
| OribosExchange (bridge) | 1.1.0, `## Dependencies: PriceBrokerForever` | VERSION from the toc | installed with PBF when `with_bridge` |
| PriceBrokerForever_Data | `YYYY.MM.DD.HHMM` (generation time); Interface copied from the installed PBF toc (default 16001) | `formatVersion=1` | - |
| AuctionForeverScanner_Imported | `1`; Interface copied from the scanner toc | `formatVersion=1` | - |

Compatibility rules found: (1) each addon refuses data whose formatVersion is above its own (Data, Imported); (2) the app refuses scanner formats outside (1,2); (3) `addonupdate.newer()` compares numeric tuples of toc versions and installs the **newest `main` build regardless of the app's own version**. There is no "app requires addon ≥ X" check, no "addon requires app ≥ Y" check, no channel or pinning, and **no rollback action**: backups go to `data/addon-backup/<addon>-<stamp>`, but nothing restores them (A5-22, A5-23). Comments mix the two numbering schemes ("addon 1.8.0+", "1.10.0+" in the schema and README refer to PBF's 1.x history while PBF is 2.4.0), which is confusing but harmless.

---

## Findings

### A5-01 - CD - Broker Buy never lowers the unit cap of "list" and "flip" entries
- **Where:** Buy.lua:`Buy.Remaining` 530-541 (`if not e.units or not e.since then return e.units end`). broker_export.py:`shopping` 249-286 never sets `since` for flip or list entries (only crafting.py:1125 does for craft entries). to_lua l.464 writes `since` only when present.
- **Evidence:** a grep for `"since"` finds it only in crafting.py. flipping.py does not subtract `my_buys` from `flip_units` either.
- **Impact:** After buying N of N units, the entry still shows its full units. The default quantity (Buy.lua UI refresh `want = min(Remaining, units)`) is again the full amount. `CheapestItemAuction` still allows listings up to `units`, and `AfterPurchase` stays on the item instead of moving on. The user is invited to over-buy flips: real gold at risk, though still click-gated and price-capped. The informe §10.4 claim "sin pasar de las unidades pendientes" holds only for craft entries.
- **Confidence:** High for the code path. Medium that the app does not drop the flip at the next export (the flip may vanish once the cheap listings are bought).
- **Fix:** Export `since` = the entry's `added` time (list) or its generation time (flip). Count purchases per (itemID, suffix, source, market). Cap `Buy:Start` quantity at `Remaining`.
- **Test:** B-07.

### A5-02 - PD - The commodity limit check compares the quote's (likely average) unit price; quantity is not capped
- **Where:** Buy.lua:`COMMODITY_PRICE_UPDATED` 788-802, `Buy:Confirm` 484-500, `Buy:Start` 473-479.
- **Evidence:** `unitPrice > p.entry.maxPrice` is the only check. In the modern AH, `updatedUnitPrice` is the price per unit for the whole requested quantity, which across several price tiers is an average. Auctionator also warns about wide price ranges (Commodity/Main.lua, the 50 % shift dialog). The typed quantity is not capped at the units under the limit.
- **Impact:** Units above `maxPrice` can be bought while the average stays under it, which contradicts the UI text "Confirm buys only at or under the price limit".
- **Confidence:** Medium (the semantics of `updatedUnitPrice` on Forever are not verified).
- **Fix:** From the live order book, compute the maximum affordable total (the sum of the cheapest non-own units at or under `maxPrice`). Require `totalPrice <= that` and `quantity <= units under limit`. Show the marginal price.
- **Test:** B-03, B-04.

### A5-03 - PD - Re-quotes after "quoted" are ignored; quotes never expire
- **Where:** Buy.lua 788-802 (state guard `quoting`), 484-500.
- **Impact:** If the server re-sends COMMODITY_PRICE_UPDATED (the price moved), the addon keeps the old `p.unitPrice` and the Confirm button shows the old total. A quote clicked minutes later is confirmed with no fresh check.
- **Confidence:** Medium.
- **Fix:** Accept updates in "quoted": re-check the limit, change the button text and require a new click. Add a quote TTL (e.g. 30 s).
- **Test:** B-05.

### A5-04 - CD - The auction ID is attached to the newest unassigned post (LIFO)
- **Where:** Post.lua:`NoteAuctionID` 184-201 (`for i = #log, 1, -1`). The test test_price_broker.py:1082-1091 asserts this behaviour.
- **Impact:** If post B is logged before AUCTION_HOUSE_AUCTION_CREATED for post A arrives (fast queue posting with autoNext), the IDs are swapped. The app's T4 post↔mail pairing (ownresults/my_posts.auction_id) then joins the wrong posts, which corrupts own-results calibration.
- **Confidence:** High for the logic. How often it happens in game is unmeasured.
- **Fix:** Assign FIFO (oldest unassigned within the window), and cross-check item and quantity through `C_AuctionHouse.GetAuctionInfoByID` when available.
- **Test:** S-21.

### A5-05 - PD - Posts are logged as "posted" without any server confirmation
- **Where:** Post.lua 129-142 and 89-96. There is no AUCTION_HOUSE_POST_ERROR, SHOW_ERROR or THROTTLED_MESSAGE_DROPPED handling, and no throttle check before posting.
- **Impact:** Failed posts (not enough gold for the deposit, a dropped throttled message, the item gone) are imported into `my_posts` as real listings. With no mail outcome, they bias the "own results" model toward "unsold", and the gold-per-hour deposit statistics are off.
- **Confidence:** Medium.
- **Fix:** Log `status="sent"`. Promote to "posted" on AUCTION_CREATED. Mark "failed" on error, drop or timeout. The app imports only "posted" or treats unknown separately.
- **Test:** S-17, S-18.

### A5-06 - PD - A confirmed post reuses a bag location captured up to 120 s earlier
- **Where:** Post.lua 120-138 (p.location), OnAccept wrapper 153-160 (`< 120`).
- **Impact:** If bags change before Accept (loot, a stack split, an earlier post consuming the slot), `ConfirmPost*` acts on whatever now occupies that bag slot, at the price chosen for the other item. Low probability, high impact (an item sold at the wrong price).
- **Confidence:** Low-medium (it depends on whether the client binds the pending post to the item rather than the slot).
- **Fix:** On Accept, re-verify that the item at the location has the same key and at least the quantity. Clear `pending` on BAG_UPDATE_DELAYED. Use a ≤30 s window.
- **Test:** S-12.

### A5-07 - UA/PD - The global StaticPopup is overwritten (taint, cross-confirm, dialog presence)
- **Where:** Post.lua 147-179.
- **Evidence:** The addon replaces `StaticPopupDialogs["AUCTION_HOUSE_POST_WARNING"].OnAccept/OnCancel` with insecure closures. Auctionator instead hands the pending post to Blizzard's sell frame (`AuctionHouseFrame.ItemSellFrame:CachePendingPost(...)`, Source_ModernAH/Tabs/Selling/Mixins/SaleItem.lua:724-733).
- **Risks:** (1) Taint carried into Blizzard's own sell flow and popups. (2) A PBF post pending for up to 120 s is confirmed by an Accept the user meant for a Blizzard Sell-tab post. (3) It is not confirmed that Forever returns `needsConfirmation` or shows this dialog for posts an addon starts. The informe §21 itself says this path is untested in game.
- **Fix:** Use Auctionator's approach or a private confirm frame. Bind each pending post to a token and check it on Accept.
- **Test:** S-13, S-14, X-10 (taint log).

### A5-08 - CMW - Posting is allowed on a stale or incomplete order book
- **Where:** UI.lua `ApplySuggestion` 1406-1422 (only adds "(still reading the auctions)"), `RefreshTotals` 1459 (Post enabled whatever the search state), Search.lua `Done` stores `s.full`, which nothing reads.
- **Impact:** Wait, floor-wait, wall and undercut rules are computed against an empty or partial book. One click posts at the app price, which can be below the live cheapest or behind a wall. The sell-queue price (`q.price`) also overrides every rule, including the craft floor.
- **Fix:** Disable Post until the search is "done" and `full`, or require an explicit "post without live check". Show the age of the book.
- **Test:** S-02, S-20.

### A5-09 - PD - The sell-tab search can hang
- **Where:** Search.lua 215-222 (strict SameKey with itemLevel and itemSuffix), 249-260 (no timeout), 343-348. Buy.lua 679-691 explicitly copes with "the game may answer with the full key", but Search.lua does not.
- **Impact:** For gear or suffix items, or after a dropped throttled message, the tab can show "searching..." forever, and A5-08 then applies.
- **Fix:** Timeouts as in Buy, a relaxed key match on itemID with the returned key stored, and a handler for THROTTLED_MESSAGE_DROPPED.
- **Test:** S-05, S-06.

### A5-10 - UA - Unattended ReplicateItems retries
- **Where:** Scanner.lua 297-316 (OnUpdate retry every 60 s, up to 16 min).
- **Assumptions:** A throttled request is ignored and neither resets nor extends the 15-min account limit. Repeated automatic requests are acceptable to the server and to policy. The actual cooldown on Forever is 15 min (the README admits this is unconfirmed).
- **Impact if wrong:** Scans that never succeed, or wasted cooldown taken from TSM or Auctionator.
- **Fix:** Cap retries (e.g. 3), or ask the user before retrying. Record every request time in the scan record.
- **Test:** SC-04, SC-05.

### A5-11 - PD - "complete" can be a partial scan
- **Where:** Scanner.lua SETTLE_SECONDS=1.5 (l.26), settling 316-330, `Finish` 346-370.
- **Impact:** If data arrives in bursts separated by more than 1.5 s, `total` is frozen early. Rows whose itemID could not be read are dropped (holes) without being counted. Status is "complete" whatever `missingInfoCount` and the holes are. Downstream matching and "my auctions" then miss listings.
- **Fix:** Store `expectedTotal`, `finalCount = GetNumReplicateItems()` at Finish, and `holes`. Use status "partial" when they differ. Have the app show it.
- **Test:** SC-02, SC-03.

### A5-12 - CMW - Data truncation before import is silent
- **Where:** Scanner.lua:`Store` 386-403 (`rowsDropped`). Mail.lua 233-235 (5000 cap, can drop records not yet imported). Post.lua 77-79, Buy.lua 382-384 and 522-524 (500 caps). The app (ingame.import_scans, ownresults.import_broker, goldledger) never checks `rowsDropped`, gaps or counters. The ledger `seq` is stored but never checked for gaps.
- **Impact:** Four or more scans between two /reloads lose rows. Heavy sessions lose posts, buys or tries. The Auditoría §11 asks for exactly this alert.
- **Fix:** Add monotonic `seq` and `dropped` counters to every log. The app warns on gaps. The addon prints a chat warning at 80 % of a cap and never trims records not yet imported (use the Imported note).
- **Test:** SC-15, I-06.

### A5-13 - PD (mechanism verified) - Data.lua can exceed Lua's 262,143-constant limit
- **Where:** broker_export.py `to_lua` 408-501 (one chunk, every price a numeric constant) and `export` 537-558 (no size guard). The addon's `Data:Problem` (Data.lua 33-42) then reports "No prices ... yet".
- **Evidence:** A scratch experiment (`docs/audit/evidence/exp_consts.py`) fed `to_lua` output to lupa's Lua 5.1 `loadstring`. 5,000 items × 3 markets × 12 random values loaded. 10,000 × 3 and 25,000 × 1 failed with **"constant table overflow"**. The informe §21 mentions markets of about 30,000 items.
- **Impact:** Silent loss of every app price in game, with a misleading message. Whether today's real exports reach the limit is not measured.
- **Fix:** Build each market inside its own function (`markets[k] = (function() return {...} end)()`), so each has its own constant table, or pack each item into a string. Add an export-time distinct-constant counter and a CI test that loads the generated Data.lua with lupa. Have the addon detect "data addon present (metadata Version) but global missing".
- **Test:** I-03.

### A5-14 - UA - PriceBrokerForever.lua size and load failure
- **Where:** Core.lua:`InitDB` 123-155.
- **Evidence:** The file holds recipes, known, vendorPrices, items, `lastPrices` (unbounded), inventory, logs and the ledger. Its constant count was never measured. Unlike the scanner (AuctionForeverScannerCheck), PBF cannot detect that WoW failed to load its file. It starts empty and overwrites the file at logout.
- **Fix:** Add a per-character check variable like the scanner's, cap `lastPrices`, and measure the constants in tests.
- **Test:** I-04.

### A5-15 - CD - A bad addon file churns the backup copies
- **Where:** ingame.py `check` 655-686 (`target.write_bytes` and `_keep_newest` run before `load_file`; on error neither the mtime nor the hash is stored), `KEEP_COPIES=10`.
- **Impact:** Every 5-minute check copies the same unreadable file again. After about 10 checks, every earlier good copy in `data/addon-files` is gone.
- **Fix:** Skip a copy whose hash already exists. Remember failed hashes. Pin the last good copy.
- **Test:** I-07.

### A5-16 - CMW - One bad row or a truncation rejects the whole file
- **Where:** scan_reader.py `parse_row` 298-310 (raises), `_scan_from_table` 345, `load_scans_from_text` 349-358, ingame.load_file 335-353.
- **Impact:** All scans and mails in the file are lost to import until the file is replaced.
- **Fix:** Skip per row and per scan with counters, plus a salvage mode for truncated text (parse complete top-level entries).
- **Test:** I-05.

### A5-17 - PD - Purchases and posts that finish after AH close, /reload or disconnect are not logged
- **Where:** Buy.lua 766-835 (pending cleared on AH_CLOSED, success events ignored without pending). Post.pending is cleared on AH_CLOSED.
- **Impact:** buyLog misses real purchases (cost basis, `Remaining`, fill rate). The ledger has the gold row, but nothing reconciles the two.
- **Fix:** Persist pending actions to SavedVariables with state "sent". Reconcile with the ledger `ah_buy` rows and "won" mails.
- **Test:** B-12, B-13.

### A5-18 - UA - Mail scanning assumptions
- **Where:** Mail.lua 17-22, 99-143, 200-202.
- **Assumptions:** `GetInboxInvoiceInfo` returns data without opening the mail on Forever. The mail lifetime is 30 days (used to derive `receivedAt`). Only the first 50 mails returned by `GetInboxNumItems` are visible. Subjects use the client globals (localized).
- **Impact if wrong:** Missed or misdated results, keys that break the ±3 h API matching, and older mails invisible until the inbox shrinks.
- **Test:** SC-10 to SC-14.

### A5-19 - IO/TD - The budget is display-only
- **Where:** Buy.lua 557-583 and 455-481.
- **Detail:** Neither `Buy:Start` nor `Confirm` refuses purchases over the daily budget, the units under the limit or `Remaining`.
- **Test:** B-08.

### A5-20 - PD - Error attribution for item buyouts
- **Where:** Buy.lua 779-786.
- **Detail:** Any AUCTION_HOUSE_SHOW_ERROR fails the pending item purchase. If Forever does not fire it for a failed PlaceBid (or fires AUCTION_HOUSE_PURCHASE_COMPLETED with another ID), the state stays "buying" and Buy is disabled until Refresh or AH close.
- **Test:** B-06.

### A5-21 - DI - Documentation inconsistencies
1. Auditoría §11, "Data.lua posicional es frágil": positions are resolved by name through `fields` (Data.lua 271-281). The real fragility is units and semantics, the missing minimum version, and the constant overflow (A5-13).
2. Informe §10.4 says Buy never exceeds pending units. That is true only for craft entries (A5-01).
3. The scan_reader.py docstring shows a formatVersion 1 layout (`["auctions"]`) while the addon writes 2.
4. The scanner README states that throttled requests are ignored (unverified, A5-10).
5. The informe §2.1 says the modern AH is used on "camelot". The reference Auctionator.toc loads `Source_ModernAH` only for `[AllowLoadGameType cata, mists, mainline]`, while its Constants treat CAMELOT as retail (`IsRetail`), and its Forever-specific files are only Constants (durations 2/8/24 h) and suffix bonus IDs. The reference copy cannot confirm how Forever's game-type matching works, so it does not settle the question.

### A5-22 - TD - Missing version and compatibility discipline
- **Where:** scan_reader.SUPPORTED_FORMAT_VERSION (unused), ownresults/goldledger (ignore `version`/`formatVersion`), addonupdate/addon_install (newest main build, no app↔addon matrix, no rollback UI).
- **Fix:** Add a `compat` block (minApp, minAddon) to Data.lua and the addon tocs (`## X-MinApp`). Show both versions in `/pbf diag` and in the app. Add a "Restore previous addon" action that uses `data/addon-backup`.
- **Test:** I-01, I-02.

### A5-23 - PD - Addon install is not atomic
- **Where:** addon_install.py `install` 309-325.
- **Impact:** The old folder is moved to the backup, then the new folder is moved in. A failure in between (antivirus lock, cross-device move) leaves no addon installed and does not restore the backup. The temp directory is created inside AddOns.
- **Fix:** Rename the target aside within AddOns, move the new folder in, restore on exception, then archive the old one.
- **Test:** I-02.

### A5-24 - PD (low) - Keys too coarse
- **Where:** schema.py my_posts PK (region, character, posted_at in seconds, item, qty, price) l.379-404, my_buys unique index l.516, my_buy_tries PK; Imported.lua 362-371 and ingame._MailIndex key on character name without realm.
- **Impact:** Identical posts or buys in the same second, or same-named characters on different realms, collapse into one row.
- **Fix:** Add realm and a per-log `seq`.

### A5-25 - UA - Duration mapping
- **Where:** Data.DurationIndex (Data.lua 808-839), ownresults.DURATION_HOURS.
- **Assumption:** Index 1/2/3 = 2/8/24 h. Auctionator's `Source_Forever/Constants.lua` agrees (Short=2, Medium=8, Long=24), which supports it, but it is still unverified in game for PostItem/PostCommodity.
- **Test:** S-08.

### A5-26 - UA - Suffix and bonus keys on Forever
- **Where:** Data.SuffixOf (Data.lua 242-268, item-string positions 8 and 14+), Buy.MatchesSuffix (287-312, which keeps listings that name no suffix), Search uses `GetItemKeyFromItem`.
- **Detail:** The Forever item-string layout and how item keys carry suffixes (Auctionator ships `Data_Forever/Suffixes.lua` with bonus IDs 12688+) are not verified.
- **Test:** S-04, B-02.

### A5-27 - IO - TSM bridge name collision
- **Detail:** The bridge's folder and global `OEMarketInfo` collide with the real Oribos Exchange addon (acknowledged in informe §21). TSM Auctioning would use OERegion as its minimum price even when the app data is stale; TSM still posts only on clicks.
- **Fix:** Have the bridge refuse prices older than N hours (return nil).

### A5-28 - TD - Duplicate deposit expectations in the ledger
- **Where:** Ledger.lua 625-629.
- **Detail:** Hooks on both PostItem and ConfirmPostItem create two deposit expectations for one post that needs confirmation. One of them expires unused, and the gold may be attributed to the wrong source if amounts coincide.

### A5-29 - TD - Large in-memory and on-disk scans
- **Detail:** About 300-340k rows × 3 scans are kept (informe §11), giving a SavedVariables file of tens of MB, a parse on every import, and memory peaks while reading.
- **Fix:** Lower `keepFullScans` once the Imported note works, or keep 1 scan unless the import is overdue.

### A5-30 - CMW - What the mocks prove and do not prove
- **Prove:** Pure logic. Price rules (Suggest, wall, gear, floors, craft floor), queue ordering, the mail signature and dedupe, the packing format, the reader round-trip with `Mock.Serialize`, the Imported prune, the throttle-ready branch of Search, the confirm-dialog wrapper being callable, Buy state transitions *given an idealised event order*, and the ledger matching.
- **Do not prove:**
  - The hardware-event or protected-call rules (the mock functions accept any caller), and taint.
  - Real return values (`needsConfirmation` is a mock flag), whether the dialog appears, and event order and timing (timers run on demand).
  - THROTTLED_MESSAGE_DROPPED, partial search pages (`HasFull*` always true), and the semantics of `updatedUnitPrice`.
  - Partial fills, the server cooldown, data arriving in bursts.
  - `GetItemKeyFromItem` for suffix items (the mock always returns itemSuffix 0).
  - The behaviour of GetInboxInvoiceInfo, the 50-mail window.
  - WoW's real SavedVariables writer (the mock uses `%q`), the constant limits of Data.lua and PriceBrokerForever.lua, and /reload, disconnect or crash.
- Some tests also lock in questionable behaviour (test_price_broker.py:1082 asserts the LIFO pairing of A5-04).
- **Fix:** Add contract fixtures shared by Python and Lua, a lupa load test of a real-sized Data.lua, and the in-game checklist below.

---

## (e) In-game test cases (draft)

Severity: **C** critical (gold or data loss), **H** high, **M** medium, **L** low. Preconditions shared by all cases: test character with gold, PBF 2.4.0, Scanner 1.8.0 and a fresh Data.lua; enable `/console taintLog 1` (optional) and the proposed `/pbf trace on`; note the results with `/pbf mark <ID>`.

### Price Broker Sell
| ID | Preconditions | Steps | Expected | Sev | Exercises |
|---|---|---|---|---|---|
| S-01 | Commodity stack ×40 in bags, live competitors | Select it, wait for "done", Post 40 at the suggestion | One post. postLog status posted, auctionID set, deposit equals the Blizzard deposit, `ahState=done`, `lowest` correct | H | Post.lua, Search.lua |
| S-02 | As S-01 | Select and click Post **before** the search answers | Record whether the price ignored live data (A5-08); postLog `ahState=searching` | H | UI.ApplySuggestion |
| S-03 | One gear item without a suffix | Select, check the GearPlan line and duration, Post | PostItem with quantity 1, duration index equal to the plan's hours | H | Data.GearPlan, DurationIndex |
| S-04 | Gear "of the Bear" plus the same base item "of the Eagle" | Select each | Different keys and entries; the search shows only the same suffix; SuffixOf is correct | H | Data.SuffixOf, Bags.Scan |
| S-05 | Suffix gear | Watch the search state for 30 s | Reaches "done" (else A5-09) | H | Search.SameKey |
| S-06 | Spam-select 15 items quickly | Observe throttling | Each search finishes or reports; none stuck | M | Search Send/throttle |
| S-07 | Stack ×40, post qty 15 | Post a partial quantity | 15 posted, 25 remain; Bags refresh; queue keeps the item | M | Post.FindLocation, AfterPost |
| S-08 | - | Post 1 unit with each duration 2/8/24 h; check the AH "time left" and deposits | Index 1/2/3 = 2/8/24 h; the deposit equals the totals line | H | DurationIndex, Post.Deposit |
| S-09 | Commodity with a wall of more than 25 % of a day's sales | Smart mode | Price = wall − 1c, capped at P75; reason text | M | Data.WallPrice |
| S-10 | Floor above the cheapest | Smart, respectFloor | WAIT, Post disabled until a price is typed; `/pbf floorwait` toggles to the floor | M | Suggest floors |
| S-11 | Crafted item recorded by CraftCost | Price below cost | WAIT, or raised to the craft floor | M | CraftCost.Floor |
| S-12 | Post needing confirmation (if Forever shows it) | Click Post; before Accept, move or loot items so the slot changes; Accept | The item posted must be the selected one; record what happened (A5-06) | C | Post.Confirm |
| S-13 | Confirmation dialog | Cancel the dialog, then post through the Blizzard Sell tab | Blizzard's post confirms normally; nothing from PBF is posted | H | HookWarningDialog |
| S-14 | Same | PBF post pending, then Accept within 120 s on a Blizzard-tab dialog | Must not post the PBF item (A5-07) | C | idem |
| S-15 | Own auction listed | Re-select the item | Own rows flagged "mine", not undercut; the commodity row with own and others' units is handled correctly | M | Search.ReadCommodities |
| S-16 | Sell queue from the app | Post the first item, autoNext | The next item opens and **does not auto-post**; the search starts | H | UI.AfterPost |
| S-17 | Gold below the deposit | Post | Error shown; postLog must not say posted (A5-05) | H | Post.Log |
| S-18 | Rapid Post clicks on different items (<1 s) | 5 posts | All 5 succeed or are reported; none logged as posted when dropped | H | throttle |
| S-19 | Undercut % = 5 | Price vs cheapest | Floor(price×0.95/step)×step; never below 1 step | L | Data.Undercut |
| S-20 | Data.lua older than 24 h | Load, select | Age warning; the decision line shows stale data | M | LoadReport |
| S-21 | Two posts in under 1 s (queue) | Compare `auctionID` in postLog with the Blizzard Auctions tab | IDs on the correct posts (A5-04) | H | NoteAuctionID |
| S-22 | Partially sold commodity auction | After a partial sale, re-search, then check mail | Remaining units shown as mine; the sold mail is recorded with the partial quantity | M | Mail.ReadMail |

### Broker Buy
| ID | Preconditions | Steps | Expected | Sev | Exercises |
|---|---|---|---|---|---|
| B-01 | Commodity on the buy list, units under the limit | Buy → Confirm | One Start, one Confirm; buyLog row; gold change equals the total | C | Buy:Start/Confirm |
| B-02 | Suffix gear entry | Select | Browse by name, keeps only the suffix, buyout of the cheapest ≤ limit | H | Buy browse, MatchesSuffix |
| B-03 | Commodity with tiers straddling the limit | Type a quantity above the units under the limit; Buy | Record `unitPrice` vs total/qty; check whether units above the limit would be bought (A5-02) | C | COMMODITY_PRICE_UPDATED |
| B-04 | Same | Default quantity | The quote's total ≤ the sum of units under the limit | H | idem |
| B-05 | Second character or friend lists cheaper or dearer units between Buy and Confirm | Confirm late | Re-quote handled; never pays above the limit (A5-03) | C | Buy.Confirm |
| B-06 | Item listing bought by someone else first | Confirm | Clear failure; state not stuck (A5-20) | H | SHOW_ERROR |
| B-07 | Flip entry with units=N | Buy N, re-select | Shows Bought N/N; no default re-buy (A5-01) | C | Buy.Remaining |
| B-08 | Budget set lower than one purchase | Buy | Warned or blocked (A5-19) | M | Buy.Budget |
| B-09 | Entry whose listings vanished since the export | Select | "Not listed"; buyTries=gone | L | TryResult |
| B-10 | Craft material for another character | Log in on character A | Not listed for A; ForOthers count | L | Buy.ForMe |
| B-11 | COMMODITY_PRICE_UNAVAILABLE (buy the whole supply from an alt first) | Buy | Message; no pending | M | |
| B-12 | Confirm, then close the AH immediately | Check buyLog after /reload | Purchase logged (A5-17) | H | AH_CLOSED handling |
| B-13 | Confirm, then `/reload` instantly | Same | Same | H | |
| B-14 | Any purchase | Check the ledger row `ah_buy` | Amount equals the total | M | Ledger hooks |

### Scanner
| ID | Preconditions | Steps | Expected | Sev | Exercises |
|---|---|---|---|---|---|
| SC-01 | Cooldown free | Scan; wait; Send to app | Status complete; count close to the Blizzard browse; the app imports | H | Scanner, ingame |
| SC-02 | Busy hour | Log `GetNumReplicateItems()` at settle and at Finish (diag) | Equal (A5-11) | H | settle |
| SC-03 | Cold item cache (fresh client) | Scan | `missingInfoCount` recorded; rows not dropped | M | RetryMissing |
| SC-04 | Auctionator or TSM did a full scan less than 15 min ago | Scan | Message "another addon"; reuse within 5 min | M | ReusableData |
| SC-05 | Cooldown active | Shift-click | Retries every 60 s; record whether the server ever answers; count requests | M | OnUpdate retry |
| SC-06 | During reading | Close the AH | "aborted"; nothing partial saved | M | OnAuctionHouseClosed |
| SC-07 | During reading | `/reload` | Scan lost; no corrupt entry; cooldown kept | M | |
| SC-08 | During reading | Force a disconnect (pull the network) | Same as SC-07; check that the SavedVariables file is still valid | H | |
| SC-09 | 4 scans without /reload (over an hour) | Then reload and import | The app warns about the 1 scan whose rows were dropped (A5-12) | M | Store |
| SC-10 | Sold, expired, cancelled, outbid and won mails | Open the mailbox only | Each recorded once; mails stay unread | H | Mail |
| SC-11 | Take the gold of a sold mail; reopen | - | Not recorded twice | H | StableSignature |
| SC-12 | More than 50 mails | Open the mailbox | Record how many were read; the rest are read after clearing | M | GetInboxNumItems |
| SC-13 | Mail aged several days | Compare `receivedAt` with the real time | Within ±1 h (30-day lifetime assumption) | M | ReadMail |
| SC-14 | Non-English client (if possible) | Mails | Subjects parsed | L | SUBJECTS |
| SC-15 | App imported; Imported note written | `/reload` | Load line "freed N scans / M mails"; file shrinks | M | Imported:Prune |

### Integration and recovery
| ID | Steps | Expected | Sev | Exercises |
|---|---|---|---|---|
| I-01 | Install an older app with the newest addon, and the reverse | Clear messages; no silent field loss | H | versions |
| I-02 | Update the addon from the app while WoW runs; lock a file to simulate a failure | Old version restored (A5-23); rollback path documented | H | addon_install |
| I-03 | Export the real database; load the real Data.lua in lupa and in game | Loads; the addon reports the item counts (A5-13) | C | broker_export |
| I-04 | Count the constants of the real PriceBrokerForever.lua and AuctionForeverScanner.lua | Well under 262,143 | H | SavedVariables |
| I-05 | Truncate a copy of the scanner file; point the app at it | Clear error; other scans salvaged (A5-16) | M | scan_reader |
| I-06 | More than 500 posts in one session, then import | The app warns about the gap | M | caps |
| I-07 | Leave a bad file for an hour | Earlier good copies kept (A5-15) | M | ingame.check |
| I-08 | Kill the app during an export or import (Task Manager) | The previous Data.lua stays valid; SQLite integrity_check OK | H | atomic writes, dbtx |
| I-09 | Back up, restore the DB, re-import the same files | Idempotent (no duplicates) | H | INSERT OR IGNORE |
| I-10 | Windows restart with WoW open, or WoW crash | SavedVariables valid or `.bak` used; the scanner reports loadFailed when it applies | H | Core.InitDB |
| I-11 | Switch character or faction; neutral AH | Market, house, budget and settings per character correct | M | CurrentMarket |
| I-12 | TSM and Auctionator enabled together | Tabs placed; no taint errors; TSM sees OERealm/OERegion | M | UI tabs, Bridge |
| I-13 | Prices older than 3 days | Warnings in the load line, the sell tab and TSM | M | Data |

---

## Proposed diagnostics (read-only, no game actions)

1. **`/pbf diag`**: prints and saves a record to `PriceBrokerForeverDB.diag[]` (ring of 50). Contents: addon, Data addon and bridge versions (metadata); `AppData` loaded yes/no with `formatVersion`, `generatedAt` and per-market item counts; "data addon present but global missing" (A5-13); character, realm and market; settings summary; current Search (key, state, `full`, number of results, cheapest 3 levels, age); `Post.pending` (item, qty, price, age); `Buy.pending` (state, quote, age); log sizes and caps (postLog, buyLog, buyTries); `IsThrottledMessageSystemReady()`.
2. **`/pbf trace on|off`**: records each AH-related event (name, arguments, `GetTime()`) and each protected call the addon makes (from inside its own Send/Confirm functions) into a 300-entry ring in SavedVariables. Gives evidence for event order (A5-02/03/04/05/20).
3. **`/pbf mark <testID> [note]`**: writes a marker into the trace, postLog and buyLog streams, so a manual test run can be lined up with the logs later.
4. **`/afs diag`**: scanner state, `lastReplicateAt`/`By`, cooldown, retry count, `GetNumReplicateItems()` now, the last scan's expected/final/holes, mail count by outcome and import status, Imported note status, check variables.
5. **`/pbf diag post`**: a dry run that computes exactly what Post *would* send (location, bag and slot, item link at that slot, qty, price, duration index, deposit, commodity flag) **without calling any API**.
6. App side: an "Addon diagnostics" view that imports `diag`/trace rings into a test-report table next to each test ID, plus a lupa-based "load check" of the generated Data.lua (constant count, parse) before it replaces the old one.

## Memory / notes for the caller
- No user memory was used in this audit.
- Scratch experiment: `docs/audit/evidence/exp_consts.py`.
