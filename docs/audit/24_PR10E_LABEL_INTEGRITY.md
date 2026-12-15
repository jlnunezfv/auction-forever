# 24 — PR 10E: Outcome classification and label integrity

Phase 0, PR 10E. Offline only: `python -m auction_forever.labelintegrity <backups> <backup> <workdir> <out>`
copies a backup, migrates the copy, reads it and deletes it. Nothing in the app, the live
databases, the statistics, the export or the pricing changes. No rule is activated, no consumer
is migrated, no model is refit, no global demand factor is touched. A2-01 (`reappear_fix`) stays
off in production; it appears here only as an offline scenario.

Status: **unmerged until independent review and explicit approval.**

Inputs: backup 20261213-130333, house 114 (EU, PvE Horde), analysis window the last 7 days
before the stored statistics cutoff (1796556649 to 1797161449, 9,923,483 auctions ended,
293,797 still listed at the cutoff). Input fingerprint `14947c4be7dc06c2` (three backup parts,
sha256 in the output), identical before and after the run. Two runs on fresh copies gave the
same `main_analysis_sha256` (see §12). PR 10D's main hash inside this run is 271c77df, the
same as PR 10D v3, so the 10D population and outcomes used here are the merged ones.

Outputs: `/mnt/project-files/phase0/pr10e/real-20261213/labelintegrity.json`.

## 1. Three layers

| Layer | What it is | Where it lives | This PR |
|---|---|---|---|
| 1. Market observations | auction present/absent per picture, time-left bucket, quantity, price, gap between pictures, in-game sightings, mails | `auctions`, `addon_*`, mails | read only; evidence reported (§3) |
| 2. Economic event classification | sold / partial / expired / cancelled / still listed / unknown per auction | `history.record` (+ `saleclock`), `kpis._UNITS` | inventoried (§2), alternative rules as offline scenarios (§5) |
| 3. Label eligibility | target, horizon, contracted duration, full vs any, maturity, identity and timing confidence, conflicts, forecast/action agreement | `selectionbias.outcome` (10D), production `ownresults.Case.outcome` (target C) | target B candidate v1, offline (§9) |

A layer-2 class never becomes a layer-3 label by itself: a "sold" auction from the market data
is not a label for your calibration, and an own post's outcome is a label only when the 10D
eligibility rules and the target B rules below hold.

## 2. Classifier inventory and root causes

| Rule | Code | What it does | Defect class |
|---|---|---|---|
| Disappearance | `history.guess_outcome` | gone with more time left than the gap since the last picture: sold; less: expired; otherwise unknown. `EXPIRY_CLOCK`: gone before the latest lower bound of its end: sold | timing uncertainty (bucket widths: SHORT 0–0.5 h, MEDIUM 0.5–2 h, LONG 2–12 h, VERY_LONG 12–48 h) |
| Exact clock | `saleclock.p_sold` | per-auction sale probability from its first sighting; ≥ 0.999 turns an unknown into sold | model-based, not observed |
| Relist | `history.record` | a sold auction becomes "relist" (cancelled) when, in the same picture, an auction not in the previous picture has the same item, suffix and exactly the remaining quantity at ≤ price | **no seller identity**; "not in the previous picture" also includes reappearing auctions (A2-01) |
| Undercut | `history.record` | else "undercut" when an auction of the same item listed before and still listed is ≤ 0.95 × its price | two constants (A2-06): online `CANCEL_UNDERCUT` hard-coded, `kpis.UNDERCUT` only for the batch re-check; both 0.95 today |
| Units | `kpis._UNITS` | sold with relist/undercut → remaining quantity cancelled; unknown → quantity × `COALESCE(p_sold, _W)` as sold, **without the relist/undercut check** (A2-02); gaps > `MAX_GAP_H` (2 h) left out | A2-02 inconsistency |

Labels in the window (auctions):

| | expired | sold (no signal) | sold, relist | sold, undercut | unknown |
|---|---:|---:|---:|---:|---:|
| gear | 843,839 | 604,121 | 285,210 | 3,814 | 929,091 |
| non-gear | 1,884,808 | 1,670,242 | 1,332,152 | 49,167 | 2,321,039 |

Relist turns 41 % of all "sold" auctions into cancellations (32 % of gear, 44 % of non-gear).

## 3. Evidence quality: relist and undercut

### 3.1 Paired test (how often would the relist signal fire without a relist?)

