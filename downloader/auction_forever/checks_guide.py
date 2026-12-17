"""The Checks of the method page: what each check means and how it reads now.

Texts: a short explanation shown on the page and a longer one behind the
(i) button of each block (adapted from the "Checks of the method" lecture).
Readings: verdict(...) turns the rows of Market.checks into a headline, a
sentence and a tone (green / orange / red / None) per block, and
active_rules(...) says which rows of the decision guide apply now. The rules
follow the decision guide; their thresholds are the settings of checks.py,
holdout.py and backtest.py where those exist.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from . import fmt
from .fmt import format_money

# Rules of thumb of the decision guide (not settings: they only colour the
# readings, they change no number of the app).
FACTOR_HIGH = 1.2        # demand factor clearly above 1
FACTOR_LOW = 0.8         # demand factor clearly below 1
BACKTEST_CLEAR = 0.10    # a variant must earn this much more gold per moment
BRIER_COIN = 0.25        # Brier of always saying 50 %
ECE_BAD = 0.10           # calibration error that needs a look
AB_MIN_B = 30            # arm B auctions before the A/B says anything
AB_Z = 2.0               # margins of error for a clear A/B difference
PROMISE_ORANGE = 0.05    # sold in time this far under the promise: orange
PROMISE_RED = 0.15       # ... and this far: red
LAG_ODD = (1, 50)        # API delay (minutes) outside this range looks wrong


@dataclass
class Verdict:
    headline: str = "–"          # the number of the tile
    text: str = "No data yet."   # one sentence: what it means now
    tone: str | None = None      # green / orange / red / None (no data, neutral)
    rules: set = field(default_factory=set)   # decision guide rows that apply


# -- the five ideas ----------------------------------------------------------
IDEAS = (
    ("chance", "A chance is checked on many auctions, never one",
     "\"80 % to sell in 8 h\" means about 80 of every 100 such auctions sell in 8 h.",
     """<p>When the app says <b>80 % to sell in 8 h</b>, it promises nothing about ONE
auction: that auction sells or it does not. It promises that out of every 100 auctions it
gives 80 %, about 80 sell within 8 hours. So a chance can only be checked on a group,
never on a single case.</p>
<p>Think of a weather forecaster who says "70 % rain" every day. A serious forecaster keeps
the forecasts and after a month looks: of all the days with 70 %, did it rain on about 7 in
10? That is exactly what this page does with auctions.</p>"""),
    ("outcome", "Outcome 1 or 0 (sometimes in between)",
     "Each auction scores 1 if it sold in time and 0 if not; unknown ends use their sale chance.",
     """<p>To compare, every auction gets an outcome <b>y</b>: 1 if it sold in time, 0 if it
did not.</p>
<p>A twist of this game: the API never says whether an auction sold, only that it vanished.
When the app cannot know, it uses the chance that it sold (for example 0.6): a <b>soft
outcome</b>. An auction cancelled before the horizon is left out (nobody knows what would
have happened): it is <b>censored</b>.</p>"""),
    ("brier", "Brier score: the forecaster's mark",
     "Mean of (chance - outcome)². 0 is perfect; always saying 50 % scores 0.25. Lower is better.",
     """<p>The Brier score is the mean squared gap between what was said (p) and what happened
(y):</p>
<pre>Brier = mean of (p - y)²</pre>
<p>Example with three auctions:</p>
<table cellspacing=6><tr><th>Auction</th><th>Said (p)</th><th>Happened (y)</th>
<th>(p - y)²</th></tr>
<tr><td>A</td><td align=right>0.80</td><td>1 (sold)</td><td align=right>0.04</td></tr>
<tr><td>B</td><td align=right>0.80</td><td>0 (not sold)</td><td align=right>0.64</td></tr>
<tr><td>C</td><td align=right>0.30</td><td>0 (not sold)</td><td align=right>0.09</td></tr>
</table>
<p>Brier = (0.04 + 0.64 + 0.09) / 3 = <b>0.257</b>. Lower is better: 0 is a perfect
forecaster. Two yardsticks: always saying 50 % scores 0.25, so a model above 0.25 does
worse than a coin. Better yardstick: always saying the average sell rate (if 30 % sell,
saying 30 % every time scores 0.3 x 0.7 = 0.21). A useful model must beat that.</p>"""),
    ("ece", "Calibration and ECE (the Error column)",
     "Does it keep its promises? The average gap between promised and sold, in points.",
     """<p>A model is <b>calibrated</b> when, as it says 70 %, close to 70 % really sell. To
measure it the chances are put in 10 bins (0-10 %, 10-20 %, ..., 90-100 %). In each bin the
average promise is compared with the share that really sold. The <b>ECE</b> (expected
calibration error, the <b>Error</b> column) is the average of those gaps, weighted by the
auctions in each bin.</p>
<table cellspacing=6><tr><th>Bin</th><th>Auctions</th><th>Promised</th><th>Sold</th>
<th>Gap</th></tr>
<tr><td>20-30 %</td><td align=right>60</td><td align=right>25 %</td><td align=right>22 %</td>
<td align=right>3 points</td></tr>
<tr><td>80-90 %</td><td align=right>40</td><td align=right>85 %</td><td align=right>55 %</td>
<td align=right>30 points</td></tr></table>
<p>ECE = 0.60 x 3 + 0.40 x 30 = <b>13.8 points</b>: on average the app is 13.8 points off
what it promises, and the table shows where: it is optimistic on high promises.</p>
<p>Brier against ECE: the Brier mixes two things (being calibrated and telling auctions
apart); the ECE only measures whether promises are kept. A model that always says the
average rate has an ECE near 0 but is useless to choose a price. That is why both are
shown.</p>"""),
    ("holdout", "Out of sample: never mark your own exam",
     "The newest 30 % of the auctions are kept aside: fitted on the old ones, scored on the new.",
     """<p>A model fitted on some data and scored on the same data always looks good (like
marking an exam with the answers in front of you). The app splits the data by date: the
newest share (<b>kept aside</b>, 30 % by default) is not used to fit; the corrections are
fitted on the older auctions and scored on the kept ones. That copies what matters to
you: predicting the future from the past.</p>"""),
    ("sample", "Look at the number of cases first",
     "A share measured on N cases is about ± 1/√N off: ± 20 points with 25, ± 5 with 400.",
     """<p>With few cases everything wobbles. A share measured on N cases has a margin of
