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
   (1 of N)"), and the next safe action with its button. The next action's
   text wraps whole instead of being cut with "…" (measured, see below: it is
   on two lines at most sizes; design §4.1 asks for one line).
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
  `page_home.actions()` copies it into a Sell row only when the held row has it
  (only the new Today's loader adds it); the classic Today's held rows
  (portfolio holdings) never have it, so its rows, keys, columns and queue are
  unchanged (`test_the_classic_today_rows_are_unchanged`).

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
  `first_action_scroll` is asserted (review P2-5): measured at every size, and
  0 px where Priority actions is the first card with What moved closed.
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

### Error and stale-data scenarios (review P2-5)

`test_today_error_and_stale_at_the_nine_sizes` (same fake data and style
sheet). Error: Data.lua could not be written, so Recover is the first priority
action and Priority actions the first card at every width, Sell opportunities
right after it (order approved 21-12): the first Queue is lower than in the
scenario above. Stale data: the first priority action is "Download fresh market
data" (outside preview). Asserted in both: no overflow (window, page, table),
every P1 column visible at full width, the font not reduced, the top risk and
the sync stage at 0 px and not cut, the first priority action = the header's
next safe action (0 px), `first_action_scroll` measured; Error: Priority actions
first and its card at 0 px with What moved closed; stale: Sell first below
1440 px and the first Queue at 0 px with What moved closed. The first Queue in
Error is measured, not bounded (it follows the approved order).

**Error (Data.lua could not be written: Recover first at every width)**

| Size (available) | First Queue (closed / open) | First priority action card (closed / open) | Sell rows visible at once (closed / open) | Top risk · sync | Overflow window · page · table | P1 visible | Card order (closed) |
|---|---|---|---|---|---|---|---|
| 1280x720@100 | 0 / 130 | 0 / 0 | 2 / 0 | 0 · 0 | 0 · 0 · 0 | yes | actions · sell · risks · buy · sync |
| 1280x720@125 | 62 / 218 | 0 / 0 | 0 / 0 | 0 · 0 | 0 · 0 · 0 | yes | actions · sell · risks · buy · sync |
| 1280x720@150 | 173 / 345 | 0 / 45 | 0 / 0 | 0 · 0 | 0 · 0 · 0 | yes | actions · sell · risks · buy · sync |
| 1366x768@100 | 0 / 82 | 0 / 0 | 3 / 0 | 0 · 0 | 0 · 0 · 0 | yes | actions · sell · risks · buy · sync |
| 1366x768@125 | 96 / 252 | 0 / 0 | 0 / 0 | 0 · 0 | 0 · 0 · 0 | yes | actions · sell · risks · buy · sync |
| 1366x768@150 | 141 / 297 | 0 / 0 | 0 / 0 | 0 · 0 | 0 · 0 · 0 | yes | actions · sell · risks · buy · sync |
| 1920x1080@100 | 0 / 0 | 0 / 0 | 8 / 8 | 0 · 0 | 0 · 0 · 0 | yes | actions · sell · risks · buy · sync |
| 1920x1080@125 | 0 / 0 | 0 / 0 | 7 / 1 | 0 · 0 | 0 · 0 · 0 | yes | actions · sell · risks · buy · sync |
| 1920x1080@150 | 0 / 130 | 0 / 0 | 2 / 0 | 0 · 0 | 0 · 0 · 0 | yes | actions · sell · risks · buy · sync |

**Stale data (market data 30 h old, load not confirmed)**

| Size (available) | First Queue (closed / open) | First priority action card (closed / open) | Sell rows visible at once (closed / open) | Top risk · sync | Overflow window · page · table | P1 visible | Card order (closed) |
|---|---|---|---|---|---|---|---|
| 1280x720@100 | 0 / 0 | 0 / 63 | 5 / 5 | 0 · 0 | 0 · 0 · 0 | yes | sell · actions · risks · buy · sync |
| 1280x720@125 | 0 / 0 | 17 / 173 | 3 / 3 | 0 · 0 | 0 · 0 · 0 | yes | sell · actions · risks · buy · sync |
| 1280x720@150 | 0 / 36 | 113 / 285 | 3 / 0 | 0 · 0 | 0 · 0 · 0 | yes | sell · actions · risks · buy · sync |
| 1366x768@100 | 0 / 0 | 0 / 15 | 5 / 5 | 0 · 0 | 0 · 0 · 0 | yes | sell · actions · risks · buy · sync |
| 1366x768@125 | 0 / 0 | 17 / 173 | 5 / 3 | 0 · 0 | 0 · 0 · 0 | yes | sell · actions · risks · buy · sync |
| 1366x768@150 | 0 / 0 | 81 / 237 | 3 / 1 | 0 · 0 | 0 · 0 · 0 | yes | sell · actions · risks · buy · sync |
| 1920x1080@100 | 0 / 0 | 0 / 0 | 8 / 8 | 0 · 0 | 0 · 0 · 0 | yes | actions · risks · sell · buy · sync |
| 1920x1080@125 | 0 / 6 | 0 / 0 | 6 / 0 | 0 · 0 | 0 · 0 · 0 | yes | actions · risks · sell · buy · sync |
| 1920x1080@150 | 0 / 0 | 0 / 63 | 5 / 5 | 0 · 0 | 0 · 0 · 0 | yes | sell · actions · risks · buy · sync |

**Header lines of the next safe action** (closed = open at every size)

| Size | Load not confirmed | Error | Stale data |
|---|---|---|---|
| 1280x720@100 | 2 | 2 | 1 |
| 1280x720@125 | 2 | 2 | 1 |
| 1280x720@150 | 2 | 2 | 1 |
| 1366x768@100 | 2 | 2 | 1 |
| 1366x768@125 | 2 | 3 | 2 |
| 1366x768@150 | 2 | 2 | 1 |
| 1920x1080@100 | 1 | 2 | 1 |
| 1920x1080@125 | 2 | 2 | 1 |
| 1920x1080@150 | 2 | 2 | 1 |

Regressions, explained:

- **Fewer Sell rows at once at the larger sizes** (5 instead of the hosted
  table's 9 at 1280×672): the table shows 3/5/8 rows by window height and
  scrolls inside, so that the cards below (Priority actions, Risks) are within
  reach in low windows. "N rows · scroll the table for the rest" says so.
- **With What moved open** at 853×432 the first Queue needs 40 px: the card is
  shown until "Got it" (N-11), and it is not part of the prototype.
- **The KPI figures are lower in low windows** (under Sell opportunities): the
  price of the first Queue at 0 px there.
- **The header's next action wraps** instead of being cut with "…"
  (tools/ui_matrix.py counts a cut label as truncated): the whole text is
  always readable. Measured (table above, `header_lines`): with "load not
  confirmed" it is on **two lines at 8 of the 9 sizes** (one line only at
  1920×1080@100); with Error two lines at every size and three at
  1366×768@125; with stale data one line except 1366×768@125 (two). Design 30
  §4.1 asks for a one-line header: this does not meet it and needs the PO's
  explicit acceptance; the alternative is to keep the verb and its button on
  the line and move the detail to the tooltip.

## Differences from the prototype v2.3.1 (Today)

Listed explicitly (review P3-7); the design 30 (§4.1, approved) is followed
where the two differ:

1. **Card order.** Prototype, wide: Priority · Risks · **Buy · Sell** ·
   Investments · Sync, and with Error at ≥ 1440 px it keeps that order. N-20
   (design 30 §4.1): Priority · Risks · **Sell · Buy** · Sync; Sell first below
   1440 px; with Error, Priority actions then Sell at every width.
2. **Card numbers** start at 1 (prototype: 2, its header strip is 1).
3. **Investments card**: in the prototype; not shown in N-20 (D-F2-05),
   Results › Overview says it comes after ECO-01.
4. **Buy summary**: the prototype shows an "excluded" count, "Accepted, waiting
   for AF-Buy", watchlist alerts and the list's maximum cost; N-20 shows only
   "N flips offered · M held back", the best flip, the LOCKED notice and the two
   links. "Held back" is counted by Today (`opportunities(near=True,
   limit=300)` with the default grades), not from the same source as Flips
   (which applies the grade filter of prefs): the two numbers can differ until
   N-23 shares one count.
5. **Sell opportunities** lists the already-queued rows too ("In queue",
   disabled); the prototype lists only rows not yet queued ("Already queued
   items are under Priority actions").
6. **KPI strip**: the second KPI is "Worth in your bags" (ESTIMATE); design
   §4.1 has two figure-less slots "Net realised profit" / "Capital at cost —
   Available after the accounting fix (ECO-01)"; N-20 uses a one-line note
   instead. D-04-compliant; for the PO's awareness.
7. **"What moved"** (N-11) is not in the prototype; measured open and closed.
8. **Header strip**: two lines at most sizes (see above); the prototype's is
   one line.
9. **Preview**: the prototype has no preview mode. In preview N-20 never
   recommends "Download now" / "Update market data" (review P1-2): the stale
   data risk keeps the age and says "Downloads are off in preview: …".

## Clicks from Today for the daily operations

Counted, not assigned (review P3-8): `test_clicks_from_today_for_the_daily_operations`
sends each step as a real mouse click through Qt (`QTest.mouseClick`) on the
control the player uses (the Queue button drawn in the row included) and an
application event filter counts the clicks; the modal Confirm of Review sell
list is a stub that counts as one click. The counts below are the measured
ones (the test asserts them).

| Operation | Clicks | Prototype v2.3.1 |
|---|---|---|
| D1 Queue one row and see it in the Sell queue (Queue, then the toast's "Open Sell queue") | 2 | 2 (task 3) |
| D2 Queue every Sell row (Review sell list…, Confirm) | 2 | — |
| D3 Fix an auction (Open in My auctions) | 1 | 1 |
| D4 Review flips (Open Flips ›) | 1 | 1 |
| D5 Check the sync (Open Data › Status; the stage itself is on Today) | 1 | 1 |

## The `set_pro_view` abort in CI (review P2-4)

Dispatch run 51659020857 (head `d86f6c2`) died with `Fatal Python error:
Aborted` in `widgets.py:66 set_pro_view`, called from the old
`test_page_today.py:381`. What was done:

- **Reproduced locally once**: the CI order in one process
  (`tests/test_[a-o]* tests/test_page_today.py`, `-X faulthandler`, Python
  3.13 / PySide6 6.10.1, offscreen) at `d86f6c2` ended with `Fatal Python
  error: Segmentation fault` at the same frame (`widgets.py:66`, called from
  `test_page_today.py:381`). It is intermittent: 1 crash in 11 full ordered
  runs (1 of 1 plain; 0 of 1 with a trace written inside `set_pro_view`; 0 of 5
  under gdb; 0 of 4 with every widget walked after each test).
- **Where**: line 66 is the call `QApplication.allWidgets()` itself; no deeper
  Python frame and no "Garbage-collecting" marker, so the crash is inside the
  conversion of the C++ widget list into Python objects (each pointer without a
  wrapper is typed through its vtable): one pointer of the process's widget list
  was not a live widget at that moment. Walking every widget after each test
  never crashed, so it is a transient state inside the test (loads in worker
  threads, the previous test's window being disposed), not a widget left broken
  by an earlier test. Probes ruled out the obvious candidates: the Python
  wrappers of widgets deleted with `shiboken6.delete` (as `dispose()` does) and
  ColumnFit's references to Qt's own child widgets are invalidated correctly,
  and a garbage collection during the conversion does not happen (Python 3.12+
  collects only between bytecodes; a stress probe with cyclic garbage did not
  crash). The exact widget could not be identified (no native stack: the crash
  did not happen under gdb).
- **The same point also hung without `set_pro_view`**: the dispatch run of
  `7ad8d86` (51670369061), where the test no longer called it, stopped printing
  right after 52 % of the Linux suite (the position of `test_page_today.py`) and
  ran for more than 4 hours until it was cancelled. So the trigger is not
  `set_pro_view` itself but the state of the process at that point.
- **Mechanism found and fixed**: `Shared.background()` (every page load) ran
  `work()` in a worker thread and the worker dropped the last references to
  `work` / `done` / `failed`. When the page went away while its load ran (a
  window disposed: each test's `dispose()`, or the layout switched in the app),
  the page and the Python-owned Qt objects it held were destroyed **in the
  worker thread**. Qt objects must be destroyed on the window's thread; a widget
  destroyed elsewhere changes Qt's widget list while the window's thread reads
  it, which explains a crash inside `QApplication.allWidgets()` and a hang.
  `test_background_work_releases_gui_objects_on_the_gui_thread` shows it: before
  the fix a parentless `QLabel` held by such a "page" was destroyed in the
  worker (pool and plain thread); now `Shared` keeps the job's callables in
  `_jobs` until `_job_finished` runs on the window's thread. Same results, same
  order of the status message and `failed`. It cannot be proven that this was
  the exact object of the CI abort (no native stack), but it is a real
  cross-thread destruction on that path, fixed.
- **Hardening**: `set_pro_view()` and `reset_all_column_orders()` no longer convert
  every widget of the process. They walk the widgets they change, registered
  when made (weak sets): every `DataTable`, the analyst parts outside tables
  (`mark_pro_only`, the item sheet's cards) and the "Pro columns" boxes
  (`pro_toggle`), skipping the ones already deleted. Same effect on every live
  window (classic and new); the product path (header menu "Pro columns (every
  table)", Settings' switch) is the same function.
- **Tests**: `test_columns_and_analyst_sells_in_24h` calls the real
  `set_pro_view()` again (commit `ac0e883`'s bypass removed);
  `test_the_pro_columns_switch_walks_only_its_own_widgets` makes
  `QApplication.allWidgets()` raise and checks that the switch still reaches
  Today's table, an analyst part and a "Pro columns" box, and skips a deleted
  table. The full suite in CI (one process, Linux and Windows) is the check
  that the abort and the hang are gone; being intermittent, one green run does
  not prove it.

## Tests

- `tests/test_page_today.py` (22): rules (split, order, postponed posts, D-06
  verb, risks), the page (classic rows row by row, same sync text in four places,
  D-04, error order, Queue with the row's market, Review sell list = classic
  plan, region stamp at click time and after Confirm, loader region, detail and
  Esc, columns and Analyst with the real "Pro columns" switch and the values of
  "Sells in 24 h", the KPIs under Sell in a low window, the classic Today's
  elements and their equivalent), the classic Today's rows unchanged by the
  "Sells in 24 h" key, an in-game import reads a visible Today again.
- `tests/test_ux_regression.py` (4): the 9 sizes with What moved open and closed
  for "load not confirmed", Error and stale data (three overflows, P1, font, the
  measurements above, compared with the prototype) and the counted clicks.
- `tests/test_preview.py::test_new_today_recommends_no_download_in_preview`: no
  "Download now" / "Update market data" on the new Today in preview.
- Changed for the replaced page: `test_nav_inventory.py` (a classic page replaced
  in the new window, `nav.REPLACED`), `test_d04.py` and `test_shell.py` (KPIs of
  the new Today count as its figures), `test_sizes.py`, `test_fitcols.py`
  (`page_today.py` is a page of the new window and may use a new table key).
