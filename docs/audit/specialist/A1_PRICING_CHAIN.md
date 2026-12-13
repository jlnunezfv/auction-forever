# A1 - SELL pricing chain audit (Auction Forever, read-only)

Scope: `downloader/auction_forever/{sellmodel,analysis,filltable,gearprice,wallrule,sellplan,selltiming,pricing,broker_export,craftfloor,tuning,methodology}.py` and `addon/PriceBrokerForever/{Data,Post,Card,UI,CraftCost,Core}.lua`.
No repository file was modified. Demonstration scripts (throwaway) are in `docs/audit/evidence/`:

| script | what it shows |
|---|---|
| `demo_py.py` | queue model picks `rec`, fill table (report sec. 7.9 table) gives the shown chance; Lua Smart price differs |
| `demo_lua.py` | runs the real `Data.Suggest`, `UI.Decision`, `Data.GearPlan` under lupa with the test mocks |
| `demo_dur.py` | `recL` ignored by Duration Auto; non-monotonic chance on the SELL line |
| `demo_reserve.py` | reserve floor says Wait while the timing banner says Sell now |
| `demo_rec.py` | dead fallback in `recommend`; implied time value of the gold-per-hour objective |
| `demo_export.py` | gear variants priced only by `gpr` are not exported; `-inf` breaks Data.lua |

Context documents were treated as claims to verify. Where they are wrong or the code differs, this is stated.

---

## 0. Executive summary

The SELL chain contains **three independent pricing brains that disagree**, plus a display layer that mixes their outputs:

1. **Python queue model** (`sellmodel.sell_prices` / `recommend`) picks `p2/p8/p24/rec` with queue-model probabilities and a gold-per-listed-hour objective.
2. **Python fill table** (`filltable.fields`) overwrites the *displayed* chances `rec_prob_*` (`c2/c8/c24`) with a measured, price-agnostic function of `x`, evaluated at `rec` and at the **market median stack**. These chances never feed back into the price choice.
3. **Lua `Data.Suggest`** overrides the price live. In Smart mode, rules 4 and 5 together make the price equal to "cheapest other auction minus 1c" whenever the cheapest is at most 1.5 x the app price. That undoes Python's bait skip and its objective. It then applies floors that can turn Python's own `rec` into a Wait.

The SELL line (`UI.Decision`) shows `c_h` (the chance of `rec`) for any price at or below `rec`. It shows a hard-coded **80 %** for prices above `rec` but at or below `p_h`. Otherwise it shows nothing. **No Lua code recomputes a probability for the price actually posted**, and the user's real quantity never enters the shown chance.

Economic issues:
- The gear post-or-vendor rule omits the residual value of an unsold item. In a realistic case it switches to "vendor" at P* about 44 % when the break-even is about 23 %, and own gear sells 40 % on average.
- The gold-per-listed-hour objective implies a time cost about 5-6x larger than the 1 %/day carry rates used elsewhere.
- The project uses four different carry/wait costs and six different residual-value rules.

---

## 1. Answers to the ten questions

### Q1. Is the price-selection model coherent with the displayed-probability model? **No.**
- Selection: `sellmodel.best_price` (sellmodel.py:614-628) and `gold_per_hour` (890-917) use `Model.prob` (queue model, optionally isotonic/Platt/offset/hazard).
- Display: `filltable.fields` (filltable.py:264-304) replaces `rec_prob_{h}h` with `chance(table, offset, x, h)`. The fill table depends only on `x = (units at or below rec + stack_size)/demand_24h_p50`, not on price relative to P50 or on the candidate set.
- Concrete case (`demo_py.py`): synthetic commodity with about 397 units/day and a book of 30u at 95s, 200u at 1g and 400u at 1.05g. Python's anchor skips the 30u as bait (`BAIT_SKIP`=10 % of 397 = 39u), so `market_low` = 9999 and `rec` = 9999 (balanced, 24 h listing). Queue-model chances of `rec` are **0 % / 98 % / 100 %** (2/8/24 h). The fill-table chances exported as c2/c8/c24 are **24 % / 53 % / 76 %** (x = 0.126). The price was chosen because the queue model said 98 % in 8 h, and the user is shown 53 %. With q = 200 the queue model gives P8 = 0, while the table still shows 42 % at the same price.

### Q2. Are exported probabilities still valid after Lua changes the price? **No, and Lua never recomputes them.**
- `Data.Chances` (Data.lua:908-913) returns `entry.c2/c8/c24` as exported. `GearPlan` (Data.lua:579-633) reuses `g2/g8/g24` unchanged after moving the price, whether to under the cheapest, up to the cap, or back to the usual price when a cheaper dump exists.
- `UI.Decision` (UI.lua:1315-1329) shows `c_h` if `price <= rec`, else 0.8 if `price <= p_h`, else nothing.
- Undercut below `rec`: the chance of `rec` is shown (understated). Wall, floor, +50 % raise or craft floor above `rec`: either a hard-coded 80 % or no chance at all. Rounding is irrelevant on copper clients.
- Demonstrated with the real Lua code (`demo_lua.py`, `demo_dur.py`): price 9 499 and 10 499 both show "55 % in 8 h". Price 10 500 (1c more) shows "80 % in 8 h" when p8 = 11 000.

### Q3. Does posted quantity affect recommendations correctly? **No.**
- Python `q` is the market's median posted stack (`analysis.py:768`, `stack_sizes` 114-137), not the user's quantity. `c_h` uses `stack_size` (filltable.py:293).
- Lua: the shown chance ignores `qty`. In `demo_lua.py` case 1, qty 20 and qty 600 both show "42 % in 8 h". For qty 600 the fill table itself gives 35 % (x = 1.5).
- Two different "post fewer" warnings exist:
  - `StackWarning` compares qty with `d24`.
  - The wall batch warning compares qty with `vel x wallHours`. It is only issued in Smart + new arm + commodity + wall info.
- The fill table's x counts the new stack but excludes the user's own already-listed cheaper units (books are `without_own`, analysis.py:657). When the table was built, those units were counted (ItemBook reads all sellers). See A1-09.

