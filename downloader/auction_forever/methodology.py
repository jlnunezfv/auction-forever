"""Formulas & methodology: how every number of the app is computed.

The app shows this text on its last page (App, Formulas & methodology) with
the values of the settings in use (tuning.py), so it always matches what the
analyses do. Keep it updated whenever an analysis is added or changed: the
section numbers (12.x) are referenced from the code.

html() gives the page; markdown() the same text for docs/methodology.md.
"""

from __future__ import annotations

import html as _html
import re

from . import homehouse, riskpreset, tuning


def _v(key: str) -> str:
    """The value in use of a setting, with its name and tab."""
    p = next(p for p in tuning.PARAMS if p.key == key)
    value = tuning.current().get(key, p.default)
    return (f'<span class="set" title="Settings, {tuning.GROUP_NAMES[p.group]}: {p.label}">'
            f"{_html.escape(tuning.show(p, value))}</span>")


def _f(text: str) -> str:
    """A formula on its own line."""
    return f'<pre class="f">{_html.escape(text)}</pre>'


def sections() -> list[tuple[str, str, str]]:
    """(anchor, title, HTML body) of every section, in order."""
    v = _v
    f = _f
    return [
        ("basics", "1. Data and markets", f"""
<p>Every few minutes the app downloads the auctions of every auction house of the region
from the Battle.net API (one snapshot per house each hour). An auction that disappears
between two snapshots either <b>sold</b>, <b>expired</b> or was <b>cancelled</b>: it is
counted as sold when it vanished before its time left could run out, and as cancelled when
its seller posted the same item again or it vanished while a listing at least 5 % cheaper
stayed (a reset, not a sale).</p>
<p>The analyses work per <b>market</b>: the auction houses of one server type and faction
(for example PvE Horde). <b>Your auction house</b>: the API lists several houses per faction
(other servers you never see in the game) and every ruleset lists all of them, so it cannot
say which is yours. Each in-game scan is matched with every house of its faction and the
house with the most matching auctions is the scan's house; the house most of your latest
{homehouse.AUTO_SCANS} matched in-game scans point to is <b>yours</b> (or the one chosen in
Settings &gt; Your auction houses). Then only your house is in your market (order book, prices,
sales per hour, sell advice) and the other houses of the faction become the market
<b>Other</b>. With "Download only my house" on (Settings &gt; Your auction houses), the other
houses of the faction are no longer downloaded; what was stored of them is never deleted by
this setting, by the start of the app or by the statistics (a wrong automatic detection can
never delete history). Removing it from the active database is a separate manual action
(Maintenance &gt; Other auction houses of your faction), only for factions whose house is chosen
by hand in Settings: it first shows the houses, rows per table, period, space, the backup folder
and how to recover (the rows from that backup), and removes exactly those rows after one
confirmation and a checked backup. The raw .json.gz downloads of those houses are always kept
where they are (product owner decision of 20 Dec 2026: historical downloads are archived, never
lost through a database cleanup). <b>Archive historical market data</b> (Maintenance) is the
separate action that moves those raw downloads (the same houses: other houses of a faction whose
house is chosen in Settings; optionally only files older than N days) to the archive folder
(Settings &gt; Archive folder, default archive/market-data in the data folder, another drive is
fine). It shows the exact files, houses, period, size and free space first and asks once. Each
file is copied under a temporary name, written to disk, checked by its sha256 against the
original, renamed and recorded in manifest.jsonl (region, market, house, date, source, archive
date, size, sha256, where to put it back) before the original is removed; on any error (full
disk, rights, interruption) the original stays, and a re-run is safe. Nothing is ever
overwritten (an identical file is recorded, not copied twice; a different file with the same
name is kept beside it), the database is not changed and archived files are never deleted by
the app; README.txt in the archive explains how to put files back (archive.restore checks the
sha256 of every restored copy). <b>Archive raw downloads after</b> (Settings, keep_snapshots_days,
default 3 days; product owner decision of 20 Dec 2026: archive instead of delete) moves the raw
downloads of every house, your own market included, older than that many days (by UTC day
folder; never today's folder, never a .tmp or .part file) to the same archive folder after each
download, one file at a time with the same checked copy and manifest record (reason: retention);
a day folder is removed only when it is left empty, never a folder with other files. It never
changes the database: historical rows stay as they are when their raw files are archived. Each
run moves at most 500 files or works about a minute, oldest first; the rest follows after the
next downloads. A file that could not be moved is tried again at most once a day, so that it
never holds the front of the queue; leftover .tmp/.part files older than two days in old day
folders are only reported. Files put back by Restore from archive stay in the data folder for
7 days before the automatic archiving may move them again (then as an identical file, not
copied twice). 0 keeps every raw download in the data folder. Database management &gt; Delete
selected... first shows the real scope (downloads per region and market; raw files in the data
folder, already archived, or missing; a download whose raw file is only an unfinished .tmp or a
link, or whose archived copy is damaged, keeps its rows) and then, download by download,
archives and checks its raw file (or checks its archived copy by sha256) BEFORE removing its
rows from the database; a download whose raw file cannot be secured keeps its rows and its
file, and an interrupted run is finished by running it again (files already archived are
recognised by their manifest record; Maintenance offers it only while the archive is not in
use, and a refused run keeps the list). Each deleted download is listed in
deleted-downloads.jsonl in the data folder (download, raw file, sha256, how it was secured,
when). Restoring from the archive puts back raw files only: it does not rebuild the database
records removed by Delete selected... If the archive cannot take a file (invalid or unavailable
archive folder: a missing drive, or a drive that held the manifest before and is not mounted,
remembered by path and by the identity file .archive-id in archive-known.json, which only grows;
if that list cannot be read, a folder without a manifest is refused; not enough free space, a failed copy or check, a permission error, the original changed during
the copy, the archive in use by another run) the original stays in the data folder and
Maintenance shows why: a raw download is never deleted instead. Only one run writes to the
archive at a time (the download and the maintenance actions never run together, and every
writer holds an operating-system lock on .archive.lock in the archive folder, released when its
process ends). A faction with no in-game scan yet keeps all
its houses together (they are needed to find yours). Thin houses
borrow strength from their market with a shrinkage weight (12.1):</p>
{f("x = (n x_house + K x_market) / (n + K)")}
<p>K = {v("k_shrink")} (Price algorithm tab). Units are always <b>unit prices in copper</b>;
the cut of the auction house is {v("cut_faction")} on a faction house and
{v("cut_neutral")} on the neutral one.</p>
"""),
        ("classic", "2. Market statistics (every item)", f"""
<p>Computed over the last {v("window_days")} of ended auctions:</p>
<ul>
<li><b>Sales per hour</b> v = units sold / hours of the window. <b>Days of stock</b> =
units listed now / (24 v).</li>
<li><b>Min price</b> (floor) = the {v("floor_q")} percentile and <b>median</b> = P50 of the
prices paid (weighted by units).</li>
<li><b>Sell chance 8 h / 24 h</b> = 1 - exp(-h t), with h = units sold / unit-hours on sale
(a constant hazard).</li>
<li><b>Max price</b> = the lowest of three ceilings: P90 of the prices paid; the highest
price band that still sells at least {v("target_str")} of what is posted there (price
curve with a Beta prior of {v("prior_k")} units and an isotonic fit); and the queue
ceiling, the highest price whose cheaper units fit in {v("k_queue")} x the sales of 8 hours.
Listings above {v("outlier_factor")} x P50 are never counted as competition.</li>
<li><b>Now vs usual</b> = the average price of the cheapest {v("bait_share")} of a day of
sales listed now against its usual lowest price (so one bait listing does not count).</li>
<li><b>Trend</b> = P50 of the last 3 days / P50 of the window - 1; an alert above
{v("trend_alert")}.</li>
<li><b>Confidence</b> A / B / C: A needs 100 ended auctions, 30 with a sale, a full week
and a narrow sell rate (Wilson interval at most 15 points wide); B needs 30 and 10 and a
day; C is the rest.</li>
</ul>
"""),
        ("sell", "3. Sell prices within 2, 8 and 24 hours (12.2)", f"""
<p>With a commodity auction house a stack of q units posted at price p is bought once the
buyers have taken every unit listed cheaper, plus the stack. Others keep posting while it
waits, and units posted below p jump the queue. For a horizon of H hours:</p>
{f("sold within H  <=>  D_H - C_H(p) >= A(p) + q")}
<p>A(p) = units listed now below p, D_H = genuine units bought in the next H hours,
C_H(p) = units posted below p in those hours. D and C come together from past windows of H
hours of the last {v("engine_days")} that started within {v("hour_spread")} of the
current hour (busy hours bring both buyers and sellers). A window counts only when
{v("min_coverage")} of its hours have a scan, and its weight halves every
{v("half_life_days")}. The chance P(p, q, H) is the weighted share of windows where the
stack would have sold; at least {v("min_windows")} windows are needed.</p>
<p>The <b>2 / 8 / 24 h price</b> is the highest price whose chance (after the corrections of
sections 4 and 5) is at least {v("sell_target")}. Posted prices are stored relative to the
P50 of the moment, so the model follows a market whose price moved.</p>
<p><b>Market floor</b> (12.2c): the live order book bounds the price from below. Every
price under the cheapest competing listing is first in the queue already, so going lower
only buys protection against later undercuts, at a large cost (before this rule the search
could fall to a sale percentile at half the market price). The anchor A is the price of the
first unit listed after the cheapest {v("bait_skip")} of a usual day of sales (P50 of the 24 h
demand), so a few bait units do not set the market (they still count in the queue). Then</p>
{f("L = A - 1 copper when u = 0, else A x (1 - u)" + chr(10) +
   "price = highest p >= L with P(p, q, H) >= target")}
<p>with u = {v("max_undercut")} (rule on: {v("market_floor")}). When the cheapest listing is
dearer than P90 of recent sales the price may follow it up ({v("follow_market_up")});
otherwise P90 stays the ceiling. When no price at or above L reaches the chance, the price is
L itself, first in the queue, shown with its real lower chance ({v("top_of_queue")}; off =
"wait"), unless even that chance is under {v("queue_top_min_chance")}: then "wait". A market
dearer than P90 is followed at most {v("follow_up_limit")} above P90; further up the price
stays at that limit. <b>Your own auctions</b> (seller seen by the in-game scans) are left
out of A(p), of the anchor and of the flips ({v("own_out_of_book")}): you never queue behind
yourself. A price under the <b>sell floor</b> is "wait": the reserve price
({v("reserve_rule")}, section 13) and/or the min price P25 ({v("floor_rule")}). In the game, Price Broker
Forever's Smart mode also undercuts the cheapest auction it sees when that one is dearer
than the app's price (cheaper auctions sold since the download), raising the price by at
most 50 %.</p>
<p><b>Recommended price</b> (one price, three chances): Price Broker fills in one price,
chosen by {v("objective")} (0 = the 8 h price, 1 = the most gold per hour of section 6,
2 = balanced: the most gold per hour among the prices and listing times that sell within
that listing time with at least {v("min_chance_2h")} (2 h), {v("min_chance_8h")} (8 h) and
{v("min_chance_24h")} (24 h); section 16, quant review 4). Each item is in arm A (this
objective) or, for {v("ab_share")} of the items each week, arm B ({v("ab_objective_b")}). It is exported with its chance to sell within 2, 8 and 24 h
(listed for the time of section 13), the reason when it waits, and a warning when you post
more units than about a day of sales.</p>
<p><b>TradeSkillMaster</b> (Price Broker Forever 1.17.0 and its TSM bridge, the addon
OribosExchange): TSM gets two price sources per item, read at /reload for the market of your
own faction (or the one chosen with /pbf tsm): <b>OERealm</b> = the same app price the
sell tab starts from ("Sell within" and the objective above, no undercut) and <b>OERegion</b>
= the app's sell floor. TSM's Auctioning operation then does its own undercutting, for
example Normal price first(OERealm, DBMarket), Minimum price OERegion.</p>
<p><b>Sell queue</b> (Price Broker Forever 2.0.0): the items you add with Add to sell queue
(right-click a row in Today, My auctions or In your bags, the button on the item sheet, or
Sell, Sell queue in the app, where you can also remove entries or clear it after a confirmation
that says how many go) reach the addon in order, without prices. The Price Broker tab lists the
queue first (the rest of your bags folded under it), opens its first item and, after each Post,
opens the next one by itself. Every entry posts at the price the addon decides live (report 45,
PO decision 9): a price stored in the queue by an earlier version is kept in the app's database
but not sent or used for now. Each entry belongs to the auction house of the row it was added
from (the auction's own on My auctions, where the units are held on In your bags and Today, the
sheet's on the item sheet), never to the auction house the window happens to show; when it is
not known (units held in two auction houses, or no auction house saved) nothing is added and
the app says why. The units are those of the row (the auction's units on My auctions, the units
held on Today and In your bags; all you hold from the item sheet). The app sends each entry's
units in full with the moment it was added or queued again, and the addon subtracts the units it
posted since then, so a post is counted once. Rows of auctions you have listed (Repost lower,
Priced low, "Let it expire, then repost") offer no Add to sell queue on a right-click: their
auction is still up, so Today offers Open in My auctions instead. Adding an item already in the
queue keeps the entry as it is (units, stored price, place and date) and says "already in the
queue"; an entry already posted is queued again instead (at the end, with the new units, its
posts counted from that moment). The Today button "Queue the Sell rows (live price)" takes only
the Sell rows (items you hold): Buy, Alert, Repost lower, Priced low and "Let it expire, then
repost" are left out (listed auctions are handled in Sell, My auctions), and a summary (new,
queued again, kept, kept with other units or a stored price, left out) asks before anything
changes. An entry leaves the queue once Price Broker posted its units in that auction house
after it was added or queued again (all you held when no units were set: any post); in the game
it is marked done at the post, in the app at the next export after the addon's file is imported.
Any post of the item by Price Broker in that auction house counts, also one not made from the
queue: the addon does not record which posts came from the queue. With no queue the tab lists first the
five items of your bags with the most gold expected (price x units held, the ones the app
says to wait for left out). The item shows one decision line (SELL or WAIT, the price, the
chance to sell within the "Sell within" time and the gold after the 5 % cut, 15 % in the
neutral auction house) and one Why line; the full card is behind Details.</p>
<p><b>Interval</b> (12.2b): with n_eff = (sum w)^2 / sum w^2 windows, the chance has a
standard error se = sqrt(t (1 - t) / n_eff). The low price is the price at t + z se (sells
almost surely), the high price the one at t - z se (may still sell), z = {v("interval_z")}.
</p>
"""),
        ("calibration", "4. Calibration against what really sold (12.3)", f"""
<p>Every {v("calibration_hours")} the model is replayed on {v("calibration_cases")} auctions
posted in the market during the last weeks: the chance it would have given when each was posted (only
data from before that moment) against whether it sold in time. Two corrections come out:</p>
<ul>
<li><b>Isotonic map</b> per horizon ({v("isotonic")}): the pool-adjacent-violators fit of
"sold" on the raw chance gives a monotone map raw chance -> real chance (needs
{v("isotonic_min_cases")} cases). When the model says 80 % and 70 % of those auctions sold,
the map moves 80 % to 70 %, so the 80 % price goes down.</li>
<li>Where no map can be fitted, a stricter target of 85 % is used when the hit rate of the
80 % prices was clearly too low.</li>
</ul>
"""),
        ("own", "5. My auctions as ground truth (12.10)", f"""
<p>Your own results are the most valuable data: the mailbox results the scanner addon reads
(sold / expired / cancelled; the price of a sale is the invoice's bid, what the buyer paid:
on WoW Forever the buyout field of a commodity invoice holds the unit count) and the posts
made with Price Broker Forever (price, stack,
listing time and moment of posting). A post and its mail are paired (same character, item
and stack; the mail within the listing time plus {v("own_match_hours")}). Each pair is a
case: the raw chance the model gave when you posted, and whether it sold within 2, 8 and 24
hours. An auction that expired before a horizon, or that you cancelled, is <b>censored</b>
there (not counted as a failure).</p>
<p>Cases of the last {v("own_days")} weigh w = 2^(-age / {v("own_half_life")}). They are
used twice:</p>
<ol>
<li>In the isotonic map of section 4, each of your cases counts {v("own_weight")} times an
API case.</li>
<li>Alone, to fit a <b>log-odds offset</b>: one for the market and one per item on top of
it. Each is the maximum a posteriori of</li>
</ol>
{f("sum_i w_i [ y_i ln s(l_i + d) + (1 - y_i) ln(1 - s(l_i + d)) ] - d^2 / (2 sigma^2)")}
<p>s = logistic, l_i = logit of the chance, y_i = sold. sigma = {v("own_sigma_market")}
for the market and {v("own_sigma_item")} for an item: with few cases the offset stays near
0, with many it follows your results. The corrected chance is s(logit(map(p)) + d_market +
d_item), and the 2 / 8 / 24 h prices are found with it. The item sheet shows your cases,
how many sold and how many the model expected.</p>
"""),
        ("gph", "6. Most gold per hour (12.9)", f"""
<p>Re-posting an unsold stack is a renewal process: every listing is a cycle. The long-run
gold per hour of price p and listing time L is the expected net of a cycle over its
expected length:</p>
{f("rate(p, L) = [P p (1 - cut) - (1 - P) d L] / [P t_sold + (1 - P) L]")}
<p>P = chance to sell within L, t_sold = expected hours to sell when it sells, d = deposit
per unit and hour (lost when it does not sell, from your mailbox results). The assistant
shows the price and listing time with the highest rate ({v("ev_per_hour")}) next to the
2 / 8 / 24 h prices: often a slightly higher price posted again pays more per hour.</p>
<p><b>Chance of being undercut</b> within H hours, from the median minutes m between two
drops of the lowest price: 1 - exp(-ln 2 / m x 60 H) (exponential waiting times).</p>
<p><b>Survival</b> of your auctions by price band: Kaplan-Meier, S(t) = product over the
sale times t_i &lt;= t of (1 - d_i / n_i), with expired and cancelled auctions censored.</p>
"""),
        ("velocity", "7. Smoothed sales rate (12.11)", f"""
<p>Rare items have noisy sales rates. The smoothed rate is a Gamma-Poisson estimate that
starts from the mean rate of the items of the same class and subclass:</p>
{f("v_smooth = (units sold + H0 x class rate) / (hours + H0)")}
<p>with H0 = {v("smooth_hours")} of prior weight (Market statistics tab).</p>
"""),
        ("flip", "8. Flipping (12.12)", f"""
<p>A flip buys listings below their fair value and posts them again. For each item:</p>
<ol>
<li><b>Fair value</b>: a local-level Kalman filter on the log of the lowest price per hour
(per day for items with a modifier) over {v("flip_fair_days")}. First, one-off dips (bait
that held the lowest price for an hour or two) are taken out ({v("flip_fair_robust")}): a
point more than {v("flip_hampel_k")} robust deviations (1.4826 MAD, at least 0.02) from the
median of its {v("flip_hampel_window")} neighbours on each side is replaced by that median
(Hampel filter). The measurement noise R is
the robust variance (1.4826 MAD)^2 around a rolling median; the level noise is Q = R x
step / 168, so the level drifts at most about one R per week. It gives the level mu and its
spread sigma.</li>
<li><b>Signal</b>: z = (ln buy price - mu) / sigma, buy price = average of the few cheapest
units. A flip needs z &lt;= -{v("flip_z")}.</li>
<li><b>Mean reversion</b>: an AR(1) on the gaps to the fair value gives the half-life of a
gap, -ln 2 / ln phi. Gaps that take more than {v("flip_max_half_life")} to close, or a
falling market (regime change down), are no deal. Days of marked events are left out
({v("exclude_events")}).</li>
<li><b>Book sweep</b>: buy the cheapest price levels one by one while the next level still
pays: price &lt; resale x (1 - cut) / (1 + {v("flip_min_roi")}). Never more than
{v("flip_demand_share")} of a usual day of sales. The resale price is the price that sells
the whole lot within {v("flip_horizon")} with the target chance, computed with the bought
units removed from the queue.</li>
<li><b>Net profit</b> = P x units x resale x (1 - cut) + (1 - P) x {v("flip_unsold_value")}
x liquidation value of the units - deposits - cost (liquidation value: section 11). The
score of a flip is also multiplied by its <b>fill share</b> ({v("flip_fill")}): how often a
flip was still listed at its price when you came to buy it with Broker Buy (last
{v("flip_fill_days")}), as (hits + {v("flip_fill_prior")} x market share) / (tries +
{v("flip_fill_prior")}). A flip needs at least
{v("flip_min_profit")} and a return of {v("flip_min_roi")}.</li>
<li><b>Risk</b>: the past windows of the model are the scenarios; the bad case (CVaR) is
the mean result of the worst {v("flip_cvar_q")} of them. The stake is a fraction
{v("flip_kelly")} of the Kelly bet f = (p g - (1 - p) l) / (g l), capped at
{v("flip_item_share")} of the flip capital ({v("flip_capital")}, 0 = no limit).</li>
<li><b>Score</b> = expected profit per hour of exit, halved when one seller holds more than
{v("flip_concentration")} of the units listed (walls get reset).</li>
<li><p><b>Recent support of the resale price</b> ({v("flip_support")}, Dec 2026): the resale
price comes from the model and the sales of the last weeks, so right after a crash it can
still be the price of before (Earthroot, 18-19 Dec 2026: bought at 37c to post at 1s46c
while the sales of the day were under 1s). A flip is kept only when, in the last W hours
(W = the flip's listing time, {v("flip_horizon")}, unless the window setting, now
{v("flip_support_hours")}, is above 0), buyers took at least {v("flip_support_share")} of the
lot's units at the resale price or above:</p>
{f("units sold at >= resale price in (t - W, t]  >=  share x units of the lot")}
<p>The sales are inferred from the scans (the game confirms none): all the units of an
auction gone before its end with no sign of a cancellation, and the part bought of one
cancelled, expired or still listed (timed when it ended, else when last seen). Listings
never count, so one cheap listing (the bargain the flip buys) neither hides nor fakes the
support. A flip without support is not recommended and not sent to the buy list
automatically; it stays in Flips with the near misses, and Why not and the Recent support
column say which of three cases it is (for the last two with the inferred units bought at
the resale price and the lot): <b>data out of date</b> (the newest scan is older than
{v("flip_support_max_age")} when the statistics are computed, checked first because the
listings may be gone; or, for a flip without support, fewer than {v("flip_support_coverage")}
of the window's hours have a scan, which assumes hourly downloads), <b>too little recent
activity</b> (fewer units bought than the share above of the lot, or fewer than
{v("flip_support_min_sales")} auctions with units bought: too few to judge) or <b>not enough
recent volume at the resale price</b> (enough activity, but not that volume at that price:
after a crash, or in a stable market whose buyers pay less; the median price of the window
is shown). No other resale price is made up. What you add to the buy list yourself and
the crafting reagents are not affected. Measured on the flips the app proposed
in seven statistics runs of 11-19 Dec 2026 (report 44), as a market indicator (the lot's
units inferred bought above the resale price within the next 24 h): on the runs of
11-13 Dec, 23 % of the proposals reached it; the supported ones 77 %, the others 6 %.</p></li>
</ol>
<p><b>Vendor flips</b>: listings cheaper than what a vendor pays, with at least
{v("vendor_min_profit")} profit. <b>Between auction houses</b>: buy here, sell in another
auction house of the same server type; the net there is the 24 h price x (1 - its cut),
times (1 - neutral cut) to move goods between factions, and needs a return of
{v("spread_min_roi")}.</p>
<p><b>Decision column</b> (Buy, Flips): <b>+ Buy</b> when the flip passes every
check above; <b>\u2013 Skip</b> when it fails one (near misses only; Why not says which).
The table shows the columns needed to decide (Simple view); "Pro columns" (page head, a
table header's right-click menu or Settings &gt; Window) also shows the analyst columns:
return, bad case, exit, signal (z), fair value, half-life, stake, sales per hour and
confidence. The numbers are the same in both views.</p>
<p>Flips that pass every check show in Buy, Flips and, after a download, in a Windows
notice when they make at least {v("notify_min_profit")} ({v("notify_flips")}).</p>
<p><b>Automatic flips are locked</b> (report 45 §18, product owner decision of 20 Dec
2026). No automatic flip is sent to Price Broker Forever, whatever the settings below say,
until the phase 2 protections (counters per intent, total spend, capital committed) are built,
merged, checked and accepted and the product owner lifts the lock; merging them does not lift
it. The lock is part of the code (autoflip_lock.py), not a setting: no setting, imported or
old configuration, config.json edit, preset, background or headless run changes it. The
settings are kept with their values and shown disabled with the reason. Prepared for addon lists
the candidates as held back with the lock as reason. Data.lua carries autoFlip.locked, and
Price Broker Forever has its own lock: an automatic entry of an older Data.lua still loaded
cannot be asked for (Ask price) or confirmed; a Data.lua cannot lift it. Flips as an analysis
page, your own buy list (also the flips you add yourself), crafting reagents, the budget picker
and the watchlist are not affected. The rest of this section describes the rules that apply
once the lock is lifted.</p>
<p><b>Buy list: automatic flips</b> (PR B1, Dec 2026). Sending flips to the buy list of
Price Broker Forever by themselves is <b>off by default</b> ({v("flip_auto_buy_list")}), also
for installations where it was on: the setting kept only values that differ from the default,
so an earlier choice cannot be told apart, and the first start of this version turns it off
once and says so. Why: those flips reached the game's Buy tab without showing in the app's
buy list, for every auction house, every confidence and data of any age. Flips is where you
accept a flip (Add to the buy list). What you add yourself and the crafting reagents are
always sent and never blocked by a flip check. Turned on again, a flip is sent only when it
passes every guarantee at once: your own auction house ("My auction house"), confidence A,
clear (flip_ok), recent support of the resale price confirmed (below; with that check off no
flip is sent), market data no older than {v("flip_auto_max_age")} (the auction scan the
statistics run read, section 47, the same age Price Broker shows; unknown: not sent; Price
Broker checks this age again when you click Ask price and Confirm, because a Data.lua stays
loaded until the next /reload: an automatic flip whose data have since grown older, or whose
age it cannot tell, is not bought, review R-02; your own entries and crafting reagents are not
affected; this is the age of the evidence, not the 30 s a game quote may be confirmed), a known
number of units, within
{v("flip_auto_budget")} (most to pay x units of the automatic flips on the list at one time,
highest expected profit first; it caps what is on the list at once, not a daily spend; 0 = none
is sent), no entry of yours for the same auction house + item + suffix (an automatic flip never
widens a limit you set: your entry is sent, the flip is not) and no exclusion. <b>Exclusion</b>:
removing an entry of the buy list means you no longer want that trade, so the automatic flip
of the same auction house + item + suffix (resale intent) is not sent again until you add
the item again yourself ({v("flip_exclude_days")}; 0, the default, = it never ends by
itself; above 0 it ends after that many days). A new statistics run does not end it: new numbers are not a decision of yours.
Crafting reagents are a separate intent and never excluded. <b>Add anyway</b>: adding a flip
that Flips marks Skip is a manual exception; the entry keeps the reason it was skipped in
its note. <b>Prepared for addon</b> (Buy, Buy list) lists exactly what the next export writes
to Data.lua, grouped as added by you, for crafting and automatic flips, and what is held back
with the reason, with the time the app last wrote Data.lua (written is not loaded: the game
reads it at the next /reload).</p>
<p><b>Buy intents and the automatic spending limit</b> (report 45 B2a, Dec 2026, Price
Broker Forever 2.14.0; automatic flips stay locked, so these rules decide
nothing until the product owner lifts the lock). <b>Purchase ids</b>: every purchase gets an id (installation +
number) when you click Confirm, before the game answers; the app stores each id once (a
repeated or reordered import adds nothing; the same id with other content is a conflict, kept
apart and never acknowledged) and tells the addon which ids it holds (buyAck): the addon drops
a purchase row only after that. <b>Buy intents</b>: the units of an entry count per intent
(auction house + item + suffix), not per start time. Editing an entry (price, units, note),
exporting again, /reload, or an entry changing from automatic to yours keeps the intent and
what it bought: 100 authorised and 60 bought leave 40, and 200 after an edit leave 140.
Removing an entry and adding it again is a new intent (a new id). An automatic flip never
widens an intent: neither yours (100 bought of 100 leave 0) nor its own first
recommendation. An automatic intent ends after 7 days of data at most 24 h old without it:
only the time between two valid loads (at most 24 h apart) that both lacked it counts, so
missing data, a failed export, no export or a long gap without valid data never count as it
staying away. Every unit bought on the same item (by automatic intents and by your own
entries, a total that closing an intent never lowers; only a purchase that did not happen,
answered "It did not arrive" or failed in the game, gives units back) is carried into the next automatic intent of that item, over any
number of expiries and however long ago it bought (30, 60, 180 days: product owner decision
of 20 Dec 2026), until B2b can show the position was closed; and the new intent never
authorises more than the one it replaces (an expired automatic intent, or an entry of yours
removed in the app, which then stops authorising anything). So an expiry, time passing or a
larger recommendation never authorises a purchase again. Your own entries and manual
purchases are not limited by it: an entry of yours counts only its own purchases and, when a
flip becomes yours, what that same flip bought; an entry added again after a flip is a new
intent. An entry of before B2a removed and
added again in the app (a newer date added) is a new intent; an intent id once closed never
opens again at 0. <b>Spending limit</b>: automatic flips may spend at most
{v("flip_auto_spend_cap")} in {v("flip_auto_spend_window")} (1 = the last 24 h, 7 = the last
7 days, rolling) on the account and region: every character, auction house, session,
installation and export counts, and no reset, session or export starts it again. Each purchase counts once (a
union by id and time of Confirm of the purchases the app holds and those the addon has not
exported yet; the higher total when both hold it), the purchase waiting for the game's answer
counts by its id with the most it may still cost, and the purchase being decided, not open
yet, is added once by the most it may cost (budget 20g, 10g spent, a 10g purchase: confirmed
once, 0g left). The addon never gives an id the app already holds (a restored or copied
SavedVariables file sets its counter back); the same id imported with another content or
time is a conflict: never acknowledged, and automatic purchases pause until you confirm in
Prepared for addon that you checked it. What is left is
never negative and never widened by a new export. Price Broker checks it at Ask price and
again at Confirm. A shorter window set in the app frees nothing at once: the app records the
change and sends the longer window with each export until it has passed since the change (a
new or restored SavedVariables file keeps it), and an export without the limit (an older app,
an export error) never counts as a change of the window; a game clock behind the newest
purchase pauses automatic purchases. Your own entries and crafting reagents never use the limit. <b>One
installation</b>: two installations see each other's purchases only after an import and an
export, so together they could spend twice the limit; automatic purchases are made only on
the installation chosen in Buy, Buy list, Prepared for addon (none by default), and automatic
purchases from two installations in one window pause them. A WTF folder copied to another
computer keeps the same installation id: the limit holds only if one of them buys
automatically. <b>Gold incident</b>: on the installation allowed to buy automatically with a
limit above 0, gold that left a character without a record at login or /reload (the game may
have closed before saving a purchase; at least 1g, whatever the character holds; a purchase
of the same character still open explains its own total) pauses automatic purchases until the
window has passed or you confirm in Prepared for addon that it was no automatic purchase;
logging in again does not start it again, and a later gap adds to it, needs its own
confirmation and reserves for a whole window from that gap (the pause shows that date). The
app keeps every open incident it imported, each by its start, and sends them back with
every export, so a SavedVariables file restored after the app imported it does not end it, a
new gap after such a restore reserves beside it (it never hides it) and each incident counts
once; one already confirmed never reserves again. An incident the app never imported (the file
was restored before any import) is lost with that file. <b>What the limit does not guarantee</b> (report 45, third review): it is strict on
the one installation allowed to buy automatically, with one app and one database, as long as
the app imports every session before any SavedVariables file is restored. It can be exceeded,
by up to one limit per event, when the game closes without saving after an automatic
purchase and gold also came in during that session (the net gold at the next login does not
drop, so no incident opens), when a SavedVariables file is restored with automatic purchases
the app never imported, when two computers each run their own app and database (they never
see each other's purchases), or when the computer clock is moved forward (the rolling window
slides). Automatic flips stay locked (report 45 §18) until B2b and the product owner's
decision.
<b>Audit</b>: every change of the installation, the limit or the window, every confirmed
incident and every checked conflict is written to an audit log with the value before and
after; a change that makes more buying possible (a higher limit or, with a limit, a shorter
window in Settings, an installation
chosen, an incident or conflict confirmed, or "It did not arrive" answered in the game for an
automatic purchase, which frees what it reserved) asks for a confirmation that shows both; the
game's answer is imported to the same log. A limit changed outside Settings is audited when
the app starts. History
is never deleted. Your buy list shows the units bought for each entry and those of the same
item bought in the 30 days before it was added.</p>
<p><b>Buying in the game</b> (Broker Buy tab, Price Broker Forever 1.5.0): the buy list (the
items you add with Add to the buy list, craft reagents and, only when turned on, automatic
flips) reaches the addon with the
price data after a download and a moment after every change you make (section 48); type /reload
in the game to load it. Choosing an item searches
the auction house by item ID; when that finds nothing (gear with a random suffix such as
"of the Bandit" has other item keys) the item is looked up by name and each variant listed
is searched, keeping the listings whose name has the entry's suffix. Each step waits at most
4 s (by ID) or 8 s (by name), then says "not listed" or "no answer" instead of searching
forever. Stackable goods: Buy asks the game for the price of the units and Confirm buys them
only if that price is at most the limit. From Price Broker Forever 2.4.1 (Phase 0 safety):
Buy refuses more units than are listed at or under the limit in the search and more than
the entry still wants; the game's price is refused when its total is over limit x units or
over what the same units cost in the search (cheaper units gone); a new price after the
first must be confirmed again, and a price older than 30 s is not confirmed. What these
checks guarantee: the total paid is at most limit x units and at most what the cheapest
units at or under the limit cost in the search. The game gives only a unit price (an
average) and a total, not the price of each unit, so a single unit above the limit cannot
be ruled out when cheaper units appeared at the same moment as others were bought; the
average paid then still stays at or under the limit. Every entry with units (flips and your
buy list too, not only craft materials) counts what was bought since it was added (flips:
since the addon first saw them) in a counter of its own (2.4.1), not in the purchase log,
which keeps only the last 500 purchases: an entry never gets its units back when old
purchases leave the log. A new counter starts from the purchases of the entry still in the
log (what was bought with 2.4.0 or before; flips, which had no start time in 2.4.0, start at
their oldest logged purchase); purchases that had already left the log cannot be found
again. Adding an item that is already on your buy list ("Add to the buy list..." or the
budget picker again, for instance with a new max price) changes that entry and keeps the date
it was added, so the units already bought stay counted: 100 authorised and 60 bought leave 40
after the change, and 100 bought leave 0. To start a new count, remove the entry first and add
it again: an entry removed and added again starts a new count (report 45 D-resave; since
B2a per buy intent, above). Units count when the purchase
is sent and are given back only when the game says it failed. Only one purchase is open at a
time, because the game's answers do not say which purchase they are about: its answer goes
to it even if you choose another item, click Refresh or Cancel, or close the auction house
meanwhile. Cancel while buying only asks the game to stop. With no answer in 60 s, or when
the Blizzard tabs or another addon buy, post or cancel meanwhile, the outcome is UNKNOWN: the
units stay counted, Buy stays off (also after /reload) until a late answer comes (only when
nothing else was sent) or you check your bags and mail and type /pbf buy bought or /pbf buy
failed. After resolving one by hand, type /reload before the next purchase. What stays
uncertain: an answer of the game that arrives after you resolved the purchase (or after a
/reload) is not attributed to it, so if you said "failed" and the game later bought the units
(or the reverse), the counter and the log are off by that purchase until you correct the entry
in the app. /pbf trace shows the last
purchase steps and /pbf mark &lt;test&gt; writes a marker for manual tests. Other items: Buy picks the cheapest listing at or
under the limit (not yours, not more units than still wanted) and Confirm buys it out. From
1.7.0 the list is split into Your buy list, Craft materials and Flips found by the app, and
the selected item shows what the app knows: cheapest listing and units listed at the last
download, usual sale price (P50), floor, maximum, the 2 / 8 / 24 h prices, sales per hour,
confidence, the most to pay, the target resale price and the profit per unit after the cut
(resale x (1 - cut) - most to pay). An entry you added yourself stays on the list until you
remove it, also after its cheap listing is gone: the addon then says "not listed". Portfolio,
Buy list shows for every entry whether it is for sale now (at the last download: listed at or
under the most to pay, listed only above it, or not listed) and removes entries one by one,
the ticked ones, the ones not listed, or all of them.</p>
<p><b>Selling a flip in the game</b> (Price Broker tab, Price Broker Forever 1.6.0 or newer): every buy
list entry carries the resale price of its flip (Resell at: the price that sells the lot
within {v("flip_horizon")} with the target chance, step 3). The addon keeps it with each
purchase made in Broker Buy, for 14 days, and offers it when you post the item. That price
is the flip's <b>original target</b>: a reference of the investment, not by itself the
price to post at now (report 45, decision 12, Dec 2026). The app sends with every item the
evidence of the recent support check above (its state, the resale price it checked and the
newest scan it read; no statistics are made in the game). The price mode Flip uses the
original target only when that check is "supported", at the target's price or above, and
its newest scan is at most {v("flip_target_max_age")} old:</p>
{f("Flip mode posts at the original target only if:  state = supported,  checked price >= target,  max age >= now - scan")}
<p>Otherwise it suggests the current recommendation (the Smart price, with the floor, the
Wait and the crafting cost as for any item) and the reason says that the original target
was not used and why: <b>not selling recently</b> (the check found not enough volume or
activity at that price) or <b>cannot be checked</b> (no check for the item, e.g. it is no
longer a flip candidate, the check is off or the app is older; the app's data were out of
date; or the evidence is older than the limit). The same applies to the resale price of
the buy list. The Sell tab shows "Original target of the flip" (green only while it still
sells) and My history lists it as a reference. The Flip price button still fills it in:
your choice, recorded in the decision journal (section 28) as USER_FLIP_TARGET. The Smart,
App and Undercut prices stay available for the same item. Limit: the check was made for the
app's own lot of the flip; a lot of yours bigger than that is not checked again.</p>
<p><b>Checking live market</b> (review R-01, Dec 2026): when the original target is not used
(not selling recently or cannot be checked), the price comes from the live auctions (the
cheapest auction, the floor, Wait). Until the auction house search of the item answers, the
app's price alone could be close to the target just set aside (Earthroot: target 146c, app
price 145c, cheapest auction 50c, so Wait). So, in the Flip, Smart and Undercut price modes, for an
item with an original target that is not supported, the Sell tab offers <b>no automatic
price</b> while the search runs: it says "Checking live market...", the price box stays empty
and Post cannot be clicked without a price. When the search answers, the definitive
recommendation is shown. With no answer within 20 seconds it says that the live market could
not be checked (click Refresh to ask again); a late answer is still used. A price you type,
or the Flip price button, stays your choice and a late answer never overwrites it; the
decision journal records the open check as SEARCH_INCOMPLETE with FLIP_TARGET_UNSUPPORTED.
Items without an original target, a supported target, and the App mode (your explicit choice
of the app's price without reading the auction house) are not affected.</p>
<p><b>Broker Buy budget</b> (Price Broker Forever 2.0.0): the gold typed in the budget picker
(Buy, Flips) goes to the addon with the buy list. The Broker Buy header shows the budget left today
(budget minus what Broker Buy bought since midnight, game time of your computer) and the
profit expected from what is still to buy (units left x (resale x (1 - cut) - most to pay),
entries with a resale price only). After Confirm the next item of the list opens by itself.</p>
<p><b>Budget picker</b> (Buy, Flips, under the list): you type the gold to spend and
the flip time (2, 8 or 24 hours, or any) and it picks the flips of the list above that make
the most of that gold; they are highlighted in the list and can be sent to the buy list.</p>
<ol>
<li><b>Candidates</b>: flips of the list shown (its Confidence boxes apply) with a chance to
sell of at least {v("budget_min_prob")}, an expected exit time (Exit (h)) within the flip time
chosen and, with "only flips that pass every check" ({v("budget_only_clear")}), no near
miss.</li>
<li><b>Value</b> of a flip = net profit x (chance to sell) ^ {v("budget_prob_weight")}. The
net profit is already an expected value (step 4 above); the weight makes a sure flip win over
a risky one with the same profit (0 = profit only). Then it loses
{v("budget_risk_weight")} x the loss of its bad case (CVaR, when negative, in proportion to
the units picked), so of two flips with the same expected profit the one that can lose less
comes first.</li>
<li><b>Limit per flip</b>: {v("budget_item_share")} of the budget. A flip that costs more is
bought in part ({v("budget_allow_partial")}): units = limit / Pay at most (rounded down),
cost = units x Pay at most, profit = flip profit x units / flip units. The cheapest units
of a flip are its best ones, so this does not overstate the profit.</li>
<li><b>Selection</b>: the set with the highest total value whose total cost fits the budget
(0/1 knapsack solved by dynamic programming, the budget cut into 2,000 steps and costs
rounded up so the budget is never exceeded). Gold left is filled with the remaining flips by
value per gold: whole flips first, then a part of the best one that did not fit.</li>
<li><b>Few flips</b>: many small flips are a lot of buying and posting. Of the selections
that keep at least 100 % - {v("budget_few_items")} of that best total value, the one with the
fewest flips is taken (0 % = off). Every flip taken pays a fixed penalty P in the knapsack
(value - P), so one big flip beats several small ones that add up to a little more; P is
raised by bisection (10 steps) while the selection still keeps the value needed. Flips worth
less than P are left out, also when filling the gold left.</li>
</ol>
<p><b>My flips</b> (Results, My flips): the flips you really tried and how they ended.
A flip is a real purchase (Broker Buy tab, typed by hand or recorded from Buy, Flips;
{v("myflip_only_planned")} = only purchases with a planned resale price). Purchases of the
same item by the same character within {v("myflip_group_minutes")} of each other are one
flip. Its units are followed first in, first out with the mailbox results of the item after
the purchase: a sale takes units of the oldest open flip and brings its money after the cut
(per unit); an expired or cancelled auction charges its lost deposit to the oldest open
flip (expired ones are counted). The game's expired and cancelled mails do not carry the
deposit: it is taken from the post that came back (Price Broker posts: same character and
item, expiry at post time + listing time), in proportion to the units that came back; with no
such post, the median deposit per unit of that item's posts. Purchases from the Crafting section of the Broker Buy list
are not flips and are left out; the Bought from column says the section (Flips, Buy list,
or Not recorded for purchases imported before the app kept it, section 27).</p>
{f("result (Profit / loss) = sales after the cut - cost - lost deposits\n"
   "return = result / cost\n"
   "stock value = liquidation value of the units left x unsold value\n"
   "if stock sells = result + stock value")}
<ul>
<li><b>Succeeded</b>: every unit sold and return above {v("myflip_min_roi")}.</li>
<li><b>Sold at a loss</b>: every unit sold, return at or below it.</li>
<li><b>Unsold (failed)</b>: units left {v("myflip_fail_days")} after the purchase, or after
{v("myflip_max_expiries")} expired auctions (0 = only the days count). Its result is the money
really in and out (a negative one while the units are not sold); the units left are shown
apart as stock value, at {v("myflip_unsold_value")} of their liquidation value (section 11). When an item
has several modifiers, each modifier is followed apart.</li>
<li><b>Pending</b>: anything else; not counted in the money and the rates.</li>
</ul>
<p>Summary over the flips bought in the last {v("myflip_history_days")} (0 = all): flips
tried, succeeded, failed (at a loss + unsold), money won (sum of the positive results),
money lost (sum of the negative ones), success rate = succeeded / closed flips and
profitability = (won + lost) / cost of the closed flips. Units you already held before the
purchase (farmed) are not told apart from the bought ones: the first sales after a purchase
count for the flip.</p>
"""),
        ("advice", "9. Advice on my auctions", f"""
<p>For each of your auctions listed now: <b>repost lower</b> when its chance to sell before
it ends is low and posting again at the suggested price pays more after the deposit:</p>
{f("gain of a repost = p_new q (1 - cut) P_new - (1 - P_new) deposit q")}
<p><b>Priced low</b> when it is under {v("cheap_factor")} of the 24 h price. An auction that
ends within {v("ending_hours")} is left to run (cancelling it loses the deposit). The data is
<b>old</b> after {v("stale_minutes")}: the status bar and the Today page then warn that the
prices may be out of date.</p>
<p>The advice is the <b>Decision</b> column, with an icon so it does not rest on colour alone:
\u2713 Keep, ! Repost lower, \u2193 Priced low, \u2016 Wait, \u21bb Let it expire, then repost,
? Not enough data. The Simple view shows the columns needed to act (price, cheapest of others,
suggested price, chance in 24 h, when to sell); "Pro columns" adds the rest (time left,
chance in the time left, units cheaper, unsold in a row, usual price, expected gold, if
reposted, seen in).</p>
<p><b>Today</b> lists what to do in one order: your auctions to fix (repost lower, priced
low, let it expire then repost; Wait and Keep are left out), then the price alerts that
fired, then the items in your bags (expected gold = their worth after the cut, as in
Portfolio) and the flips that pass every check (expected gold = net profit), most gold
first. The <b>item sheet</b> says the same in one line: sell at the recommended price with
its chance within 8 h, or wait (the timing advice of section 13, or the reason no price is
worth posting), and whether buying now is a flip.</p>
<p><b>Which auctions are listed.</b> Your auctions come from the in-game scans (the game
names the seller only there) and are then followed in every API download. An auction posted
with Price Broker after the latest in-game scan of its faction's auction house is listed
from Price Broker's post log ("Seen in: your post"), with the time left counted from the
post (2, 8 or 24 h), until a scan sees it; when the post carries the game's auction id and
the API saw that auction end, it moves to Ended lately. The game writes the addons' files
only on /reload or logout, so a post or a scan reaches the app only after one of them.</p>
<p><b>Selling results</b> (My auctions, Selling results): what your posts made with Price
Broker Forever earned and what the auction house kept. At every post the addon (1.8.0 or
newer) records the cheapest unit price of the other sellers at that moment (your own
auctions left out; only when the tab's search of the item had answered). Each post is paired
with the mailbox results of the same character and item, in time order and by units (a
commodity stack can sell in several parts): a sale takes units of the oldest open post at
the same unit price (within {v("sellres_price_tolerance")}, or 1 copper), an expired or
cancelled auction takes units of the oldest open post; a mail counts for a post until its
listing time plus {v("sellres_slack_hours")}.</p>
{f("deposit recovered = deposit x units sold / units posted   (returned with the sale)\n"
   "deposit lost      = deposit x units back / units posted   (expired or cancelled)\n"
   "cut               = cut of the sale mails (gross x cut rate when unknown)\n"
   "net               = gross - cut - deposit lost\n"
   "kept by the auction house = cut + deposits lost\n"
   "baseline          = cheapest other auction at the post x (1 - undercut)\n"
   "extra margin      = (your unit price - baseline) x units sold x (1 - cut rate)")}
<p>The undercut is {v("sellres_baseline_undercut")} (the price you would have used without
the app; 0 = matching the cheapest). The extra margin is the gold the app's prices brought
over selling at the cheapest auction; it is negative when you sold under it (undercutting).
It counts only sales whose post knew the cheapest other auction; posts with no other seller
(or made before the auction list had loaded) are "nothing to compare with". The extra margin
does not charge the deposits lost on dearer auctions that came back unsold: they are shown
apart. Posts of the last {v("sellres_days")} (0 = all) are counted; units still listed or
whose mail has not been read yet are pending.</p>
"""),
        ("patterns", "10. Patterns and events (12.8)", f"""
<p>The hour of day and weekday effects on price and demand are shown only when they are
large: a price effect of at least {v("price_effect")} or a demand effect of at least
{v("demand_effect")}, with at least {v("min_days_hours")} days of data for hours and
{v("min_days_weekdays")} for weekdays. Events (patches, phases) are marked on the charts
and can be left out of the flip statistics.</p>
"""),
        ("portfolio", "11. Portfolio and profit (12.14)", """
<ul>
<li><b>Holdings</b>: what your characters carry (bags, bank and mail, saved by Price Broker
Forever), valued at their <b>liquidation value</b>: the units a usual day of sales takes in
LIQ_DAYS days (Price algorithm tab) at the 24 h price, the units beyond at a share of the
floor price, all after the cut. Many units of a slow item are not worth units x price.
The same value plus your gold (saved by Price Broker Forever) is the flip capital when the
capital setting is 0 and "Capital 0 = my gold and holdings" is on.
In Sell, In your bags, the Character list shows one character's holdings only (the
Characters column says who holds each item); the worth cards then count that character.
Its cost uses the purchases of all characters (newest first), as purchases are not split
by character. The flip capital always counts every character.</li>
<li><b>Cost</b>: your purchases (the Buy tab of Price Broker Forever, typed by hand, or
recorded from Buy, Flips) matched first in, first out with the units sold. Units with no
purchase (farmed, crafted) have no cost, so their profit is not shown.</li>
<li><b>Profit by item</b> = sales after the cut - FIFO cost of the units sold; return =
profit / cost.</li>
<li><b>Cash flow by day</b> = sales after the cut - deposits lost on expired and cancelled
auctions - purchases.</li>
<li><b>Paper trades</b>: a flip followed without spending gold. It closes after the flip's
listing time (at most 48 h): counted as sold when the market really bought at least that
many units at the resale price or more in that time, else valued at the lowest price
then.</li>
<li><b>While the accounting fix is not finished</b> (ECO-01, both windows): the cost of the
units, and everything built on it, may be wrong. The cards "Profit made" (net realised
profit) and "Not yet made" (holdings worth minus their cost, capital at cost) are hidden, and
so are "Money won / lost" and "Profitability" of My flips. Profit by item, Holdings (In your
bags / Inventory) and My flips keep their Cost, Profit, Return and Not yet made columns
under a warning band. The Cash flow card stays: gold in minus gold out, it does not use the
cost (the stock you still hold is not valued, so buying lowers it). On Today the card
"Made in 7 days" is shown as "Cash flow, 7 d" for the same reason. Nothing is computed
differently: only what is shown changes.</li>
</ul>
"""),
        ("crafting", "12. Crafting", f"""
<p><b>Where the data comes from.</b> The Price Broker Forever addon records, in the game,
every recipe of each profession window you open (learned or not; each profession of each
character is read once per game session, and again on demand with /pbf crafting), its required reagents and
how many items it makes, which of your characters learned it, the prices of the vendors you
talk to and the details of the items (vendor sell price, quality, item level, class, bind
type). The app imports them with the rest of the addon's file. "Download recipes from
Battle.net" (Settings, Battle.net API) also reads every profession's recipes from the Battle.net
Profession API when it offers them for WoW: Forever; a recipe seen in the game is never
replaced by the API's. The game names a recipe by its spell id and Battle.net by a recipe id of
its own, so one recipe can arrive twice: recipes of the same profession with the same name and
crafted item are one recipe, and only one copy is kept (the one a character knows, else the
game's, else the lowest id; two game copies are merged only when their reagents match too, so
ranks of a recipe stay apart). A copy on your craft list moves to the kept one. Disenchanting tables and a
list of vendor prices are read from your own TradeSkillMaster install (Settings, Price Broker
Forever addon, TradeSkillMaster folder); nothing of TradeSkillMaster is copied or shipped. Vendor prices
seen in the game win over TradeSkillMaster's.</p>
<p><b>Material cost</b> of N crafts, for each reagent r needed q<sub>r</sub> times per
craft:</p>
{f("need = N q_r\ncost_r = vendor price x need   (a vendor sells it and it is cheaper)\n"
   "       = sum of the cheapest listed units, walked unit by unit up to need\n"
   "cost = sum over reagents of cost_r")}
<p>Vendor reagents: {v("craft_use_vendor")}. The order book is the open auctions of the
latest download of every auction house of the market. When the book has fewer units than
needed, the missing ones are priced at the item's sell price; a reagent with no price at all
leaves the profit empty.</p>
<p><b>Value</b> of what one craft makes (u = average units made):</p>
{f("AH         = u x (price that sells within H hours x (1 - cut) - (1 - P) x deposit)\n"
   "vendor     = u x what a vendor pays\n"
   "disenchant = u x sum over materials (average units given x material price x (1 - cut))\n"
   "best use   = the highest of the three\n"
   "profit     = best use - material cost,   margin = profit / material cost")}
<p>H = {v("craft_sell_hours")} (the usual sale price P50, then the lowest price listed now,
when the item has no such price). The auction house keeps the deposit only when the auction
does not sell, which happens with chance 1 - P, P = {v("sell_target")} (the chance the
price is set for). The deposit of one unit for the listing time that covers H hours is the
one you really paid when you posted the item with Price Broker Forever (median per unit and
hour), else {v("craft_deposit_rate")} of its vendor sell price per 12 hours. Items bound on pickup have no AH value. An item can be
disenchanted when it is armor, a weapon or a profession item of quality uncommon to epic,
not a shirt or a tabard and not in TradeSkillMaster's list of exceptions; the average
units come from its table for its class, quality and item level. Disenchanting counts as a
use: {v("craft_count_disenchant")}.</p>
<p><b>The order book of what you make.</b> The units of the crafted item listed now at or
below the price used (c, column "Listed at or below") sell before yours. With the usual
pace s units per hour:</p>
{f("sells in (days) = (c + units you make) / (24 s)")}
<p>Best batch (section 16, point 10) gives your units only the sales left after them:
{v("craft_output_book")}.</p>
<p><b>Only profitable</b> (a choice on the page): "Profit in gold" shows the recipes whose
profit per craft is more than 0 and at least {v("craft_min_profit")}; "Margin %" those whose
margin is at least {v("craft_min_margin")}; "Profit at 80 % chance" those whose profit at the
confidence of section 20 is above 0 and at least {v("craft_min_profit")}. Both use the profit after the cut and the
deposit. The page also filters by material cost per craft (from / to) and by a minimum
profit per craft typed there; empty means no limit.</p>
<p><b>Known and unknown recipes.</b> The page filters by profession and by "Known": known
and unknown, known by any of your characters, by none of them, or by one character.</p>
<p><b>How to learn an unknown recipe</b> (column "Learn from"): (1) at a trainer, when Price
Broker Forever saw it there (it records every recipe a profession trainer offers when you
talk to one, by name, with its cost and required skill); (2) with a recipe item: an item
whose name is a prefix and the recipe ("Pattern: Brown Linen Vest"; Recipe = Alchemy or
Cooking, Pattern = Tailoring or Leatherworking, Plans = Blacksmithing, Formula =
Enchanting, Schematic = Engineering, Design = Jewelcrafting, Manual = First Aid, Technique
= Inscription). A recipe item is <i>sold on the AH</i> when the downloads have seen it in
auctions or it is not bound on pickup, and is priced at its cheapest auction now when one is
listed; it is <i>soulbound</i> when it binds on pickup (drop, quest, reputation: it cannot be
bought). The binding comes from the game (Price Broker Forever) or from Battle.net ("Download
recipes from Battle.net" also reads every recipe item, with its binding); a recipe item whose
binding is not known yet is shown as such. (3) Otherwise a trainer recipe when no item
teaches it: {v("craft_trainer_if_no_item")}. Learn cost is the
trainer's price or the cheapest recipe auction, and</p>
{f("pays back after = learn cost / profit per craft   (crafts, rounded up)")}
<p>The "Known" filter also offers the unknown recipes learnt at a trainer, with a recipe
sold on the auction house, with a recipe listed there now, and with a soulbound recipe.</p>
<p><b>Never sell a craft below its cost</b> (Price Broker Forever, {v("craft_floor")}).
The addon sees every craft you make (the game's crafting result: item and units made,
multicraft included) and records its cost from the recipe's reagents, each priced at:</p>
{f("price of a reagent = average price you paid for it in Broker Buy in the last B days\n"
   "                   = else its material price now (the app, below)\n"
   "                   = else the vendor price seen in the game\n"
   "cost per unit      = sum over reagents (price x quantity) / units made")}
<p>B = {v("craft_floor_buy_days")}. Reagents you farmed count at their market price: what
you could have sold them for. The recorded cost of an item is the average per unit of your
crafts of the last {v("craft_floor_days")}, of every character (so it still holds after you
mail the item to another one); use it: {v("craft_floor_recorded")}. An item with no
recorded craft (made before, or given to you) uses today's material cost: the cheapest
recipe one of your characters knows, each reagent at the vendor price or the cheapest units
of the order book of your auction house for one craft, divided by the average units made;
use it: {v("craft_floor_current")}. A craft with a reagent of unknown price is not
recorded. Then:</p>
{f("crafting floor = (cost x (1 + margin) + deposit of one unit) / (1 - cut)")}
<p>margin = {v("craft_floor_margin")}; deposit included: {v("craft_floor_deposit")} (the
deposit the game asks for one unit and the auction duration chosen); cut = the auction
house cut of the market. The floor is checked after every other rule of the suggested price
(every price mode, flips too). When the suggested price is lower, it is raised to the floor;
but when the floor is above the cheapest other auction, Price Broker suggests Wait (no price)
instead: {v("craft_floor_wait")}. You can always type a price yourself. What you paid is
already spent: if the market stays below your cost for good, waiting can cost more than
selling.</p>
<p>The item card of the Price Broker tab shows it (since 1.19.0): <i>Craft cost (when crafted)</i>
or <i>Craft cost (today's mats)</i>, per unit, and <i>Break-even (+ AH costs)</i>, the crafting
floor above. When the break-even is above the app's floor, the Floor line shows it in orange
as <i>Floor (your craft cost)</i>. Items with no crafting cost show neither line.</p>
<p><b>The craft list and the buy list.</b> The reagents of every recipe of the craft list
are added up per market; what your characters hold (bags, bank, mail) is subtracted:
{v("craft_subtract_held")}. Reagents cheaper at a vendor go to a vendor list: the addon
names them when you talk to a vendor that sells them. The others go to the Broker Buy tab
with the units to buy and a price limit:</p>
{f("limit = price of the last unit needed in the book x (1 + slack)\n"
   "      = at most usual price x (1 + cap)          (section 20)")}
<p>slack = {v("craft_buy_slack")}; cap = {v("craft_risk_cap")}, used: {v("craft_risk_cap_buy")}
(only for reagents with enough days of prices; column "Limit" says "Capped at usual"). Broker Buy counts what you buy from the moment the craft
list last changed and shows the units still to buy. Several recipes can be added at once
(Ctrl / Shift + click), each with the number typed or its best batch. "Buy list for" picks
the characters whose Broker Buy tab shows these reagents (none ticked = every character);
the others see a line about them when the addon loads.</p>
"""),
        ("selltiming", "13. Auction duration and when to sell", f"""
<p>Next to its 2 / 8 / 24 h prices every item gets three answers (selltiming.py). They are
computed in the statistics run for every auction house, shown on the item sheet (Verdict
and Sell tab) and sent to Price Broker Forever.</p>
<p><b>13.1 Duration.</b> For a price p each listing time L of the game (2, 8 or 24 h) is a
cycle repeated until the stack sells. With P_L = the chance to sell within L at p (section
3, after calibration):</p>
{f("E_L = (1 - P_L) / P_L                 expected re-posts" + chr(10) +
   "C_L = E_L x (d x L + c x p)            expected cost per unit" + chr(10) +
   "L*  = the shortest L with C_L <= min C + t x p")}
<p>d = deposit per unit and listing hour (what you paid with Price Broker, else your mailbox
deposits, else {v("craft_deposit_rate")} of the vendor price per 12 h); the game gives the
deposit back with a sale, so it is lost only when the auction expires. c =
{v("repost_cost")} (collecting and posting again, and the risk of a stale price), t =
{v("duration_tie")}. A longer listing always sells more often at the same price, so a
shorter one is chosen only when it costs about the same: the price stays fresh.</p>
<p>In Price Broker Forever the duration of a post comes from Settings > Duration (Auto = L*
above, or a fixed 2, 8 or 24 h for every post). Since 2.9.0 the duration button in the post box
(next to Flip price) changes it for one post only: a click goes to the next duration, a
right-click goes back to the Settings one, and choosing another item starts again from the
Settings one. The deposit, the totals line ("your choice") and which chances hold follow the
duration chosen; the decision journal records it as USER_DURATION when it differs from the
recommendation.</p>
<p><b>13.2 Sell now or wait.</b> ({v("timing_on")}) For the price that sells within
{v("timing_horizon")}: the search of section 3 is run again as if the auction were posted
later today, every {v("slot_step")}, with past windows that start at that hour of the day
(busy hours bring more buyers and more sellers; both are counted) and the order book of now.
For the next {v("max_wait_days")} the change of the daily lowest price is expected from:</p>
{f("return to its usual level:  g x (1 - 0.5^(24 d / half-life))   g = -ln(1 + now vs usual)" + chr(10) +
   "or, without a half-life:     s x ln(1 + trend 7 d) x d / 7" + chr(10) +
   "plus the weekday effect:     w(day then) - w(today)")}
<p>s = {v("trend_trust")}; the half-life of the gaps comes from the fair value (section 8). A
weekday effect w is the median of the daily price against the 7 days around it; it counts
when at least {v("weekday_weeks")} weeks have it, {v("weekday_agree")} of them agree on its
sign and it is at least {v("weekday_min")}. Each option is worth</p>
{f("gain(t) = ln(p_t / p_now) - k x t / 24 h")}
<p>with k = {v("wait_cost_day")} (gold tied up, the market may move). Waiting is advised when
the best gain is at least {v("wait_min_gain")}; then the app gives the hour (or day) and the
expected price. When nothing sells above the min price now, the wait shown is the time for
buyers to take the units listed under it (units / sales per hour, at least 1 h and at most
{v("queue_max_h")}; the sales per hour are the smoothed rate, else a usual day of sales / 24).
<b>Every Wait has a time</b>: when it cannot be counted (no sales rate, or nothing listed
under the min price) the advice is to wait {v("queue_recheck_h")} and check again.</p>
<p><b>Wait in the game</b> (Price Broker Forever 2.1.0): every WAIT says how long and until
when. When the floor (or your crafting cost + AH costs) is above the cheapest auction, Price
Broker counts the other sellers' units listed under it in the live search and divides them
by the sales per hour (the same rate as above): "Wait about 3 h, until 14:00: 9,000 units
are listed under 47c, buyers take about 3,000 an hour". Without live auctions it uses the
app's time; when neither is known, it waits {v("queue_recheck_h")}. When the live search is done and nobody else lists the item, or nothing is listed under the min price any more, the app's "too many units under the min price" wait turns into Sell now (2.10.1). A wait is shown at most
{v("queue_max_h")} long ("more than ..."). The bag list shows the same price the Price Broker
tab fills in first: the app's price for "Sell within" (or the recommended price), orange when
the app advises to wait, grey when the app has only the usual sale price (no price sells in
time above the floor).</p>
<p><b>Reserve price</b> (the sell floor of section 3): the lowest price worth posting at now,
what keeping the item is worth. With price_now = the market floor of the moment (1 copper
under the cheapest competing listing) and the weekday pattern above,</p>
{f("reserve = max over d = 0 .. D of  price_now x exp(day effect(d) - c x d)")}
<p>D = {v("reserve_days")}, c = {v("reserve_carry_day")} a day. A price under it waits:
selling now would give less than waiting a few days is expected to bring. The day effect
includes the return to the usual level; with "usual level from the sales"
({v("reserve_sales_anchor")}) that level is the fair value of the sales, not the usual
cheapest listing (a lone dear listing held for days is not a price buyers pay). The reserve
is then capped:</p>
{f("reserve = min(reserve, max(sales percentile q, price_now))")}
<p>q = {v("reserve_cap_q")} (0 = no cap). Without these two limits the floor reached several
times every sale (real data, December 2026: Scroll of Spirit III floor 16.4s against sales
around 2.4s), and Price Broker's "Never below floor" posted at it, so those auctions sold
almost never and pulled the promised chance down.</p>
<p><b>13.3 Your unsold auctions.</b> From the mailbox results of the last
{v("unsold_days")} (the scanner addon reads sold, expired and cancelled mails), per item:
how many sold, expired and were cancelled, and how many came back unsold in a row since the
last sale. From {v("stuck_after")} in a row the advice is to sell now at the 2 h price
instead of waiting again. These results also correct the chances of the item (section
5).</p>
"""),
        ("timing", "14. When the numbers are updated (background work)", f"""
<p>Three jobs run side by side, each in its own process, so none waits for another and the
window never waits for them:</p>
<ul>
<li><b>Download</b> (every few minutes, General settings): downloads every selected auction
house to a temporary file first, and only then saves the new scans to the database, all
houses in one transaction (all or nothing). It computes nothing: the hours it saved are
marked as waiting for the statistics, in the same transaction.</li>
<li><b>Statistics</b> (as soon as a download is saved, at least
{v("stats_min_gap_minutes")} minutes apart): combines the waiting hours by market, brings the daily
sums up to date and then computes every statistic of sections 2 to 10 <b>aside</b>: from one
consistent picture of the database, into a scratch copy of the statistics tables. When it
is complete, the copy replaces the statistics at once. Until then every page shows the
previous statistics; it never shows half of each. Downloads saved while it computes are
computed in the next run, which starts right after. Stopped half way, nothing is
changed.</li>
<li><b>Addon import</b> (every {v("addon_check_minutes")} minutes and after each saved download):
reads the in-game scanner and Price Broker files and matches the in-game scans with the
API data. When it finds new results of your own auctions (Price Broker posts, mailbox
sales and expiries), the statistics run again at once, so the calibration of section 10
learns from them without waiting for the next download (recalibrate after new sales of
yours: {v("recalibrate_on_own_results")}).</li>
</ul>
<p>A realm house without a new scan since the last statistics run, and whose daily sums did
not change, is not read again: what was read of it last time is kept in data/work/house-cache
(keep unchanged realm houses: {v("house_cache")}). The numbers are the same; only the reading is
skipped. A changed setting reads every house again.</p>
<p><b>Statistics without reading the whole auctions table.</b> The usual stack of an item
(the median start quantity of its auctions first seen in the last 14 days, counted from the
start of that day) is added up per day and stack size as new auctions arrive (kpi_stacks),
so a run reads only the new auctions. The cancellation check of auctions stored before the
checks existed runs once; downloads check every auction when it ends. The re-post check of
12.4 starts from the few auctions whose seller is known (in-game scans), and the order book
and the comparison of each download with the previous one read only the auctions still
listed.</p>
<p><b>Fast item reads.</b> The questions about one item (its posted stacks, the auctions
ahead of one of yours, whether an auction of yours is still listed, your past sales and the
survival by price band) always read the item through the item index of the auctions table
(ix_auctions_item, or ix_auctions_open_item for the auctions still listed). Left to choose,
SQLite read every auction of the auction house for each of them: minutes per item on a
large database. My auctions computes only what its advice needs for each item (the prices,
the book and when to sell), not the survival table, price history, patterns and other
markets of the item sheet. The database journal files (history.db-wal, stats.db-wal,
addon.db-wal) are cut back to 64 MB once their changes are written to the database. My auctions reads only the
in-game scan rows that carry a seller (a small index of those rows), not every row of the
last scans.</p>
<p><b>Past windows from running totals.</b> The units bought, the hours with a scan and the
units posted below each price step are added up hour by hour once per item; any past window
(13.1) is then the difference of two totals instead of a sum over its hours. The totals are
shared by the model of now, the 7 models shifted to a later start hour (13.2) and the past
models of the calibration (12.3), so each item's history is read once. The numbers are the
same as summing each window (up to the last decimals of floating point). The time to sell
(eta) reads the same totals: the units bought minus the units posted cheaper, added up hour
by hour, so the first hour a window covers the stack is found without summing its hours
again, and it is worked out once per horizon, units ahead and price step. The hourly lowest
prices of the fair value (flipping) are read for the whole market in one pass, in the order
they are stored, instead of item by item. Reading an addon file turns the escapes of its
strings (\\ddd, \\n...) back into text with one pass per string, and none for strings
without escapes.</p>
<p><b>Statistics in less time and memory.</b> The windows of a model are kept as columns (one
list of weights, one of units bought...) instead of one object per window, and the chance
P(p, q, H) adds up the weights of the windows where units bought - units posted cheaper
reach the units needed, in the same order as before. The units posted below a price only
change at the price steps that hold posts, so two prices with no posts between them share
one list (the price searches ask many such prices). The demand shares of a horizon sort its
windows once, and the market floor (12.2c) of a model is worked out once. When fewer than
{v("min_windows")} windows could start at the current hour of the day they are not built at
all (every hour is used, as before). Each item's model is dropped as soon as its prices are
written: kept until the end, the models of a market of 30,000 items took several gigabytes.
With a single market in the region (your own auction house) the region's statistics are
those of the market with the region's usual price, not a second computation, and the
price-response curve (6.2) is built once per item in one pass over its prices. None of this
changes a number: the results are the same value for value.</p>
<p><b>Files written in one piece.</b> The raw file of a download and latest/&lt;region&gt;_prices.json
are turned into text in one step (Python's fast encoder) instead of piece by piece; the
prices file has no indentation any more. The rows of an in-game scan (hundreds of thousands
of plain strings) are read as whole runs, the scans of the file that are stored already are
not turned into auctions again, and matching a scan with the API again only writes the rows
whose match changed.</p>
<p><b>Profiling</b> (Log page, "Activate profiling"; off when the app starts): every task run
while it is on (download, statistics, addon import, backup, My auctions, the reads of a
page...) writes a text report to the profiling folder of the data folder: its steps with the
time each one took, where its time went (sampled every {v("profile_sample_seconds")} s: the
app line running or waiting, a slow database query included) and, for tasks started while it
is on, Python's own profiler (cProfile: {v("profile_cprofile")}). A running report is
rewritten every {v("profile_flush_seconds")} s, so a task that is stopped or never ends
leaves one too; switching it on reaches tasks already running. Runs shorter than
{v("profile_min_seconds")} s leave no report; the newest {v("profile_keep")} are kept.</p>
<p>Download status shows, per job, how many runs the last 24 hours had, how long they usually
took and how long they waited for another job's write (from the {v("perf_keep")} latest runs; a
wait of {v("perf_slow_wait")} seconds or more at once is marked SLOW).</p>
<p>The database is three files: <b>history.db</b> keeps what was downloaded from the
Blizzard API (scans, auctions, sales, the market sums), <b>stats.db</b> what is computed
from it (the selling statistics, their daily sums, the calibration and the latest totals)
and <b>addon.db</b> what the in-game addons and you add (the in-game scans and their
sellers, the results and posts of your own auctions, your bags, buys, buy list and watch
list, the recipes and crafting data). Each file has its own write lock: the statistics job
writes stats.db and the addon import writes addon.db while a download writes history.db.
Writes to the same file wait for each other, up to {v("busy_seconds")} seconds. A database
made before is split once at the first start of this version (Log: "Preparing the
database"), after a checked backup; without the space for that backup it is not split,
keeps working as before and is tried again at the next start. The computed data can always
be rebuilt from history.db; addon.db can not (it is in every backup). The latest prices therefore appear a few seconds
after a download is saved, and the selling statistics, flips and calibration when the
statistics job ends (the Log shows each running job every {v("log_seconds")} seconds).
Maintenance (Clear, Delete downloads, Unify, Move data) waits for the three jobs and holds
them back while it runs.</p>
<p><b>How the auctions are stored.</b> About 3 million new auctions a day are kept one row
each, so each row is kept small (about 100 bytes with its indexes, a fifth of the layout
before December 2026). The explanation of an auction's result (detail window) is not stored:
it is written when it is shown, from its time left, the time between the scans, its
cancellation check and the auction that showed a cancellation (cancel_ref). The item's bonus
IDs and other API fields are stored once per different pair (item_variants) and each
auction keeps its number. A download writes a new auction once and, for the auctions still
listed, only their quantity, time left and last seen. The index of the end times
(ix_auctions_ended: end time, then first seen) answers "ended in a period", "listed in one
scan" (first seen at or before it, and not ended before it) and "new since a time"; both
columns are written once per auction, so the index does not move at each download. The
first start of this version rebuilds the old table inside history.db (house by house, in
short steps, a stopped rebuild goes on at the next start; the old table is removed only
after the copy is counted complete), measures the tables for SQLite's query planner and
then shrinks the file when the disk has room (otherwise the free space inside it is used by
the next downloads and the shrink is tried at the next start).</p>
<p><b>How long the detail is kept.</b> Single ended auctions: 30 days by default (Settings >
Downloads, "Delete single ended auctions after"; the statistics read at most 28 days of them,
older days stay in the daily sums). In-game scans: whole for 7 days by default ("Keep whole
in-game scans for"), then only the auctions with a seller (yours, for My auctions). Scans:
every scan with its prices per item for 30 days by default ("Keep every scan for"; never
fewer days than the single auctions + 2), then only the first scan of each house and UTC
day. Market prices per hour (the houses of a market added up, used by the charts and the
usual prices): 90 days by default ("Keep market prices per hour for"), then one row per
day at its start: the average of its hours (lowest price, median, quantity, auctions,
value), the most houses, and the new and ended auctions added up. Combining by market
("Unify") never rebuilds those older days from the few scans left. Sales and the daily
sums of the statistics are kept.</p>
<p><b>The scanner addon's own file.</b> The game saves the in-game scans and mailbox results in
the addon's file (AuctionForeverScanner.lua), and the app reads the whole file every time it
changes. The app never edits that file. After each addon import it writes the small addon
AuctionForeverScanner_Imported (in the AddOns folder) listing the scans stored with every
auction (last 30 days) and the mailbox results stored (up to 10,000, newest first). At the
next /reload or login the scanner frees them: an imported scan keeps only its summary
(times, house, count), an imported mail result keeps only its key, arrival time and
signature while the mail can still be in the mailbox (31 days: auction mails last 30), so
the same mail is never recorded twice under a new key, and is then removed.
Since scanner 1.7.0 a mail is recognised without its gold and items, so taking them does
not record it again; for the second reads the older versions recorded, the app keeps only
their keys (not counted as results) and tells the addon it may free them too. Scans and mails
the app has not stored stay whole. The chat says what was freed when the addon loads.
Settings, box "WoW: Forever addon", "Let the addon free what the app already imported" (on by default)
switches it off.</p>
<p><b>Backups</b>: every {v("backup_every_hours")} hours a compact copy of the three files
(history-..., stats-... and addon-... of the same time, plus your settings in settings-..., without
the API secret) is made in the background (Settings > Files, Back up now), from one consistent picture of it,
without stopping the other jobs; {v("backup_keep")} are kept. Check every backup:
{v("backup_check")} (SQLite integrity_check). Each backup is verified (its check found
no problem and its check record lists every file, all present), failed or unknown (no
record: check off, interrupted, older version, unreadable record). Only verified backups
count as the kept ones: the newest verified backups are never deleted to make room for a
failed or unknown one; the newest {v("backup_keep")} unknown ones are kept as well, and only
the newest failed one so it can be looked at. The record is written at once (temporary file,
then renamed) after the check, and is deleted first when a backup goes, so an interrupted
backup or rotation never looks verified; the other files of a backup are deleted only once
its history- file is gone. The restore test copies a backup to an empty folder and fails
when a file it needs is missing. An addon file
that cannot be read is kept as one "-last.bad" copy in data/addon-files and never pushes the
good copies out. A change you make in the window (watchlist, buy list, events) waits at
most {v("window_write_seconds")} seconds when a job is writing; then it is saved in the
background as soon as the database is free.</p>
<p><b>Data status light.</b> Every screen has a coloured dot next to its title; hover it to
see what is going on. Each screen reads the data made by some of the three jobs: Today, the
item sheet and My auctions by all three; Market and Watchlist by the statistics and the
download; Opportunities by the statistics; Portfolio and Crafting by the statistics and the
addon import; the Auction browser and In-game scans by the download and the addon import;
Download status by the download. A saved download starts the statistics and the addon
import again, so it comes "before" them.</p>
<ul>
<li><b>Red</b>: the data of the screen is being recalculated now: a job it reads from is
running (the download only while it saves; before that it only fetches), a maintenance task
(Clear, Delete downloads, Unify, Move data, Preparing the database) is changing the
database, or the screen itself is reading or analysing its data.</li>
<li><b>Orange</b>: what is shown is right for the data processed so far, but newer data is
waiting: a job it reads from is queued (it runs again right after the run going on, or
after the pause between statistics runs), a download is fetching, a job that comes before
one it reads from is running or queued, or the last run of one of its jobs failed and waits
to run again. The screen is updated afterwards.</li>
<li><b>Green</b>: nothing it depends on is running or waiting; the tooltip gives the time of
the newest scan and when each job last finished. Settings, Maintenance, Log and this page
show no background data and stay green.</li>
</ul>
<p>The light is checked every {v("light_refresh_seconds")} seconds; work shorter than
{v("light_delay_seconds")} seconds is not counted (most addon checks find nothing new and
end at once).</p>
<p><b>Download API and Import in-game buttons.</b> Both stay at the bottom of the sidebar,
on every screen. Each shows the time its data last came in (HH:MM today, weekday and time this
week, day and month before), what comes next (the next automatic download, the next addon
check) and, while it runs, what it is doing with a thin progress bar; a click then opens Download
status or In-game scans instead of starting it twice. Right-click for more. The dot says how
fresh that data is, with the colours of the light:</p>
<ul>
<li><b>Download API</b>: green while the downloads arrive on time; orange when the last
download that worked is older than {v("sync_api_late_intervals")} download intervals; red when
it is older than the "Data is old after" limit ({v("stale_minutes")} minutes) or the last
download failed. Grey before the first download.</li>
<li><b>Import in-game</b>: green while the last addon file imported is under
{v("sync_ingame_fresh_hours")} hours old, orange up to {v("sync_ingame_old_hours")} hours
(or when the last check found a problem or failed), red after that. Grey: no
addon file imported yet; with no AddOns folder chosen, a click opens Settings.</li>
</ul>
<p><b>Addon version buttons.</b> Above them, one button per addon (Scanner, Price
Broker) shows the version installed in the AddOns folder (read from its .toc file) and
whether GitHub has a newer build of main (the same builds as Settings &gt; Install / update;
versions are compared number by number, so 1.10.0 is newer than 1.9.0). The app asks GitHub
when it starts and every {v("addon_update_check_hours")} hours; the installed version is read
again every 30 seconds, so an update made by hand shows at once. It acts as a button only when
there is something to do:</p>
<ul>
<li><b>Orange, "update to vX"</b> (or "not installed"): a click downloads the newest build and
installs it into the AddOns folder (the old version goes to data\\addon-backup; Price Broker
also installs the TSM bridge when that is ticked in Settings). Then exit and restart WoW:
the game reads an addon's file list only when it starts, so a /reload does not load the files
an update adds (Price Broker Forever 2.14.0 adds one). With a Price Broker Forever older than
2.14.0 the app works as before; Data › Sync health shows an information notice (never an error)
that 2.14.0 adds purchase ids and the per-entry counts of the buy list.</li>
<li><b>Green, "up to date"</b>, grey "no build on GitHub" or red "check failed": only a label,
a click does nothing. Right-click, "Check for new versions now", asks GitHub at once.</li>
<li><b>Grey, "choose the AddOns folder" / "no GitHub token"</b>: a click opens Settings.</li>
</ul>
"""),
        ("checks", "15. Checks of the method (2026-12 review)", f"""
<p>These checks compare what the app said with what really happened. They have their own
page, <b>App accuracy</b> (Results), laid out in five tabs since G2 (section 44); promised
vs achieved and the
results per price mode are also in My auctions &gt; Selling results.</p>
<p><b>The page.</b> Each check is a card in its tab (section 44) with its question, a short
explanation, its reading, its data and what the columns are, and an (i) button with the
long explanation and a worked example; the Learn tab has six reading ideas (chance on many
auctions, outcome 1/0, Brier score, ECE, out of sample, margin of error about 1/sqrt(N)), a
decision guide (the rows that apply now are marked) and a glossary. The readings only colour the page (green fine, orange worth a look,
red a problem) and change no number. Their rules of thumb: demand factor above 1.2 or under
0.8; a backtest variant 10 % or more above the current settings in gold per moment; a Brier
score above 0.25 (always saying 50 %) or an error above 10 points on a horizon of the method
in use; grade C groups; no in-game scans, or an API delay outside 3-50 minutes; 8 h sold
in time 5 (orange) or 15 (red) points under the promise. The A/B rule (an arm whose sold
share is 2 margins of error or more apart, with margin = sqrt(pA (1 - pA) / nA + pB (1 - pB)
/ nB), and 30 arm B auctions at least) only marks its row of the decision guide and never
colours the page: the A/B is a pilot.</p>
<p><b>Reconfigure and "What would settle this?"</b> A check that is orange or red has a
button that opens a window (not modal: it stays open while you go elsewhere). It says in
plain words what was observed and why it matters. What follows depends on the kind of the
check's rule (readiness10g.RECONFIGURE_REVIEW, audit reports 26 and 39; Product Owner
decisions Q1, Q5 and Q6 of 17-12-2026):</p>
<ul><li><b>Informational</b> (Sale check, Hidden flow) and <b>read-only</b> (Backtest, Chances
on auctions kept aside, Grades, Promised vs achieved): the window is "What would settle
this?". It proposes no settings change and changes nothing. It says why the observation is
not enough evidence, which track of the 10G readiness gate and which evidence would decide,
and where that evidence stands (today no rule is validated by recorded evidence). An
economic or calibration change in Settings needs confirmatory evidence and a separate
decision of the Product Owner, and is never applied automatically. The Sale check stays a
diagnostic (D1 neutral: the demand factor applied is 1, section 38) and the hidden flow
stays off (D4). Until 17-12-2026 these windows proposed settings: the backtest the winning
variant's settings; kept aside the automatic correction choice, the hazard model and more
replayed auctions; grades more replayed auctions; promised vs achieved more weight for your
results, recalibration after them, a higher chance aimed at and the balanced objective.</li>
<li><b>Operational</b> (In-game timing): "Reconfigure (operational)" keeps its proposals,
which change data inputs and never a price, a chance or a policy: in-game timing on when no
scan was used, and the median of 30 scans for an odd API delay. Each shows the value in
use, the value proposed and what it does; "Show in Settings" opens the setting, "Put in
Settings" writes the value into the Settings form, and nothing changes until the settings
are saved.</li></ul>
<p><b>Weekly routine.</b> Write down, if you like, the main numbers with their date, window,
number of cases and source. It is a record, not a decision rule: signals that pile up are
never a reason to change a setting.</p>
<p><b>Promised vs achieved</b>: for each of your own auctions (Price Broker posts with their
mailbox results), the chance the app gives at the moment it was posted (only older data,
with every correction of sections 4 and 5) against whether it sold in time, per horizon and
per week of posting for the tile's horizon ({v("promise_horizon")}; 0 = the "Sell within"
you used most in Price Broker, else 8 h). With "only earlier results"
({v("promise_out_of_sample")}) the market offset of your results (section 5) added to each
auction is fitted only on the auctions that had ended before it was posted:</p>
{f("promise(i) = logistic(logit(calibrated(h, p_raw(i))) + d(results ended before i was posted))")}
<p>so an auction never corrects its own promise; off, the offset of now is used, fitted on
the same auctions. A gap above 5 points shows the chances are too optimistic.</p>
<p><b>By price mode</b>: the selling results of section 9 summed per price button of Price
Broker (App, Smart, Undercut, Flip, typed by hand), with the gold per hour listed = net /
hours the units were listed until they sold or came back.</p>
<p><b>Recommendation journal</b> ({v("rec_journal")}): every export to Price Broker stores
the recommended price and its chances, kept {v("rec_journal_days")}, for the items you hold,
list, posted in the last 30 days or may flip: once per item, market and data time (the same
statistics sent again add nothing), from the same data as the file, and only after the file was
written (nothing for a file that was not written). It is recorded in its own short write after
the file, waiting at most 10 seconds for a busy database (1 second for the last export when
the app quits, which runs in the window); if that write fails, the prices still reached the addon,
the log and the status line say the journal was not recorded, and the next export of the same
statistics records it. Past advice that was not recorded is never filled in.</p>
<p><b>Pairing by auction id</b>: Price Broker 1.10.0 notes the id the game gives each posted
auction; a result mail with the same id belongs to that post before any pairing by item,
price and time.</p>
<p><b>Sale check</b> (D1): the API never says whether an auction sold. Your posts made with
Price Broker keep the id the game gave the auction; once all their mails came, the API
auction with that id shows what the app guessed (sold, expired, relisted...) against your
mailbox (the truth), over {v("check_days")}. Sold and unsold posts are taken alike: a sale
mail matched to an API auction by price would only add sales and push the factor up, so it
is not used here. With at least {v("sale_check_min")} auctions it shows</p>
{f("factor = true sales / sales the app counted   (candidate between 0.5 and 2)")}
<p>The factor is a diagnostic and is never applied: the demand of the market is multiplied
by 1 whatever the count, and no setting changes that (section 38: the check pairs ids without
confirming them, counts auctions while the demand counts weighted units, and depends on how
outcomes are labelled). The check records the raw ratio, the clamped candidate, the applied
factor (1), the number of auctions and why the candidate is not applied.</p>
<p><b>Expiry clock</b> (D2, {v("expiry_clock")}): each sighting's time left bucket (short,
medium, long, very long) gives an earliest end. An auction that vanished before it could
have expired, and with no cancel signal, is counted as sold.</p>
<p><b>Pooled confidence</b> (D3, {v("grade_pool")}): an item with few sales borrows the sell
rate of its item class with weight K = {v("grade_pool_k")}: n_pooled = n + K. Grade A needs
{v("grade_a_n")} pooled sales, {v("grade_a_days")} of history and an 8 h interval at most
{v("grade_a_width")} of the price; grade B {v("grade_b_n")} and {v("grade_b_width")}; else
C.</p>
<p><b>Hidden flow</b> (D4): the API shows one picture an hour; auctions posted and bought
between two pictures are never seen. Listings of an in-game scan that no API picture holds
are counted; {v("hidden_sold_share")} of them are taken as bought, giving</p>
{f("factor = 1 + hidden units per scan / units sold per hour")}
<p>shown always, used to raise the demand only with {v("hidden_flow")}. A listing counts
as held when the API first saw the same item, stack and unit price within 2 hours after the
scan; once those 2 hours of pictures are in, the scan's units never change and are kept
instead of being counted again at every run.</p>
<p><b>Backtest of the settings</b> (T5, {v("backtest")}): once a day,
{v("backtest_cases")} past moments of the market (auctions posted in the last weeks) are
priced again for {v("backtest_hours")} with the current settings and with variants that
change one setting each (chance 70 % / 90 %, undercut 2 % / 5 %, bait skip 0 / 25 %, no
floor, P25 floor, no market floor). Each uses only the history before the moment and the
order book of the moment; then the real hours that followed say whether it sold (units
bought - units posted cheaper &gt;= units ahead + stack). Per variant: share sold, gold per
moment (sold stacks after the cut; an unsold stack costs {v("backtest_unsold_cost")} of its
P50 value) and the average price against the current settings. It runs after the item
prices (section 27), so every variant has the reserve price the app uses and the models carry
today's calibration, as the deployed prices do. Limits: the floor uses today's reserve price
(not the one of the moment), and your own auctions of that moment count as competition.</p>
"""),
        ("quant", "16. Quant review (2026-12): sale timing, out-of-sample checks, plans", f"""
<p>Eleven changes from the quant review of the method. Each has its setting.</p>
<p><b>1. Exact expiry clock</b> ({v("exact_clock")}). An auction that vanished between two
pictures without a clear sign used to count as sold with one weight. Listings on WoW:
Forever last 2, 8 or 24 h, read from the time-left bucket of its first sighting (SHORT /
MEDIUM 2 h, LONG 8 h, VERY_LONG 24 h). It was posted at T, uniform between the picture
before its first sighting and that sighting (when they are at most {v("max_post_gap")}
apart), so it would run out at E = T + L. With A = last picture that saw it and G = first
that did not:</p>
{f("p_after = P(E > G | E > A)   p_sold = p_after + (1 - p_after) x last share")}
<p>(it vanished before it could run out: bought, or cancelled; when it could also have run
out, {v("last_share")} of them are taken as bought). Every summary (demand, sell rates)
counts an unknown end with this p_sold; p_sold &gt;= 0.999 is a sale.</p>
<p><b>11. In-game scans inside the hour</b> ({v("ingame_timing")}). An in-game scan says,
to the minute, which auctions were still listed and which were gone. For an unknown end
between pictures T0 and T1, a scan at s in between that still saw it moves A to s; one
that no longer saw its item and price moves G to s; a new auction seen at s moves its
posting bound. The pictures of the API are some minutes old when published; the delay is
measured from the share f of the prices new at T1 (an item and unit price no auction had at
T0) that the scan already held:
delay = f (T1 - T0) - (s - T0), the median of the last {v("lag_scans")} scans
({v("api_lag_auto")}; else {v("api_lag_min")} minutes). When a scan changes the
chance of a sale of some ended auctions, only the days those auctions ended on are added up
again in the daily sums (the same sums as adding up the whole window again, in seconds
instead of minutes). Each scan is used once, in the first pass after the API picture
that follows it is in; a scan still waiting for it holds back the later ones for up to
{v("wait_final_h")}.</p>
<p><b>2. Promises and out-of-sample calibration</b> ({v("calib_method")}). The replayed
auctions of section 4 now also count an unknown end with its p_sold (a soft outcome) and
leave out an auction cancelled before the horizon (censored). They are split by time: the
newest {v("holdout_share")} are kept aside, the corrections fitted on the older ones and
scored on the kept ones with the Brier score (mean of (chance - outcome)^2) and the
calibration error ECE (gap between chance and share sold over 10 bins). Platt scaling</p>
{f("P = logistic(a + b logit(p)),  b >= 0")}
<p>is a smooth two-parameter curve; isotonic regression the step map of section 4. Auto
picks the lower Brier score (with fewer than {v("holdout_min")} kept auctions: Platt), then
fits it again on every auction. Your own auctions join every fit. The promise check (T1)
adds "8h journal": the chance the journal held when you posted at its recommended price
(within {v("journal_match")}) against what happened.</p>
<p><b>5. Hazard model</b> ({v("survival_mode")}). A discrete-time survival model learns
the chance to sell from the replayed auctions directly:</p>
{f("h_j = logistic(a_j + b1 ln((ahead + stack + 1) / (sales per day + 1)) + b2 ln(price / P50) + b3 ln(1 + sales per day))")}
{f("P(sold within H) = 1 - prod over the steps (0-2 h, 2-8 h, 8-24 h) up to H of (1 - h_j)")}
<p>fitted by weighted logistic regression on the steps each auction was watched (censored
ones stop), with a ridge of {v("survival_ridge")} and b1, b2 &lt;= 0 (the chance never rises
with the price). It needs {v("survival_min_cases")} auctions and replaces the queue model
only when it scored better on the kept auctions (or always with 2). Your own offset (section
5) still applies on top.</p>
<p><b>7. Grades by measured accuracy</b> ({v("grade_mode")}). The kept auctions are grouped
by sales per day (under 1, 1-10, 10-100, over 100); a group with ECE &lt;=
{v("grade_ece_a")} on {v("grade_min_a")} auctions is A, &lt;= {v("grade_ece_b")} on
{v("grade_min_b")} is B, else C. An item takes the grade of its group (C when the
sell-time model has too few windows).</p>
<p><b>3. Stricter flips.</b> z &lt;= -{v("flip_z")}, at least {v("flip_min_history")} of
price history, Kelly size at most {v("flip_kelly_cap")} of the capital.</p>
<p><b>8. Fair value and false flips.</b> With {v("flip_fair_source")} the fair value is
filtered from the average price of the units really sold each day (sold value / units,
sales_hourly), when there are {v("flip_fair_sales_days")} of them; else the lowest
prices. The AR(1) of the gaps is corrected for short series ({v("flip_kendall")}, Kendall:
phi = (phi^ n + 1) / (n - 3)). Kelly bets on the low end of the resale chance (Wilson,
z = {v("flip_kelly_z")}, on the effective windows). Then, per market, Benjamini-Hochberg
on the one-sided p-values Phi(z) of every item with a z: with p(1) &lt;= ... &lt;= p(m),
the cut is the largest p(i) &lt;= q i / m, q = {v("flip_fdr")}; a clear flip above it is
turned off ("could be chance").</p>
<p><b>6. Backtest on real outcomes and A/B arms.</b> With {v("backtest_truth")} the
backtest judges a variant by what really happened to the replayed auction where that
settles it (the chance only falls with the price): sold at its real price p_r means sold
at any price &lt;= p_r, unsold at p_r means unsold at any price &gt;= p_r; the queue rule
decides the rest and the detail gives the share sold if all of those sold or none did.
A/B: each week a hash of item and week puts {v("ab_share")} of the items in arm B; the
checks compare, on your own auctions, the share sold and the gold per hour listed of
each arm. The comparison is shown as exploratory evidence (a pilot): it never advises a
change of target. Considering one needs Track E evidence of the 10G readiness gate (a
comparison registered in advance, the arm recorded at each decision, a fixed analysis date,
linked acquisition costs, a built economic champion, gold per decision net of deposits
against that champion, a 95 % interval excluding 0) and an express decision of the Product
Owner. Today Track E is not evaluable: the champion is not built, the costs are not linked
and the journal is not operationally accepted (Validation Center &gt; Readiness gate shows its
current state).</p>
<p><b>9. Price, listing and waiting planned together</b> ({v("dp_scope")}). Dynamic
programming over {v("dp_horizon")} in steps of {v("dp_step")}:</p>
{f("V(T) = salvage = share x sell floor x (1 - cut)")}
{f("post(p, L) = P_t(p, L) p (1 - cut) (1 - c L / 2) + (1 - P_t(p, L)) [V(t + L) (1 - c L) - d L]")}
{f("V(t) = max( V(t + step) (1 - c step),  max over p, L of post(p, L) )")}
<p>P_t is the chance of a post made t hours from now (past windows from that hour of the
day), c = {v("dp_carry_day")} a day, salvage share {v("dp_salvage")}, d the deposit per
hour. The plan is the first post on the best path: its price, listing time and the hours
to wait before it.</p>
<p><b>10. Batch crafting.</b> Reagents you hold count at what they would sell for after the
cut ({v("craft_held_value")}). With {v("craft_batch")} the best number of crafts (up to
{v("craft_batch_max")}) adds crafts while the next one pays: the extra value of its units
(liquidation value of section 8: a few days of sales at the price, the units beyond at a
share of the floor) against the extra reagents (the order book walked further). With
{v("craft_output_book")} the c units listed now at or below the price sell first, so n units
of yours are worth L(c + n) - L(c), L the liquidation value.</p>
"""),
        ("gold", "17. Gold ledger (Gold page)", f"""
<p><b>Recording.</b> Price Broker Forever (1.11.0+) writes a row each time a character's
gold changes (event PLAYER_MONEY): time, amount (signed), gold after it, source, zone and,
for trades, the item and units. The source is found in this order: (1) an action the addon
saw a moment before (a vendor sale or purchase, a buyback, a repair, money taken from a mail,
a mail sent, an auction posted or bought, a flight, training, a quest turned in), first the
one whose expected amount is exactly the change, within {v("gold_match_seconds")} seconds; (2) the
window open (or closed less than that ago): loot, merchant, quest reward, mailbox, auction house, trade,
flight master, trainer, guild bank, barber, transmogrifier; (3) else <b>Other</b>. Coins in a
loot window are split by who dropped them: <b>mobs</b> (a creature), <b>objects</b> (chests,
nodes) or <b>containers</b> (lockboxes); party shares are <b>Loot (other)</b>. A quest reward
takes the exact amount of the game's QUEST_TURNED_IN. An auction sale mail is split
exactly:</p>
{f("money in the mail = sale price - auction house cut + deposit returned")}
<p>so the sale price, the cut and the deposit returned are three sources (the deposit paid
when posting is <b>Auction deposits</b>; deposits lost on unsold auctions = deposits paid -
deposits returned). A mail sent is split into the gold sent and the postage. At login the gold
is compared with the gold after the last change recorded before logout; a difference (gold
changed while the addon was off) is <b>Untracked</b>. The game already answers 0 gold at
logout, so the logout row keeps the gold of the last change (Price Broker 1.13.1); for the
rows of older versions the app does the same, and recomputes Untracked as the gold at login
minus that gold. A character's <b>gold now</b> is the gold after its last row (not the
logout row). The game's file keeps rows {v("gold_keep_days")} and at
most {v("gold_max_rows")} per character (the app keeps every row it read).</p>
<p><b>Counting.</b> Earned = sum of the positive amounts, spent = sum of the negative ones,
net = earned - spent, over the period, characters and sources chosen. Login, logout and
(with {v("gold_own_transfers")}) gold mailed or traded with one of your own characters (the
sender, recipient or trade partner is one of them) count as neither: they are
<b>transfers</b>, which only move gold inside the account. Untracked gold counts as income /
expense: {v("gold_count_untracked")}. Shares are each source over all the gold earned (or
spent).</p>
<p><b>Balances.</b> The gold of a character at time t is the "gold after" of its last row
at or before t; before its first row it is that row's gold before the change (the gold it
had when the addon started). The Total is the sum over the characters chosen, at the end of
every bar's period. The <b>Bars</b> list of the page chooses the size of the bars (and of
the balance points): per hour, per day or per week, or <b>Automatic</b>: per hour for periods
up to {v("gold_hourly_days")}, per week from {v("gold_weekly_days")}, else per day. A size
chosen by hand that would give more than {v("gold_max_bars")} bars is widened to the next one
(the page says so). Hours and days are local time; a week starts on Monday. The period
<b>Today</b> runs from midnight (local time) to now. Up to {v("gold_max_lines")} characters
(the richest) get a line of their own.</p>
<p><b>Play time and gold per hour.</b> A session runs from a login row to the next logout
row; with no logout (the game closed) it ends {v("gold_session_idle")} minutes after its last
row. The game writes a logout at every /reload: a resume row (Price Broker 2.7.0), or any row
within 5 minutes of a logout, continues the session from that logout; a row later than that
with no login starts a session at itself. Price Broker 2.7.0 also records when the auction
house and the mailbox open and close: minutes the window was open, not active trading time.
Minutes with a known close (its close row, or the logout row of a logout or /reload) are
observed and counted in full, however long. A window with no known close (the next row is a
login, a resume or another open, or there is none) is estimated: it ends at that row, at most
{v("gold_session_idle")} minutes after it opened, and is counted apart (unknown closes). Net per hour played = net / hours played, shown from {v("gold_min_play_hours")} played.
<b>Top items</b> ({v("gold_top_items")}): sold = auction sale prices (before the cut) and
vendor sales by item; bought = auction purchases, vendor purchases and buybacks.
<b>Zones</b>: loot and quest gold by the zone where it came in.</p>
"""),
        ("settings", "18. Settings: Simple view, Risk preset and first-time setup", f"""
<p>Settings has two views. <b>Simple</b> shows the settings most players need: your auction
house and the characters found, the WoW AddOns folder and the addons installed, sell within
({v("timing_horizon")}), the chance to sell aimed at ({v("sell_target")}), never selling a
craft below its cost ({v("craft_floor")}), the flipping budget of the Opportunities page, the
Risk preset, the theme and the item names. They are the same settings as in <b>Advanced</b>,
not copies. Advanced keeps every setting in its tab, with a search over names and
descriptions, a dot on each value changed from the recommended one (and on the title of its
tab) and <b>Reset to recommended</b> on every tab.</p>
<p><b>Risk preset.</b> One choice moves these Flipping settings together; Normal is the
recommended values. When the values match no preset (one changed by hand in Advanced) the
Simple view shows <b>Custom</b>.</p>
<ul>{"".join(f"<li>{_html.escape(a)}: Careful {b}, Normal {c}, Bold {d}</li>"
             for a, b, c, d in riskpreset.table())}</ul>
<p><b>First-time setup</b> opens by itself while the Battle.net API keys are missing, and
from Settings at any time: 1. the WoW AddOns folder, 2. install Auction Forever Scanner and
Price Broker Forever, 3. the Battle.net API client ID and secret (saved here), 4. one auction
house scan in the game, which finds your auction house (section 1).</p>
"""),
        ("shuffle", "19. Crafting Shuffle (craft, disenchant, sell the materials)", f"""
<p>The Crafting Shuffle page (Buy, next to Crafting) lists every recipe that makes an item
and compares what its reagents cost with what the item gives when it is disenchanted. For N
crafts (the page's Crafts box), u = average items one craft makes:</p>
{f("craft cost       = material cost of N crafts (section 12: vendor when cheaper, else\n"
   "                   the order book walked unit by unit; reagents you hold at what\n"
   "                   they would sell for)\n"
   "disenchant value = N u x sum over materials m (average units of m per item x value m)\n"
   "value m          = price of m that sells within H hours x (1 - cut)   (after the cut)\n"
   "                 = price of m that sells within H hours               (otherwise)\n"
   "shuffle margin   = disenchant value - craft cost\n"
   "margin %         = shuffle margin / craft cost")}
<p>H = {v("craft_sell_hours")} (the usual sale price P50, then the lowest price listed now,
when a material has no such price). Materials after the cut: {v("shuffle_after_cut")}
(off when you use the materials yourself). <b>Where the yields come from:</b> the
disenchanting table of your own TradeSkillMaster install (LibTSMData, Destroy/Disenchant.lua,
table DATA.Forever: for each material, the item class (armor or weapon), quality and item
level range, and the average units one item gives, matRate x average amount). It is read
at run time and nothing of it is copied. An item can be disenchanted when it is armor or a
weapon of quality uncommon to epic, not a shirt or a tabard and not in TradeSkillMaster's
list of exceptions; the class, quality and item level come from the game (Price Broker
Forever) or Battle.net. The yields are averages: a few disenchants can give more or less.
A material with no price counts as 0 and the page says so.</p>
<p><b>How fast the materials sell.</b> For each material, with s units sold per hour:</p>
{f("sells in (days) = N u x average units per item / (24 s)")}
<p>A paying row is green, or orange when its slowest material needs more than
{v("shuffle_slow_days")} days or its margin at the confidence of section 20 is not above 0.
"Only profitable" shows the rows with a shuffle margin above 0,
at least {v("shuffle_min_profit")} per craft and a margin of at least
{v("shuffle_min_margin")}; with {v("shuffle_only_robust")} also a margin at the confidence
above 0. Columns "Margin at 80 %", "Chance of profit", "Mats vs usual" and "Buy mats" are
explained in section 20. Column "Sell item instead" is the item's auction house value
(section 12): when it is more than the disenchant value, selling the item beats
disenchanting it. Disenchanting needs an enchanter with enough skill; the deposit and the
time to post the materials are not counted.</p>
"""),
        ("pricerisk", "20. Material price risk (Crafting and Crafting Shuffle)", f"""
<p><b>Why.</b> The prices of crafting materials swing a lot, and a profit worked out with
today's cheapest units is only one draw. Measured on your auction house (house 114, 14 days
of daily prices, December 2026, kpi_price_daily): the lowest price of a reagent moves about
19 % from one day to the next (median of 501 reagents; 17 % for the reagents of recipes you
know), the lowest price of a day is often half of its highest (median ln(high / low) 0.44),
and the moves come back: 81 % of the reagents (95 % of those of known recipes) have a
negative day-to-day autocorrelation, and a gap to the usual price keeps 71 % of its size
after a day. A recipe's cost swings less than its reagents (they do not all move together:
median correlation 0.15) and partly with the value of what it makes (correlation 0.32 for
crafted items, 0.46 for disenchanting materials, which are steadier: 11 % a day). Of the
shuffles that paid on the last day, a third paid on fewer than half of the 14 days.</p>
<p><b>The price history of an item.</b> For every reagent, crafted item and disenchanting
material, from its daily prices of the last {v("craft_risk_days")} (each day: the geometric
mean of the lowest price of every scan of the day, the auction houses of your market, that
is your own house):</p>
{f("usual price  m     = median of the daily prices\n"
   "volatility   sigma = 1.4826 x median |ln(daily price / m)|   (at least the minimum)\n"
   "gap          g     = ln(cheapest unit now / m)\n"
   "now vs usual       = e^g - 1")}
<p>sigma is a robust standard deviation of the log price (one odd day does not change it);
minimum {v("craft_risk_min_vol")}. An item with fewer than {v("craft_risk_min_days")} days of
prices uses {v("craft_risk_default_vol")}. Vendor reagents and reagents you hold have no
price risk.</p>
<p><b>Prices come back.</b> The log price is treated as drifting back to m (an AR(1)
process): with r = {v("craft_risk_reversion")} (share of a gap left after a day), after t
days</p>
{f("expected gap   = r^t x g\n"
   "spread         = sigma x sqrt(1 - r^(2 t))\n"
   "half-life      = ln 0.5 / ln r   days until half of a gap is gone")}
<p><b>The cost.</b> The reagents are bought t_b = {v("craft_risk_buy_days")} from now (Broker
Buy takes time; 0 = bought now at the order book: no cost risk). For each reagent bought at
the auction house (its cost now from the order book, section 12):</p>
{f("expected cost_i = cost now_i x exp((r^t_b - 1) x g_i)\n"
   "sd_i            = expected cost_i x sigma_i x sqrt(1 - r^(2 t_b))\n"
   "expected cost   = sum of expected costs (vendor and held reagents unchanged)\n"
   "sd_C            = sqrt(sum sd_i^2 + c x sum over i != j of sd_i sd_j)")}
<p>c = {v("craft_risk_mat_corr")} (how much two reagents move together).</p>
<p><b>The value.</b> What the crafts make is sold t_s = {v("craft_risk_sell_days")} from now.
Its value V is the best use of section 12 (Crafting) or the disenchant value of section 19
(Crafting Shuffle), at the app's prices (they already come from the sales of the last days,
so they are not moved):</p>
{f("sd_V = V x sigma_V x sqrt(1 - r^(2 t_s))\n"
   "sigma_V = sigma of the crafted item        (auction house)\n"
   "        = spread of the materials / their value, added with c   (disenchant)\n"
   "        = 0                                (vendor)")}
<p><b>The profit.</b> With rho = {v("craft_risk_value_corr")} (Crafting: reagents and the
crafted item) or {v("craft_risk_shuffle_corr")} (Crafting Shuffle: reagents and the
disenchanting materials), and z the normal quantile of the confidence
{v("craft_risk_confidence")} (0.84 for 80 %):</p>
{f("expected profit  = V - expected cost\n"
   "spread s         = sqrt(sd_V^2 + sd_C^2 - 2 rho sd_V sd_C)\n"
   "chance of profit = Phi(expected profit / s)\n"
   "profit at 80 %   = expected profit - z x s")}
<p>Column "Profit at 80 %" (Crafting) and "Margin at 80 %" (Crafting Shuffle) is that
profit; "Chance of profit" the chance; both are per row (the crafts shown). The tables are
sorted by it. A paying row is green when the profit at 80 % is above 0 and orange when it
pays only at today's prices. The Crafting filter "Profit at 80 % chance" keeps the green
ones; "Only profitable" of the Crafting Shuffle does too ({v("shuffle_only_robust")}).</p>
<p><b>When to buy.</b> "Mats vs usual" of a recipe compares its auction house reagents now
with their usual price (sum of need x cheapest unit now / sum of need x usual price - 1).
"Buy mats" and each reagent's "Advice" say <i>Cheap now: buy</i> beyond -
{v("craft_risk_band")}, <i>Expensive now: wait</i> beyond + {v("craft_risk_band")}, else
<i>Usual price</i>. Waiting pays when a reagent is expensive: on your house the reagents
that were 30 % or more above their usual price (median 63 % above) were a median 33 % above
it the next day, while those 30 % or more below it (median 35 % below) were still 36 % below
it the next day: buy those now. The
Broker Buy limit of a craft reagent is at most its usual price plus {v("craft_risk_cap")}
({v("craft_risk_cap_buy")}): your buy orders wait for a spike to pass instead of paying it.
The selected recipe's reagent table shows each reagent's usual price, now vs usual, swing
and advice; the Crafting Shuffle also shows them for every disenchanting material.</p>
<p><b>Does it work?</b> Back-test on the same 14 days (usual price and volatility from the 7
days before each day only; reagents bought a day later, the item sold two days later, at
the lowest prices of those days). Crafting: of the cases that paid at that day's prices,
80 % still paid in the end; of those with a chance of profit of 80 % or more, 85 %; those
that paid at the day's prices but had a lower chance (orange rows) paid in 56 %. Crafting
Shuffle: 81 % and 86 %, and orange rows 52 %. The chances are close to what happened (cases
given 95 % or more paid in 89 %, those given 50-80 % in 55 %). The back-test used the lowest
price for the crafted item; the app uses its 80 % sell price, which is more careful.</p>
<p><b>How this design was chosen.</b> Three proposals, each from a different angle, were
reviewed by the same three views before this final design:</p>
<ul>
<li><i>Statistics:</i> treat every reagent price as a random variable: a robust usual price
and volatility from the daily prices, the cost of a recipe as a sum with correlations, and
the profit as a distribution: show its 20 % quantile ("profit at 80 %") and the chance of
any profit instead of a single number.</li>
<li><i>Game theory:</i> prices are set by other players: farmers and resellers post in
waves, undercutting pushes the lowest price down for a few hours, and a profitable recipe
draws other crafters, who buy the same reagents (price up) and sell the same item (price
down). Do not chase: buy with limit orders at the usual price (patience wins against
spikes), buy cheap dips, and do not trust a margin that only exists at one moment.</li>
<li><i>Data analysis:</i> measure before modelling: how big the swings are, whether they
come back, how reagents move together and with what you make, and back-test the rules on
real history; show the evidence (now vs usual, days of history) next to each reagent.</li>
</ul>
<p>In the review the statistics view kept the distribution but took the data view's
measurements as defaults (volatility, correlations) and the game theory view's mean
reversion as a model (prices come back: the AR(1) drift above), so the expected cost is not
simply today's. The game theory view kept the patient buy limit (capped at the usual price)
and buy timing, but dropped a crowding score: the data cannot see who else crafts. The data
view checked the final rule on history (above): a chance of 80 % holds about 85 % of the
time, and "buy when cheap" alone did not improve results, so it is advice, not a filter.
Limits: 14 days of prices so far (more days make the volatility better: up to
{v("craft_risk_days")}); the lowest listed price stands for the price you pay; the moves
of the order book for large quantities are in the cost now (section 12) but not in the
volatility.</p>
"""),
        ("gear", "21. Gear: price and chance by item and suffix", f"""
<p>Weapons, armour and every item with a random suffix are priced per <b>item + suffix</b>
({v("gear_prices")}; Settings, Price algorithm, "Gear: item + suffix"). The same item sells
differently with each suffix: on your house (12 December 2026, 528,747 suffix listings)
"of the Gorilla", "of the Prophet" and "of the Elder" sold 7-8 points more often than the
same items with other suffixes, the five resistances ("of Fire Protection" ...) 10-11 points
less. A piece sells one at a time and rarely, so the sell-time model of the materials
(sections 4-6) has too few sales for most of it: gear uses this section instead.</p>
<p><b>Chance to sell.</b> Three layers, each pulled toward the one above it (counts are
auctions that ended in the 14 days, sold or expired; cancelled ones are left out):</p>
{f("class rate   = sold / auctions of all the gear of the class (weapons, armour)")}
{f("item rate    = (sold + W_i x class rate) / (auctions + W_i)          W_i = item weight")}
{f("suffix effect = sum over items of n x (variant rate - rate of the item's other suffixes)")}
{f("                / (sum of n + S)                                     S = suffix strength")}
{f("variant rate = (sold + W_v x (item rate + suffix effect)) / (auctions + W_v)")}
<p>W_i = {v("gear_item_weight")}, S = {v("gear_suffix_strength")}, W_v =
{v("gear_variant_weight")}. Then your own mailbox results: all your gear auctions of the last
{v("gear_own_days")} together move every gear chance by a log-odds offset (your sold share vs
the chances, shrunk with {v("gear_own_market_weight")} auctions), and each item + suffix by
its own results (Beta-Binomial: (W_o x chance + your sold) / (W_o + your auctions), W_o =
{v("gear_own_weight")}). Sales of suffix items mailed without an item link are matched to
their item and suffix by name (migration 20), so they count.</p>
<p><b>Chance within a listing time.</b> chance(L) = variant rate x share of the gear sales of
the market that happened within L hours of the post (2, 8 and 24 h). When the market has too
few gear sales for that share, fixed shares are assumed and the source says so
(<i>+default-timing</i>). This is the history of the item + suffix: it does not depend on the
price asked, so Price Broker Forever never shows it as the chance to sell at a price (section
26).</p>
<p><b>Price.</b> The usual price mixes the item + suffix's median sale with the median of the
item's other suffixes times the suffix price factor (the weighted mean log ratio of the
suffix's sales to its siblings', per class, pulled toward all classes and toward 1 by S):</p>
{f("usual = exp((m x ln P50_variant + W_p x ln(P50_siblings x factor)) / (m + W_p))")}
<p>m = sales of the variant, W_p = {v("gear_price_weight")}. Cap = the variant's P75 of
sales (with fewer than 3 sales: the usual price x the item's P75 / P50, else x
{v("gear_cap_ratio")}). The price is just under the cheapest other auction of the same suffix;
above the cap it is the cap; below {v("gear_dump")} of the usual price that auction is a dump
and the price stays at the usual price; with none listed, the usual price. After
{v("gear_step_after")} of your auctions of the item + suffix came back unsold in a row the
price goes down {v("gear_step")} per extra one, never below the dump limit.</p>
<p><b>Post or not (Price Broker Forever 2.2.0).</b> The addon moves the price to just under the
cheapest auction it sees now (within the dump limit and the cap; not up after steps down),
asks the game the deposit of each listing time and computes</p>
{f("expected gold(L) = chance(L) x price x (1 - cut) - (1 - chance(L)) x deposit(L)")}
<p>It uses the listing time with the most expected gold (Duration Auto follows it). When the
vendor price or the value of the disenchanting materials after the cut (their median sale,
TSM's average yields) beats it by at least {v("gear_min_margin")}, the price is left empty
with "Sell it to a vendor" / "Disenchant it" ({v("gear_vendor_advice")}); typing a price
still posts.</p>
<p><b>Does it work?</b> Real data of your house (auctions of suffix items, half of them, 14
days to learn and the next 3 days to test, 166,353 test auctions): Brier score of the sale
(lower is better) 0.2500 with one rate for all, 0.2424 per item, 0.2404 per item + suffix
without the suffix effect, 0.2398 with this section's rate. The usual price is 30.9 % away
from the prices the test sales got (median), against 40.0 % for the item's median alone.
On your own gear (110 posts to 10 December, real net 18.2 g) the decision rule kept 0.45 g
more than posting everything (7 posts skipped: 1.6 g of sales lost, 2.0 g of deposits
saved), while a rule by item only lost 2.6 g.</p>
<p><b>How this design was chosen.</b> The 2026-12 review of the sell prices by a statistics,
a game theory and a data analysis view (Spanish document of the project) found the gear
priced like materials (the cheapest auction - 1c whatever the suffix) and its deposits
eating a third of what it earned. Statistics proposed the shrinkage layers and the
Beta-Binomial own correction; game theory the same-suffix competition, the dump limit and
the step down instead of a race to the bottom; data analysis measured the suffix effects and
the back-test above. Limits: the chance is that of the variant at the market's prices, not a
curve by price; the addon's live search is by the item's key (the same suffix in the game).</p>
"""),
        ("wall", "22. Materials: post under the wall", f"""
<p>For materials and other commodities Price Broker Forever (2.3.0, Smart mode) reads the live
order book of the other sellers when you select the item and looks at its first
{v("wall_levels")} price levels ({v("wall_rule")}). The level with the most units is the
<b>wall</b>. Buyers take the cheapest units first, so the few units below a big wall are gone
soon and an auction just under the wall sells right after them:</p>
{f("units below the wall <= guard x units bought in a usual day  ->  price = wall - 1c")}
{f("otherwise                                                    ->  price = cheapest - 1c")}
{f("price <= max(P75 of the sales, cheapest auction)              (cap)")}
<p>guard = {v("wall_guard")}, cap {v("wall_cap")}. The rest of the rules still apply after it
(never far below the cheapest, the floor and its Wait, the crafting cost). The usual day of
sales is the app's demand of a day (P50, section 6) and the P75 that of the 14 days of
sales.</p>
<p><b>Listing time and quantity.</b> Expected time to sell = (units at or below your price +
your quantity) / units bought an hour. Duration Auto takes the shortest of 2, 8 and 24 h that
covers it x {v("wall_cover")} ({v("wall_duration")}). When your quantity is more than the
market buys in that time the reason line says so ({v("wall_batch")}): post fewer now and the
rest later instead of sitting in a long queue.</p>
<p><b>Does it work?</b> Back-test on your house (211 commodities with enough history, 34,168
hourly decisions, a unit at price p counted as sold within H hours when at least that many
units of genuine sales at prices above p happened in those H hours; this test agreed with
89.5 % of your own posts and was about 9 points optimistic): against the cheapest - 1c the
rule got +3.5 % gold per unit (median per item; mean +5.3 %), better on 93 % of the items and
worse on 6 %, while still selling within 2 / 8 / 24 h in 89 / 97 / 99 % of the cases against
97 / 99 / 100 %. Without the cap the gain was +8.5 % but the cap keeps the price within the
sales seen. A wall among 5 levels gave +4.6 %; learned markups over the cheapest lost money
on 25-30 % of the items.</p>
<p><b>Why.</b> The game theory view of the 2026-12 review: the cheapest level is usually a thin
one (under 10 % of a day's sales 88 % of the time, the next level a median 1.2 % dearer) and
undercutting comes a median 1.8 h later by a median 1.8 %; matching the cheapest seller gives
away the gap to the real queue. Statistics added the guard (only when the cheap units go
soon) and the cap; data analysis the back-test.</p>
"""),
        ("measured", "23. Measured chances to sell", f"""
<p>The chances shown with the recommended price (item page, lists, Price Broker's c2 / c8 /
c24) are <b>measured</b> ({v("fill_measured")}, shown instead of the model's:
{v("fill_replace")}). The queue model's chances had no skill on your posts: auctions it gave
32 / 49 / 68 % sold 70 / 74 / 73 % of the time within 8 h. The measured ones come from a
<b>fill table</b> of your market:</p>
{f("x = (units at or below the price + your units) / units bought in a usual day")}
<p>Every {v("fill_sample_h")} of the last {v("fill_days")}, for the {v("fill_items")}
materials with the most sales (at least {v("fill_min_sales")}), a unit is tried just under each
of the first {v("fill_levels")} price levels of the order book of that hour. It counts as sold
within H hours when at least one unit of genuine sales at a higher price happened in those H
hours (buyers take the cheapest units first). Per bucket of x and H: sold / tried, pulled
toward the share of all tries with {v("fill_prior")} tries, made lower for more units ahead and
higher for longer H. The table is rebuilt every {v("fill_refresh_h")} (kept in the statistics
between runs). Your own posts then move every chance by one log-odds offset (prior sd
{v("fill_own_sigma")}): x at the moment of each post, against its mailbox result within 8
h.</p>
<p>Your house, 12 December 2026 (300 materials, 69,218 tries; sold within 2 / 8 / 24 h):</p>
<pre class="f">x (days of sales ahead)   tries   2 h   8 h   24 h
0 - 0.02                 25,442   48 %  69 %  83 %
0.02 - 0.05              12,052   37 %  63 %  81 %
0.05 - 0.1               10,528   30 %  58 %  80 %
0.1 - 0.25               10,792   24 %  53 %  76 %
0.25 - 0.5                4,711   18 %  45 %  71 %
0.5 - 1                   2,579   16 %  42 %  69 %
1 - 2                     1,469   14 %  35 %  61 %
2 - 4                       779   14 %  34 %  61 %
more than 4                 866    9 %  30 %  53 %</pre>
<p><b>Does it work?</b> On 254 of your own posts with a known 8 h result the table said 59 %
on average and 61 % sold (Brier score 0.184 against 0.237 for one constant chance; groups:
said 41 % -> sold 22 %, said 66 % -> sold 76 %); the offset fitted on them was +0.09, almost
nothing. Gear (section 21) shows its own chances at its gear price, which also becomes its
recommended price. The model's chances stay in the statistics (model_prob_*) for comparison.
Limits: the table pools all materials (one x scale for all), and the test of a sale cannot
see units bought by players who skipped cheaper ones.</p>
"""),
        ("rulesab", "24. A/B test of the new sell rules", f"""
<p>The new rules (gear by item + suffix and its post-or-vendor decision, section 21; the wall
for materials, section 22) are checked with your own posts ({v("rules_ab")}). For
{v("rules_ab_days")} from the first statistics run with the test on, a fixed random draw (a
hash of the item, its suffix and the start) puts {v("rules_ab_share")} of the items in the arm
<b>old</b>: Price Broker Forever prices them the old way (just under the cheapest auction, no
gear plan, no wall; Data.lua field abOld) and the app keeps their model price. The rest is in
the arm <b>new</b>. Each item stays in its arm for the whole test, so the arms are alike in
everything but the rule.</p>
{f("net per post = (sum of sold units x price x (1 - cut) - sum of deposits lost) / posts")}
<p>per arm and type (materials, gear), from your posts with a mailbox result (Checks of the
method, "A/B test of the new sell rules"). It is a <b>descriptive pilot</b>: two weeks of one
player's posts are far too few to tell apart differences of a few percent, so no winner is
ever declared. The page shows each group's posts and the distinct item variants (item +
suffix) they come from, its share sold with a 95 % Wilson interval and its net per post with a
95 % interval (mean &plusmn; 1.96 x the standard deviation of the posts' net / &radic;posts).
Both intervals are <b>approximate</b>: they take every post as independent, but the draw puts
whole items (item + suffix) in an arm and the posts of one item tend to sell or not together;
they are not adjusted for that clustering and can be too narrow, above all when a few items
make most of the posts. The draw, the arms and the rules are not changed by the result.
After the test every item uses the new rules and the rows stay for the reading. The earlier A/B test of the price target (section 16) keeps
running on its own draw: the two draws are independent.</p>
"""),
        ("diag", "25. Diagnostics (Phase 0)", """
<p>Tools to see what the addons hold and do, without changing anything. They only read saved
data and the game's read-only state: no diagnostic asks the server for anything, posts, buys
or cancels (tests count every mutating auction house call while they run).</p>
<ul>
<li><b>/pbf diag</b> (Price Broker Forever 2.5.0): versions, the app data (format, age,
markets, items, buy list, sell queue), market and realm, whether the auction house is open,
the settings, a post waiting for the game's dialog, the Broker Buy quote and open purchase, and
every saved log against its limit (posts, purchases, buy trace, event trace, unit counters,
last prices).</li>
<li><b>/pbf diag post</b>: a dry run of Post for the selected item, quantity and price: what
would be sent (PostCommodity or PostItem, bag and slot, units, unit price, total, duration and
deposit) or why nothing would. Nothing is sent.</li>
<li><b>/pbf trace on</b> keeps a ring of the last 300 auction house events and calls (the
Blizzard tabs and other addons included, the game's post warning too, with up to 8
arguments each; an item's place is kept as its bag and slot, any other object only as its
type); <b>/pbf events</b>
prints the newest, <b>/pbf mark &lt;text&gt;</b> adds a marker, <b>/pbf trace off</b> stops
it (off by default).</li>
<li><b>/afs diag</b> (Scanner 1.9.0): version and file format, cooldown left before the next
full scan, last full scan data and last request, the rows the game holds now, the settings,
the last scan (status, house, start and end, trigger, data source, rows announced, saved,
unreadable and without full item data, reason), what is saved against its limits, and whether
a scan still waits for /reload to reach the disk.</li>
</ul>
<p>Before the app replaces Price Broker Forever's Data.lua it reads the new text without
running it (the app ships no Lua compiler) and refuses it unless it is a plain data file in a
strict part of Lua 5.1: assignments <i>Name = value</i>, where a value is nil, true, false, a
finite number (a minus sign allowed), a string or a table of such values, fields separated by
commas; at most 150 nested tables; and at most 262,143 different values (strings, field names,
numbers with their sign, true, false, nil). Every text of that kind compiles in Lua 5.1, so a
file that passes loads in the game unless the game runs out of memory; anything else (an
expression, a function, a missing comma) is refused even where Lua would take it. Lua 5.1
refuses a file above 262,143 values and the game would then start the addon with no app data.
The count matches Lua's own (tested at the limit on a real Lua) and can only be higher, never
lower. A price that is not a finite number (nan, inf) stops the export before anything is
written: Lua would read it as an empty name and the price would silently be missing. A file
that fails is not written (nor its .toc): the game keeps the last good file and the Settings
page shows why. The last count is saved with the export status. This count is the one of
Data.lua only: the addon's saved file (PriceBrokerForever.lua) is another chunk with its own
limit, measured on a copy of the real file (in-game test I-04).</p>
"""),
        ("truthful", "26. Truthful display and correctness (Phase 0, PR 4)", """
<p><b>Chances.</b> For materials the app estimates one chance per item: at its recommended
price, for its usual stack, to sell within 2, 8 and 24 h of a listing at least that long.
Price Broker Forever (2.6.0) shows it only for exactly that decision; for any other price
(lower or higher), quantity or a shorter listing it shows "Chance not estimated". It never
carries a chance over to another price and shows no fixed 80 % (the 2 / 8 / 24 h prices are
the model's 80 % targets, not measured chances). Every chance says what it rests on (Data.lua
field cs): <i>model</i> = the queue model at that price, not checked against real sales;
<i>market</i> = measured at that price's place in the queue on market sales (fill table,
section 23); <i>market+own</i> = also adjusted to your own mailbox results.</p>
<p><b>Gear.</b> The gear figures (section 21: variant rate x share of sales by then) are the
history of the item + suffix and do not depend on the price, so they are not a chance to sell
at any price. Their source is <i>variant</i>, with <i>+own</i> when your own results adjusted
them and <i>+default-timing</i> when the timing shares were assumed. Price Broker Forever shows
"Chance not estimated for this price" followed by "this item + suffix sold N % within H h in its
history (not a chance at a price ...)", on the SELL line, the gear plan and the cards (labelled
"Sold within H h"). The gear plan still uses those figures for its expected gold and listing
time: the plan and the gear strategy are unchanged. Gear in the old arm of the pilot (section
24) keeps the queue model's chance at its price (<i>model</i>), shown only at that price and
stack.</p>
<p><b>Auction house cut.</b> Every net, profit and expected gold of the addon (sell line, gear
plan, Broker Buy profit and portfolio, crafting floor) uses the cut of the market it is about:
the app sends its settings (Data.lua cut = faction / neutral, 5 % / 15 % by default); the
addon falls back to the same values.</p>
<p><b>Auction ids.</b> The game names a created auction without saying which post it belongs
to. The id goes to the oldest post still waiting for one in the last minute (before 2.6.0: the
newest, which swapped the ids of two quick posts), and the post records how sure that is:
<i>single</i> (one post waiting), <i>same</i> (several, all the same item, quantity and price),
<i>fifo</i> (several different ones: the oldest was taken) or <i>foreign</i> (the Blizzard tabs
or another addon posted in that minute). The app pairs a post with its mail by id only when
the id is sure; the others are paired by time, units and price. Older ids that were near
another post are marked <i>lifo</i>, the others <i>legacy</i> (database version 21); ids
marked lifo, fifo or foreign, and ids with no mark, are not trusted. Nothing is deleted or
changed.</p>
<p><b>Posts in the same second.</b> Two posts that share character, second, item, units and
unit price but differ in suffix, listing time, deposit, auction id or the addon's post number
(seq, 2.6.0) are different posts. Since database version 22 each is a post of its own (section
27); a post without a post number that shares those five with another is flagged as collided,
so its id is not trusted (ids of two such posts may be swapped).</p>
"""),
        ("integrity", "27. Measurement integrity (Phase 0, PR 5)", f"""
<p><b>Identity of your posts.</b> Each post is stored under character, second, item, units,
unit price and an ident: its post number from Price Broker 2.6.0+ (s&lt;number&gt;.&lt;k&gt;)
or n.&lt;k&gt; for older posts. The number alone is not unique (each installation or account
folder counts on its own, and a restored backup counts again), so a post with the same number
but another listing time, deposit, suffix, auction id or realm is another post. Exact matches
are made first and a partial match only when it is unique on both sides, so the order of a
file does not change the result. A post read again changes nothing; one that comes back with
its auction id fills it in when exactly one stored post can be it; when several can, the
reading is kept as evidence only (my_post_collisions), never as a post. An auction id is
trusted only on a post no other post can be confused with (the post number alone is not
enough), and an id given before 2.6.0 loses its trust when a later import shows another post
of the character within a minute. Database version 22 copied every stored post unchanged into the new table and
made each post kept aside by PR 4 a post of its own from all its saved fields; the counts are
kept in meta (posts_v22_report).</p>
<p><b>Purchases</b> keep the section of the Broker Buy list they were bought from (flip,
craft, list). Purchases for crafting are not flips (section 11, My flips).</p>
<p><b>Data lost before import.</b> The addons keep at most 500 posts and 500 purchases
(Price Broker), the last full scans and 5,000 mailbox results (Scanner) between two /reload.
When a full log starts after the newest entry already imported, or a scan lost its rows before
being imported, the import says so (log and status line). An unreadable auction row, scan or
mailbox result is skipped and counted instead of rejecting the whole file, and a cut file (the
game stopped while writing it) gives what it still holds; it is kept only as the one
bad copy. A scan read only in part is stored as partial (the game's status is kept apart) and
a later complete copy of the file fills its missing rows. Each row keeps its place in the scan
(packed rows: 500 per string, so a lost string leaves a gap and the others keep their places),
and the scan is complete only when it holds the scanner's auction count. When the places cannot
be told for sure the scan is kept as evidence only and its rows are not stored until a complete
copy arrives. Only scans imported in full are used
as a full picture of the auction house (intra-hour timing, hidden flow, seller shares). A file
counts as read only once its mails are stored too, so an import stopped half-way reads it
again.</p>
<p><b>Daily snapshot</b> ({v("kpi_snapshot")}): once a day, when the day's first statistics
run is published, the main figures of every item with a recommended price that sells at least
{v("kpi_snapshot_min_demand")} units a day (and every item you posted, bought, hold or listed)
are kept as they were then: recommended price, listing time and chances with their source,
lowest price, percentiles, floors, demand, grade, gear figures and the A/B arm, with the time
computed, the app version and a hash of the settings. Only the markets the run computed are
kept, and each row names its run, which keeps every setting in use (read when the run
started) and the time the figures were published: a replay never reads a picture before it
was available in the app (the prices reach Price Broker later, at its next login or /reload).
The settings kept are the analysis settings the statistics process started with (a change in
Settings during a run does not reach it); they document the run but do not promise that a rerun
gives the same figures. A day's picture is never changed or filled in later, and a day with no run
stays empty, so a replay of a past day only uses what the app knew then. Kept {v("kpi_snapshot_days")}.</p>
<p><b>Backtest order.</b> The backtest of the settings (section 15) now runs after the
reserve prices are computed, so "current settings" is the deployed rule.</p>
"""),
        ("journal", "28. Decision journal (Phase 0, PR 6)", """
<p><b>What is recorded.</b> Price Broker Forever 2.8.0+ writes one record for every post
made from its tab (decisions POST, at the recommendation, and OVERRIDE). Kept apart and never
overwritten by each other: the baseline candidate (cheapest other auction minus the price step,
only when the search on screen had answered); the recommendation, captured once when it was
produced and frozen (time, kind, price, listing time, units only when the recommendation really
has a quantity, price mode, settings hash, reasons); what you did at the click (price, units,
listing time, price mode, settings hash); and how far the game is known to have carried it out.
A decision is OVERRIDE when there was no recommended price, or you changed the price, the
listing time, the units of a recommendation that had a quantity, or the pricing settings or
mode changed in between. The chance shown is recorded only when the app estimated it for exactly
that decision; units listed below and at the recommended price come only from the search already
on screen. For a flip (report 45, decision 12) the reasons tell the original target from the
current exit price: FLIP_RESALE = the recommendation was the original target, checked as still
selling; FLIP_TARGET_UNSUPPORTED = price mode Flip, but the original target was not supported
or could not be checked, so the recommendation was the current price; USER_FLIP_TARGET = you
posted at the original target with the Flip price button instead of the recommendation. Anything unknown is left empty, never 0. Waiting, vendoring, disenchanting and doing
nothing are recorded from PR 8 on (section 31).</p>
<p><b>Execution evidence.</b> "Sent" means only that the post call returned without error: it is
never shown as a listing. Later evidence is written as separate execution records: confirmed
(the game announced a created auction while this was the only post waiting, with its auction
id), failed (the auction house showed an error while this was the only post waiting, with no
purchase or foreign post in progress) or unknown (an event that could belong to another post, no
event within 60 seconds, or a /reload first). Two records that disagree make it unknown.</p>
<p><b>Which data and settings.</b> Each record names the price file the addon had loaded: when
the app wrote it, the newest statistics of the market in it, and that market's own statistics
run (its id, when it computed and published the market, and its settings hash; every publish
records which markets it computed). A market whose run is not known (published before this
record existed, or older than 30 days) gets none of these: never the newest run of another
market or region in its place. It also names the app version, a hash of the exported rule
settings and a hash of the addon's own pricing settings.</p>
<p><b>Identity and link to the post.</b> A decision is &lt;install&gt;:&lt;session&gt;:&lt;seq&gt;
(a random id kept in the saved file; a new session at every login or /reload; seq counts that
session's records). The id is made before the post is sent and written into the post log entry,
so the app links each post to the decision it names (explicit). Only for a post log entry
without it (an older addon), a decision is linked for recovery when exactly one post fits it
(character and realm, post number, item, suffix, units, unit price, 5 seconds before to 30
minutes after the click) and no other decision fits that post; several posts or several
decisions make it ambiguous. Links are worked out again at every import, so a later candidate
can make a recovered link ambiguous; an explicit link never moves.</p>
<p><b>Import and acknowledgement.</b> Every import stores the records not stored yet (the same
record again changes nothing; every other content under a stored id is kept as a conflict,
never over the first) and commits with full disk synchronisation. If the journal import fails,
it is tried again at the next check even if the saved file has not changed. The next price
file lists the exact numbers stored, leaving out ids in an unresolved conflict; the addon
removes a record only when its exact id is listed, and keeps the newest 500 of those for 7 days
so that a database restored from a backup reads them again. Records the addon dropped before
a database was restored to an older backup are lost to that database (shown as unknown gaps
when later numbers exist).</p>
<p><b>Limits, coverage and switching it off.</b> At most 2,000 records wait for import (warning
at 75 %); when full, a post is never blocked and no waiting record is removed: the decision is
counted as overflow. Missing numbers are stored as gaps, with a known cause or unknown. Coverage
uses as denominator the posts whose post log entry says the journal was recording, whatever
happened to their records; it reports linked, unmatched, ambiguous, unknown execution, overflow,
unreadable and conflicting records and unexplained gaps. Zero unexplained gaps does not prove
that nothing was lost. /pbf journal off stops recording new posts only: waiting records are kept
and still imported and acknowledged.</p>
"""),
        ("pitbacktest", "29. Point-in-time backtest (Phase 0, PR 7A)", """
<p><b>What it is.</b> An offline tool (python -m auction_forever.pitbacktest &lt;backups folder&gt;
&lt;stamp&gt; --now &lt;unix time&gt; --days &lt;n&gt;) that replays pricing policies on your own
past posts and scores them on what happened. It only reads a backup (or an extract of one it
builds with --extract-to): it changes no price, setting, rule or database, and the app never
reads its results.</p>
<p><b>Opportunities.</b> Your posts of the window whose result is complete at "now" (every
unit came back by mail as sold or expired; mails after "now" are not read), each in the house it
was posted in (your house, else the only house of the market with data). Posts still listed or
with a cancelled unit are counted and left out.</p>
<p><b>Policies.</b> Observed: the price you posted. Champion: the cheapest other auction minus
1 copper, from the Price Broker search on screen at the click when it had answered. App
recommendation: the newest daily statistics picture the app had published before the post
(section 27). Nothing is optimised.</p>
<p><b>Strict and approximate.</b> The database records when an API picture was taken, not when
the app downloaded it. The strict replay therefore never uses an API picture. The approximate
replay assumes a picture available 0, 5, 15 or 60 minutes after it was taken (each reported
apart) and uses that picture's own cheapest price per item, so an auction missing from it is not
counted; only when those rows were not kept is the book rebuilt from first and last sightings,
and the decision says so. A decision never reads an auction's end, outcome, units left, cancel
signal or sale chance. Tests rebuild the database as it was at a cut time (and with pictures
removed by availability) and check that no decision changes.</p>
<p><b>Evidence.</b> Observed only when the policy's price is exactly the posted price, with how
the mails were tied to the post (confirmed by auction id, unique, or heuristic). Simulated
(commodities only): the whole stack sells when buyers took at least its units at a higher unit
price within the listing time, from auctions not identified as yours, in the same house; else
nothing sells and the deposit is lost. Censored: the listing time ends after "now", never counted
as unsold. Not simulated: gear, no listing time or house unknown. The same rule on the posted
price is compared with what happened (confusion matrix, accuracy against the majority class,
errors in units and gold). Differences are labelled "policy minus champion"; their interval is
sampling uncertainty only, and the simulator's error is reported apart. Simulated results are
estimates: no policy is declared better from them.</p>
<p><b>Corrections.</b> The baseline (S0) runs with every correction off and is checked against
the Selling results (a regression test of the same pairing). Reappearing auctions not counted
as sales (S1), sales capped at the units listed (S2) and both (S3) are flags of the replay, each
reported against S0. They change only the replay's sale windows, not the item statistics: their
effect on demand, chances and prices is a separate step (PR 7B).</p>
<p><b>Reproducibility.</b> The report records the source (whole backup or extract), "now", the
window, the code commit and a hash of each module, every value the replay uses, and a hash of
every input table, with a SHA-256 of its results: the same inputs give the same bytes. An extract
is resumed and replayed only when its manifest, its source's identity, the region, "now" and the
window match, and only once it is complete.</p>
<p><b>Three different times.</b> Decisions read only what was available at the post. Outcomes
are scored only for listing windows that ended by "now". The labels used to score them (ended,
sold units, last seen, cancellation signals) are the backup's final state: no older version of
a label is kept, so a result is not an exact reconstruction of what was known at "now". Sales
revised after "now" (an auction seen again or updated) are counted in the report; they may move
a score, never a decision. Your posts, mails and sellers seen in game count as yours only from
their time; your home house is taken from all in-game scans of the backup (retrospective).</p>
"""),
        ("correctionimpact", "30. Correction impact on the statistics (Phase 0, PR 7B)", """
<p><b>What it is.</b> An offline tool (python -m auction_forever.correctionimpact &lt;backups
folder&gt; &lt;stamp&gt; --work &lt;folder&gt; --scenario &lt;name&gt;, then --out &lt;report&gt;)
that recomputes the item statistics of a backup with the app's own statistics code, once per
scenario, each in its own throw-away copy of the backup, and compares them item by item. It
changes no price, setting, database or Data.lua, and the app never runs it.</p>
<p><b>Scenarios.</b> S0: the copy as it is. S0c (optional): S0 computed by the code that made
the stored statistics, when the backup is older than this code. S0r: the summaries of ended
auctions added up again, with no correction (the baseline of every correction, so that a
rebuild difference is never blamed on one). S1: auctions seen again after their end are
re-opened and end at the first picture after their last sighting, labelled by the app's usual
rule. S2: no auction sold more units than it listed. S3: both. All use the settings of the run
behind the stored statistics, with the clock frozen at its time.</p>
<p><b>Baseline.</b> S0 (or S0c) is compared with the statistics stored in the backup. A
difference is reported, never hidden: rows that differ only by floating-point rounding (another
platform's maths library, relative difference at most 1e-9) are counted apart, and the
exported entries are compared as the addon reads them.</p>
<p><b>Integrity.</b> Every scenario is bound to the SHA-256 of every byte of the three backup
files, the settings in effect (defaults included), the engine window and the label window, the
code and the environment; it is saved with a hash of its content (without the elapsed time) and
checked again before it is reused or compared, so a changed backup row or a changed result is
refused even when the backup's name is the same. A backup that holds data after the stored
statistics were computed, or statistics of different times, is refused. The work folder is made
by the tool, used by one run at a time, never overlaps the backup folder, and every copy is a
fresh folder deleted afterwards. The settings of the stored run are in effect for the
correction, the rebuild, the recompute and the export alike.</p>
<p><b>Impact.</b> For S1, S2 and S3 against S0r: absolute and relative changes per column
(median, P90, P95, maximum), and four layers: statistics changed, exported fields changed,
exported fields changed above analytical thresholds (a price by 1 % or more, a chance by 5
points or more, or a when / duration / reason field), and decisions actually taken (not
measured: the addon decides with the live auction house, which this tool does not replay). The
exported fields are the per-item Data.lua projection, not the whole historical file. The 20 most
affected rows; every changed row attributed to the correction that touched its item, or to
market-wide figures, and in S3 to one correction or to both together. The changes are also
split by liquidity (no sale, fewer than 5 auctions with a sale, then quartiles of units sold),
gear or not, items touched or not, market rows or region rows, with their concentration and
whether the changed decision fields sat near a threshold.</p>
<p><b>Validation.</b> Your auctions with a mail matched to an API auction are the truth for
their label (sold or not); the labelling rule reads no mail, so this is out of sample. Mails
are grouped per auction and only one mail for one auction of one house with a whole result is
scored; conflicting, duplicated, partial and house-ambiguous evidence is counted by reason and
left out. When no corrected auction has such evidence, the report says the correction has no
independent validation. Chances
are not scored: the recomputed statistics hold everything up to the backup, and scoring past
decisions with them would use later information. A change in the statistics is not an
economic improvement: that needs the replay and a controlled experiment.</p>
"""),
        ("journalcoverage", "31. Decision journal: every opportunity to its end (Phase 0, PR 8)", """
<p><b>The opportunity.</b> Price Broker Forever 2.10.0+ opens one opportunity the first time
you look at an item in its tab: one per character, market, item and suffix. It is the same
opportunity when you select the item again, the search refreshes, you switch tabs, close and
reopen the auction house or /reload; a change of the recommended price or kind counts a
revision. It is a new one only after it ended. Each opportunity ends with exactly one record,
and keeps its units: in the bags when it opened, added while open, returned (units of the
previous attempt that showed in the bags again), gone while open with no action seen, and at
its end (opened + added + returned - gone = at the end). These are counts, not units: the same
count does not prove the same units.</p>
<p><b>Five things kept apart.</b> The recommendation (what was shown: POST, WAIT, VENDOR, DE or
NONE, with its price, duration, quantity when it had one, reasons, settings and data
provenance, frozen when it was shown and kept for every record that ends the opportunity; what
was not known then stays empty) never stands for what you did. Explicit actions are attempts
the addon saw you make: POST or OVERRIDE (a post from the tab), VENDOR (you sold the stack at an
open merchant) and DISENCHANT (you sent the Disenchant spell on the one item you clicked for it).
An attempt ends the opportunity but is not a disposition: its execution comes later from
evidence only. A post as before (section 28). A vendor sale is confirmed only when the gold of
exactly the expected amount was expected by no other operation, came while the merchant window
was open, and the units left the bags; several operations expecting the same gold make it
unknown (the order they were sent in is no proof), and gold alone confirms nothing. A buyback
reverses a confirmed sale only once its gold went and the units came back, and only when one
sale fits (variants of one item and identical stacks stay unknown); each buyback is its own
attempt, the sales that fit are checked again when it settles, a sale is reversed at most once
and one return of units never settles two buybacks. A disenchant could be confirmed only when
that cast succeeded, the item clicked for it left its bag slot and the item count fell (moving
it to another bag never confirms); this confirmation is off until the in-game test J-15 shows
the game's events are reliable, so every disenchant stays unknown for now. VENDOR and
DISENCHANT evidence is not yet validated in the game. A cast with no
clicked item, a stale one or two different ones is counted as not attributable, never
recorded. Units of an attempt that failed, was not confirmed or was bought back are returned,
never new inventory; units of a confirmed attempt that the bags still show (the game confirmed
before the bags refreshed) are not new inventory either. Inferred: when nobody acted for 6 hours since the last look, or 24 hours
since it opened, and the units are still in the bags, the opportunity ends WAIT (a
recommendation was shown) or NONE (none could be given); "timeout_changed" when units came or
went meanwhile. This says only that the units were held, never that you chose to wait.
Unresolved: when the units left the bags with no action seen (mailed, banked, traded, crafted,
destroyed: never counted as a sale), observation was interrupted (the journal was off or an
older addon ran: no holding is inferred across that gap), another character's opportunity was
not seen for 7 days, or it was evicted from a full table of open ones (400). Opportunities
still open come with every import, so what stays unresolved is visible.</p>
<p><b>Parts and links.</b> Acting on part of the units (posting 5 of 20, selling one stack of
several) ends the opportunity; the rest opens as a new opportunity whose parent is the first.
Every opportunity names the previous one of the same character, market and item (kept 7 days),
so a WAIT followed by a post is two linked records. The same units can be in several
opportunities (two markets, sequential attempts): they are linked, never independent
observations. VENDOR and DISENCHANT are recorded only for items looked at in the tab.</p>
<p><b>Canonical state.</b> In the app, only the first content stored under a record id makes or
ends an opportunity; other content under the same id is kept as a conflict. Two records that
end one opportunity are a contradiction: both are kept, the earlier end is shown and the
opportunity is marked "conflict". Two open snapshots with the same last look and different
figures leave those figures unknown. Execution evidence of another kind of action (a spellcast
for a post, a buyback for a disenchant) makes the execution unknown. The end shown for a
contradicted opportunity is only a display convention: contradicted endings, decisions or
executions with a conflicting copy and execution evidence that does not fit are left out of
every clean count and reported apart, whatever the import order.</p>
<p><b>Three cohorts.</b> Opportunities opened in a period, records made in it and the attempts'
executions are different counts with different denominators; coverage reports them apart and
says what each cannot show (an opportunity ended by an attempt is not a disposition until it is
confirmed; folded overflow lines lose the action of their records).</p>
<p><b>Nothing lost silently.</b> When the journal is full, a record is counted as overflow by
action; an open entry that does not read is counted; a capture that cannot be attributed is
counted; opportunity numbers that never reached the app are reported. No gold, sale or value is
worked out for any action here: outcomes are PR 9's.</p>
"""),
        ("outcomes", "32. Outcomes and accounting: one pairing, versioned (Phase 0, PR 9)", """
<p><b>One pairing.</b> Every mailbox result (sale, expiry, cancellation) is tied to your posts by
one engine, on the same character, realm (when both are known), auction house (when both are
known), item and suffix. A mail gets one class: <b>exact</b> (confirmed identity: one auction id
on both sides, in one id namespace, with nothing else contradicting it), <b>unique</b> (a
heuristic match: exactly one post fits its evidence and has room for its units), <b>ambiguous</b>
(several posts fit, or mails contend for one post: no unit is given) or <b>unknown</b> (no post
fits; the failing rule is kept). Your posts carry the game client's auction id; a sale mail
carries an API auction id found by matching, and the two are not known to be the same id
namespace, so ids neither confirm nor exclude a pairing and no mail is exact today. Evidence: a
sale within 0.2 % of the post's unit price (a sale mail without a price is weaker evidence,
labelled so) between 10 minutes before the post and 2 hours after its listing ended; an expiry
within 15 minutes of the post time plus its duration ("residual" when part of the post had sold,
"full" otherwise); a cancellation inside the listing time. Decided in rounds, independent of
input order. Linking a post to an API auction (needed to check the API's labels) is a separate,
heuristic measurement and never feeds this pairing. The two older pairings (calibration and
Selling results) are unchanged; their differences with this engine are listed with a reason.
That API link uses only the houses of the post's own market and realm, is unique only when no
other post up to the cutoff also lists the auction, and compares only posts whose every unit is
resolved.</p>
<p><b>Outcomes in time.</b> Each post has an outcome at 24, 72 and 168 hours after it was made,
built from the mails received by then (event time). It is a reconstruction from the evidence
imported so far, not what the app knew at that moment: mails imported after the cutoff are
counted as late. An outcome is <b>provisional</b> until a day after its cutoff, then
<b>mature</b>, and <b>frozen</b> a week after its cutoff; only a version computed mature can be
frozen, so a late run never freezes provisional figures. Versions are only added (first, late
evidence, matured, a new pairing code). Units with no mail that can be given are unresolved,
never "not sold". Journal decisions take the outcome of their own post (and name its version);
the execution evidence used is the one recorded by the cutoff, so a later buyback never changes
an earlier horizon; decisions with contradicted evidence (the journal's conflict rules) or named
by several posts have no outcome values; vendor sales and disenchants stay operationally
unvalidated until the in-game tests pass; a disenchant never has a realized value; WAIT and NONE
are an inferred holding, not proof that the same units were held throughout. A frozen outcome is
never rewritten, but if its decision is found conflicted later it is left out of clean
validation datasets.</p>
<p><b>Per-post outcomes are not added up for money.</b> Each post uses its own cutoff, so one
mail can sit on one post at one cutoff and on another later. The accounting reconciles every
post and mail once at one common cutoff, where each mail, unit and deposit counts once (checked
on every report).</p>
<p><b>Accounting.</b> Layers, each with what is unknown reported apart and never as zero: gross
proceeds; proceeds after a known auction house cut; auction house contribution after the deposits
lost on failed listings; realized profit only where a purchase cost can be attributed. The
deposit of a post is split into returned (sold units: observed when the sale mail states it,
otherwise a proportional estimate), lost (expired or cancelled units, always derived from the
original deposit) and unresolved (unknown); when the mails return more than the post paid, the
deposit is contradictory and is counted apart, never clipped. The range of deposits lost holds
only for posts whose original deposit is known. A post is fully supported only when every unit is
resolved (none pending or unresolved) by exact or unique evidence and all its money is known.
Purchase costs come from one lot ledger over all history, per character (name and realm: the same
name on another realm is another character), item and suffix: each lot is used once, never for
units posted before it was bought, and craft purchases are treated as consumed. A lot with no
character is never used. A journal vendor sale is not validated in game yet, so it never uses a
lot cleanly: it holds the lot, and an auction sale that needs those units has an unknown cost.
Only sales whose mail arrived within the chosen outcome horizon are reported, the same units as
the realized figures; earlier sales still use their lots. Every such cost is an estimate (first
in first out on an incomplete inventory history); a profit is given only on units whose proceeds
are known; proceeds of units with no purchase behind them are not profit. Gold moved between your own characters and gold the ledger did not see are not income;
vendor gold is already in the cash flow and is not added again. The report names its scopes
(cash-flow period, posting cohort, outcome horizon, activity time; the evidence event cutoff,
when the evidence was imported and when the report ran are three different times; there is no
inventory snapshot) and shows concentration, independence of repeated posts (against a shuffled
reference, descriptive only), per-attempt vendor comparisons (never summed into liquidation
value) and negative evidence. The agreed North Star proxy is net auction house cash per logged-in
hour, purchases included; income per active hour (INGPAH) is not computable yet. Nothing here
changes a price, a recommendation or anything in game.</p>
"""),
        ("validation", "33. Validation baseline and experimental readiness (Phase 0, PR 10A)", """
<p>An offline tool builds, from one backup copied aside, the yardstick on which any later
statistical correction will be judged. One row per own post made by the outcome cutoff and
imported by the evidence-availability time, from the one reconciliation of section 32 at the
final outcome (168 h). Five times are kept apart: when the statistics were computed, when each
decision was made, the cutoff for outcome events, when the evidence was available, and the
retrospective vintage of the API's final auction table. The backup must hold nothing later than
the stored statistics and one statistics vintage only (the check of section 30); otherwise the
app's behaviour is refused as a baseline, never silently filtered. An API auction that ended
after the cutoff counts as still open then; an API label is always the final, retrospective
one.</p>
<p>Each row has separate axes, never merged into one grade: how the post's mails were tied to it
(exact, unique, ambiguous, unknown, pending), how it was tied to an API auction (heuristic
unique, ambiguous, none: never confirmed today, and always by region, house and auction id
together, never by the id alone), whether its outcome is complete, censored or unresolved, and
whether its journal evidence is clean, conflicted or operationally unvalidated (vendor sales,
disenchants). The API label is checked against your own outcomes at nested levels; the level
that needs a confirmed post-to-API identity stays empty.</p>
<p>The baseline is frozen with fingerprints of every input byte, the code, the full effective
settings (defaults included), the five times and the dataset's own hash: two runs give
identical files. The app's stored statistics are kept apart from a reconstructed projection of
what they would export (not the Data.lua the addon loaded), from the limited price replay of the
point-in-time backtest, and from the full economic Champion, which is not built yet. Earlier
reports are used as the same baseline only when their content hash, backup bytes, region,
statistics time, recorded and effective settings, engine and label windows all match, the
backup passes the time check, and the settings were verified independently of the report
(settings copied from the report itself agree by construction); otherwise they stay historical
references.</p>
<p>A selection report compares each validation subset with all your posts (standardized
differences, nominal Wilson intervals and item-cluster bootstrap intervals), and describes how
far the gear mix, duration and other traits explain the gap between linked and unlinked posts.
A feasibility table gives, for each planned correction, its design (paired or independent), the
sample, the clustering, an exact power check for rare events, whether it needs a confirmed API
identity, and a verdict computed from the data. A probability recalibration is scored only on
decisions that showed a chance, followed the recommendation at the same price, quantity and
listing time as the post, used data computed and published before the decision, and have a
mature, complete, clean outcome on which the chance's event is decided; it is counted and
judged per horizon, never pooled, with a precision target kept apart from the size needed to
detect an improvement. Whether a chance means every unit or at least one unit sold is not
established, so only observations where both readings agree are used; a listing still open at
the horizon counts once later evidence decides it. An economic comparison is declared ready
only when every component exists and is covered over the eligible opportunities: the full
Champion, recorded Challenger recommendations, linked acquisition costs, established activity
time and operational acceptance. Proxies (an arms field, one observed auction-house interval,
first-in-first-out cost estimates) are shown but never count as coverage. Every figure is a planning estimate on an already examined
backup (exploratory); a confirmatory test needs a later, prospective sample, a frozen item
split and a reading date fixed in advance. Nothing here changes a price, a statistic or
anything in game.</p>
"""),
        ("reappear", "34. Auctions listed again after they ended (A2-01, Phase 0, PR 10B)", f"""
<p>When an auction is missing from one download, the app ends it at that download and guesses
its outcome from the time it had left: with hourly downloads an auction with 2 hours or more
left counts as sold, and its units are added to the hour's sales. Some auctions are missing
from one or a few downloads and then listed again (on your house, 29,751 auctions over two
weeks, about 2 % of the endings of 80 downloads). Until now the app kept the first end and its
sale, never saw the real end, and added every later purchase on top (an auction could look as
if it sold more units than it listed).</p>
<p>With {v("reappear_fix")} on, an ended auction listed again in the next downloads with the
same item, suffix, variant, unit price and no more units than when last seen is re-opened
before the download is compared: its first end and the units counted then are undone, it ends
when it really disappears, and purchases made meanwhile are counted in the hour of the download
that saw them. An id listed again with another item, price, variant or more units is never
merged: it is recorded as a conflict (one record per run of downloads), and that id is never
re-opened automatically afterwards. An auction whose first end cannot be undone exactly is left
as the old code kept it. These re-openings cannot be undone from their record (they change how
the whole download was compared): to go back, the setting is turned off and, for the old
database, the backup made before turning it on is restored.</p>
<p>The auctions already stored are repaired by a separate, explicit command (never
automatically), only with a verified backup made just before. It ends each one at the first
download after it was last seen (a reconstructed outcome, never confirmed by the game; its
cancellation is left unchecked) and only where the units counted at the first end are known:
exactly for a "sold" end (sold = bought before + counted at the end + bought after), for
another end only when nothing was ever bought. Units bought after the first end are known but
not their hour: they are put in the hour of the new end (an estimate). Rows without that
evidence, and known conflicts, are recorded and left alone. The repair is refused unless the
backup has every part of the database, each passes an integrity check, and it holds the same
downloads and the same rows to repair. A repair can be undone exactly only before the next
download, or the undo is refused before anything changes (when any download came in after the
repair, one of its auctions changed, a row was deleted by the retention, or an hourly total
would go below zero); adding up the daily sums again does not prevent it. Every change and
every undo is recorded, and the daily sums of the days it touched are added up again, but only
for days whose ended auctions are known to be all still stored: the app now records where the
retention deleted, and on an older database the earliest days are of unknown completeness. The
other days keep their sums and are listed as not redone.</p>
<p>Before turning it on, a baseline records every violation already present (auctions ended
and seen again, more units sold than listed, open auctions with an outcome, negative hourly
sales); afterwards new and worsened violations are told apart from the old ones, and without a
baseline the check is "not measurable", never a pass.</p>
<p>Off by default; turning it on, and running the repair, are separate decisions after review.</p>
"""),
        ("truthset", "35. Duplicates and the truth set of your results (Phase 0, PR 10C)", """
<p>Several parts of the app pair your posts with your mails, each in its own way: the
calibration of the sale chances (one mail per post, same quantity), Selling results (units
first in, first out) and the outcomes of PR 9 (one engine that never forces a pairing and
tells exact, unique, ambiguous and unknown apart). Other pages count the mails directly.</p>
<p>An offline check (python -m auction_forever.truthset, on a copy of a backup, nothing in the
app changes) runs the three pairings on exactly the same posts and mails and reports: mails
read twice or identical mails close together (kept, never deleted: each cluster is judged by
whether your posts can hold all its units), posts sharing a key or an auction id, how each
pairing conserves mail and post units and attributes the sale money, every post on which the
pairings disagree and why, the sale-through rate each pairing gives, and a truth set with one
row per post and per mail and an explicit evidence grade (confirmed, heuristic complete or
partial, ambiguous, unresolved). It also stores every post and mail again through the app's own
import to show that importing twice adds nothing. No page is moved to the new pairing by it.</p>
<p>The check also reproduces the real calibration cases and the real Selling results page with
their own windows, markets and order, and shows they are identical to what the app computes.
Each cluster of identical mails is judged mail by mail: every mail must fit, whole, a post
that still has room; "feasible" means the mails can be distinct sales, not that they are. The
sales the calibration adds from the auction data are classed as API only, of a post the
calibration never paired, a possible overlap with a paired post, or a supported duplicate
(only when the same listing is linked both ways). Each post of the truth set keeps separate
columns for matched units, complete, mature, full sale, partial sale, complete non-sale,
conflict-free yes/no outcome and forecast eligibility, and the post each pairing gave every
mail to. A mail split over several posts is not counted twice as long as its units and money
add up. The main reading, the re-import check and the A2-01 scenario each run on a fresh copy,
and the result carries a hash of the main analysis and one of the whole report (scenarios
included), apart from the time it was computed; the three copies must hold the same inputs.
A post with an unresolved import collision or a decision conflict is never a clean yes/no
outcome, and the eligible sample is the posts that are complete, mature, yes/no and
conflict-free all at once, counted post by post (adding up each column alone overstates it).
This is eligibility of the past outcome, not of a forecast shown at the time.</p>
"""),
        ("selectionbias", "36. Does the calibration sample represent what it predicts? (Phase 0, PR 10D)", """
<p>Your own results correct the sale chances: each post paired with its mail becomes a case
(weight 5, halved every 21 days), and for each horizon (2, 8, 24 h) it says sold within the
hours (1), not (0), or nothing (censored). An offline check
(python -m auction_forever.selectionbias, on a copy of a backup, nothing in the app changes)
rebuilds the cases each consumer used in the last statistics run exactly as it runs: items
without a model are skipped before the pairing (so their mails stay free for other posts),
only the posts and mails imported by the run time count, and every case has its own id (a sale
seen only through the auction data is its house, auction and mail). Matching the totals the run
stored is reported apart from matching today's code: equal totals do not prove the same cases.
The model list of that run is not stored and is rebuilt from the stored statistics.</p>
<p>The chance is a forecast of one event: the whole stack sells within the hours while it is
listed for at least that long (the app's advice lists for at least that long). Three outcomes
are kept apart: A, sold within the hours with the listing you actually chose (an earlier
expiry is a failure); B, the model's own event (listings shorter than the horizon left out,
whatever happened); C, the rule in use today (a shorter listing counts only when it sold).
B is the outcome the calibration should measure; A judges the listing choice; C is kept only
for comparison. A sale is read as happening during its listing, even when its mail came later
(about an hour later is common); when the evidence cannot place a sale before or after the
horizon, it stays undetermined and is shown as a range, never given a made-up time. Any unit,
the whole stack and the share sold are separate; a post whose mails could belong to another
post is never counted, whatever it shows; a cancellation before the horizon is never a failure
to sell under A and B. The gear plan's chance is a different number (how often this item and
suffix sold within the hours in its history, whatever the price) and is judged on its own. A horizon is mature once a sale inside it must have
mailed (the horizon plus 8 hours), whatever the outcome; other margins and sales earlier than
their mails are shown as sensitivities. Both pairings (the calibration's own and the unified
engine) use one common population: your market, the window, evidence available at the run
time (mails without an import time included), no unresolved import collision or decision
conflict; every post left out has its reason.</p>
<p>The same frozen cases are recounted under every combination of the pairing, the sales seen
only through the auction data (all, without the possible overlaps, none), maturity and the
outcome rule. For each choice it reports the change alone (intervals that resample whole items,
and whole item variants), the change when it is the only one undone, and its share averaged
over every order, only when every order can be computed; an interval with too few clusters or
too many failed resamples says "not evaluable". It also reports how often a post reaches the
calibration by outcome and group, how often a post can be linked to an auction of the
downloaded data, how late the sale mail is, worst and best cases with unknown or conflicting
outcomes, and how repeated listings weigh. All of it is descriptive: the chance shown when you
posted was not recorded, so Brier, calibration error and the effect on the fitted corrections
are not evaluated, and a promised value close to an achieved one is not evidence of
calibration (the populations differ).</p>
"""),
        ("labelintegrity", "37. How reliable are the sold, expired and cancelled labels? (Phase 0, PR 10E)", """
<p>Every auction that leaves the downloaded data gets a class: sold, expired, cancelled or
unknown. Sold or expired comes from its time left against the gap since the last picture; an
unknown counts as sold by its sale chance from the exact clock. A sale becomes a cancellation
when, in the same picture, a new auction of the same item and suffix holds exactly the quantity
left at the same or a lower price (relist), or when an auction listed before is cheaper (at most
0.95 of its price, undercut). The data has no seller, so a relist is a guess.</p>
<p>An offline check (python -m auction_forever.labelintegrity, on copies of a backup, nothing
in the app changes) keeps three layers apart: what the pictures show, the class of each auction,
and whether a class may become a label for the sale chances. It runs the relist test also at
the last picture where the auction was still listed (when no relist can have happened yet), for
every disappearance whatever its label, and reports four states (a candidate at the end or not,
before or not); an auction seen in only one picture has no 'before' and is never read as having
no candidate. These counts describe how often the test fires by chance; they are not the share
of real relists. It recounts the units under alternative rules, each alone, together and each
left out once: a relist with weaker evidence either goes back to the first inference (sold) or
stays uncertain (neither sale nor cancellation, counted between 0 and all its units); units
bought while the auction was listed never move; an unknown's class and the weight used for its
units are kept apart (weight 0 when a relist candidate exists is a policy choice, not a
correction; no sale at all is the lower bound). It runs the approved repair of auctions that
came back (A2-01) on its own copy and compares it with simply leaving them out. Your own linked
posts are compared with what your mails say, in the population of the calibration check (PR
10D), with expiries, cancellations, unresolved and ambiguous posts apart and every denominator
shown (a selected sample: sold posts are linked less often). For the calibration label (target
B) it separates a listing too short for the horizon, an outcome the evidence settles, one
settled only by assuming when the sale happened, and one that stays unknown; no recorded
forecast exists yet, so none is eligible as a forecast.</p>
<p>The same rules can be run through the statistics engine of the correction-impact check
(python -m auction_forever.correctionimpact ... --scenario LS / LU / LZ / LN / C1 / C2 and their
leave-one-out runs, then python -m auction_forever.labelintegrity impact): each on its own copy,
with the same inputs and settings, against the rebuilt baseline, showing what changes in the
statistics and in the exported fields, by gear, liquidity and directly touched items. A second,
conservative set (python -m auction_forever.labelintegrity retention --scenario R0 / RLS / RLZ /
RC2) adds up again only the summary days whose completeness is established and keeps the stored
sums of the others. The report reads each set of runs only after checking that the code that
made them is the one they record, and that every part of the code reachable from the scenario
computation is unchanged in the code making the report (codeidentity): a later change to the
report alone is listed, a change to the computation is refused. Counts name their population
(statistics rows, market rows, exported entries), probability changes are given in points, the
score against your sale mails counts recognised sales (it is not an accuracy), and a row is
called robust only across the assumptions tested. An exported chance is not a forecast you were
shown, and a changed decision field is not a decision you made. None of these rules is used by
the app.</p>
"""),
        ("demandfactors", "38. Why is all demand multiplied by one number? (Phase 0, PR 10F)", """
<p>Every market's sales per hour can be multiplied by one global number: the sale check
(on by default) times the hidden flow (off by default). The sale check takes your Price Broker
posts whose game auction id is an ended API auction and divides your true sales by the auctions
the app counted as sold; it is used once at least 30 posts qualify, clamped between 0.5 and 2.
The hidden flow adds the units of in-game listings no API picture held within 2 hours, times an
assumed sold share of 0.5, per scan, over the units sold per hour.</p>
<p>An offline check (python -m auction_forever.demandfactors, on copies of a backup, nothing in
the app changes) reproduces both stored numbers and splits them. On the backup of 13-12-2026 the
stored sale check (1.33) came from auction ids guessed for quick consecutive posts; with only
sure ids, as the app requires since PR 4, three posts qualify and no factor is applied. It comes
back by itself once 30 posts with sure ids fall in the window. Its denominator leaves out the
auctions with an unknown ending, which the statistics already count by their sale chance, and
most of its size comes from true sales the relist rule labelled cancelled: with a strict relist
rule it is 1.03, with the unknown weights in its denominator 0.95 (95 % interval 0.81 to 1.11).
It only sees auctions the hourly pictures saw, so it cannot measure sales they missed; a sale
reaches it less often than an expiry. It differs by kind (commodities more than gear) and its
posts barely cover large commodity stacks. The hidden flow's stored 1.18 comes from per-scan
counts kept from older data; recounted it is 1.11, and since the sold share cannot be measured
it is a range from 1.00 to 1.22. The check also recomputes the statistics with each factor mode
through the unchanged engine and reports the direct change in sales per hour apart from
everything derived from it. None of this changes a factor or a setting of the app.</p>
<p>Version 2 (after review). The check counts accepted joins between a recorded id and an API
auction, not confirmed identities: nothing compares item, suffix, quantity, price or timing, so
reaching 30 sure ids would switch the factor back on without 30 confirmed observations. The
analysis now grades every recorded id against the API (searched in every house of the region),
shows that the identity rule does not change the mail pairing on this backup, and recomputes
each auction's contribution with the statistics' own rule (kpis unit query: the exact clock
weight, the 2-hour gap rule, unclamped), keeping auction counts apart from unit volumes: the
weighted ratio is 0.93 in counts and 1.06 in units on the same auctions, and 7 of the 189
checked auctions are never counted by the statistics. The hidden-flow counts are listings seen
in scans, not sales: 11 % were already in the previous scan, the scans are 0.3 to 8 hours apart
although the formula reads each as one hour, and 1.00 to 1.22 is only what the formula gives
for sold shares 0 to 1. Every engine run sets both factors explicitly, adds the C2 labels with
both factors neutral and the hidden flow with recounted scans, and the main runs are repeated
adding up only summary days of known completeness. A separate, minimal change that keeps the
applied sale factor at 1 while still computing it is proposed, not made.</p>
<p>Version 3 (final review). The check now reads only the houses of your market (server type and
faction), as the statistics do, instead of every house of the region; the identity search stays
wider on purpose. The engine comparison with the earlier label baseline first proves where that
baseline came from (its content hash, scenario, inputs and settings) and compares rows in both
directions; only a proven, identical baseline counts as a match. Changes that reach prices,
chances or durations are called indirect effects of the engine, not refits, since the comparison
does not show how they arise. A factor of 1 is the reference for experiments, not a proven best
value.</p>
<p>Safety change (after section 38's review). The sale check's factor is no longer applied at
all: the statistics multiply the demand by 1 whatever the number of checked auctions, and the
setting that switched the correction on is gone (a saved value of it is ignored). Before, the
factor would have switched itself on at the 30th accepted id join, without 30 confirmed
observations. The check still runs and records the raw ratio, the candidate between 0.5 and 2,
the applied factor (1), the number of auctions and the reason the candidate is not applied.
The hidden flow is unchanged (off unless switched on). The Reconfigure plans of the sale check
and of the hidden flow only explain what was observed: they propose no setting, since neither
check can validate a change (the sale check cannot identify hidden sales, and how many of the
hidden listings were bought is not known). A sale check row written before this change says
nothing about whether its factor was applied then, and is shown that way. When the check cannot
read its evidence it says so, instead of reporting an empty sample.</p>
"""),
        ("readiness10g", "39. Can the chances to sell be checked yet? (Phase 0, PR 10G)", """
<p>Before any correction of the chances, the app must be able to check that the chances it
showed came true as often as they said. This is an offline check, run on a copy of a backup;
it changes nothing in the app.</p>
<p><b>What a chance claims.</b> The chance shown in Price Broker for a decision is the chance
that a listing at the recommended price, of the usual stack, at least h hours long, sells every
unit within h hours. Price Broker records it only when you post at that price, quantity and
duration, and only for your "Sell within" hours. Gear chances (the history of an item and
suffix) are never recorded as a decision chance, and the source of a chance is not recorded.</p>
<p><b>How an outcome is decided.</b> Only listings of at least h hours count. Every unit must
sell within h. A sale happened after the posting, no later than its mail and never after its
listing ended; no sale time is made up. A sale whose mail came after h may have happened before
or after h: it is not counted as a failure but kept with bounds 0 and 1 (assumed mail delays
are only a sensitivity). A cancellation known to be before h is left out and counted, and an
unclear mail-to-post link is never an outcome.</p>
<p><b>When it can be scored.</b> The design is fixed in advance, frozen by its hash and read
only under an approval file that sets the start and reading dates, the allowed versions (listed
one by one: an empty list allows none) and the proof that the Decision Journal was accepted as
working. That proof is a document whose fingerprint (SHA-256) is checked, not just named, and
the whole approval file must be recorded as approved in a reviewed change; a file that is only
well formed authorises nothing. The data-time checks must pass, or nothing is read. Before
scoring, every recorded chance goes to one group: exploratory (before the start), outside the
window, not compatible, or confirmatory; only the last is scored and every group is counted, so
old records never block a valid new group. One decision can carry several horizons, but each
chance (decision, horizon, kind) counts once. Each decision must pass strict checks:
a journal version that records the chance's source and stack size, every data time present and
in order, the post executed and linked explicitly, the same character, market, item, price,
quantity and duration, no conflict, known import times. Then, per horizon, at least 385
decisions times the effect of repeated items and days, 20 items, 14 days, at least 20 sales and
20 non-sales and few uncertain sale times. The Brier score (with its exact bounds over the
uncertain outcomes, shown apart from the score on the known outcomes), the calibration (whose
bounds follow those of the sale rate) and the discrimination get intervals that resample whole
items and days. Counting cancellations before h as failures is a sensitivity. Otherwise the answer is "not evaluable" with its reasons. No correction is
chosen on the data that scores it.</p>
<p><b>Today.</b> The Decision Journal exists since Price Broker 2.8.0 (2.10.0 widened it), but
no version yet records the chance's source and stack size, so no decision can be confirmatory
evidence, and the last backup has no journal decision at all. Gear chances are never recorded.
At the current posting pace even an extended journal would need months of decisions per
horizon (conditional estimates). The Reconfigure advice of the backtest, holdout, tiers and
promised checks rests on evidence this check does not yet accept; the intrahour timing advice
is an operational setting, reviewed apart (audit report 26).</p>
"""),
        ("evidencecenter", "40. Test evidence and the Validation Center (10G.2-A)", """
<p>Price Broker Forever keeps two small diagnostic rings in its saved file: the buy trace (every
step of a Broker Buy purchase, and the <code>/pbf mark</code> markers) and the event trace
(auction house events while <code>/pbf trace on</code> is set, and the markers again). Each
holds at most 300 rows and drops the oldest row, without telling anyone, when it is full. The
app imports both rings from each saved file, so the evidence of an in-game test no longer needs
a manual copy of that file.</p>
<p><b>What a row is, and what it is not.</b> A row has its time (whole seconds), the game's
<code>GetTime()</code> (which restarts with the game) and an event with its values. It has no
install, session or sequence number, so the app gives it a <b>content fingerprint</b>: the
SHA-256 of the account folder, the ring, the two times, the event and its values. That is not
an exact event identity: two identical events in the same second have one fingerprint, and
how many times it appears is kept as positions, never as made-up identities. Two rows with the
same times and event but different values are both kept as a <i>possible</i> collision. A
row with a fractional or impossible time, or values that are not plain numbers and text, is
rejected with its reason and a short copy; the other rows of the file are kept.</p>
<p><b>One saved file = one observation.</b> For each ring of each file the app keeps which
rows sat at which position (so what a file contained can be rebuilt) and compares that list,
in order, with the newest accepted observation of the ring (its <i>head</i>). The head's rows
followed by new rows, possibly minus rows evicted from the front of a full ring, is consistent
with no loss between the two files. A full ring the first time, a full ring with nothing in
common with the head, a ring that emptied or a ring with nothing in common with its head is a
<b>possible loss</b>: a flag, never a number of lost events. Only a file that shows the head's rows followed by
newer rows replaces the head; an older or restored file, a file with only part of the head's
rows and nothing newer, an empty ring, or a file that shares rows with the head out of order
never does (each is kept as found and reported). No possible loss
found does not mean the evidence is complete, and rows written after the game last saved its
file (a crash, a power loss) cannot be seen.</p>
<p><b>Its own processing state.</b> Each saved file has an evidence state (ok, error, gave up)
apart from the app's other imports. A failure is tried again on the same file, without a new
/reload in game, up to 3 times; a file that cannot be read (missing, locked) is shown as such,
apart from its last successful import, and never as verified from the current file; a new
import version interprets the current files again (earlier observations are never rewritten). The rows and the state are committed together. Accounts and installations are kept
apart; a copy found outside a WTF account folder is an unknown source, never merged with
another. Nothing is deleted automatically.</p>
<p><b>Earlier test results</b> (Phase 0 and the Decision Journal sessions) are stored as
<b>project reference data</b>, the same in every database: not tests run on this
installation. Each keeps the word it was recorded with, its document, how it was checked, how
much of the case it covered and what still needs operational verification. A historical pass
or N/A is not a current acceptance, and a later incomplete attempt never hides an earlier
result. Acceptance comes later, with the verdicts of the Test Center.</p>
<p><b>The Validation Center</b> (Data &amp; health) shows these results, the imported evidence
(or that it is unavailable, not imported yet or failed), possible losses and anomalies, the
Decision Journal coverage of the last 7 days, the versions and, on request, the readiness gate
on the current data (display only; a result computed for another region or before the data
changed is marked as such). It reads only. Readiness, operational acceptance and experiment
progress are always shown apart, never as one percentage.</p>
"""),
        ("testcenter", "41. The guided Test Center (10G.2-B)", """
<p><b>The test catalog</b> (docs/audit/tests/catalog.json, embedded in the app) describes each
in-game test: its execution type (immediate, multi-step, across an expected reload, across a
logout or characters, waiting for an event or for time, desktop only, with another player,
visual), its prerequisites with their origin, its steps with the reload rule of each
(expected, allowed, not allowed) and the events it needs to capture, the questions for the
player and the names of the technical checks. The app refuses a catalog with an unknown type,
check, capture family or field.</p>
<p><b>Preparing a session</b> (Validation Center, Prepare test session) picks the tests the
game offers next. Tests that conflict (for example one that switches the decision journal
off) never share a session. The app's planning checks (for example: the item was in the bags
at the last import) are frozen with the time of preparation and shown in the game as
"at planning"; they never block a start. The session reaches the game with the next price file
(<code>tests</code> in Data.lua), one packed text per test.</p>
<p><b>In the game</b> (Auction Forever window, /af), every required prerequisite is checked
again when Start is pressed ("checked now"); a player confirmation is recorded as a statement
("you said"); what cannot be checked is shown as "not verifiable", never as satisfied. A check
that can only search a bounded history (the decision journal keeps at most 400 closed items
for 7 days and does not know when it was off) answers "not found in the kept history", never
"absent": it is satisfied only together with the player's statement named by the catalog, and
labelled so. A run has an identity install:session:r&lt;n&gt; that survives reloads and follows
the exact definition it started with (kept by its content hash), even when the app prepares a
changed one. At each finished step and each reload it writes a checkpoint (the run keeps the
newest 8, without loss). A step that ends with a reload is finished only by the reload; a wait
for time only after its hours by the game's clock; a wait for an event by the player saying it
happened (recorded as a statement). A reload during a step that does not allow it makes the
run interrupted; a new login where a reload was expected, a resume after an interruption and a
resume on another character or market are recorded as deviations and shown. Resume rechecks the
standing prerequisites and the conflicts with other open runs. After a load, a running run
continues only once the world is entered and the same checks pass: the game must say it was a
reload (a new login completes the step with a deviation; an unknown load kind never completes
it and pauses the run), the character and market must be the run's own (except in tests across
characters; otherwise the run is interrupted), and the standing prerequisites must hold (one
that fails interrupts the run; one the game cannot answer yet holds the continuation, and Done
waits, until it can be checked). Answers survive reloads; an unanswered
question is recorded as missing. Runs expire at their deadline at any time. Pause and
waiting stop the capture. The event trace is switched on only for steps that ask for it and is
put back afterwards (or recorded as a conflict if the player changed it meanwhile).</p>
<p><b>Evidence</b> is a buffer of its own (<code>PriceBrokerForeverDB.tc.tev</code>), apart from
the diagnostic rings: one text per record, <code>install|session|seq|run|kind|at|t|payload</code>,
with seq growing by one per record within a session, so a missing record is a visible gap.
Structural values are encoded without loss; a captured value longer than 120 bytes is cut at a
whole character and marked, and missing, unsupported or dropped values are marked as such. Any
change of a run gives it a new revision. A capture callback that fails, and an event or
function the game does not offer, are recorded on the run. At
most 2,000 records wait for the app; when that many wait, the capture of event details stops
(the run's evidence becomes incomplete and says how many were not captured) and no record the
app has not stored is ever removed. The app imports the records with their exact identity:
the same identity with other contents is a conflict, kept apart and never acknowledged, and
shown on every run it concerns (the stored record's run and the other content's run, in either
import order; a definition conflict on every run that names the definition). A record listed
twice is acknowledged once; one listed with two contents is not acknowledged.</p>
<p><b>The receipt</b> (<code>receipt</code> in Data.lua) lists, per installation and from the
newest file that held it, each record the app stored with exactly the same content (its seq
and a content hash, computed the same way in the game and the app; a content check, not a
cryptographic hash) and each run revision likewise. The addon removes a record only when its
identity and its hash match; the same identity with another content is kept and shown. A
malformed receipt removes nothing. The game shows
each record as recorded (not saved yet), saved (waiting for the app) or received by the
app.</p>
<p><b>Capture problems are not coverage.</b> The Validation Center lists, for each run, every
known reason its evidence may be incomplete or contradictory, by class: missing capture windows
(a step that should have captured and has no capture window, records not captured, capture
errors, events the game could not capture), missing control records (start, step, step done,
end or deviation records, control records lost), records missing inside the run, values cut,
of unsupported type or dropped (counted per kind), contradictions (conflicts, records after the
end) and runs that ended abandoned or expired. "No capture problem detected" only means none of
these was found: it is not coverage and not sufficient evidence. Assertion coverage is not
evaluated in 10G.2-B; each negative technical check of 10G.2-C must establish the records,
capture windows and values it needs itself.</p>
<p><b>Doing the steps never passes a test.</b> The technical checks, the player's
observation, the independent review and the Product Owner's acceptance are separate
dimensions (delivery 10G.2-C).</p>
"""),
        ("verdicts", "42. Test verdicts, evidence packages and test contamination (10G.2-C)", """
<p><b>Assertions.</b> Each technical check named by the catalog is an assertion of the app's
assertion engine (version <code>10g2c-2</code>), with its own version, the evidence it needs
and its answer: pass, fail, inconclusive or not applicable, always with the reasons, the
records used and its scope. A missing record, an unreadable record, a contradiction or an
engine error makes it inconclusive, never pass. A check the engine does not implement yet is
reported as "not implemented" (inconclusive), never as passed or skipped.</p>
<p><b>Capture intervals.</b> For an assertion about a capture family the app rebuilds, from
the run's own records in order, every interval in which a step that captures the family was
active: from the record that made it run (the step, a resume, a continuation after a load) to
the record that ended it (step done, pause, interruption, the end of the run) or the end of its
session at a load. Paused, waiting, held and interrupted periods are outside the scope. Each
interval must be covered, from its start to its end, by a capture window that names the family;
a capture switched off before the step ended, a window naming other families, a detail record
before the window opened, records missing inside the interval, a full buffer or a capture
error leave it not established. The game's capability for the family must be known: unknown or
none is never enough, and a partial family is enough only when the functions the game does not
offer are named and none of them is needed. A continuous sequence of records alone never proves
that a family was captured.</p>
<p><b>Negative assertions</b> (for example "no auction was posted", "no record was written",
"no record is missing") never pass because an event is absent: only when the coverage of all
their intervals is established. A positive observation makes them fail even when the coverage
is incomplete. The post log is a second check only inside the active intervals, for the run's
character and market: a post during a long wait or on another market is shown as not
attributed, never counted against the test. The Decision Journal checks also require that the
journal was recording (its installation imported, no unresolved gap, the catalog's "journal is
recording" prerequisite checked in the game).</p>
<p><b>Six dimensions, never one score.</b> Execution (the steps; done is not a verdict),
evidence (complete, incomplete or lost), technical (from the assertions; a deviation the test
does not expect, or an execution that did not finish, turns a pass into inconclusive), the
player's observation, the independent review and the Product Owner's acceptance. Every question
of the definition is required: an answer counts only when it names one of its questions, once,
with a valid answer, and the game's observation record carries the same question and answer;
missing or unsure answers keep the run pending, and a test without questions has no
observation. The label is derived for display, with the next action. <b>Passed</b> needs all
of: execution done, complete evidence, a technical pass (or, for a visual test, the observation
as expected), the required answers as expected, an approved independent review and the Product
Owner's acceptance, both of the current evidence package, and that package's folder verified
now. An acceptance is of the release the run was made on: a run on another Price Broker version
is shown as passed on that release, not on the installed one. When the observation and the
technical result disagree, a review is required. A technical fail stays a fail: "accepted with
known failure" is an exception, not Passed, and needs a reason, its scope and the limitation
accepted; not applicable needs a reason and is not Passed.</p>
<p><b>Evidence packages.</b> Build evidence package freezes one run in a folder
<code>evidence/runs/&lt;run&gt;/&lt;id&gt;</code> next to the database, from one read
transaction: the raw records, revisions, receipts, conflicts, source file names with their
sha256, the exact definition, and every database read of the assertion engine with its exact
rows (<code>raw/inputs.json</code>: the query is its scope and provenance); the full assertion
output, the verdict and the evidence state (derived); a readable summary and a manifest listing
every file with its sha256. The package's identity is the sha256 of its manifest; a folder is
never overwritten; the assertions can be evaluated again from <code>raw/inputs.json</code> alone
(reproduce). Any change of a material input or of the engine makes the next package a new one
that names the one it supersedes: earlier reviews and acceptances are kept, shown and not
carried over, even when the short result did not change. The app verifies a package (folder,
manifest identity, safe relative paths, every file's hash, no unlisted file) before showing
Passed and when it reuses one; a missing or damaged folder is shown as such. The hashes show
that the files did not change after the package was built, not that the game's records are
authentic. Reviews and acceptances are recorded by the Product Owner, bound to one package by
its identity (shown, copyable, with its folder); the app never records one by itself.</p>
<p><b>Test contamination of the Decision Journal</b> (version
<code>10g2c-contamination-2</code>). <i>Ordinary</i> means established ordinary play: the
decision's session is in the stored Test Center evidence and closed by a later stored session
of the same installation (only then were all its records in an imported file; a newer import
of an older, restored file closes nothing), with no record missing, unreadable, in conflict or
dropped and no run with lost control records. Otherwise the decision is <i>unknown</i>, as are
all decisions of addons before 2.11.0. <i>Test</i>: made while a step was active in the same
installation and session. <i>Possibly contaminated</i>: its opportunity was opened during an
active step (any session); its item is named by a run of the same character (during the run and
after it); units of its item were bought during a test (no carry period ends this until
Decision Journal v3 can trace units); a run that can change the game state and names no item
was open; or its pricing settings differ from those before a run and had not returned. Waiting
and paused steps are not active. Counts are kept per class and per reason against the original
number of decisions. Preregistration v4 (readiness version 4) adds "test contamination" to the
confirmatory checks; it is a draft until it is reviewed and approved, and no confirmatory
window opens before that.</p>
<p><b>In the game</b>, the Auction Forever window has a read-only Results page with the app's
verdicts of the newest 30 runs (<code>verdicts</code> v 2 in Data.lua): the test's code and
title before the run, the time the app published them, status as a mark and a word (in the
shared style's colour), what makes a result stale (the run changed after the app checked it,
another release, an outdated or damaged package) and the next action. Nothing there can accept
or review a test, and a missing or malformed verdict part never stops the prices.</p>
"""),
        ("synchealth", "43. Synchronization and system health (10G.2-D)", f"""
<p>Evidence and prices travel between the game and the app in steps, and each step is seen in
one place only. Data &amp; health &gt; Sync &amp; health (and, in the game, the Sync &amp;
health section of the Auction Forever window, <code>/af sync</code>) shows each step with the
time it was observed, or says that it was not observed. Nothing is real time.</p>
<table border="1" cellspacing="0" cellpadding="3">
<tr><th>#</th><th>State</th><th>Seen by</th><th>How</th></tr>
<tr><td>1</td><td>Recorded, not saved yet</td><td>game</td><td>records of the current
session</td></tr>
<tr><td>2</td><td>Saved to disk</td><td>game (inferred)</td><td>records of an earlier session:
the game writes its saved file only at a reload or logout, and cannot know whether the write
succeeded</td></tr>
<tr><td>3</td><td>Waiting for the app import</td><td>app</td><td>the saved file's modification
time differs from the one last imported</td></tr>
<tr><td>4</td><td>Imported</td><td>app</td><td>the import history: each attempt, new,
duplicate, conflicting and unreadable records</td></tr>
<tr><td>5</td><td>Integrity checks performed</td><td>app</td><td>the run's detected evidence
problems (section 41); "no problem detected" is not completeness, and integrity checks are never
test acceptance</td></tr>
<tr><td>6</td><td>Receipt published</td><td>app</td><td>a Data.lua whose receipt listed the
run's current revision (publication history). Data.lua is written after a download's
statistics, after a change of your lists or settings (section 48) or with Send to addon, so imported evidence waits for the next price update</td></tr>
<tr><td>7</td><td>Receipt loaded by the game</td><td>app, late</td><td>the game's own record of
its next load names the data generation it loaded; the app sees it only after the next save
and import</td></tr>
</table>
<p>In the game the states 2 and 3 cannot be told apart; the section shows "Saved - waiting for
the app". With the app's <code>sync</code> field (next to the receipt in Data.lua, bound to the
same data generation) it also tells apart records the app stored at that position but did not
acknowledge (a conflict: kept, never removed) and records missing from a newer import (the app
read a file written after they were saved that did not hold them). The <code>sync</code> field
acknowledges nothing: only the receipt lets a record leave the game, and its contract is
unchanged.</p>
<p>Both views label each stage <i>observed</i> (seen, with the time), <i>inferred</i>,
<i>unknown</i> (the details are absent or unreadable) or <i>not visible</i> on that side. The
game's part of the app is only as new as the Data.lua it loaded. The game view puts the next
action first; it never advises a reload while the app has not published a new receipt, since a
reload before the next price update changes nothing.</p>
<p><b>Warnings and what to do.</b> Each problem says what happened, why it matters, whether
it affects trading, testing or evidence, what to do, and when it was checked. A saved file
waiting for import longer than {v("sync_import_wait_minutes")} minutes; imported records with no
receipt published yet (information, a warning after {v("sync_receipt_wait_hours")} hours); a
failed Data.lua write; read errors and failed imports (retried up to 3 times per file version);
conflicts and unreadable records; the game's evidence buffer at {v("sync_buffer_warn_share")}
of its 2,000 records or more at a load; versions that do not match (the installed Price Broker,
the version the newest evidence was written by, the formats each side reads); an incomplete
newest Scanner scan; Decision Journal conflicts. The game warns when the prices it loaded are
older than {v("sync_data_old_hours")} hours (sent in the <code>sync</code> field), measured by
the market scan they were computed from (section 47; of unknown age: also a warning; a file of
an app without scan times: when it was written, labelled so), and when the app has no prices
for the character's market. The Test Center's "app data at most N h old" precondition uses the
same age.</p>
<p><b>Build and the journal receipt (10G.4-B).</b> Each addon built by the project's workflow
carries the short commit it was built from ("build abc1234"; a copy not built there says "dev").
The load line, the Test Center's start and session records, the Diagnostics reports and the
journal's ack-load lines name it, so two builds of one version can be told apart from the saved
files. At each load Price Broker also writes one ack-load line for the Decision Journal: the
app data (its generation time) it read, what it found (no app data; app data without an
acknowledgement for this install; an acknowledgement it could not read; a valid acknowledgement
that named none of the records in the game; or an acknowledgement it applied), how many records
that acknowledged, how many it released and how many it kept. It is not a journal record and
changes no record; the app keeps the lines and shows the newest under Decision Journal, which
makes stage 7 observable for the journal too (after the game's next save and import).</p>
<p><b>History.</b> One row per Test Center import attempt of a saved file (a repeated read
failure is one row) and one per Data.lua written or failed, kept 90 days; the newest row of
each file and the newest publication always stay. No row is evidence and nothing here is a
verdict.</p>
"""),
        ("appaccuracy", "44. App accuracy: status strip, five tabs and evidence classes (10G.2-G, G2)", """
<p>The <b>App accuracy</b> page (Results) answers how right the app's numbers are, in five
tabs: <b>Market data</b> (does the app see the market correctly?), <b>Forecasts</b> (are the
chances right?), <b>Strategy</b> (would other rules have done better?), <b>Economic
performance</b> (what did trading actually produce?) and <b>Model Lab</b> (what is the
champion, what challenges it and what would decide?), plus <b>Learn</b> with the six ideas,
the evidence classes, the decision guide, the routine and the glossary. It changes no
number: the checks of sections 15 and 16 keep their readings and tables; they only moved
into tabs. No control on the page changes a setting, a price, a model or a policy.</p>
<p><b>Cards.</b> Every card declares, in one registry (accuracy.py): its <b>source</b> (the
module it reads), its <b>evidence class</b>, its <b>freshness limit</b> and the text it shows
when there is <b>no data</b>. Under the title a card shows its main number (the old tiles)
and a status line that starts with a mark and a word, never a colour alone: [OK] Measured,
[i] Estimated or Information, [...] Collecting, [!] Attention, [!] Stale, [X] Failed,
[?] unknown or not measurable, [-] Off. No data is never green: a card without data shows
its missing-data text, or, where the old page warned about the gap itself (no in-game
scans), that warning. Past its freshness limit a card says "[!] Stale" with its age (for
example 48 hours for the checks recomputed by each statistics run, 8 days for the A/B
pilots, 7 days for the readiness gate); a red reading stays red. A Diagnostic, Exploratory
or Pilot reading is never called fine, and an Operational one is shown neutral. The date
under the status says what it is: computed, newest post, newest in-game scan or newest
ledger row.</p>
<p><b>Evidence classes.</b> Confirmatory: a preregistered design with an approved manifest,
evaluated fail-closed and reviewed (none exists yet: approved manifests are empty).
Monitoring: a recurring description of your own results. Diagnostic: computed to find
problems, never applied (the sale check D1, the hidden flow D4). Exploratory: a replay or
study on one window (the settings replay, the kept-aside chances). Pilot: a randomised but
underpowered design read descriptively (both A/B tests). Operational: a measurement of the
data pipeline used as an input (in-game timing and API delay). Measured: gold recorded by the
game, added up. Registry: definitions, not a measurement (the champion, the tracks, the
Reconfigure review). Only a Confirmatory evaluation could back a change, and only through a
separate decision of the Product Owner.</p>
<p><b>Status strip.</b> The last statistics run of the market in view, from its own record
(when it was published and when its figures were computed), or "No statistics run yet for
this market" when it has none, even if other markets have newer runs or the runs are older
than the per-market records; apart from it, labelled global, the newest run of any market
(also the Champion card's production policy); the recorded forecasts and the readiness (from the readiness gate,
computed on demand in Model Lab on the live database for display; "not computed yet"
otherwise; a result of another region is never shown; a failed computation says
"[X] Failed"), and the confirmatory evaluations (none). A button opens the Validation
Center.</p>
<p><b>Not yet.</b> Cards whose source is built in a later step say when it arrives: data
completeness and the Phase 0 studies (G3), realized AH contribution and guardrails from the
unified outcomes (G4), challengers (G5), and the in-game gold per active hour, which needs
logged-in time, every gold source and linked costs.</p>
"""),
        ("opsacceptance", "45. The first week of real use (10G.4-A)", """
<p>After the publication of Price Broker 2.12.0 and Scanner 1.10.0 (18-12-2026 07:14 UTC) the
app reads, for one week, whether what the addons record during normal play is saved, reaches
the app, is stored once, and is acknowledged back. Sync &amp; health shows the card "First week
of real use"; the same report runs on copies of the files with
<code>python -m auction_forever.opsacceptance</code> (report 40). It only reads.</p>
<p><b>States.</b> A journal record is <i>acknowledged</i> when the Data.lua read lists its
sequence number for its session; <i>pending</i> otherwise, with its age at that Data.lua
(over 3 hours: pending too long). A sequence number missing inside a session, neither in the
game's ring nor acknowledged, while a later one exists, is <i>lost (detected)</i>; one the
addon counted in an overflow line is lost with a known cause, and an overflow line of a capture
the client cannot attribute (a disenchant) is <i>not recorded by design</i>. The same id twice
is a duplicate; the same id with another content a conflict. A sent decision's execution status
follows the Decision Journal's own rule: confirmed only when its execution records agree,
unknown when they disagree (never the better of them), reversed when a confirmed vendor sale was
bought back, otherwise awaiting evidence or failed. Data.lua is shared by every game account:
only the acknowledgements of the saved file's own installs count for it. Scans are
complete and acknowledged, complete and waiting, or aborted / failed with the Scanner's
reason. Won mails are counted apart and are never a journal loss: before the app stores them
(section 46) one waiting in the Scanner is <i>not imported by design</i>; once the database
holds them it is <i>pending</i> until the next import.</p>
<p><b>Independent detectors</b> (with the app's database): an auction of one of your
characters seen in a scan with no Price Broker post of the same character, item, stack and
unit price in the 48 hours before it; a sold mail that pairs with no post. Posts made with
another addon look the same as a lost record, so these are listed, never counted as lost.</p>
<p><b>Criteria C1-C7</b> are fixed by the plan the Product Owner approved and are not
settings: C1 no record lost as detected; C2 no duplicate or unresolved conflict; C3 at least
95 % of records imported within 24 hours (record time to import time, an upper bound: the save
time is not recorded), nothing pending too long, every imported record acknowledged three
hours after its import and the Test Center's stage 7 (receipt loaded) for every run imported in
the week; C4 the independent detectors explained; C5 every unknown has a cause; C6 no economic change (checked on the code, not in the data);
C7 at least 3 play sessions and 30 decisions. Each is pass, fail, not evaluable (the evidence
it needs is missing) or not enough data; a criterion is never a pass while evidence its rule needs is missing (the
app's database, the won mails for C4, the game's record of the acknowledgement it loaded for
C3), and an empty week is not enough data. The report never says accepted: the operational
acceptance of the Decision Journal is the Product Owner's decision.</p>
<p><b>Coverage of the newer sources (the day-7 reading).</b> Two sources came after the
publication: the game's line for each load saying what journal acknowledgement it applied
(Price Broker with build identity) and the won mails stored by the app (section 46). Neither
is declared: each is available from the first trace it left. The journal's coverage of an
install runs from its first line (with the version and build it names) to its newest, so C3
is read only on the records made in between; for each of them the first load after its import
that read app data made after it says whether the acknowledgement was applied, did not match,
was missing or unreadable (stage 7 of the journal); a load 3 hours after the import that still
read older or no app data fails it, and a record whose load has not come yet is reported, not
failed. C3 is never a pass without at least one acknowledgement seen applied. The won mails
cover the window up to the newest import the database shows (the older ones are read back once
from the Scanner's files); C4 then also needs every won mail of that part stored and linked to
a purchase or explained, and at least one stored won mail (a week without purchase evidence is
not enough data): an unlinked one has no accredited purchase channel and counts until
explained, and a won mail the app did not store while it stored one of the same character read
after it is a capture loss. The report states for each source since which build and date it
has evidence and how many hours of the week it does not cover, and a pass or fail on part of
the week says on how many hours.
The baseline (before the publication) keeps its original rules, so its hash stays the
same.</p>
"""),
        ("wonmails", "46. Won auction mails as purchase evidence (10G.4-B)", f"""
<p>The Scanner reads every auction house mail. The "Auction won" invoices (what you bought) are
stored as <b>purchase evidence</b>, apart from your purchases: a won mail never creates a
purchase and never changes a budget, a limit, a cost or a price. Each mail keeps the saved file
it was first read from (its SHA-256 and path) and the Scanner's own mail key; the same file
read again, or the same mail in a later file, adds nothing. Once stored, the mail is listed in
the note that lets the Scanner free its copy, like sold, expired and cancelled mails.</p>
<p><b>Link to a purchase.</b> A mail is linked to a purchase of the Buy tab (never a paper
trade) only when exactly one purchase fits it and that purchase fits no other
mail and names its character (a purchase typed by hand without one could be anyone's: never
attributed). A purchase fits when it is of the same item and suffix, by the same character (or
typed by hand without one), of the same quantity, at a unit price within
{v("won_mail_price_tolerance")} copper of the paid price / quantity, and within
{v("won_mail_window_hours")} of the mail's time. Otherwise the mail stays unlinked with
its reason: no purchase near it; purchases near it of another quantity or price; several
purchases fit; the one purchase that fits also fits another mail or was typed by hand without
a character; the item is not known; the mail has no quantity or price; the purchase it was linked to was deleted
or no longer fits. The links are decided again at every in-game import from what is stored
then and with the current window and tolerance, so which purchase a mail is linked to does
not depend on the order mails or purchases arrived in: a second mail that also fits undoes a
link. The reason shown on an unlinked mail can still tell its history (a mail whose purchase
was deleted says so). The item of a mail is read when the mail is stored.</p>
<p><b>Older mails.</b> Before this change the app never read won mails, so the Scanner kept
them. At the first in-game import after the update the app reads, once and read only, the won
mails still in the Scanner's saved files and in the copies it keeps (data/addon-files).</p>
<p>Data &amp; health &gt; Sync &amp; health counts them by link state and reason and lists the
unlinked ones.</p>
"""),
        ("dataage", "47. How old the prices sent to Price Broker Forever are (report 45 F9, PR A0)", f"""
<p>A market's prices are as old as the newest <b>auction scan</b> they were computed from, not
as the moment they were computed or the moment the price file was written. Five times are kept
apart:</p>
<ul>
<li><b>Market scan</b> (<i>marketSnapshotAt</i>, per market): the newest scan of the market's
realm houses that the statistics run read. The run writes it next to every figure it computes
(item_kpis.snapshot_at); it is never looked up later among the scans of the database, so a
scan downloaded after the run is not taken for the one the figures came from. The scan time
is Blizzard's clock and the run's time this PC's: a scan time up to
{v("scan_clock_tolerance")} after the run counts as the run's time (clock skew); beyond it the
age is unknown and the log says so.</li>
<li><b>Computed</b> (<i>computedAt</i>, and <i>dataAt</i> as before): when the run computed the
market's statistics.</li>
<li><b>Published</b> (<i>publishedAt</i>): when that run's statistics became available in the
app (section 27).</li>
<li><b>Written</b> (<i>generatedAt</i>): when Data.lua was written.</li>
<li><b>Loaded</b>: when Price Broker Forever loaded the file (the game session's load; shown in
/pbf and kept in the decision journal).</li>
</ul>
<p>So writing Data.lua again, computing the statistics again over the same scans, downloading
a scan without computing it yet, or updating another market never makes a market's prices look
younger. Price Broker Forever shows the age of the market scan in the top bar, the load line,
/pbf, the Buy tab, Sync &amp; health, the test preconditions and the diagnostics, and calls the
prices stale after one day. The app's automatic flips (section on the buy list) use the same
scan time.</p>
<p><b>Unknown.</b> When the app does not know the scan behind a market's figures (statistics
computed before this version, or any figure of the market without it) it sends no scan time;
Price Broker Forever then says the age is <b>unknown</b> ("[?]") and treats it as stale, never
as fresh. The next statistics run records it. A price file written by an app before this
version says nothing about scans: Price Broker Forever then shows, as before, when the file was
written, labelled "exported ... ago".</p>
"""),
        ("listsync", "48. Your lists reach the addon: when Data.lua is written (report 45 C1)", f"""
<p>Price Broker Forever gets your <b>sell queue</b>, <b>buy list</b> (with its exclusions),
<b>craft list</b> (with its buyers) and the prepared test session from Data.lua, together with
the settings they are worked out with (the budget of the budget picker, your auction house and
everything in Settings, such as the automatic buy list and the flip rules). Every change of any
of them is written to Data.lua by itself: add, edit, remove, clear and the bulk buttons, and a
saved Settings change, a new budget or another auction house. The app waits
{v("list_sync_delay_seconds")} seconds after a change, then writes Data.lua once for all the
changes made meanwhile. The Send buttons write the same file with the same function, budget
included.</p>
<p><b>What the app says, and when.</b> <i>Saved</i> only once the database confirmed the change.
When another task is writing (a download, the statistics, the addon import), the change
<i>waits to be saved</i>: it is made in the background in the order you made your changes (a
later remove never overtakes an earlier add, also while the earlier one is being written), and
Data.lua is written after it. <i>Sent</i> only once Data.lua was replaced. The app never says the
game loaded it: the game reads Data.lua only at login or /reload, so it says "type /reload".
A change that could not be saved (the database stayed busy for five tries) is named in the
status bar as not saved and not sent: make it again. When Data.lua cannot be written (the game
holds the file, the statistics are being prepared, the database is busy), the status bar and
Settings say "Saved in the app; NOT sent" with the reason, the previous file stays as it was, and
the app tries again every {v("list_sync_retry_seconds")} seconds until it is written.</p>
<p><b>An old export never replaces a newer one.</b> Three writers can write Data.lua: the window,
the statistics run (a separate process, which keeps the settings it started with to the end) and a
second copy of the app. Every export carries a stamp: the revision of the lists (raised by the
database itself with every change, whoever makes it), the revision of the settings it was made
with, and the revision of the statistics it reads (a count of their publications, raised each
time new statistics are published: a counter, not the clock, so setting the computer's clock
back never makes newer statistics look older). It reads its stamp first and then
the data, in one read transaction. Right before the file is replaced it takes the write lock of
the database (a lock between processes), compares its stamp with the one of the last Data.lua
written (and its settings revision with the newest one saved) and, if any part is older, leaves
the newer file in place and writes nothing; otherwise
it replaces the file and records its stamp (and the next generation) in the same transaction.
A process reads the settings revision <i>before</i> it loads its settings and keeps it with them
(the window, a statistics run it starts, the console mode): a change saved meanwhile makes that
process's exports count as older, never newer. An export whose settings revision is unknown
counts as the oldest.
So a statistics run that started before you changed a setting cannot overwrite the Data.lua
written with the new setting; the window then writes the run's new statistics with the new
settings itself. The stamp is also in Data.lua (exportRev).</p>
<p><b>When the window's export is left out.</b> It then checks whether the newer file already
holds your changes: if so, the status bar says your lists are sent (with the time that file was
written); if not, it sends again. Left out {v("list_sync_stale_warn_after")} times in a row with
your changes still missing, the status bar says "NOT sent to the addon yet" and the app tries
again every {v("list_sync_retry_seconds")} seconds. Quit says "NOT sent" when its last export
was left out and Data.lua still misses something.</p>
<p><b>Quitting.</b> Quit waits up to {v("list_sync_quit_wait_seconds")} seconds for changes
still waiting to be saved and writes Data.lua once more if it misses anything; what is still not
saved or not sent is named and you choose whether to quit. Changes saved but not sent are sent
when the app starts again.</p>
<p><b>The six stages of the new layout</b> (top bar and Data › Status, the same texts in both):
<i>Saved in the app · not written yet</i> (<i>New prices · not written yet</i> when only
new statistics wait), <i>Writing Data.lua…</i>, <i>Written HH:MM · type
/reload</i>, <i>Data.lua not written — Retry</i>, <i>Written HH:MM · load not confirmed</i> and
<i>Loaded ✓ (receipt HH:MM)</i>. Every Data.lua written has a revision (the generation recorded
with it, whoever wrote it); a new one cancels any earlier confirmation. "Type /reload" becomes
"load not confirmed" with the first of: a load record of the addon imported after the write
(in a later second: two Data.lua can be written in the same second, with the same
<i>generatedAt</i>, and a record of that second may be of the earlier one),
the button "I typed /reload", or a time limit after the write (30 minutes unless changed in
Settings › Advanced of the new layout, <i>"Type /reload" shown for up to</i>).
None of them is evidence that the game loaded <i>that</i> file, so "load not confirmed" says:
check in AF-Sell, then post (the sell queue is never hidden). Only a receipt of the addon for
the revision written turns it green; a late receipt of an older revision never does, and the
addon does not send receipts yet. The stage is kept when the app is closed, with the
identity of the revision (its generation, the time it was written and the data folder): a
stored green is shown again only after the app has read that the same file is still the last
one written. The time limit also counts on the app's own clock, so a computer clock set back
does not make it longer, and a load record dated later than now is not taken.
Two exports written in the same second are still two revisions: the generation tells them
apart, and a receipt or load record of the first never confirms the second.</p>
<p><b>Preview.</b> Data.lua is never written in preview, so the stage is <i>Preview · Game
sync disabled</i>: informational, not a failure (no red, no Retry), and nothing is read or
kept for it.</p>
<p>Not covered yet (later work): a receipt of the addon saying which Data.lua it loaded, and the
state of each entry in the game; another installation with its own data folder writing the
same AddOns folder is not seen.</p>
"""),
        ("writes", "49. What you act on: its auction house and region (RC1)", """
<p><b>Every write uses the auction house and region of the rows shown.</b> Adding to or removing
from the buy list (Buy, Flips, Lists, Market items, the item sheet, Portfolio), the sell queue
(Today, Sell, Portfolio, My auctions), the craft list (Crafting), a purchase recorded and the
three controls of the automatic spending limit (Buy list, Prepared for addon) are written for
the region the rows on screen were read for, and for the auction house of each row (or the one
the page shows), never for whatever the window shows by the time the write runs. Each page
keeps the region its rows were read for. When the region changes (Settings saved, config.json
reloaded or settings imported), the buttons that write go off at once, every page reads again,
and a click on rows of the old region writes nothing: the status bar says "The region changed
to … after this list was read: nothing was written" and the rows of the new region are loaded.
The region is taken <i>before</i> a confirmation box and checked again after it: when the
region changes while a box is open, the answer Yes writes nothing either, also when the page
already shows the new region's rows (a reload that ended while the box was open). In the same
way a change of auction house (or another table context) clears the selection: "Pick rows of
the table shown" is asked instead of writing rows picked in another context.</p>
<p><b>Clearing the craft list</b> asks first, naming the auction house, the region and how many
recipes go; it empties only that auction house's craft list, and nothing when the context
changed while the question was open.</p>
<p><b>Record a purchase: where it was bought</b> (ECO-F8). A purchase you record by hand is
written for the auction house chosen in its dialog, which always shows the region and the
auction house written to. That choice decides in which auction house the purchase counts: its
cost goes into the first in, first out cost of that auction house's sales (section 11), and so
into its profit and return; another auction house's figures do not use it. What the app knows
of it is said:</p>
<ul>
<li><b>Known</b>: the auction house is preselected with "Bought there".</li>
<li><b>Suggested</b>: only a hint, preselected and labelled "Suggested, not known" with its
reason: from Buy, Flips, Lists, Market items or the item sheet the auction house the window
shows; from Holdings the auction house where every character holding the item is. Check it:
the purchase is recorded for the auction house chosen.</li>
<li><b>Asked</b>: nothing is known (Profit by item, Holdings spread over several auction
houses): nothing is preselected and OK stays off until you choose one.</li>
</ul>
<p>A region change while the dialog is open saves nothing ("open it again"). Nothing is
computed differently: these rules decide only where a value you entered is written.</p>
<p><b>The automatic spending limit</b> keeps the rules of section 8 (Buy intents and the
automatic spending limit): a ceiling the addon checks, not a guarantee (see "What the limit
does not guarantee" there), and it decides nothing while automatic flips are locked. Its
installation, conflict and gold-incident controls write only to the region shown, as
above.</p>
"""),
        ("today", "50. Today in the new layout (optional)", """
<p>The new layout is optional: the classic window stays the default, and "Try the new layout"
(Settings, Simple view, or Settings › Advanced › Window, or the tray menu) switches to it;
"Back to the classic layout" switches back. Its Today shows the rows of the classic Today
(the same decisions, numbers and functions), shared out between cards; no economic value is
computed differently.</p>
<p><b>Next safe action</b> (header): the first of</p>
<ul>
<li><b>Recover</b>, when Data.lua could not be written: write it again (Retry now); your
changes are saved in the app, the game still has the previous file;</li>
<li><b>Update market data</b>, when the newest data is old (never in preview, where downloads
are off);</li>
<li>the sync stage's next step (such as <b>Type /reload in the game</b>) while the game does
not have the newest Data.lua: posting waits until it has;</li>
<li>otherwise the first priority action that is not postponed, or "Nothing urgent".</li>
</ul>
<p>It is never a post while the game lacks the new Data.lua. The header shows it on two lines
when one line would cut it (a page narrower than 1000 px).</p>
<p><b>Priority actions</b>, in this order: the sync (Recover, then /reload), fresh data, then
your auctions ("Repost lower" first, then "Let it expire, then repost" and "Priced low", then
by row), price alerts and last posting the sell queue. An action done in the game (post, repost) is listed under "Postponed", with the reason,
while the game does not have the new Data.lua; with "load not confirmed" its verb is "Check in
AF-Sell, then post".</p>
<p><b>Card order.</b> In a window narrower than 1440 px Sell opportunities comes first; while
Data.lua could not be written (a sync error) Priority actions, with Recover at its top, comes
first at every width, Sell opportunities right after it.</p>
<p><b>Sell opportunities</b> shows 3 rows before its table scrolls inside in a window lower
than 500 px, 5 rows below 700 px and 8 rows from 700 px; the rest are one scroll away ("N rows ·
scroll the table for the rest"). In a window lower than 500 px the figures (Cash flow, 7 d and
the worth of your bags) go under Sell opportunities, so the first Queue stays in view. The
figures follow the rules of section 11 while the accounting fix is not finished (ECO-01).</p>
<p><b>Queue</b> and <b>Review sell list</b> write the sell queue with the classic functions,
each row with its own auction house, for the region the rows were read for (section 49): a
region change turns them off until the new region's rows show, and Review sell list takes the
region before its summary, so a change while it is open writes nothing.</p>
"""),
    ]


