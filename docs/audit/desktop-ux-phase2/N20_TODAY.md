# N-20: Today of the new window

Branch `claude/ux-n20-today`, on top of N-25 (`claude/ux-n25-columnfit`, PR #187).
Design: [30_DISENO_FASE2.md](../desktop-ux/30_DISENO_FASE2.md) §4, §2.5, §2.6 and the
PO decisions of 24-12 (§14: D-F2-03, D-F2-04, D-F2-05, D-F2-06 and the added
criteria for N-20). Approved reference: prototype v2.3.1
(`docs/audit/desktop-ux/maquetas/v2_3_1/`).

## What changes

Only the new window (ShellWindow). `today/today` shows the new page
`gui/page_today.py` (`nav.SHELL_PAGES`); the classic Today (`page_home.py`) is
not made by the new window (`nav.REPLACED = {"home": "today"}`) and is unchanged
in the classic window.

From top to bottom:

1. **Header strip**: the sync stage (the same `SyncChip` and text as the top bar,
   the Sync card and Data › Status), the top risk you can act on ("Top risk
   (1 of N)"), and the next safe action with its button. One line from 1000 px
   of page width, two lines below.
2. **KPI strip (D-04)**: "Cash flow, 7 d" (CASH FLOW, the tooltip of
   `d04.CASH_FLOW_7D_TIP`, a click opens Results › Profit) and "Worth in your
   bags" (ESTIMATE). No net realised profit and no capital at cost before ECO-01;
   "Breakdown ▸" holds the other figures (listed now, sales after the cut,
   in-game scan, prices sent to the addon).
3. **Cards**, numbered in reading order (= tab order). Wide order (window ≥ 1440
   logical px): Priority actions · Risks you can act on · Sell opportunities ·
   Buy opportunities · Sync status. Below 1440 px Sell opportunities first. While
   Data.lua could not be written, Priority actions (Recover) first at every
   width, Sell opportunities right after it (order approved 21-12, prototype
   v2.3.1). The Investments card is not shown (D-F2-05): Results › Overview says
   it comes after the accounting fix (ECO-01).
   - **Priority actions** (`ActionList`): Recover / Type /reload / Download fresh
     data; your auctions to fix (Repost lower, Priced low, Let it expire) with
     "Open in My auctions"; price alerts; posting the sell queue. A post or
     repost is in "Postponed" with the reason while the stage is Saved, Writing,
     /reload pending or Error. With "load not confirmed" (D-06) the verb is
     "Check in AF-Sell, then post: …" and "Open Sell queue" stays.
   - **Risks you can act on** (`RiskList`, order of plan 25 §3.5): Data.lua not
     written, market data stale, a manual price of the sell queue older than
     14 days / 72 hours.
   - **Sell opportunities**: the Sell rows, with ColumnFit (N-25) and the
     priorities of §2.5 (D-F2-04): P1 Decision, Item, Units, Price, Expected
     gold and the "Queue" button; P2 Why; P3 Market (only when the rows are of
     more than one market); "Sells in 24 h" only in the Analyst view (P5). Enter
     or a double click opens the detail panel (every value, hidden ones
     included; Queue and Item sheet); Esc closes it and gives back the row.
     "Review sell list…" shows the classic summary (new, kept, left out, in
     conflict) and changes nothing without Confirm.
   - **Buy opportunities**: only the summary ("N flips offered · M held back"),
     the best flip, the one LOCKED notice, "Open Flips ›" and "Shopping list ›".
     N is the Buy badge's count (`flip_count`). No row and no Accept on Today.
   - **Sync status**: the stage, its text and next safe action, the market data
     age and the in-game scan; "I typed /reload" (pending), "Retry now" (error),
     "Open Data › Status".

Below 500 logical px of window height the Sell table shows 3 rows (5 below
700 px, else 8) and scrolls inside, so the cards below it stay within reach.

## No economic change

- The rows are `page_home.actions()` (the classic list), shared out between the
  cards by `split_rows` and tested row by row (`test_page_today.py`).
- Queue calls `Shared.queue_to_sell` with the row's own market and units (the
  classic row menu's path); Review sell list calls `queue_plan` / `apply_queue`
  with the same `wanted` rows as the classic button (tested). No price is sent.
- Nothing touches pricing, statistics, flips, budgets, the exports, the
  automatic-flip lock (`LockedNotice` only reads it), list sync or
  `flip_budget` / `home_market`.
- "Sells in 24 h" is the existing `sell_prob_24h` of `item_kpis`, read only.

## Region (D-F2-06, PR #186)

Today uses the stamped-region pattern of #186 (ECO-F4/F5/F9):

- `refresh()` takes the region on the GUI thread; the loader reads that region
  through `region_view` (a copy of `MarketData` with the region set); the rows
  are stamped with it (`_shown_region`);
- Queue and Review sell list compare the stamp with the active region at click
  time (`stale_region`) and again after the confirmation; another region writes
  nothing, says why in the status bar and reads again.

`region_view` / `stale_region` have #186's names and behaviour; the page takes
them from `core` when #186 is merged (`getattr(core, "region_view", …)`), so no
second implementation remains.

**Merge plan (after #186 is merged to main and main is merged into the UX line):**

1. The page picks `core.region_view` / `core.stale_region` by itself (checked
   in the trial: `page_today.region_view is core.region_view`).
2. Pass the stamp to the shared functions too (defence in depth, #186's
   signature): `queue_to_sell(..., region=self._shown_region or "")` and
   `apply_queue(plan, region=self._shown_region or "")`.
3. Connect `shared.region_changed` to a `_region_check` that disables Review
   sell list until the rows of the new region show (as #186's HomePage).
4. Run `tests/test_page_today.py` (its Queue test accepts the `region`
   argument), `tests/test_ux_regression.py` and `tests/test_eco_f459_region.py`.

**Trial merge (local only, not pushed, not part of this PR):** N-20 + #186
(`5ddb0b6`) merged with conflicts only in classic pages that the phase 1 line and
#186 both changed (`page_home.py`, `page_myauctions.py`, `page_portfolio.py`:
imports and the My auctions loader), none in N-20's files. With steps 2–3
applied: `test_page_today.py` 19/19, `test_ux_regression.py` 2/2,
`test_buylist_b1.py` 29/29, `test_eco_f459_region.py` 90/91. The one failure,
`test_app_apply_config_changes_the_region_at_run_time[reload_settings]`, is
between #186's test and the phase 1 code (N-05 added `preview_path_problem` to
`app.reload_settings`, which the test's extracted namespace lacks); N-20 does
not touch `app.py`. #186 needs that fix when it meets the phase 1 line.

## Measurements at the 9 sizes (offscreen, fictitious data)

`tests/test_ux_regression.py`, on `tools/ui_fake_data.py` with the scenario
"recent" of the prototype (two auctions to fix, the stage "written, load not
confirmed"). Logical px to scroll the page; 0 = visible at once. "What moved"
open is the first start of the new window (the prototype had no such card);
closed is after "Got it". The window carries the app's style sheet (dark
theme, its font sizes and paddings, as shipped): table text 13 px.

| Size (available) | Prototype v2.3.1: first Queue | N-20 first Queue, closed | N-20 first Queue, open | Sell rows visible at once (closed / open) | Priority actions card (closed / open) | Top risk · sync | Overflow window · page · table | P1 visible |
|---|---|---|---|---|---|---|---|---|
| 1280x720@100 | 0 | 0 | 0 | 5 / 5 | 0 / 67 | 0 · 0 | 0 · 0 · 0 | yes |
| 1280x720@125 | 0 | 0 | 0 | 3 / 3 | 21 / 177 | 0 · 0 | 0 · 0 · 0 | yes |
| 1280x720@150 | 100 | **0** | 40 | 3 / 0 | 117 / 289 | 0 · 0 | 0 · 0 · 0 | yes |
| 1366x768@100 | 0 | 0 | 0 | 5 / 5 | 0 / 19 | 0 · 0 | 0 · 0 · 0 | yes |
| 1366x768@125 | 0 | 0 | 0 | 5 / 3 | 17 / 173 | 0 · 0 | 0 · 0 · 0 | yes |
| 1366x768@150 | 68 | **0** | 0 | 3 / 1 | 85 / 241 | 0 · 0 | 0 · 0 · 0 | yes |
| 1920x1080@100 | 0 | 0 | 0 | 8 / 8 | 0 / 0 | 0 · 0 | 0 · 0 · 0 | yes |
| 1920x1080@125 | 0 | 0 | 0 | 8 / 3 | 0 / 0 | 0 · 0 | 0 · 0 · 0 | yes |
| 1920x1080@150 | 0 | 0 | 0 | 5 / 5 | 0 / 67 | 0 · 0 | 0 · 0 · 0 | yes |

- **First sell opportunity / first Queue**: 0 px at all 9 sizes with What moved
  closed (prototype: 7 of 9 at 0, at most 100 px). With What moved open (its
  card takes ≈ 150 px) 40 px at 853×432 and 0 at 911×464, below the
  prototype's 100 and 68.
- **First priority action**: its verb and button are the header's "Next safe
  action" at 0 px at every size (tested: the strip's action is the first
  priority action). The Priority actions card itself is under Sell
  opportunities below 1440 px, as approved (17–117 px with What moved closed).
- **Low windows (below 500 px of window height: 1280×720 at 125 / 150 %,
  1366×768 at 150 %)**: the two KPI figures and their breakdown move from under
  the header to under Sell opportunities (`KPI_BELOW_SELL`), so that the sell
  table is the first thing under the header. Same figures, same D-04 texts.
- **Main economic risk** and **sync stage**: 0 px at every size, the chip never
  cut; the top bar's chip too.
- **Inner table**: no sideways scroll, every P1 column at its full width, the
  font of the table not smaller than the page's or the application's (≥ 10 px).
- **Before (phase 1, the classic Today hosted, same data and sizes)**: the
  action table scrolled sideways at 1024×528, 853×432 and 911×464; at 853×432
  with What moved open no row was visible (105 px down), with it closed 2 rows
  (measured without the style sheet; with it the classic table is taller still).

Regressions, explained:

- **Fewer Sell rows at once at the larger sizes** (5 instead of the hosted
  table's 9 at 1280×672): the table shows 3/5/8 rows by window height and
  scrolls inside, so that the cards below (Priority actions, Risks) are within
  reach in low windows. "N rows · scroll the table for the rest" says so.
- **With What moved open** at 853×432 the first Queue needs 40 px: the card is
  shown until "Got it" (N-11), and it is not part of the prototype.
- **The KPI figures are lower in low windows** (under Sell opportunities): the
  price of the first Queue at 0 px there.
- **The header's next action and top risk wrap onto a second line** instead of
  being cut with "…" (tools/ui_matrix.py counts a cut label as truncated): the
  whole text is always readable, at the cost of one text line where it wraps.

## Clicks from Today for the daily operations

| Operation | Clicks | Prototype v2.3.1 |
|---|---|---|
| D1 Queue one row and see it in the Sell queue (Queue, then the toast's "Open Sell queue") | 2 | 2 (task 3) |
| D2 Queue every Sell row (Review sell list…, Confirm) | 2 | — |
| D3 Fix an auction (Open in My auctions) | 1 | 1 |
| D4 Review flips (Open Flips ›) | 1 | 1 |
| D5 Check the sync (Open Data › Status; the stage itself is on Today) | 1 | 1 |

## Tests

- `tests/test_page_today.py` (20): rules (split, order, postponed posts, D-06
  verb, risks), the page (classic rows row by row, same sync text in four places,
  D-04, error order, Queue with the row's market, Review sell list = classic
  plan, region stamp at click time and after Confirm, loader region, detail and
  Esc, columns and Analyst, the KPIs under Sell in a low window, the classic Today's elements and their equivalent).
- `tests/test_ux_regression.py` (2): the 9 sizes with What moved open and closed
  (three overflows, P1, font, the measurements above, compared with the
  prototype) and the clicks.
- Changed for the replaced page: `test_nav_inventory.py` (a classic page replaced
  in the new window, `nav.REPLACED`), `test_d04.py` and `test_shell.py` (KPIs of
  the new Today count as its figures), `test_sizes.py`, `test_fitcols.py`
  (`page_today.py` is a page of the new window and may use a new table key).
