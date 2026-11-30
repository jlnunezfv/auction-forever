# Price analysis: recommended sell price and item turnover

This document explains how to turn the auction history collected by the
Auction Forever downloader (`data/history.db`, see `downloader/README.md`)
into two numbers per item and per auction house:

1. **Turnover (sell-through rate, STR):** of all units put up for sale, what
   share is actually bought before the auction ends.
2. **Recommended maximum sell price:** the highest unit price at which a new
   listing still has a good chance of selling within its listing duration.

It covers the reasoning, the biases in the data and how to correct them, time
windows, confidence and minimum sample sizes, and ready-to-run SQL and
pseudocode against the real schema. Every rule is illustrated with numbers
from a real `history.db` (EU, downloaded on 2026-11-29).

All prices are **copper per unit** (1 gold = 100 silver = 10,000 copper).

---

## 1. Summary

- **Do not trust "sold" as stored.** In the real data, 37–61 % of the units
  recorded as `sold` for common trade goods (and 96 % for Purple Lotus) are
  really cancellations: the same item and the
  same quantity reappear at the same or a lower price in the next scan
  (re-listing), or the auction vanished while clearly cheaper listings of the
  same item stayed on the AH (no buyer does that). Clean these out first
  (section 4).
- **Measure turnover as a rate per hour, not as "ended auctions that sold".**
  Until the history is longer than the longest listing duration (24 h), the
  auctions that already ended are mostly the fast sellers, so the naive STR is
  too optimistic (Purple Lotus: naive 53 %, but only about 20 % of its units
  sell within a typical 8-hour listing).
  Use the hazard method (section 5.2); switch to the completed-listings method
  once there are a few weeks of data.
- **The recommended max price is the lowest of three ceilings** (section 6):
  1. the price-response curve: the highest price at which the observed
     sell-through still reaches the target (default 50 %),
  2. the queue: the highest price such that the units listed cheaper than you
     can be bought by expected demand during your listing duration,
  3. the 90th percentile of genuinely sold unit prices (a sanity cap).

  A **floor** (25th percentile of genuine sale prices, never below the vendor
  price) tells you when the market is too low to sell at all.
- **Every number comes with a confidence grade** (A/B/C) based on how many
  independent auctions it rests on (section 8). With fewer than 30 ended
  auctions or 10 genuine sales in the window, widen the window to 30 days or
  pool the whole region; otherwise show "not enough data".
- **The official list of per-item KPIs** (8 core values for the addon and 5
  analysis values for the app window), with exact definitions and SQL, is in
  section 11, and the methodology v2 (house-level markets, best price to
  sell within 2, 8 and 24 hours at 80 %, item analysis section, time
  patterns, mailbox sales) is in section 12.

---

## 2. The data we have

### 2.1 Tables used

| Table | Key columns for this analysis |
| --- | --- |
| `snapshots` | `region`, `house_id`, `taken_at` (UTC unix time of the data), `auctions` |
| `item_snapshots` | per item per scan: `min_price`, `median_price` (quantity-weighted), `quantity`, `auctions` |
| `auctions` | one row per auction: `item_id`, `unit_price`, `start_quantity`, `quantity` (left when last seen), `sold_quantity`, `time_left` (when last seen), `first_seen`, `last_seen`, `ended_at`, `outcome` (`sold` / `expired` / `unknown`, NULL while listed) |
| `sales_hourly` | per item per house per hour: `sold`, `sold_value`, `unknown`, `expired` (units) |
| `items` | `name`, `quality` |
| `houses` | `name`, `faction` |

How the downloader fills these (from `history.py`):

- `start_quantity` is the quantity the first time the auction was seen; it is
  never updated.
- When a commodity auction shrinks between two scans, the difference is added
  to `sold_quantity` (a partial purchase).
- When an auction disappears, `guess_outcome(time_left, gap)` decides:
  `gap ≤ min(time_left)` → `sold`; `gap ≥ max(time_left)` → `expired`;
  otherwise `unknown`. For `sold` the remaining quantity is also added to
  `sold_quantity`. The `time_left` buckets are SHORT < 30 min, MEDIUM
  30 min–2 h, LONG 2–12 h, VERY_LONG 12–48 h.
- Ended auctions are deleted after `keep_auction_days` (default 30).
  `sales_hourly` is kept forever but has no per-auction prices.

### 2.2 The real data set used for the examples

A copy of the user's `history.db`, taken on 2026-11-29 at 17:38 UTC:

| | |
| --- | --- |
| Houses with data | 12 (EU; 4 Alliance, 4 Horde, 4 Blackwater) |
| Scans in `snapshots` | 72 (6 per house, 12:44 to 17:22 UTC, **4.6 hours**) |
| Auctions tracked | 3,405,268 (1,902,944 still listed) |
| Distinct items | 7,752 |

The examples use house **110 (Alliance Auction House)**, about 330,000
auctions per scan. 4.6 hours is far too short for final prices (section 7), so
the numbers below show how the method behaves, not trading advice yet.

### 2.3 Facts observed in the real data

**Listing durations.** Auctions first seen in the latest scan show
`LONG` 61 %, `MEDIUM` 24 %, `VERY_LONG` 15 %. That fits listing durations of
2 h (shows as MEDIUM), 8 h (LONG) and 24 h (VERY_LONG). So the longest listing
lasts 24 h; any "completed listings" statistic needs at least 24 h of history,
and preferably much more.

**Scan gaps.** Blizzard publishes new data roughly every 40–80 minutes. The
`auctions` table also references scans that are no longer in `snapshots`
(`last_seen` values such as 13:16:53 with no matching snapshot row; they were
most likely removed by Database Cleanup). Consequence: **compute the gap of a
disappearance as `ended_at − last_seen` from the `auctions` table**, never
from consecutive rows of `snapshots`.

**Outcome mix (all houses, ended auctions).**

| time_left when last seen | outcome | auctions |
| --- | --- | ---: |
| VERY_LONG | sold | 122,705 |
| LONG | sold | 560,820 |
| MEDIUM | sold (gap ≤ 30 min) | 262,091 |
| MEDIUM | unknown | 237,822 |
| SHORT | unknown (gap < 30 min) | 162,132 |
| SHORT | expired | 156,754 |

About 945,000 auctions "sold" in 4.6 hours, roughly a fifth of the listings
per hour. That is much more than real demand: a large part are cancellations
(section 4.2).

---

## 3. Definitions

For one item, one auction house and one time window:

- **Listed units** `L`: units offered (sum of `start_quantity`).
- **Sold units** `S`: units genuinely bought (after cleaning, section 4).
- **Expired units** `X`: units that reached the end of the listing unsold.
- **Unknown units** `U`: disappeared units whose fate cannot be decided.
- **Cancelled units** `C`: units the seller removed (including re-listings).
  They are neither sold nor expired; they are **excluded** from the turnover
  denominator, because the market never had the chance to finish them.
- **Sell-through rate** `STR = S / (S + X)` with `U` allocated (5.1).
- **Velocity** `V`: genuine units sold per hour.
- **Days of supply**: units currently listed / (V × 24). How long the current
  AH stock would last at the current pace.
- **Reference price** `P50`: quantity-weighted median of genuine sale prices
  in the window.
- **Relative price** `r = unit_price / P50`. Working in relative terms lets us
  pool auctions from different days even when the price level drifts.

Always count **units**, not auctions, for money and turnover (one stack of 20
is 20 sales chances), but count **auctions** for confidence intervals: the 20
units of one stack are not 20 independent observations (section 8).

---

## 4. Cleaning the data (bias handling)

Apply the rules in this order. Each one moves units between `S`, `X`, `U`
and `C`; none of them deletes data.

### 4.1 Re-derive the gap; distrust long gaps

`gap_h = (ended_at − last_seen) / 3600`.

- If `gap_h > 2` (the PC was off, or the downloader missed a refresh), the
  outcome is too uncertain: treat the auction as `U` and leave it out of
  both the numerator and the denominator. The downloader already turns most of
  these into `unknown`, but a VERY_LONG auction can still be marked `sold`
  after an 11-hour gap.
- Sales are timestamped at `ended_at`, so they can be off by up to one gap.
  Fine for daily statistics; for hour-of-day statistics spread a sale evenly
  over `(last_seen, ended_at]`.

### 4.2 Cancellations

The API cannot tell a purchase from a cancellation. Two observable patterns
identify most cancellations:

**a) Re-listing (cancel and post again).** The auction disappears as `sold`
and, in the same scan where it disappeared, a new auction of the same item
appears with exactly the remaining quantity at the same or a lower price.
That is the classic undercut-war move (cancel, re-post cheaper) or a bot
refreshing its listing.

```
relist(d) := d.outcome = 'sold'
         AND EXISTS new auction n of the same house and item with
             n.first_seen = d.ended_at
         AND n.start_quantity = d.quantity
         AND n.unit_price <= d.unit_price
```

Same-quantity matches can be coincidental for very liquid items (many stacks
of 20 at the same price). That makes this rule slightly aggressive, which is
the safe direction for a price recommendation.

**b) Vanished while undercut.** A buyer who wants the item buys the cheapest
listing first. If an auction disappears while a listing of the same item at
least 5 % cheaper was present before and is still present after, a purchase is
implausible: it was almost certainly cancelled.