error of about <b>± 1/√N</b>:</p>
<table cellspacing=6><tr><th>Cases</th><th>Margin</th></tr>
<tr><td align=right>25</td><td align=right>± 20 points</td></tr>
<tr><td align=right>100</td><td align=right>± 10 points</td></tr>
<tr><td align=right>400</td><td align=right>± 5 points</td></tr></table>
<p>Before any conclusion, always look at the cases column (Auctions, Posted).</p>"""),
)


# -- the blocks ----------------------------------------------------------------
# key, title, question, short explanation, columns line, detail (HTML)
BLOCKS = {
    "sale_check": (
        "Sale check",
        "Does the app guess right whether an auction sold?",
        "The API never says whether an auction sold, only that it vanished. Your mailbox knows"
        " the truth for your own auctions: the app compares its guess with it and shows the"
        " factor true sales / sales it counted. It is a diagnostic: the demand of the market"
        " is never multiplied by it.",
        "Guess -> truth: what the app guessed and what your mailbox said. Auctions: how many."
        " Share: part of the total.",
        """<p><b>The problem.</b> The Blizzard API takes a picture of the auction house every
hour. If an auction was in the 10:00 picture and not in the 11:00 one, the app knows it
vanished, not why: it may have sold, expired or been cancelled. The app guesses (for
example: if the seller posts the same thing cheaper, it was a cancellation to undercut, a
<i>relist</i>). Everything else (price, chances) is built on the demand, the units the
market buys per hour, so a wrong demand makes everything wrong.</p>
<p><b>Where the truth comes from.</b> Your own auctions: your mailbox knows whether they
sold (the gold comes) or came back (the item comes). Price Broker notes the id the game
gives each auction you post; once all the mails of a post of the last 30 days came, the
app finds that auction in the API and compares. Sold and unsold posts count alike (taking
only sales would push the factor up), so only posts made with Price Broker count.</p>
<p><b>Columns.</b> <i>Guess -> truth</i>: the guess (sold; relist or undercut = taken for
a cancellation to post again; expired; cancelled; unknown = did not decide), an arrow, and
the truth (sold, expired or cancelled). <i>Auctions</i>: how many fell in that pair.
<i>Share</i>: their part of the total.</p>
<p>The headline says "X % right on N auctions, demand factor F". <b>Right</b> counts the
pairs where app and mailbox agree on sold yes / sold no (expired against cancelled does not
matter, neither is a sale; unknown never counts as right).</p>
<pre>factor = true sales / sales the app counted   (kept between 0.5 and 2)</pre>
<p><b>Worked example</b> with 50 of your auctions:</p>
<table cellspacing=6><tr><th>Guess -> truth</th><th>Auctions</th><th>Share</th>
<th>Meaning</th></tr>
<tr><td>sold -> sold</td><td align=right>20</td><td align=right>40 %</td><td>right</td></tr>
<tr><td>expired -> expired</td><td align=right>12</td><td align=right>24 %</td>
<td>right</td></tr>
<tr><td>relist -> sold</td><td align=right>8</td><td align=right>16 %</td>
<td>a real sale taken for a cancellation</td></tr>
<tr><td>sold -> expired</td><td align=right>5</td><td align=right>10 %</td>
<td>a phantom sale</td></tr>
<tr><td>unknown -> sold</td><td align=right>5</td><td align=right>10 %</td>
<td>did not decide, and it was a sale</td></tr></table>
<p>Right = 20 + 12 = 32 of 50 = 64 %. True sales = 20 + 8 + 5 = 33. Sales the app counted
(guessed sold) = 20 + 5 = 25. Factor = 33 / 25 = <b>1.32</b>: the market sells 32 % more
than the app thought on these auctions. The app shows this factor but does not multiply
its demand by it (see "Not applied" below).</p>
<p><b>How to read it.</b> Factor near 1: the app counts sales well. Above 1: the app is
pessimistic (sees fewer sales than there are; its prices lean prudent). Below 1: the app is
optimistic (counts phantom sales; its chances are inflated). The factor is shown from the
number of auctions needed (Settings) on.</p>
<p><b>Not applied.</b> The factor is never applied to the demand, however many auctions are
checked (audit report 25): the check pairs auction ids without confirming that they are the
same auction, it counts auctions while the demand counts units with its own weights, and its
value depends on how outcomes are labelled. No setting switches it on. The demand factor
applied is always 1.</p>
<p><b>What to do.</b> Look at which kind of error dominates. A big <i>relist -> sold</i> row
means the cancellation check is too eager; a big <i>sold -> expired</i> row, too soft.</p>
<p><b>Caution.</b> Only your items are checked. If you mostly sell one kind of item, the
factor reflects that kind.</p>"""),
    "hidden_flow": (
        "Hidden flow",
        "How many sales does the API miss because they happen between two pictures?",
        "An auction posted at 10:05 and bought at 10:40 is in no hourly picture. Your in-game"
        " scans see some of them: the listings no API picture of the next 2 hours holds.",
        "One sentence: share of the units seen in game that the API never saw, scans used and"
        " the demand factor.",
        """<p><b>The question.</b> How many auctions are born and die between two API pictures,
never seen by the API? An auction posted at 10:05 and bought at 10:40 is in no hourly
picture: the real demand is higher than the one counted. Your addon sees it when you scan
in game.</p>
<p><b>How it is computed.</b> For every in-game scan of the last 30 days, the app looks for
each listing (same item, same stack, same unit price) in the API pictures of the next 2
hours. If none holds it, it is <b>hidden</b>: bought or taken back before the next picture.
Half of the hidden units are taken as bought (setting, 50 % by default).</p>
<pre>hidden bought per scan = hidden units x share bought / scans
factor = 1 + hidden bought per scan / units sold per hour</pre>
<p><b>Worked example.</b> 40 scans saw 100,000 units; 8,000 never appeared in the API. The
sentence says "8 % of the units seen in 40 in-game scans". Hidden bought per scan = 8,000 x
0.5 / 40 = 100 units. If the market sells 500 units an hour, F = 1 + 100 / 500 =
<b>1.20</b>: 20 % of the real demand slips between pictures.</p>
<p><b>How to read it.</b> The percentage is the part of what you see in game that the API
does not see. "(shown only)": only shown (the setting is off, the normal case); "(used)":
it raises the demand.</p>
<p><b>What to do.</b> Nothing to change: it is a diagnostic. These are listings seen in
your scans, not identified sales: how many of them were bought is not known, so the hidden
flow stays off (audit reports 25 and 25A). The Sale check is no evidence for it either. What
would settle it: hidden sales identified, not assumed (Track B of the 10G readiness gate);
the "What would settle this?" window of this check says where that evidence stands.</p>"""),
    "backtest": (
        "Backtest of the price settings",
        "Which price settings would have earned more gold in the recent past?",
        "A time machine: 200 real moments of your market are priced again, with only what was"
        " known then, with today's settings and with variants that change one setting each;"
        " the hours that followed say whether it would have sold.",
        "Posted: moments it posted. Sold in time: share sold within the horizon. Gold per"
        " moment: average gold earned (the column that decides). Price vs current: average"
        " price against today's settings. Waited: moments it chose not to post.",
        """<p><b>Step by step.</b></p>
