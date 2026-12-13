# 12 — Review of the 286 Tuning Parameters

Phase 0 review, 13-12-2026 (answer to the user's external review, point 6). Source: `downloader/auction_forever/tuning.py` (286 `Param` entries, generated table below). **Nothing is removed or changed by this document.** Every removal or consolidation needs the dependency check of §3 and goes in its own PR.

## 1. Classes

| Class | Meaning | Who should see it |
|---|---|---|
| Player preference | What the player wants (targets, filters, display, notifications) | Player, main Settings |
| Risk constraint | A limit that protects gold, stock or data (caps, minimum margins, guards, backups) | Player, "Risk" group |
| Statistical calibration parameter | A number the model needs that data could estimate (windows, priors, shrinkage, thresholds of tests) | Advanced; the starred ones should be **fitted automatically** |
| Internal algorithm constant | Engineering plumbing (refresh periods, caches, profiling, batch sizes) | Not user-editable |
| Experimental | Switches and settings of a running test or of a challenger rule | Experiment panel only; removed when the test ends |
| Deprecated / redundant | Duplicates another parameter, contradicts it, or drives dead code | Candidate for consolidation or removal |

## 2. Summary

Classification was done per key by the lead from the label, the module it sets (`targets`) and the specialist findings; borderline cases are noted in the table.

| Class | Count |
|---|---|
| Player preference | 45 |
| Risk constraint | 45 |
| Statistical calibration parameter | 125 |
| Internal algorithm constant | 34 |
| Experimental | 14 |
| Deprecated / redundant | 23 |
| **Total** | **286** |

| Proposed action | Count |
|---|---|
| Keep; hide under Advanced | 98 |
| Keep, player-facing | 46 |
| Keep, player-facing (risk group) | 40 |
| Hide; not user-editable | 34 |
| ★ Automate calibration (fit on L1/L2 data) | 25 |
| Consolidate or remove after dependency check | 23 |
| Keep while the experiment runs; remove its UI after | 14 |
| Keep | 4 |
| Keep; make it a game fact (not editable) | 2 |

Main conclusions:

* Only **≈ 90 parameters (preferences + risk constraints) are decisions for the player.** The remaining ≈ 196 are statistics or engineering, and exposing them invites changes nobody can evaluate (Reconfigure already turns single noisy readings into setting changes, A3-42).
* **23 are deprecated or redundant**: four carry/wait costs, six residual values, two pairing slacks, two cancellation thresholds, two floor switches (A1-18, A1-19, A1-36, A2-06, A2-24). Consolidation targets: one `carry_cost_day`, one `residual_value_share` (per type), one `pairing_slack_h`, one `cancel_undercut`, one floor switch.
* **25 calibration parameters should be fitted, not typed** (shrinkage weights, priors, spreads, correlations, API lag): they have a likelihood or a holdout score that can choose them, with the value and its interval shown read-only.
* **14 are experimental**: the rules A/B, the old objective A/B, hidden flow, the sellplan DP, and the switches of the challenger rules (wall rule, gear prices, measured fill table). The challengers stay switchable as long as they are challengers to the Champion (cheapest − minimum step).
* `cut_faction` / `cut_neutral` are game facts, not preferences: keep them, make them read-only, and send them to Lua so the gear plan stops using a hard-coded 5 % (A1-12).

## 3. Dependency check required before any removal

For each candidate: (1) every module attribute in its `targets`; (2) whether it crosses the Python → Lua contract — today `wall_*` (via `broker_export.wall_settings`) and `gear_prices`, `gear_vendor_advice`, `gear_min_margin`, `gear_dump`, `gear_step_after` (via `gear_settings`) are read by Price Broker, so removing them needs an addon release; (3) `methodology.py` text and Settings tabs that name it; (4) saved user values in `settings.json` (a removed key must be ignored, not crash); (5) tests that set it. A removal PR lists all five and keeps the old key readable for one release.

## 4. Proposed order (later PRs, not Phase 0)

1. Make game facts and data-safety values read-only (cuts, `promise_out_of_sample`).
2. Consolidate the duplicated constants listed above, each into one parameter, behind the same default (no behaviour change), with tests showing identical outputs.
3. Move statistical and internal parameters out of the main Settings into Advanced / hidden.
4. Automate the 25 starred calibration parameters one family at a time, each a separate statistical PR with a holdout comparison.
5. Remove the experimental ones when their test ends.

## 5. Full table
### Player preference

| Group | Key | Label | Default | Proposed action | Note |
|---|---|---|---|---|---|
| sell | `sell_target` | Chance to sell aimed at | 0.8 | Keep, player-facing |  |
| sell | `ev_per_hour` | Also give the most gold per hour | True | Keep, player-facing |  |
| sell | `objective` | Recommended price aims for | 2 | Keep, player-facing |  |
| timing | `timing_horizon` | Timing advice for the price that sells within | 8 | Keep, player-facing |  |
| timing | `timing_on` | Advise when to sell | True | Keep, player-facing |  |
| timing | `stuck_after` | Sell faster after unsold in a row | 2 | Keep, player-facing |  |
| timing | `unsold_days` | Count my unsold auctions over | 60 | Keep, player-facing |  |
| timing | `dp_scope` | Price / listing / wait plan for | 1 | Keep, player-facing |  |
| flip | `flip_capital` | Capital for flipping | 0 | Keep, player-facing |  |
| flip | `flip_auto_buy_list` | Send every clear flip to the Buy tab | True | Keep, player-facing |  |
| flip | `flip_capital_auto` | Capital 0 = my gold and holdings | True | Keep, player-facing |  |
| flip | `myflip_history_days` | My flips: show flips of the last (days) | 90 | Keep, player-facing |  |
| flip | `myflip_only_planned` | My flips: only purchases with a resale price | False | Keep, player-facing |  |
| advice | `cheap_factor` | Priced low below | 0.85 | Keep, player-facing |  |
| advice | `ending_hours` | Let it run when it ends within | 2.0 | Keep, player-facing |  |
| advice | `stale_minutes` | Data is old after | 90 | Keep, player-facing |  |
| advice | `notify_flips` | Notify good flips | True | Keep, player-facing |  |
| advice | `notify_min_profit` | Notify flips from | 50000 | Keep, player-facing |  |
| advice | `sellres_days` | Selling results: posts of the last (days) | 30 | Keep, player-facing |  |
| advice | `sellres_baseline_undercut` | Selling results: without the app you would undercut by | 0.0 | Keep, player-facing |  |
| patterns | `price_effect` | Hour/weekday price effect shown from | 0.03 | Keep, player-facing |  |
| patterns | `demand_effect` | Hour demand effect shown from | 0.15 | Keep, player-facing |  |
| gold | `gold_days` | Gold page opens with the last (days) | 30 | Keep, player-facing |  |
| gold | `gold_own_transfers` | Gold moved between your characters is a transfer | True | Keep, player-facing |  |
| gold | `gold_count_untracked` | Count untracked gold as income / expense | False | Keep, player-facing |  |
| gold | `gold_min_play_hours` | Gold per hour shown from (hours played) | 0.5 | Keep, player-facing |  |
| gold | `gold_hourly_days` | Bars per hour for periods up to (days) | 3 | Keep, player-facing |  |
| gold | `gold_weekly_days` | Bars per week for periods from (days) | 120 | Keep, player-facing |  |
| gold | `gold_max_bars` | Most bars in a chart | 2000 | Keep, player-facing |  |
| gold | `gold_top_items` | Top items listed | 25 | Keep, player-facing |  |
| gold | `gold_max_lines` | Characters drawn as lines of their own | 8 | Keep, player-facing |  |
| craft | `craft_sell_hours` | Value crafted items at the price that sells within | 8 | Keep, player-facing |  |
| craft | `craft_use_vendor` | Buy reagents from vendors when cheaper | True | Keep, player-facing |  |
| craft | `craft_subtract_held` | Craft list: buy only what I do not hold | True | Keep, player-facing |  |
| craft | `craft_count_disenchant` | Count disenchanting as a use | True | Keep, player-facing |  |
| craft | `craft_min_profit` | Profit filter in gold: at least | 0 | Keep, player-facing |  |
| craft | `craft_min_margin` | Profit filter in %: at least | 0.1 | Keep, player-facing |  |
| craft | `craft_trainer_if_no_item` | Unknown recipes with no recipe item count as trainer recipes | True | Keep, player-facing |  |
| craft | `shuffle_after_cut` | Crafting Shuffle: value disenchanting materials after the AH cut | True | Keep, player-facing |  |
| craft | `shuffle_min_profit` | Crafting Shuffle: "Only profitable" margin per craft at least | 0 | Keep, player-facing |  |
| craft | `shuffle_min_margin` | Crafting Shuffle: "Only profitable" margin % at least | 0.0 | Keep, player-facing |  |
| sell | `gear_vendor_advice` | Gear: say Vendor / Disenchant when posting does not pay | True | Keep, player-facing |  |
| craft | `craft_floor` | Price Broker: never sell what I craft below its cost | True | Keep, player-facing |  |
| craft | `craft_floor_margin` | Crafting floor: minimum profit over the cost | 0.0 | Keep, player-facing |  |
| craft | `craft_floor_wait` | Crafting floor above the cheapest auction: Wait | True | Keep, player-facing |  |

### Risk constraint

| Group | Key | Label | Default | Proposed action | Note |
|---|---|---|---|---|---|
| sell | `market_floor` | Never price far below the cheapest listing | True | Keep, player-facing (risk group) |  |
| sell | `max_undercut` | Undercut the cheapest listing by at most | 0.0 | Keep, player-facing (risk group) |  |
| sell | `min_chance_2h` | Balanced: 2 h listing sells with at least | 0.25 | Keep, player-facing (risk group) |  |
| sell | `min_chance_8h` | Balanced: 8 h listing sells with at least | 0.4 | Keep, player-facing (risk group) |  |
| sell | `min_chance_24h` | Balanced: 24 h listing sells with at least | 0.6 | Keep, player-facing (risk group) |  |
| sell | `follow_up_limit` | Follow a dearer market at most (above P90) | 1.0 | Keep, player-facing (risk group) |  |
| sell | `queue_top_min_chance` | First in the queue only with a chance of at least | 0.25 | Keep, player-facing (risk group) |  |
| sell | `reserve_rule` | Wait under the reserve price | True | Keep, player-facing (risk group) |  |
| sell | `reserve_cap_q` | Reserve price: at most this sales percentile | 75 | Keep, player-facing (risk group) |  |
| timing | `queue_max_h` | Waiting for cheaper units: at most | 72 | Keep, player-facing (risk group) |  |
| own | `rec_journal` | Keep a journal of the recommended prices | True | Keep | data-safety |
| own | `rec_journal_days` | Journal kept for (days) | 90 | Keep | data-safety |
| flip | `flip_min_roi` | Minimum return | 0.1 | Keep, player-facing (risk group) |  |
| flip | `flip_min_profit` | Minimum profit | 10000 | Keep, player-facing (risk group) |  |
| flip | `flip_max_half_life` | Price must come back within | 48.0 | Keep, player-facing (risk group) |  |
| flip | `flip_horizon` | Sell again within | 24 | Keep, player-facing (risk group) |  |
| flip | `flip_demand_share` | Buy at most (share of a day) | 0.3 | Keep, player-facing (risk group) |  |
| flip | `flip_kelly` | Kelly fraction | 0.25 | Keep, player-facing (risk group) |  |
| flip | `flip_item_share` | At most per item (share of capital) | 0.25 | Keep, player-facing (risk group) |  |
| flip | `flip_cvar_q` | Bad case = worst | 0.1 | Keep, player-facing (risk group) |  |
| flip | `vendor_min_profit` | Vendor flips: minimum profit | 100 | Keep, player-facing (risk group) |  |
| flip | `spread_min_roi` | Between auction houses: minimum return | 0.15 | Keep, player-facing (risk group) |  |
| flip | `flip_kelly_cap` | Kelly: at most (share of capital) | 1.0 | Keep, player-facing (risk group) |  |
| flip | `flip_kelly_z` | Kelly: bet on the low end of the chance (z) | 1.28 | Keep, player-facing (risk group) |  |
| flip | `flip_fdr` | False flips allowed (share) | 0.1 | Keep, player-facing (risk group) |  |
| flip | `budget_min_prob` | Budget picker: chance to sell at least | 0.5 | Keep, player-facing (risk group) |  |
| flip | `budget_prob_weight` | Budget picker: weight of the chance to sell | 1.0 | Keep, player-facing (risk group) |  |
| flip | `budget_few_items` | Budget picker: fewer flips, giving up at most | 0.1 | Keep, player-facing (risk group) |  |
| flip | `budget_item_share` | Budget picker: at most per flip (share of budget) | 1.0 | Keep, player-facing (risk group) |  |
| flip | `budget_allow_partial` | Budget picker: buy part of a flip | True | Keep, player-facing (risk group) |  |
| flip | `budget_only_clear` | Budget picker: only flips that pass every check | True | Keep, player-facing (risk group) |  |
| flip | `budget_risk_weight` | Budget picker: weight of the bad case | 0.5 | Keep, player-facing (risk group) |  |
| work | `backup_every_hours` | Back up the database every (hours) | 24 | Keep | data-safety |
| work | `backup_keep` | Backups kept | 3 | Keep, player-facing | raise default and never rotate good copies out (A2-32) |
| work | `backup_check` | Check every backup | True | Keep | data-safety |
| craft | `craft_buy_slack` | Buy list: pay up to the book price plus | 0.05 | Keep, player-facing (risk group) |  |
| sell | `wall_guard` | Wall rule: units before the wall at most | 0.25 | Keep, player-facing (risk group) |  |
| sell | `wall_cap` | Wall rule: never above the P75 of sales | True | Keep, player-facing (risk group) |  |
| sell | `wall_batch` | Wall rule: warn when posting more than sells in time | True | Keep, player-facing (risk group) |  |
| sell | `gear_min_margin` | Gear: expected gold must beat vendor / disenchant by | 0 | Keep, player-facing (risk group) |  |
| craft | `craft_risk_confidence` | Price risk: profit reached with this chance | 0.8 | Keep, player-facing (risk group) |  |
| craft | `craft_risk_cap_buy` | Price risk: Broker Buy never pays far above the usual price | True | Keep, player-facing (risk group) |  |
| craft | `craft_risk_cap` | Price risk: Broker Buy limit at most the usual price plus | 0.15 | Keep, player-facing (risk group) |  |
| craft | `shuffle_only_robust` | Crafting Shuffle: "Only profitable" needs the margin at the chance above | True | Keep, player-facing (risk group) |  |
| craft | `craft_floor_deposit` | Crafting floor: include the deposit | True | Keep, player-facing (risk group) |  |

### Statistical calibration parameter

| Group | Key | Label | Default | Proposed action | Note |
|---|---|---|---|---|---|
| sell | `bait_skip` | Ignore bait: cheapest share of a day of sales | 0.1 | Keep; hide under Advanced |  |
| sell | `floor_q` | Never below this percentile of recent sales | 0.25 | Keep; hide under Advanced |  |
| sell | `engine_days` | History used by the model | 28 | Keep; hide under Advanced |  |
| sell | `half_life_days` | Weight halves every | 7.0 | ★ Automate calibration (fit on L1/L2 data) |  |
| sell | `hour_spread` | Same hour of the day +- | 1 | Keep; hide under Advanced |  |
| sell | `min_windows` | Windows needed | 20 | Keep; hide under Advanced |  |
| sell | `min_coverage` | Scans needed in a window | 0.8 | Keep; hide under Advanced |  |
| sell | `k_shrink` | Pull toward the region (K) | 20.0 | ★ Automate calibration (fit on L1/L2 data) |  |
| sell | `min_engine_units` | Sales needed to run the model | 5 | Keep; hide under Advanced |  |
| sell | `own_weight` | Weight of my results | 5.0 | ★ Automate calibration (fit on L1/L2 data) |  |
| sell | `cut_faction` | Auction house cut (faction) | 0.05 | Keep; make it a game fact (not editable) | game rule; must also reach Lua (A1-12) |
| sell | `cut_neutral` | Auction house cut (neutral) | 0.15 | Keep; make it a game fact (not editable) | game rule; must also reach Lua (A1-12) |
| sell | `reserve_days` | Reserve price: days looked ahead | 3 | Keep; hide under Advanced |  |
| sell | `reserve_sales_anchor` | Reserve price: usual level from the sales | True | Keep; hide under Advanced |  |
| sell | `liq_days` | Liquidation value: days of sales at the 24 h price | 3.0 | Keep; hide under Advanced |  |
| timing | `slot_step` | Later today: try every | 3 | Keep; hide under Advanced |  |
| timing | `max_wait_days` | Look ahead up to | 3 | Keep; hide under Advanced |  |
| timing | `trend_trust` | Share of the 7-day trend expected to go on | 0.5 | Keep; hide under Advanced |  |
| timing | `weekday_weeks` | Weekday effect: weeks needed | 4 | Keep; hide under Advanced |  |
| timing | `weekday_agree` | Weekday effect: weeks that agree | 0.75 | Keep; hide under Advanced |  |
| timing | `weekday_min` | Weekday effect: at least | 0.03 | Keep; hide under Advanced |  |
| timing | `queue_recheck_h` | Wait when the time cannot be counted | 6 | Keep; hide under Advanced |  |
| classic | `window_days` | Statistics window | 14 | Keep; hide under Advanced |  |
| classic | `prior_k` | Price curve prior (units) | 5 | Keep; hide under Advanced |  |
| classic | `outlier_factor` | Ignore listings above x P50 | 3.0 | Keep; hide under Advanced |  |
| classic | `trend_alert` | Trend arrow beyond | 0.15 | Keep; hide under Advanced |  |
| classic | `smooth_hours` | Smoothed sales: prior weight | 72.0 | Keep; hide under Advanced |  |
| classic | `bait_share` | Usual price: units to buy | 0.1 | Keep; hide under Advanced |  |
| own | `exact_clock` | Unknown ends: use the listing time | True | Keep; hide under Advanced |  |
| own | `last_share` | Unknown ends: share bought when it could also have run out | 0.2 | ★ Automate calibration (fit on L1/L2 data) |  |
| own | `max_post_gap` | Unknown ends: picture gap trusted (hours) | 2.0 | Keep; hide under Advanced |  |
| own | `ingame_timing` | Time the auctions with the in-game scans | True | Keep; hide under Advanced |  |
| own | `api_lag_auto` | Measure the delay of the API pictures | True | Keep; hide under Advanced |  |
| own | `api_lag_min` | Delay of the API pictures when not measured (minutes) | 0.0 | ★ Automate calibration (fit on L1/L2 data) |  |
| own | `lag_scans` | Delay: in-game scans combined | 10 | Keep; hide under Advanced |  |
| own | `wait_final_h` | In-game scans: wait for the next API picture (hours) | 6.0 | Keep; hide under Advanced |  |
| own | `calib_method` | Correction of the chances | 3 | ★ Automate calibration (fit on L1/L2 data) |  |
| own | `holdout_share` | Check: newest share of auctions kept aside | 0.3 | Keep; hide under Advanced |  |
| own | `holdout_min` | Check: kept auctions needed to decide | 40 | Keep; hide under Advanced |  |
| own | `survival_mode` | Hazard model of the time to sell | 1 | Keep; hide under Advanced |  |
| own | `survival_min_cases` | Hazard model: auctions needed | 60 | Keep; hide under Advanced |  |
| own | `survival_ridge` | Hazard model: shrinkage of the slopes | 1.0 | ★ Automate calibration (fit on L1/L2 data) |  |
| own | `grade_mode` | Confidence grade from | 1 | Keep; hide under Advanced |  |
| own | `grade_ece_a` | Grade A: chance error at most | 0.05 | Keep; hide under Advanced |  |
| own | `grade_ece_b` | Grade B: chance error at most | 0.1 | Keep; hide under Advanced |  |
| own | `grade_min_a` | Grade A: kept auctions at least | 100 | Keep; hide under Advanced |  |
| own | `grade_min_b` | Grade B: kept auctions at least | 30 | Keep; hide under Advanced |  |
| own | `journal_match` | Promise check: post price within | 0.02 | Keep; hide under Advanced |  |
| own | `backtest_truth` | Backtest: use what really happened | 1 | Keep; hide under Advanced |  |
| own | `isotonic_min_cases` | Cases needed to recalibrate | 60 | Keep; hide under Advanced |  |
| own | `own_sigma_market` | My results: auction house spread | 1.0 | ★ Automate calibration (fit on L1/L2 data) |  |
| own | `own_sigma_item` | My results: item spread | 0.7 | ★ Automate calibration (fit on L1/L2 data) |  |
| own | `own_days` | My results: history | 60 | Keep; hide under Advanced |  |
| own | `own_half_life` | My results: weight halves every | 21.0 | Keep; hide under Advanced |  |
| own | `grade_pool` | Confidence: pool items of the same kind | True | Keep; hide under Advanced |  |
| own | `grade_pool_k` | Confidence: weight of the item class (K) | 20.0 | ★ Automate calibration (fit on L1/L2 data) |  |
| own | `grade_a_n` | Grade A: sales (pooled) at least | 100 | Keep; hide under Advanced |  |
| own | `grade_b_n` | Grade B: sales (pooled) at least | 30 | Keep; hide under Advanced |  |
| own | `grade_a_days` | Grade A: history at least (days) | 7 | Keep; hide under Advanced |  |
| own | `grade_a_width` | Grade A: price interval at most | 0.2 | Keep; hide under Advanced |  |
| own | `grade_b_width` | Grade B: price interval at most | 0.35 | Keep; hide under Advanced |  |
| own | `sale_check_correct` | Sale check: correct the demand | True | ★ Automate calibration (fit on L1/L2 data) |  |
| own | `sale_check_min` | Sale check: auctions needed | 30 | Keep; hide under Advanced |  |
| own | `check_days` | Checks: days looked at | 30 | Keep; hide under Advanced |  |
| own | `expiry_clock` | Use the expiry clock | True | Keep; hide under Advanced |  |
| flip | `flip_z` | Cheaper than fair value by (z) | 3.0 | Keep; hide under Advanced |  |
| flip | `flip_concentration` | Wall: one seller owns more than | 0.5 | Keep; hide under Advanced |  |
| flip | `flip_fair_days` | Fair value history | 30 | Keep; hide under Advanced |  |
| flip | `flip_fill` | Weigh flips by how often they are still there | True | Keep; hide under Advanced |  |
| flip | `flip_fill_prior` | Fill share: weight of the market average (tries) | 4.0 | ★ Automate calibration (fit on L1/L2 data) |  |
| flip | `flip_fill_days` | Fill share: Broker Buy searches of the last (days) | 30 | Keep; hide under Advanced |  |
| flip | `flip_fair_robust` | Fair value ignores one-off dips | True | Keep; hide under Advanced |  |
| flip | `flip_hampel_window` | Dip filter: neighbours each side | 3 | Keep; hide under Advanced |  |
| flip | `flip_hampel_k` | Dip filter: robust deviations | 3.0 | Keep; hide under Advanced |  |
| flip | `flip_min_history` | Days of prices needed | 14 | Keep; hide under Advanced |  |
| flip | `flip_kendall` | Correct the half-life for short histories | True | Keep; hide under Advanced |  |
| flip | `flip_fair_source` | Fair value from | 1 | Keep; hide under Advanced |  |
| flip | `flip_fair_sales_days` | Fair value from sales: days with sales needed | 10 | Keep; hide under Advanced |  |
| flip | `myflip_group_minutes` | My flips: one flip = purchases within (minutes) | 60 | Keep; hide under Advanced |  |
| flip | `myflip_fail_days` | My flips: failed when unsold after | 7 | Keep; hide under Advanced |  |
| flip | `myflip_max_expiries` | My flips: failed after expired auctions | 3 | Keep; hide under Advanced |  |
| flip | `myflip_min_roi` | My flips: succeeded from a return of | 0.0 | Keep; hide under Advanced |  |
| patterns | `min_days_hours` | Days for hour patterns | 14 | Keep; hide under Advanced |  |
| patterns | `min_days_weekdays` | Days for weekday patterns | 28 | Keep; hide under Advanced |  |
| patterns | `exclude_events` | Leave event days out of usual prices | True | Keep; hide under Advanced |  |
| gold | `gold_session_idle` | A session without logout ends after (minutes) | 30.0 | Keep; hide under Advanced |  |
| gold | `gold_match_seconds` | In game: an action explains a change of gold for (seconds) | 10 | Keep; hide under Advanced |  |
| craft | `craft_deposit_rate` | Deposit when unknown (of the vendor price / 12 h) | 0.15 | Keep; hide under Advanced |  |
| craft | `craft_held_value` | Reagents I hold cost what they would sell for | True | Keep; hide under Advanced |  |
| craft | `craft_output_book` | Crafted items sell after the listings at or below their price | True | Keep; hide under Advanced |  |
| craft | `shuffle_slow_days` | Crafting Shuffle: materials are slow to sell after (days) | 3.0 | Keep; hide under Advanced |  |
| sell | `fill_days` | Measured chances: days of history | 14 | Keep; hide under Advanced |  |
| sell | `fill_sample_h` | Measured chances: one test every (hours) | 6 | Keep; hide under Advanced |  |
| sell | `fill_levels` | Measured chances: price levels tried | 5 | Keep; hide under Advanced |  |
| sell | `fill_min_sales` | Measured chances: sales a material needs | 50 | Keep; hide under Advanced |  |
| sell | `fill_prior` | Measured chances: tries before a bucket counts fully | 20.0 | ★ Automate calibration (fit on L1/L2 data) |  |
| sell | `fill_own_sigma` | Measured chances: how far my posts may move them | 0.7 | ★ Automate calibration (fit on L1/L2 data) |  |
| sell | `wall_levels` | Wall rule: price levels looked at | 10 | Keep; hide under Advanced |  |
| sell | `wall_cover` | Wall rule: listing time covers the expected wait x | 1.5 | Keep; hide under Advanced |  |
| sell | `gear_variant_weight` | Gear: auctions of the item + suffix worth its estimate | 5.0 | ★ Automate calibration (fit on L1/L2 data) |  |
| sell | `gear_item_weight` | Gear: auctions of the item worth its class | 10.0 | ★ Automate calibration (fit on L1/L2 data) |  |
| sell | `gear_suffix_strength` | Gear: auctions before a suffix effect counts fully | 50.0 | ★ Automate calibration (fit on L1/L2 data) |  |
| sell | `gear_price_weight` | Gear: sales of the item + suffix worth its price estimate | 5.0 | ★ Automate calibration (fit on L1/L2 data) |  |
| sell | `gear_own_weight` | Gear: weight of the estimate against my results | 10.0 | ★ Automate calibration (fit on L1/L2 data) |  |
| sell | `gear_own_market_weight` | Gear: my auctions before my offset counts fully | 20.0 | ★ Automate calibration (fit on L1/L2 data) |  |
| sell | `gear_own_days` | Gear: days of my results read | 60 | Keep; hide under Advanced |  |
| sell | `gear_dump` | Gear: do not follow a cheapest auction below the usual price x | 0.8 | Keep; hide under Advanced |  |
| sell | `gear_cap_ratio` | Gear: cap without a P75 = usual price x | 1.25 | Keep; hide under Advanced |  |
| sell | `gear_step_after` | Gear: unsold in a row before the price steps down | 2 | Keep; hide under Advanced |  |
| sell | `gear_step` | Gear: each step down | 0.1 | Keep; hide under Advanced |  |
| craft | `craft_risk_days` | Price risk: days of prices read | 14 | Keep; hide under Advanced |  |
| craft | `craft_risk_min_days` | Price risk: days needed for an item's own volatility | 5 | Keep; hide under Advanced |  |
| craft | `craft_risk_default_vol` | Price risk: volatility of an item with little history | 0.15 | ★ Automate calibration (fit on L1/L2 data) |  |
| craft | `craft_risk_min_vol` | Price risk: lowest volatility used | 0.02 | Keep; hide under Advanced |  |
| craft | `craft_risk_reversion` | Price risk: share of a price gap left after a day | 0.7 | ★ Automate calibration (fit on L1/L2 data) |  |
| craft | `craft_risk_buy_days` | Price risk: days until the reagents are bought | 1.0 | Keep; hide under Advanced |  |
| craft | `craft_risk_sell_days` | Price risk: days until what you make is sold | 2.0 | Keep; hide under Advanced |  |
| craft | `craft_risk_mat_corr` | Price risk: correlation between reagents | 0.15 | ★ Automate calibration (fit on L1/L2 data) |  |
| craft | `craft_risk_value_corr` | Price risk: correlation of reagents and crafted item | 0.3 | ★ Automate calibration (fit on L1/L2 data) |  |
| craft | `craft_risk_shuffle_corr` | Price risk: correlation of reagents and disenchanting materials | 0.45 | ★ Automate calibration (fit on L1/L2 data) |  |
| craft | `craft_risk_band` | Price risk: cheap / expensive beyond | 0.1 | Keep; hide under Advanced |  |
| craft | `craft_floor_recorded` | Crafting floor: use the cost when I crafted it | True | Keep; hide under Advanced |  |
| craft | `craft_floor_current` | Crafting floor: else today's material cost | True | Keep; hide under Advanced |  |
| craft | `craft_floor_days` | Crafting floor: crafts remembered for | 30 | Keep; hide under Advanced |  |
| craft | `craft_floor_buy_days` | Crafting floor: reagents bought count at the price paid for | 30 | Keep; hide under Advanced |  |

### Internal algorithm constant

| Group | Key | Label | Default | Proposed action | Note |
|---|---|---|---|---|---|
| sell | `own_out_of_book` | Leave my own auctions out of the competition | True | Hide; not user-editable |  |
| own | `calibration_cases` | Auctions checked per day | 1000 | Hide; not user-editable |  |
| own | `calibration_hours` | Check every | 20 | Hide; not user-editable |  |
| own | `promise_horizon` | Promised vs achieved: tile horizon | 0 | Hide; not user-editable |  |
| own | `backtest` | Backtest the price settings | True | Hide; not user-editable |  |
| own | `backtest_cases` | Backtest: moments replayed | 200 | Hide; not user-editable |  |
| own | `backtest_hours` | Backtest: horizon (hours) | 8 | Hide; not user-editable |  |
| gold | `gold_keep_days` | In game: keep gold changes for (days) | 400 | Hide; not user-editable |  |
| gold | `gold_max_rows` | In game: at most rows per character | 60000 | Hide; not user-editable |  |
| work | `addon_check_minutes` | Check the addon files every (minutes) | 5 | Hide; not user-editable | operations / UI plumbing |
| work | `sync_api_late_intervals` | Download button orange after (intervals) | 2.0 | Hide; not user-editable | operations / UI plumbing |
| work | `sync_ingame_fresh_hours` | Import in-game button green for | 2.0 | Hide; not user-editable | operations / UI plumbing |
| work | `sync_ingame_old_hours` | Import in-game button red after | 24.0 | Hide; not user-editable | operations / UI plumbing |
| work | `addon_update_check_hours` | Check GitHub for new addon versions every | 1.0 | Hide; not user-editable | operations / UI plumbing |
| work | `stats_min_gap_minutes` | Pause between two statistics runs (minutes) | 0 | Hide; not user-editable | operations / UI plumbing |
| work | `busy_seconds` | A write waits for another one up to (seconds) | 600 | Hide; not user-editable | operations / UI plumbing |
| work | `log_seconds` | Log line of a running task every (seconds) | 5 | Hide; not user-editable | operations / UI plumbing |
| work | `profile_sample_seconds` | Profiling: look at a task every (seconds) | 0.5 | Hide; not user-editable | operations / UI plumbing |
| work | `profile_flush_seconds` | Profiling: rewrite a running report every (seconds) | 30 | Hide; not user-editable | operations / UI plumbing |
| work | `profile_min_seconds` | Profiling: keep reports of runs from (seconds) | 2.0 | Hide; not user-editable | operations / UI plumbing |
| work | `profile_keep` | Profiling: reports kept | 200 | Hide; not user-editable | operations / UI plumbing |
| work | `profile_cprofile` | Profiling: count every function call (cProfile) | True | Hide; not user-editable | operations / UI plumbing |
| work | `window_write_seconds` | Window writes wait at most (seconds) | 0.5 | Hide; not user-editable | operations / UI plumbing |
| work | `light_refresh_seconds` | Data status light: check every (seconds) | 1.0 | Hide; not user-editable | operations / UI plumbing |
| work | `light_delay_seconds` | Data status light: ignore work shorter than (seconds) | 0.7 | Hide; not user-editable | operations / UI plumbing |
| work | `recalibrate_on_own_results` | Recalibrate after new sales of yours | True | Hide; not user-editable | operations / UI plumbing |
| work | `house_cache` | Keep unchanged realm houses between statistics runs | True | Hide; not user-editable | operations / UI plumbing |
| craft | `craft_batch` | Find the best number of crafts | True | Hide; not user-editable |  |
| craft | `craft_batch_max` | Best batch: most crafts tried | 20 | Hide; not user-editable |  |
| sell | `fill_items` | Measured chances: materials read | 300 | Hide; not user-editable |  |
| sell | `fill_refresh_h` | Measured chances: rebuild the table every | 24 | Hide; not user-editable |  |
| craft | `craft_risk` | Price risk: count how much material prices swing | True | Hide; not user-editable |  |
| work | `perf_keep` | Job runs kept in the performance history | 2000 | Hide; not user-editable | operations / UI plumbing |
| work | `perf_slow_wait` | Database wait shown as slow (seconds) | 30 | Hide; not user-editable | operations / UI plumbing |

### Experimental

| Group | Key | Label | Default | Proposed action | Note |
|---|---|---|---|---|---|
| timing | `dp_horizon` | Plan: hours ahead | 72 | Keep while the experiment runs; remove its UI after |  |
| timing | `dp_step` | Plan: hours between decisions | 2 | Keep while the experiment runs; remove its UI after |  |
| own | `ab_share` | A/B test: share of items in arm B | 0.2 | Keep while the experiment runs; remove its UI after |  |
| own | `ab_objective_b` | A/B test: arm B aims for | 0 | Keep while the experiment runs; remove its UI after |  |
| own | `hidden_flow` | Add the demand the hourly downloads miss | False | Keep while the experiment runs; remove its UI after |  |
| own | `hidden_sold_share` | Hidden flow: share bought | 0.5 | Keep while the experiment runs; remove its UI after |  |
| sell | `rules_ab` | A/B test: new sell rules against the old one | True | Keep while the experiment runs; remove its UI after |  |
| sell | `rules_ab_share` | A/B test: share of the items priced the old way | 0.5 | Keep while the experiment runs; remove its UI after |  |
| sell | `rules_ab_days` | A/B test: length | 14 | Keep while the experiment runs; remove its UI after |  |
| sell | `fill_measured` | Measured chances to sell (materials) | True | Keep while the experiment runs; remove its UI after |  |
| sell | `fill_replace` | Show the measured chances instead of the model's | True | Keep while the experiment runs; remove its UI after |  |
| sell | `wall_rule` | Materials: post under the wall, not the cheapest | True | Keep while the experiment runs; remove its UI after |  |
| sell | `wall_duration` | Wall rule: Duration Auto covers the expected wait | True | Keep while the experiment runs; remove its UI after |  |
| sell | `gear_prices` | Gear: prices and chances by item and suffix | True | Keep while the experiment runs; remove its UI after |  |

### Deprecated / redundant

| Group | Key | Label | Default | Proposed action | Note |
|---|---|---|---|---|---|
| sell | `interval_z` | Price interval width (z) | 1.28 | Consolidate or remove after dependency check | display only |
| sell | `follow_market_up` | Follow the market above recent sales | True | Consolidate or remove after dependency check | paired with follow_up_limit; one is enough |
| sell | `top_of_queue` | Post first in the queue when the chance is not reached | True | Consolidate or remove after dependency check | Smart re-prices to cheapest-1c in Lua anyway (A1-03) |
| sell | `isotonic` | Recalibrate the chances | True | Consolidate or remove after dependency check | inert once calib_method chooses (A1-36); keep only calib_method |
| sell | `floor_rule` | Wait under the min price (P25) | False | Consolidate or remove after dependency check | redundant with reserve_rule; both feed the floor (A1-36) |
| sell | `reserve_carry_day` | Reserve price: cost of waiting a day | 0.02 | Consolidate or remove after dependency check | one of four carry costs (A1-19): consolidate |
| sell | `liq_extra` | Liquidation value: units beyond, share of the floor | 0.85 | Consolidate or remove after dependency check | one of three 0.85 haircuts / six residuals (A1-18): consolidate |
| timing | `repost_cost` | Cost of posting again | 0.01 | Consolidate or remove after dependency check | overlaps backtest_unsold_cost and carry costs (A1-19) |
| timing | `duration_tie` | Prefer the shorter listing within | 0.005 | Consolidate or remove after dependency check | tie-break constant with no measured effect (A1-19) |
| timing | `wait_min_gain` | Wait only for a gain of at least | 0.05 | Consolidate or remove after dependency check | contradicts reserve rule threshold (A1-14): consolidate |
| timing | `wait_cost_day` | Cost of waiting a day | 0.01 | Consolidate or remove after dependency check | one of four carry costs (A1-19): consolidate |
| classic | `target_str` | Max price: sell chance | 0.5 | Consolidate or remove after dependency check | classic engine; superseded by sellmodel when the engine runs |
| classic | `k_queue` | Max price: share of demand | 0.6 | Consolidate or remove after dependency check | classic engine; superseded by sellmodel |
| classic | `undercut` | Cancellation: cheaper listing | 0.95 | Consolidate or remove after dependency check | second 5 % cancellation threshold; history.CANCEL_UNDERCUT is hard-coded (A2-06): consolidate into one |
| timing | `dp_carry_day` | Plan: cost of holding a day | 0.01 | Consolidate or remove after dependency check | one of four carry costs; sellplan never exported (A1-20) |
| timing | `dp_salvage` | Plan: value left at the end (share of the floor) | 0.85 | Consolidate or remove after dependency check | one of six residual values (A1-18); sellplan not exported |
| own | `promise_out_of_sample` | Promised vs achieved: only earlier results | True | Consolidate or remove after dependency check | must always be True for an honest check (A3-27): make constant |
| own | `own_match_hours` | Post and mail: time slack | 2.0 | Consolidate or remove after dependency check | pairing slack: consolidate with sellres_slack_hours |
| own | `backtest_unsold_cost` | Backtest: cost of an unsold stack | 0.05 | Consolidate or remove after dependency check | one of the residual/carry constants (A1-18) |
| flip | `flip_unsold_value` | Unsold units are worth | 0.85 | Consolidate or remove after dependency check | one of six residual values (A1-18) |
| flip | `myflip_unsold_value` | My flips: unsold units are worth | 1.0 | Consolidate or remove after dependency check | contradicts flip_unsold_value 0.85 (A4-05) |
| advice | `sellres_price_tolerance` | Selling results: a sale matches a post within | 0.002 | Consolidate or remove after dependency check | second pairing rule (A2-24) |
| advice | `sellres_slack_hours` | Selling results: mail can arrive after the end | 2.0 | Consolidate or remove after dependency check | second post-mail pairing slack (A2-24): consolidate with own_match_hours |