For every auction that ended in the window, the same relist test (same item, suffix, quantity
left, price ≤, "new" in that picture) is run at two pictures: the one where it disappeared and
the last one where it was still present. The last-present picture is a placebo: no relist of
this auction can have happened yet.

| class (non-gear) | auctions | candidate at disappearance | candidate at last sighting | only at disappearance |
|---|---:|---:|---:|---:|
| expired | 1,869,966 | 76.6 % | 78.2 % | 8.6 % |
| unknown | 1,811,847 | 75.5 % | 78.9 % | 8.0 % |
| sold, no signal | 751,165 | 0.0 % (by definition) | 62.4 % | 0.0 % |
| sold, relist | 578,438 | 99.9 % | 83.8 % | 16.2 % |
| sold, undercut | 46,156 | 0.0 % | 32.2 % | 0.0 % |

| class (gear) | auctions | at disappearance | at last sighting | only at disappearance |
|---|---:|---:|---:|---:|
| expired | 839,487 | 51.6 % | 50.6 % | 14.4 % |
| unknown | 811,345 | 51.3 % | 51.7 % | 13.4 % |
| sold, no signal | 331,154 | 0.0 % | 29.7 % | 0.0 % |
| sold, relist | 140,697 | 100 % | 68.4 % | 31.6 % |

Reading: a matching "new" stack is present in about three quarters of all non-gear pictures and
half of gear pictures whatever happened to the auction, and almost as often before it ended as
when it ended. For most relist labels the signal is the market's base rate, not a relist. The
excess "only at disappearance" (16.2 % vs 8.6 % non-gear, 31.6 % vs 14.4 % gear) is where a real
relist can hide. Caveat kept: a cheaper new stack also lowers the chance that the auction sells,
so a candidate is not independent of the outcome; this test bounds the signal, it does not
identify single relists.

Candidates at disappearance for relist labels (multiplicity): non-gear 1: 245,432; 2: 152,375;
3+: 933,558 (787 with 0, labelled by the online rule from a picture this rebuild does not see);
gear 1: 55,366; 2: 22,079; 3+: 207,765. 70 % of non-gear relist labels had three or more equally
good candidates.

### 3.2 Seller identity

`addon_auctions` holds 17,849,281 in-game rows, 994 with a seller; 0 relist pairs have a seller
on both sides. **The storage cannot identify a relist by its seller.** The mechanism of an
individual relist label cannot be established from stored data.

### 3.3 Reappearing references (A2-01, Q3)

| | window |
|---|---:|
| relist labels | 1,617,362 |
| reference stored | all (0 missing in this window) |
| reference reappears at some time | 5,061 |
| reference **not new in that picture** (reappeared, A2-01) | 2,788 |
| … with another genuinely new candidate (signal survives the repair) | 2,028 |
| … with no other new candidate (signal does not survive) | 760 |

The earlier 8,285 figure (audit 04) counted references to auctions that reappear at any time.
A reference to an auction that reappears later is not evidence against the relist; only a
reference that was not new in that picture is. After the isolated A2-01 repair **760 of 1.62 M
relist labels lose their evidence** (0.05 %). A2-01 does not explain the relist problem.

### 3.4 Undercut

52,981 auctions (4.2 M units, mostly large commodity stacks). None of your linked posts carries
an undercut label, so its accuracy has no own evidence (§6). Whether Forever buyers buy the
cheapest stack first, which would make undercut strong evidence for commodities, is not known
and is not claimed. Undercut's independent predictive value is **not evaluable** here (Q5).

## 4. Unknown outcomes and timing

Unknown auctions: 3.25 M (39.5 M units) in 7 days; 99 % have an exact-clock probability. The
production weighting counts 19.3 M of those units as sold: 33 % of the S0 demand proxy
(58.1 M). Mean weight by liquidity quartile (gear): q1 0.32, q4 0.40; non-gear q4 0.44.
Weight bins (auctions): 0.2–0.4 2.11 M, 0.4–0.6 0.35 M, 0.6–0.8 0.10 M, 0.8–1.0 0.68 M.

Own evidence (linked posts, selected): unknown labels on 57 posts that sold nothing had mean
p_sold 0.27; on 5 posts that sold, 0.81; on 8 unresolved, 0.89. Ordered in the right direction,
but 57 × 0.27 ≈ 15.6 expected sales where there were none, against 5 × 0.81 ≈ 4.1 for the
5 real sales. No new global probability is proposed; E6 (left unknown) gives the lower bound.

