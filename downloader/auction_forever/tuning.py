"""Every behaviour setting and threshold of the analyses, in one place.

Each parameter lives as a constant in the module that uses it (sellmodel.py,
kpis.py, analysis.py, ...). This registry gives each one a name, a group, a
range and an explanation, keeps the user's values in config.json ("analysis")
and writes them into those modules with apply(). The Settings page builds its
analysis tabs from GROUPS / PARAMS, and the Formulas & methodology page shows
the values in use.

apply() is called when the app starts, after the settings are saved and in
the download process, so the GUI and the downloads always compute with the
same values.
"""

from __future__ import annotations

import importlib
import logging
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Param:
    key: str
    group: str
    label: str
    default: float | int | bool
    kind: str = "float"        # float / int / pct / money / bool / hours / days
    lo: float = 0
    hi: float = 1e9
    help: str = ""
    # (module, attribute, factor): module.attribute = value * factor (int when
    # the default is an int). Several targets when two modules share a value.
    targets: tuple = field(default_factory=tuple)
    # Price algorithm tab only: the heading the factor is listed under.
    section: str = ""

    def clean(self, value):
        """The value in range and of the right type (the default when unusable)."""
        if self.kind == "bool":
            return bool(value) if isinstance(value, (bool, int)) else self.default
        try:
            v = float(value)
        except (TypeError, ValueError):
            return self.default
        if v != v:  # NaN
            return self.default
        v = min(max(v, self.lo), self.hi)
        return int(round(v)) if isinstance(self.default, int) else v


GROUPS = (
    ("sell", "Price algorithm",
     "Every factor that decides the prices to sell within 2, 8 and 24 hours, with its"
     " recommended value."),
    ("timing", "Duration and timing",
     "How long to post an item for, whether to sell now or wait for a better hour or day,"
     " and how your unsold auctions change that advice."),
    ("classic", "Market statistics",
     "The classic statistics of every item: max and min price, sell chance, trends."),
    ("own", "Calibration and my results",
     "How the chances are checked against what really sold, and how your own auctions"
     " (mailbox results) are matched and spread (their weight is on the Price algorithm"
     " tab)."),
    ("flip", "Flipping",
     "When a cheap listing is a clear chance to buy and post again, and how much to buy."),
    ("advice", "My auctions and alerts",
     "The advice on your listed auctions, the data age warning and the notices."),
    ("patterns", "Patterns and events",
     "Hour and weekday patterns, undercuts and the gold per hour comparison."),
    ("craft", "Crafting",
     "How the Crafting page values what you make and prices the reagents, and how the craft"
     " list becomes the Broker Buy list."),
    ("gold", "Gold",
     "The Gold page: how the gold ledger of your characters is counted, the periods of its"
     " charts and how many items and characters it lists."),
    ("work", "Background work",
     "The download, the statistics and the addon import run side by side, each in its own"
     " process: how often, how long a write waits for another one, and how often the Log"
     " shows a running task."),
)
GROUP_NAMES = {k: name for k, name, _ in GROUPS}

CR = "auction_forever.crafting"
CF = "auction_forever.craftfloor"
T = "auction_forever.selltiming"
W = "auction_forever.background"
B = "auction_forever.backup"
SJ = "auction_forever.statsjob"
PL = "auction_forever.perflog"
FR = "auction_forever.freshness"
PR = "auction_forever.profiling"
FL = "auction_forever.flipresults"
FB = "auction_forever.flipbudget"
FS = "auction_forever.flipsupport"
BL = "auction_forever.buylist"
AS = "auction_forever.autospend"
SR = "auction_forever.sellresults"
CK = "auction_forever.checks"
BT = "auction_forever.backtest"
H = "auction_forever.history"
BE = "auction_forever.broker_export"
SC = "auction_forever.saleclock"
GL = "auction_forever.goldledger"
SY = "auction_forever.syncstate"
LS = "auction_forever.listsync"
AU = "auction_forever.addonupdate"
SH2 = "auction_forever.synchealth"
WM = "auction_forever.wonmails"
IH = "auction_forever.intrahour"
HO = "auction_forever.holdout"
SV = "auction_forever.survival"
SP = "auction_forever.sellplan"
SH = "auction_forever.shuffle"
MR = "auction_forever.matrisk"
GP = "auction_forever.gearprice"
WR = "auction_forever.wallrule"
FT = "auction_forever.filltable"
RA = "auction_forever.rulesab"
KS = "auction_forever.kpisnapshot"
S, K, A, M, F, O, P = ("auction_forever.sellmodel", "auction_forever.kpis",
                       "auction_forever.analysis", "auction_forever.myauctions",
                       "auction_forever.flipping", "auction_forever.ownresults",
                       "auction_forever.alerts")

# Headings of the Price algorithm tab, in order.
SEC_AIM = "What you aim for"
SEC_LIVE = "Live order book (protects you from underpricing)"
SEC_LIMITS = "Limits from past sales"
SEC_HISTORY = "How the history is weighted"
SEC_LEARN = "Learning from what really sold"
SEC_COSTS = "Costs"
SEC_GEAR = "Gear: item + suffix"
SECTIONS = (SEC_AIM, SEC_LIVE, SEC_LIMITS, SEC_HISTORY, SEC_LEARN, SEC_COSTS, SEC_GEAR)