<ol><li><b>200 real moments</b>: auctions somebody posted in your market in the last weeks
(at least 8 hours ago, so their end is known). Each gives a moment, an item and a
stack.</li>
<li><b>The past without cheating</b>: for each moment the app uses only the item's history
up to that hour and the order book of that instant. Nothing from the future.</li>
<li><b>Priced by each variant</b>: <i>current settings</i> uses your settings of today;
every other row changes one setting. A variant may wait (not post) when the price does not
pay.</li>
<li><b>What really happened</b> in the next 8 hours (below), summed per variant.</li></ol>
<p><b>Would it have sold?</b> First the real outcome of the auction behind the moment: the
chance to sell only falls when the price rises, so if the real one sold at 12 g, any price
of 12 g or less would have sold; if it did not sell at 12 g, any price of 12 g or more
would not. Otherwise the <b>queue rule</b> decides, like a supermarket queue: your stack
sells if in those hours buyers take everything ahead of you plus your stack.</p>
<pre>units bought - units posted cheaper later >= units ahead + your stack</pre>
<p>Example: 30 cheaper units, your stack is 20. In the next 8 h 70 units were bought, but
others posted 15 units under you (they jumped the queue). 70 - 15 = 55 >= 30 + 20 = 50:
sold.</p>
<p><b>Gold per moment.</b> A sold stack adds quantity x price x (1 - auction house cut); an
unsold one subtracts 5 % of its value at the typical price (P50), for the lost deposit and
time. Divided by the 200 moments, the waited ones included (they earn 0). Example: 20 units
at 10 g, cut 5 %: sold = 20 x 10 x 0.95 = 190 g; not sold = -20 x 10 x 0.05 = -10 g.</p>
<p><b>The variants.</b></p>
<table cellspacing=6><tr><th>Variant</th><th>What changes</th><th>Expected effect</th></tr>
<tr><td>current settings</td><td>nothing: your settings of today</td><td>the yardstick</td></tr>
<tr><td>chance 70 % / 90 %</td><td>aims for a 70 % or 90 % chance instead of yours</td>
<td>70 %: dearer, sells less; 90 %: cheaper, sells more</td></tr>
<tr><td>undercut 2 % / 5 %</td><td>may go up to 2 % or 5 % under the cheapest</td>
<td>more sales, less margin</td></tr>
<tr><td>no bait skip</td><td>does not ignore very cheap bait listings</td>
<td>copies the bait: lower prices</td></tr>
<tr><td>bait skip 25 %</td><td>ignores as bait up to 25 % of a day of sales</td>
<td>dearer, risk of staying behind</td></tr>
<tr><td>no floor</td><td>no price floor and no reserve price</td>
<td>never waits; sells cheap if needed</td></tr>
<tr><td>min price floor</td><td>P25 of the sales as floor instead of the reserve</td>
<td>another kind of floor</td></tr>
<tr><td>no market floor</td><td>may go far under the cheapest listing</td>
<td>shows whether that floor holds you back</td></tr></table>
<p><b>Reading example.</b> current settings: 180 posted, 42 % sold, 61 g a moment.
chance 90 %: 190 posted, 55 % sold, 66 g, 0.93 x: 7 % cheaper but sells much more and earns
more. undercut 5 %: 50 % sold but 58 g: the discount eats the margin. no floor: never
waits but 55 g: the floor protects you.</p>
<p><b>What to do.</b> Nothing to change from it. The replay is exploratory: the best of
several variants on one day, replayed with today's inputs by the app's Python engine rather
than Price Broker's rules, wins partly by luck and has no margin of error. It can suggest a
question; it cannot show that a setting earns more. What would settle that: a comparison
registered in advance, on later decisions, with a 95 % interval that excludes 0 (Track E of
the 10G readiness gate). If a row's Posted is far under 200, trust it even less.</p>
<p><b>Known limits.</b> The past floor uses today's reserve price, and your own auctions of
that moment count as competition. The moments are auctions of the whole market: the
backtest measures the method, not your way of selling.</p>"""),
    "holdout": (
        "Chances on auctions kept aside",
        "When the app says X % to sell in 2, 8 or 24 h, is it right on auctions it has not seen?",
        "Once a day real auctions are replayed: the chance the app would have given, against"
        " whether they sold. Four ways to compute the chance compete on the newest 30 %; the"
        " best one is used.",
        "Horizon and method: e.g. \"8h platt\"; the \"all\" rows decide. Auctions: kept cases."
        " Brier and Error (ECE): lower is better.",
        """<p><b>The cases.</b> Once a day the app replays many real auctions of the market: for
each one the chance it would have given when posted (only older data) and whether it sold
in time (1, 0, or its sale chance when the end is unsure; cancelled before the horizon:
left out). The newest 30 % are kept aside as the exam.</p>
<p><b>The four competitors.</b></p>
<ul><li><b>raw</b>: the queue model as it is, uncorrected.</li>
<li><b>isotonic</b>: a staircase correction ("when raw says 80-90 %, 55 % really sell"); it
never goes down. Very flexible, but with few data it learns the noise.</li>
<li><b>platt</b>: a smooth curve with only two numbers, a and b. Needs fewer data, steadier.
</li>
<li><b>survival</b> (hazard model): learns directly from the place in the queue, the price
and the daily sales.</li></ul>
<p><b>Platt with numbers.</b> The chance goes to log-odds (logit(p) = ln(p / (1 - p))), a
line is applied there and it comes back:</p>
<pre>P = 1 / (1 + e^-(a + b logit(p)))</pre>
<p>With a = -0.5, b = 0.6 and raw 90 %: logit(0.9) = 2.197; -0.5 + 0.6 x 2.197 = 0.818;
1 / (1 + e^-0.818) = <b>69 %</b>: "when raw promises 90 %, it really is 69 %". With b = 0
the model tells nothing apart and Platt always says the average rate.</p>
<p><b>The hazard model.</b> Time is cut in steps (0-2 h, 2-8 h, 8-24 h) and it estimates the
chance to sell in each step if not sold before. With 20 % then 30 %:</p>
<pre>P(sold within 8 h) = 1 - (1 - 0.20) x (1 - 0.30) = 44 %</pre>
<p>Each step depends on the units ahead against the daily sales, your price against the
typical price (P50) and how much the item sells; a higher price can never raise the
chance.</p>
<p><b>The headline</b> says which correction is in use and why (the lowest Brier on the kept
cases with at least 40 of them; else Platt, the steadier one), and whether the hazard model
is in use (only when its Brier beats the chosen correction). The chosen one is then fitted
again on every case.</p>
<p><b>Real example</b> (your data, 5 December, part of the items): raw 0.199, isotonic 0.171,
platt 0.165, survival 0.151. Any correction beats raw by far, Platt beats isotonic and the
hazard model beats all: the app uses Platt plus the hazard model.</p>
<p><b>What to do.</b> Usually nothing: on auto the app chooses. If the Brier of the "all"
row of the method in use is above 0.25, the chances are worth little: use the prices, do
not trust the percentages. If Error is above 10 points on a horizon, it is badly calibrated
there: Promised vs achieved shows in which direction. If the numbers jump from day to day,
there are few cases: look at Auctions.</p>"""),
    "tiers": (
        "Grade by measured accuracy",
        "For which kind of item are the chances reliable? The A / B / C grade of every item"
        " comes from here.",
        "The kept cases are grouped by the item's sales a day and the calibration error of the"
        " method in use is measured in each group: A = error ≤ 5 points on 100+ cases,"
        " B = ≤ 10 points on 30+, else C.",
        "Sales a day: the group. Auctions: cases. Error: ECE. Grade: what items of that group"
        " show.",
        """<p><b>How it is computed.</b> The kept cases are grouped by the item's sales a day