STYLE = """
<style>
body { font-size: 10.5pt; }
h2 { margin-top: 18px; }
pre.f { font-family: Consolas, 'DejaVu Sans Mono', monospace; padding: 6px 10px;
        background: rgba(127, 127, 127, 0.12); }
span.set { font-weight: 600; color: #c8922a; }
</style>
"""


def html() -> str:
    parts = [STYLE, "<p>How every number of the app is computed. The values in "
             "<span class='set'>colour</span> are the settings in use; change them in "
             "Settings (hover one to see its tab).</p><p>"]
    secs = sections()
    parts.append(" · ".join(f"<a href='#{a}'>{_html.escape(t)}</a>" for a, t, _ in secs))
    parts.append("</p>")
    for anchor, title, body in secs:
        parts.append(f"<h2><a name='{anchor}'></a>{_html.escape(title)}</h2>{body}")
    parts.append("<h2>Settings in use</h2><table cellpadding='3'>")
    cur = tuning.current()
    for key, name, _text in tuning.GROUPS:
        parts.append(f"<tr><td colspan='3'><b>{_html.escape(name)}</b></td></tr>")
        for p in tuning.PARAMS:
            if p.group == key:
                parts.append(f"<tr><td>{_html.escape(p.label)}</td>"
                             f"<td>{_html.escape(tuning.show(p, cur.get(p.key, p.default)))}"
                             f"</td><td>{_html.escape(p.help)}</td></tr>")
    parts.append("</table>")
    return "\n".join(parts)