PARAMS: tuple[Param, ...] = (
    # -- price algorithm (sellmodel.py and the prices it uses) ---------------------------
    Param("sell_target", "sell", "Chance to sell aimed at", 0.80, "pct", 0.5, 0.99,
          "The 2 / 8 / 24 h prices are the highest prices that sell in time with at least"
          " this chance (after calibration).", ((S, "TARGET", 1),), section=SEC_AIM),
    Param("interval_z", "sell", "Price interval width (z)", 1.28, "float", 0.5, 3.0,
          "Width of the interval shown around a price: 1.28 = 80 % interval, 1.96 = 95 %.",
          ((S, "INTERVAL_Z", 1),), section=SEC_AIM),
    Param("ev_per_hour", "sell", "Also give the most gold per hour", True, "bool",
          help="Besides the 80 % prices, find the price and listing time that give the most"
               " gold per hour counting a re-post when it does not sell.",
          targets=((S, "EV_PER_HOUR", 1),), section=SEC_AIM),
    Param("market_floor", "sell", "Never price far below the cheapest listing", True, "bool",
          help="The 2 / 8 / 24 h prices never go under the cheapest competing listing minus the"
               " undercut below. Below that listing every price is first in the queue anyway,"
               " so a lower price only loses gold.",
          targets=((S, "MARKET_FLOOR", 1),), section=SEC_LIVE),
    Param("max_undercut", "sell", "Undercut the cheapest listing by at most", 0.0, "pct", 0,
          0.5, "How far under the cheapest competing listing a price may go. 0 = 1 copper"
          " under it (first in the queue, the usual choice). Raise it only for items that are"
          " undercut very fast.", ((S, "MAX_UNDERCUT", 1),), section=SEC_LIVE),
    Param("bait_skip", "sell", "Ignore bait: cheapest share of a day of sales", 0.10, "pct", 0,
          1, "A few very cheap units (bait) do not set the market: the cheapest units up to"
          " this share of a usual day of sales are skipped when the cheapest listing is found."
          " They still count in the queue. 0 = the single lowest price.",
          ((S, "BAIT_SKIP", 1),), section=SEC_LIVE),
    Param("follow_market_up", "sell", "Follow the market above recent sales", True, "bool",
          help="When the cheapest listing is dearer than 90 % of the recent sales (P90), the"
               " price may follow it up (1 copper under it) instead of staying at P90, which"
               " would undercut everyone.",
          targets=((S, "FOLLOW_MARKET_UP", 1),), section=SEC_LIVE),
    Param("top_of_queue", "sell", "Post first in the queue when the chance is not reached",
          True, "bool",
          help="When no price at or above the market floor reaches the chance aimed at, give"
               " that floor price anyway (first in the queue) with its real, lower chance."
               " Off = show 'wait' instead.",
          targets=((S, "TOP_OF_QUEUE", 1),), section=SEC_LIVE),
    Param("floor_q", "sell", "Never below this percentile of recent sales", 0.25, "pct", 0,
          0.5, "The min price (floor) is this percentile of the genuine sale prices of the"
          " statistics window (25 % = P25). A price under it is shown as 'wait'. 0 = no floor."
          " Applies from the next statistics run.", ((K, "FLOOR_Q", 1),), section=SEC_LIMITS),
    Param("engine_days", "sell", "History used by the model", 28, "days", 7, 28,
          "Days of hourly demand and new listings the sell-time model looks at.",
          ((S, "ENGINE_DAYS", 1),), section=SEC_HISTORY),
    Param("half_life_days", "sell", "Weight halves every", 7.0, "days", 1, 28,
          "Older windows weigh less: the weight of a window halves every this many days.",
          ((S, "HALF_LIFE_H", 24),), section=SEC_HISTORY),
    Param("hour_spread", "sell", "Same hour of the day +-", 1, "hours", 0, 6,
          "Past windows start within this many hours of the current hour of the day.",
          ((S, "HOUR_SPREAD", 1),), section=SEC_HISTORY),
    Param("min_windows", "sell", "Windows needed", 20, "int", 5, 200,
          "Past windows at the same hour of the day needed; with fewer, windows of every"
          " hour are used and the confidence is C.", ((S, "MIN_WINDOWS", 1),), section=SEC_HISTORY),
    Param("min_coverage", "sell", "Scans needed in a window", 0.8, "pct", 0.3, 1.0,
          "Share of the hours of a window that must have a scan for it to count.",
          ((S, "MIN_COVERAGE", 1),), section=SEC_HISTORY),
    Param("k_shrink", "sell", "Pull toward the region (K)", 20.0, "float", 0, 500,
          "Thin markets lean on the whole region: weight n / (n + K) on their own data.",
          ((S, "K_SHRINK", 1),), section=SEC_HISTORY),
    Param("min_engine_units", "sell", "Sales needed to run the model", 5, "int", 1, 500,
          "Genuine units sold in 14 days needed before the 2 / 8 / 24 h prices are given.",
          ((A, "MIN_ENGINE_UNITS", 1),), section=SEC_HISTORY),
    Param("isotonic", "sell", "Recalibrate the chances", True, "bool",
          help="Correct the chances of the model with what really sold (isotonic"
               " regression per auction house and listing time).",
          targets=((A, "USE_ISOTONIC", 1),), section=SEC_LEARN),
    Param("own_weight", "sell", "Weight of my results", 5.0, "float", 0, 50,
          "One of your own auctions (its mailbox result) counts as this many auctions seen"
          " through the API when the chances are corrected.", ((O, "OWN_WEIGHT", 1),), section=SEC_LEARN),
    Param("cut_faction", "sell", "Auction house cut (faction)", 0.05, "pct", 0, 0.5,
          "Cut taken from a sale in the Alliance and Horde auction houses.",
          ((S, "CUT_FACTION", 1),), section=SEC_COSTS),
    Param("cut_neutral", "sell", "Auction house cut (neutral)", 0.15, "pct", 0, 0.5,
          "Cut taken from a sale in the neutral (Blackwater) auction house.",
          ((S, "CUT_NEUTRAL", 1),), section=SEC_COSTS),
    Param("objective", "sell", "Recommended price aims for", 2, "int", 0, 2,
          "The one price Price Broker fills in: 0 = the chance aimed at (the 8 h price),"
          " 1 = the most gold per hour (counting re-posts), 2 = balanced: the most gold per"
          " hour among the prices and listing times that still sell within that listing"
          " time with the chances below (quant review 4).",
          ((S, "OBJECTIVE", 1),), section=SEC_AIM),
    Param("min_chance_2h", "sell", "Balanced: 2 h listing sells with at least", 0.25, "pct",
          0, 0.99, "With 'balanced', a 2 h listing is used only at prices that sell within"
          " 2 h with at least this chance.", ((S, "MIN_CHANCE_2H", 1),), section=SEC_AIM),
    Param("min_chance_8h", "sell", "Balanced: 8 h listing sells with at least", 0.40, "pct",
          0, 0.99, "Same for an 8 h listing.", ((S, "MIN_CHANCE_8H", 1),), section=SEC_AIM),
    Param("min_chance_24h", "sell", "Balanced: 24 h listing sells with at least", 0.60, "pct",
          0, 0.99, "Same for a 24 h listing.", ((S, "MIN_CHANCE_24H", 1),), section=SEC_AIM),
    Param("follow_up_limit", "sell", "Follow a dearer market at most (above P90)", 1.0, "pct",
          0, 10, "When the cheapest listing is far above recent sales, the price follows it"
          " only up to this share above P90 (100 % = twice P90). 0 = no limit.",
          ((S, "FOLLOW_UP_LIMIT", 1),), section=SEC_LIVE),
    Param("queue_top_min_chance", "sell", "First in the queue only with a chance of at least",
          0.25, "pct", 0, 0.99, "When even the first place in the queue sells with less"
          " than this chance in time, the advice is 'wait' instead of a price. 0 = always"
          " give the first place.", ((S, "QUEUE_TOP_MIN_CHANCE", 1),), section=SEC_LIVE),
    Param("own_out_of_book", "sell", "Leave my own auctions out of the competition", True,
          "bool", help="Your own listings (seller seen by the in-game scan) are not counted as"
                       " competition in the queue, the market floor and the flips.",
          targets=((A, "OWN_OUT_OF_BOOK", 1),), section=SEC_LIVE),
    Param("floor_rule", "sell", "Wait under the min price (P25)", False, "bool",
          help="A price under the min price (percentile above) is shown as 'wait'. Off by"
               " default: the reserve price below does this job with today's market.",
          targets=((S, "FLOOR_RULE", 1),), section=SEC_LIMITS),
    Param("reserve_rule", "sell", "Wait under the reserve price", True, "bool",
          help="A price under the reserve price (what keeping the item is worth: the best"
               " expected price of the next days less the cost of waiting) is shown as"
               " 'wait'.", targets=((S, "RESERVE_RULE", 1),), section=SEC_LIMITS),
    Param("reserve_days", "sell", "Reserve price: days looked ahead", 3, "days", 0, 14,
          "The reserve price is the best of the price now moved by the day of the week"
          " pattern for each of the next this many days (0 = the price now).",
          ((T, "RESERVE_DAYS", 1),), section=SEC_LIMITS),
    Param("reserve_carry_day", "sell", "Reserve price: cost of waiting a day", 0.02, "pct", 0,
          0.5, "Each day of waiting takes this share off the reserve price (deposit, gold"
          " tied up, risk).", ((T, "RESERVE_CARRY_DAY", 1),), section=SEC_LIMITS),
    Param("reserve_sales_anchor", "sell", "Reserve price: usual level from the sales", True,
          "bool", help="The reserve price expects the price to return to the fair value of"
          " the sales. Off: to the usual cheapest listing, which a lone dear listing can hold"
          " far above every sale (posts then sat unsold at several times the market).",
          targets=((T, "RESERVE_SALES_ANCHOR", 1),), section=SEC_LIMITS),
    Param("reserve_cap_q", "sell", "Reserve price: at most this sales percentile", 75, "int",
          0, 90, "The reserve price is never above this percentile of the sales (25, 50, 75"
          " or 90; the next one up is used), or the cheapest price now when higher. 0 = no"
          " cap.", ((T, "RESERVE_CAP_Q", 1),), section=SEC_LIMITS),
    Param("liq_days", "sell", "Liquidation value: days of sales at the 24 h price", 3.0,
          "float", 0.5, 30, "Units you hold are valued at the 24 h price for this many usual"
          " days of sales; the units beyond, at the share below of the floor price. Used by"
          " the Portfolio, the flip capital, My flips and the unsold units of a flip.",
          ((S, "LIQ_DAYS", 1),), section=SEC_COSTS),
    Param("liq_extra", "sell", "Liquidation value: units beyond, share of the floor", 0.85,
          "pct", 0, 1, "Value of the units held beyond the days above, as a share of the"
          " floor price (after the cut).", ((S, "LIQ_EXTRA", 1),), section=SEC_COSTS),

    # -- duration and timing (selltiming.py) ------------------------------------------
    Param("timing_horizon", "timing", "Timing advice for the price that sells within", 8,
          "hours", 2, 24, "The sell now / wait advice compares the price that sells within"
          " this many hours (2, 8 or 24; other values use the next listing time) now and"
          " later. Price Broker Forever shows it next to that price.",
          ((T, "PLAN_HORIZON", 1),)),
    Param("repost_cost", "timing", "Cost of posting again", 0.01, "pct", 0, 0.5,
          "Each time an auction comes back unsold you collect it and post it again, and its"
          " price may be stale: counted as this share of the price. Higher = longer"
          " listings.", ((T, "REPOST_COST", 1),)),
    Param("duration_tie", "timing", "Prefer the shorter listing within", 0.005, "pct", 0, 0.2,
          "Listing times whose expected cost differs by less than this share of the price"
          " count as equal, and the shorter one is chosen (the price stays fresh).",
          ((T, "DURATION_TIE", 1),)),
    Param("timing_on", "timing", "Advise when to sell", True, "bool",
          help="Compare selling now with later hours of today and the next days, and advise"
               " waiting when it pays enough.", targets=((T, "TIMING", 1),)),
    Param("wait_min_gain", "timing", "Wait only for a gain of at least", 0.05, "pct", 0, 1,
          "Waiting is advised only when the later price, after the cost of waiting, is at"
          " least this much higher than the price now.", ((T, "WAIT_MIN_GAIN", 1),)),
    Param("wait_cost_day", "timing", "Cost of waiting a day", 0.01, "pct", 0, 0.5,
          "Gold tied up and the risk that the market moves: each day of waiting must earn"
          " this share of the price more.", ((T, "WAIT_COST_DAY", 1),)),
    Param("slot_step", "timing", "Later today: try every", 3, "hours", 1, 12,
          "Start hours tried later today (every this many hours; with the same hour of the"
          " day +- spread of the Price algorithm tab they cover the whole day). Smaller ="
          " slower statistics.", ((T, "SLOT_STEP_H", 1),)),
    Param("max_wait_days", "timing", "Look ahead up to", 3, "days", 0, 7,
          "Days ahead compared with selling now (0 = only later today).",
          ((T, "MAX_WAIT_DAYS", 1),)),
    Param("trend_trust", "timing", "Share of the 7-day trend expected to go on", 0.5, "pct",
          0, 1, "Without a known return toward the usual price, the next days follow this"
          " share of the trend of the last 7 days.", ((T, "TREND_TRUST", 1),)),
    Param("weekday_weeks", "timing", "Weekday effect: weeks needed", 4, "int", 2, 13,
          "Weeks of daily prices needed before a weekday counts as dearer or cheaper.",
          ((T, "WEEKDAY_WEEKS", 1),)),
    Param("weekday_agree", "timing", "Weekday effect: weeks that agree", 0.75, "pct", 0.5, 1,
          "Share of those weeks where the weekday was on the same side of its week.",
          ((T, "WEEKDAY_AGREE", 1),)),
    Param("weekday_min", "timing", "Weekday effect: at least", 0.03, "pct", 0, 0.5,
          "Smallest weekday effect used.", ((T, "WEEKDAY_MIN", 1),)),
    Param("stuck_after", "timing", "Sell faster after unsold in a row", 2, "int", 1, 20,
          "When this many of your auctions of an item came back unsold (expired or"
          " cancelled) since its last sale, the advice is to sell now at the 2 h price"
          " instead of waiting again.", ((T, "STUCK_AFTER", 1),)),
    Param("queue_max_h", "timing", "Waiting for cheaper units: at most", 72, "hours", 1, 336,
          "When only a price under the min price would sell, the wait shown is the time for"
          " buyers to take the cheaper units, at most this long.", ((T, "QUEUE_MAX_H", 1),)),
    Param("queue_recheck_h", "timing", "Wait when the time cannot be counted", 6, "hours", 1,
          72, "Every Wait has a time. When the wait for the cheaper units cannot be counted"
          " (no sales rate known, or nothing listed under the min price), the advice is to"
          " wait this long and check again. Price Broker uses it too.",
          ((T, "QUEUE_RECHECK_H", 1),)),
    Param("unsold_days", "timing", "Count my unsold auctions over", 60, "days", 7, 365,
          "Days of mailbox results (sold / expired / cancelled) counted per item.",
          ((T, "OWN_DAYS", 1),)),
    # -- classic statistics (kpis.py) -----------------------------------------------
    Param("window_days", "classic", "Statistics window", 14, "days", 3, 30,
          "Days of ended auctions the market statistics use.", ((K, "WINDOW_DAYS", 1),)),
    Param("target_str", "classic", "Max price: sell chance", 0.50, "pct", 0.1, 0.95,
          "The price curve gives the highest price that still sells with this chance.",
          ((K, "TARGET_STR", 1),)),
    Param("k_queue", "classic", "Max price: share of demand", 0.6, "pct", 0.1, 2.0,
          "Units cheaper than you that 8 h of demand can still buy (queue limit).",
          ((K, "K_QUEUE", 1),)),
    Param("prior_k", "classic", "Price curve prior (units)", 5, "int", 0, 100,
          "Strength of the prior of the price curve, in units.", ((K, "PRIOR_K", 1),)),
    Param("outlier_factor", "classic", "Ignore listings above x P50", 3.0, "float", 1.5, 20,
          "Listings dearer than this many times the median sale never compete.",
          ((K, "OUTLIER_FACTOR", 1),)),
    Param("trend_alert", "classic", "Trend arrow beyond", 0.15, "pct", 0.01, 1.0,
          "3-day median against the 14-day median: an arrow beyond this change.",
          ((K, "TREND_ALERT", 1),)),
    Param("undercut", "classic", "Cancellation: cheaper listing", 0.95, "pct", 0.5, 1.0,
          "An auction that vanished while a listing this much cheaper stayed was cancelled,"
          " not sold.", ((K, "UNDERCUT", 1),)),
    Param("smooth_hours", "classic", "Smoothed sales: prior weight", 72.0, "hours", 0, 2000,
          "Sales per hour of rare items are pulled toward the rate of their item class with"
          " the weight of this many hours of data (Gamma-Poisson).",
          ((A, "SMOOTH_HOURS", 1),)),
    Param("bait_share", "classic", "Usual price: units to buy", 0.10, "pct", 0.0, 1.0,
          "\"Now vs usual\" and the buy price use the average price of the cheapest units"
          " up to this share of a day of sales (at least 1 unit), so one cheap bait unit"
          " does not look like a deal. 0 = the single lowest price.",
          ((K, "BAIT_SHARE", 1),)),
    Param("scan_clock_tolerance", "classic", "Data age: clock tolerance", 0.25, "hours", 0, 2,
          "The age of the data is the time of the auction scan the statistics used (Blizzard's"
          " clock). A scan time up to this much after the run that read it is taken as this"
          " PC's clock being behind and counts as the run's time; beyond it the age is unknown"
          " (and the log says so).", ((BE, "CLOCK_TOLERANCE_H", 1),)),
    # -- calibration and own results ---------------------------------------------------
    Param("dp_scope", "timing", "Price / listing / wait plan for", 1, "int", 0, 2,
          "Quant review 9: plan the price, listing time and waiting together (dynamic"
          " programming): 0 = off, 1 = items you hold, list or posted in the last 30 days,"
          " 2 = every item (slow).", ((SP, "SCOPE", 1),)),
    Param("dp_horizon", "timing", "Plan: hours ahead", 72, "hours", 8, 336,
          "How far ahead the plan looks.", ((SP, "HORIZON_H", 1),)),
    Param("dp_step", "timing", "Plan: hours between decisions", 2, "hours", 1, 12,
          "Each step either posts or waits this many hours.", ((SP, "STEP_H", 1),)),
    Param("dp_carry_day", "timing", "Plan: cost of holding a day", 0.01, "pct", 0, 0.5,
          "Share of the value lost per day of holding (gold tied up, risk).",
          ((SP, "CARRY_RATE_DAY", 1),)),
    Param("dp_salvage", "timing", "Plan: value left at the end (share of the floor)", 0.85,
          "pct", 0, 1, "What the stack is worth when the plan ends unsold: this share of its"
          " sell floor, after the cut.", ((SP, "SALVAGE", 1),)),
    Param("exact_clock", "own", "Unknown ends: use the listing time", True, "bool",
          help="Quant review 1: an auction that vanished between two pictures without a clear"
               " sign counts as sold with the chance that it vanished before its listing time"
               " (2, 8 or 24 h from the time it was posted) ran out.",
          targets=((SC, "EXACT_CLOCK", 1),)),
    Param("last_share", "own", "Unknown ends: share bought when it could also have run out",
          0.20, "pct", 0, 1, "Of the auctions that could have run out in the same hour, this"
          " share is taken as bought.", ((SC, "LAST_SHARE", 1),)),
    Param("max_post_gap", "own", "Unknown ends: picture gap trusted (hours)", 2.0, "hours", 0.5,
          24, "When the picture before the first sighting is older than this, the posting time"
          " is not known well enough and the old weight is used.",
          ((SC, "MAX_POST_GAP_H", 1),)),
    Param("ingame_timing", "own", "Time the auctions with the in-game scans", True, "bool",
          help="Quant review 11: the scans of the in-game addon say, to the minute, which"
               " auctions were still listed and which were gone: they narrow the moment each"
               " auction ended and so its chance to have been bought.",
          targets=((IH, "INGAME_TIMING", 1),)),
    Param("api_lag_auto", "own", "Measure the delay of the API pictures", True, "bool",
          help="Compares the in-game scans with the API pictures to measure how old a picture"
               " is when it is published.", targets=((IH, "API_LAG_AUTO", 1),)),
    Param("api_lag_min", "own", "Delay of the API pictures when not measured (minutes)", 0.0,
          "float", 0, 60, "Used until enough in-game scans measure it.",
          ((IH, "API_LAG_MIN", 1),)),
    Param("lag_scans", "own", "Delay: in-game scans combined", 10, "int", 1, 200,
          "The delay is the median of this many latest scans.", ((IH, "LAG_SCANS", 1),)),
    Param("wait_final_h", "own", "In-game scans: wait for the next API picture (hours)", 6.0,
          "hours", 1, 48, "A scan is used once the API picture after it is in; one still"
          " waiting holds back the later scans this long, then it is left out.",
          ((IH, "WAIT_FINAL_H", 1),)),
    Param("calib_method", "own", "Correction of the chances", 3, "int", 0, 3,
          "Quant review 2: 0 = none, 1 = isotonic (steps), 2 = Platt (smooth curve), 3 = auto:"
          " the one that predicted best the newest auctions kept aside.",
          ((HO, "CALIB_METHOD", 1),)),
    Param("holdout_share", "own", "Check: newest share of auctions kept aside", 0.30, "pct",
          0.05, 0.9, "Corrections are fitted on the older auctions and scored on these.",
          ((HO, "HOLDOUT_SHARE", 1),)),
    Param("holdout_min", "own", "Check: kept auctions needed to decide", 40, "int", 5, 10000,
          "With fewer, the Platt curve is used.", ((HO, "HOLDOUT_MIN", 1),)),
    Param("survival_mode", "own", "Hazard model of the time to sell", 1, "int", 0, 2,
          "Quant review 5: 0 = off, 1 = used instead of the queue model when it predicted the"
          " kept auctions better, 2 = always.", ((HO, "SURVIVAL_MODE", 1),)),
    Param("survival_min_cases", "own", "Hazard model: auctions needed", 60, "int", 10, 100000,
          "Replayed auctions needed to fit it.", ((SV, "MIN_CASES", 1),)),
    Param("survival_ridge", "own", "Hazard model: shrinkage of the slopes", 1.0, "float", 0,
          100, "Pulls the effects toward 0 (steadier with few cases).", ((SV, "RIDGE", 1),)),
    Param("grade_mode", "own", "Confidence grade from", 1, "int", 0, 2,
          "Quant review 7: 0 = the amount of data (class pooling), 1 = how accurate the chances"
          " proved for items with as many sales a day, 2 = the lower of both.",
          ((HO, "GRADE_MODE", 1),)),
    Param("grade_ece_a", "own", "Grade A: chance error at most", 0.05, "pct", 0, 0.5,
          "Average gap between the chance given and the share sold (kept auctions).",
          ((HO, "GRADE_ECE_A", 1),)),
    Param("grade_ece_b", "own", "Grade B: chance error at most", 0.10, "pct", 0, 0.5,
          "Same for grade B.", ((HO, "GRADE_ECE_B", 1),)),
    Param("grade_min_a", "own", "Grade A: kept auctions at least", 100, "int", 1, 100000,
          "Auctions of the group kept aside needed for A.", ((HO, "GRADE_MIN_A", 1),)),
    Param("grade_min_b", "own", "Grade B: kept auctions at least", 30, "int", 1, 100000,
          "Same for B.", ((HO, "GRADE_MIN_B", 1),)),
    Param("journal_match", "own", "Promise check: post price within", 0.02, "pct", 0, 1,
          "A post counts as following the journal's recommended price within this share.",
          ((O, "JOURNAL_MATCH", 1),)),
    Param("backtest_truth", "own", "Backtest: use what really happened", 1, "int", 0, 1,
          "Quant review 6: 1 = a variant's price is judged by the real outcome of the replayed"
          " auction where it settles it (sold at a dearer price, or unsold at a cheaper one);"
          " the queue rule only for the rest. 0 = the queue rule always.",
          ((BT, "BACKTEST_TRUTH", 1),)),
    Param("ab_share", "own", "A/B test: share of items in arm B", 0.20, "pct", 0, 0.5,
          "Each week this share of the items (drawn by item and week) is priced with the"
          " objective below: a pilot comparison on your own auctions, exploratory evidence"
          " only (it cannot decide the objective).",
          ((BT, "AB_SHARE", 1),)),
    Param("ab_objective_b", "own", "A/B test: arm B aims for", 0, "int", 0, 2,
          "0 = the chance aimed at, 1 = the most gold per hour, 2 = balanced.",
          ((BT, "AB_OBJECTIVE_B", 1),)),
    Param("isotonic_min_cases", "own", "Cases needed to recalibrate", 60, "int", 10, 5000,
          "Checked auctions needed before the correction is used.",
          ((A, "ISOTONIC_MIN_CASES", 1),)),
    Param("calibration_cases", "own", "Auctions checked per day", 1000, "int", 50, 5000,
          "Past auctions replayed once a day per auction house to check the chances.",
          ((A, "CALIBRATION_CASES", 1),)),
    Param("calibration_hours", "own", "Check every", 20, "hours", 1, 168,
          "Hours between two checks of the chances of an auction house.",
          ((A, "CALIBRATION_HOURS", 1),)),
    Param("own_sigma_market", "own", "My results: auction house spread", 1.0, "float", 0.05,
          5, "How far your results may move the chances of a whole auction house (log-odds,"
          " the prior's standard deviation). Smaller = more data needed.",
          ((O, "SIGMA_MARKET", 1),)),
    Param("own_sigma_item", "own", "My results: item spread", 0.7, "float", 0.05, 5,
          "How far your results of one item may move its chances beyond the auction house"
          " correction (log-odds).", ((O, "SIGMA_ITEM", 1),)),
    Param("own_days", "own", "My results: history", 60, "days", 7, 365,
          "Days of your mailbox results used.", ((O, "OWN_DAYS", 1),)),
    Param("own_half_life", "own", "My results: weight halves every", 21.0, "days", 1, 365,
          "Older results of yours weigh less.", ((O, "OWN_HALF_LIFE_D", 1),)),
    Param("promise_out_of_sample", "own", "Promised vs achieved: only earlier results", True,
          "bool", help="Each auction's promise uses the correction learned from your auctions"
          " that had ended before it was posted. Off: the correction of now, fitted on the"
          " same auctions it is judged on (the promise then follows what sold).",
          targets=((O, "PROMISE_OUT_OF_SAMPLE", 1),)),
    Param("promise_horizon", "own", "Promised vs achieved: tile horizon", 0, "hours", 0, 24,
          "2, 8 or 24 h for the Checks tile; 0 = the \"Sell within\" you used most in Price"
          " Broker (else 8 h).", ((O, "PROMISE_HORIZON", 1),)),
    Param("own_match_hours", "own", "Post and mail: time slack", 2.0, "hours", 0, 12,
          "A posted auction and its mail belong together when the mail arrives at most the"
          " listing time plus this many hours after posting.", ((O, "MATCH_SLACK_H", 1),)),
    Param("grade_pool", "own", "Confidence: pool items of the same kind", True, "bool",
          help="The confidence grade (A / B / C) of an item with few sales of its own borrows"
               " the sell rate of items of the same class, weighted K / (n + K).",
          targets=((A, "GRADE_POOL", 1),)),
    Param("grade_pool_k", "own", "Confidence: weight of the item class (K)", 20.0, "float", 0,
          500, "How many sales the class is worth in the pooled grade.",
          ((A, "GRADE_POOL_K", 1),)),
    Param("grade_a_n", "own", "Grade A: sales (pooled) at least", 100, "int", 1, 10000,
          "Pooled sales needed for grade A.", ((A, "GRADE_A_N", 1),)),
    Param("grade_b_n", "own", "Grade B: sales (pooled) at least", 30, "int", 1, 10000,
          "Pooled sales needed for grade B.", ((A, "GRADE_B_N", 1),)),
    Param("grade_a_days", "own", "Grade A: history at least (days)", 7, "days", 0, 90,
          "Days of hourly history needed for grade A.", ((A, "GRADE_A_DAYS", 1),)),
    Param("grade_a_width", "own", "Grade A: price interval at most", 0.20, "pct", 0.01, 2,
          "Width of the 8 h price interval, as a share of the price, allowed for grade A.",
          ((A, "GRADE_A_WIDTH", 1),)),
    Param("grade_b_width", "own", "Grade B: price interval at most", 0.35, "pct", 0.01, 2,
          "Width of the 8 h price interval allowed for grade B.", ((A, "GRADE_B_WIDTH", 1),)),
    # The former "Sale check: correct the demand" switch is gone (PR 10F safety
    # change): the sale check is a diagnostic and its factor is never applied.
    # A saved value of it is ignored (clean keeps known keys only).
    Param("sale_check_min", "own", "Sale check: auctions needed", 30, "int", 1, 10000,
          "Checked auctions needed before the sale check shows a candidate factor. It is a"
          " diagnostic only: the demand is never scaled by it.",
          ((CK, "SALE_CHECK_MIN", 1),)),
    Param("check_days", "own", "Checks: days looked at", 30, "days", 1, 365,
          "Days of results and in-game scans used by the sale check and the hidden flow.",
          ((CK, "CHECK_DAYS", 1),)),
    Param("hidden_flow", "own", "Add the demand the hourly downloads miss", False, "bool",
          help="Auctions posted and bought between two downloads are never seen by the API."
               " The in-game scans see some of them; on = the demand is raised by that share"
               " (always shown in Database management).",
          targets=((CK, "HIDDEN_FLOW", 1),)),
    Param("hidden_sold_share", "own", "Hidden flow: share bought", 0.5, "pct", 0, 1,
          "Share of the listings seen only in game that were bought (the rest were taken"
          " back).", ((CK, "HIDDEN_SOLD_SHARE", 1),)),
    Param("expiry_clock", "own", "Use the expiry clock", True, "bool",
          help="The time left bucket of each sighting gives an earliest end; an auction that"
               " vanished before it cannot have expired and is counted as sold (unless a"
               " cancel signal says otherwise).", targets=((H, "EXPIRY_CLOCK", 1),)),
    Param("reappear_fix", "own", "Re-open auctions listed again after they ended (A2-01)",
          False, "bool",
          help="Experimental (PR 10B), off until approved. An auction missing from one"
               " download is ended and often counted as sold; when a later download lists it"
               " again, on = its first end and that sale are undone and it ends when it really"
               " disappears. Every change is recorded and can be undone (Formulas &"
               " methodology 34).", targets=((H, "REAPPEAR_FIX", 1),)),
    Param("backtest", "own", "Backtest the price settings", True, "bool",
          help="Once a day, replay past moments of the market and price them with the current"
               " settings and a few variants: results in Database management.",
          targets=((BT, "BACKTEST", 1),)),
    Param("backtest_cases", "own", "Backtest: moments replayed", 200, "int", 20, 5000,
          "Past moments (auctions posted) replayed per market.", ((BT, "BACKTEST_CASES", 1),)),
    Param("backtest_hours", "own", "Backtest: horizon (hours)", 8, "hours", 2, 24,
          "Each variant prices to sell within this many hours and is checked over them.",
          ((BT, "BACKTEST_HOURS", 1),)),
    Param("backtest_unsold_cost", "own", "Backtest: cost of an unsold stack", 0.05, "pct", 0,
          1, "Share of the stack's P50 value charged when it does not sell (deposit, time).",
          ((BT, "UNSOLD_COST", 1),)),
    Param("rec_journal", "own", "Keep a journal of the recommended prices", True, "bool",
          help="Every export to Price Broker stores the recommended price and its chance, so"
               " promises can be compared with what happened.",
          targets=((BE, "JOURNAL", 1),)),
    Param("rec_journal_days", "own", "Journal kept for (days)", 90, "days", 7, 3650,
          "Older journal rows are deleted.", ((BE, "JOURNAL_DAYS", 1),)),
    Param("kpi_snapshot", "own", "Keep a daily picture of the item statistics", True, "bool",
          help="Once a day the main figures of every traded item are kept as they were"
               " computed that day (never changed later), to replay past decisions.",
          targets=((KS, "ENABLED", 1),)),
    Param("kpi_snapshot_days", "own", "Daily pictures kept for (days)", 400, "days", 7, 3650,
          "Older days are deleted.", ((KS, "SNAPSHOT_DAYS", 1),)),
    Param("kpi_snapshot_min_demand", "own", "Daily pictures: items selling at least (units a"
          " day)", 1.0, "float", 0, 1000, "Items whose usual sales in 24 h are below this are"
          " left out, unless you posted, bought, hold or listed them.",
          ((KS, "SNAPSHOT_MIN_DEMAND", 1),)),

    # -- flipping ----------------------------------------------------------------------
    Param("flip_z", "flip", "Cheaper than fair value by (z)", 3.0, "float", 0.5, 6,
          "A buy is a deal when its price is this many standard deviations below the fair"
          " value (z <= -this).", ((F, "Z_MIN", 1),)),
    Param("flip_min_roi", "flip", "Minimum return", 0.10, "pct", 0, 5,
          "Expected net profit / money spent needed.", ((F, "MIN_ROI", 1),)),
    Param("flip_min_profit", "flip", "Minimum profit", 10000, "money", 0, 1e10,
          "Expected net profit a flip must make.",
          ((F, "MIN_PROFIT", 1),)),
    Param("flip_max_half_life", "flip", "Price must come back within", 48.0, "hours", 1, 720,
          "Half-life of a price gap (how fast prices return to fair value) allowed.",
          ((F, "MAX_HALF_LIFE_H", 1),)),
    Param("flip_horizon", "flip", "Sell again within", 24, "hours", 2, 48,
          "Listing time used to post the bought units again (2, 8 or 24 h).",
          ((F, "HORIZON", 1),)),
    Param("flip_demand_share", "flip", "Buy at most (share of a day)", 0.30, "pct", 0.01, 3,
          "Never buy more than this share of the units sold in a usual day (P50 of 24 h"
          " demand): more would sink your own price.", ((F, "DEMAND_SHARE", 1),)),
    Param("flip_capital", "flip", "Capital for flipping", 0, "money", 0, 1e12,
          "Gold you are ready to keep in flips (0 = no limit).",
          ((F, "CAPITAL", 1),)),
    Param("flip_kelly", "flip", "Kelly fraction", 0.25, "pct", 0.05, 1,
          "Share of the Kelly size to use (0.25 = a quarter): bets a share of the capital"
          " that grows with the edge and shrinks with the risk.", ((F, "KELLY_FRACTION", 1),)),
    Param("flip_item_share", "flip", "At most per item (share of capital)", 0.25, "pct", 0.01,
          1, "Never put more than this share of the capital in one item.",
          ((F, "MAX_ITEM_SHARE", 1),)),
    Param("flip_cvar_q", "flip", "Bad case = worst", 0.10, "pct", 0.01, 0.5,
          "The risk column is the average result of this share of the worst cases.",
          ((F, "CVAR_Q", 1),)),
    Param("flip_concentration", "flip", "Wall: one seller owns more than", 0.50, "pct", 0.1, 1,
          "Penalise items where one seller holds more of the units listed: they reset"
          " the price.", ((F, "CONCENTRATION", 1),)),
    Param("flip_fair_days", "flip", "Fair value history", 30, "days", 7, 90,
          "Days of prices the fair value (Kalman filter) is computed from.",
          ((F, "FAIR_DAYS", 1),)),
    Param("flip_unsold_value", "flip", "Unsold units are worth", 0.85, "pct", 0.1, 1.0,
          "In a bad case the units left are valued at this share of their liquidation"
          " value (24 h price for a few days of sales, then the floor; after the cut).", ((F, "UNSOLD_VALUE", 1),)),
    Param("flip_auto_buy_list", "flip", "Send clear flips to the Buy tab by themselves", False,
          "bool",
          help="LOCKED for now (report 45, product owner decision): no automatic flip is"
               " sent, whatever this says, until the phase 2 protections are accepted and the"
               " lock is lifted; the value is kept. What follows applies after that."
               " Off by default since PR B1, also if it was on before (a one-time"
               " notice said so). Your own buy list entries, the flips you add from Buy,"
               " Flips and the crafting reagents are always sent. On: a flip the app finds"
               " also goes to the Buy tab of Price Broker Forever by itself, but only when it"
               " passes every guarantee at once: your own auction house, confidence A, recent"
               " support of the resale price confirmed (the setting below must be on), market"
               " data no older than \"Automatic flips: market data at most\", a known number"
               " of units, within \"Automatic flips: budget\" (0 = none is sent), no entry of"
               " yours for the same item (an automatic flip never widens a limit you set) and"
               " not removed by you (until you add it again). Buy, Buy list, Prepared for"
               " addon shows what goes and what is held back, with the reason. After a"
               " change click Send to addon and type /reload in the game.",
          targets=((F, "AUTO_BUY_LIST", 1),)),
    Param("flip_auto_budget", "flip", "Automatic flips: budget", 0, "money", 0, 1e12,
          "Most gold the automatic flips on the buy list at one time may cost together (most"
          " to pay x units): it caps what is on the list at once, it is not a daily limit."
          " The flips with the highest expected profit go first. 0 = no automatic flip is"
          " sent.",
          ((BL, "AUTO_BUDGET", 1),)),
    Param("flip_auto_spend_cap", "flip", "Automatic flips: spending limit", 0, "money", 0,
          1e12,
          "Most gold automatic flips may spend in the window below, on this account and"
          " region together: every character, auction house, session, installation and"
          " export counts, and no reset starts it again (not at midnight, at /reload or"
          " when you change a setting). Purchases still waiting for the game's answer and"
          " gold that left a character without a record count too. 0 (the default) = no"
          " automatic purchase. Your own entries and crafting reagents never use it. Price"
          " Broker checks it at Ask price and again at Confirm; automatic purchases are"
          " made only on the installation chosen in Buy, Buy list, Prepared for addon (a"
          " WTF folder copied to another computer keeps the same installation id: the"
          " limit holds only if one of them buys automatically). Not guaranteed: a game"
          " closed without saving after an automatic purchase (with gold also coming in that"
          " session), a SavedVariables file restored before the app imported, two computers"
          " with two apps, or a clock moved forward can let it be exceeded by up to one"
          " limit per event. A higher limit asks for a confirmation."
          " Every change is written to the audit log.",
          ((AS, "CAP", 1),)),
    Param("flip_auto_spend_window", "flip", "Automatic flips: spending window", 1, "days", 1,
          7,
          "1 = the last 24 hours (rolling, the default), 7 = the last 7 days (rolling); other"
          " values count as the nearer of the two. A shorter window set here frees nothing"
          " at once: the app sends the longer one until it has passed since the change.",
          ((AS, "WINDOW_DAYS", 1),)),
    Param("flip_auto_max_age", "flip", "Automatic flips: market data at most", 6.0, "hours",
          0.5, 48, "An automatic flip goes only when the auction scan its statistics run"
          " read is at most this old (the same age Price Broker shows). Unknown age (data"
          " computed before the app recorded it): not sent. Price Broker checks this age"
          " again at Ask price and Confirm, so a flip loaded earlier is not bought once its"
          " data are older.",
          ((BL, "AUTO_MAX_AGE_H", 1),)),
    Param("flip_exclude_days", "flip", "Removed from the buy list: keep its flip away for",
          0, "days", 0, 365,
          "Removing an entry of the buy list means you no longer want that trade: the"
          " automatic flip of the same auction house + item + suffix is not sent again"
          " until you add the item again yourself (0, the default), or for at most this"
          " many days. A new statistics run does not end it. Crafting reagents are not"
          " affected.",
          ((BL, "EXCLUDE_DAYS", 1),)),
    Param("vendor_min_profit", "flip", "Vendor flips: minimum profit", 100, "money", 0, 1e9,
          "Buying below what a vendor pays: profit per unit needed.",
          ((F, "VENDOR_MIN_PROFIT", 1),)),
    Param("spread_min_roi", "flip", "Between auction houses: minimum return", 0.15, "pct", 0,
          5, "Price gap between two auction houses (after the cut) needed.",
          ((F, "SPREAD_MIN_ROI", 1),)),
    Param("flip_capital_auto", "flip", "Capital 0 = my gold and holdings", True, "bool",
          help="With the capital above at 0, use your gold (Price Broker inventory) plus your"
               " holdings at their liquidation value, so the Kelly size applies.",
          targets=((F, "CAPITAL_AUTO", 1),)),
    Param("flip_fill", "flip", "Weigh flips by how often they are still there", True, "bool",
          help="Broker Buy notes whether a flip was still listed at its price when you came to"
               " buy it; flips are ranked by profit x that share.", targets=((F, "FILL", 1),)),
    Param("flip_fill_prior", "flip", "Fill share: weight of the market average (tries)", 4.0,
          "float", 0, 100, "The share of each item leans on the share of the whole market"
          " as if it were this many tries.", ((F, "FILL_PRIOR", 1),)),
    Param("flip_fill_days", "flip", "Fill share: Broker Buy searches of the last (days)", 30,
          "days", 1, 365, "Days of Broker Buy searches counted.", ((F, "FILL_DAYS", 1),)),
    Param("flip_fair_robust", "flip", "Fair value ignores one-off dips", True, "bool",
          help="Before the fair value is fitted, an hourly lowest price far below its"
               " neighbours (bait that held for an hour or two) is replaced by their median"
               " (Hampel filter).", targets=((F, "FAIR_ROBUST", 1),)),
    Param("flip_hampel_window", "flip", "Dip filter: neighbours each side", 3, "int", 1, 24,
          "Hours compared on each side.", ((F, "FAIR_HAMPEL_WINDOW", 1),)),
    Param("flip_hampel_k", "flip", "Dip filter: robust deviations", 3.0, "float", 1, 10,
          "A price this many robust deviations (MAD) from its neighbours is a dip.",
          ((F, "FAIR_HAMPEL_K", 1),)),

    Param("flip_min_history", "flip", "Days of prices needed", 14, "days", 0, 90,
          "Quant review 3: an item with a shorter price history is never a flip.",
          ((F, "MIN_HISTORY_DAYS", 1),)),
    Param("flip_kelly_cap", "flip", "Kelly: at most (share of capital)", 1.0, "pct", 0.01, 1,
          "The Kelly size never goes beyond this share of the capital.", ((F, "KELLY_CAP", 1),)),
    Param("flip_kelly_z", "flip", "Kelly: bet on the low end of the chance (z)", 1.28, "float",
          0, 4, "Quant review 8: the chance to sell used for the Kelly size is the low end of"
          " its interval (0 = the chance itself).", ((F, "KELLY_Z", 1),)),
    Param("flip_kendall", "flip", "Correct the half-life for short histories", True, "bool",
          help="The AR(1) estimate of how fast gaps close is biased low on short series"
               " (Kendall): corrected.", targets=((F, "KENDALL", 1),)),
    Param("flip_fair_source", "flip", "Fair value from", 1, "int", 0, 1,
          "0 = the lowest price per hour, 1 = the average price of the real sales per day"
          " (the price trades happen at), when there are enough days of sales.",
          ((F, "FAIR_SOURCE", 1),)),
    Param("flip_fair_sales_days", "flip", "Fair value from sales: days with sales needed", 10,
          "days", 5, 90, "Fewer: the lowest prices are used.", ((F, "FAIR_SALES_DAYS", 1),)),
    Param("flip_fdr", "flip", "False flips allowed (share)", 0.10, "pct", 0, 0.5,
          "Quant review 8: with thousands of items some look cheap by chance. Only flips that"
          " pass a Benjamini-Hochberg test at this false discovery rate stay clear (0 = off).",
          ((F, "FDR", 1),)),
    Param("flip_support", "flip", "Resale price must have sold recently", True, "bool",
          help="A flip is recommended and sent to the buy list automatically only when, in"
               " the recent window below, buyers took at least the lot's units at its resale"
               " price or above (sales inferred from the scans, never listings). Otherwise it"
               " stays in Flips (near misses) and Why not says whether there was not enough"
               " volume at the resale price, too little activity or data out of date. What"
               " you add to the buy list yourself and crafting reagents are not affected.",
          targets=((FS, "ENABLED", 1),)),
    Param("flip_support_hours", "flip", "Recent support: window", 0, "hours", 0, 168,
          "Hours of sales read (0 = the flip's own listing time, Sell again within).",
          ((FS, "HOURS", 1),)),
    Param("flip_support_share", "flip", "Recent support: units bought at the resale price", 1.0,
          "pct", 0.05, 10, "Share of the lot's units that must have sold at the resale price"
          " or above in the window (100 % = the whole lot).", ((FS, "SHARE", 1),)),
    Param("flip_support_min_sales", "flip", "Recent support: sales needed to judge", 5,
          "int", 1, 1000, "With fewer auctions with units bought in the window (or fewer"
          " units than the share above of the lot), a flip without support is 'too little"
          " recent activity' rather than 'not enough recent volume at the resale price'.",
          ((FS, "MIN_SALES", 1),)),
    Param("flip_support_coverage", "flip", "Recent support: hours scanned at least", 0.5, "pct",
          0, 1, "Share of the window's hours that must have a scan; fewer: data out of date.",
          ((FS, "MIN_COVERAGE", 1),)),
    Param("flip_support_max_age", "flip", "Recent support: data out of date after", 6.0,
          "hours", 0.5, 168, "Newest scan older than this when the statistics are computed:"
          " data out of date.", ((FS, "MAX_AGE_H", 1),)),
    Param("flip_target_max_age", "flip", "Original flip target: evidence valid for", 6.0,
          "hours", 0.5, 168, "Price Broker's Flip price mode posts at the resale price a flip"
          " was bought for (its original target) only while the recent support check above"
          " says that price still sells and its newest scan is at most this old in the game."
          " Otherwise, or with no check for the item, it suggests the current price and says"
          " why; the Flip price button still lets you choose the original target yourself.",
          ((FS, "TARGET_MAX_AGE_H", 1),)),
    Param("myflip_group_minutes", "flip", "My flips: one flip = purchases within (minutes)",
          60, "int", 0, 1440,
          "Purchases of the same item by the same character this close together are one"
          " flip (Broker Buy buys several listings in a row). 0 = every purchase is a flip.",
          ((FL, "GROUP_MINUTES", 1),)),
    Param("myflip_fail_days", "flip", "My flips: failed when unsold after", 7, "days", 1, 90,
          "A flip with units still unsold this many days after the purchase counts as"
          " failed (unsold).", ((FL, "FAIL_DAYS", 1),)),
    Param("myflip_max_expiries", "flip", "My flips: failed after expired auctions", 3, "int",
          0, 50, "A flip whose auctions came back expired this many times counts as failed"
          " even before that (0 = only the days count).", ((FL, "MAX_EXPIRIES", 1),)),
    Param("myflip_min_roi", "flip", "My flips: succeeded from a return of", 0.0, "pct", -1, 5,
          "A sold flip counts as succeeded when its result / cost is above this (0 = any"
          " profit after the cut and the lost deposits).", ((FL, "MIN_ROI", 1),)),
    Param("myflip_unsold_value", "flip", "My flips: unsold units are worth", 1.0, "pct", 0, 1,
          "The units of a failed flip still held are valued at this share of the 24 h price"
          " after the cut (0 = written off).", ((FL, "UNSOLD_VALUE", 1),)),
    Param("myflip_history_days", "flip", "My flips: show flips of the last (days)", 90,
          "days", 0, 3650, "Flips bought in this many days are listed and counted"
          " (0 = all).", ((FL, "HISTORY_DAYS", 1),)),
    Param("myflip_only_planned", "flip", "My flips: only purchases with a resale price", False,
          "bool", help="Count only purchases made with a planned resale price (Broker Buy"
                       " list, Buy, Flips); leave off to count every real purchase.",
          targets=((FL, "ONLY_PLANNED", 1),)),
    Param("budget_min_prob", "flip", "Budget picker: chance to sell at least", 0.50, "pct", 0,
          1, "The budget picker of Buy, Flips only takes flips whose chance to"
          " sell in time (Sells in time) is at least this.", ((FB, "MIN_PROB", 1),)),
    Param("budget_prob_weight", "flip", "Budget picker: weight of the chance to sell", 1.0,
          "float", 0, 5, "Flips are ranked by net profit x chance ^ this. 0 = profit only,"
          " 1 = balanced, more = safer flips first.", ((FB, "PROB_WEIGHT", 1),)),
    Param("budget_few_items", "flip", "Budget picker: fewer flips, giving up at most", 0.10,
          "pct", 0, 0.9, "Buying and posting many small flips is work. The picker takes the"
          " fewest flips that still keep the best possible total value minus at most this"
          " share: a few big flips that use the budget instead of many small ones. 0 % = off"
          " (the highest value, however many flips).", ((FB, "FEW_ITEMS_LOSS", 1),)),
    Param("budget_item_share", "flip", "Budget picker: at most per flip (share of budget)",
          1.0, "pct", 0.05, 1, "No single flip takes more than this share of the budget, to"
          " spread the risk over several items (100 % = no limit).",
          ((FB, "ITEM_SHARE", 1),)),
    Param("budget_allow_partial", "flip", "Budget picker: buy part of a flip", True, "bool",
          help="When a flip costs more than the gold available, buy only the units that fit"
               " (its profit is counted in proportion). Off = whole flips only.",
          targets=((FB, "ALLOW_PARTIAL", 1),)),
    Param("budget_only_clear", "flip", "Budget picker: only flips that pass every check",
          True, "bool", help="Off = with Show near misses ticked, the near misses can be"
                             " picked too.", targets=((FB, "ONLY_CLEAR", 1),)),
    Param("budget_risk_weight", "flip", "Budget picker: weight of the bad case", 0.5, "float",
          0, 5, "The value of a flip loses this much per gold its bad case (the average of"
          " the worst outcomes) can lose. 0 = ignore the bad case.",
          ((FB, "RISK_WEIGHT", 1),)),

    # -- my auctions and alerts ----------------------------------------------------------
    Param("cheap_factor", "advice", "Priced low below", 0.85, "pct", 0.3, 1.0,
          "An auction priced under this share of the 24 h price is flagged as too cheap.",
          ((M, "CHEAP_FACTOR", 1),)),
    Param("ending_hours", "advice", "Let it run when it ends within", 2.0, "hours", 0, 24,
          "Auctions that end this soon are not worth cancelling (the deposit is lost).",
          ((M, "ENDING_HOURS", 1),)),
    Param("stale_minutes", "advice", "Data is old after", 90, "int", 15, 1440,
          "Minutes after which the prices are shown as based on old data.",
          ((P, "STALE_MINUTES", 1),)),
    Param("notify_flips", "advice", "Notify good flips", True, "bool",
          help="A Windows notice after a download when a flip with at least the profit"
               " below appears.", targets=((P, "NOTIFY_FLIPS", 1),)),
    Param("notify_min_profit", "advice", "Notify flips from", 50000, "money", 0, 1e12,
          "Expected net profit of a flip needed for a notice.",
          ((P, "NOTIFY_MIN_PROFIT", 1),)),
    Param("sellres_days", "advice", "Selling results: posts of the last (days)", 30, "days",
          0, 3650, "My auctions > Selling results counts the posts made with Price Broker"
          " Forever in this many days (0 = all).", ((SR, "HISTORY_DAYS", 1),)),
    Param("sellres_baseline_undercut", "advice",
          "Selling results: without the app you would undercut by", 0.0, "pct", 0, 0.5,
          "The extra margin compares your price with the cheapest other auction when you"
          " posted, lowered by this share (the price you would have used without the app;"
          " 0 = matching the cheapest).", ((SR, "BASELINE_UNDERCUT", 1),)),
    Param("sellres_price_tolerance", "advice", "Selling results: a sale matches a post within",
          0.002, "pct", 0, 0.1, "A sale mail is paired with a post when their unit prices"
          " differ by at most this share (or 1 copper).", ((SR, "PRICE_TOLERANCE", 1),)),
    Param("sellres_slack_hours", "advice", "Selling results: mail can arrive after the end",
          2.0, "hours", 0, 48, "A result mail is paired with a post until its listing time"
          " plus this many hours.", ((SR, "MATCH_SLACK_H", 1),)),
    # -- patterns ---------------------------------------------------------------------
    Param("price_effect", "patterns", "Hour/weekday price effect shown from", 0.03, "pct",
          0.005, 0.5, "Smallest price effect of an hour or weekday worth showing.",
          ((S, "PRICE_EFFECT", 1),)),
    Param("demand_effect", "patterns", "Hour demand effect shown from", 0.15, "pct", 0.01, 2,
          "Smallest demand effect of an hour worth showing.", ((S, "DEMAND_EFFECT", 1),)),
    Param("min_days_hours", "patterns", "Days for hour patterns", 14, "days", 3, 90,
          "History needed before hour patterns are shown.", ((S, "MIN_DAYS_HOURS", 1),)),
    Param("min_days_weekdays", "patterns", "Days for weekday patterns", 28, "days", 7, 180,
          "History needed before weekday patterns are shown.",
          ((S, "MIN_DAYS_WEEKDAYS", 1),)),
    Param("exclude_events", "patterns", "Leave event days out of usual prices", True, "bool",
          help="Days marked as events (Maintenance > Events) and the next 2 days are left"
               " out of the usual price and the fair value.",
          targets=((F, "EXCLUDE_EVENTS", 1),)),
    # -- gold (goldledger.py) ---------------------------------------------------------
    Param("gold_days", "gold", "Gold page opens with the last (days)", 30, "days", 1, 3650,
          "The period the Gold page shows when it opens (you can change it there).",
          ((GL, "DEFAULT_DAYS", 1),)),
    Param("gold_own_transfers", "gold", "Gold moved between your characters is a transfer",
          True, "bool", help="Gold mailed or traded between two of your own characters (its"
          " sender, recipient or trade partner is one of your characters) is counted as a"
          " transfer: it changes the balances but is neither income nor expense, so the"
          " account total is not inflated.", targets=((GL, "OWN_TRANSFERS", 1),)),
    Param("gold_count_untracked", "gold", "Count untracked gold as income / expense", False,
          "bool", help="At login the addon compares the gold with the gold at the last"
          " logout; a difference (gold changed while the addon was off) is a row 'Untracked'."
          " Off: it changes the balance only.", targets=((GL, "COUNT_UNTRACKED", 1),)),
    Param("gold_session_idle", "gold", "A session without logout ends after (minutes)", 30.0,
          "float", 1, 600, "Play time comes from the login and logout rows. When the game"
          " closed without a logout row (a crash), the session ends this long after its last"
          " gold change.", ((GL, "SESSION_IDLE_MIN", 1),)),
    Param("gold_min_play_hours", "gold", "Gold per hour shown from (hours played)", 0.5,
          "hours", 0, 100, "Gold per hour played (net gold / hours played) is shown only"
          " with at least this much play time in the period.", ((GL, "MIN_PLAY_HOURS", 1),)),
    Param("gold_hourly_days", "gold", "Bars per hour for periods up to (days)", 3, "days", 1,
          30, "The income / expense chart uses one bar per hour for periods up to this"
          " long.", ((GL, "HOURLY_UP_TO_DAYS", 1),)),
    Param("gold_weekly_days", "gold", "Bars per week for periods from (days)", 120, "days", 14,
          3650, "From this long, one bar per week; between both limits one bar per day.",
          ((GL, "WEEKLY_FROM_DAYS", 1),)),
    Param("gold_max_bars", "gold", "Most bars in a chart", 2000, "int", 100, 20000,
          "When the bar size chosen on the Gold page (per hour, per day) would give more bars"
          " than this, the next larger size is used.", ((GL, "MAX_BARS", 1),)),
    Param("gold_top_items", "gold", "Top items listed", 25, "int", 5, 500,
          "How many items the Top items sold / bought tables list.", ((GL, "TOP_ITEMS", 1),)),
    Param("gold_max_lines", "gold", "Characters drawn as lines of their own", 8, "int", 1, 8,
          "The balance chart draws the Total and up to this many characters (the richest);"
          " the others are only in the Total.", ((GL, "MAX_LINES", 1),)),
    Param("gold_match_seconds", "gold", "In game: an action explains a change of gold for"
          " (seconds)", 10, "int", 1, 120, "Price Broker Forever links a change of gold to"
          " the action just done (selling to a vendor, taking a mail...) or the window just"
          " closed (loot, merchant...) within this many seconds. Sent to the addon with the"
          " prices (used after /reload).", ((GL, "ADDON_MATCH_SECONDS", 1),)),
    Param("gold_keep_days", "gold", "In game: keep gold changes for (days)", 400, "days", 7,
          3650, "Older rows are dropped from the game's file (the app keeps its own copy of"
          " every row it read). Sent to the addon with the prices.",
          ((GL, "ADDON_KEEP_DAYS", 1),)),
    Param("gold_max_rows", "gold", "In game: at most rows per character", 60000, "int", 1000,
          500000, "The oldest rows are dropped beyond this many per character, so the game's"
          " file stays small. Sent to the addon with the prices.",
          ((GL, "ADDON_MAX_ROWS", 1),)),
    # -- background work (background.py) ----------------------------------------------
    Param("addon_check_minutes", "work", "Check the addon files every (minutes)", 5, "int",
          1, 120, "How often the in-game scanner and Price Broker files are read. They are"
          " also read after every saved download.", ((W, "ADDON_CHECK_MINUTES", 1),)),
    Param("sync_api_late_intervals", "work", "Download button orange after (intervals)", 2.0,
          "float", 1, 20, "The Download API button at the bottom of the sidebar turns orange"
          " when the last download is older than this many download intervals (it turns red"
          " after \"Data is old after\", Advice).", ((SY, "API_LATE_INTERVALS", 1),)),
    Param("sync_ingame_fresh_hours", "work", "Import in-game button green for", 2.0, "hours",
          0.1, 168, "The Import in-game button at the bottom of the sidebar stays green while"
          " the last addon file imported is newer than this.",
          ((SY, "INGAME_FRESH_HOURS", 1),)),
    Param("sync_ingame_old_hours", "work", "Import in-game button red after", 24.0, "hours",
          0.5, 720, "The Import in-game button turns red when the last addon file imported is"
          " older than this (orange in between).", ((SY, "INGAME_OLD_HOURS", 1),)),
    Param("addon_update_check_hours", "work", "Check GitHub for new addon versions every",
          1.0, "hours", 0.25, 168, "The two addon buttons at the bottom of the sidebar"
          " (Scanner, Price Broker) show the installed version and ask GitHub for"
          " a newer one when the app starts and this often. A button can be clicked only when"
          " an update is waiting: the click installs it into the AddOns folder.",
          ((AU, "CHECK_HOURS", 1),)),
    Param("sync_import_wait_minutes", "work", "Sync & health: saved file waiting for import",
          15.0, "float", 1, 1440, "Data & health > Sync & health warns when the Price Broker"
          " saved file changed this many minutes ago and the app has not imported it yet.",
          ((SH2, "IMPORT_WAIT_MINUTES", 1),)),
    Param("sync_receipt_wait_hours", "work", "Sync & health: receipt not published after", 3.0,
          "hours", 0.25, 168, "Imported test evidence reaches the game in the receipt of the"
          " next price file (Data.lua). Sync & health warns when none was written this long"
          " after an import (before that it only informs).",
          ((SH2, "RECEIPT_WAIT_HOURS", 1),)),
    Param("sync_data_old_hours", "work", "Sync & health in the game: app data old after", 24.0,
          "hours", 1, 720, "Price Broker's Sync & health section (in the game) warns when the"
          " app data it loaded is older than this. Sent to the game in Data.lua.",
          ((SH2, "DATA_OLD_HOURS", 1),)),
    Param("won_mail_window_hours", "work", "Won mails: purchase within (hours)", 3.0, "hours",
          0.25, 48, "A won auction mail is linked to a purchase of the Buy tab only when the"
          " purchase was this close to the mail's time and exactly one purchase fits. The mail"
          " time is estimated by the game from the days left.",
          ((WM, "MATCH_WINDOW", 3600),)),
    Param("won_mail_price_tolerance", "work", "Won mails: unit price tolerance (copper)", 1,
          "int", 0, 100, "A purchase fits a won mail when its unit price differs from the"
          " mail's paid price / quantity by at most this (rounding).",
          ((WM, "PRICE_TOLERANCE", 1),)),
    Param("sync_buffer_warn_share", "work", "Sync & health: evidence buffer warning at", 0.75,
          "pct", 0.1, 1.0, "Warn when the game's test evidence buffer (2,000 records) is this"
          " full at a load: when it is full, detail capture stops until the app acknowledges.",
          ((SH2, "BUFFER_WARN_SHARE", 1),)),
    Param("stats_min_gap_minutes", "work", "Pause between two statistics runs (minutes)", 0,
          "int", 0, 240, "The statistics start as soon as a download is saved. A pause"
          " saves computer time when downloads come often; downloads saved meanwhile are"
          " computed together in the next run.", ((W, "STATS_MIN_GAP_MINUTES", 1),)),
    Param("busy_seconds", "work", "A write waits for another one up to (seconds)", 600,
          "int", 10, 3600, "The download, the statistics and the addon import write to the"
          " same database, one at a time. A write waits this long for the one going on;"
          " after that it fails and is tried again at the next run. Used by new"
          " connections (restart to apply everywhere).", ((W, "BUSY_SECONDS", 1),)),
    Param("list_sync_delay_seconds", "work", "Send a changed list to the addon after"
          " (seconds)", 2.0, "float", 0, 60, "After you change the sell queue, the buy list,"
          " the craft list or a setting the addon gets (budget, your auction house, Settings),"
          " the app waits this long, then writes Price Broker Forever's Data.lua once for all"
          " the changes made meanwhile (a change still being saved is waited for). Type"
          " /reload in the game to load it.", ((LS, "DELAY_SECONDS", 1),)),
    Param("list_sync_retry_seconds", "work", "Try a failed send to the addon again after"
          " (seconds)", 30.0, "float", 5, 3600, "When Data.lua could not be written (the"
          " game holds the file, the database is busy, the statistics are being prepared),"
          " the status bar says so and the app tries again this often until it is written.",
          ((LS, "RETRY_SECONDS", 1),)),
    Param("list_sync_stale_warn_after", "work", "Say a send to the addon was left out after"
          " (times in a row)", 3, "int", 1, 100, "An export is left out when another one made"
          " from newer data (the statistics, another copy of the app) was written meanwhile;"
          " the app then checks whether your changes are in that file and sends them again if"
          " not. Left out this many times in a row with your changes still missing, the status"
          " bar says so and the app tries again only every \"Try a failed send to the addon"
          " again after\" seconds.", ((LS, "STALE_WARN_AFTER", 1),)),
    Param("list_sync_quit_wait_seconds", "work", "On Quit, wait for changes being saved up to"
          " (seconds)", 10.0, "float", 0, 120, "Quitting while a change of yours waits for the"
          " database (another task is writing) waits this long for it, then writes Data.lua"
          " once more; what is still not saved or not sent is named and you choose whether to"
          " quit.", ((LS, "QUIT_WAIT_SECONDS", 1),)),
    Param("log_seconds", "work", "Log line of a running task every (seconds)", 5, "int", 1,
          120, "While a long task runs, the Log page gets a line this often with what it is"
          " doing and for how long.", ((W, "LOG_SECONDS", 1),)),
    Param("profile_sample_seconds", "work", "Profiling: look at a task every (seconds)", 0.5,
          "float", 0.05, 10, "While profiling is on (Log page), how often the app notes what"
          " each task is doing. Shorter: more detail, a little more work.",
          ((PR, "SAMPLE_SECONDS", 1),)),
    Param("profile_flush_seconds", "work", "Profiling: rewrite a running report every"
          " (seconds)", 30, "int", 5, 600, "The report of a task still running is written this"
          " often, so a task that is stopped or never ends leaves one too.",
          ((PR, "FLUSH_SECONDS", 1),)),
    Param("profile_min_seconds", "work", "Profiling: keep reports of runs from (seconds)", 2.0,
          "float", 0, 600, "Shorter task runs leave no report.", ((PR, "MIN_SECONDS", 1),)),
    Param("profile_keep", "work", "Profiling: reports kept", 200, "int", 10, 5000,
          "The oldest reports beyond this number are deleted.", ((PR, "KEEP_REPORTS", 1),)),
    Param("profile_cprofile", "work", "Profiling: count every function call (cProfile)", True,
          "bool", help="Adds Python's profiler (calls and time per function) to the reports"
          " of tasks started while profiling is on. Makes them a little slower.",
          targets=((PR, "USE_CPROFILE", 1),)),
    Param("backup_every_hours", "work", "Back up the database every (hours)", 24, "int", 0,
          720, "A compact, checked copy of the database is made this often (in the"
          " background, while everything else goes on). 0 = no automatic backups.",
          ((B, "BACKUP_EVERY_HOURS", 1),)),
    Param("backup_keep", "work", "Backups kept", 3, "int", 1, 30,
          "The oldest verified backups beyond this number are deleted (a backup whose check"
          " found a problem, or was not checked, never counts; this many unchecked ones are"
          " kept too). Each one is about as big as the database.", ((B, "BACKUP_KEEP", 1),)),
    Param("backup_check", "work", "Check every backup", True, "bool",
          help="Each new backup is checked for damage (SQLite integrity_check). A problem found"
               " is shown in the Log and in Settings > Files, and a damaged or unchecked backup"
               " never replaces a verified one.",
          targets=((B, "BACKUP_CHECK", 1),)),
    Param("window_write_seconds", "work", "Window writes wait at most (seconds)", 0.5,
          "float", 0.1, 10, "When you add to the watchlist, the buy list or an event while a"
          " job is writing, the window waits this long; after that the change is saved in"
          " the background as soon as the database is free, so the window never freezes.",
          ((W, "WINDOW_WRITE_SECONDS", 1),)),
    Param("light_refresh_seconds", "work", "Data status light: check every (seconds)", 1.0,
          "float", 0.25, 30, "The coloured dot next to the title of every screen (red: its"
          " data is being recalculated now; orange: newer data is waiting to be processed;"
          " green: the latest data) is checked this often.",
          ((FR, "LIGHT_REFRESH_SECONDS", 1),)),
    Param("light_delay_seconds", "work", "Data status light: ignore work shorter than"
          " (seconds)", 0.7, "float", 0, 30, "A job or a screen reading its data counts for the"
          " light only after running this long, so quick checks (most addon checks find"
          " nothing new) do not make it flicker.", ((FR, "LIGHT_DELAY_SECONDS", 1),)),
    Param("recalibrate_on_own_results", "work", "Recalibrate after new sales of yours", True,
          "bool", help="When the addon import finds new results of your own auctions (Price"
          " Broker posts, mailbox sales and expiries), the statistics run again at once, so"
          " the calibration (section 10) learns from them without waiting for the next"
          " download.", targets=((SJ, "RECALIBRATE_ON_OWN_RESULTS", 1),)),
    Param("house_cache", "work", "Keep unchanged realm houses between statistics runs", True,
          "bool", help="The statistics read each realm house's daily sums and order book."
          " A house without a new scan since the last run is taken from a cache"
          " (data/work/house-cache) instead of being read again: the same numbers, sooner.",
          targets=((K, "HOUSE_CACHE", 1),)),
    # -- crafting (crafting.py) -------------------------------------------------------
    Param("craft_sell_hours", "craft", "Value crafted items at the price that sells within",
          8, "hours", 2, 24,
          "Which of the app's prices values what you craft: 2, 8 or 24 hours (other values"
          " use the nearest one). Without it the usual sale price (P50), then the lowest"
          " price listed now.", ((CR, "SELL_HOURS", 1),)),
    Param("craft_buy_slack", "craft", "Buy list: pay up to the book price plus", 0.05, "pct",
          0, 1, "The Broker Buy limit of a reagent is the price of the last unit you need in"
          " the order book plus this share, so a small new listing does not block you.",
          ((CR, "BUY_SLACK", 1),)),
    Param("craft_use_vendor", "craft", "Buy reagents from vendors when cheaper", True, "bool",
          help="Use the vendor price of a reagent a vendor sells (seen in the game, else"
               " TradeSkillMaster's list) when it is cheaper than the auction house.",
          targets=((CR, "USE_VENDOR", 1),)),
    Param("craft_subtract_held", "craft", "Craft list: buy only what I do not hold", True,
          "bool", help="Subtract what your characters hold in bags, bank and mail (Price"
                       " Broker Forever's inventory) from the reagents to buy.",
          targets=((CR, "SUBTRACT_HELD", 1),)),
    Param("craft_count_disenchant", "craft", "Count disenchanting as a use", True, "bool",
          help="Best use can be disenchanting: the materials an item gives on average"
               " (TradeSkillMaster's table) valued at their auction house price after the"
               " cut.", targets=((CR, "COUNT_DISENCHANT", 1),)),
    Param("craft_min_profit", "craft", "Profit filter in gold: at least", 0, "money", 0, 1e10,
          "With the Crafting page's profit filter on \"Profit in gold\": profit per craft"
          " needed (after the cut and the deposit; always more than 0).",
          ((CR, "MIN_PROFIT", 1),)),
    Param("craft_min_margin", "craft", "Profit filter in %: at least", 0.10, "pct", 0, 10,
          "With the profit filter on \"Margin %\": profit / material cost needed (after the"
          " cut and the deposit).", ((CR, "MIN_MARGIN", 1),)),
    Param("craft_deposit_rate", "craft", "Deposit when unknown (of the vendor price / 12 h)",
          0.15, "pct", 0, 5,
          "The deposit of an item you never posted: this share of its vendor sell price per"
          " unit and 12 hours of listing. Items you posted with Price Broker Forever use the"
          " deposit you really paid.", ((CR, "DEPOSIT_RATE", 1),)),
    Param("craft_held_value", "craft", "Reagents I hold cost what they would sell for", True,
          "bool", help="Quant review 10: a reagent you hold is not free: it could be sold."
                       " It counts at its sell price after the cut.",
          targets=((CR, "HELD_AT_SELL_VALUE", 1),)),
    Param("craft_batch", "craft", "Find the best number of crafts", True, "bool",
          help="Each extra craft is valued at what the extra units add (more than the market"
               " takes in a few days sells for less) against the extra reagents.",
          targets=((CR, "BATCH", 1),)),
    Param("craft_batch_max", "craft", "Best batch: most crafts tried", 20, "int", 1, 500,
          "Upper limit of the batch search.", ((CR, "BATCH_MAX", 1),)),
    Param("craft_output_book", "craft", "Crafted items sell after the listings at or below"
          " their price", True, "bool",
          help="The units of the crafted item listed now (order book) at or below its price"
               " sell first: Best batch values your units with the sales left after them.",
          targets=((CR, "OUTPUT_BOOK", 1),)),
    Param("craft_trainer_if_no_item", "craft", "Unknown recipes with no recipe item count as"
          " trainer recipes", True, "bool",
          help="A recipe Price Broker Forever has not seen at a trainer yet counts as taught"
               " by trainers when no item the app knows teaches it (\"Pattern: ...\","
               " \"Recipe: ...\"...). Visit the trainers with the addon to record theirs.",
          targets=((CR, "TRAINER_IF_NO_ITEM", 1),)),
    # -- Crafting Shuffle (shuffle.py) ---------------------------------------------
    Param("shuffle_after_cut", "craft", "Crafting Shuffle: value disenchanting materials after"
          " the AH cut", True, "bool",
          help="On: the materials are worth what selling them gives (price x (1 - cut)). Off:"
               " their full price, when you use them yourself (enchanting).",
          targets=((SH, "AFTER_CUT", 1),)),
    Param("shuffle_min_profit", "craft", "Crafting Shuffle: \"Only profitable\" margin per craft"
          " at least", 0, "money", 0, 1e10,
          "With \"Only profitable\" ticked on the Crafting Shuffle page: disenchant value minus"
          " craft cost per craft needed (always more than 0).", ((SH, "MIN_PROFIT", 1),)),
    Param("shuffle_min_margin", "craft", "Crafting Shuffle: \"Only profitable\" margin % at"
          " least", 0.0, "pct", 0, 10,
          "With \"Only profitable\" ticked: shuffle margin / craft cost needed.",
          ((SH, "MIN_MARGIN", 1),)),
    Param("shuffle_slow_days", "craft", "Crafting Shuffle: materials are slow to sell after"
          " (days)", 3.0, "days", 0.1, 60,
          "A row is marked slow when the disenchanting materials of the crafts shown need more"
          " than this many days of the material's usual sales to sell.",
          ((SH, "SLOW_DAYS", 1),)),
    # -- A/B test of the new rules (rulesab.py, section 24) ----------------------------
    Param("rules_ab", "sell", "A/B test: new sell rules against the old one", True, "bool",
          help="For the days below a random share of the items is priced the old way (just"
               " under the cheapest auction, no gear plan, no wall) and the rest with the new"
               " rules; Checks of the method compares the net gold per post (section 24).",
          targets=((RA, "ENABLED", 1),), section=SEC_LEARN),
    Param("rules_ab_share", "sell", "A/B test: share of the items priced the old way", 0.50,
          "pct", 0, 1, "Half and half gives the fastest answer.", ((RA, "SHARE", 1),),
          section=SEC_LEARN),
    Param("rules_ab_days", "sell", "A/B test: length", 14, "days", 1, 90,
          "From the first statistics run with the test on; afterwards every item uses the new"
          " rules and the result stays on the Checks page.", ((RA, "DAYS", 1),),
          section=SEC_LEARN),
    # -- measured chances (filltable.py, section 23) ---------------------------------
    Param("fill_measured", "sell", "Measured chances to sell (materials)", True, "bool",
          help="Measure how often a unit posted with x days of sales ahead of it sold within"
               " 2 / 8 / 24 h on your house (the fill table), corrected by your own posts"
               " (section 23).", targets=((FT, "ENABLED", 1),), section=SEC_LEARN),
    Param("fill_replace", "sell", "Show the measured chances instead of the model's", True,
          "bool", help="The chances of the recommended price (item page, lists, Price Broker)"
          " are the measured ones; gear shows the chances of section 21 at its gear price."
          " Off: the queue model's chances, as before.", targets=((FT, "REPLACE", 1),),
          section=SEC_LEARN),
    Param("fill_days", "sell", "Measured chances: days of history", 14, "days", 3, 60,
          "The fill table is built from this many days of auctions.", ((FT, "DAYS", 1),),
          section=SEC_LEARN),
    Param("fill_sample_h", "sell", "Measured chances: one test every (hours)", 6, "hours", 1,
          48, "Hours of the history tried (more often = slower, finer).",
          ((FT, "SAMPLE_H", 1),), section=SEC_LEARN),
    Param("fill_levels", "sell", "Measured chances: price levels tried", 5, "int", 1, 20,
          "At each hour tried, a unit just under each of this many cheapest levels.",
          ((FT, "LEVELS", 1),), section=SEC_LEARN),
    Param("fill_items", "sell", "Measured chances: materials read", 300, "int", 20, 5000,
          "The materials with the most sales read to build the table (time: about 0.25 s"
          " each).", ((FT, "MAX_ITEMS", 1),), section=SEC_LEARN),
    Param("fill_min_sales", "sell", "Measured chances: sales a material needs", 50, "int", 5,
          5000, "Only materials with this many sales in the days above build the table.",
          ((FT, "MIN_SALES", 1),), section=SEC_LEARN),
    Param("fill_refresh_h", "sell", "Measured chances: rebuild the table every", 24, "hours",
          1, 720, "The table is kept between statistics runs and rebuilt after this long.",
          ((FT, "REFRESH_H", 1),), section=SEC_LEARN),
    Param("fill_prior", "sell", "Measured chances: tries before a bucket counts fully", 20.0,
          "float", 0, 1000, "A bucket of the table with few tries is pulled toward the share"
          " of all the tries.", ((FT, "PRIOR", 1),), section=SEC_LEARN),
    Param("fill_own_sigma", "sell", "Measured chances: how far my posts may move them", 0.7,
          "float", 0.05, 5, "Prior sd (log-odds) of the offset fitted on your own posts.",
          ((FT, "OWN_SIGMA", 1),), section=SEC_LEARN),
    # -- the wall rule for materials (wallrule.py, section 22) -------------------------
    Param("wall_rule", "sell", "Materials: post under the wall, not the cheapest", True,
          "bool", help="Price Broker Forever looks at the first price levels of the other"
          " sellers; when the cheap units before the biggest level (the wall) are few"
          " (bought soon), it posts just under the wall instead of just under the cheapest"
          " auction. Back-test on your house: +3.5 % gold per unit, sold within 8 h 97 % vs"
          " 99 % of the time (section 22).", targets=((WR, "ENABLED", 1),),
          section=SEC_LIVE),
    Param("wall_levels", "sell", "Wall rule: price levels looked at", 10, "int", 2, 50,
          "The wall is the level with the most units among this many cheapest levels.",
          ((WR, "LEVELS", 1),), section=SEC_LIVE),
    Param("wall_guard", "sell", "Wall rule: units before the wall at most", 0.25, "pct", 0,
          2, "Share of a usual day of sales. More cheap units than this before the wall:"
          " just under the cheapest auction instead.", ((WR, "GUARD", 1),),
          section=SEC_LIVE),
    Param("wall_cap", "sell", "Wall rule: never above the P75 of sales", True, "bool",
          help="The wall price is at most the P75 of the item's sales (or the cheapest"
               " auction, when that is dearer).", targets=((WR, "CAP_P75", 1),),
          section=SEC_LIVE),
    Param("wall_batch", "sell", "Wall rule: warn when posting more than sells in time", True,
          "bool", help="The reason line says how many units the market buys in the listing"
          " time when your quantity is more.", targets=((WR, "BATCH", 1),),
          section=SEC_LIVE),
    Param("wall_duration", "sell", "Wall rule: Duration Auto covers the expected wait", True,
          "bool", help="Duration Auto takes the shortest listing time (2, 8, 24 h) that covers"
          " the expected time to sell (units ahead of you and yours / units bought an hour) x"
          " the factor below.", targets=((WR, "DURATION", 1),), section=SEC_LIVE),
    Param("wall_cover", "sell", "Wall rule: listing time covers the expected wait x", 1.5,
          "float", 1, 5, "See the setting above.", ((WR, "COVER", 1),), section=SEC_LIVE),
    # -- gear by item + suffix (gearprice.py, section 21) -----------------------------
    Param("gear_prices", "sell", "Gear: prices and chances by item and suffix", True, "bool",
          help="Weapons, armour and items with a random suffix get their own chance to sell"
               " and price per item + suffix (\"of the Gorilla\" and \"of Fire Protection\""
               " of the same item sell differently), and Price Broker posts them only when the"
               " expected gold beats the vendor or disenchanting value (section 21).",
          targets=((GP, "ENABLED", 1),), section=SEC_GEAR),
    Param("gear_variant_weight", "sell", "Gear: auctions of the item + suffix worth its"
          " estimate", 5.0, "float", 0, 200,
          "The chance of an item + suffix = (its sold + this x estimate) / (its auctions +"
          " this); the estimate is the item's chance plus the suffix effect. Higher = trust"
          " the few auctions of one suffix less.", ((GP, "VARIANT_WEIGHT", 1),),
          section=SEC_GEAR),
    Param("gear_item_weight", "sell", "Gear: auctions of the item worth its class", 10.0,
          "float", 0, 500, "The item's chance is pulled toward that of its class (weapons /"
          " armour) by this many auctions.", ((GP, "ITEM_WEIGHT", 1),), section=SEC_GEAR),
    Param("gear_suffix_strength", "sell", "Gear: auctions before a suffix effect counts"
          " fully", 50.0, "float", 0, 5000,
          "A suffix effect (its sell rate and price compared with the same items with other"
          " suffixes) = sum / (auctions + this): few auctions give a small effect.",
          ((GP, "SUFFIX_STRENGTH", 1),), section=SEC_GEAR),
    Param("gear_price_weight", "sell", "Gear: sales of the item + suffix worth its price"
          " estimate", 5.0, "float", 0, 200,
          "Usual price = geometric mix of the item + suffix's median sale and the item's median"
          " x the suffix price factor, with this weight on the second.",
          ((GP, "PRICE_WEIGHT", 1),), section=SEC_GEAR),
    Param("gear_own_weight", "sell", "Gear: weight of the estimate against my results", 10.0,
          "float", 0, 500, "Your own mailbox results of an item + suffix move its chance:"
          " (this x chance + your sold) / (this + your auctions).",
          ((GP, "OWN_WEIGHT", 1),), section=SEC_GEAR),
    Param("gear_own_market_weight", "sell", "Gear: my auctions before my offset counts fully",
          20.0, "float", 0, 1000, "All your gear results together shift every gear chance"
          " (log-odds), pulled toward 0 by this many auctions.",
          ((GP, "OWN_MARKET_WEIGHT", 1),), section=SEC_GEAR),
    Param("gear_own_days", "sell", "Gear: days of my results read", 60, "days", 7, 365,
          "Mailbox results (sold / expired / cancelled) of this many days.",
          ((GP, "OWN_DAYS", 1),), section=SEC_GEAR),
    Param("gear_dump", "sell", "Gear: do not follow a cheapest auction below the usual price"
          " x", 0.80, "pct", 0, 1,
          "A cheapest auction of the same suffix below this share of the usual price is a dump:"
          " the price stays at the usual price instead.", ((GP, "DUMP", 1),),
          section=SEC_GEAR),
    Param("gear_cap_ratio", "sell", "Gear: cap without a P75 = usual price x", 1.25, "float",
          1, 5, "The price is never above the P75 of the item + suffix's sales; with fewer than"
          " 3 sales, the usual price x this (or the item's P75 / P50).",
          ((GP, "CAP_RATIO", 1),), section=SEC_GEAR),
    Param("gear_step_after", "sell", "Gear: unsold in a row before the price steps down", 2,
          "int", 1, 20, "After this many of your auctions of the item + suffix came back"
          " unsold in a row, the price goes down one step (and one more for each more).",
          ((GP, "STEP_AFTER", 1),), section=SEC_GEAR),
    Param("gear_step", "sell", "Gear: each step down", 0.10, "pct", 0, 0.5,
          "Never below the dump limit above.", ((GP, "STEP", 1),), section=SEC_GEAR),
    Param("gear_min_margin", "sell", "Gear: expected gold must beat vendor / disenchant by",
          0, "money", 0, 1e9, "Price Broker posts a piece only when its expected gold (chance x"
          " price after the cut - chance of no sale x deposit) is above its vendor price and"
          " disenchanting value by at least this.", ((GP, "MIN_MARGIN", 1),),
          section=SEC_GEAR),
    Param("gear_vendor_advice", "sell", "Gear: say Vendor / Disenchant when posting does not"
          " pay", True, "bool",
          help="Off: Price Broker always fills the gear price and only shows the expected"
               " gold.", targets=((GP, "VENDOR_ADVICE", 1),), section=SEC_GEAR),
    # -- material price risk (matrisk.py, section 20) -------------------------------
    Param("craft_risk", "craft", "Price risk: count how much material prices swing", True,
          "bool", help="Crafting and Crafting Shuffle show the profit reached with the chance"
          " below, the chance of any profit, the materials now vs their usual price and when"
          " to buy them, from the daily prices of your auction house (Formulas & methodology,"
          " section 20).", targets=((MR, "ENABLED", 1),)),
    Param("craft_risk_confidence", "craft", "Price risk: profit reached with this chance",
          0.80, "pct", 0.5, 0.99,
          "\"Profit at 80 %\": the profit you get at least this often when prices keep"
          " moving as they did. Higher = more careful.", ((MR, "CONFIDENCE", 1),)),
    Param("craft_risk_days", "craft", "Price risk: days of prices read", 14, "days", 3, 92,
          "The usual price (median) and the volatility of every reagent and crafted item come"
          " from its daily lowest prices of this many days.", ((MR, "DAYS", 1),)),
    Param("craft_risk_min_days", "craft", "Price risk: days needed for an item's own"
          " volatility", 5, "int", 2, 60,
          "An item with fewer days of prices uses the default volatility below.",
          ((MR, "MIN_DAYS", 1),)),
    Param("craft_risk_default_vol", "craft", "Price risk: volatility of an item with little"
          " history", 0.15, "pct", 0, 2,
          "Typical swing of the log price around the usual price (0.15 = about 15 %). Measured"
          " on your house: reagents 0.14 (median), crafted items 0.17, disenchanting"
          " materials 0.11.", ((MR, "DEFAULT_VOL", 1),)),
    Param("craft_risk_min_vol", "craft", "Price risk: lowest volatility used", 0.02, "pct", 0,
          1, "An item whose price barely moved still gets at least this swing.",
          ((MR, "MIN_VOL", 1),)),
    Param("craft_risk_reversion", "craft", "Price risk: share of a price gap left after a day",
          0.70, "pct", 0, 1,
          "Prices drift back to their usual level: a reagent 30 % above it is expected to be"
          " 30 % x this above it a day later (measured on your house: 0.71). 1 = prices never"
          " come back; 0 = back the next day.", ((MR, "REVERSION", 1),)),
    Param("craft_risk_buy_days", "craft", "Price risk: days until the reagents are bought",
          1.0, "days", 0, 14,
          "How long buying the reagents takes (Broker Buy): their price moves meanwhile. 0 ="
          " you buy them now at the order book: no risk on the cost.",
          ((MR, "BUY_DAYS", 1),)),
    Param("craft_risk_sell_days", "craft", "Price risk: days until what you make is sold",
          2.0, "days", 0, 30,
          "How long crafting and selling takes: the price of the crafted item (or of the"
          " disenchanting materials) moves meanwhile.", ((MR, "SELL_DAYS", 1),)),
    Param("craft_risk_mat_corr", "craft", "Price risk: correlation between reagents", 0.15,
          "float", -1, 1,
          "How much the prices of two reagents move together (measured on your house: 0.15)."
          " 1 = always together (more risk), 0 = independent.", ((MR, "MAT_CORR", 1),)),
    Param("craft_risk_value_corr", "craft", "Price risk: correlation of reagents and crafted"
          " item", 0.30, "float", -1, 1,
          "How much the crafted item's price follows its reagents' cost (measured: 0.32)."
          " Higher = the two hedge each other: less risk on the profit.",
          ((MR, "VALUE_CORR", 1),)),
    Param("craft_risk_shuffle_corr", "craft", "Price risk: correlation of reagents and"
          " disenchanting materials", 0.45, "float", -1, 1,
          "The same for the Crafting Shuffle (measured: 0.46).", ((MR, "SHUFFLE_CORR", 1),)),
    Param("craft_risk_band", "craft", "Price risk: cheap / expensive beyond", 0.10, "pct", 0,
          2, "A reagent more than this below its usual price is \"Cheap now: buy\"; more than"
          " this above it is \"Expensive now: wait\".", ((MR, "BAND", 1),)),
    Param("craft_risk_cap_buy", "craft", "Price risk: Broker Buy never pays far above the"
          " usual price", True, "bool",
          help="The Broker Buy limit of a craft reagent is at most its usual price plus the"
               " share below, so you buy when a spike is over instead of chasing it (items"
               " with enough days of prices only).", targets=((MR, "CAP_BUY", 1),)),
    Param("craft_risk_cap", "craft", "Price risk: Broker Buy limit at most the usual price"
          " plus", 0.15, "pct", 0, 5, "See the setting above.", ((MR, "CAP", 1),)),
    Param("shuffle_only_robust", "craft", "Crafting Shuffle: \"Only profitable\" needs the"
          " margin at the chance above", True, "bool",
          help="With \"Only profitable\" ticked, a shuffle must also pay with the chance of"
               " the price risk (its margin at 80 % above 0), not only at today's prices.",
          targets=((SH, "ONLY_ROBUST", 1),)),
    Param("craft_floor", "craft", "Price Broker: never sell what I craft below its cost",
          True, "bool",
          help="Price Broker Forever never suggests less than the crafting cost of an item you"
               " can craft plus the auction house costs: (cost x (1 + margin) + deposit) /"
               " (1 - cut). Type a price yourself to post lower anyway.",
          targets=((CF, "ENABLED", 1),)),
    Param("craft_floor_recorded", "craft", "Crafting floor: use the cost when I crafted it",
          True, "bool",
          help="Price Broker Forever records each craft with the price of its reagents at"
               " that moment (what you paid in Broker Buy, else the market price) and uses"
               " the average cost of your recent crafts of the item.",
          targets=((CF, "USE_RECORDED", 1),)),
    Param("craft_floor_current", "craft", "Crafting floor: else today's material cost",
          True, "bool",
          help="Items with no recorded craft (made before, or given to you) use what their"
               " reagents cost now, for recipes one of your characters knows.",
          targets=((CF, "USE_CURRENT", 1),)),
    Param("craft_floor_days", "craft", "Crafting floor: crafts remembered for", 30, "days", 1,
          365, "The recorded cost is the average of your crafts of the item in this many"
          " days.", ((CF, "RECORD_DAYS", 1),)),
    Param("craft_floor_buy_days", "craft", "Crafting floor: reagents bought count at the"
          " price paid for", 30, "days", 0, 365,
          "A reagent bought in the Broker Buy tab in this many days counts at the average"
          " price you paid; older ones (and farmed ones) at the market price of the moment."
          " 0 = always the market price.", ((CF, "BUY_DAYS", 1),)),
    Param("craft_floor_margin", "craft", "Crafting floor: minimum profit over the cost", 0.0,
          "pct", 0, 10, "Raise the floor by this share of the cost (0.10 = at least 10 %"
          " profit after the cut).", ((CF, "MARGIN", 1),)),
    Param("craft_floor_deposit", "craft", "Crafting floor: include the deposit", True, "bool",
          help="Add the deposit of one unit (kept by the auction house when the auction does"
               " not sell) to the floor.", targets=((CF, "INCLUDE_DEPOSIT", 1),)),
    Param("craft_floor_wait", "craft", "Crafting floor above the cheapest auction: Wait",
          True, "bool",
          help="When the floor is above the cheapest other auction, Price Broker suggests"
               " Wait (no price) instead of posting at the floor behind cheaper units.",
          targets=((CF, "WAIT_ABOVE_CHEAPEST", 1),)),
    Param("perf_keep", "work", "Job runs kept in the performance history", 2000, "int", 100,
          100000, "Download status shows how long each background job took and how long it"
          " waited for the database, from this many latest runs.", ((PL, "PERF_KEEP", 1),)),
    Param("perf_slow_wait", "work", "Database wait shown as slow (seconds)", 30, "int", 1, 3600,
          "A job that waited this long at once for another one's write is marked SLOW in"
          " Download status.", ((PL, "PERF_SLOW_WAIT", 1),)),
)
BY_KEY = {p.key: p for p in PARAMS}

