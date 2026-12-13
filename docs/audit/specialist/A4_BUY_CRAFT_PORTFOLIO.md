# A4 - Buy / Craft / Portfolio: independent read-only audit

Repo: `/home/user/auction-forever` (read-only; nothing modified). Throwaway scripts: `docs/audit/evidence/*.py` (run with `python3 -I`, importing the repo modules read-only).
Context docs (Spanish) were read as claims to verify: informe tecnico secs 10.4, 10.5, 13, 14, 15, 16; Auditoria Integral secs 02, 08, 09.

Classification key: **CD** Confirmed defect, **CMW** Confirmed methodological weakness, **PD** Potential defect, **UA** Unvalidated assumption, **TD** Technical debt, **IO** Improvement opportunity, **DI** Documentation inconsistency. "OK" = checked and found sound.

---------------------------------------------------------------------------------------------------

## 0. Answers to the specific questions (short form)

| Question | Answer | Finding |
|---|---|---|
| P multiplied twice in the selector? | **Yes.** `flip_profit` is already `P*win + (1-P)*lose - cost`; `flipbudget.value()` multiplies it by `P^PROB_WEIGHT` (=P) again. Intentional per docstring, but it double-penalises risk on top of the CVaR term. | A4-01 |
| Kelly misuse? | Formula algebra is correct, but (a) it returns None (sizing silently off) whenever the "unsold" leg is not a loss, which is the normal case for deep-discount flips; (b) independent per-item binary Kelly for simultaneous, correlated positions; (c) "capital" includes illiquid inventory and gold on every character. | A4-02, A4-03, A4-32 |
| CVaR on wrong scenarios? | Monetary (good), but only two outcome values per flip (sold at resale / unsold at 85 % of today's liquidation value). Scenarios are past demand windows: fill risk only, no price-drop risk. CVaR is usually > 0, so RISK_WEIGHT rarely bites. | A4-04 |
| Residual / liquidation constants consistent? | **No.** 85 % (flipping), 100 % (flipresults, portfolio), 85 % of floor (sellplan), current min price x 100 % (paper trades), 8 h price x 100 % (crafting), resale x 100 % (Buy.lua budget/profit). Table in section 2. | A4-05 |
| Sunk deposit treated as future cost? | myauctions `repost_net` correctly excludes the sunk deposit, but the advice never uses `repost_net`; CraftCost floor adds the whole (refundable) deposit and a historical (sunk) cost floor. | A4-39, A4-28 |
| Crafting AH value: expectation or liquidation? | Neither. Revenue counted at 100 % of the 8 h/80 % price (implicitly "relist until sold, same price"), but deposit loss counted for one failure, `(1-P)*dep`, where relist-until-sold needs `(1-P)/P*dep`; no time, no price drift; linear in units. Numerically close per single unit; wrong framing for batches and for the "chance" column. | A4-20 |
| FIFO mixing farmed vs bought? | **Yes**, in both flipresults and portfolio; plus suffix-key mismatch in portfolio; plus craft-material purchases imported as flips. | A4-17, A4-18, A4-30, A4-31 |
| Same unit credited to both crafting and flipping? | No realized crafting P&L exists, so no literal double credit; but craft-material purchases become "failed flips" in My flips, crafted-output sales can close flips of the same item, CraftCost uses flip purchase prices. Cross-contamination confirmed. | A4-17, A4-29 |
| "Gold per hour played"? | Net **cash** change (income - expense, AH purchases as expense, inventory ignored) / logged-in hours of all selected characters (AFK, farming, raids included). And every `/reload` ends the session without starting a new one, so hours are undercounted and gold/h inflated (6x in a simple replay). | A4-35, A4-36 |
| Can Buy.lua buy above maxPrice? | Gear/item path: no (exact auction + buyout; < 1 copper/unit rounding). Commodity path: the guard compares the **quoted** `unitPrice` (an average over the requested quantity per WoW API semantics - to verify in game) to maxPrice; quantity is not capped to the units under the limit, so marginal units above maxPrice can be bought while the average stays under; a price update after Confirm is ignored; the log records the quote, not the fill. | A4-12, A4-13, A4-14 |
| Budget across characters / midnight? | Budget is display-only (never enforced), resets at client-local midnight (a stock of capital treated as a daily flow), sums buys of every character of the WoW account, every market and every source (craft materials included). | A4-15 |
| Unattended automation? | **None found.** Every `PlaceBid` / `ConfirmCommoditiesPurchase` / `PostItem` / `PostCommodity` / `Confirm*` call is reachable only from a button `OnClick` or the game's own confirmation dialog. No `CancelAuction` call exists (only a ledger hook). Automatic actions are limited to search queries (next item after a purchase, refresh after a post) and the scanner's `ReplicateItems`. No input-automation libraries in Python. | A4-43 |

---------------------------------------------------------------------------------------------------

## 1. Module verdicts at a glance

| Module | Verdict |
|---|---|
| flipping.py | Formulas implemented as documented (Kalman, Hampel, Kendall, BH, Wilson, Kelly algebra all correct as algebra). Statistical validity weak: half-life filter non-discriminating, sigma under-estimated in daily mode, listing-vs-sales mismatch, risk model has no price risk. |
| flipbudget.py | Knapsack correct (budget never exceeded: costs rounded up). Objective double-counts P; risk term mostly inert. |
| flipresults.py | FIFO algorithm correct as code; input attribution wrong (all buy-tab purchases are "flips", results region-wide). Residual 100 % vs 85 % elsewhere. |
| crafting.py | Cost walk correct. Value framing inconsistent (value vs batch_value vs shuffle), deposit loss under-counted, held units double-used across markets. |
| shuffle.py | Arithmetic correct; DE side has no deposits/liquidity; comparison with AH biased toward DE. |
| matrisk.py | Formulas correct for the stated AR(1)/normal model; parameters fixed, not validated per item; median used as expectation (small bias). |
| craftfloor.py / CraftCost.lua | Matches doc; economically the floor is too high (whole refundable deposit) and anchored on sunk cost. |
| portfolio.py | FIFO routine correct; keys and inputs flawed (suffix mismatch, farmed mixing, consumed lots never closed); capital definition too broad; paper-trade valuation not as documented. |
| goldledger.py / Ledger.lua | Attribution mostly sound (exact-amount matching, AH mail split); session definition broken by /reload; weak transfer detection; fallback pending match too permissive. |
| myauctions.py | Sunk deposit correctly excluded from repost gain; but advice is a threshold rule that ignores the computed gains. |
| "Today" ranking | Lives in `gui/page_home.py:actions` (not `dashboard_data.py`, which has no ranking). Sorts heterogeneous "gold" (revenue vs profit). |
| Buy.lua | Two-click flow and limit check exist; unit cap not enforced for flip/list entries; commodity guard has gaps; budget display-only. No automation. |

---------------------------------------------------------------------------------------------------

## 2. Every residual / liquidation / "unsold" valuation constant in scope

| Where | Price base | Haircut | Cut | Deposit | Notes |
|---|---|---|---|---|---|
| `sellmodel.py:liquidation_value` 826-839 (shared F3) | `price_24h_80` (or floor) for `LIQ_DAYS=3` x daily demand units; rest at `LIQ_EXTRA=0.85` x floor | 0.85 on excess only | yes | no | base function |
| `flipping.py:sweep.unsold_per_unit` 283-286 | liquidation_value(units, p24, floor, day_demand) | `UNSOLD_VALUE=0.85` on top (double haircut on excess units: 0.85 x 0.85) | yes | lost deposit subtracted (unsold leg only) | used in profit, CVaR, Kelly |
| `flipresults.py:classify` 397-402 + `load` 482-488 | liquidation_value(left, price_24h_80 / p50 / min_price_now) | `UNSOLD_VALUE=1.0` | yes | lost deposits counted from mails | realized-result estimate |
| `portfolio.py:load` 144-149, `capital` 46-54 | liquidation_value(units, price_24h_80 / p50) | 1.0 | yes | no | holdings + flip capital |
| `portfolio.py:paper_trades` 241-246 | `min_price_now` **at the time the page is opened** (doc: "lowest price then") | 1.0 | yes | no | DI, see A4-34 |
| `sellplan.py` 35, 97 | `SALVAGE=0.85` x sell floor | 0.85 | yes | n/a | terminal value of sell plan |
| `myauctions.py` 40, 362 | `CHEAP_FACTOR=0.85` x 24 h suggested price | - | - | - | "priced low" flag only |
| `crafting.py:value` 682-731 | `price_8h_80` (SELL_HOURS=8) else p50 else min_now | 1.0 | yes | `(1-TARGET)*dep`, TARGET=0.80 | per-craft table |
| `crafting.py:batch_value` 922-947 | liquidation_value with `price_8h_80` (not 24 h) and floor | LIQ_EXTRA | yes | **no** | best batch; inconsistent with value() |
| `shuffle.py:mat_value` 50-55 | `price_8h_80` of DE material | 1.0 | yes (AFTER_CUT) | **no** | linear in units |
| `market.py:spreads` 333-366 | `price_24h_80` of the other house | 1.0 | other cut x (1 - 0.15 move) | no | cross-house flips |
| `Buy.lua:InfoBlocks` 216-219, `Refresh` 1085-1089, `Budget` 573-581 | entry resale | 1.0 | hard-coded 0.85 / 0.95 | no | Budget uses maxPrice (worst case), InfoBlocks per-unit |
| `CraftCost.lua:Floor` 257-277 / `craftfloor.py` | recorded or current cost | - | `/(1-cut)` | **whole deposit added** | sell floor |

---------------------------------------------------------------------------------------------------

## 3. Findings

### A4-01 Selector multiplies an already-expected profit by P again
- **Class:** CMW (intentional per docstring, not a coding slip)
- **Where:** `flipbudget.py:value` 78-85 (`out = profit * p ** PROB_WEIGHT`, PROB_WEIGHT=1.0); profit comes from `flipping.py:sweep` 310-311 where `profit = prob*units*resell*(1-cut) + (1-prob)*(units*unsold_unit - dep) - cost`.
- **Evidence:** `docs/audit/evidence/examples.py`: flip A (P=0.95, E[profit]=1000) gets value 950, flip B (P=0.55, E[profit]=1700, same cost) gets 935, so A wins despite 70 % more expected gold. The same function then subtracts `RISK_WEIGHT * |CVaR|`, a second risk penalty. Doc 13.3 and Auditoria 08 describe the same thing.
- **Economic impact:** systematic under-selection of high-EV / moderate-P flips even when their downside is near zero (the unsold leg is often profitable, see A4-02). Selection is not the maximizer of any coherent utility. Also `sel.profit` reported to the user is the plain expected profit, so the screen shows a number the picker did not optimize.
- **Confidence:** high.
- **Fix:** optimize a single certainty-equivalent, e.g. `E[profit] - lambda * downside` with downside taken from proper scenarios (A4-04), or default PROB_WEIGHT=0 and document. If P must enter, use P of *execution* (fill), not P of resale again.
- **Test:** unit test with two flips of equal cost where the higher-E flip with lower P must win when PROB_WEIGHT=0 and RISK_WEIGHT=0; property test that value() is monotone in E[profit] for fixed downside.

### A4-02 Kelly sizing silently disabled whenever the unsold leg is not a loss
- **Class:** CMW
- **Where:** `flipping.py:kelly` 262-267 (returns None if `loss <= 0`), `sweep` 329-334, `analyse` 348-357 (Kelly re-sweep only if `f.kelly is not None`).
- **Evidence:** example (examples.py): buy 700, resale 1000, p24 950, floor 800, demand 50/day, cut 5 %: unsold value per unit = 0.85 x 950 x 0.95 = 767 > 700, so `loss = -0.096`, `kelly()` -> None, no Kelly cap. A flip that passes z <= -3 is typically bought far enough below p24 that `0.85*p24*(1-cut) > buy`, i.e. a discount of more than ~19 %. Then only MAX_ITEM_SHARE (25 % of capital) and DEMAND_SHARE limit size.
- **Impact:** the advertised "25 % Kelly" sizing is inactive for exactly the flips the screen favours; risk is controlled only by the item cap. The cause is that the loss scenario values unsold units at today's 24 h price (no adverse move) - see A4-04.
- **Confidence:** high (code path and arithmetic), medium on how often it happens in live data (needs a query on item_kpis: share of flip_ok rows with `flip_kelly IS NULL`).
- **Fix:** define the loss leg from a stressed liquidation price (e.g. lower quantile of the price 24-72 h ahead, minus repost deposits); never treat "no loss scenario" as "no limit". Report sizing status explicitly.
- **Test:** unit test where liquidation > cost must still yield a finite position cap; data check `SELECT COUNT(*) ... WHERE flip_ok=1 AND flip_kelly IS NULL`.

### A4-03 Per-item binary Kelly applied to simultaneous, correlated positions
- **Class:** CMW
- **Where:** `flipping.py:analyse` 343-357; `KELLY_CAP=1.0` (63-64) is applied *after* the 0.25 fraction, so it only binds at full Kelly >= 4.
- **Evidence:** each item sizes `kelly * capital` independently; there is no portfolio constraint (sum of positions, same-family correlation, fill dependence). Capital comes from `portfolio.capital` (A4-32). The P used is a Wilson lower bound of a model probability (good), but gain/loss are single-point.
- **Impact:** total exposure across many flips can exceed capital; correlated drops (patch day, event) hit all at once. The budget picker (flipbudget) is the only portfolio-level constraint and it is user-optional and not enforced in game (A4-15).
- **Confidence:** high (design); impact medium.
- **Fix:** replace with explicit exposure limits (per item, per family, total), a loss budget, and joint scenarios; keep fractional Kelly as an optional cap after validation (Auditoria 08 says the same).
- **Test:** portfolio simulation over historical windows: sum of Kelly sizes vs capital; drawdown under joint scenarios.

### A4-04 CVaR scenarios: fill risk only, two-point outcome, no price risk
- **Class:** CMW
- **Where:** `flipping.py:_outcome` 233-243, `cvar` 246-259, `sweep` 325-328; consumed by `flipbudget._bad` 105-110 / `value` 83-84.
- **Evidence:** each historical window is either "sold" (`qty*price*(1-cut) - cost`) or "unsold" (`qty*unsold_unit - deposit - cost`). Values are monetary (good) but there are only two distinct values; the unsold value uses today's p24/floor (no conditioning on the adverse scenario); partial sales impossible; the second return value is a dead `0.0`. With deep discounts the unsold value is positive (A4-02), so CVaR > 0 and the `RISK_WEIGHT` term in `flipbudget.value` (only applied when `bad < 0`) is inert.
- **Impact:** "bad case" understates risk; the selector's risk adjustment rarely acts; users see an optimistic worst case.
- **Confidence:** high.
- **Fix:** scenarios = joint (demand window, price path) drawn from history (block bootstrap), with partial fills and repost costs; liquidation priced in the scenario's price.
- **Test:** backtest coverage: realized flip results (flipresults) vs predicted CVaR quantile; unit test that CVaR < 0 when the price-drop scenario is present.

### A4-05 Residual / liquidation values inconsistent across modules
- **Class:** CMW (+TD)
- **Where:** table in section 2 (flipping 0.85; flipresults 1.0; portfolio 1.0; paper trades current min price; sellplan 0.85 x floor; crafting 8 h price; Buy.lua 0.85/0.95 hard-coded).
- **Evidence:** the same unsold unit is worth 0.85 x LV when deciding to buy, 1.0 x LV when scoring the result, and LV with a different price base (8 h vs 24 h) in crafting. `flipping` applies 0.85 on top of LIQ_EXTRA=0.85 for excess units (0.72 effective).
- **Impact:** ex-ante and ex-post numbers cannot be compared; "My flips" results look ~15 % better on unsold inventory than the model that chose them; crafting batch and table disagree (A4-21).
- **Confidence:** high.
- **Fix:** one `residual_value(units, item, market, horizon, stress)` function, one set of constants, a single documented haircut; Buy.lua cut taken from the app (`sm.cut_of`) not hard-coded.
- **Test:** a cross-module consistency test asserting the same residual per unit for the same inputs.

### A4-06 AR(1) half-life on Kalman residuals does not detect mean reversion
- **Class:** CMW (confirmed by simulation)
- **Where:** `flipping.py:fair_value` 166-179 (`gaps = ys - filtered levels`), `ar1_half_life` 128-144, gate in `analyse` 365-367.
- **Evidence:** `docs/audit/evidence/sim_hl.py` and `sim_z.py`: for a pure random walk plus noise (hourly, 30 days) the median half-life is 1.8 h and **100 %** of series pass `half_life <= 48 h`; for daily data 63 % pass. Filtered residuals are by construction short-memory, so the gate cannot separate "price comes back" from "price moved and stays".
- **Impact:** the mean-reversion screen (doc 13.1) provides essentially no protection against regime shifts; only the `regime_change == -1` flag does.
- **Confidence:** high.
- **Fix:** test reversion on the raw log price vs a *lagged / out-of-sample* level (e.g. level estimated up to t-h), or estimate the AR(1) on the price itself (with a variance-ratio / ADF-type check), or measure empirical reversion of past dips of the same depth.
- **Test:** the simulation in scratch, turned into a unit test: random walk must fail the gate in most runs; AR(1) phi=0.9/hour must pass.

### A4-07 Sigma under-estimated ~30 % in daily mode; z / BH p-values not calibrated
- **Class:** CMW (simulation)
- **Where:** `flipping.py:kalman_level` 103-125 (`half = 2` for step 24 h: robust spread around a 5-point rolling median), `fair_value` 178, `fdr_cut` 196-205, `apply_fdr` 441-460.
- **Evidence:** `docs/audit/evidence/sim_sigma.py`: i.i.d. log-normal noise, true sigma 0.1: estimated sigma / true = 0.705 (30 days, daily), 0.703 (14 days), 0.891 (hourly). `sim_z.py`: with stationary daily noise, z <= -3 occurs in 5.1 % of draws instead of the nominal 0.135 % (~38x). BH assumes p = Phi(z) uniform under the null; with this bias, dependence and heavy tails, the 10 % FDR is not guaranteed (Auditoria 08 makes the same theoretical point; this quantifies it).
- **Impact:** many more "deals" than the threshold implies on items using the daily path (suffix items, and the default FAIR_SOURCE=1 sales path).
- **Confidence:** high for the simulated bias; medium for live magnitude.
- **Fix:** estimate R from residuals around a leave-one-out / wider window, or a small-sample correction; calibrate z thresholds empirically per path (block bootstrap / historical dips); run BH on empirical p-values.
- **Test:** null simulation harness per path (hourly, daily, sales) asserting the false-positive rate of `z <= -Z_MIN` is within 2x nominal.

### A4-08 Listing price compared with a fair value built from average *sale* prices
- **Class:** CMW
- **Where:** `analysis.py:fair_of` 587-591 (FAIR_SOURCE=1, default, 10+ days of sales -> `fair_value(sales_daily, 24.0, "sales")`); `analyse` 358-359 (`buy = buy_vwap or min_price_now`).
- **Evidence:** the level and sigma describe a daily *average of executed prices* (smooth series); z is computed for the price of the cheapest current *listings*. Cheapest listings sit below average sale prices by construction, and the averaged series has a smaller spread, so z is biased negative.
- **Impact:** more items flagged as cheap than warranted, compounding A4-07.
- **Confidence:** medium-high (direction certain, size needs data).
- **Fix:** compare like with like: either fair value of the cheapest executable price, or the buy price against the distribution of *individual* sale prices (quantiles), with spread taken from individual sales.
- **Test:** historical replay: for each day, z of the cheapest listing vs. fair value from prior days; the share with z <= -3 under no event should match the nominal rate.

### A4-09 Fill rate: affects only the score, and mixes craft/list searches
- **Class:** CD (kind not filtered) + CMW
- **Where:** `flipping.py:fill_rates` 417-438 (query has no `kind='flip'` filter; `my_buy_tries.kind` exists, schema 464-476); `analyse` 380-382 (fill only multiplies `score`); flipbudget never reads `flip_fill`.
- **Evidence:** Buy.lua logs tries for every entry source (`Buy.LogTry` 365-386, `kind = s.entry.source`), including craft materials whose limit is set from the book (`crafting.list_materials`), so their hit rate differs structurally from flips. "there" means at least one unit under the limit, not the whole lot (`Buy.TryResult` 353-362).
- **Impact:** expected profit and the budget picker assume 100 % executability; fill rate of flips is contaminated.
- **Confidence:** high.
- **Fix:** filter `kind='flip'`; record units available vs wanted; use `P(fill) x E[profit | fill]` in profit, picker and Today.
- **Test:** unit test on fill_rates with mixed kinds; data check of hit rate by kind.

### A4-10 Flip net-profit formula: doc vs code on deposits
- **Class:** DI (code is the more correct one)
- **Where:** `flipping.py:sweep` 308-311 vs informe 13.2 ("... - depositos - coste").
- **Evidence:** code subtracts the deposit only in the unsold leg, `(1-P)*(units*unsold_unit - dep)`; the doc says deposits are subtracted unconditionally. The flip outcome is binary (whole lot sells or none) - not stated in the doc.
- **Impact:** documentation; minor.
- **Fix:** update doc; note the all-or-nothing approximation.
- **Test:** none (doc).

### A4-11 Broker Buy does not enforce the unit limit of flip and buy-list entries
- **Class:** CD
- **Where:** `Buy.lua:Remaining` 530-543 (returns `e.units` unchanged when `e.since` is nil); `broker_export.py:shopping` 248-279 (flip entries and `my_shopping` entries carry no `since`; only craft entries get one via `crafting.shopping_entries`; `since` is written only if present, 461-464); `gui/page_lists.py:_add_picks` 295-306 (budget-picker picks go in as `my_shopping` rows with `units = pick_units`).
- **Evidence:** after buying all units of a flip, `AfterPurchase` 634-653 sees `left > 0` (still `e.units`), refreshes the search and pre-fills the quantity again (`BuyUI:Refresh` 1061-1066). "Bought x/x" is never shown for these entries.
- **Impact:** the user can re-buy the same flip (or exceed budget-picker units) until the next export + /reload; each extra buy still needs two clicks, but the UI invites it. Over-concentration and over-spend.
- **Confidence:** high.
- **Fix:** export `since = added_at` (list) and the data time (flip); count purchases by (itemID, suffix, market, source) since then.
- **Test:** Lua test with broker_mock: flip entry units=5, simulate a 5-unit purchase, assert `Remaining == 0` and Buy disabled.

### A4-12 Commodity purchase: quantity not capped; average-price guard
- **Class:** CD (no quantity cap) / PD (average semantics)
- **Where:** `Buy.lua:Start` 455-481 (any typed quantity >= 1 is sent to `StartCommoditiesPurchase`); `COMMODITY_PRICE_UPDATED` 788-801 (`if unitPrice > p.entry.maxPrice` -> cancel); `Confirm` 484-499.
- **Evidence:** the pre-filled quantity is `min(Remaining, units under limit)` but the user can type more; Start does not check against `Buy.UnderLimit` or `Remaining`. The quote's `unitPrice` for a multi-level commodity purchase is (per retail API behaviour, to be verified on Forever) the average of `totalPrice/quantity`; the guard then lets individual units above maxPrice through as long as the average is under. Integer rounding of the average can also let `totalPrice > quantity*maxPrice` by < quantity copper. Units that disappeared between search and quote are silently replaced by dearer ones.
- **Impact:** marginal units bought above the user's stated "Pay at most X each"; buy-list totals exceeded. Bounded by `quantity*maxPrice` in total (except rounding).
- **Confidence:** high for the missing cap; medium for the average semantics.
- **Fix:** cap quantity at `min(Remaining, UnderLimit units)`; guard on `totalPrice <= sum of under-limit levels for that quantity` (or `totalPrice <= quantity*maxPrice` and reject if quantity exceeds under-limit units).
- **Test:** mock COMMODITY_PRICE_UPDATED with unitPrice = average under limit while the marginal level is above; expect cancel.

### A4-13 Commodity price change after Confirm is ignored; log stores the quote
- **Class:** PD
- **Where:** `Buy.lua` 788-801 (handler acts only in state "quoting"), `Confirm` 484-499 (no quote age check; `p.at` unused), `COMMODITY_PURCHASE_SUCCEEDED` 810-821 (logs `p.unitPrice` from the quote).
- **Evidence:** if the server re-quotes during "buying", the update is dropped; state can stay "buying" (Buy button disabled because `p` exists) until the AH closes. The logged price is the quote, not the executed amount (the ledger's `ah_buy` row has the true amount).
- **Impact:** possible stuck UI; cost basis (my_buys -> portfolio, flipresults, CraftCost.Paid) off by the requote difference. Whether the server can execute at a higher price without a second confirmation must be verified in game; the addon has no way to bound it (`ConfirmCommoditiesPurchase` has no price argument).
- **Confidence:** medium.
- **Fix:** handle COMMODITY_PRICE_UPDATED in "buying" (re-check, require a new click); expire quotes after N seconds; log the executed total (from the money delta / ledger row).
- **Test:** mock sequence quote -> confirm -> price update -> success; assert re-confirmation required and logged price = executed.

### A4-14 Item (non-commodity) purchase path cannot exceed maxPrice (beyond < 1 copper/unit)
- **Class:** OK (minor IO)
- **Where:** `Buy.lua:CheapestItemAuction` 441-452, `Confirm` 491-495, ITEM_SEARCH_RESULTS_UPDATED 697-703.
- **Evidence:** fixed auctionID with its exact buyout; `unitPrice = floor(buyout/q)`, so `buyout <= q*maxPrice + (q-1)` copper. Auctions are immutable. Own auctions are excluded.
- **Fix (optional):** compare `buyout <= q*maxPrice`.

### A4-15 Budget is display-only, daily, and pooled across characters/markets/sources
- **Class:** CMW (+ CD for the label)
- **Where:** `Buy.lua:Budget` 557-583, `BudgetText` 585-596; nothing in `Start`/`Confirm` reads it. `broker_export.py` 335-336, 591-598 (one global `flip_budget` from prefs).
- **Evidence:** `spent` = every buyLog row since client-local midnight; buyLog is in the account-wide SavedVariables (toc line 6), so all characters of the WoW account, all markets and all sources (craft materials, manual list) count against the *flip* budget. Capital locked in yesterday's unsold flips is ignored after midnight. The "profit expected" uses `resell*keep - maxPrice` (100 % sale, worst buy price) - a third profit definition.
- **Impact:** no actual spending control; a capital limit that refills daily encourages stacking exposure on consecutive days; misleading "left today".
- **Confidence:** high.
- **Fix:** budget as a stock: capital committed = cost of open flips (FIFO open lots + active deposits); optionally enforce in Confirm (soft block with override); filter by source='flip' and market.
- **Test:** Lua test: buy craft materials -> flip budget unchanged; day roll-over with open flips -> left not reset.

### A4-16 Remaining ignores suffix and market
- **Class:** CD (minor)
- **Where:** `Buy.lua:Remaining` 536-540 (matches `itemID` and `source` only).
- **Impact:** two craft queues in different markets with the same reagent, or two suffix variants, share one counter.
- **Fix:** match suffix and market too. **Test:** Lua unit test.

### A4-17 Purchase source discarded on import: craft-material buys become "flips"
- **Class:** CD
- **Where:** `ownresults.py` 143-157 (every buyLog row inserted with `source = "buy tab"`; the addon's `source` = flip/craft/list is dropped); `flipresults.py:load` 439-446 (all `paper = 0` buys are flips; `ONLY_PLANNED=False`).
- **Evidence:** a reagent bought from the Craft materials section, then consumed in a craft, is never sold: after FAIL_DAYS=7 it is an "Unsold (failed)" flip valued at liquidation (A4-05). If the user also sells the crafted output and it is the same item as a flipped item, the crafted units' sales close flips.
- **Impact:** My flips success rate, net and profitability polluted by crafting activity; impossible to measure flip ROI cleanly.
- **Confidence:** high.
- **Fix:** import `e.source` (and `e.resell`) into `my_buys.source`; restrict flipresults to `source='flip'` (or target_price present); record consumption events (crafts consuming reagents: CraftCost already sees them).
- **Test:** import fixture with one craft and one flip buy; assert only the flip appears in flipresults.

### A4-18 My flips: results matched by item across all characters and markets; farmed units mixed
- **Class:** CMW (partially acknowledged in doc 13.4)
- **Where:** `flipresults.py:load` 447-468 (results grouped by item only, region-wide; no character/market filter), `follow` 351-387 (expiries charged to the oldest open flip regardless of which auction expired).
- **Evidence:** flip key includes character and market (`group_buys` 330-331) but the results applied to it do not. A sale by another character in another faction house closes the flip.
- **Impact:** flip outcomes and deposit losses mis-attributed; success rate biased.
- **Confidence:** high.
- **Fix:** match results to posts (`my_posts.auction_id` -> `my_auction_results.auction_id`, already partly built in sellresults) and posts to lots; restrict by character/market; mark P&L "estimated" when units of unknown origin are mixed.
- **Test:** fixture: flip on char A, unrelated sale on char B of same item; flip must stay pending.

### A4-19 (merged into A4-05) flipresults UNSOLD_VALUE=1.0 vs flipping 0.85.

### A4-20 Crafting AH value: neither an expectation nor a liquidation value
- **Class:** CMW
- **Where:** `crafting.py:value` 703-713 (`lost = (1 - TARGET) * dep`; `ah = price*made - (price*cut + lost)*made`); price from `sell_stats` 319-353 (`price_8h_80`, else p50, else lowest listed).
- **Evidence:** revenue term = made x price x (1-cut) with certainty; deposit term = one expected failure. If the logic is "relist at the same price until sold" (the only reading that justifies 100 % revenue), the expected number of failed listings is `(1-P)/P` = 0.25, not 0.20. If it is "one listing, then liquidate", value = `P*R + (1-P)*(residual - dep)`. Example (examples.py, price 10000, dep 300): code 9440, relist-forever 9425, one-shot + 85 % liquidation 9155. So per unit the code is ~ the relist value (good approximation) but ignores time to sell, price drift and depth; the fallback prices (p50, lowest listed) carry no 80 % meaning at all. The `chance` column (matrisk) is P(profit) under price risk only, not including P(sale).
- **Impact:** small per unit, larger for slow items (time not priced), for fallback prices, and for anything multiplied by crafts (craft list).
- **Confidence:** high on the formula, medium on the size.
- **Fix:** define one sell-value function E[net | policy, horizon] = sum over relist rounds with repost deposits and a terminal residual (same as A4-05); expose the time to sell; fold P(sale) into the chance.
- **Test:** unit test of value() against the closed form for relist-until-sold; regression test on fallback flag.

### A4-21 batch_value excludes deposits and uses a different horizon than value()
- **Class:** CMW (inconsistency)
- **Where:** `crafting.py:batch_value` 922-947 (liquidation_value with the 8 h price, no deposit), `batch` 950-978.
- **Evidence:** the table's per-craft profit subtracts expected deposit loss; the best-batch profit does not; LIQ_DAYS=3 days of demand at the 8 h price is a different policy from "sells in 8 h with 80 %".
- **Impact:** "Best batch" profit overstated relative to the table; batch sizes biased up.
- **Fix:** reuse the unified sell-value function. **Test:** batch(n=1) must equal the table profit for one craft (currently it does not).

### A4-22 Shuffle / disenchant value: no deposits, no depth, biased comparison with AH
- **Class:** CMW
- **Where:** `shuffle.py:mat_value` 50-55, `de_materials` 63-85, `analyze` 98-145; `crafting.py:value` 719-724.
- **Evidence:** DE material value is linear in units at the 8 h price, with no deposit and no liquidation curve (only a "slow" flag); the AH alternative includes deposit loss; `de_beats_ah` therefore leans to DE. Reagent costs walk the book (convex) while outputs are linear (A4-20).
- **Impact:** shuffle margins overstated for large N and for slow materials.
- **Fix:** price DE outputs with the same liquidation/deposit model. **Test:** shuffle N=1 vs N=20 consistency with batch logic.

### A4-23 Held reagents subtracted once per market (double use) and region-wide
- **Class:** CD (when more than one market has a craft queue)
- **Where:** `crafting.py:shopping_entries` 1100-1126 loops markets and calls `list_materials` 1060-1097, each of which subtracts the full `held()` (1050-1057: region-wide SUM over all characters, realms, factions, including bags of the flip stock).
- **Evidence:** 20 held Linen, two markets each needing 20 -> both buy lists show 0 to buy.
- **Impact:** under-buying reagents; craft list cannot be completed; held flip inventory silently consumed by the plan.
- **Fix:** allocate held units once across markets (and per faction/realm reachable); exclude units reserved for flips/sell queue.
- **Test:** two-market fixture.

### A4-24 Learning-cost payback ignores capacity and time
- **Class:** CMW (minor)
- **Where:** `crafting.py:analyze` 905-907 (payback = ceil(learn_cost / profit per craft)).
- **Evidence:** constant per-craft margin; no demand ceiling (batch_crafts/sell_days exist but are not used), no time, no recipe resale value. The page always calls `analyze(prices)` with crafts=1, so the "crafts" unit is correct.
- **Fix:** payback in days = learn_cost / (margin x sustainable crafts per day). **Test:** unit test with low velocity.

### A4-25 Craft-material buy limit capped at usual x 1.15 of the *lowest* price
- **Class:** IO
- **Where:** `crafting.py:list_materials` 1084-1092; `matrisk.cap` 221-226.
- **Evidence:** cap uses the median of daily lowest prices; buying the needed depth may require units above it; the entry then never fills completely.
- **Fix:** cap on the usual cost of the *depth* needed. **Test:** fixture with thin top of book.

### A4-26 matrisk: fixed r=0.70, fixed correlations, median used as expectation, normal Phi
- **Class:** UA
- **Where:** `matrisk.py` 56-69 (constants), `history` 81-115 (daily value = exp(mean log) = geometric mean), `vol` 118-127 (m = median of days), `reagent` 157-166, `profit` 190-199.
- **Evidence:** exp(mean log) and the median target the median of a lognormal, not its mean; the gap is exp(sigma^2/2)-1 = 1.1 % at sigma 0.15, 4.6 % at 0.30, 13 % at 0.50 (examples.py). r=0.70 and correlations 0.15/0.30/0.45 are global constants from one 14-day sample (doc 15.4 reports 0.71, 0.15, 0.32, 0.46 measured). Profit chance = Phi(E/s) assumes normality and omits sale risk. The variance algebra itself (combine, profit) is correct.
- **Impact:** cost slightly understated for volatile reagents; probabilities over-precise.
- **Fix:** per-family estimates with shrinkage; empirical (historical-day) scenarios; use mean when computing expected cost.
- **Test:** out-of-sample calibration of `chance` (doc reports partial calibration: 95 %+ paid 89 %).

### A4-27 Doc vs code constants (matrisk)
- **Class:** DI (minor)
- **Where:** `matrisk.py` docstring 6-11 ("about 17 %", "71 %") vs informe 15.4 ("19 %", r=0.70, item corr 0.32 vs VALUE_CORR 0.30, DE 0.46 vs 0.45).
- **Fix:** align text with the shipped constants.

### A4-28 Crafting floor adds the whole refundable deposit and anchors on sunk cost
- **Class:** CMW
- **Where:** `CraftCost.lua:Floor` 257-277 (`(cost*(1+margin) + deposit)/(1-cut)`), `craftfloor.py` 17, 39; doc 10.5.
- **Evidence:** the deposit is returned on sale, so break-even at sale is `cost/(1-cut)`; the expected deposit loss under relist is `(1-P)/P*dep`. Example: cost 5000, dep 300, cut 5 %: code floor 5579, break-even 5263, with expected deposit loss 5342. More importantly, the floor uses the recorded (historical) cost: once the item is crafted that cost is sunk; holding because the market is below it is the disposition effect.
- **Impact:** items held (Wait) when selling is the better decision; inventory build-up; deposits lost on repeated failed posts at an inflated floor.
- **Confidence:** high.
- **Fix:** floor = max(liquidation/opportunity value, replacement-cost rule for *new* crafts), deposit as expected loss; label historical cost as "accounting break-even" only.
- **Test:** Lua test of Floor with deposit; scenario test where market < cost must allow selling.

### A4-29 CraftCost reagent price: any Broker Buy purchase, average, any market
- **Class:** CMW (minor)
- **Where:** `CraftCost.lua:Paid` 91-108, `ReagentPrice` 112-127.
- **Evidence:** averages all buyLog rows of the reagent in 30 days (flip/list/craft, every market, every character); not the lot actually consumed; farmed reagents at market (reasonable as opportunity cost). Record is account-wide.
- **Fix:** consume lots FIFO by character; tag consumption. **Test:** fixture with flip buy at a low price and craft buy at a high price.

### A4-30 Portfolio FIFO key mismatch for suffix items
- **Class:** CD
- **Where:** `portfolio.py:load` 105-114 (buys keyed `(item_id, suffix)`, sales keyed `(item_id, "")`).
- **Evidence:** a bought "of the Bear" item never matches its sale: realized profit omits it (cost None -> excluded from `realized`), and the lot stays open forever, later valued against holdings.
- **Impact:** gear flips invisible in realized P&L; cost basis of held gear wrong.
- **Fix:** use `my_auction_results.suffix` (column exists, migrations 224-233). **Test:** fixture with a suffix buy and sale.

### A4-31 Portfolio FIFO mixes farmed, crafted and bought units; consumed lots never close
- **Class:** CMW
- **Where:** `portfolio.py:fifo_costs` 58-82 (algorithm OK), `load` 115-163, 187-193, 197-201.
- **Evidence:** sales of farmed units consume bought lots; reagents consumed in crafts leave lots open; `realized` sums only items with a cost (`profit or 0`), so costless sales are excluded while partially costed ones are included; `unrealized = value - cost` for holdings where only part has a cost.
- **Impact:** realized and unrealized P&L both biased (direction depends on mix); ROI not computable reliably.
- **Fix:** lots with origin (bought/farmed/crafted/unknown), consumption events, "estimated" flag (Auditoria 09).
- **Test:** fixture: 10 bought, 10 looted, 20 sold.

### A4-32 Flip capital = all gold of all characters + holdings at this market's prices
- **Class:** CMW
- **Where:** `portfolio.py:capital` 39-55; set in `analysis.py` 745-747.
- **Evidence:** `SUM(money)` over every character in the region (other realms/factions), plus all inventory valued with *this* market's KPIs, excluding listed auctions and pending mail money. Used for MAX_ITEM_SHARE and Kelly.
- **Impact:** position limits too loose for the market actually traded; illiquid inventory counted as buying power.
- **Fix:** capital per market = gold reachable there + a haircut of liquid holdings; subtract committed capital (open flips, active deposits).
- **Test:** fixture with two factions.

### A4-33 Portfolio cash flow and "Made in 7 days" are cash, presented as profit
- **Class:** CMW / DI
- **Where:** `portfolio.py:load` 166-186, 195-201; `gui/page_home.py` 93-94, 231-235.
- **Evidence:** `cash = sales - deposits(lost, at result time) - purchases`; buying inventory makes "Made in 7 days" negative; deposits of active auctions are missing; lost deposits are dated when the mail arrives.
- **Fix:** show cash and accrual (realized + change in inventory value) separately. **Test:** fixture: buy 1000g on day 1, sell on day 2.

### A4-34 Paper trades: valued at the price when the page is opened; queue ignored
- **Class:** CD (doc vs code) + CMW
- **Where:** `portfolio.py:paper_trades` 209-254 (241-246: `min_price_now` from item_kpis now; docstring 12-15 says "the lowest price then"); sold test 227-239 counts all market sales at >= target in the window, ignoring that cheaper or earlier listings sell first; no deposit.
- **Impact:** paper results drift with today's price and are optimistic; doc 16.1 also warns paper should not count as profit.
- **Fix:** value at the price at `end` (snapshot), require sales beyond the queue ahead at posting time, subtract deposit on failure.
- **Test:** fixture with a price change after `end`.

### A4-35 Gold per hour: every /reload ends the session and starts none
- **Class:** CD (high confidence; confirm in game that PLAYER_LOGOUT fires on /reload, standard WoW behaviour)
- **Where:** `Ledger.lua:OnEnterWorld` 395-422 (writes "login" only if `isLogin ~= false`; on /reload `isInitialLogin` is false), `OnLogout` 424-435 (writes "logout" on PLAYER_LOGOUT, which also fires on /reload); `goldledger.py:sessions` 270-298 (rows after a logout with no new login are not counted).
- **Evidence:** `docs/audit/evidence/sess.py`: login 0:00, /reload 0:30, activity to 3:00, logout -> counted 0.5 h instead of ~3 h. The app tells users to /reload to load new prices, so this is the normal pattern.
- **Impact:** play hours undercounted, gold per hour inflated (6x in the example). No test covers reload (`downloader/tests/test_goldledger.py` has only the idle-timeout case).
- **Fix:** write a "login" (or "resume") row when `isReloadingUi` is true, or treat logout followed by rows within N minutes as continuous.
- **Test:** the scratch replay as a unit test; Lua ledger test for OnEnterWorld(false) after OnLogout.

### A4-36 "Gold per hour played" is cash per logged-in hour, not AH productivity
- **Class:** CMW (definition) / DI
- **Where:** `goldledger.py:load` 468-470, 524-532.
- **Evidence:** numerator = income - expense of all counted sources (loot, quests, vendors, repairs, AH; AH purchases are expenses; inventory changes ignored); denominator = login->logout hours of all selected characters, including AFK and non-AH play, summed across characters (concurrent sessions on several accounts add up). Filtering sources changes the numerator but not the hours. No AH-open time is persisted (Ledger keeps open windows only in memory, `Ledger.open` 276-293).
- **Impact:** a buying day looks like a loss; a passive-selling day looks very productive; not comparable to Auditoria 02's "gold per active AH minute".
- **Fix:** persist AH_SHOW/AH_CLOSED (and Post/Buy click) timestamps; report realized + inventory change per active AH minute.
- **Test:** fixture day with large purchases and no sales.

### A4-37 Own-transfer detection by first name only; guild bank not treated
- **Class:** PD
- **Where:** `goldledger.py:_own_name` 246-249, `classify` 252-258, `load` 354.
- **Evidence:** realm is dropped; a stranger with the same name as one of your characters on another realm is treated as yourself; gold moved through the guild bank between your own characters counts as expense then income.
- **Impact:** small, but transfers can inflate income/expense totals.
- **Fix:** match Name-Realm (the mail sender is usually Name or Name-Realm); optional "own guild bank" flag.
- **Test:** unit test with same-name foreign sender.

### A4-38 Ledger fallback match too permissive; double expectation on post confirm
- **Class:** PD
- **Where:** `Ledger.lua:TakePending` 237-270 (`not p.exact` - field never set anywhere, so any same-sign pending within `matchSeconds` matches any amount); `InstallHooks` 623-626 (both PostItem and ConfirmPostItem create an `ah_deposit` expectation).
- **Impact:** an unexplained gold change within 10 s of an action is labelled with that action (e.g. second deposit expectation swallowing another expense).
- **Fix:** set `exact=true` where the amount is known; de-duplicate post/confirm expectations.
- **Test:** Lua test: post with confirmation followed by an unrelated expense.

### A4-39 Repost advice ignores the repost gain it computes
- **Class:** CD (logic vs doc 14.1); sunk-cost handling itself OK
- **Where:** `myauctions.py:_advise` 341-383.
- **Evidence:** `expected_net` (keep) and `repost_net` (cancel and repost) are computed (346-353), correctly excluding the sunk deposit, but the decision is a threshold rule: Keep if `chance_left >= target`; otherwise Repost if `price > suggested`. The two values are never compared. Keep value omits the refund of the deposit on sale (`chance_left*deposit`) and the continuation value after expiry; repost value uses a per-unit median deposit from mails (`a.deposit`, any duration). Doc 14.1 says Repost is advised when reposting "pays more after the deposit".
- **Impact:** can advise cancelling when keeping is worth more (e.g. 70 % at a high price vs 85 % at a much lower price); each cancel forfeits the deposit.
- **Fix:** advise Repost only if `V_repost - V_keep > epsilon`, both with continuation and refund terms.
- **Test:** case where chance_left=0.7 at 2x the suggested price: expect Keep.

### A4-40 Today ranking sorts revenue and profit on the same axis
- **Class:** CD
- **Where:** `gui/page_home.py:actions` 22-59 (ranking lives here, not in `dashboard_data.py`, which has no ranking - DI in the task framing); `ACTION_ORDER` 18-19 gives "Sell" and "Buy" the same tier 3.
- **Evidence:** "Sell" rows use `gold = h["value"]` (gross liquidation value of the whole holding), "Buy" rows use `flip_profit` (net expected profit), repost rows use `repost_net or expected_net` (gross expected revenue, not the incremental gain). Sorted by `-gold` together.
- **Impact:** large inventories always outrank flips; the list is not "most valuable first" in any consistent sense.
- **Fix:** rank by incremental value per active minute (Auditoria 02: U(a)); for Sell use gain vs holding (sell now vs reserve), for Repost use `V_repost - V_keep`.
- **Test:** unit test of `actions()` with a 50 000g holding and a 500g flip: the ordering must follow the incremental metric.

### A4-41 Cross-house flips: certain sale, no deposit, no depth, move modelled as a cut
- **Class:** CMW
- **Where:** `market.py:spreads` 333-366.
- **Evidence:** `net = sell_24h * (1-cut) * (1-move)`; profit = `(net - buy) * buy_units`; no probability (the 80 % price taken as certain), no deposits, no demand cap at the destination, faction move represented as a 15 % multiplicative cut (real route needs a neutral-AH relay with its own risk); only grade A/B filter.
- **Impact:** overstated opportunities. Auditoria 08 recommends disabling until a route is proven; agreed.
- **Fix:** gate behind an explicit "route" model, or disable. **Test:** none until route defined.

### A4-42 Vendor flips
- **Class:** OK
- **Where:** `flipping.py:vendor` 463-475.
- **Evidence:** buy-from-AH (no fee) and sell-to-vendor at a fixed price: riskless except staleness and bag space; minimum 1 silver per unit. Sound.

### A4-43 Unattended automation
- **Class:** OK (no defect); one PD about the post dialog hook
- **Where:** `Buy.lua` 478, 494, 496 (only from `Start`/`Confirm`, bound to buttons at 934 and 936); `Post.lua` 82-94 (`Send`/`Confirm`) reached only from `UI:DoPost` (UI.lua 1576-1590, a button) and the game's `AUCTION_HOUSE_POST_WARNING` dialog (Post.lua 147-172); no `CancelAuction` call anywhere (Ledger.lua 648 is a hook). Automatic actions: search queries after a purchase (`AfterPurchase` 634-653), refresh after a post (UI.lua 1905-1913), scanner `ReplicateItems`. Python: no input-automation libraries.
- **PD:** the dialog hook confirms a pending Price Broker post (< 120 s) whenever *any* AUCTION_HOUSE_POST_WARNING is accepted, so accepting a dialog raised by the native Sell tab could confirm the stale PBF post instead (still a user click).
- **Fix:** tie the pending post to the dialog instance (data field). **Test:** Lua mock with native dialog after a PBF pending post.

### A4-44 buyLog trimmed to 500 in game
- **Class:** TD / PD (low)
- **Where:** `Buy.lua:Log` 511-527 (`MAX_LOG = 500`), used by `Remaining`, `Budget`, `CraftCost.Paid`, and imported only at /reload or logout.
- **Impact:** a heavy session (> 500 purchases between imports) loses purchases from my_buys and the counters.
- **Fix:** pack like the gold ledger; or larger cap. **Test:** Lua test with 600 buys.

### A4-45 Kendall correction uses the mean-estimated formula for a zero-mean regression
- **Class:** UA (minor)
- **Where:** `flipping.py:ar1_half_life` 136-139.
- **Evidence:** algebra `phi = (n*phi_hat + 1)/(n - 3)` correctly inverts `E[phi_hat] = phi - (1+3phi)/n`, but that bias formula is for AR(1) with an estimated mean; the regression here is through the origin (bias about -2phi/n). Small over-correction; irrelevant given A4-06.

### A4-46 Selector partial picks are conservative but not propagated as such
- **Class:** IO
- **Where:** `flipbudget.py:_part` 113-123; `gui/page_lists.py:_add_picks` 295-306.
- **Evidence:** partial cost uses `n * flip_max_buy` (highest level) and proportional profit (conservative, fine). The picks reach the game only if the user adds them; then A4-11 makes their unit count unenforced, and AUTO_BUY_LIST still pushes every clear flip with full units, so the picker's choice is not what Broker Buy shows.
- **Fix:** when a budget selection exists, export it instead of all clear flips.

---------------------------------------------------------------------------------------------------

## 4. Metrics: computable now vs needs instrumentation

Tables available: `my_buys` (time, character, market, qty, unit price, target_price; source lost, A4-17), `my_auction_results` (sold/expired/cancelled, gross, cut, deposit, net, received_at estimated, auction_id, suffix), `my_posts` (posted_at, qty, price, duration, deposit, suggested, market, lowest, priceMode..., auction_id), `my_inventory` and `my_gold` (current snapshot only), `gold_ledger` (every gold change with source/item; login/logout), `my_buy_tries` (search outcomes with kind), `rec_journal` (recommended price / prob / flip_ok at each export, 30 days), `craft_queue`, `my_shopping`. Not imported: `craftCosts` (CraftCost.lua), AH open/close times.

| Metric | Status | How / what is missing |
|---|---|---|
| Net realized profit | **Approximate now** | Cash basis: `gold_ledger` AH sources (ah_sale + ah_cut + ah_deposit + ah_deposit_back + ah_buy + ah_cancel). Accrual: `my_auction_results.net` - FIFO cost from `my_buys` - lost deposits; biased by A4-30/31 and no cost for crafted/farmed units. Needs lot origin + consumption events + craftCosts import. |
| Gold per active minute | **Not computable** | No persisted AH-active time. Proxy: clusters of timestamps from postLog/buyLog/buyTries/gold_ledger AH rows. Instrument AUCTION_HOUSE_SHOW/CLOSED (+ clicks) per character. Also fix A4-35. |
| ROI | **Partial** | Flips: `flipresults` (after A4-17/18 fixes). Overall: needs cost basis for all units (lot origin, craft costs) and capital denominator over time. |
| Inventory turnover | **Not computable** | `my_inventory` is overwritten (one snapshot). Need daily snapshots (units + value) to get average inventory; COGS from FIFO. |
| Capital at risk | **Now (current only)** | Holdings at liquidation (portfolio) + open listings (myauctions listed x price) + active deposits (`my_posts` within duration without result). No history; needs daily snapshot; needs a stress residual (A4-04). |
| Gold tied up | **Now (approx.)** | Open FIFO lots cost + active deposits + listed units' cost basis. History needs snapshots. |
| Deposit losses | **Now** | `my_auction_results` expired/cancelled `deposit`; cross-check `gold_ledger` ah_deposit - ah_deposit_back - (active deposits). |
| Time to liquidation | **Partial** | Post -> sale via `auction_id` (my_posts <-> my_auction_results; received_at is estimated from mail days left). Buy -> sale via FIFO (approximate). Needs lot ids carried from buy to post. |
| Recommendation acceptance rate | **Partial** | Pricing: `my_posts.unit_price` vs `suggested` and `priceMode` (good). Flips: `rec_journal.flip_ok` (30 days) vs `my_buy_tries kind='flip'` vs `my_buys` (source lost on import, A4-17); `rec_journal` lacks flip_units/max_buy/profit, so "followed the size" cannot be measured. Repost advice: not logged (need advice shown + action taken). |

---------------------------------------------------------------------------------------------------

## 5. Tests to add (summary)

1. Null-simulation harness for the flip signal (A4-06/07/08): random walk and stationary noise, per path (hourly, daily, sales); assert false-positive rate of z <= -3 and half-life gate.
2. Selector objective (A4-01) and Kelly/CVaR with a stressed liquidation leg (A4-02/04).
3. Buy.lua mocks: unit cap for flip/list entries (A4-11), quantity cap and average-vs-marginal price (A4-12), requote after confirm (A4-13), budget across sources/midnight (A4-15), Remaining with suffix/market (A4-16).
4. Import fixture preserving buy source; flipresults restricted to flips; cross-character results (A4-17/18).
5. Portfolio: suffix FIFO (A4-30), mixed-origin lots (A4-31), capital per market (A4-32), paper trade valuation at end time (A4-34).
6. Ledger: /reload session continuity (A4-35), same-name foreign mail (A4-37), pending-match exactness (A4-38).
7. Crafting: value() vs relist closed form (A4-20), batch(1) == table profit (A4-21), held allocation across markets (A4-23), CraftCost floor with deposit (A4-28).
8. myauctions: repost only when V_repost > V_keep (A4-39); Today ordering by incremental value (A4-40).

## 6. Scratch evidence
- `docs/audit/evidence/sim_hl.py`, `sim_z.py` - half-life gate and z false-positive rates.
- `docs/audit/evidence/sim_sigma.py` - sigma under-estimation (0.705 daily, 0.891 hourly).
- `docs/audit/evidence/examples.py` - selector double-P, crafting value variants, floor, Kelly None, lognormal mean/median.
- `docs/audit/evidence/sess.py` - gold/hour session replay with /reload (0.5 h counted vs ~3 h).