(under 1, 1-10, 10-100, over 100). In each group the ECE of the method in use is
measured:</p>
<table cellspacing=6><tr><th>Grade</th><th>Condition</th></tr>
<tr><td>A</td><td>error of 5 points or less, with at least 100 cases</td></tr>
<tr><td>B</td><td>error of 10 points or less, with at least 30 cases</td></tr>
<tr><td>C</td><td>the rest (or too few cases)</td></tr></table>
<p>Every item takes the grade of its group (the thresholds are in Settings).</p>
<p><b>Example.</b> "10-100 a day" has 250 cases and Error 4 %: grade A. "under 1 a day" has
25 cases and Error 3 %: grade C, because 25 cases are not enough even if the error looks
small (± 20 points of margin with 25 cases).</p>
<p><b>What to do.</b> Bet strong (big stacks, tight prices) on A items; be prudent on C. It
is normal for slow items to be C: few data and a more erratic market.</p>"""),
    "ab": (
        "A/B test of the recommended price",
        "Which way of choosing the price earns more gold with your own auctions?",
        "A pilot, read as exploratory evidence: each week a fixed random draw puts 20 % of"
        " the items in arm B (the classic chance target) and the rest in arm A (your"
        " Settings target); Price Broker gets the price of the item's arm.",
        "Arm: A or B. Auctions: yours with a mailbox result. Sold: share sold. Gold per hour"
        " listed: net gold after the cut / hours listed.",
        """<p><b>The idea, like a clinical trial.</b> To know whether a medicine works, patients
are split at random in two groups; because the split is random, the groups are alike in
everything else and the difference is due to the medicine. Here the "patients" are your
items and the "treatments" two price targets:</p>
<ul><li><b>Arm A</b> (80 % of the items): your Settings target. By default the balanced
one: the most gold per hour, without going under minimum chances (25 % in 2 h, 40 % in 8 h,
60 % in 24 h).</li>
<li><b>Arm B</b> (20 %): the classic target, the dearest price that still sells with an
80 % chance.</li></ul>
<p><b>The draw.</b> Every week (Monday to Sunday) a fixed "die" is cast from the item number
and the week; under 0.20 the item is in arm B that week. It is reproducible and changes
every week, so no item stays in one arm.</p>
<p><b>Why gold per hour and not total gold?</b> An auction that takes 24 h to sell holds
your slot and gold three times as long as one that takes 8 h. Gold per hour measures how
well your capital works.</p>
<p><b>Example.</b> arm A: 120 auctions, 45 % sold, 6.0 g an hour; arm B: 30 auctions, 60 %
sold, 8.0 g an hour. B looks better, but the margin of the gap between two shares is
about</p>
<pre>margin = √(pA (1 - pA) / nA + pB (1 - pB) / nB)
       = √(0.45 x 0.55 / 120 + 0.60 x 0.40 / 30) ≈ 0.10</pre>
<p>The gap is 15 points, 1.5 margins. The usual rule asks for at least 2: "looks good for B,
not proven yet". With the same result and three times the auctions it would pass the
2-margin rule, which is still only a pilot signal here.</p>
<p><b>What to do.</b> Nothing to change: read it as exploratory evidence. The numbers are
shown as they come, but they cannot decide which target to use. The audit of the experiments (report 04 §3) found
that in Smart mode both arms post the same price (cheapest minus 1 copper), so the arms
barely differ; that the gold per hour leaves out the deposits lost; and that reading the
2-margin rule at every look, week after week, names a false winner about 28 % of the time.
So nothing on this page tells you to change the target.</p>
<p><b>What would allow considering a change of target.</b> Evidence of Track E of the 10G
readiness gate: a comparison registered in advance, with the arm recorded at each decision,
a fixed analysis date, linked acquisition costs, a built economic champion (the approved
baseline trading policy), the gold per decision net of deposits against that champion, and a
95 % interval that excludes 0. Today Track E is not evaluable: the champion is not built,
the costs are not linked and the journal is not operationally accepted (Validation Center
&gt; Readiness gate shows its current state). Even with that evidence, the target changes
only by an express,
separate decision of the Product Owner; the app never changes it by itself.</p>"""),
    "abr": (
        "A/B test of the new sell rules (pilot, descriptive)",
        "A descriptive pilot, too small to name a winner: how did your posts priced with the"
        " new rules (gear by suffix, the wall for materials) and with the old one do?",
        "For two weeks a fixed random draw prices half of your items the old way (just under"
        " the cheapest auction) and half with the new rules; the net gold of every post you"
        " make is compared.",
        "Arm and type: old / new, materials / gear. Posts: yours with a mailbox result (the"
        " size of each group). Variants: the distinct items (item + suffix) those posts come"
        " from. Sold: share sold, with its approximate 95 % interval. Net per post: gold"
        " after the cut of the sold ones minus the deposits lost, divided by the posts, with"
        " its approximate 95 % interval (not adjusted for clustering by item + suffix).",
        """<p><b>Why a test.</b> The back-tests said +3.5 % gold per unit for materials and a
better net for gear, but a back-test only replays the past. Your own posts are the real
proof: each item is drawn into one arm for the whole test (old rule or new rules) and Price
Broker prices it that way.</p>
<p><b>Net per post</b> counts what a post really leaves you: the gold of a sale after the cut,
or minus the deposit when it comes back unsold. That is what the new gear rule is about:
posting less gear that only loses its deposit.</p>
<p><b>Reading it: a descriptive pilot.</b> Two weeks of one player's posts are far too few
to tell apart differences of a few percent, so the page never names a winner. It shows each
group's size, its result and a 95 % interval: the range the true value of that group could
well be in. Wide or overlapping intervals mean the pilot cannot tell the arms apart.</p>
<p><b>The intervals are approximate.</b> They take every post as independent, but the draw
puts whole items (item + suffix) in an arm, and the posts of one item tend to sell or not
together. They are not adjusted for that clustering, so they can be narrower than the truth,
above all when a few items make most of the posts: the Variants column shows how many items
each group really rests on.</p>
<p><b>What to do.</b> Nothing changes on its own: the arms, the draw and the rules stay as
they are, and after the test every item uses the new rules. Use the numbers to plan a
proper test (how many posts it would need), not to choose a rule.</p>"""),
    "intrahour": (
        "In-game timing",
        "How much do your in-game scans sharpen the clock of the sales?",
        "Between two API pictures there is a dark hour. A scan in between is a third, sharper"
        " picture: it tells which auctions were still there and which had gone, to the minute.",
        "New scans used in the last pass (and in all); still listed / gone / new auctions;"
        " sale chances changed; how old the API"
        " pictures are when published.",
        """<p><b>What it means.</b> Between two API pictures (say 10:00 and 11:00) there is an
