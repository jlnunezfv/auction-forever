"""Reconfigure: what to change in Settings when a check of the method is
orange (worth a look) or red (a problem).

plan(key, result) reads the same rows as checks_guide.verdicts(...) and
returns a Plan: in plain words why the check is orange or red and why that
matters, the settings changes that address it (each with the value in use,
the value proposed and what the change does), steps outside Settings, and
the settings that are already where they should be. The Checks of the method
page shows it in a window that stays open while you go to Settings
(gui/reconfigure_window.py). Formulas & methodology, section 15.

Proposals are rules of thumb, not a new computation: they change one thing
in the direction the check points, by a step small enough to judge on the
next days of results. Every proposed value is kept inside the setting's
range (tuning.Param.clean).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import checks_guide as guide
from . import fmt, tuning

# Steps of the proposals (rules of thumb, like the readings of checks_guide).
TARGET_STEP = 0.05          # sell_target up when the app promises too much
TARGET_MAX = 0.95           # ... never above this
OWN_WEIGHT_FACTOR = 2.0     # own results weigh this much more when promises fail
CASES_FACTOR = 2.0          # more replayed auctions when grades / errors need data
UNDERCUT_STEP = 0.05        # cancellation check stricter / looser by this much
LAG_SCANS_MORE = 30         # in-game scans combined when the API delay looks odd

# Backtest variants (backtest.VARIANTS) as settings changes.
VARIANT_SETTINGS = {
    "chance 70 %": {"sell_target": 0.70},
    "chance 90 %": {"sell_target": 0.90},
    "undercut 2 %": {"max_undercut": 0.02},
    "undercut 5 %": {"max_undercut": 0.05},
    "no bait skip": {"bait_skip": 0.0},
    "bait skip 25 %": {"bait_skip": 0.25},
    "no floor": {"floor_rule": False, "reserve_rule": False},
    "min price floor": {"floor_rule": True, "reserve_rule": False},
    "no market floor": {"market_floor": False},
}

# Plain-words explanation of each variant setting change (backtest proposals).
VARIANT_WHY = {
    "sell_target": "The chance to sell the app aims for when it sets the 2 / 8 / 24 h prices."
                   " Lower = dearer prices that sell less often; higher = cheaper prices that"
                   " sell more often. The backtest found that this level earned more gold.",
    "max_undercut": "How far under the cheapest competing auction your price may go. A bigger"
                    " undercut sells sooner but earns a little less on each sale. The backtest"
                    " found that this undercut earned more gold.",
    "bait_skip": "How many very cheap 'bait' units are ignored when the app looks for the"
                 " cheapest real competitor. The backtest found that this value earned more"
                 " gold.",
    "floor_rule": "Whether a price under the usual minimum sale price (P25) is replaced by"
                  " 'wait'. The backtest found that this choice earned more gold.",
    "reserve_rule": "Whether a price under the reserve price (what keeping the item a few more"
                    " days is worth) is replaced by 'wait'. The backtest found that this choice"
                    " earned more gold.",
    "market_floor": "Whether prices may go far below the cheapest auction listed now. The"
                    " backtest found that this choice earned more gold.",
}


# Names of the settings that are a choice stored as a number.
CHOICES = {
    "calib_method": ("none", "isotonic (steps)", "Platt (smooth curve)", "auto (best one)"),
    "survival_mode": ("off", "when it is better", "always"),
    "objective": ("the chance aimed at", "most gold per hour", "balanced"),
    "grade_mode": ("amount of data", "measured accuracy", "the lower of both"),
    "ab_objective_b": ("the chance aimed at", "most gold per hour", "balanced"),
    "backtest_truth": ("queue rule", "what really happened"),
}


def show(key: str, v) -> str:
    """A value as the Reconfigure window writes it."""
    names = CHOICES.get(key)
    if names is not None:
        try:
            return names[int(v)]
        except (IndexError, TypeError, ValueError):
            pass
    return tuning.show(tuning.BY_KEY[key], v)


@dataclass
class Change:
    key: str        # tuning key
    to: object      # proposed value (cleaned)
    why: str        # what the change does, in plain words

    @property
    def param(self) -> tuning.Param:
        return tuning.BY_KEY[self.key]

    @property
    def now(self):
        return tuning.value(self.key)

    def show_now(self) -> str:
        return show(self.key, self.now)

    def show_to(self) -> str:
        return show(self.key, self.to)

    def done(self, values: dict | None = None) -> bool:
        """The value in values (default: the values in use) is the proposed one."""
        v = (values or tuning.current())[self.key]
        return same(self.param, v, self.to)


@dataclass
class Plan:
    key: str                  # block key of checks_guide
    title: str                # the check's title
    tone: str | None          # orange / red (None or green: nothing to do)
    headline: str             # the tile's number
    problem: str              # why it is orange / red, in plain words
    matters: str              # why that matters for your gold
    changes: list[Change] = field(default_factory=list)
    steps: list[str] = field(default_factory=list)     # things to do outside Settings
    already: list[str] = field(default_factory=list)   # settings already right
    caution: str = ""

    @property
    def needed(self) -> bool:
        return self.tone in ("orange", "red")


def same(p: tuning.Param, a, b) -> bool:
    if p.kind == "bool":
        return bool(a) == bool(b)
    return abs(float(a) - float(b)) <= 1e-9 * max(1.0, abs(float(b)))


def _pct(v) -> str:
    return fmt.pct(v) if v is not None else "–"


class _Builder:
    """Collects changes; drops the ones already in use (noted as already right)."""

    def __init__(self, plan: Plan, values: dict):
        self.plan = plan
        self.values = values

    def change(self, key: str, to, why: str, already: str = "") -> None:
        p = tuning.BY_KEY[key]
        to = p.clean(to)
        if same(p, self.values[key], to):
            if already:
                self.plan.already.append(f"{p.label}: {show(key, to)}. {already}")
            return
        if any(c.key == key for c in self.plan.changes):
            return
        self.plan.changes.append(Change(key, to, why))

    def value(self, key: str):
        return self.values[key]


def _sale_check(b: _Builder, result: dict, v: guide.Verdict) -> None:
    from . import checks
    plan = b.plan
    rows = result.get("sale_check") or []
    total = guide._part(rows, "total") or {}
    factor = guide._f(total.get("value2")) or 1.0
    n = int(total.get("cases") or 0)
    relist = sum(int(r.get("cases") or 0) for r in rows
                 if r["part"] in ("relist -> sold", "undercut -> sold"))
    expired = sum(int(r.get("cases") or 0) for r in rows if r["part"] == "expired -> sold")
    if "sale_high" in v.rules:
        plan.problem = (
            f"The app checked {fmt.num(n)} of your own auctions against your mailbox. For"
            f" every 100 sales the app counted, there were really about {factor * 100:.0f}"
            f" (factor {factor:.2f}). So the app sees fewer sales than really happen: it"
            " thinks the market buys less than it does.")
        plan.matters = (
            "When the app underestimates the demand, it gives lower chances to sell and"
            " prices that are more careful (cheaper) than needed. You may be selling below"
            " what the market would pay.")
        b.change("sale_check_correct", True,
                 "Lets the app multiply the demand of the market by this factor, so the prices"
                 " and chances use the sales that really happen.",
                 already="The demand is already corrected by the factor: this check is mostly"
                         " for watching.")
        hidden = (result.get("hidden_flow") or [None])[0] or {}
        hf = guide._f(hidden.get("value2"))
        if hf is not None and hf >= guide.FACTOR_HIGH:
            b.change("hidden_flow", True,
                     "Adds the sales that happen between two hourly downloads (seen only by"
                     f" your in-game scans, factor {hf:.2f}). Both checks say sales are"
                     " missed, so the demand is raised by that share too.")
        if relist and n and relist >= 0.05 * n:
            b.change("undercut", round(b.value("undercut") - UNDERCUT_STEP, 2),
                     f"{fmt.num(relist)} real sales were taken for cancellations. Today an"
                     " auction that vanished while a cheaper one stayed counts as 'cancelled'."
                     " Asking for a clearly cheaper listing before saying 'cancelled' makes"
                     " the app call fewer real sales cancellations.")
        if expired and n and expired >= 0.05 * n:
            b.change("expiry_clock", True,
                     f"{fmt.num(expired)} real sales were taken for expired auctions. The"
                     " expiry clock counts an auction that vanished before it could have"
                     " expired as sold.", already="It already counts early vanishings as"
                                                  " sales.")
        plan.steps.append("Keep watching Hidden flow: if it also stays above 1.2 for weeks,"
                          " the two checks agree that sales are missed.")
    elif "sale_low" in v.rules:
        plan.problem = (
            f"The app checked {fmt.num(n)} of your own auctions against your mailbox. For"
            f" every 100 sales the app counted, there were really only about"
            f" {factor * 100:.0f} (factor {factor:.2f}). The app counts 'phantom' sales:"
            " auctions it believes sold but that expired or were cancelled.")
        plan.matters = (
            "When the app overestimates the demand, its chances to sell are too high and its"
            " prices too bold: your auctions come back unsold more often than it says, and"
            " you lose deposits and time.")
        b.change("sale_check_correct", True,
                 "Lets the app multiply the demand by this factor (below 1), so it stops"
                 " counting the phantom sales.", already="The correction is already on.")
        b.change("undercut", round(b.value("undercut") + UNDERCUT_STEP / 2, 3),
                 "Counts more vanished auctions as 'cancelled' (a slightly cheaper listing that"
                 " stayed is enough), so fewer of them are taken for sales.")
        if b.value("hidden_flow"):
            b.change("hidden_flow", False,
                     "The hidden flow adds even more demand; while the app already counts too"
                     " many sales, it only makes the chances more optimistic.")
        b.change("sell_target", min(TARGET_MAX, b.value("sell_target") + TARGET_STEP),
                 "Aims for a higher chance to sell, so even with the inflated chances your"
                 " prices land where they still sell. Put it back once the factor is near 1.")
    if "sale_relist" in v.rules and "sale_high" not in v.rules:
        b.change("undercut", round(b.value("undercut") - UNDERCUT_STEP, 2),
                 "Many real sales were taken for cancellations: asking for a clearly cheaper"
                 " listing before saying 'cancelled' makes the app call fewer real sales"
                 " cancellations.")
    if not plan.problem:
        plan.problem = v.text
        plan.matters = "The demand of the market is the base of every price and chance."
    used = checks.SALE_CHECK_CORRECT and n >= checks.SALE_CHECK_MIN
    if used and not plan.changes:
        plan.caution = ("Nothing needs changing: the correction already fixes the demand by"
                        " itself. The tile stays orange so you keep an eye on it.")


def _hidden_flow(b: _Builder, result: dict, v: guide.Verdict) -> None:
    plan = b.plan
    r = (result.get("hidden_flow") or [None])[0] or {}
    factor = guide._f(r.get("value2")) or 1.0
    share = guide._f(r.get("value"))
    plan.problem = (
        "The API gives one picture of the auction house an hour. Auctions posted and bought"
        " between two pictures are never seen by it, only by your in-game scans. About"
        f" {_pct(share)} of the units your scans saw never reached an API picture: the"
        f" demand the app counts should be about {factor:.2f} times higher.")
    plan.matters = (
        "Missed sales make the app believe items sell slower than they do: prices more"
        " careful than needed, and 'wait' advice where a sale was likely.")
    sale = guide._part(result.get("sale_check") or [], "total") or {}
    sale_factor = guide._f(sale.get("value2"))
    if sale_factor is not None and sale_factor > 1:
        b.change("hidden_flow", True,
                 "Raises the demand by the share of sales the hourly pictures miss. The Sale"
                 f" check agrees (factor {sale_factor:.2f}: more true sales than counted).",
                 already="The hidden demand is already added.")
    elif sale_factor is not None:
        plan.steps.append(
            f"The Sale check does not agree (factor {sale_factor:.2f}, at or under 1): do not"
            " turn the hidden flow on yet; one signal alone is only a hint.")
    else:
        plan.steps.append("The Sale check has no factor yet: wait until it confirms that sales"
                          " are missed before adding the hidden demand.")
    plan.steps.append("Change it only if it stays this high for several weeks.")


def _backtest(b: _Builder, result: dict, v: guide.Verdict) -> None:
    plan = b.plan
    rows = result.get("backtest") or []
    current = guide._part(rows, "current settings") or {}
    others = [r for r in rows if r["part"] != "current settings" and r.get("value2") is not None]
    best = max(others, key=lambda r: r["value2"], default=None)
    if not best or not current.get("value2"):
        plan.problem, plan.matters = v.text, ""
        return
    gain = best["value2"] / current["value2"] - 1
    name = best["part"]
    plan.problem = (
        "Every day the app replays a few hundred past moments of the market and prices them"
        " with your settings and with a few variants, each changing one setting. Then it"
        f" checks what really happened. The variant \"{name}\" earned {gain * 100:.0f} % more"
        " gold per moment than your current settings.")
    plan.matters = ("If it keeps winning, that one setting is leaving gold on the table every"
                    " time you sell.")
    for key, to in VARIANT_SETTINGS.get(name, {}).items():
        b.change(key, to, VARIANT_WHY[key])
    plan.caution = ("Change it only if the same variant wins several days in a row: one day"
                    " can be luck. After the change, the next backtests compare against the"
                    " new settings.")


def _holdout(b: _Builder, result: dict, v: guide.Verdict) -> None:
    plan = b.plan
    if "brier_bad" in v.rules:
        plan.problem = (
            "The app's chances to sell were scored on recent auctions it did not learn from."
            " Their score (Brier) is worse than always saying 50 %: the percentages barely"
            " hit.")
        plan.matters = ("Prices still follow the market, but the chances (and every advice"
                        " built on them, like gold per hour) cannot be trusted right now.")
        plan.steps.append("Meanwhile use the prices and do not rely on the percentages.")
    else:
        used = guide._in_use(result)
        scores = (result.get("holdout") or {}).get("scores") or []
        bad = [r["part"].split()[0].replace("h", " h") for r in scores
               if r["part"].endswith(" " + used) and not r["part"].startswith("all")
               and (r.get("ece") or 0) > guide.ECE_BAD]
        plan.problem = (
            "Overall the chances are good, but on some listing times"
            + (f" ({', '.join(bad)})" if bad else "") + " the average gap between the chance"
            " promised and the share that really sold is above 10 points.")
        plan.matters = ("On those listing times the app is too optimistic or too pessimistic:"
                        " Promised vs achieved tells which.")
    b.change("calib_method", 3,
             "Lets the app pick by itself the correction of the chances (steps or smooth curve)"
             " that predicted the newest auctions best.",
             already="The app already picks the best correction by itself.")
    b.change("survival_mode", 1,
             "Uses the hazard model (chance to sell hour by hour) when it predicted the kept"
             " auctions better than the queue model.",
             already="The hazard model is already used when it is better.")
    b.change("calibration_cases", min(5000, int(b.value("calibration_cases") * CASES_FACTOR)),
             "Replays more past auctions each day to check the chances: more examples give a"
             " steadier correction (the statistics take a little longer).")
    plan.steps.append("Look at Promised vs achieved: is the app optimistic or pessimistic on"
                      " your own auctions?")


def _tiers(b: _Builder, result: dict, v: guide.Verdict) -> None:
    plan = b.plan
    rows = (result.get("holdout") or {}).get("tiers") or []
    c = [r["tier"] for r in rows if str(r.get("grade") or "C") == "C"]
    plan.problem = (
        "Items are grouped by how many sell a day, and each group gets a grade from how"
        " accurate the chances proved on it (A best, C worst)."
        + (f" The group {', '.join(c)} has grade C: too few examples, or the chances missed by"
           " a lot." if c else " No group reaches grade A."))
    plan.matters = ("For items of those groups the price and chance are rough guesses: a"
                    " big stack can sit unsold or go far too cheap.")
    b.change("calibration_cases", min(5000, int(b.value("calibration_cases") * CASES_FACTOR)),
             "Replays more past auctions each day, so the rare groups get enough examples to be"
             " graded fairly.")
    plan.steps.append("Sell small stacks of grade C items and check their price by hand.")
    plan.caution = ("Do not lower the grade thresholds just to turn C into B: that hides the"
                    " problem without making the chances any better.")


def _intrahour(b: _Builder, result: dict, v: guide.Verdict) -> None:
    plan = b.plan
    ih = result.get("intrahour") or {}
    if "scans_none" in v.rules:
        plan.problem = ("No in-game scan was used in the last pass. Without them the app only"
                        " knows the hourly API pictures: it cannot tell when inside the hour"
                        " an auction sold, nor see the API delay.")
        plan.matters = ("Sale times and chances are less precise, and the Hidden flow check"
                        " cannot be measured.")
        b.change("ingame_timing", True,
                 "Uses your in-game scans to time the auctions inside the hour.",
                 already="The scans are used as soon as there are some.")
        plan.steps.append("Scan the auction house in game with the Scanner (Price Broker"
                          " strip), then log out or /reload so the file is saved and the app"
                          " imports it.")
        return
    lag = ih.get("lag_measured", ih.get("lag_minutes"))
    plan.problem = (f"The app measures how old the API pictures are by comparing them with your"
                    f" in-game scans; it got {lag} minutes, which is outside the usual"
                    f" {guide.LAG_ODD[0]}-{guide.LAG_ODD[1]} minutes.")
    plan.matters = ("A wrong delay places sales at the wrong moment of the hour, which shifts"
                    " the sale times and chances a little.")
    b.change("lag_scans", max(b.value("lag_scans"), LAG_SCANS_MORE),
             "Takes the delay as the middle value of more scans, so one odd scan moves it"
             " less.")
    plan.steps.append("If it stays odd for days, report it.")


def _promised(b: _Builder, result: dict, v: guide.Verdict) -> None:
    plan = b.plan
    rows = [r for r in result.get("promised") or [] if r.get("cases")]
    row = next((r for r in rows if r.get("main")), None) or guide._part(rows, "8h") or {}
    plan.problem = (
        f"On {fmt.num(int(row.get('cases') or 0))} of your own auctions the app promised on"
        f" average a {_pct(row.get('promised'))} chance to sell in time, but"
        f" {_pct(row.get('sold'))} really sold: it is too optimistic with your auctions.")
    plan.matters = ("You post expecting a sale that often does not come: deposits lost,"
                    " items back in the mail, and gold per hour lower than shown.")
    b.change("own_weight", min(50.0, b.value("own_weight") * OWN_WEIGHT_FACTOR),
             "Each of your own results (from the mailbox) counts more when the app corrects"
             " its chances, so it learns faster from how your auctions really go.")
    b.change("recalibrate_on_own_results", True,
             "Corrects the chances again as soon as new results of yours arrive.",
             already="The chances are already corrected after new results of yours.")
    if v.tone == "red":
        b.change("sell_target", min(TARGET_MAX, b.value("sell_target") + TARGET_STEP),
                 "Aims for a higher chance to sell: prices a little cheaper, so more of your"
                 " auctions really sell in time while the correction learns.")
    if b.value("objective") == 1:
        b.change("objective", 2,
                 "'Most gold per hour' accepts low chances; 'balanced' keeps the most gold per"
                 " hour only among prices that still sell with a minimum chance.")


BUILDERS = {"sale_check": _sale_check, "hidden_flow": _hidden_flow, "backtest": _backtest,
            "holdout": _holdout, "tiers": _tiers, "intrahour": _intrahour,
            "promised": _promised}


def plan(key: str, result: dict, values: dict | None = None,
         verdict: guide.Verdict | None = None) -> Plan:
    """The Reconfigure plan of one check (values: the settings in use)."""
    v = verdict or guide.READERS[key](result or {})
    p = Plan(key, guide.BLOCKS[key][0], v.tone, v.headline, "", "")
    if not p.needed or key not in BUILDERS:
        p.problem = v.text
        return p
    b = _Builder(p, tuning.clean(values or tuning.current()))
    try:
        BUILDERS[key](b, result or {}, v)
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        p.problem = p.problem or v.text
    if not p.changes and not p.steps and not p.caution:
        p.caution = "No setting addresses this directly; it needs more data."
    return p


def available(key: str, verdict: guide.Verdict) -> bool:
    """The check shows a Reconfigure button."""
    return key in BUILDERS and verdict.tone in ("orange", "red")
