# Audit: economic writes from shown rows whose context may be stale

Branch `claude/eco-addpicks-context`, based on `main` (beec461). Written with the PR
"ECO: buy-list writes only from the shown market and region (Add selected / Add all)".
That PR fixes the budget picker buttons and, after its economic review 1, the row menus of the
Opportunities page (Flips, Vendor, Between and the budget picks: "Add to the buy list...", "Follow on
paper...", "Record a purchase..."), whose rows come from the same load. **Everything below is
documented, not fixed**, except where a finding says so.

## The pattern

A page reads its rows for a market and a region, usually in the background (`Page.load_async`).
An action then writes economic data that reaches `Data.lua` (buy list, purchases, craft list, sell queue)
from one of those rows. The action takes the market from `shared.ctx.market` and the region from
`data.region` **at click time**, not from the rows. The context can change in between:

- A market switch (`Shared.set_context`) starts a reload. The old rows stay on screen until the reload
  shows, and the actions stay enabled.
- A region change (`app.py` `apply_config` sets `shared.data.region`) has no signal. Saving from the
  Settings page marks seven pages dirty (`gui/page_settings.py:1178`: home, opportunities, myauctions,
  portfolio, methodology, item, checks), so those reload on the next visit; every other page (sellqueue, crafting,
  ...) does not. `reload_settings` and `import_settings`
  (`gui/app.py:143`, `:190`) mark no page dirty at all. Since review 1 of the PR, Opportunities refuses
  such a stale region on click and starts its own reload.

The row then carries the prices, units or recipe of context X, and the write goes to context Y.

## How the findings were checked

Each finding was reproduced with a throwaway probe. The probes used the PR's `env` fixture
(`tests/test_eco_addpicks.py`): fictitious DB, page loader held with an event. The probes were deleted
and are **not** committed. The probe output is quoted below.

Severity scale:

- **Medium**: the market or region of an export-relevant entry can be wrong, with no user mistake.
- **Low**: needs a region change in Settings while the page is open, or the write carries no price.
- **Info**: not economic, or already safe.

## Findings

| # | Where | What is written | Reproduced? | Severity | Proposed treatment |
|---|---|---|---|---|---|
| F1 | `gui/page_portfolio.py:75-104` `trade()`, called from the Market items row menu (`gui/page_market.py:105-116`). The Opportunities row menus (Flips, Vendor, Between, budget picks) are **fixed in the PR** (review 1): `OpportunitiesPage._trade` refuses before the dialog opens when the rows shown are not of the active region and market. `trade()` itself is unchanged | Buy-list entry (`add_shopping`) or purchase / paper trade (`add_buy`), with `market = shared.ctx.market` read when the dialog opens. The units, price and resale are prefilled from the row | **Yes.** A pve_alliance Silk row, right-click during the reload of pve_horde, dialog accepted: `('eu', 'pve_horde', 4306, '', 200000, 4, 300000, '')` in my_shopping, and `('eu', 'pve_horde', 4306, 4, 200000, 0)` in my_buys | Medium. Same bug class as the PR. The dialog shows the prices but not the market, and the user can still edit them | Separate ECO PR for the other pages (Market items): the same `(region, market)` stamp of the rows shown. Alternative: show the market in the dialog and refuse when it is not the active one |
| F2 | `gui/page_crafting.py:563-579` `_add_to_list` | Craft list (`set_craft(region, ctx.market, recipe_id, n)`). With "batch", `n` is the row's `batch_crafts`, which is computed from the prices of the market loaded | **Yes.** A recipe row of pve_alliance with batch_crafts 9, Add to craft list during the reload of pve_horde: `('eu', 'pve_horde', 777, 9)` | Medium. The craft list drives the reagent buy list exported to the addon (`craftVendor` / crafting shopping) | Separate ECO PR (crafting). Stamp `(region, market)` in `refresh()`, as this PR does, and refuse or disable while it differs |
| F3 | `gui/page_crafting.py:607-612` `_set_plan_crafts`, `:663-668` `_remove`, `:670-672` `_clear` | Craft list of `ctx.market`, from a plan row of the market shown. Clear has no confirmation | **Yes** (`_remove`). Plan of pve_alliance shown (recipe 501 ×2), the reload of pve_horde in flight, Remove: pve_horde's 501 ×4 was deleted, and pve_alliance's 501 ×2 was kept. `_clear` follows by reading the code: it clears `ctx.market` while the old plan is shown | Medium (Remove / Set crafts on the wrong market), Low-Medium (Clear) | Same separate crafting PR as F2. Clear should also confirm and name the market, as Sell queue Clear does (report 45 F7) |
| F4 | `gui/page_sellqueue.py:85-88` `_remove` / `_remove_selected` | `remove_from_sell_queue(data.region, row["market"], …)`. The market comes from the row, but the region is read at click time. The page reads synchronously (`refresh`) and does not reload after a region change (`sellqueue` is not in the Settings save dirty list, `page_settings.py:1178`) | **Yes.** Rows shown for eu, region set to us (as `apply_config` does), Remove: the **us** entry was deleted, and the eu entry was kept: `[('eu', 'pve_alliance', 2589, 5)]` | Low (needs a region change in Settings while the page is open) | Separate small ECO PR, or group it with F5. Take the region of the rows shown (keep it with the rows), or refresh on region change |
| F5 | `gui/core.py:294-338` `queue_to_sell` / `apply_queue`, used by Today (`gui/page_home.py:78`, `:210-235` "Queue the Sell rows"), My auctions (`gui/page_myauctions.py:417`) and In your bags (`gui/page_portfolio.py:155`) | Sell queue, with the row's own market (PO decision 14) and `data.region` read at click time. No price; units from the row or "all you hold" | **Yes** (region only). A pve_alliance row, region switched to us, Add to sell queue: `('us', 'pve_alliance', 2589)` | Low. The market is safe by design. The region can be wrong only after a region change without a reload, and no price is written | Accept for now, or group with F4 in one "region stamp" PR. A `region_changed` signal from `apply_config` that marks every page dirty would fix F4, F5 and the region half of F1-F3 at once |
| F6 | `gui/page_item.py:166-167` item sheet "Add to sell queue" | `queue_to_sell(..., market=shared.ctx.market)` at click time. No price, units = all you hold | Not reproduced (read only). While the sheet reloads after a switch, the header still shows the old market's item data, and the entry goes to the new active market | Low. No price or units from the stale rows: it is the market the window shows | Accept, or UX PR: disable the button while the sheet loads for another market |
| F7 | `gui/page_item.py:761-770` item sheet `_trade` | `trade()` with a row read **synchronously at click time** (`data.kpis(..., ctx.scope)`) | Not affected (read only): the prefill and the market come from the same moment | Info | None |
| F8 | `gui/page_portfolio.py:482-490` `_add_buy` ("Record a purchase" from Holdings / Profit by item) | `trade(self, row, "buy")`, so the purchase is recorded for `shared.ctx.market`, not for the row's market. The Holdings rows cover the characters of every market | Not reproduced as a race. This is a design question rather than staleness: a holding of another market is recorded as bought in the window's market | Low-Medium (cost basis / FIFO of the wrong market) | Ask the economic reviewer. Either use the row's market when it has one (`sell_market`), or say the market in the dialog |
| F9 | `gui/page_portfolio.py:448-454` buy list `_remove_entries` | `remove_shopping(data.region, r["market"], …)`. The market comes from the row (safe, every market listed), and the region is read at click time | Not reproduced. Same shape as F4 | Low | Group with F4 / F5 |
| F10 | Watchlist and alerts: `gui/page_lists.py:600,606`, `gui/page_item.py:776-789`, "Follow (watchlist)" menus (`page_lists.py:419`, `page_market.py:107`, `page_auctions.py:617`, `page_ingame.py:196`) | `watchlist` rows keyed by item and suffix only (no market, no region). The alert price is typed by the user | Not reproduced (read only) | Info: not per market. The watchlist does count as a list revision in listsync, but it does not carry rows of a stale context | Accept |
| F11 | `gui/page_lists.py:283-290` `_budget_changed` (flip_budget) | `prefs["flip_budget"]` and the Data.lua budget, from the spin box (not from rows) | n/a | Info | None. Not row based |

## Not covered

These were not audited as row-based economic writes, because they write no row data from a table:

- Settings and Simple settings writes.
- Tools events (`page_tools.py:407-414`).
- Validation test plans and evidence packages (`page_validation.py:170,226`).
- Crafting buyers (`page_crafting.py:656`: characters chosen in a menu, keyed by region only).
- `alerted()` (`core.py:428`).

## Suggested order

1. **F1** (buy list and purchases from the Market items row menu; the Opportunities half is fixed in the
   PR). The same bug as the PR. Separate ECO PR, which needs an economic review.
2. **F2 + F3** (crafting). Separate ECO PR with the same stamp, plus a confirmation for Clear.
3. **F4 + F5 + F9** (the region read at click time). One small PR: a region-changed signal that marks
   pages dirty and refreshes, or the region kept with the rows.
4. **F8**: economic reviewer decision.
5. **F6**: UX PR or accept. **F7, F10, F11**: no action.