hour in the dark. If you scan in game at 10:30, your scan is a third picture in between,
much sharper:</p>
<ul><li><b>scans used</b>: each scan is used once, in the first pass after the next API
picture is in (about an hour later; before that its matches can still change). So a pass
shows only the scans new since the pass before; every earlier scan was used in an earlier
pass and still counts. "Since you started" counts them all; "waiting" are the scans that
wait for their next API picture.</li>
<li><b>still listed</b>: auctions your scan still saw; they were alive at 10:30, not
only at 10:00.</li>
<li><b>gone</b>: no longer there at 10:30; their end is between 10:00 and 10:30, not 10:00
and 11:00.</li>
<li><b>new</b>: auctions your scan saw before the API; their posting time is known
better.</li>
<li><b>sale chance changed</b>: auctions whose chance of having sold (when the app does not
know whether it sold or expired) was worked out again. On Forever an auction lasts 2, 8 or
24 h: if it vanished before it could expire, it almost surely sold or was cancelled, so the
exact minute separates "expired" from "sold" better.</li>
<li><b>API pictures are about N minutes old</b>: a picture is some minutes old when it is
published. The app measures it from the share of the next picture's new prices (an item at
a unit price nobody listed in the picture before) that your scan already held, median of
the last 10 scans. In your data (December 2026) it is about 3 minutes. Until 2026-12-07 the
app measured it on the auctions matched one to one, which jumped between -20 and +27
minutes and often showed 0.</li>
</ul>
<p><b>What to do.</b> The more you scan in game, the sharper the app. With 0 or very few
scans the app depends only on the hourly pictures. If the delay jumps to odd values (0 or 60
minutes for days), say so: something in the measure is wrong.</p>"""),
    "promised": (
        "Promised vs achieved",
        "The app promised X % on your auctions: did X % sell?",
        "Only your own auctions: the chance the app gives when you posted against the share"
        " that sold in time, per horizon and per week. The easiest check to read.",
        "Horizon / week: 2h, 8h, 24h, \"8h journal\" (the chance you saw when you posted) and"
        " the last 8 weeks. The tile reads the horizon you sell with (Price Broker \"Sell"
        " within\", most used). Sold in time: green within 5 points of the promise, orange"
        " 5-15 under, red more than 15 under.",
        """<p><b>The rows.</b> <i>2h, 8h, 24h</i>: all your auctions, per horizon. <i>8h