# Qt lays out a space that starts a new format run (the space after </b>,
# </span>, </code>...) with the line before it when the line breaks there, so
# that line is up to a space wider than the text and the text scrolls sideways
# by a pixel (Windows fonts, Help at 1366x768 150 %: 842 px in an 841 px view;
# PO 24-12). The space goes inside the run it follows: the same text, and the
# line ends inside the view. <pre> keeps its spaces as they are. Used by the
# texts of the new window (gui/fit.py); html() itself is unchanged, and so
# are the classic Help and Save as HTML (delta review 24-12, P2-3). A link
# (</a>) keeps its space after it: moved inside, the underline and the
# click target would run one space past the link's text (P3-4).
_SPACE_AFTER_RUN = re.compile(r"(</(?:b|i|em|strong|span|code|tt|sub|sup)>)[ \t\r\n]+")
_PRE = re.compile(r"(<pre\b.*?</pre>)", re.S | re.I)


def keep_spaces_in_their_run(text: str) -> str:
    """'<b>censored</b>\\nthere' -> '<b>censored </b>there' outside <pre>."""
    return "".join(part if part[:4].lower() == "<pre" else
                   _SPACE_AFTER_RUN.sub(lambda m: " " + m.group(1), part)
                   for part in _PRE.split(text))


def markdown() -> str:
    """The same text as Markdown (default values), for docs/methodology.md."""
    out = ["# Formulas & methodology", "",
           "Generated from `auction_forever/methodology.py` (the app's last page, which also"
           " shows the values in use). Values below are the defaults.", ""]
    for _a, title, body in sections():
        out.append(f"## {title}")
        out.append("")
        text = body
        text = re.sub(r'<pre class="f">(.*?)</pre>',
                      lambda m: "\n```\n" + _html.unescape(m.group(1)) + "\n```\n", text,
                      flags=re.S)
        text = re.sub(r"<li>", "\n- ", text)
        text = re.sub(r"</?(b)>", "**", text)
        text = re.sub(r"</p>", "\n\n", text)
        text = re.sub(r"<[^>]+>", "", text)
        text = _html.unescape(text)
        text = re.sub(r"[ \t]*\n[ \t]*(?!-)", "\n", text)
        lines = [ln.rstrip() for ln in text.strip().splitlines()]
        out.append("\n".join(lines))
        out.append("")
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip() + "\n"