```
undercut_alive(d) := d.outcome = 'sold' AND NOT relist(d)
         AND EXISTS auction b of the same house and item with
             b.first_seen <= d.last_seen
         AND (b.ended_at IS NULL OR b.ended_at > d.ended_at)
         AND b.unit_price <= 0.95 * d.unit_price
```

Limits: some buyers want one specific stack size (in a non-commodity AH you
buy a whole stack), and gear with random suffixes ("of the Bear") shares the
item ID while being different goods. Apply rule (b) only to stackable trade
goods, or key items by item ID **and** suffix (not stored yet, section 10).

For both rules the part that had already been bought before (partial
purchases, `sold_quantity − quantity`) stays sold; the remaining `quantity`
moves to `C`.

**Real effect (house 110):**

| Item | "sold" as stored | re-listed | vanished while undercut | genuine (excluding unknown) |
| --- | ---: | ---: | ---: | ---: |
| Linen Cloth | 30,018 | 6,447 | 4,617 | 19,009 (63 %) |
| Mithril Ore | 8,474 | 1,814 | 1,472 | 5,193 (61 %) |
| Kingsblood | 5,168 | 1,866 | 1,287 | 2,037 (39 %) |
| Medium Hide | 3,025 | 1,505 | 195 | 1,326 (44 %) |
| Elemental Water | 3,485 | 402 | 1,013 | 2,083 (60 %) |
| Purple Lotus | 5,078 | 1,733 | 3,149 | 204 (4 %) |

Purple Lotus shows why this matters: as stored, half of its "sold" units
were priced at 18.5 silver or more, and a quarter at 38.8 silver or more,
while the cheapest listing was 6.45 silver. Nobody pays three to six times the
cheapest price; those were sellers withdrawing overpriced auctions.
Without cleaning, the "recommended price" would have been absurd.

Remaining bias: cancellations that are neither re-posted immediately nor
undercut are still counted as sales, so `S` stays a (smaller) upper estimate.

### 4.3 Unknown outcomes

`U` is mostly MEDIUM or SHORT auctions that vanished near their end. Rather
than dropping them (biases STR upward) or counting them as unsold (biases it
downward), allocate each one with the probability that it could **not** have
expired yet. Assuming the remaining time is uniform inside its bucket
`[lo, hi]`:

```
w = clamp((hi − gap_h) / (hi − lo), 0, 1)   # probability it was still running
sold_part    = w × quantity
expired_part = (1 − w) × quantity
```

Example: MEDIUM (30 min–2 h) vanished after a 1 h gap → `w = (2 − 1) / 1.5 =
0.67`. Also report the bounds `S / (S + X + U)` (all unknown expired) and
`(S + U) / (S + X + U)` (all unknown sold); if they are far apart, the
item's grade drops one level (section 8).

### 4.4 Price outliers

Classic AH price lists contain placeholders (1,000,000 g "do not buy"
listings) and fat-finger listings. In house 110 the Linen Cloth book, whose
normal price is 0.3–0.5 silver, has listings at 102 gold.

- Work with `log(unit_price)`; drop listings outside
  `median ± 4 × MAD` of log price (MAD = median absolute deviation), computed
  per item per window. In ratio terms that is roughly 0.2×–5× the median for
  typical items.
- Use quantity-weighted **percentiles**, never means, for prices.
- In the order book (queue method, 6.3) ignore listings above 3 × P50: they
  never compete with you.

### 4.5 Censoring (auctions that have not ended yet)

Active auctions are **right-censored**: we do not know how they end. Counting
only ended auctions keeps the fast sellers and leaves out the slow ones that
are still listed, so STR is overestimated whenever the window is short
compared with the listing duration. This is the biggest bias in a young
database (section 5.2 fixes it).

Auctions already listed in the very first scan of a house are
**left-censored**: their `start_quantity` and `first_seen` are not the real
ones. Exclude auctions with `first_seen` equal to the house's first scan from
time-to-sell statistics.

### 4.6 Invisible fast sales

An auction posted and bought between two scans (under ~1 hour) is never seen.
Those are typically the cheapest listings of busy items. Effect: velocity and
STR at low relative prices are underestimated. The direction is conservative
(the recommendation leans slightly low), so we accept it and mention it.

### 4.7 Separate markets

Alliance, Horde and Blackwater (neutral) are separate markets. The app
combines all houses of the same faction ("Unify by faction",
`faction_item_hourly`, `latest_item_totals` per faction), so the official KPIs
(section 11) are computed **per `(region, faction, item_id, suffix)`**: all
houses of a faction added up. The cleaning rules of section 4 still run inside
each house, because a re-listing or a cheaper competing listing is always in
the same house. Sections 5 to 9 show the formulas per house; the same queries
work per faction by grouping on `faction` instead of `house_id`. Gear with a
random suffix ("of the Bear") is a different product for each suffix, so the
suffix is part of the key (`''` for items without one).

---

## 5. Turnover (sell-through rate)

### 5.1 Completed-listings STR (needs ≥ 7 days of history)

For auctions that **ended inside the window**, after cleaning:

```
S = Σ genuine sold units + Σ w × unknown units
X = Σ expired units      + Σ (1 − w) × unknown units
STR = S / (S + X)
```

Also report, per item:

- `STR_auctions` = share of ended auctions with any genuine sale (for the
  confidence interval),
- `V = S / window_hours`, `days_of_supply = listed_now / (V × 24)`,
- median time to sell, `ended_at − first_seen` of genuinely sold auctions not
  left-censored (an upper bound, ±1 scan).

With 7+ days of history, an auction listed in the window has had time to end,
so censoring is small. Restrict to auctions with
`first_seen <= window_end − 24 h` to remove it completely.

### 5.2 Hazard STR (works from the first day)

Measure the **rate** at which listed units sell, per hour of exposure, then
convert to a probability over a listing duration:

```
exposure = Σ over auctions (both ended and still listed):
           units on sale × hours listed inside the window
h = S / exposure                 # genuine sales per unit-hour
P(sold within D hours) = 1 − exp(−h × D)
```

This uses still-listed auctions too, so it is not biased toward fast
sellers. It assumes a constant rate over the listing life; good enough for a
first estimate. Compute it per relative-price bucket (6.2) to get the
price-response curve early.

**Real data, house 110, 4.6 hours:**

| Item | naive STR (ended only, 9.2) | hazard per unit-hour (9.3) | P(sold within 8 h) | P(sold within 24 h) |
| --- | ---: | ---: | ---: | ---: |
| Elemental Water | 86 % | 0.256 | 87 % | > 99 % |
| Mithril Ore | 92 % | 0.221 | 83 % | > 99 % |
| Linen Cloth | 90 % | 0.178 | 76 % | 99 % |
| Medium Hide | 72 % | 0.103 | 56 % | 92 % |
| Kingsblood | 81 % | 0.087 | 50 % | 88 % |
| Purple Lotus | 53 % | 0.028 | 20 % | 48 % |

Compared with an 8-hour listing (the most common duration), the naive STR is
optimistic for every item, most for slow ones (Kingsblood 81 % vs 50 %,
Purple Lotus 53 % vs 20 %). The 24-hour column is optimistic in a different
way: a constant rate measured on one busy afternoon does not hold through the
night. These are market-wide averages over all price levels; a listing at the
bottom of the book sells much faster than the average, an overpriced one
almost never.

### 5.3 Long-term turnover from `sales_hourly`

`sales_hourly` survives the 30-day pruning, so it is the only source for
monthly trends. It is not cleaned for cancellations; apply the item's recent
genuine share (`genuine / stored sold` from section 4.2, e.g. 0.61 for Mithril
Ore) as a correction factor, and label the result "estimated".

---

## 6. Recommended maximum sell price

A good sell price balances two risks: priced too high, the auction expires (you
lose the deposit and the time); priced too low, you leave money on the table.
We compute three independent ceilings and take the **lowest**, because each one
captures a different way of failing to sell.

### 6.1 Ceiling 1: distribution of genuine sale prices

Quantity-weighted percentiles of `unit_price` over genuinely sold units in the
window (unknown units weighted by `w`):

- `P25`: **floor**. Below it you are selling cheaper than three quarters of
  recent buyers paid. Never recommend below `max(P25, vendor price)`.
- `P50`: reference price, used for relative prices.
- `P75`: a reasonable "patient" price.
- `P90`: **cap**. Above it buyers rarely went, even in the cleaned data.

### 6.2 Ceiling 2: price-response curve (target sell-through)

How likely a unit sells depends on how its price compares with the market.

1. For every auction in the window compute `r = unit_price / P50`.
2. Group into buckets: `<0.85, 0.85–0.90, 0.90–0.95, 0.95–1.00, 1.00–1.05,
   1.05–1.10, 1.10–1.20, 1.20–1.35, 1.35–1.50, 1.50–2.00`. Ignore `r ≥ 2`.
3. Per bucket, STR (completed method) or `1 − exp(−h × D)` (hazard method,
   with `D` = your listing duration).
4. **Shrink** each bucket toward the item's overall STR with a Beta prior of
   `k = 5` pseudo-units: `STR_b = (S_b + k × STR) / (S_b + X_b + k)`. Buckets
   with few units then cannot produce wild values.
