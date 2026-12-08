"""The Risk preset of Settings (Simple view): Careful, Normal or Bold.

One choice moves several Flipping settings together. Normal is exactly the
recommended values of tuning.py. Every setting a preset moves stays on the
Flipping tab of the Advanced view, where it can be changed one by one; when the
values match no preset the Simple view says "Custom".
"""

from __future__ import annotations

from . import tuning

CAREFUL, NORMAL, BOLD, CUSTOM = "careful", "normal", "bold", "custom"
NAMES = {CAREFUL: "Careful", NORMAL: "Normal", BOLD: "Bold", CUSTOM: "Custom"}
DESCRIPTIONS = {
    CAREFUL: "Fewer, safer flips: a deeper discount, a higher return and chance to sell,"
             " smaller bets.",
    NORMAL: "The recommended values the method was designed and tested with.",
    BOLD: "More flips: a smaller discount and return are enough, bigger bets, more risk.",
    CUSTOM: "Your own mix of values (set on the Flipping tab of the Advanced view).",
}

# The Flipping settings a preset moves: Careful and Bold values; Normal is
# the recommended value (tuning default).
_MOVES = {
    #  key                   careful  bold
    "flip_z":               (3.5,    2.5),
    "flip_min_roi":         (0.20,   0.05),
    "flip_fdr":             (0.05,   0.20),
    "flip_kelly":           (0.15,   0.40),
    "flip_item_share":      (0.15,   0.40),
    "flip_demand_share":    (0.20,   0.50),
    "budget_min_prob":      (0.70,   0.35),
    "budget_risk_weight":   (1.0,    0.25),
}
KEYS = tuple(_MOVES)


def values(preset: str) -> dict:
    """The value of every setting the preset moves."""
    if preset == NORMAL:
        return {k: tuning.BY_KEY[k].default for k in KEYS}
    if preset not in (CAREFUL, BOLD):
        raise ValueError(f"unknown risk preset {preset!r}")
    col = 0 if preset == CAREFUL else 1
    return {k: tuning.BY_KEY[k].clean(v[col]) for k, v in _MOVES.items()}


def detect(current: dict) -> str:
    """Which preset the values match (CUSTOM when none)."""
    vals = tuning.clean(current)
    for preset in (NORMAL, CAREFUL, BOLD):
        want = values(preset)
        if all(abs(float(vals[k]) - float(v)) <= 1e-9 * max(1.0, abs(float(v)))
               for k, v in want.items()):
            return preset
    return CUSTOM


def table() -> list[tuple[str, str, str, str]]:
    """(setting, Careful, Normal, Bold) as text, for the methodology page."""
    rows = []
    careful, normal, bold = values(CAREFUL), values(NORMAL), values(BOLD)
    for k in KEYS:
        p = tuning.BY_KEY[k]
        rows.append((p.label, tuning.show(p, careful[k]), tuning.show(p, normal[k]),
                     tuning.show(p, bold[k])))
    return rows