Timing (three clocks kept apart: sale, API disappearance, mail): on 58 linked posts the sale
mail came a median 0.33 h before the next picture showed the auction gone (p90 +4.5 h,
min −14.3 h, which points to a heuristic link error, not a 14 h mail lead). 24 % arrive more
than 1 h after the disappearance, 10 % more than 4 h. This is a selected subset, not a universal
maximum. Sales mailed after the listing ended: 8 of 29 (2 h listings, 0.6–1.2 h after), 11 of
115 (8 h, 0.4–1.6 h). 2 h with bounds (target B, full stack):

| sale up to … before mail | established | undetermined | rate | bounds |
|---|---:|---:|---:|---|
| 1 h | 358 | 25 | 31.2 % | 29.2–35.6 % |
| 2 h | 342 | 41 | 32.7 % | 29.2–40.1 % |
| 4 h | 315 | 68 | 35.5 % | 29.2–47.1 % |
| 8 h | 291 | 92 | 38.2 % | 29.2–52.9 % |

At 8 h and 24 h the bounds are within 1 point; 2 h remains not identifiable without the sale time.

## 5. Offline label scenarios (7 days, all houses' auctions of the window)

Rules: relist existing / new_reference (a genuinely new candidate exists) / strict (exactly one
candidate, absent at the last present picture) / off; undercut existing / off; unknown weighted /
relist_checked (weight 0 when a relist candidate exists at disappearance, the A2-02 fix) /
left_unknown; reappeared kept / left_out (A2-01 approximation). Units only move between classes:
the tests check that no unit is created (§11).

| scenario | cancelled auctions | genuine units | unknown as sold | demand proxy | items ±10 % (down/up) |
|---|---:|---:|---:|---:|---|
| S0 existing | 1,659,832 | 38.81 M | 19.31 M | 58.12 M | — |
| S1 A2-01 isolated | 1,644,109 | 37.59 M | 19.31 M | 56.90 M | 26 / 0 |
| E1 relist new reference | 1,659,144 | 38.82 M | 19.31 M | 58.13 M | 0 / 0 |
| E2 relist strict | 270,748 | 43.55 M | 19.31 M | 62.86 M | 0 / 6,546 |
| E3 relist off | 52,730 | 46.48 M | 19.31 M | 65.79 M | 0 / 15,325 |
| E4 undercut off | 1,607,102 | 43.01 M | 19.31 M | 62.32 M | 0 / 833 |
| E5 unknowns relist-checked | 1,659,832 | 38.81 M | 15.28 M | 54.09 M | 12,070 / 0 |
| E6 unknowns left unknown | 1,659,832 | 38.81 M | 0 | 38.81 M | 47,686 / 0 |
| C cumulative (S1 + E2 + E5) | 265,056 | 42.28 M | 15.28 M | 57.56 M | 7,369 / 2,462 |
| C without reappeared | 270,748 | 43.55 M | 15.28 M | 58.83 M | 7,257 / 2,482 |
| C without strict relist | 1,644,765 | 37.58 M | 15.28 M | 52.86 M | 12,244 / 0 |
| C without unknown check | 265,056 | 42.28 M | 19.31 M | 61.59 M | 17 / 6,491 |

(53,633 items compared.) The S1 drop in genuine units (−1.2 M) is the reappeared auctions' own
false sales (PR 10B), not relist. The cumulative candidate leaves the total demand proxy almost
unchanged (−1 %) because two corrections of opposite sign cancel in total, while moving single
items both ways: totals hide the item-level effect. By segment: gear relist cancellations
286,972 → 48,862 (C), gear genuine units +40 %, gear demand +7 %; non-gear demand −1 %.

**Statistics and export projections were not recomputed** for these scenarios: the 7B engine
(`correctionimpact`) has no label-rule flags yet, and adding them is a change to that engine.
The demand proxy above is the `kpis._UNITS` quantity the statistics are built from; the effect on
exported prices is unknown. This is a stated limitation and a precondition for any activation
proposal (§10).

## 6. Own validation (confusion tables)