5. **Force the curve to be non-increasing** in price (isotonic regression,
   "pool adjacent violators"). A higher price can never sell better; bumps in
   the raw data are noise.
6. `curve_max = P50 × upper edge of the highest bucket whose STR ≥ target`,
   but only buckets that contain at least one genuine sale count, and never
   beyond 2 × P50 (no extrapolation).

The **target** is a business choice: 50 % for normal selling, 70 % if you
need the gold now, 30 % if the deposit is cheap and you can re-list.

**Expected-profit variant.** If the deposit is known, choose the price that
maximises

```
E(p) = STR(p) × p × (1 − ah_cut) − deposit
```

with `ah_cut` = 5 % at the faction houses and 15 % at Blackwater (neutral),
as in classic WoW, and the deposit taken from the item's vendor price and the
listing duration (Auctionator has vendor prices). The max recommended price is
then the highest `p` with `STR(p) ≥ target`, and the optimal price is the
`argmax E(p)`; show both.

### 6.3 Ceiling 3: the queue (order book)

Buyers sort by unit price. Your units sell only after the units listed below
you are gone. So:

```
demand(D) = V × D × k          # expected genuine units bought during your listing
                               # k = 0.6: buyers are spread over houses and some new
                               # sellers will undercut you during that time
queue_max(D) = highest listed price p (minus 1 copper) such that
               units currently listed cheaper than p ≤ demand(D)
```

Use the latest scan (`auctions` with `ended_at IS NULL`, outliers above
3 × P50 removed). If the whole book is smaller than the demand, the queue gives
no limit; fall back to `P90`.

### 6.4 Combining

```
max_price = min(curve_max, queue_max(D), P90)
floor     = max(P25, vendor_price)
if max_price < floor:   "Market below its usual level: wait or accept a lower price"
listing price = max(floor, min(max_price, current_min − 1 copper))   # optional undercut
```

`current_min − 1` is only a suggestion for when you want to be first in the
queue; `max_price` is the answer to "what is the most I should ask".

### 6.5 Real example (house 110, 4.6 h, 8 h listing)

| Item | genuine P25 / P50 / P75 / P90 | V (units/h) | listed now (cheapest) | queue_max(8 h) | max price | grade |
| --- | --- | ---: | --- | ---: | ---: | :---: |
| Linen Cloth | 32 / 37 / 47 / 49 c | ~7,200 | 39,476 (27 c) | 49 c | **49 c** | C |
| Mithril Ore | 10s 89 / 11s 34 / 12s 56 / 15s 00 | ~1,600 | 12,122 (10s 00) | 12s 55 | **12s 55** | C |
| Kingsblood | 3s 09 / 3s 18 / 3s 34 / 3s 83 | ~680 | 8,158 (3s 27) | 4s 75 | **3s 83** | C |
| Medium Hide | 6s 21 / 6s 40 / 8s 16 / 22s 67 | ~430 | 3,646 (5s 00) | 7s 97 | **7s 97** | C |
| Purple Lotus | 8s 44 / 10s 10 / 16s 45 / 37s 80 | ~150 | 6,102 (6s 45) | 6s 78 | below floor | C |

(The curve ceiling is left out: 4.6 hours do not fill the buckets, which is
exactly what the grade C says.) Reading the table: Mithril Ore sells fast and
the queue is short, so up to about 12.5 silver should sell within 8 hours.
Purple Lotus sells slowly and the book is deep and cheap: whatever you list
above 6.8 silver waits behind 6,000 units, and that is already below the
recent genuine sale prices, so the advice is to wait or accept a lower price.
Note also the Medium Hide P90 of 22.67 silver: a handful of cancellations not
caught by the rules. The `min()` of the three ceilings protects against it.

---

## 7. Time windows and weighting

- **Default window: last 14 days**, with exponential weights of half-life
  7 days (`weight = 0.5 ^ (age_days / 7)`), so the latest week counts about
  twice as much as the week before. Apply the weight to units in every sum.
- **Short window (24–72 h)** for fast items (V > 100 units/h) or when the
  market moved: if the 3-day P50 differs from the 14-day P50 by more than
  15 %, use the 3-day window (trend change: new content phase, a big seller
  appeared or left).
- **Long window (30 days)** for thin items that do not reach the minimum
  sample in 14 days. The `auctions` table only keeps 30 days of ended
  auctions by default (`keep_auction_days`), which is the hard limit for this
  analysis.
- **Time of day and weekday.** `v_sales_by_hour_of_day` shows when items sell.
  Velocity at 20:00 is not velocity at 05:00; for the queue method use the
  average velocity over the hours your listing will be up, not the overall
  average. Weekly resets and weekends change demand too; with enough history
  compute V per weekday.
- **Never extrapolate a short window to a day**, as the 4.6-hour example
  above does: it captures one afternoon only.

---

## 8. Confidence and minimum sample size

Units inside one auction are correlated (the seller chose one price for all
of them), so confidence is measured on **auctions**.

- **Wilson 95 % interval** on `STR_auctions = auctions with a genuine sale /
  ended auctions`:

  ```
  p = k / n;  z = 1.96
  centre = (p + z²/2n) / (1 + z²/n)
  half   = z × sqrt(p(1−p)/n + z²/4n²) / (1 + z²/n)
  ```
- **Bootstrap** for prices: resample ended auctions with replacement 500
  times, recompute `max_price`, report the 10th–90th percentile range.

| Grade | Rule (within the window used) | How to show it |
| :---: | --- | --- |
| A | ≥ 100 ended auctions, ≥ 30 genuine sales, Wilson width ≤ 15 points, history ≥ 7 days | number |
| B | ≥ 30 ended auctions, ≥ 10 genuine sales, history ≥ 24 h | number, marked "approx." |
| C | anything less, or unknown bounds more than 20 points apart | range only, or "not enough data" |

Fallback ladder for thin items: 14-day window → 30-day window → pool the
houses of the same faction (weighting each house equally) → whole region →
"not enough data". Report which level was used.

In the real data, house 110 has 7,361 distinct items listed, but only 2,989
have at least 20 ended auctions. After weeks of history, expect most trade
goods to reach A and most gear to stay at C (it is unique and suffix-dependent).

---

## 9. SQL and pseudocode

