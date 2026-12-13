"""Sample size per arm for the Champion/Challenger comparisons of the
Phase 0 review (04 §4.3). Throwaway: assumptions are stated in the table,
and the variances must be replaced by the ones measured in the pilot and
the Decision Journal before any real test is planned.

n per arm = 2 * (z_{1-a/2} + z_{1-b})^2 * sigma^2 * DEFF / delta^2
DEFF = 1 + (m - 1) * icc   (m opportunities per item in the test)
Paired / crossover designs (same item in both arms, e.g. alternating days)
replace sigma by sigma * sqrt(1 - rho), rho = within-item correlation of the
two arms' outcomes.
"""
from math import ceil, sqrt
from statistics import NormalDist

Z = NormalDist().inv_cdf(0.975) + NormalDist().inv_cdf(0.80)


def n_arm(sigma, delta, m=1, icc=0.0):
    return ceil(2 * Z * Z * sigma * sigma * (1 + (m - 1) * icc) / (delta * delta))


ROWS = [
    # metric, mean, sigma, relative effect, m, icc, note
    ("Commodity: net gold per opportunity / (qty x P50)", 0.80, 0.30, 0.035, 5, 0.10, "backtested wall effect +3.5 %"),
    ("Commodity: same, sigma 0.50", 0.80, 0.50, 0.035, 5, 0.10, ""),
    ("Commodity: same, effect +10 %", 0.80, 0.30, 0.10, 5, 0.10, ""),
    ("Gear: net gold per opportunity (g)", 0.18, 0.58, 0.20, 3, 0.10, "own gear history, CV low"),
    ("Gear: same, sigma 0.92", 0.18, 0.92, 0.20, 3, 0.10, "CV high"),
    ("Gear: same, effect +50 %", 0.18, 0.75, 0.50, 3, 0.10, ""),
    ("Gear: deposits lost per opportunity (g)", 0.085, 0.12, 0.30, 3, 0.10, "guardrail, -30 %"),
]

print("| Metric | Mean | SD | Effect (rel.) | m | ICC | n per arm (independent) | n per arm (clustered) | Paired, rho 0.5 | Note |")
print("|---|---|---|---|---|---|---|---|---|---|")
for name, mean, sd, rel, m, icc, note in ROWS:
    d = mean * rel
    ind = n_arm(sd, d)
    cl = n_arm(sd, d, m, icc)
    paired = n_arm(sd * sqrt(1 - 0.5), d, m, icc)
    print(f"| {name} | {mean} | {sd} | {rel:.1%} | {m} | {icc} | {ind:,} | {cl:,} | {paired:,} | {note} |")

print()
p1, p2 = 0.60, 0.70
sd = sqrt((p1 * (1 - p1) + p2 * (1 - p2)) / 2)
print(f"Reference only (sell rate 60 % -> 70 %): {n_arm(sd, p2 - p1):,} per arm")