### Q4. Do pricing rules contradict each other? **Yes, in several places.**
- Smart is the same as Undercut. Rule 4 picks `min(undercut, appPrice)`, and rule 5 raises any price below the undercut back up to it. Result: price = undercut whenever undercut <= 1.5 x appPrice (Data.lua:725-750).
- Lua undercuts the bait listing that Python's anchor deliberately ignores (sellmodel.py:684-713).
- Python `recommend` restricts candidates to prices at or above `max(floor, market_low)` (sellmodel.py:875-879), so `rec` can be above the cheapest listing with an accepted chance (balanced objective). Lua Smart replaces it with the undercut, which is below the floor, and then returns **Wait** because floor > lowest (Data.lua:754-766). Reproduced in `demo_lua.py` case 2: rec 10 499 >= floor 9 800, yet the result is "Wait".
- The wall price sits above the cheapest by construction. The floor and craft-floor rules then evaluate "floor > lowest" against the cheapest, not against the wall. So a wall post can be turned into Wait, and the Wait time is computed from units under the floor, not under the wall.
- The gear branch returns early and ignores `respectFloor`/`neverBelowCheapest`. Its craft-floor raise has no Wait guard (Data.lua:687-689), unlike commodities (774-787).
- Reserve floor and timing banner contradict each other (A1-14).

### Q5. Are liquidation/residual values consistent? **No.** Six rules (see A1-18):

| place | rule |
|---|---|
| `flipping.sweep` (flipping.py:283-286) | 0.85 x `liquidation_value(p24, P25)`. Units beyond 3 days are valued at 0.85 x 0.85 = 72 % of P25 |
| `flipresults` (215-233; UNSOLD_VALUE 1.0) | 100 % of `liquidation_value(p24 or p50 or min_now, P25)` |
| `portfolio` (40-56, 140-152) | 100 % of `liquidation_value(p24 or p50, P25)` |
| `sellplan` salvage (sellplan.py:93-97) | 0.85 x (reserve or P25 or P50) x (1 - cut) |
| `crafting.batch_value` (crafting.py:921-945) | `liquidation_value(p_h or p50 or min_now, reserve)` |
| `crafting` AH value (crafting.py:704-713) | price x (1 - cut) - 0.2 x deposit, assuming P = TARGET exactly |
| gear EV (Data.lua:609) | **zero** residual |
| craft floor | sunk cost + deposit |

### Q6. Deposits, and the missing residual in the gear EV
- Python deposit per hour comes from one of three sources (`analysis.deposit_hour` 840-849):
  1. Price Broker posts per unit-hour, keyed by item only. Factions, markets and durations are pooled, and deposit is assumed linear in hours.
  2. Mailbox deposit per unit / 24, which assumes every post was 24 h.
  3. vendor x 0.15 / 12 per hour, with one rate for faction and neutral.
- `engine_fields` (analysis.py:377-381) uses a fourth variant with no vendor fallback, so 0 deposit is possible.
- Lua uses the game's real deposits (`Post.Deposit`) for gear and the craft floor only.
- Gear EV `E = P p (1-cut) - (1-P) d` omits that an unsold item can still be vendored or disenchanted. For the decision rule "post iff E >= v", compare:
  - Code threshold: P* = (v + d)/(a + d).
  - Correct one-shot-then-fallback threshold: P* = d/(a - v + d).
- Realistic numbers (own-gear stats in report sec. 9: 0.67 g average sale, 0.14 g lost deposit per unsold): price 0.80 g, P24 = 0.30, deposit 0.15 g, vendor 0.25 g, cut 5 %.
  - Code: E = 0.123 g < 0.25 g, so the advice is "Sell it to a vendor".
  - Correct value of posting once then vendoring: 0.298 g, so posting is better by 19 %.
  - Thresholds: code 44 %, correct 22.7 %. Variants with chances between 23 % and 44 % are wrongly sent to the vendor; the observed own-gear sell rate is 40 %.
- The external review's example (10 g, P = 20 %, deposit 0.2 g, vendor 2 g) reproduces exactly through the real `Data.GearPlan`: ev = 17 400c, `post = false`. The correct value is 3.34 g.

### Q7. Does gear sell probability change with price? **No.**
`gear_chance_{h}h = rate x share[h]` (gearprice.py:284-285) is constant per variant. Lua moves the price inside [dump limit, cap], keeps the usual price despite a cheaper dump listing, and steps it down 10 % per unsold auction, all with the same `g_h`. The step-down rule implicitly assumes P rises when price falls, which the model denies.

### Q8. Can reserve prices or floors create economically unjustified waits? **Yes (code-level mechanism; frequency not measured).**
- The reserve uses a 2 %/day carry and no sale probability. It waits for a forecast +1.1 % (demo_reserve: cheapest 6 % under fair value) when timing (1 %/day, 5 % threshold) says Sell now.
- The Lua Wait time is "units under floor / sales per hour", often 1-2 h, shorter than the reserve's horizon of days. With a median undercut delay of 1.8 h (report sec. 9), the same Wait recurs.
- No counter of consecutive Waits exists. The `stuck` logic only counts posted-and-unsold auctions.
- The craft floor is a sunk cost and can wait forever (`craft.wait`).

### Q9. Does the objective maximize player utility? **No.**
- `gold_per_hour` maximizes net copper per **listed** hour (sellmodel.py:890-917). It has no repost/attention cost, which `choose_listing` does include (REPOST_COST 1 %), and no inventory constraint.
- Example (`demo_rec.py`): 10 000c at P = 0.98 earns 9 499c per item over 6.5 h. 10 499c at P = 0.60 earns 9 954c per item over 26 h. The rate objective picks the cheaper price, which implies time is worth at least 23c/h per 1 g item (about 5.6 %/day). That is 5x `WAIT_COST_DAY` and `CARRY_RATE_DAY` (1 %/day), and 2.8x `RESERVE_CARRY_DAY`.
- For a player with idle inventory and once-a-day sessions, listing hours are not scarce. Logins (active hours) and gold are.