Universe: your posts with a unique heuristic API link (`outcomes.api_links`), outcome from the
unified engine. Evidence grade: heuristic_unique link + unified mail pairing. **Not a confirmed
identity, and not representative**: linkability depends on the outcome (10A/10D: sold posts are
linked far less often). 204 posts: 57 sold everything, 125 sold nothing, 1 partial, 1 ambiguous,
20 unresolved. Rows are the truth, columns the class each rule set gives.

S0 (existing):

| truth (n) | sold | cancelled | expired | unknown (weighted) | still listed |
|---|---:|---:|---:|---:|---:|
| all sold (57) | 42 | **9** | 1 | 5 | 0 |
| none sold (125) | **1** | 1 | 66 | 57 | 0 |
| partial (1) | 1 | 0 | 0 | 0 | 0 |
| ambiguous (1) | 1 | 0 | 0 | 0 | 0 |
| unresolved (20) | 3 | 1 | 5 | 8 | 3 |

By segment (S0, all sold): commodity 19 (5 cancelled), gear 23 (1 cancelled, 1 expired), other
15 (3 cancelled).

| rule set | all sold → cancelled | none sold → sold | none sold → cancelled |
|---|---:|---:|---:|
| S0 | 9 | 1 | 1 |
| S1 (A2-01) | 8 (+1 left out as reappeared) | 1 | 1 |
| E1 new reference | 9 | 1 | 1 |
| E2 strict / E3 off | 0 | 2 | 0 |
| E4 undercut off | 9 | 1 | 1 |
| C cumulative | 0 | 2 | 0 |

The 10 relist labels on own posts (9 sales + 1 post that sold nothing) reproduce audit 04's
"9 of 10". Their candidate multiplicities at disappearance were 1–26, at the last present
picture 0–54: in 7 of the 10 a matching new stack was already there before the auction ended.
Strict relist corrects the 9 and turns the 10th (a post that sold nothing, 26 candidates) into
a false sale: **errors move, 9 removed against 1 added** on a sample that over-represents
unsold posts. The second false-sale candidate is gear (price 20,000, MEDIUM time left, no
signal): a disappearance classified as sold by the time-left rule; the storage cannot say
whether it was cancelled, expired early in the bucket, or the link is wrong.

Sale mails by auction id (`correctionimpact.l1_labels`, 54 clean): sold 37, cancelled 9,
expired 2, unknown 6. Expiry mails carry no auction id, so false sales cannot be seen here.

Unknowns under E5: 37 of the 57 unsold-post unknowns get weight 0 (correct), 2 of the 5 sold-post
unknowns too (wrong).

## 7. Hypotheses: support and refutation

| Hypothesis | Support | Refutation / limits | Verdict |
|---|---|---|---|
| H1 Relist mislabels genuine sales as cancellations | 9 of 9 relist-labelled own sales sold; signal fires on 77 % of non-gear expirations and 78 % of placebo pictures | own sample is selected and small; a real relist is indistinguishable without seller | supported for commodities in dense markets, mechanism not identifiable per auction |
| H2 Relist is globally useless | — | excess at disappearance (16.2 vs 8.6 %, gear 31.6 vs 14.4 %) shows some signal | refuted as stated; weak signal |
| H3 A2-01 explains the cancellation errors | 760 relist labels lose their only evidence | 0.05 % of relist labels; S1 changes 26 items by > 10 % | refuted |
| H4 Undercut mislabels sales | — | no own evidence; 1.3 % of sold auctions | not evaluable |
| H5 Expirations are labelled as sales | 1 own unsold post labelled sold (gear, time-left rule); 2 own sales labelled expired (the reverse) | 1 of 125 | weakly supported, rare in this sample |
| H6 Unknown weighting overstates sales | 57 × 0.27 vs 5 × 0.81 on own posts; 33 % of demand proxy from weights | own unknowns are selected; probabilities are ordered correctly | supported for own posts, size not established |
| H7 Alternative rules improve integrity without moving errors | strict relist 9 fixed / 1 added | the 1 added is a false sale; sample selected; no statistics/export run | not established |

## 8. Ten questions

1. **Deterministic defects:** (a) A2-02, unknowns get no relist/undercut check that sold auctions
   get (same evidence, different class); (b) A2-01, a reappeared auction counts as "new" for the
   relist test (2,788 references, 760 decisive); (c) A2-06, two undercut constants (no effect
   today: both 0.95); (d) the relist test has no identity to test (storage, not code). These need
   no statistical test.