Run the analysis on a **copy** of `history.db` (the app keeps the live file
open). SQLite 3.25 or newer is needed for window functions (DB Browser for
SQLite and Python's built-in `sqlite3` are fine). The indexes below speed up
the cleaning queries by orders of magnitude; create them on the copy.

```sql
CREATE INDEX IF NOT EXISTS ix_pa_first ON auctions (region, house_id, item_id, first_seen);
CREATE INDEX IF NOT EXISTS ix_pa_ended ON auctions (region, house_id, item_id, ended_at);
```

### 9.1 Cleaned ended auctions

```sql
-- Window: last 14 days of data. Add e.g. "AND a.house_id = 110" to test on one house.
-- The cleaning rules compare auctions inside the same house (a re-listing or a
-- cheaper listing is in the same house), and results can be grouped per house
-- or per faction.
DROP TABLE IF EXISTS pa_ended;
CREATE TEMP TABLE pa_ended AS
SELECT a.region, a.house_id, h.faction, a.auction_id, a.item_id,
       COALESCE(a.suffix, '') AS suffix, a.unit_price,
       a.start_quantity, a.quantity AS left_qty, a.sold_quantity,
       a.time_left, a.first_seen, a.last_seen, a.ended_at, a.outcome,
       (a.ended_at - a.last_seen) / 3600.0 AS gap_h,
       0 AS relist, 0 AS undercut_alive
FROM auctions a
JOIN houses h ON h.region = a.region AND h.house_id = a.house_id
WHERE a.ended_at IS NOT NULL
  AND a.unit_price IS NOT NULL
  AND a.ended_at >= (SELECT MAX(taken_at) FROM snapshots) - 14 * 86400;

-- 4.2 a) cancelled and posted again (same quantity, same or lower price)
UPDATE pa_ended SET relist = 1
WHERE outcome = 'sold' AND EXISTS (
  SELECT 1 FROM auctions n
  WHERE n.region = pa_ended.region AND n.house_id = pa_ended.house_id
    AND n.item_id = pa_ended.item_id AND COALESCE(n.suffix, '') = pa_ended.suffix
    AND n.first_seen = pa_ended.ended_at
    AND n.start_quantity = pa_ended.left_qty
    AND n.unit_price <= pa_ended.unit_price);

-- 4.2 b) vanished while a listing at least 5 % cheaper stayed on the AH
UPDATE pa_ended SET undercut_alive = 1
WHERE outcome = 'sold' AND relist = 0 AND EXISTS (
  SELECT 1 FROM auctions b
  WHERE b.region = pa_ended.region AND b.house_id = pa_ended.house_id
    AND b.item_id = pa_ended.item_id AND COALESCE(b.suffix, '') = pa_ended.suffix
    AND b.first_seen <= pa_ended.last_seen
    AND (b.ended_at IS NULL OR b.ended_at > pa_ended.ended_at)
    AND b.unit_price <= pa_ended.unit_price * 0.95);

-- Units per class, with 4.1 (long gaps) and 4.3 (unknown weights).
DROP TABLE IF EXISTS pa_units;
CREATE TEMP TABLE pa_units AS
SELECT e.*,
  CASE
    WHEN gap_h > 2 THEN 0
    WHEN outcome = 'sold' AND (relist = 1 OR undercut_alive = 1)
         THEN sold_quantity - left_qty            -- earlier partial purchases only
    ELSE sold_quantity                            -- sold, or partial sales of others
  END AS genuine,
  CASE WHEN gap_h <= 2 AND outcome = 'sold' AND (relist = 1 OR undercut_alive = 1)
       THEN left_qty ELSE 0 END AS cancelled,
  CASE WHEN gap_h <= 2 AND outcome = 'expired' THEN left_qty ELSE 0 END AS expired,
  CASE WHEN gap_h <= 2 AND outcome = 'unknown' THEN left_qty * w ELSE 0 END AS unk_sold,
  CASE WHEN gap_h <= 2 AND outcome = 'unknown' THEN left_qty * (1 - w) ELSE 0 END AS unk_expired,
  CASE WHEN gap_h > 2 THEN left_qty ELSE 0 END AS excluded
FROM (
  SELECT p.*,
    MAX(0.0, MIN(1.0, (hi - gap_h) / (hi - lo))) AS w
  FROM (
    SELECT pa_ended.*,
      CASE time_left WHEN 'SHORT' THEN 0 WHEN 'MEDIUM' THEN 0.5
                     WHEN 'LONG' THEN 2 ELSE 12 END AS lo,
      CASE time_left WHEN 'SHORT' THEN 0.5 WHEN 'MEDIUM' THEN 2
                     WHEN 'LONG' THEN 12 ELSE 48 END AS hi
    FROM pa_ended) p
) e;
```

### 9.2 Turnover per item (completed-listings method)

```sql
SELECT u.region, u.house_id, u.item_id, i.name,
       COUNT(*)                                        AS ended_auctions,
       SUM(genuine + unk_sold > 0)                     AS auctions_with_sale,
       ROUND(SUM(genuine + unk_sold))                  AS sold_units,
       ROUND(SUM(expired + unk_expired))               AS expired_units,
       SUM(cancelled)                                  AS cancelled_units,
       ROUND(SUM(genuine + unk_sold) * 1.0
             / NULLIF(SUM(genuine + unk_sold + expired + unk_expired), 0), 3) AS str,
       ROUND(SUM(genuine) * 1.0
             / NULLIF(SUM(genuine + expired + unk_sold + unk_expired), 0), 3) AS str_low,
       ROUND(SUM(genuine + unk_sold + unk_expired) * 1.0
             / NULLIF(SUM(genuine + expired + unk_sold + unk_expired), 0), 3) AS str_high
FROM pa_units u LEFT JOIN items i USING (item_id)
GROUP BY u.region, u.house_id, u.item_id
HAVING ended_auctions >= 30
ORDER BY sold_units DESC;
```

### 9.3 Hazard turnover per item

```sql
-- Unit-hours on sale inside the window, ended and still-listed auctions alike.
WITH w AS (SELECT MAX(taken_at) AS t_end, MAX(taken_at) - 14 * 86400 AS t_start
           FROM snapshots),
exposure AS (
  SELECT a.region, a.house_id, a.item_id,
         SUM(a.quantity * (MIN(COALESCE(a.ended_at, a.last_seen), w.t_end)
                           - MAX(a.first_seen, w.t_start)) / 3600.0) AS unit_hours
  FROM auctions a, w
  WHERE COALESCE(a.ended_at, a.last_seen) > w.t_start
  GROUP BY a.region, a.house_id, a.item_id),
sold AS (
  SELECT region, house_id, item_id, SUM(genuine + unk_sold) AS units
  FROM pa_units GROUP BY region, house_id, item_id)
SELECT e.region, e.house_id, e.item_id, i.name,
       ROUND(s.units / e.unit_hours, 4)                     AS hazard_per_unit_hour,
       ROUND(1 - exp(-(s.units / e.unit_hours) * 8), 3)     AS p_sold_8h,
       ROUND(1 - exp(-(s.units / e.unit_hours) * 24), 3)    AS p_sold_24h
FROM exposure e JOIN sold s USING (region, house_id, item_id)
LEFT JOIN items i USING (item_id)
WHERE e.unit_hours > 0
ORDER BY s.units DESC;
```

`exp()` needs SQLite 3.35+ built with math functions (DB Browser for SQLite
has it). Otherwise compute the last two columns in Python or a spreadsheet.
`a.quantity` (left when last seen) slightly underestimates exposure for
auctions with partial sales; that is negligible.

### 9.4 Genuine sale price percentiles

```sql
WITH s AS (
  SELECT region, house_id, item_id, unit_price, SUM(genuine + unk_sold) AS units
  FROM pa_units WHERE genuine + unk_sold > 0
  GROUP BY region, house_id, item_id, unit_price),
c AS (
  SELECT s.*,
         SUM(units) OVER (PARTITION BY region, house_id, item_id ORDER BY unit_price
                          ROWS UNBOUNDED PRECEDING)
         / SUM(units) OVER (PARTITION BY region, house_id, item_id) AS cum
  FROM s)
SELECT region, house_id, item_id,
       MIN(CASE WHEN cum >= 0.25 THEN unit_price END) AS p25,
       MIN(CASE WHEN cum >= 0.50 THEN unit_price END) AS p50,
       MIN(CASE WHEN cum >= 0.75 THEN unit_price END) AS p75,
       MIN(CASE WHEN cum >= 0.90 THEN unit_price END) AS p90,
       ROUND(SUM(units))                              AS sold_units
FROM c GROUP BY region, house_id, item_id;
```

### 9.5 Current order book (for the queue)

```sql
-- Units listed now, cumulative by price, for one house and item.
SELECT unit_price, SUM(quantity) AS units,
       SUM(SUM(quantity)) OVER (ORDER BY unit_price) AS units_up_to_this_price
FROM auctions
WHERE region = 'eu' AND house_id = 110 AND item_id = 3858   -- Mithril Ore
  AND ended_at IS NULL AND unit_price IS NOT NULL
GROUP BY unit_price ORDER BY unit_price;
```

### 9.6 Full pipeline (pseudocode)

```python
TARGET = 0.50          # wanted chance of selling
D = 8                  # listing duration in hours (2, 8 or 24)
K_QUEUE = 0.6          # share of demand that reaches your listing
PRIOR_K = 5            # Beta prior strength (units)
BUCKETS = [0, .85, .90, .95, 1.00, 1.05, 1.10, 1.20, 1.35, 1.50, 2.00]

for (region, house, item) in markets:
    rows = pa_units(region, house, item, window=choose_window(item))  # 7, 9.1
    if too_few(rows):                       # section 8
        rows = fallback(region, house, item)  # 30 days, faction, region
    S = sum(r.genuine + r.unk_sold for r in rows)
    X = sum(r.expired + r.unk_expired for r in rows)
    str_all = S / (S + X)                   # or the hazard version
    p25, p50, p75, p90 = weighted_percentiles(
        [(r.unit_price, r.genuine + r.unk_sold) for r in rows], [.25, .5, .75, .9])
    hours = window_hours(rows)
    V = S / hours                           # better: V for the hours you will list

    # Ceiling 2: price-response curve
    curve = []
    for lo, hi in pairs(BUCKETS):
        b = [r for r in rows if lo <= r.unit_price / p50 < hi]
        s_b = sum(r.genuine + r.unk_sold for r in b)
        x_b = sum(r.expired + r.unk_expired for r in b)
        curve.append(((s_b + PRIOR_K * str_all) / (s_b + x_b + PRIOR_K), hi, s_b))
    curve = isotonic_non_increasing(curve)
    ok = [hi for (str_b, hi, s_b) in curve if str_b >= TARGET and s_b > 0]
    curve_max = p50 * max(ok) if ok else None

    # Ceiling 3: queue
    book = current_listings(region, house, item, max_price=3 * p50)  # 9.5
    demand = V * D * K_QUEUE
    queue_max, cum = None, 0
    for price, units in sorted(book):
        if cum <= demand:
            queue_max = price - 1
        cum += units
    if cum <= demand:
        queue_max = None                    # the whole book sells: no limit

    max_price = min(x for x in (curve_max, queue_max, p90) if x is not None)
    floor = max(p25, vendor_price(item))
    grade = grade_of(rows)                  # section 8
    save(region, house, item, max_price, floor, str_all, V, grade)
```

The output per item is: `max_price`, `floor`, `str` (with its bounds),
`velocity`, `days_of_supply`, `grade`, and the window used. That is also
what the in-game addon will need in its Lua data file later.

---

## 10. Suggested improvements to data collection

These would make the analysis more accurate; they are suggestions for the
downloader, not part of this document's scope.

1. **Store `time_left` when first seen** (`first_time_left`). It reveals the
   listing duration (2 / 8 / 24 h), so expiry times become known instead of
   guessed, most `unknown` outcomes disappear, and STR can be measured per
   duration.
2. **Keep an aggregate of ended auctions** (per item, house, day and
   relative-price bucket: units sold, expired, unknown, cancelled) before
   pruning, so the price-response curve survives beyond 30 days.
3. ~~Store the random suffix of gear~~: done in PR #1 (`auctions.suffix`,
   `variant_snapshots`); the KPIs use it.