### Q10. Confirmed bugs
- The gear EV uses a hard-coded 5 % cut on neutral houses.
- The craft floor uses the home-market cut on every market.
- `recL` is ignored by Duration Auto.
- The display is non-monotonic (80 % above `rec`).
- `recommend`'s fallback is dead code.
- Gear variants without p50 are dropped from Data.lua.
- `-inf` would break Data.lua.
- Cancelled auctions count as "unsold in a row" (gear step-down, stuck).
- `eta` (an unconditional median) is used as t_sold (the conditional mean).
- `evh_*` ignores the vendor-based deposit fallback.
- The methodology documents d = 0..D, but the code uses d = 1..D.
- No copper/silver unit bug was found; the copper path is consistent.
- `RoundPrice` can lift a floor or app price above the cheapest listing only on silver-step clients (potential).

---

## 2. Findings

Classes: CD = Confirmed defect, CMW = Confirmed methodological weakness, PD = Potential defect, UA = Unvalidated assumption, TD = Technical debt, IO = Improvement opportunity, DI = Documentation inconsistency.

### A1-01 Selected price and displayed probability come from different models
- **Class:** CMW
- **Where:** sellmodel.py:`recommend` 851-872, `gold_per_hour` 890-917; filltable.py:`fields` 264-304 (REPLACE 296-299); broker_export.py FIELDS c2/c8/c24 (73-76).
- **Evidence:** `rec.chances = {h: model.prob(best.price, qty, h)}`; later `k["rec_prob_{h}h"] = k["meas_prob_{h}h"]`. The queue chances are moved to `model_prob_*` and are not exported.
- **Impact:** In demo_py, `rec` is chosen with a promised P8 of 0.98 and shown with 0.53. The balanced objective's minimum chances (0.25/0.40/0.60) are enforced on the queue model, not on the chance the user sees. The user can see a `rec` with c8 below 40 % even though "balanced" promised at least 40 %. The selection inherits the queue model's documented miscalibration (32/49/68 % promised versus 70/74/73 % real).
- **Confidence:** high.
- **Fix:** One predictive contract P(fill | price, qty, book, H) used by the optimizer, the export and Lua. If the fill table is the better-calibrated model, use it inside `gold_per_hour`/`best_price`. At minimum, re-check the min-chance constraints on the shown chance.
- **Test:** A fixture item where the queue P8 is at least 0.4 and the table c8 is below 0.4. Assert that the exported `rec` respects the constraint under whichever model is shown.

### A1-02 Lua never recomputes a chance for the final price; UI.Decision mislabels it
- **Class:** CD
- **Where:** UI.lua:`UI.Decision` 1315-1329; Data.lua:`Chances` 908-913.
- **Evidence:** `if c[1] == hours and entry.rec and price <= entry.rec then chance = c[2]` ... `if p and p > 0 and price <= p then chance = 0.8`.
- **Impact:**
  - Prices below `rec` show `rec`'s chance, which understates it.
  - Prices above `rec` but at or below `p_h` show a fixed 80 %. That is the queue-model target the project itself found uncalibrated.
  - The display is non-monotonic: 10 499c shows "55 % in 8 h" and 10 500c shows "80 % in 8 h" (demo_dur.py). This happens whenever `rec < p_h`, which balanced mode produces whenever a 2 h price has the best rate.
- **Confidence:** high.
- **Fix:** Export the fill table (9x3 numbers plus offset) and compute x from the live book plus the typed quantity in Lua. Otherwise label the value "chance of the app price X", and never show the constant 0.8.
- **Test:** Lua unit test asserting the displayed chance is non-increasing in price for a fixed entry.

### A1-03 Smart mode reduces to "undercut the cheapest" and undoes Python's price selection
- **Class:** CMW (design contradiction)
- **Where:** Data.lua:`Suggest` 715-750.
- **Evidence:** Smart sets `price = undercut` if `undercut < appPrice`, else `appPrice`. Rule 5 then raises any `price < undercut` to `undercut` if `undercut <= floor(price*1.5)`.
- **Impact:**
  - In Smart mode (the default), `rec`/`p_h` only matter when there is no competitor or when the cheapest listing is more than 1.5x the app price.
  - The objective A/B (20 % arm B) and the whole queue/objective machinery have almost no effect on posted commodity prices. The A/B therefore has near-zero power (A1-24).
  - It matches report sec. 9(a) ("rec = minNow - 1 in 56 %"), but here the mechanism is Lua, not Python.
- **Confidence:** high (code logic).
- **Fix:** Decide which layer decides. Either Smart posts `rec` unless the live book has changed materially (re-evaluate with the exported table), or Python stops optimizing a price that is never used.
- **Test:** Property test over random books and app prices. Measure the share of Suggest outputs that equal `Undercut(lowest)` and assert the intended behaviour.

### A1-04 Lua undercuts bait listings that Python's anchor deliberately ignores
- **Class:** CD (contradicts documented rule 12.2c)
- **Where:** sellmodel.py:`market_anchor`/`market_low` 684-713 vs Data.lua:`LowestCompetitor` 369-379 and `Suggest` 715-750.
- **Evidence:** Python skips the cheapest `BAIT_SKIP x daily` units (10 %). Lua's `LowestCompetitor` takes the absolute cheapest non-own unit.
- **Impact:** In demo_py, the app price is 9 999 and Lua posts 9 499 (-5 %) because 30 units at 9 500 sit there. Python's methodology says a few bait listings "do not set the market"; Lua lets them set it. The loss per unit equals the bait gap, up to 33 % (the 1.5x cap applies in the other direction).
- **Confidence:** high.
- **Fix:** Export the anchor (or `market_low`) and `BAIT_SKIP`, and apply the same skip in `LowestCompetitor` for the undercut target. Keep the true cheapest only for the "units ahead" count.
- **Test:** Lua test where 1 unit at 50 % of the market plus 200 units at the market price give a suggestion near the market price.