_current: dict = {}


def defaults() -> dict:
    return {p.key: p.default for p in PARAMS}


def clean(values: dict | None) -> dict:
    """Every parameter with a usable value (defaults for missing ones)."""
    values = values or {}
    return {p.key: p.clean(values.get(p.key, p.default)) for p in PARAMS}


def apply(values: dict | None) -> dict:
    """Writes the values into the modules that use them. Returns them cleaned."""
    vals = clean(values)
    for p in PARAMS:
        for module, attr, factor in p.targets:
            try:
                mod = importlib.import_module(module)
            except ImportError:  # pragma: no cover - every module ships with the app
                log.warning("Setting %s: module %s missing", p.key, module)
                continue
            v = vals[p.key]
            if p.kind != "bool" and factor != 1:
                v = v * factor
            if isinstance(getattr(mod, attr, None), int) and not isinstance(v, bool):
                v = int(round(v))
            setattr(mod, attr, v)
    _current.clear()
    _current.update(vals)
    return vals


_TRIAL = threading.Lock()


@contextmanager
def trial(values: dict):
    """Computes with other values for a moment (the Settings preview), then
    puts back the values in use. Only one trial at a time."""
    with _TRIAL:
        saved = current()
        apply(values)
        try:
            yield
        finally:
            apply(saved)


def current() -> dict:
    """The values in use now (defaults until apply() runs)."""
    return dict(_current) if _current else defaults()


def value(key: str):
    return current()[key]


def show(p: Param, v) -> str:
    """A value as the Settings and Methodology pages write it."""
    if p.kind == "bool":
        return "on" if v else "off"
    if p.kind == "pct":
        return f"{v * 100:g} %"
    if p.kind == "money":
        from .fmt import format_money
        return format_money(int(v)) if v else "0 (none)"
    if p.kind == "hours":
        return f"{v:g} h"
    if p.kind == "days":
        return f"{v:g} days"
    return f"{v:g}"