4. **Record the gap used for each outcome**, so outcomes can always be
   re-checked. (Auctions pointing at scans deleted by the old Database Cleanup
   are repaired by PR #1.)
5. **Flag re-listings at download time** using rule 4.2 a), so
   `sales_hourly` can be stored already cleaned.

---

## 11. Official per-item KPI list

Agreed with the user on 2026-11-29. These are the values the app computes
for every **market** = `(region, faction, item_id, suffix)`, where `faction`
is `alliance`, `horde` or `neutral` (all houses of the faction together, as
in "Unify by faction") and `suffix` is `''` for items without a random
suffix.

### 11.1 Parameters

| Name | Default | Meaning |
| --- | --- | --- |
| `WINDOW_DAYS` | 14 | analysis window (section 7) |
| `SHORT_DAYS` | 3 | short window for the trend |
| `LISTING_HOURS` | 8 | listing duration the price is computed for (2, 8 or 24) |
| `TARGET_STR` | 0.50 | wanted chance of selling (curve ceiling) |
| `K_QUEUE` | 0.6 | share of demand that reaches a new listing (queue ceiling) |
| `MAX_GAP_H` | 2 | disappearances after a longer gap are excluded (4.1) |

`window_hours` = hours of data inside the window: `(t_end − max(t_first,
t_end − WINDOW_DAYS × 86400)) / 3600`, with `t_end` the newest and `t_first`
the oldest scan. With less history than the window, rates are divided by the
real hours, not by 14 days.

### 11.2 Core KPIs (stored per market, exported to the addon)

| # | Field | Unit | Definition | Why it helps selling |
| --- | --- | --- | --- | --- |
| 1 | `max_price` | copper | `min(curve_max, queue_max, p90)`, the ceilings of section 6.2 to 6.4 (`curve_max` and `queue_max` may be NULL: then they are left out of the `min`) | The price to type in: the most you can ask and still sell |
| 2 | `floor_price` | copper | `max(p25, vendor_price)`; `vendor_price` is NULL until a source exists, then `floor_price = p25` | Below it, better wait than sell cheap; if `max_price < floor_price` the advice is "wait" |
| 3 | `sell_prob_8h`, `sell_prob_24h` | 0–1 | Hazard method (5.2): `1 − exp(−h × D)` with `h = sold_units / unit_hours_listed`, D = 8 and 24 | Turnover: will it sell during one listing |
| 4 | `grade` | A/B/C | Section 8 rules (table in 11.5) | How much to trust 1–3 |
| 5 | `velocity_per_hour` | units/h | `sold_units / window_hours`, genuine sales only (cancellations removed, unknown weighted) | How much the item really sells |
| 6 | `days_of_supply` | days | `listed_units / (velocity_per_hour × 24)`; NULL when velocity is 0 | High = saturated market, sell few or wait |
| 7 | `units_below_max` | units | units listed now with `unit_price < max_price` | How many units must sell before yours at the recommended price |
| 8 | `min_price_now`, `price_vs_normal` | copper, ratio | lowest unit price listed now (all houses of the faction); `min_price_now / normal_min_price − 1`, where `normal_min_price` is the average hourly lowest price in the window (`faction_item_hourly.min_price`). −0.20 = "the cheapest listing is 20 % below its usual level". `faction_item_hourly` has no suffix split, so it is NULL for gear variants | Is now a good moment to sell |

### 11.3 Analysis KPIs (stored per market, shown in the app window)

| # | Field | Unit | Definition | Why it helps |
| --- | --- | --- | --- | --- |
| 9 | `p25`, `p50`, `p75`, `p90` | copper | quantity-weighted percentiles of genuine sale prices in the window (6.1) | What buyers really pay |
| 10 | `cancel_share` | 0–1 | `cancelled_units / stored_sold_units`: share of the units stored as `sold` that rules 4.2 a/b reclassified as cancelled | High = price war, other sellers or bots undercutting |
| 11 | `trend_3d_vs_14d` | ratio | `p50_3d / p50 − 1`, genuine sales; flag `trend_alert` when `abs() > 0.15` | Market moving up or down |
| 12 | `best_hours_utc` | text | the 3 hours of the day (0–23, UTC) with most genuine units sold, e.g. `"18,19,20"`; the app shows them in local time; empty with less than 7 days of history | When to post |
| 13 | `median_hours_to_sell` | hours | median of `ended_at − first_seen` over genuinely sold auctions, excluding auctions already listed in the first scan of their house (left-censored, 4.5); ±1 scan | How long a sale takes |

Supporting fields, stored with the KPIs because the grade and the app need
them: `computed_at`, `window_hours`, `ended_auctions`, `auctions_with_sale`,
`sold_units`, `expired_units`, `cancelled_units`, `str_low`, `str_high`,
`listed_units`, `normal_min_price`, `curve_max`, `queue_max`.

### 11.4 Suggested storage

One table, rebuilt after every download (it is small: one row per market):

```sql
CREATE TABLE IF NOT EXISTS item_kpis (
    region TEXT NOT NULL, faction TEXT NOT NULL,
    item_id INTEGER NOT NULL, suffix TEXT NOT NULL DEFAULT '',
    computed_at INTEGER NOT NULL, window_hours REAL NOT NULL,
    -- core
    max_price INTEGER, floor_price INTEGER,
    sell_prob_8h REAL, sell_prob_24h REAL, grade TEXT NOT NULL,
    velocity_per_hour REAL, days_of_supply REAL, units_below_max INTEGER,
    min_price_now INTEGER, price_vs_normal REAL,
    -- analysis
    p25 INTEGER, p50 INTEGER, p75 INTEGER, p90 INTEGER,
    cancel_share REAL, trend_3d_vs_14d REAL, trend_alert INTEGER,
    best_hours_utc TEXT, median_hours_to_sell REAL,
    -- supporting
    ended_auctions INTEGER, auctions_with_sale INTEGER,
    sold_units REAL, expired_units REAL, cancelled_units INTEGER,
    str_low REAL, str_high REAL, listed_units INTEGER, normal_min_price INTEGER,
    curve_max INTEGER, queue_max INTEGER,
    PRIMARY KEY (region, faction, item_id, suffix)
) WITHOUT ROWID;
```

The addon's Lua file gets the 8 core values per faction and item, for
example `[3858] = {max = 1363, floor = 1170, p8 = 0.79, p24 = 0.99, grade =
"C", vel = 3393, dos = 0.30, below = 16186, min = 1000, vsn = -0.07}`
(Mithril Ore, Alliance, real values from 11.6).

### 11.5 SQL for all KPIs except the curve

Run 9.1 first (it fills `pa_units` with `faction` and `suffix`). `exp()` and
`sqrt()` need SQLite math functions; from Python register them with
`conn.create_function("exp", 1, math.exp)` and
`conn.create_function("sqrt", 1, math.sqrt)`. `curve_max` (6.2) needs
isotonic regression and is computed in Python from `pa_units`; this SQL
leaves it NULL, and the final `max_price` is then
`min(curve_max, queue_max, p90)` in Python.

