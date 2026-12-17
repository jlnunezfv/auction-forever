"""Reconfigure: what a check of the method that is orange (worth a look) or
red (a problem) means, and what would settle it.

plan(key, result) reads the same rows as checks_guide.verdicts(...) and
returns a Plan: in plain words what was observed and why it matters, then,
by the kind of the check's rule (readiness10g.RECONFIGURE_REVIEW, audit
reports 26 and 39):

* informational (sale check, hidden flow) and read-only (backtest, kept-aside
  scores, grades, promised vs achieved): NO settings change. The plan's
  `settle` says why the evidence is not enough, which track of the 10G
  readiness gate and which evidence would decide, and where that evidence
  stands. Product Owner decisions Q1 and Q5 of 17-12-2026 (report 39 §10):
  an economic or calibration change in Settings needs confirmatory evidence
  and a separate Product Owner decision, and is never proposed from here;
* operational (in-game timing): settings changes of data inputs (whether the
  in-game scans time the auctions, how many scans measure the API delay),
  never a price, a chance or a policy; each with the value in use, the value
  proposed and what it does, kept inside the setting's range
  (tuning.Param.clean).

The Checks of the method page shows the plan in a window that stays open
(gui/reconfigure_window.py). Formulas & methodology, section 15.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import checks_guide as guide
from . import fmt, tuning

# Operational proposals (in-game timing) only.
LAG_SCANS_MORE = 30         # in-game scans combined when the API delay looks odd

# The kind of each rule (readiness10g.RECONFIGURE_REVIEW; report 39 §10, Q1 and Q5).
INFORMATIONAL = ("sale_check", "hidden_flow")              # never proposed a change
READ_ONLY = ("backtest", "holdout", "tiers", "promised")   # economic / calibration: no change
OPERATIONAL = ("intrahour",)                               # data inputs: proposals kept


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
class Settle:
    """What would settle a check whose plan proposes no settings change."""
    insufficient: str         # why the observation is not enough evidence
    track: str                # track(s) of the 10G readiness gate, e.g. "E" or "C/E"
    track_names: list[str]    # their names (readiness10g.TRACKS)
    evidence: str             # the evidence needed before any change
    state: str                # where that evidence stands now
    used_to_propose: list[str]   # what the rule proposed before (RECONFIGURE_REVIEW)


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
    kind: str = ""            # informational / read-only / operational (RULE_KIND)
    settle: "Settle | None" = None   # what would settle it (no change proposed)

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
        if self.plan.key not in OPERATIONAL:
            # Q1 / Q5 (report 39 §10): only the operational rule may propose a change
            raise PermissionError(f"{self.plan.key}: no settings change may be proposed")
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


# PR 10F / D1 safety review P0-83: the sale check and the hidden flow are
# diagnostics. Their plans explain what was observed and propose no setting:
# D1 cannot identify hidden sales or validate a parameter change, and the
# sold share of D4 is not identified (audit reports 25 and 25A). Evaluating
# alternative advice belongs to 10G Track A.
INVESTIGATE_ONLY = ("These observations point to issues to investigate, not to validated"
                    " corrections: no setting is proposed from them (audit report 25A).")


def _sale_check(b: _Builder, result: dict, v: guide.Verdict) -> None:
    plan = b.plan
    rows = result.get("sale_check") or []
    total = guide._part(rows, "total") or {}
    factor = guide._f(total.get("value2"))
    n = int(total.get("cases") or 0)
    relist = sum(int(r.get("cases") or 0) for r in rows
                 if r["part"] in ("relist -> sold", "undercut -> sold"))
    expired = sum(int(r.get("cases") or 0) for r in rows if r["part"] == "expired -> sold")
    phantom = sum(int(r.get("cases") or 0) for r in rows
                  if r["part"] in ("sold -> expired", "sold -> cancelled"))
    shown = f"{factor:.2f}" if factor is not None else "none"
    if "sale_high" in v.rules:
        plan.problem = (
            f"The app checked {fmt.num(n)} of your own auctions against your mailbox. For"
            f" every 100 sales the app counted on them, there were about"
            f" {(factor or 1.0) * 100:.0f} (factor {shown}): on these auctions the app saw"
            " fewer sales than really happened.")
    elif "sale_low" in v.rules:
        plan.problem = (
            f"The app checked {fmt.num(n)} of your own auctions against your mailbox. For"
            f" every 100 sales the app counted on them, there were only about"
            f" {(factor or 1.0) * 100:.0f} (factor {shown}): on these auctions the app counted"
            " 'phantom' sales, auctions it believed sold that expired or were cancelled.")
    else:
        plan.problem = v.text
    plan.matters = (
        "The check pairs auction ids without confirming they are the same auction, counts"
        " auctions while the demand counts units with its own weights, and depends on how"
        " outcomes are labelled. Its factor is never applied, and it cannot tell which setting"
        " would be right.")
    if relist:
        plan.steps.append(f"{fmt.num(relist)} real sales were taken for cancellations (relist"
                          " or undercut -> sold).")
    if expired:
        plan.steps.append(f"{fmt.num(expired)} real sales were taken for expiries (expired ->"
                          " sold).")
    if phantom:
        plan.steps.append(f"{fmt.num(phantom)} counted sales were really expiries or"
                          " cancellations (sold -> expired / cancelled).")
    plan.steps.append("The factor is a diagnostic: the app never multiplies the demand by it.")
    plan.caution = INVESTIGATE_ONLY


def _hidden_flow(b: _Builder, result: dict, v: guide.Verdict) -> None:
    plan = b.plan
    r = (result.get("hidden_flow") or [None])[0] or {}
    factor = guide._f(r.get("value2")) or 1.0
    share = guide._f(r.get("value"))
    plan.problem = (
        "The API gives one picture of the auction house an hour. Auctions posted and bought"
        " between two pictures are never seen by it, only by your in-game scans. About"
        f" {_pct(share)} of the units your scans saw never reached an API picture; with the"
        f" share bought assumed in Settings, the formula gives a factor of {factor:.2f}.")
    plan.matters = (
        "These are listings seen in scans, not identified sales: how many of them were bought"
        " is not known, and the scans are irregularly spaced while the formula reads each as"
        " one hour. The Sale check cannot confirm hidden sales either.")
    plan.steps.append("The hidden flow setting is left as it is; whether to switch it on needs"
                      " evidence that these listings were bought.")
    plan.caution = INVESTIGATE_ONLY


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
    plan.problem = (
        "Every day the app replays a few hundred past moments of the market and prices them"
        " with your settings and with a few variants, each changing one setting. Then it"
        f" checks what really happened. Today the variant \"{best['part']}\" earned"
        f" {gain * 100:.0f} % more gold per moment than your current settings.")
    plan.matters = ("A replay can suggest a question to test. It cannot show that a setting"
                    " earns you more gold.")


def _holdout(b: _Builder, result: dict, v: guide.Verdict) -> None:
    plan = b.plan
    if "brier_bad" in v.rules:
        plan.problem = (
            "The app's chances to sell were scored on recent market auctions it did not learn"
            " from. Their score (Brier) is worse than always saying 50 %.")
        plan.matters = ("Prices still follow the market, but the chances (and every advice"
                        " built on them, like gold per hour) are doubtful right now.")
        plan.steps.append("Meanwhile use the prices and do not rely on the percentages.")
    else:
        used = guide._in_use(result)
        scores = (result.get("holdout") or {}).get("scores") or []
        bad = [r["part"].split()[0].replace("h", " h") for r in scores
               if r["part"].endswith(" " + used) and not r["part"].startswith("all")
               and (r.get("ece") or 0) > guide.ECE_BAD]
        plan.problem = (
            "Overall the chances score well, but on some listing times"
            + (f" ({', '.join(bad)})" if bad else "") + " the average gap between the chance"
            " and the share that sold is above 10 points.")
        plan.matters = ("On those listing times the reconstructed chances may be too"
                        " optimistic or too pessimistic.")
    plan.steps.append("Promised vs achieved shows how the chances did on your own auctions.")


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
    plan.steps.append("Sell small stacks of grade C items and check their price by hand.")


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
        f" {_pct(row.get('sold'))} really sold.")
    plan.matters = ("If the chances are too optimistic you post expecting sales that do not"
                    " come: deposits lost and items back in the mail.")


BUILDERS = {"sale_check": _sale_check, "hidden_flow": _hidden_flow, "backtest": _backtest,
            "holdout": _holdout, "tiers": _tiers, "intrahour": _intrahour,
            "promised": _promised}


def rule_kind(key: str) -> str:
    """informational / read-only / operational, or "" for a check with no plan."""
    if key in INFORMATIONAL:
        return "informational"
    if key in READ_ONLY:
        return "read-only"
    if key in OPERATIONAL:
        return "operational"
    return ""


def settle(key: str) -> Settle | None:
    """What would settle a non-operational check: readiness10g.RECONFIGURE_REVIEW
    (report 26), the one source of the evidence each rule needs."""
    from . import readiness10g as r10
    review = r10.RECONFIGURE_REVIEW.get(key)
    if review is None or key in OPERATIONAL:
        return None
    tracks = review["track"]
    names = [f"Track {t}: {r10.TRACKS[t]['name']}" for t in tracks.split("/")]
    validated = key in r10.reconfigure_review()["validated_by_recorded_evidence"]
    state = ("Validated by recorded evidence." if validated else
             "Not validated by recorded evidence: no confirmatory evaluation exists yet"
             " (10G readiness gate; Validation Center > Readiness gate shows its state).")
    used = [tuning.BY_KEY[c].label if c in tuning.BY_KEY else c for c in review["changes"]]
    return Settle(insufficient=review["concern"], track=tracks, track_names=names,
                  evidence=review["evidence_before_any_change"], state=state,
                  used_to_propose=used)


NO_CHANGE = ("This window proposes no settings change and changes nothing. An economic or"
             " calibration change in Settings needs confirmatory evidence and a separate"
             " decision of the Product Owner; it is never applied automatically.")
OPERATIONAL_NOTE = ("Operational: these settings change data inputs (how the in-game scans"
                    " are used), never a price, a chance or a pricing policy.")


def plan(key: str, result: dict, values: dict | None = None,
         verdict: guide.Verdict | None = None) -> Plan:
    """The plan of one check (values: the settings in use)."""
    v = verdict or guide.READERS[key](result or {})
    p = Plan(key, guide.BLOCKS[key][0], v.tone, v.headline, "", "", kind=rule_kind(key))
    if not p.needed or key not in BUILDERS:
        p.problem = v.text
        return p
    b = _Builder(p, tuning.clean(values or tuning.current()))
    try:
        BUILDERS[key](b, result or {}, v)
    except PermissionError:
        # a builder of a non-operational rule tried to propose a change: refused
        p.problem = p.problem or v.text
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        p.problem = p.problem or v.text
    if key in OPERATIONAL:
        if not p.changes and not p.steps and not p.caution:
            p.caution = "No setting addresses this directly; it needs more data."
        return p
    p.changes = []    # defence in depth: only the operational rule proposes changes
    p.settle = settle(key)
    p.caution = p.caution or NO_CHANGE
    return p


def button_label(key: str) -> str:
    """The check's button: the operational rule reconfigures, the others explain."""
    return "Reconfigure (operational)" if key in OPERATIONAL else "What would settle this?"


def window_title(plan: Plan) -> str:
    if plan.kind == "operational":
        return f"Reconfigure (operational): {plan.title}"
    return f"What would settle this? {plan.title}"


def available(key: str, verdict: guide.Verdict) -> bool:
    """The check shows a Reconfigure button."""
    return key in BUILDERS and verdict.tone in ("orange", "red")