### A1-05 Python `rec` (at or above the floor) becomes Wait in Lua
- **Class:** CD (rule contradiction)
- **Where:** sellmodel.py:`allowed` 875-879, `recommend` 860-867; Data.lua:`Suggest` 725-766.
- **Evidence:** `rec >= max(floor, market_low)` by construction. Lua sets `price = undercut < rec`, finds `price < entry.floor` and `entry.floor > lowest`, and returns `nil, "Wait: the app's floor ... is above the cheapest auction"`.
- **Impact:** `demo_lua.py` case 2 has rec 10 499, floor 9 800 and cheapest 9 500. Python says "post at 10 499 (42 % in 8 h)" and Lua says Wait. The user is told to wait even though the app's optimizer found a postable price above the floor.
- **Confidence:** high.
- **Fix:** When floor > lowest and `rec >= floor` exists, offer `rec` (with its chance) instead of Wait. Wait only when no candidate at or above the floor meets the min-chance constraint.
- **Test:** The case 2 fixture; expect price = rec.

### A1-06 Duration Auto ignores the listing of the recommended price (`recL` unused)
- **Class:** CD
- **Where:** Data.lua:`DurationIndex` 808-834 (821-825); broker_export FIELDS `recL` (72); UI.lua:RefreshTotals "(app advice)".
- **Evidence:** `local _, used = Data.AppPrice(entry, hours)` is called without `objective`, so it reads `l{8}`. A grep for `recL` across the addon finds no reader.
- **Impact:** Under the gold-per-hour or balanced objective, `rec` was chosen jointly with L (often 2 h). The addon posts it with `l8` (the 13.1 choice for p8, usually 24 h). The economics of the choice (deposit x L, P_L) no longer hold, and the deposit can be 12x the one optimized for. demo_dur.py: recL = 2 gives index 3 (24 h).
- **Confidence:** high.
- **Fix:** In `DurationIndex`, when the price used is `rec`, return `INDEX_OF_HOURS[entry.recL]`.
- **Test:** Lua test with `rec`, `recL = 2`, `l8 = 24` and objective balanced; expect index 1.