```sql
-- Parameters (11.1).
DROP TABLE IF EXISTS kpi_params;
CREATE TEMP TABLE kpi_params AS
SELECT t_end, t_end - 14 * 86400 AS t_start, t_end - 3 * 86400 AS t_start_short,
       (t_end - MAX(t_first, t_end - 14 * 86400)) / 3600.0 AS window_hours,
       8 AS listing_hours, 0.6 AS k_queue
FROM (SELECT MAX(taken_at) AS t_end, MIN(taken_at) AS t_first FROM snapshots);

-- Sales, expiries, cancellations (KPIs 5, 10 and the grade inputs).
DROP TABLE IF EXISTS kpi_sales;
CREATE TEMP TABLE kpi_sales AS
SELECT region, faction, item_id, suffix,
       COUNT(*)                                          AS ended_auctions,
       SUM(genuine + unk_sold > 0)                       AS auctions_with_sale,
       SUM(genuine + unk_sold)                           AS sold_units,
       SUM(expired + unk_expired)                        AS expired_units,
       SUM(cancelled)                                    AS cancelled_units,
       SUM(CASE WHEN outcome = 'sold' THEN sold_quantity ELSE 0 END) AS stored_sold_units,
       SUM(genuine) * 1.0
         / NULLIF(SUM(genuine + expired + unk_sold + unk_expired), 0) AS str_low,
       SUM(genuine + unk_sold + unk_expired) * 1.0
         / NULLIF(SUM(genuine + expired + unk_sold + unk_expired), 0) AS str_high
FROM pa_units
GROUP BY region, faction, item_id, suffix;

-- Unit-hours on sale inside the window, ended and listed auctions (KPI 3).
DROP TABLE IF EXISTS kpi_exposure;
CREATE TEMP TABLE kpi_exposure AS
SELECT a.region, h.faction, a.item_id, COALESCE(a.suffix, '') AS suffix,
       SUM(a.quantity * (MIN(COALESCE(a.ended_at, a.last_seen), p.t_end)
                         - MAX(a.first_seen, p.t_start)) / 3600.0) AS unit_hours
FROM auctions a
JOIN houses h ON h.region = a.region AND h.house_id = a.house_id
CROSS JOIN kpi_params p
WHERE COALESCE(a.ended_at, a.last_seen) > p.t_start
GROUP BY a.region, h.faction, a.item_id, COALESCE(a.suffix, '');

-- Genuine sale price percentiles, long and short window (KPIs 9, 11).
DROP TABLE IF EXISTS kpi_prices;
CREATE TEMP TABLE kpi_prices AS
WITH s AS (
  SELECT region, faction, item_id, suffix, 'long' AS win, unit_price,
         SUM(genuine + unk_sold) AS units
  FROM pa_units WHERE genuine + unk_sold > 0
  GROUP BY region, faction, item_id, suffix, unit_price
  UNION ALL
  SELECT region, faction, item_id, suffix, 'short', unit_price,
         SUM(genuine + unk_sold)
  FROM pa_units
  WHERE genuine + unk_sold > 0
    AND ended_at >= (SELECT t_start_short FROM kpi_params)
  GROUP BY region, faction, item_id, suffix, unit_price),
c AS (
  SELECT s.*,
         SUM(units) OVER (PARTITION BY region, faction, item_id, suffix, win
                          ORDER BY unit_price ROWS UNBOUNDED PRECEDING)
         / SUM(units) OVER (PARTITION BY region, faction, item_id, suffix, win) AS cum
  FROM s)
SELECT region, faction, item_id, suffix,
       MIN(CASE WHEN win = 'long'  AND cum >= 0.25 THEN unit_price END) AS p25,
       MIN(CASE WHEN win = 'long'  AND cum >= 0.50 THEN unit_price END) AS p50,
       MIN(CASE WHEN win = 'long'  AND cum >= 0.75 THEN unit_price END) AS p75,
       MIN(CASE WHEN win = 'long'  AND cum >= 0.90 THEN unit_price END) AS p90,
       MIN(CASE WHEN win = 'short' AND cum >= 0.50 THEN unit_price END) AS p50_short
FROM c GROUP BY region, faction, item_id, suffix;

-- Order book now: auctions in the latest scan of each house (KPIs 6, 7, 8).
DROP TABLE IF EXISTS kpi_book;
CREATE TEMP TABLE kpi_book AS
SELECT a.region, h.faction, a.item_id, COALESCE(a.suffix, '') AS suffix,
       a.unit_price, SUM(a.quantity) AS units
FROM auctions a
JOIN houses h ON h.region = a.region AND h.house_id = a.house_id
JOIN (SELECT region, house_id, MAX(taken_at) AS t FROM snapshots
      GROUP BY region, house_id) l
  ON l.region = a.region AND l.house_id = a.house_id AND a.last_seen = l.t
WHERE a.ended_at IS NULL AND a.unit_price IS NOT NULL
GROUP BY a.region, h.faction, a.item_id, COALESCE(a.suffix, ''), a.unit_price;

-- Usual lowest price: average hourly lowest price of the faction (KPI 8).
DROP TABLE IF EXISTS kpi_normal;
CREATE TEMP TABLE kpi_normal AS
SELECT f.region, f.faction, f.item_id, '' AS suffix,
       CAST(AVG(f.min_price) AS INTEGER) AS normal_min_price
FROM faction_item_hourly f CROSS JOIN kpi_params p
WHERE f.hour >= p.t_start AND f.min_price IS NOT NULL
GROUP BY f.region, f.faction, f.item_id;

-- Queue ceiling (6.3): highest price whose cheaper units fit in the demand.
DROP TABLE IF EXISTS kpi_queue;
CREATE TEMP TABLE kpi_queue AS
WITH b AS (
  SELECT k.*, s.sold_units / p.window_hours * p.listing_hours * p.k_queue AS demand,
         SUM(k.units) OVER (PARTITION BY k.region, k.faction, k.item_id, k.suffix
                            ORDER BY k.unit_price) - k.units AS units_cheaper
  FROM kpi_book k
  JOIN kpi_prices r USING (region, faction, item_id, suffix)
  JOIN kpi_sales s USING (region, faction, item_id, suffix)
  CROSS JOIN kpi_params p
  WHERE k.unit_price <= 3 * r.p50)            -- 4.4: far-off listings never compete
SELECT region, faction, item_id, suffix,
       CASE WHEN MAX(units_cheaper + units) <= MAX(demand) THEN NULL  -- whole book sells
            ELSE MAX(CASE WHEN units_cheaper <= demand THEN unit_price END) - 1
       END AS queue_max
FROM b GROUP BY region, faction, item_id, suffix;

-- Median time to sell (KPI 13), not left-censored.
DROP TABLE IF EXISTS kpi_tts;
CREATE TEMP TABLE kpi_tts AS
WITH f AS (SELECT region, house_id, MIN(taken_at) AS first_scan
           FROM snapshots GROUP BY region, house_id),
t AS (
  SELECT u.region, u.faction, u.item_id, u.suffix,
         (u.ended_at - u.first_seen) / 3600.0 AS hours,
         ROW_NUMBER() OVER (PARTITION BY u.region, u.faction, u.item_id, u.suffix
                            ORDER BY u.ended_at - u.first_seen) AS rn,
         COUNT(*) OVER (PARTITION BY u.region, u.faction, u.item_id, u.suffix) AS n
  FROM pa_units u JOIN f ON f.region = u.region AND f.house_id = u.house_id
  WHERE u.outcome = 'sold' AND u.relist = 0 AND u.undercut_alive = 0
    AND u.gap_h <= 2 AND u.first_seen > f.first_scan)
SELECT region, faction, item_id, suffix,
       ROUND(MIN(CASE WHEN rn >= n / 2.0 THEN hours END), 1) AS median_hours_to_sell
FROM t GROUP BY region, faction, item_id, suffix;

-- Best hours of the day (KPI 12). Only meaningful with 7+ days of history.
DROP TABLE IF EXISTS kpi_hours;
CREATE TEMP TABLE kpi_hours AS
WITH h AS (
  SELECT region, faction, item_id, suffix,
         CAST(strftime('%H', ended_at, 'unixepoch') AS INTEGER) AS hour_utc,
         SUM(genuine + unk_sold) AS units
  FROM pa_units GROUP BY region, faction, item_id, suffix, hour_utc),
r AS (
  SELECT h.*, ROW_NUMBER() OVER (PARTITION BY region, faction, item_id, suffix
                                 ORDER BY units DESC) AS rk
  FROM h WHERE units > 0)
SELECT region, faction, item_id, suffix, group_concat(hour_utc, ',') AS best_hours_utc
FROM (SELECT * FROM r WHERE rk <= 3 ORDER BY hour_utc)
GROUP BY region, faction, item_id, suffix;

-- All KPIs together (curve_max is added in Python).
WITH m AS (
  SELECT s.region, s.faction, s.item_id, s.suffix,
         MIN(COALESCE(q.queue_max, r.p90), r.p90) AS max_price
  FROM kpi_sales s
  JOIN kpi_prices r USING (region, faction, item_id, suffix)
  LEFT JOIN kpi_queue q USING (region, faction, item_id, suffix)),
below AS (
  SELECT m.region, m.faction, m.item_id, m.suffix, m.max_price,
         COALESCE(SUM(k.units), 0) AS units_below_max
  FROM m LEFT JOIN kpi_book k
    ON k.region = m.region AND k.faction = m.faction AND k.item_id = m.item_id
   AND k.suffix = m.suffix AND k.unit_price < m.max_price
  GROUP BY m.region, m.faction, m.item_id, m.suffix)
SELECT s.region, s.faction, s.item_id, s.suffix, i.name,
       p.window_hours,
       -- 1, 2
       w.max_price,
       r.p25                                                         AS floor_price,
       -- 3
       ROUND(1 - exp(-(s.sold_units / e.unit_hours) * 8), 3)         AS sell_prob_8h,
       ROUND(1 - exp(-(s.sold_units / e.unit_hours) * 24), 3)        AS sell_prob_24h,
       -- 4 (section 8, Wilson width on auctions)
       CASE
         WHEN s.ended_auctions >= 100 AND s.auctions_with_sale >= 30
              AND p.window_hours >= 168 AND s.str_high - s.str_low <= 0.20
              AND 2 * 1.96 * sqrt(s.auctions_with_sale * 1.0 / s.ended_auctions
                     * (1 - s.auctions_with_sale * 1.0 / s.ended_auctions) / s.ended_auctions
                     + 1.96 * 1.96 / (4.0 * s.ended_auctions * s.ended_auctions))
                  / (1 + 1.96 * 1.96 / s.ended_auctions) <= 0.15 THEN 'A'
         WHEN s.ended_auctions >= 30 AND s.auctions_with_sale >= 10
              AND p.window_hours >= 24 AND s.str_high - s.str_low <= 0.20 THEN 'B'
         ELSE 'C' END                                                AS grade,
       -- 5, 6
       ROUND(s.sold_units / p.window_hours, 1)                       AS velocity_per_hour,
       ROUND(b.listed_units / NULLIF(s.sold_units / p.window_hours * 24, 0), 2)
                                                                     AS days_of_supply,
       -- 7
       w.units_below_max,
       -- 8
       b.min_price_now,
       ROUND(b.min_price_now * 1.0 / n.normal_min_price - 1, 3)      AS price_vs_normal,
       -- 9 to 13
       r.p25, r.p50, r.p75, r.p90,
       ROUND(s.cancelled_units * 1.0 / NULLIF(s.stored_sold_units, 0), 3) AS cancel_share,
       ROUND(r.p50_short * 1.0 / r.p50 - 1, 3)                       AS trend_3d_vs_14d,
       ABS(r.p50_short * 1.0 / r.p50 - 1) > 0.15                     AS trend_alert,
       CASE WHEN p.window_hours >= 168 THEN hh.best_hours_utc END    AS best_hours_utc,
       t.median_hours_to_sell,
       -- supporting
       s.ended_auctions, s.auctions_with_sale, ROUND(s.sold_units) AS sold_units,
       ROUND(s.expired_units) AS expired_units, s.cancelled_units,
       ROUND(s.str_low, 3) AS str_low, ROUND(s.str_high, 3) AS str_high,
       b.listed_units, n.normal_min_price, q.queue_max
FROM kpi_sales s
CROSS JOIN kpi_params p
JOIN kpi_prices r USING (region, faction, item_id, suffix)
LEFT JOIN kpi_exposure e USING (region, faction, item_id, suffix)
LEFT JOIN (SELECT region, faction, item_id, suffix, SUM(units) AS listed_units,
                  MIN(unit_price) AS min_price_now
           FROM kpi_book GROUP BY region, faction, item_id, suffix) b
  USING (region, faction, item_id, suffix)
LEFT JOIN kpi_queue q USING (region, faction, item_id, suffix)
JOIN below w USING (region, faction, item_id, suffix)
LEFT JOIN kpi_normal n USING (region, faction, item_id, suffix)
LEFT JOIN kpi_tts t USING (region, faction, item_id, suffix)
LEFT JOIN kpi_hours hh USING (region, faction, item_id, suffix)
LEFT JOIN items i ON i.item_id = s.item_id
WHERE r.p50 IS NOT NULL;
```