journal</i>: the chance the app gave you when you posted, kept in the recommendation
journal, only when you posted at that price (within 2 %). <i>week ...</i>: the last 8 weeks,
for the tile's horizon.</p>
<p><b>Which horizon.</b> The tile reads the "Sell within" you used most in Price Broker
(2, 8 or 24 h), or the one chosen in Settings. If you aim at 80 % in 24 h, set "Sell within"
to 24 h in Price Broker: its prices then come from the 24 h column, which the app reaches
for more items than 8 h.</p>
<p><b>Out of sample.</b> Each auction's promise uses only the results of your auctions that
had ended before it was posted. Until 2026-12-07 the correction learned from your auctions
was fitted on the same auctions it was then judged on, so a run of unsold auctions (or sales
the app had not paired) lowered the promise itself, and the tile showed low numbers on both
sides (11 % to 7 % in December 2026).</p>
<p><b>Columns.</b> Auctions: how many. Promised: the average promised chance. Sold in time:
the share that really sold in that time; green when at most 5 points under the promise (or
above), orange 5 to 15 under, red more than 15 under. Median time to sell: half sold faster,
half slower.</p>
<p><b>Example.</b> 8h row, 60 auctions, Promised 72 %, Sold in time 58 %: 14 points under,
orange. The app is optimistic with your auctions. If the week rows show the gap closing, the
calibration is learning; if it widens, something changed in the market.</p>
<p><b>"8h" against "8h journal".</b> "8h" works the promise out again with today's method
(it judges the method now); "8h journal" uses the promise you saw when posting (it judges
the decisions you made). If "8h" is green and "journal" red, the method already
improved.</p>
<p>The same table is in My auctions &gt; Selling results.</p>"""),
    "by_mode": (
        "By price mode",
        "Which price button of Price Broker earns you the most?",
        "Your selling results summed per button (App, Smart, Undercut, Flip, typed by hand)."
        " Unlike the A/B test you choose the button, so the comparison is not random and can"
        " be biased.",
        "Posts, Sold (share), Net (gold after cut and deposits), Gold per hour listed, Extra"
        " margin (earned above the cheapest auction).",
        """<p><b>What it is.</b> Your posts summed per price button of Price Broker (App, Smart,
Undercut, Flip, typed by hand): Posts, Sold, Net (net gold), Gold per hour listed (net /
hours the units were listed until they sold or came back) and Extra margin (what you earned
above the cheapest auction).</p>
<p><b>Caution.</b> Unlike the A/B test, here you pick the button, so the comparison is not
random and can be biased (for example, if you use Undercut only on items that sell
badly).</p>
<p>The same table is in My auctions &gt; Selling results.</p>"""),
}

# Order and grouping of the page: (group title, group question, block keys)
GROUPS = (
    ("How much really sells?",
     "These two check the demand (units the market buys an hour): price and chances are"
     " built on it. Both are diagnostics: the sale check is never applied and the hidden"
     " flow stays off.",
     ("sale_check", "hidden_flow")),
    ("What if other settings had been used?", "", ("backtest",)),
    ("Can you trust the chances?", "", ("holdout", "tiers")),
    ("Experiments (pilots)", "Exploratory: they cannot decide a setting.", ("ab", "abr")),
    ("The game clock and the kept promise", "", ("intrahour", "promised", "by_mode")),
)

# The decision guide: (rule key, if you see this, it means, what to do)
DECISIONS = (
    ("sale_high", "Sale check: factor above 1.2 with 30+ auctions",
     "On these auctions the app counted fewer sales than there were",
     "Nothing to change: a diagnostic, never applied (demand factor 1). See which error"
     " dominates"),
    ("sale_low", "Sale check: factor under 0.8",
     "On these auctions the app counted sales that were not",
     "Nothing to change: a diagnostic, never applied (demand factor 1). See which error"
     " dominates"),
    ("sale_relist", "Sale check: big relist -> sold row",
     "Real sales taken for cancellations", "The cancellation check is too eager: ask for a review"),
    ("hidden_high", "Hidden flow high (factor 1.2+)",
     "Your scans saw listings no API picture held; how many were bought is not known",
     "Nothing to change: the hidden flow stays off until hidden sales are identified"),
    ("bt_variant", "Backtest: a variant earns 10 %+ more gold per moment in today's replay",
     "A question worth testing, not a result: one day, best of several variants",
     "Nothing to change: What would settle this? (Track E)"),
    ("bt_current", "Backtest: current settings win or tie",
     "No variant stood out in today's replay", "Nothing to change"),
    ("brier_bad", "Kept aside: Brier of the \"all\" row in use above 0.25",
     "The chances barely hit", "Use the prices, not the percentages"),
    ("ece_bad", "Kept aside: Error above 10 points", "Bad calibration on that horizon",
     "Look at Promised vs achieved: optimistic or pessimistic?"),
    ("grade_c", "Items with grade C", "Their group has low accuracy or few data",
     "Small stacks, more prudence"),
    ("ab_clear", "A/B: an arm ahead in gold per hour, gap above 2 margins",
     "A pilot reading, not proof (no contrast in Smart mode, repeated looks)",
     "Nothing to change: a target change needs Track E evidence and the PO's decision"),
    ("ab_few", "A/B: few auctions in arm B", "The pilot says nothing yet",
     "Nothing to change: keep reading it as it comes"),
    ("scans_none", "In-game timing with 0 scans", "The app only sees hourly pictures",
     "Scan more in game"),
    ("promise_red", "Promised vs achieved red", "The app promises too much on your auctions",
     "Nothing to change in Settings: What would settle this? (Track C)"),
)

ROUTINE = ("Once a week, if you like, write down the main numbers with their date, window,"
           " number of cases and source (the check that shows them): Sale check, backtest,"
           " Brier of \"all\", A/B arms, 8h promised vs sold. A record, not a decision rule:"
           " signals that pile up are never a reason to change a setting. Each check's"
           " \"What would settle this?\" window says which evidence is missing and which"
           " evaluation (a track of the 10G readiness gate) would decide.")

GLOSSARY = (
    ("A/B test", "Items split at random between two ways of pricing, to compare them fairly"),
    ("Arm", "Each of the two groups of the A/B test"),
    ("Backtest", "Replaying settings on the past, with only what was known at each moment"),
    ("Brier score", "Mean of (chance - outcome)². 0 is perfect; always 50 % scores 0.25"),
    ("Calibration", "Promises kept: when it says 70 %, close to 70 % sell"),
    ("Censored", "An auction whose end cannot be judged (cancelled early); left out"),
    ("Cut", "What the auction house keeps from each sale (5 %)"),
    ("Deposit", "What you pay to post; lost when it does not sell"),
    ("Demand factor", "Multiplier that corrects the sales an hour the app believes there are"),
    ("ECE (Error)", "Average gap between promised and sold, over chance bins, in points"),
    ("Hazard / survival", "Model of the chance to sell in each time step if not sold before"),
    ("Isotonic", "Staircase correction of the chances that never goes down"),
    ("Kept aside", "Scored on data not used to fit the model (out of sample)"),
    ("Logit", "ln(p / (1 - p)): turns a chance into a number between -∞ and +∞"),
    ("Margin of error", "About 1/√N for a share measured on N cases"),
    ("Median", "The middle value: half the cases below, half above"),
    ("Order book", "The auctions listed at one moment, sorted by price"),
    ("P25, P50, P90", "Percentiles of the sale prices; P50 is the typical price"),
    ("Platt", "Smooth correction of the chances with two numbers (a, b)"),
    ("Queue rule", "Your stack sells if buyers take everything ahead of you plus your stack"),
    ("Raw", "The chance of the queue model, uncorrected"),
    ("Reserve price", "What keeping the item is worth: under it, waiting pays"),
    ("Undercut", "Posting a little under the cheapest listing"),
)


# -- readings ------------------------------------------------------------------
def _part(rows: list, part: str) -> dict | None:
    return next((r for r in rows or [] if r.get("part") == part), None)


def _f(value) -> float | None:
    return None if value is None else float(value)


def sale_check(result: dict) -> Verdict:
    from . import checks
    rows = result.get("sale_check") or []
    total = _part(rows, "total")
    if total and (total.get("detail") or {}).get("status") == "unavailable":
        return Verdict(text="The sale check could not read its evidence this time (no market"
                            " house, or a table is missing). Nothing is applied either way.")
    if not total or not total.get("cases"):
        return Verdict(text="No checked auctions yet: it needs your own auctions with a"
                            " mailbox result, matched to the API.")
    n = int(total["cases"])
    right = _f(total.get("value"))
    factor = _f(total.get("value2"))
    head = f"{fmt.pct(right)} right" if right is not None else "–"
    v = Verdict(headline=head)
    big = max((r for r in rows if r["part"] != "total"), key=lambda r: r.get("cases") or 0,
              default=None)
    relist = sum(int(r.get("cases") or 0) for r in rows
                 if r["part"] in ("relist -> sold", "undercut -> sold"))
    if relist and relist >= 0.15 * n and n >= checks.SALE_CHECK_MIN:
        v.rules.add("sale_relist")
    if n < checks.SALE_CHECK_MIN:
        v.text = (f"Only {fmt.num(n)} checked auctions (needs {checks.SALE_CHECK_MIN}):"
                  " look at which error dominates; no factor is shown yet.")
        if big:
            v.text += f" Biggest row: {big['part']}."
        return v
    if factor is None:
        v.text = f"{fmt.num(n)} auctions checked; no factor (no sale counted)."
        return v
    v.headline += f" · factor {factor:.2f}"
    # D1 safety change: this code never applies the factor. A row written
    # before it carries no policy: whether its factor was applied then is not
    # known from the row (review P1-84).
    policy = (total.get("detail") or {}).get("application_policy")
    if policy == checks.D1_POLICY:
        state = "diagnostic, not applied"
    elif policy is None:
        state = "recorded before the D1 safety change: applied then unknown, not applied now"
    else:
        state = f"offline scenario, application {policy}"
    if factor > FACTOR_HIGH:
        v.tone, v.text = "orange", (f"Factor {factor:.2f} ({state}): the app sees fewer sales"
                                    " than there are, its prices lean prudent.")
        v.rules.add("sale_high")
    elif factor < FACTOR_LOW:
        v.tone, v.text = "red", (f"Factor {factor:.2f} ({state}): the app counts phantom"
                                 " sales, its chances are inflated.")
        v.rules.add("sale_low")
    else:
        v.tone, v.text = "green", (f"Factor {factor:.2f} ({state}): the app counts sales"
                                   f" well on {fmt.num(n)} auctions.")
    if "sale_relist" in v.rules:
        v.text += " Many real sales were taken for cancellations."
    return v


def hidden_flow(result: dict) -> Verdict:
    from . import checks
    r = (result.get("hidden_flow") or [None])[0]
    if not r or not r.get("cases"):
        return Verdict(text="No in-game scans in the last 30 days: scan in game to measure it.")
    share = _f(r.get("value"))
    factor = _f(r.get("value2"))
    v = Verdict(headline=f"{fmt.pct(share)} hidden" if share is not None else "–")
    state = "used" if checks.HIDDEN_FLOW else "shown only"
    if factor is None:
        v.text = f"{fmt.num(int(r['cases']))} scans; no factor yet (no sales an hour)."
        return v
    v.headline += f" · factor {factor:.2f}"
    if factor >= FACTOR_HIGH:
        v.tone = "orange"
        v.text = (f"Factor {factor:.2f} ({state}): many units your scans saw never reached"
                  " an API picture. How many were bought is not known: a diagnostic, nothing"
                  " to change.")
        v.rules.add("hidden_high")   # never conditioned on D1 (reports 25, 25A)
    else:
        v.tone = "green"
        v.text = f"Factor {factor:.2f} ({state}): little demand slips between pictures."
    return v


def backtest(result: dict) -> Verdict:
    rows = result.get("backtest") or []
    current = _part(rows, "current settings")
    if not current or current.get("value2") is None:
        return Verdict(text="No backtest yet: it runs with the statistics at most once a day.")
    base = float(current["value2"])
    others = [r for r in rows if r["part"] != "current settings" and r.get("value2") is not None]
    best = max(others, key=lambda r: r["value2"], default=None)
    v = Verdict(headline=fmt.format_money(int(base)) + " a moment")
    if best and best["value2"] > base and base > 0 \
            and best["value2"] >= base * (1 + BACKTEST_CLEAR):
        gain = best["value2"] / base - 1
        v.tone = "orange"
        v.headline = f"{best['part']} +{gain * 100:.0f}%"
        v.text = (f"\"{best['part']}\" earned {gain * 100:.0f}% more gold per moment than your"
                  " settings in today's replay: exploratory (one day, best of several"
                  " variants), not a reason to change a setting.")
        v.rules.add("bt_variant")
    else:
        v.tone = "green"
        v.text = "Your current settings win or tie (within 10 %): change nothing."
        v.rules.add("bt_current")
    return v


def _in_use(result: dict) -> str:
    ch = (result.get("holdout") or {}).get("choice") or {}
    if ch.get("survival"):
        return "survival"
    cal = ch.get("calibration") or "platt"
    return "raw" if cal == "none" else cal


def holdout(result: dict) -> Verdict:
    ho = result.get("holdout") or {}
    scores = ho.get("scores") or []
    if not scores:
        return Verdict(text="No kept-aside scores yet: they come with the daily replay of the"
                            " statistics.")
    used = _in_use(result)
    row = _part(scores, f"all {used}")
    if not row or row.get("brier") is None:
        return Verdict(text=f"Method in use: {used}; no \"all\" score yet.")
    brier = float(row["brier"])
    v = Verdict(headline=f"Brier {brier:.3f} ({used})")
    bad = [r["part"].split()[0] for r in scores if r["part"].endswith(" " + used)
           and not r["part"].startswith("all") and (r.get("ece") or 0) > ECE_BAD]
    if brier > BRIER_COIN:
        v.tone = "red"
        v.text = (f"Brier {brier:.3f} is worse than a coin (0.25): use the prices, do not trust"
                  " the percentages.")
        v.rules.add("brier_bad")
    elif bad:
        v.tone = "orange"
        v.text = (f"Good overall, but the error is above 10 points at {', '.join(bad)}: check"
                  " Promised vs achieved.")
        v.rules.add("ece_bad")
    else:
        v.tone = "green"
        v.text = (f"Brier {brier:.3f} and error under 10 points with {used}: the chances can be"
                  " trusted.")
    return v


def tiers(result: dict) -> Verdict:
    rows = (result.get("holdout") or {}).get("tiers") or []
    if not rows:
        return Verdict(text="No grades yet: they come with the kept-aside scores.")
    grades = {r["tier"]: str(r.get("grade") or "C") for r in rows}
    count = {g: sum(1 for x in grades.values() if x == g) for g in "ABC"}
    v = Verdict(headline=" ".join(f"{g}×{count[g]}" for g in "ABC" if count[g]))
    c = [t for t, g in grades.items() if g == "C"]
    if c:
        v.rules.add("grade_c")
    if count["A"] and not c:
        v.tone = "green"
    elif count["A"] or count["B"]:
        v.tone = "orange"
    else:
        v.tone = "red"
    good = [t for t, g in grades.items() if g in "AB"]
    v.text = ((f"Reliable for items selling {', '.join(good)}. " if good else "")
              + (f"Be prudent with {', '.join(c)} (grade C)." if c else "Every group is A or B."))
    return v


def ab_margin(pa: float, na: int, pb: float, nb: int) -> float:
    """Margin of error of the gap between two shares (one standard error)."""
    return math.sqrt(pa * (1 - pa) / max(na, 1) + pb * (1 - pb) / max(nb, 1))


def ab(result: dict) -> Verdict:
    rows = result.get("ab") or []
    a, b = _part(rows, "arm A"), _part(rows, "arm B")
    if not a and not b:
        return Verdict(text="No results yet: your auctions of each arm need a mailbox result.")
    nb = int((b or {}).get("cases") or 0)
    na = int((a or {}).get("cases") or 0)
    if nb < AB_MIN_B or not a or a.get("value") is None or b.get("value") is None:
        v = Verdict(headline=f"B: {fmt.num(nb)} auctions",
                    text=f"Only {fmt.num(nb)} auctions in arm B (needs {AB_MIN_B}): the pilot"
                         " says nothing yet.")
        v.rules.add("ab_few")
        return v
    pa, pb = float(a["value"]), float(b["value"])
    margin = ab_margin(pa, na, pb, nb)
    z = abs(pb - pa) / margin if margin else 0.0
    ga, gb = a.get("value2"), b.get("value2")
    winner = None
    if ga is not None and gb is not None and gb != ga:
        winner = "B" if gb > ga else "A"
    v = Verdict(headline=f"{z:.1f} margins")
    if winner and z >= AB_Z and ((winner == "B") == (pb > pa)):
        # presentation only (PO 17-12-2026): a pilot reading is never green and never
        # advises a change of target
        v.text = (f"Arm {winner} is ahead in gold per hour and its sold share is {z:.1f}"
                  " margins apart. Exploratory (a pilot): not a reason to change the target,"
                  " which needs Track E evidence and an express decision of the Product"
                  " Owner.")
        v.rules.add("ab_clear")
    elif z >= AB_Z:
        v.text = (f"Sold {fmt.pct(pa)} (A) against {fmt.pct(pb)} (B): {z:.1f} margins apart,"
                  " but gold per hour does not point the same way; exploratory either way.")
    else:
        v.text = (f"Sold {fmt.pct(pa)} (A) against {fmt.pct(pb)} (B): {z:.1f} margins apart,"
                  f" below the {AB_Z:.0f}-margin pilot signal; exploratory either way.")
    return v


def abr_interval(s: dict) -> str:
    """Net per post of a pilot group with its 95 % interval, as text."""
    def money(v):
        return ("-" if v < 0 else "") + format_money(int(abs(v)))
    if s.get("net_lo") is None:
        return f"{money(s['net'])} (interval needs 2 posts)"
    return f"{money(s['net'])} (approx. 95 %: {money(s['net_lo'])} to {money(s['net_hi'])})"


ABR_CLUSTER_NOTE = ("Intervals are approximate: they take every post as independent and are"
                    " not adjusted for the draw by item + suffix (posts of one item move"
                    " together), so they can be too narrow.")


def abr_size(s: dict) -> str:
    """Posts of a pilot group and, when known, the item variants they come from."""
    v = s.get("variants")
    if v is None:
        return f"{s['posts']} posts"
    return f"{s['posts']} posts of {v} item variant{'' if v == 1 else 's'}"


def abr(result: dict) -> Verdict:
    """PR 4: a descriptive pilot: sizes, results and intervals, never a winner."""
    from . import rulesab
    rows = [r for r in (result.get("abr") or []) if r.get("part") != "start"]
    if not rows:
        return Verdict(text="Pilot, descriptive: no results yet (your posts of each arm need a"
                            " mailbox result).")
    texts = []
    for r in sorted(rows, key=lambda x: str(x["part"])):
        arm, _, kind = str(r["part"]).partition(":")
        s = rulesab.summary(r)
        texts.append(f"{kind}, {arm}: {abr_size(s)}, net per post {abr_interval(s)}")
    return Verdict(headline=f"Pilot: {sum(int(r.get('cases') or 0) for r in rows)} posts",
                   text="Descriptive pilot, too small to name a winner (none is declared). "
                        + "; ".join(texts) + ". " + ABR_CLUSTER_NOTE)


def intrahour(result: dict) -> Verdict:
    ih = result.get("intrahour") or {}
    scans = int(ih.get("scans") or 0)
    if not scans:
        v = Verdict(headline="0 scans", tone="orange",
                    text="No in-game scans in the last pass: the app only sees hourly pictures."
                         " Scan more in game.")
        v.rules.add("scans_none")
        return v
    # lag_measured: the median as measured (it can be below 0); older passes
    # only stored lag_minutes, the delay in use (never below 0)
    lag = ih.get("lag_measured", ih.get("lag_minutes"))
    v = Verdict(headline=f"{fmt.num(scans)} new scans", tone="green")
    total = ih.get("scans_total")
    v.text = (f"{fmt.num(scans)} new scans in this pass"
              + (f" ({fmt.num(int(total))} since you started)" if total else "")
              + f" changed the sale chance of {fmt.num(int(ih.get('changed') or 0))}"
              " auctions; ")
    if lag is None:
        v.text += "the age of the API pictures is not measured yet (too few new prices)."
        return v
    v.text += f"API pictures are about {lag} minutes old."
    if float(lag) < 0:
        v.text += " (below 0 cannot be: 0 is used)."
    if not LAG_ODD[0] <= float(lag) <= LAG_ODD[1]:
        v.tone = "orange"
        v.text += " That delay looks odd: if it stays so for days, report it."
    return v


def promise_tone(gap: float | None) -> str | None:
    if gap is None:
        return None
    if gap >= -PROMISE_ORANGE:
        return "green"
    return "orange" if gap >= -PROMISE_RED else "red"


def promised(result: dict) -> Verdict:
    rows = [r for r in result.get("promised") or [] if r.get("cases")]
    # the horizon you sell with (Price Broker "Sell within"), else 8 h
    row = next((r for r in rows if r.get("main")), None) or _part(rows, "8h")
    if not row or row.get("gap") is None:
        return Verdict(text="No results yet: it needs your Price Broker posts with mailbox"
                            " results.")
    gap = float(row["gap"])
    label = str(row["part"]).replace("h", " h")
    v = Verdict(headline=f"{fmt.pct(row['promised'])} → {fmt.pct(row['sold'])}",
                tone=promise_tone(gap))
    if v.tone == "green":
        v.text = (f"{label}: the app kept its promise on {fmt.num(row['cases'])} of your"
                  " auctions.")
    else:
        v.text = (f"{label}: {abs(gap) * 100:.0f} points under the promise on"
                  f" {fmt.num(row['cases'])} auctions: the app is optimistic with yours.")
        if v.tone == "red":
            v.rules.add("promise_red")
    return v


def by_mode(result: dict) -> Verdict:
    rows = [m for m in result.get("by_mode") or [] if m.get("posts")]
    if not rows:
        return Verdict(text="No Price Broker posts with a result yet.")
    # The posts of Price Broker before 1.8.0 have no mode: they cannot win.
    known = [m for m in rows if m.get("mode") is not None]
    best = max((m for m in known if m.get("gold_per_hour") is not None),
               key=lambda m: m["gold_per_hour"], default=None)
    if best is None:
        return Verdict(headline=f"{len(known)} modes" if known else "",
                       text="No post with a known price mode has come back sold or"
                            " unsold yet (posts made before Price Broker 1.8.0 have no mode).")
    if len(known) == 1:
        return Verdict(headline=str(best.get("mode_name") or ""),
                       text=f"Only the {best.get('mode_name')} button has results so far:"
                            " nothing to compare it with yet.")
    return Verdict(headline=str(best.get("mode_name") or ""),
                   text=f"{best.get('mode_name')} earned the most gold per hour listed (you pick"
                        " the button, so the comparison may be biased).")


READERS = {"sale_check": sale_check, "hidden_flow": hidden_flow, "backtest": backtest,
           "holdout": holdout, "tiers": tiers, "ab": ab, "abr": abr, "intrahour": intrahour,
           "promised": promised, "by_mode": by_mode}


def verdicts(result: dict) -> dict[str, Verdict]:
    """The reading of every block for the rows of Market.checks."""
    out = {}
    for key, read in READERS.items():
        try:
            out[key] = read(result or {})
        except (KeyError, TypeError, ValueError):   # odd rows: shown as no reading
            out[key] = Verdict()
    return out


def active_rules(result: dict) -> set:
    return set().union(*(v.rules for v in verdicts(result).values()))