2. **Errors from uncertain API observations:** sale vs expiry from time-left buckets (2 own sales
   called expired, 1 unsold post called sold), the exact-clock weight on 3.25 M unknowns, and
   relist coincidence in dense markets (paired test).
3. **Cancellation references after the isolated A2-01 repair:** 2,788 references were not new;
   760 labels lose their evidence, 2,028 keep another candidate; 15,723 fewer cancelled auctions
   in S1 because reappeared auctions are left out entirely.
4. **Relist with stronger evidence:** the strict rule (one candidate, absent before) keeps 16 %
   of relist cancellations, removes all 9 own false cancellations and adds 1 false sale. Stronger
   *identity* evidence does not exist in storage (0 seller pairs).
5. **Undercut:** not evaluable (no own undercut labels).
6. **Error profile:** own false cancellations commodity 5/19, other 3/15, gear 1/23; market-wide
   relist share 44 % non-gear vs 32 % gear, base rate 77 % vs 52 %; low-liquidity quartiles
   barely affected (q1 cancellations 1,291 → 1,071), almost everything is in q4.
7. **Uncertain labels left unknown:** E6 removes 19.3 M units (−33 % demand proxy, 47,686 of
   53,633 items down > 10 %): the lower bound, not a candidate.
8. **Target B sample per horizon** (mail time): 2 h 375 of 391 production observations, 8 h
   314 of 360, 24 h 66 of 237 (336 listings shorter than 24 h out). With sale timing up to 2 h
   before the mail: 337 / 313 / 66.
9. **Prospective evaluation:** only with confirmed post-to-API identity (own auction ids recorded
   at posting) and journal-recorded forecasts; expiry and cancellation mails must be linked by
   auction id or by the journal's post record. A backup after 20-12 is needed and may not be
   enough (~230 full observations a week, 10A).
10. **Limits for 10F/10G:** no seller identity; no confirmed identity; outcome-dependent
    linkability; no recorded forecasts before 2.10.0; sale time unobserved (2 h); statistics and
    export impact of label rules needs label flags in the 7B engine.

## 9. Target B candidate (offline, version 1)

Rules: known contracted listing ≥ h; full stack; mature (h + 8 h); no ambiguous identity,
import/journal conflict or unknown availability; a cancellation before h is censored, not a
failure; sale timing established (else undetermined, with bounds); API-only sales with unknown
duration out; no selective admission of short listings. A stays for policy evaluation; gear plan
chances stay on their own semantics (10D).

| h | production C | B eligible | shorter than h | duration unknown | not mature | unresolved | ambiguous | timing undetermined (≤ 2 h lag) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 2 | 391 | 375 | 0 | 8 | 15 | 30 | 4 | 38 |
| 8 | 360 | 314 | 82 | 8 | 7 | 17 | 4 | 1 |
| 24 | 237 | 66 | 336 | 8 | 15 | 3 | 4 | 0 |

The reasons are counted over every observation of the 10D common population (API cases
included), the production column is the number of target C observations for comparison; the
two do not add up to each other.

For 10G: each label must be paired with the journal's recorded probability, the event it
predicted, price, quantity, duration, model version and horizon; a forecast whose recorded
sellWithin disagrees with the listing actually chosen (95 such cases in 10D) is not
automatically eligible.

## 10. Activation and rollback

**No activation is proposed.** The evidence is not enough: one deterministic change (E5,
A2-02) and one heuristic (strict relist) move items in opposite directions, the own sample is
selected and small (9 vs 1), and the statistics/export impact is not computed. Proposed gate
before any proposal: (1) label flags in the 7B engine and a full statistics/export run of S1,
E5 and C; (2) prospective own evidence with confirmed auction ids; (3) one rule per change
(E5 first, as the deterministic inconsistency), each behind its own setting with the current
rule as default; rollback = the setting back to the current rule, no stored label rewritten.

## 11. Tests and invariants

`tests/test_labelintegrity.py`: features, candidates and references on a synthetic market
(relist candidate, reappeared reference, placebo picture); every scenario moves units between
classes without creating them; `label_of` rule by rule; own truth classes; demand change;
target B reasons; inventory constants match the code. Full suite, ruff and mypy run before the
PR.

## 12. Reproducibility

Two runs on fresh copies, identical: `main_analysis_sha256` 628ae5b4…, `report_sha256`
4f00df0f…; source fingerprint identical before and after; run time about 11
minutes. Run metadata (`run`) is volatile and excluded from both hashes.