### 11.6 Real values (Alliance, all Alliance houses, 4.6-hour copy)

The SQL above was run on the copy of the real data described in 2.2
(Alliance houses only, 7,324 markets, about 4 minutes in total; the two
cleaning `UPDATE`s take most of it). `curve_max` is not included.

| KPI | Linen Cloth | Mithril Ore | Kingsblood | Medium Hide | Elemental Water | Purple Lotus |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 `max_price` | 49 c | 13s 63 | 3s 27 | 7s 97 | 19s 80 | 6s 83 |
| 2 `floor_price` | 26 c | 11s 70 | 1s 37 | 3s 19 | 7s 98 | 7s 45 |
| 3 `sell_prob_8h` / `_24h` | 75 % / 98 % | 79 % / 99 % | 77 % / 99 % | 62 % / 95 % | 72 % / 98 % | 26 % / 59 % |
| 4 `grade` | C | C | C | C | C | C |
| 5 `velocity_per_hour` | 13,352 | 3,393 | 2,301 | 773 | 864 | 397 |
| 6 `days_of_supply` | 0.27 | 0.30 | 0.26 | 0.31 | 0.21 | 1.33 |
| 7 `units_below_max` | 41,177 | 16,186 | 5,914 | 3,400 | 3,295 | 1,737 |
| 8 `min_price_now` / `price_vs_normal` | 22 c / +16 % | 10s 00 / −7 % | 90 c / +22 % | 2s 19 / −4 % | 6s 50 / −16 % | 5s 50 / −5 % |
| 9 `p25` / `p50` / `p75` / `p90` | 26 / 30 / 37 / 49 c | 11s 70 / 12s 43 / 12s 84 / 14s 25 | 1s 37 / 1s 40 / 3s 00 / 3s 27 | 3s 19 / 5s 99 / 6s 49 / 10s 74 | 7s 98 / 10s 71 / 14s 75 / 19s 80 | 7s 45 / 8s 44 / 10s 24 / 13s 48 |
| 10 `cancel_share` | 27 % | 34 % | 38 % | 53 % | 50 % | 90 % |
| 11 `trend_3d_vs_14d` | 0 % | 0 % | 0 % | 0 % | 0 % | 0 % |
| 12 `best_hours_utc` | (needs 7 days) | | | | | |
| 13 `median_hours_to_sell` | 1.1 h | 1.1 h | 0.8 h | 0.8 h | 1.3 h | 1.1 h |

How to read it:

- **Grade C everywhere** is correct: 4.6 hours of history, and the
  sold/unknown bounds are wide (`str_low`–`str_high` about 0.5–0.95). None
  of these prices should be used yet.
- **Purple Lotus:** `max_price` (6s 83) is below `floor_price` (7s 45), so
  the advice is "wait": the book is deep and cheap compared with what buyers
  paid. Its `cancel_share` of 90 % shows a price war.
- **Kingsblood:** the whole Alliance book sells within 8 hours at the
  current pace, so the queue sets no limit and `max_price` = `p90`. Its
  wide `p25`–`p90` range (1s 37 to 3s 27) mixes houses with very different
  prices: with more data, check whether the houses of a faction really form
  one market (compare `p50` per house).
- **Trend is 0 %** because the 3-day and 14-day windows contain the same 4.6
  hours; **days of supply under 1** and the high velocities come from one
  busy afternoon plus the cancellations rules 4.2 cannot catch. Both settle
  with more history.

---

## 12. Methodology v2: sell-time prices, item analysis and time patterns

Agreed with the user on 2026-11-30. It extends sections 1 to 11 with what we
learned since: the API houses of one faction are separate markets, the
WoW: Forever auction house is the modern one (commodities: buyers take the
cheapest units first, partial purchases), and the in-game addon adds the
seller of each auction and can read the mailbox. Where this section and an
earlier one differ, this section wins.

User choices: probabilities are given at **80 %** only; everything is computed
for **every downloaded house** (and every faction selected in the app or the
addon), not only the user's; the user sells on **PvE, Horde**, which is only
the default house the item sheet opens on; the addon **reads the mailbox** to
record real sales.

### 12.1 Market = one house

A player buys only in the house of their own ruleset and faction. In the real
data the four Alliance houses had very different prices for the same item
(Kingsblood genuine sales ranged from 1s 37 to 3s 27 when pooled). Pooling the
houses of a faction makes the queue (units ahead of you) and the velocity
wrong.

- **Market key: `(region, house_id, item_id, suffix)`.** All KPIs are computed
  for every house that is downloaded.
- **Faction and region rows stay**, as comparison ("cheaper on PvP Horde") and
  as a prior for thin houses.
- **Shrinkage for thin houses** (empirical Bayes): a rate or price `x` of a
  house with `n` ended auctions is reported as
  `x̂ = (n × x_house + K × x_faction) / (n + K)`, with `K = 20`. With plenty of
  data the house's own value wins; with little data it leans on its faction.
  Percentiles are shrunk the same way, on log price.