### A1-07 Shown chances ignore the user's quantity; Python q is the market median stack
- **Class:** CD
- **Where:** analysis.py:768 (`stack = stacks.get(key) or 1`), 114-137; filltable.py:293; UI.lua:1315-1329.
- **Evidence:** `x = (ahead + (k.get("stack_size") or 1)) / daily`. Lua has no qty term in `Decision`.
- **Impact:** demo_lua case 1: qty 20 and qty 600 both show "42 % in 8 h". The table gives 58 % (qty 20 at the real posted price) and 35 % (qty 600). Users posting large stacks are shown chances that are too high. The only signal is a text warning if qty > d24.
- **Confidence:** high.
- **Fix:** Lua computes x with the typed quantity (requires A1-02's export). Python exports `d24` (already there) and the bucket table.
- **Test:** Lua test: the displayed chance strictly decreases as qty crosses bucket edges.

### A1-08 Fill-table x uses different denominators in build and in use
- **Class:** PD
- **Where:** filltable.py:`tries` 139 (`daily = ib.daily(t)` = 7-day mean of detected sales, unscaled); `fields` 288 (`demand_24h_p50`, the median of 24 h windows at the current hour ±1, scaled by `(1 - miss)` and the demand factor, analysis.py:654-657, 852-855).
- **Evidence:** The two definitions of "a usual day" differ. The median is below the mean for skewed demand, and the miss scaling lowers it further.
- **Impact:** x at use time is systematically larger than x at build time (by mean/median x 1/(1-miss)). The shown chances are biased low by up to one bucket (about 5-8 points in 8 h). That partly hides the issue in A1-09.
- **Confidence:** medium (direction is code-certain; size needs data).
- **Fix:** Use one denominator (store the per-item `ib.daily` at build and use the same at serve time, or build with the model's `demand_24h_p50`).
- **Test:** For the top items, log both denominators and their ratio distribution; then a regression test asserting that the same function is used.

### A1-09 Own listed units are excluded from "units ahead" for the new stack
- **Class:** CMW
- **Where:** analysis.py:`without_own` 1003-1008 and 655-657; sellmodel.py `Book.ahead`; filltable.py:291-293; Data.lua `Levels`/`UnitsUnder`/`LowestCompetitor` (`not a.mine`); methodology.py:113-115 ("you never queue behind yourself").
- **Evidence:** `books[key] = without_own(acc.book, own_book)`.
- **Impact:** In a FIFO-by-price commodity AH, your own cheaper units are bought before your new stack. Excluding them is right for "do not undercut yourself" but wrong for P(new stack fills). Probabilities, the wall guard and the Wait time are optimistic when the user already has units listed. The fill-table build counts all sellers including you (ItemBook), so build and use are inconsistent.
- **Confidence:** high (logic); impact medium.
- **Fix:** Keep own units out of the undercut target, but include own units at or below p in `ahead` for P/x/eta.
- **Test:** Fixture with 300 own units at p-1 and a new stack at p: P must drop.

### A1-10 Gear EV ignores the residual value of an unsold item
- **Class:** CMW (high economic impact)
- **Where:** Data.lua:`GearPlan` 604-629; methodology.py:1250-1258; report sec. 9.1.
- **Evidence:** `local ev = chance * price * (1 - cut) - (1 - chance) * deposit` ... `if ... best.ev < alt + minMargin then plan.post = false`.
- **Impact:**
  - Realistic case (sec. 1 Q6): wrong "vendor" advice for any P in [22.7 %, 44 %].
  - External example reproduced in real Lua: ev 1.74 g versus a correct 3.34 g.
  - Under "repost until sold" with no time cost, the value is EV/P = 0.97 g, against 0.25 g vendor.
  - The bias favours early liquidation of gear, and the observed own sell rate (40 %) sits in the mis-decided band.
- **Confidence:** high.
- **Fix:** `V_post = P·a + (1-P)·(max(v, V_next) - d)` with V_next at least v (one-shot bound). Optionally add a per-relist attention cost and a cap on the number of relists.
- **Test:** Lua test where price 0.8 g, P 0.30, dep 0.15 g, vendor 0.25 g must give `post = true`. Also re-run the sec. 9.1 own-gear backtest with the corrected rule.

### A1-11 Gear chance is independent of price
- **Class:** CMW
- **Where:** gearprice.py:284-285 (`rate * share[h]`); Data.lua:`GearPlan` 590-603.
- **Evidence:** No price term appears anywhere in `rate`. Lua moves the price (up to the cap, or holds the usual price above a cheaper dump) and keeps `g_h`.
- **Impact:**
  - Posting at the usual price while a same-suffix listing sits below 0.8 x usual still shows the variant's average chance. Buyers will take the dump first, so the true chance is much lower.
  - Posting at the cap (P75) shows the same chance as just under the cheapest.
  - EV and vendor decisions are biased toward higher prices.
- **Confidence:** high.
- **Fix:** Add a price elasticity term, e.g. logit P = a_variant + b·ln(price/ref) + c·[cheaper same-suffix listing exists], fitted on ended gear auctions with b ≤ 0.
- **Test:** Backtest the Brier score by price/ref bucket. Assert a monotone decrease.

### A1-12 Hard-coded 5 % cut in the gear plan (neutral houses take 15 %)
- **Class:** CD
- **Where:** UI.lua:`SuggestContext` 1404 (`cut = 0.05`); Data.lua:608.
- **Evidence:** `return { commodity = false, qty = 1, deposits = deposits, vendor = vendor, cut = 0.05 }`. Python `cut_of` uses 0.15 for neutral (sellmodel.py:92-93), and `UI.Decision` uses 0.85/0.95 by faction.
- **Impact:** On neutral (goblin) houses, the gear EV is overstated by 0.10·P·price, which biases toward posting. `gde` is computed in Python with the market's cut, so the two sides of the comparison use different cuts.
- **Confidence:** high.
- **Fix:** Derive the cut from `SplitMarket(CurrentMarket())` as `UI.Decision` already does.
- **Test:** Lua test on pve_neutral expecting `ev` computed with 0.15.

### A1-13 Craft floor uses the home-market cut on every market, adds a refundable deposit, and is a sunk cost
- **Class:** CD (cut) + CMW (deposit, sunk cost)
- **Where:** craftfloor.py:`collect` 84-99 (single `settings.cut` from the home market); CraftCost.lua:`Floor` 263-279; Data.lua:770-787.
- **Evidence:**
  - `out = {"settings": settings(sellmodel.cut_of(markets.faction_of(market)))}` with `market = home_market`.
  - `value = (cost*(1+margin) + deposit)/(1-cut)`.
- **Impact:**
  - A faction home posting on a neutral house understates the floor by 11.8 %.
  - The deposit is returned when the item sells (as Python itself assumes: "lost when it does not sell", sellmodel.py:899-901), so adding it to the sale-price break-even double counts.
  - A floor based on sunk cost can produce indefinite Waits (A1-15).
- **Confidence:** high (cut, deposit); medium (economic size).
- **Fix:** Send per-market cuts. Use `(cost·(1+m))/(1-cut)` plus an expected lost deposit `(1-P)·d/(P·(1-cut))` if a probability is available. Present the craft floor as advice, not a hard Wait, or require it only above market value.
- **Test:** Lua test where a neutral market gives floor = cost/0.85.

### A1-14 Reserve floor (2 %/day, no probability) contradicts timing advice (1 %/day, 5 % threshold)
- **Class:** CD (contradiction) / CMW
- **Where:** selltiming.py:`reserve_price` 276-304 vs `timing` 184-249; Data.lua:754-767 and `Timing` 841-905.
- **Evidence:** demo_reserve.py: with the cheapest 6 % under fair value and a half-life of 24 h, reserve = 1.011 x cheapest, so Lua says Wait. The timing best gain is 2.6 % < 5 %, so `sell_when = now` and the card banner says "Sell now".
- **Impact:** Contradictory advice on the same card. The reserve forecasts the daily lowest price, which ignores sale probability, deposit and the cost of a missed sale.
- **Confidence:** high.
- **Fix:** One decision rule: post now iff `V_post_now >= V_wait`, using the same carry rate and the same price-change forecast. Derive the floor from the timing rule (reserve = best future gain only if at least WAIT_MIN_GAIN).
- **Test:** Python test: for any k, reserve > price_now implies `timing.code != "now"`.

### A1-15 Wait loops: no limit on consecutive waits; Lua wait time is unrelated to the reserve horizon
- **Class:** PD
- **Where:** Data.lua:`WaitEstimate` 431-452 (units under threshold / vel, 1..72 h), 754-787; selltiming.py `QUEUE_*`; no Wait counter anywhere (grep).
- **Evidence:** After `est.hours`, new sellers (median undercut delay 1.8 h, report sec. 9) refill the space below the floor. The floor only changes at the next download, and the stuck logic counts only posted auctions.
- **Impact:** Items can be held for days on a +1 % forecast or on a sunk craft cost. Report sec. 9(a) found the floor above minNow in 46 % of cases before the P4 fix; there is no post-fix measurement.
- **Confidence:** medium.
- **Fix:** Log Wait suggestions (Lua) and count consecutive Waits per item. After N waits or T hours, switch to posting at the best price at or above the market anchor, or show the expected value of waiting versus posting.
- **Test:** Instrumentation plus a replay test: simulate an hourly book with steady undercutters and count Waits.

### A1-16 Gold per listed hour is the wrong utility for a seller with finite inventory
- **Class:** CMW
- **Where:** sellmodel.py:`gold_per_hour` 890-917; `recommend` 860-866; `OBJECTIVE = 2` (63).
- **Evidence:** `rate = net / max(hours, 0.25)`. There is no repost/attention cost (compare `selltiming.choose_listing` 86-107, which includes REPOST_COST) and no inventory or slot constraint.
- **Impact:** The implied time value is at least 5.6 %/day (demo_rec: chooses 9 499c in 6.5 h over 9 954c in 26 h). The rule favours cheap prices and short listings (reposting every 2 h needs the player online), versus a project-wide carry of 1-2 %/day.
- **Confidence:** high (formula); value judgement medium.
- **Fix:** Maximize the expected value per item, `V = E[net]/P - λ·E[time] - κ·E[#relists]`. Here λ is a single project carry rate (A1-19) and κ is the per-login/attention cost. Rate maximization should only apply when AH slots or capital bind.
- **Test:** Backtest own posts with both objectives on the realized net per item and per login.

### A1-17 `eta` (unconditional median) is used as t_sold ("expected hours when it sells")
- **Class:** CD (formula input does not match its definition)
- **Where:** sellmodel.py:`eta` 630-668 (unsold windows set to `hours*10`; returns None if median > hours); `gold_per_hour` 909-911 (`t_sold = eta if eta is not None else L*0.75`); methodology.py:194-196.
- **Evidence:** The docstring says "t_sold = expected hours to sell when it sells".
- **Impact:** For P = 0.6 with uniform sell times, t_sold comes out as 0.83L instead of 0.5L, and the rate is understated by about 22 %. For P < 0.5 a constant 0.75L is used. Comparisons are distorted in favour of high-P (low) prices, which compounds A1-16.
- **Confidence:** high.
- **Fix:** Compute the conditional mean over the windows that sold.
- **Test:** Synthetic windows with a known sell-time distribution.

### A1-18 Six inconsistent residual/liquidation rules
- **Class:** CMW
- **Where:** flipping.py:46 and 283-286; flipresults.py:43 and 215-233; portfolio.py:40-56 and 140-152; sellplan.py:35 and 93-97; crafting.py:704-713 and 921-945; Data.lua:609.
- **Evidence:** See the table in Q5. Floors differ across them (P25 `floor_price` vs reserve `sell_floor` vs P50), as do the haircuts (0.85, 0.85², 1.0, 0) and the probabilities (P = TARGET assumed in crafting).
- **Impact:**
  - The same unit has different values in Flips (−28 % on the excess), My flips, Portfolio (which sets the flip capital: portfolio feeds `flipping.AUTO_CAPITAL`, analysis.py:735-737) and Crafting.
  - Flip profit and flip success use different scales, so "succeeded" in My flips is more lenient than the decision rule that created the flip.
- **Confidence:** high.
- **Fix:** One `residual_value(item, units, horizon)` function with one floor definition and one haircut, used everywhere including the gear EV.
- **Test:** A cross-module test: the same item and units must give the same residual.

### A1-19 Four different carry/wait costs, plus REPOST_COST and DURATION_TIE
- **Class:** TD / CMW
- **Where:** selltiming.py:52-56 and 68-69 (WAIT_COST_DAY 0.01, RESERVE_CARRY_DAY 0.02, REPOST_COST 0.01); sellplan.py:34 (CARRY_RATE_DAY 0.01); implicit ≥5.6 %/day in `gold_per_hour`; tuning.py:244-288 and 357-365.
- **Evidence:** Separate tuning parameters with overlapping meaning.
- **Impact:** Contradictory advice (A1-14, A1-16); a tuning change has inconsistent effects.
- **Confidence:** high.
- **Fix:** One `CARRY_RATE_DAY` and one `ATTENTION_COST` per relist, referenced by all modules.
- **Test:** Static test asserting that all modules read the same constant.

### A1-20 sellplan: a third optimizer with its own salvage that is never sent to the addon
- **Class:** TD / CMW
- **Where:** sellplan.py:46-101; analysis.py:813-820; FIELDS (no `dp_*`).
- **Evidence:** The salvage is 0.85 x reserve x (1-cut). The reserve is itself an optimistic forecast (A1-14), which inflates the terminal value and favours waiting. P is for a full stack, with no partial fills.
- **Impact:** The app can show a DP plan (price, L, wait) that contradicts `rec` and the Lua suggestion. It adds cost and confusion.
- **Confidence:** high.
- **Fix:** Either make the DP the single decision engine (with the A1-01 contract) or remove it.
- **Test:** Consistency test: `dp_price` versus `rec` on fixtures.

### A1-21 `recommend` fallback is dead code
- **Class:** CD (minor)
- **Where:** sellmodel.py:859.
- **Evidence:** `base = res.get(plan_hours) or next(...)`. A `HorizonResult` with `price=None` is truthy (demo_rec.py), so p2/p24 are never used and objective 0 returns None when p8 waits.
- **Impact:** Arm-B items (objective 0) lose `rec` when only p8 waits. Lua then falls back to `p24`/`p2` via `AppPrice`, so the impact is small, but the `rec_why`/`c_h` fields are missing.
- **Confidence:** high.
- **Fix:** `base = res.get(plan_hours) if res.get(plan_hours) and res[plan_hours].price else next(...)`.
- **Test:** Unit test with res[8].price None.

### A1-22 Cancelled auctions count as "unsold in a row" (gear step-down and "stuck") and as failures in the own gear rate
- **Class:** PD
- **Where:** gearprice.py:`own_results` 101-126 (`outcome IN ('sold','expired','cancelled')`; `elif open_: streak += 1`), 274-277 (own Beta-Binomial with n including cancelled); selltiming.py:`unsold_counts` 315-349 (streak counts cancelled); vs gearprice.`counts` 87-90 (market excludes cancelled).
- **Evidence:** Shown in the code.
- **Impact:**
  - A user who cancels to reprice triggers -10 % steps and "Sell now at the 2 h price".
  - The own gear rate is biased low relative to the market rate, so the vendor advice triggers more often.
- **Confidence:** medium (depends on how often users cancel).
- **Fix:** Exclude cancelled auctions from the streaks and from n (treat them as censored), matching the market counts.
- **Test:** Fixture with the outcome sequence cancelled, cancelled, sold; expect streak 0.

### A1-23 Gear variants priced only from siblings are not exported
- **Class:** CD
- **Where:** broker_export.py:`collect` 303.
- **Evidence:** `if not any(entry[i] for i in range(5)): continue` checks only p2/p8/p24/floor/p50. demo_export.py: a variant with `gear_price`, `rec` and `g24` but no sales is dropped.
- **Impact:** Exactly the variants that need the sibling/suffix model (no own sales) get no gear plan in game. Lua falls back to undercutting or "type a price".
- **Confidence:** high.
- **Fix:** Include `gpr` and `rec` in the "has a price" test.
- **Test:** The `demo_export.py` fixture as a unit test.

### A1-24 The old 20 % objective A/B has almost no treatment in Smart mode and is crossed with the 50 % rules A/B
- **Class:** CMW
- **Where:** backtest.py:251-262; analysis.py:806-808; Data.lua:640-750; rulesab.py.
- **Evidence:** The arm only changes `rec` (sec. A1-03, Smart posts the undercut). The arms are re-drawn every ISO week per item. They are crossed independently with `abOld`. Metric "gold per hour listed" (objective A/B) versus "net per post" (rules A/B).
- **Impact:** The test cannot detect a difference that Lua erases. Weekly re-draws let posts carry over between arms. Two metrics on overlapping populations make the results hard to interpret.
- **Confidence:** high (mechanism); power not measured.
- **Fix:** Retire it, or restrict the analysis to posts where `price == rec` (postLog has `appPrice` and `priceMode`). Pre-register one metric.
- **Test:** Compute the share of own posts with `unitPrice == appPrice` per arm.

### A1-25 Deposit model: Python's linear per-hour deposit versus the game's real deposits; four fallbacks
- **Class:** UA
- **Where:** analysis.py:`deposit_hour` 840-849, `my_deposits` 302-315 (`/24` at 381), `engine_fields` 377-381 (no vendor fallback, so 0); ownresults.py:`deposit_per_hour` 724-734 (item key only, all markets and durations pooled); crafting.py:626-637 (DEPOSIT_RATE 0.15 per 12 h).
- **Evidence:** Shown in the code.
- **Impact:**
  - The deposit term in `gold_per_hour`, `choose_listing` and `sellplan` can be off by a factor of 3 (the /24 assumption for 2 h or 8 h posts) or more (faction versus neutral, unknown game rate).
  - `evh_*` and `rec` use different deposits for the same item.
  - `my_deposits` keys `(item, "")`, so suffix variants never get their own deposit.
- **Confidence:** medium.
- **Fix:** Store deposit per (market, item, duration) from postLog. Validate linearity against `C_AuctionHouse.Calculate*Deposit` for 2/8/24 h. Use one function.
- **Test:** Compare Python's predicted deposits with the logged `p.deposit` for each duration.

### A1-26 Gear chance(L) = rate x share(L) assumes the 24 h sell-time profile applies to 2/8 h listings
- **Class:** UA
- **Where:** gearprice.py:93-98, 228-233 (fallback {2: .15, 8: .40, 24: .75}), 284-285.
- **Evidence:** `rate` is pooled over auctions of all durations (exposure bias). `share` is the share of sold auctions selling within L of the post. The fallback's 0.75 at 24 h contradicts share(24) = 1 when the maximum listing is 24 h.
- **Impact:** EV by duration and the vendor decision depend on unvalidated shares.
- **Confidence:** medium.
- **Fix:** Model hazard by duration with censoring (as in survival.py); stratify by listed duration.
- **Test:** Calibrate g2/g8 on own gear posts by duration.

### A1-27 Rounding can lift a price above the cheapest or above the cap on silver-step clients
- **Class:** PD (low)
- **Where:** Core.lua:`RoundPrice` 246-256 (round half up); Data.lua:688, 765, 784, 799 (floor, app, craft and limit prices in copper).
- **Evidence:** With step 100, a floor of 12 360 and a cheapest of 12 380, the raise passes (floor ≤ lowest) and `RoundPrice` gives 12 400 > lowest.
- **Impact:** Only when `SupportsCopperValues()` is false. Not observed in Forever.
- **Confidence:** low.
- **Fix:** Round down (`floor`) for prices that must stay under a bound, and round up only for floors that must not be undercut, then re-check the bound.
- **Test:** Lua test with a mocked `SupportsCopperValues = false`.

### A1-28 Non-finite floats are written unguarded into Data.lua
- **Class:** PD
- **Where:** broker_export.py:`_lua_scalar` 394-401, `_value` 220-233.
- **Evidence:** `repr(float('-inf'))` gives `-inf`, which Lua 5.1 evaluates as `-(nil)` and raises a runtime error that aborts loading the whole data file. `nan` silently becomes nil. `int(round(nan))` in an INT field raises and the export fails. No current code path was found that produces ±inf in exported floats.
- **Impact:** A single bad value would disable all prices in game.
- **Confidence:** low (trigger), high (consequence).
- **Fix:** `if not math.isfinite(v): return "nil"`.
- **Test:** Unit test with inf, -inf and nan.

### A1-29 Data.lua write is atomic per file but not durable, and the pair is not atomic
- **Class:** TD (low)
- **Where:** broker_export.py:`_write_atomic` 514-522, `write` 525-534.
- **Evidence:** mkstemp in the same directory plus `os.replace` (atomic). There is no `fsync`, and Data.lua and the .toc are replaced separately.
- **Impact:** A power loss could leave an empty file on some filesystems; the risk is negligible otherwise. The positional contract is safe because `fields` is shipped inside the file and the addon maps by name (`Named`, Data.lua:271-281). Trailing None values are popped and inner None values become `nil` holes, which `Named` handles.
- **Confidence:** high.
- **Fix:** `fh.flush(); os.fsync(fh.fileno())` before replace.
- **Test:** None needed.

### A1-30 GearPlan's craft-floor raise has no Wait or vendor re-check
- **Class:** CD (minor)
- **Where:** Data.lua:687-690.
- **Evidence:** `if craft ... and price < craft.price then price = craft.price`. The vendor decision and EV were computed at `plan.price`, and the chance is unchanged.
- **Impact:** The EV shown in the reason (and the "post" decision) refers to a different price. A crafted gear piece can be posted far above the market with the variant's average chance.
- **Confidence:** high.
- **Fix:** Recompute EV at the raised price (once A1-11 exists) and apply the same Wait rule as commodities.
- **Test:** Lua test.

### A1-31 Two "post fewer" rules and one hard-coded 80 % header
- **Class:** DI / TD
- **Where:** Data.lua:`StackWarning` 923-931 (qty > d24) vs 789-797 (qty > vel x wallHours); UI.lua:1120 (header "80 % chance to sell" above measured chances), UI.lua:395 and 755 (tooltips "price to sell within N h (80 %)" while AppPrice returns `rec` under balanced and ignores Sell within).
- **Evidence:** Shown in the code.
- **Impact:** Inconsistent messages; the user's "Sell within" setting does not change the price in balanced mode.
- **Confidence:** high.
- **Fix:** One batch rule based on the same P(fill | qty). Fix the labels.
- **Test:** UI text tests.

### A1-32 Methodology and report say reserve = max over d = 0..D; code uses d = 1..D
- **Class:** DI
- **Where:** methodology.py:593; report sec. 8.3; selltiming.py:293.
- **Evidence:** `for d in range(1, max(1, int(RESERVE_DAYS)) + 1)`.
- **Impact:** The documented formula would always put the reserve at or above the price now, which means a permanent Wait. The code is correct; the docs are wrong.
- **Confidence:** high.
- **Fix:** Correct the docs.
- **Test:** None.

### A1-33 Methodology claims about own units, chances and the gear Duration
- **Class:** DI
- **Where:** methodology.py:113-115 ("you never queue behind yourself": false for the new stack, A1-09); 1237-1239 (chance(L) presented as measured; the fallback shares are not mentioned); 1254 ("Duration Auto follows it" is true for gear, but not stated for `rec`, A1-06); 122-128 ("exported with its chance ... listed for the time of section 13"; `recL` is not used in game); tuning.py:636-638 (My flips help text says "share of the 24 h price", but the code uses `liquidation_value`).
- **Impact:** Users and reviewers are misled.
- **Confidence:** high.
- **Fix:** Edit the text.
- **Test:** None.

### A1-34 Report sec. 10.2 omits that rule 5 erases rule 4 in Smart mode
- **Class:** DI
- **Where:** report sec. 10.2 vs Data.lua:725-750.
- **Impact:** The ordered-rules description suggests the app price matters in Smart mode; it rarely does (A1-03).
- **Confidence:** high.
- **Fix:** State it explicitly.
- **Test:** None.

### A1-35 `pricing.py` is unreferenced legacy logic with different queue semantics
- **Class:** TD
- **Where:** pricing.py (no importer; grep finds none outside itself).
- **Evidence:** `units_below` uses strict `<`, while `Book.ahead` uses `<=`.
- **Impact:** None at runtime. It is a confusing parallel model.
- **Confidence:** high.
- **Fix:** Delete it or mark it as legacy.
- **Test:** None.

### A1-36 Tuning redundancies relevant to pricing
- **Class:** TD
- **Where:** tuning.py:137-288, 355-365, 568, 638.
- **Evidence:**
  - `FLOOR_RULE` and `RESERVE_RULE` both feed `sell_floor`.
  - `STRICT_TARGET` is ignored once recalibrated (`targets_of`).
  - `QUEUE_TOP_MIN_CHANCE` (0.25) and `MIN_CHANCE_2H` (0.25) are separate knobs for related notions.
  - `LIQ_EXTRA`, flipping `UNSOLD_VALUE` and `SALVAGE` are all 0.85 but compound differently.
  - `myflip_unsold_value` is 1.0 versus 0.85.
  - The `TARGET` 80 % only affects p_h, which Smart barely uses.
- **Impact:** Tuning surface far larger than the effective degrees of freedom; changes have non-obvious or no effect.
- **Confidence:** high.
- **Fix:** Consolidate (see A1-18 and A1-19) and hide knobs that have no effect in Smart mode.
- **Test:** Static.

### A1-37 Fill-table outcome definition: the coarse timing and the "a higher sale implies ours sold" assumption are not validated per horizon
- **Class:** UA
- **Where:** filltable.py:`ItemBook` 80-127 (sale time = (last_seen + ended_at)/2), `tries` 133-147.
- **Evidence:** With hourly scans the sale time has about ±0.5 h error, which is material for the 2 h bucket. Buyers skipping cheap units, and cancellations of cheaper units, make "a higher sale happened" an imperfect proxy (the report admits about 9 points of optimism). The own offset is fitted on 8 h only and applied to 2 h and 24 h.
- **Impact:** The 2 h chances are least reliable.
- **Confidence:** medium.
- **Fix:** Validate per horizon on own posts (2/24 h outcomes exist in `ownresults.cases`). Fit a per-horizon offset.
- **Test:** Calibration plot per horizon.

---

## 3. Items checked with no defect found
- Copper vs silver: all Python prices and Lua `unitPrice` values are in copper. `PriceStep` handles silver-only clients. No unit mismatch was found apart from A1-27.
- Post duration: Lua logs the duration index (Post.lua:69). `ownresults.import_broker` maps it through `DURATION_HOURS` (ownresults.py:113), so `duration_h` is correct.
- Fill-table bucket edges: `bisect_left` places a value equal to an edge in the lower bucket, consistent with `label()`.
- `tries` stops 24 h before `t_end`, so the 24 h outcomes are complete.
- `market_low` caching keys on (MAX_UNDERCUT, BAIT_SKIP). `shifted` models reuse `fixed_low`, which is correct.
- `UI.Decision` after-cut multiplier uses 0.85/0.95 by faction, consistent with `cut_of`.

## 4. Notes on the context documents
- Report sec. 7.9 and 10.2 describe the mechanics accurately but omit the interaction effects (A1-03, A1-05, A1-06, A1-07).
- Report sec. 8.3 has the wrong index range (A1-32).
- The external review's "price/probability incoherence" and "gear residual value" points are confirmed in code. Its numerical example reproduces exactly through the real `Data.GearPlan` (1.74 g ev, `post = false`).
- No memory content was used for this audit.