- **Default view:** a setting `home_house` (the user's: PvE Horde) chooses
  which house the item sheet opens on. It changes nothing in the computation.

### 12.2 Best price to sell within 2, 8 and 24 hours at 80 %

The old 8 h / 24 h probabilities (5.2) assume a constant buying rate and give
one number per item, not per price. The new model answers: *if I post `q`
units at price `p` now, what is the chance that all of them are bought within
`H` hours?*

With a commodity auction house, my stack is bought once buyers have taken all
units cheaper than mine, plus mine. Competitors keep posting during those `H`
hours; units posted below `p` jump the queue. So

```
sold within H  ⇔  D_H − C_H(p) ≥ A(p) + q
A(p)   = units listed now below p (current book of the house)
D_H    = genuine units bought in the house during the next H hours
C_H(p) = new units posted below p during those H hours (queue jumpers)
P(p, q, H) = Pr[ D_H − C_H(p) ≥ A(p) + q ]
```

`D_H` and `C_H` are random and depend on the time of day. Estimate their
joint distribution **empirically**, without assuming a shape:

1. From the last 28 days of the house, build the series of hourly genuine
   units bought (after the cleaning of section 4 and 12.4) and of new units
   posted with their relative price `r = unit_price / p50` at posting time.
2. Take every historical window of `H` hours that **starts within ±1 hour of
   the current hour of the day** (so posting at 20:00 is compared with past
   20:00 postings). Each window `w` gives a pair `(D_w, C_w(r))`. Using pairs
   keeps the fact that busy hours bring both more buyers and more sellers.
3. `P(p, q, H)` = share of windows with `D_w − C_w(p / p50_now) ≥ A(p) + q`,
   with recent windows weighted more (half-life 7 days, section 7).
4. With fewer than 20 windows (new item, short history), use all hours of the
   day; with fewer than 20 still, fall back to 5.2 and grade C.

**Price for each horizon at 80 %.** For `H` in 2, 8 and 24 h, test every
price level of the book minus 1 copper (the way a seller undercuts) plus the
genuine-sale percentiles, and keep the highest `p` with `P(p, q, H) ≥ 0.80`.
`q` is the user's stack in the sell assistant and the item's median posted
stack on the sheet. Rules:

- Never above `p90` of genuine sales (6.1); if `p < floor_price`, show "wait"
  for that horizon.
- `H` must fit the listing duration: 2 h needs at least the 2-hour listing,
  8 h the 8-hour, 24 h the 24-hour. Show the duration with the price.
- Also give the **expected time** to sell at that price (median of the
  window distribution) and the **expected net gold**
  `P × p × q × (1 − cut) − (1 − P) × deposit`, with `cut` 5 % at faction
  houses and 15 % at Blackwater.

The sell assistant computes `P(p, q, H)` live for the price the user types.

### 12.3 Checking that "80 %" means 80 % (calibration)

Once a day, replay the model on the past:

- For every auction posted in the last 28 days (and, when available, every real
  sale or expiry of the user from the mailbox, 12.5), compute the
  probability the model would have given **at the time of posting** for 2, 8
  and 24 h, using only data from before that moment.
- Compare with what happened: bought in time or not (cleaned outcome; mailbox
  records are exact).
- Store per house and horizon: number of cases, share of "80 %" predictions
  that actually sold in time (**hit rate**), and the Brier score
  (mean of `(P − outcome)²`, lower is better).
- If the hit rate of the 80 % predictions is below 75 % in a house, the model
  is too optimistic there: use the 85 % quantile internally for that house
  until the next check, and show it in the data-quality block.

### 12.4 Better cancellation detection with the addon's sellers

Rules 4.2 a/b guess cancellations without knowing the seller. When an
auction is matched to an addon scan (it has a seller):

- **Same-seller re-post:** the auction disappears and, within the next scan,
  the **same seller** posts the same item and suffix (any quantity, any price)
  → cancelled, not sold. This replaces 4.2 a for matched auctions.
- **Seller cancels before expiry:** a seller whose auctions of an item vanish
  in groups while that seller's new auctions of the item appear (a reset)
  → all of that group are cancelled.
- Only ~23 % of auctions match uniquely today, so use the matched auctions
  to **measure how often 4.2 a/b are wrong** per item (share of matched
  "genuine" sales that are actually same-seller re-posts) and correct the
  unmatched ones by that factor: `genuine_adj = genuine × (1 − miss_rate)`.

### 12.5 Real sales from the mailbox (addon)

In WoW the seller receives a mail for every auction: sold ("Auction
successful", with the gold minus the cut), expired and cancelled (with the
items back). The addon will read these when the mailbox is open and save them
in its file; the app imports them into a table:

```sql
CREATE TABLE IF NOT EXISTS my_auction_results (
    region      TEXT NOT NULL,
    house_id    INTEGER,          -- from the character's realm and faction
    character   TEXT NOT NULL,
    mail_key    TEXT NOT NULL,    -- de-duplication key (sender, subject, time, money)
    received_at INTEGER NOT NULL, -- unix time the mail arrived (estimated from days left)
    outcome     TEXT NOT NULL,    -- sold / expired / cancelled
    item_id     INTEGER, item_name TEXT, quantity INTEGER,
    unit_price  INTEGER,          -- copper; buyout / quantity for sales
    gross       INTEGER, cut INTEGER, deposit INTEGER, net INTEGER,
    auction_id  INTEGER,          -- API auction matched to it, when found
    PRIMARY KEY (region, character, mail_key)
);
```

Uses: exact labels for calibration (12.3); the user's real profit per item
(gross, cut, deposit, net); and matching the user's own API auctions (seller =
character) so they can be excluded from "competition" when computing the
queue `A(p)`. In-game API to confirm on the Forever client:
`GetInboxNumItems`, `GetInboxHeaderInfo`, `GetInboxInvoiceInfo` (invoice
type, item name, buyer, bid, buyout, deposit, cut, count) and
`MAIL_INBOX_UPDATE`.

### 12.6 New KPIs (per house, added to the item sheet)

All on the market of 12.1, refreshed after every download, stored in
`item_kpis` (new columns) except the live assistant values.

| Field | Definition | Why it helps |
| --- | --- | --- |
| `price_2h_80`, `price_8h_80`, `price_24h_80` | 12.2, for the item's median posted stack; NULL + "wait" when below floor | The price to type for each deadline |
| `eta_2h`, `eta_8h`, `eta_24h` | median expected hours to sell at that price | Realistic waiting time |
| `net_2h`, `net_8h`, `net_24h` | expected net gold per unit at that price (12.2) | Compares deadlines in money |
| `demand_8h_p10/p50/p90` (and 2h, 24h) | percentiles of `D_H` for windows starting at the current hour | Pessimistic / normal / optimistic demand |
| `inflow_below_p50_per_h` | new units per hour posted below `p50` (last 7 days, same hours) | How fast competition arrives |
| `undercut_minutes` | median time from a listing becoming the cheapest to a cheaper listing appearing | How long you stay first |
| `active_sellers`, `top3_share`, `hhi` | from addon-matched auctions in the latest addon scan: sellers with listings; share of units of the 3 largest; Herfindahl index `Σ share²` | One dominant seller sets the price |
| `wall_units`, `gap_next_pct` | units at the lowest price level; `(2nd level / 1st level − 1)` | Room to post above the wall |
| `volatility_day` | median over days of `(max − min) / median` of the hourly lowest price | How much the price moves in a normal day |
| `elasticity` | `Δln(STR) / Δln(r)` between `r = 1.0` and `r = 1.1` on the price curve (6.2) | How many sales a 10 % higher price costs |
| `trend_7d`, `trend_30d`, `trend_90d` | Theil-Sen slope of the daily median lowest price, in % per week | Direction of the market |
| `regime_change` | the 3-day median is outside `7-day median ± 3 MAD` for at least 24 h | The price jumped and did not come back |
| `calib_hit_80`, `calib_cases` | 12.3, per house and horizon | Can the 80 % be trusted |
| `history_hours`, `unknown_share`, `cancel_share`, `matched_share` | data quality | How much to trust the sheet |

### 12.7 Item analysis section (item sheet)

One section, top to bottom, all for the selected house (default `home_house`),
with a house/faction selector:

1. **Verdict.** Sell now or wait; `price_2h_80`, `price_8h_80`,
   `price_24h_80` with duration, expected time and net gold; grade and
   calibration hit rate.
2. **Price.** Lowest now vs usual (`price_vs_normal`); `p25`–`p90` band;
   volatility; trend 7/30/90 days with the regime flag; chart of hourly
   lowest price with the trend line and event markers (12.8).
3. **Demand.** Units sold per hour, demand bands for 2/8/24 h, median time to
   sell, the price → probability curve for 8 h with the user's price marked.
4. **Competition.** The book with the 2/8/24 h price marks, the wall and gap,
   new units per hour below normal, undercut time, sellers and top-3 share.
5. **Time patterns** (12.8). Heatmap hour × weekday of price effect and of
   demand, in the PC's time zone; "best hours to sell" and "best day".
6. **Other houses.** Same item in every downloaded house: lowest price,
   `p50`, velocity, `price_8h_80`, so price differences between servers and
   factions are visible.
7. **Data quality and my results.** History hours, unknown, cancellations,
   matched share, calibration; the user's own results from the mailbox
   (sold, expired, net gold, average realised price vs recommended).

### 12.8 Intraday, intraweek and intramonth patterns

Work on `y = ln(lowest price)` per house and hour (dense: one value per scan),
and on hourly genuine units bought for demand:

1. **Trend:** `T` = rolling 7-day median of `y` (centred for history,
   trailing for "now"). Residual `s = y − T`.
2. **Intraday:** hour-of-day effect = median of `s` by local hour. Demand:
   share of the day's units bought in each hour.
3. **Intraweek:** weekday effect = median of the daily mean of `s` by weekday;
   heatmap hour × weekday only with at least 4 weeks.
4. **Show only what repeats:** an effect is displayed when its bootstrap 90 %
   interval excludes 0 and it is at least 3 % (price) or 15 % (demand
   share); minimum 14 days of history for hours, 28 days for weekdays.
   Otherwise "not enough data yet".
5. **Intramonth:** WoW has no monthly cycle; prices move with the weekly
   reset (Wednesday in EU), patches and content phases. Instead of a
   day-of-month profile, show `trend_30d`, `trend_90d`, `regime_change` and
   **event markers**: weekly resets automatically, patches and phases from a
   small `events` table (date, label) that the user can edit.

### 12.9 Implementation split

- **Desktop app (PR #1):** house-level KPIs and shrinkage (12.1), the
  probability engine and sell assistant (12.2), daily calibration (12.3),
  seller-based cancellations (12.4), import of mailbox results (12.5), new
  KPIs (12.6), item analysis section (12.7) and patterns (12.8).
- **Addon (PR #4):** read the mailbox and save sold / expired / cancelled
  results with their amounts (12.5).
- Order: 12.1 → 12.2 → 12.6 (price/demand fields) → 12.7 → 12.8 → 12.5 →
  12.3 → 12.4.

---

## 13. Glossary

- **Sell-through rate (STR):** share of offered units that are bought.
- **Velocity:** units bought per hour.
- **Hazard:** chance per hour that one listed unit is bought.
- **Censoring:** an observation whose end we have not seen yet (still listed).
- **Percentile Pxx:** the price below which xx % of the sold units were
  bought.
- **MAD:** median absolute deviation, a robust measure of spread.
- **Isotonic regression:** fitting a curve that is only allowed to go in one
  direction (here: never up as the price rises).
- **Wilson interval:** a confidence interval for a proportion that behaves
  well with small samples.
