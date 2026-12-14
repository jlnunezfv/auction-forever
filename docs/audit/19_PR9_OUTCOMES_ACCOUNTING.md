# 19 — PR 9: Unified outcomes and economic accounting

Phase 0, 14-12-2026. Branch `claude/pr9-outcomes-1797256289`. **Unmerged until an independent review and explicit approval.** No pricing, recommendation, statistics or in-game behaviour changes: the two old pairings and every page that uses them are unchanged; this PR adds the single engine, its versioned outcomes and an accounting report, and measures them on a copy of the real data.

Code: `downloader/auction_forever/outcomes.py` (engine, versions, comparison with the old pairings), `accounting.py` (report), migration 25, step "reconciling your posts with your mails" in the in-game import (`addonjob.py`). Methodology section 32. Evidence: `docs/audit/evidence/pr9_real_copy_check.py`, report `/mnt/project-files/phase0/pr9/pr9-real-copy-20261213.json` (backup 20261213-130333).

## 1. What was wrong before

Two pairings of posts (`my_posts`) with mailbox results (`my_auction_results`) defined "truth" (A2-24, A3-28):

| | `ownresults.cases` (A) | `sellresults.pair` (B) |
|---|---|---|
| Used by | calibration, own offsets, promise checks, fill table | Selling results page, by-mode summary |
| Unit | one mail per post, **same quantity** | units, first in first out |
| Window | post − 10 min … duration (default 24 h) + 2 h | post − 10 min … duration (default 48 h) + 2 h |
| Suffix | ignored | ignored |
| Expiry mail | first post of the item and quantity in the window | oldest open post of the item in the window |
| Ambiguity | first fit wins | first fit wins |

Neither could say *how sure* a pairing was, and an expiry mail (which carries no auction id) went to whichever post came first.

## 2. The engine (`outcomes.reconcile`)

Each mail gets exactly one class: **exact** (the sale mail carries the post's trusted auction id), **unique** (exactly one post fits the mail's own evidence and has room for its units), **ambiguous** (several posts fit, or two mails contend for one post: candidates kept, **no unit given**), **unknown** (no post fits; the failing rule is kept as the reason).

Evidence per outcome, always same character, item and **suffix**:

* **sold**: unit price within 0.2 %; mail after post − 10 min and before the end of the listing + 2 h; a mail with another auction id never fits a post with a trusted id;
* **expired**: mail within **15 min of posted_at + duration** (measured: §4); a post of unknown duration is never a candidate;
* **cancelled**: inside the listing time (weaker: "window").

Decided in rounds: units taken by an exact or unique mail can make another mail unique; two mails that uniquely point at one post without room for both stay ambiguous. Deterministic and independent of input order (tested with shuffles and on the real copy: 5 shuffles identical). No id is made up, no ambiguous mail is split.

## 3. Versioned outcomes (append-only)

Tables (addon.db, migration 25 additive): `mail_reconciliation` (one version per change of a mail's class), `post_outcome` (every post at **24 / 72 / 168 h**), `dj_outcome` (journal decisions, created empty by PR 6, gains 8 nullable columns), `outcome_runs` (code version, policy version, input hash, counts).

* **Point in time:** the outcome at horizon h is reconciled with the posts made and the mails received by post time + h; a later mail never leaks into an earlier horizon (tested).
* **Versions:** a row is added only when its content changes: `first`, `late_evidence` (a new mail), `pairing_fix` (a new `ENGINE` code version, even after freezing). Older versions are never updated or deleted. Repeated runs add nothing (tested; real copy: second run 0 versions).
* **Freeze:** recomputed until horizon + 7 days (doc 06 §8), then frozen unless the code version changes. The mail's own reconciliation keeps being recorded.
* **Decisions:** POST / OVERRIDE take their post's outcome (via `my_posts.decision_id`, never guessed); VENDOR has gold only when its execution is confirmed (reversed = 0, otherwise unknown); **DISENCHANT never has a realized value**; WAIT / NONE record units held; UNRESOLVED is unknown.
* Posts whose listing ended with no mail that can be given to them are **unresolved**, never "not sold"; units still listed are **pending**; an unknown deposit stays NULL.

## 4. Reconciliation on the real copy (backup 20261213-130333)

430 posts, 459 mails (270 sold, 189 expired, 0 cancelled).

| Mails | exact | unique | ambiguous | unknown | reliable |
|---|---|---|---|---|---|
| expired | 0 | **184** | 0 | 5 | **97.4 %** |
| sold | 0 | 222 | 11 | 37 | 82.2 % |

* **Expiry timing is precise:** of the 184 expiry mails tied to a post, 180 arrived within 60 s of posted_at + duration, 3 at 6 min, 1 one minute early. The 15 min tolerance covers all of them with room; 5 expiry mails are far from any logged post's end (posts not in `my_posts`).
* **Negative evidence now usable:** before, only the 54 sale mails with an API auction id could be tied to an auction (PR 7B: L1 had no false-sale evidence). Now 184 expiry mails are tied to their post with timing evidence: **independent validation of "did not sell" becomes possible** for those posts.
* **exact = 0** in this backup: only 5 posts have a trusted in-game auction id and none of them matches the 54 API ids on sale mails (§9, D-3).
* Not reliable, by reason: sold `window` 30 (21 have a post of the same quantity and price whose listing ended 2.2–7.6 h before the mail: D-1), `no_post` 7, ambiguous `several_posts` 7, `contended` 4; expired `expiry_time` 5.
* Posts (168 h): 389 unique (1,105 units), 3 ambiguous, 31 unknown (118 units unresolved), 7 pending (12 units). 22 posts have an unknown deposit (before 1.8.0).

### 4.1 The old pairings, compared (`outcomes.compare_legacy`)

Same posts and mails, per post (units sold / come back):

| | same | different | material | unexplained | reasons |
|---|---|---|---|---|---|
| A (`cases`) | 416 | 14 | 14 | **0** | 12 `old:needs_same_quantity` (partial commodity sales A never pairs), 2 `new:ambiguous:contended` |
| B (`pair`) | 426 | 4 | 4 | **0** | 2 `new:ambiguous:several_posts`, 2 `new:ambiguous:contended` |

Every material difference has a rule. A loses partial sales (calibration and offsets were blind to them); B and A both force 4 mails the new engine leaves ambiguous (18 units). Old pages keep their computation until a separate, approved switch (roadmap).

### 4.2 Ledger cross-check (ledger period, from 07-12)

263 posts and 263 ledger deposit rows. Ledger deposits 20.26 g vs posts' deposits 21.04 g; ledger sales 78.35 g vs reconciled gross 71.73 g; cut 3.91 vs 3.58 g; deposits returned 9.19 vs 8.37 g. The ledger books sale gold when taken from the mailbox (including sales of posts made before the period and the 48 sale mails not reliably reconciled); the posts count deposits of posts made in the period. Same order, differences explained by period edges and unreconciled sales.

## 5. Accounting specification (`accounting.report`)

| Concept | Definition | Source | Never |
|---|---|---|---|
| Cash flow | ledger amounts by source and group | `gold_ledger` (repaired) | profit; includes purchases still held |
| Transfer | mail / COD / trade with your own character | ledger detail vs `gold_characters` | wealth |
| Untracked | gold changed while the addon was off | ledger | income or cost |
| Realized proceeds | gross − cut − deposits lost of **reconciled sales** | `post_outcome` (latest version at the horizon) | auctions created, units listed or unresolved |
| Deposit lost / returned | deposit × units expired or cancelled / sold ÷ units posted | post deposit | estimated when the deposit is unknown (NULL) |
| Cost basis | purchases (`my_buys`, not paper), first in first out per item and suffix, bought before the sale | `my_buys` | zero when no purchase: **unknown**, proceeds reported apart, no profit |
| Realized profit | proceeds − cost, **only for units with a known cost** | | for unknown-cost units |
| Unrealized | units listed (at the asking price, "ask") and unresolved (status unknown) | `post_outcome` | added to realized |
| Vendor | confirmed journal VENDOR: vendor price × units; reversed 0 | `dj_outcome` | from estimates |
| Disenchant | count only | `dj_outcome` | a value (materials not sold) |
| Time | logged-in hours, AH and mailbox open time (observed / estimated / unknown closes) | ledger rows | effort; a counterfactual |
| INGPAH | not computable: no baseline on the same opportunities | | shown as a number |
| Proxy | net realized per logged-in hour; per observed AH hour when observed | | called INGPAH |

No double counting: one unit belongs to one post at most (room rule); a reversed vendor sale is 0; a linked opportunity (market, sequential attempt) adds no units (decisions are counted, posts' units once). Policy `accounting-1`, engine `pairing-1`, both stored with every version and run.

## 6. Accounting on the real copy (all posts, 01-12 → 13-12, horizon 168 h; 72 h identical)

| | gold |
|---|---|
| Gross of reconciled sales (826 units) | 97.10 |
| AH cut | −4.84 |
| Deposits lost (279 units expired) | −15.73 |
| **Net realized proceeds** | **76.53** |
| Deposits paid / returned | 27.99 / 10.12 |
| Proceeds with **unknown cost** (806 units, 97.6 %) | 90.98 — no profit claimed |
| Proceeds with known cost (20 units, one flip) | 1.27 vs cost 2.40: **−1.13** |
| Listed / unresolved at ask (unrealized, not counted) | 16.25 |

* **Concentration:** 177 items. Top 5 items = 37.7 % of net proceeds; top 5 = 52.4 % of deposits lost; top 5 losers = 91.2 % of all net losses (−7.18 g, equipment items); top 5 = 44.1 % of the open ask value.
* **Repeated failures:** 39 items expired twice or more; they hold 12.60 g of the 15.73 g deposits lost (80 %).
* **Time:** this backup predates the AH/mail open-close rows (2.7.0): AH time **unavailable**, not zero. Logged-in hours 63.4 (all characters, includes questing). Proxy: 1.21 g net realized per logged-in hour (label: not INGPAH).

## 7. Hypotheses (supported / contradicted / not evaluable)

| # | Hypothesis | Supports | Contradicts | Prevents evaluation |
|---|---|---|---|---|
| H1 | Gross revenue overstates performance | Net realized is 21 % below gross (cut 5 %, deposits lost 16 %); 97.6 % of sold units have no cost basis, so profit is unknown, not gross | — | crafted and gathered items have no cost; time cost |
| H2 | A few items dominate profits, losses or capital | top 5 = 38 % of net, 52 % of deposits lost, 91 % of losses, 44 % of open ask | profits are less concentrated than losses (177 items) | one backup, 12 days |
| H3 | Reconciling expired/cancelled auctions changes sale probability | per-post attribution changes (A: 14 posts, B: 4); 184 negative outcomes become reliable evidence | pooled unit sell-through barely moves: 74.8 % new (resolved units) vs 75.1 % old B; the **unresolved 126 units move it more** (67.1 %–77.3 %) than the choice of algorithm | no cancellations in this backup |
| H4 | Some activities look poor after counting player time | — | — | **not evaluable**: no AH/mail open time in this backup; logged-in time includes questing |
| H5 | VENDOR/DE can beat repeated AH listings | 14 of 25 items with expired posts: the vendor value of the units posted ≥ their AH net (estimate) | in aggregate AH net 19.51 g > vendor value 10.14 g | no counterfactual; DE value not realized; units' later fate |
| H6 | Repeated evaluations are not independent | within-item agreement of sold / not sold 0.72 vs 0.50 if independent (83 items, 691 pairs) | — | — |

Alternative definition proposed (H3): report sell-through as a **range** over unresolved units, not a point; the algorithm choice matters less than the unresolved share.

## 8. Coverage and uncertainty

* Mail reconciliation: 89.1 % reliable overall (406 / 459); expired 97.4 %, sold 82.2 %.
* Units: 1,105 of 1,243 posted (88.9 %) have a reliable outcome; 118 unresolved, 8 ambiguous, 12 pending.
* Cost basis: 2.4 % of sold units.
* Time: 0 % (AH), logged-in only.
* Rates over posts are not independent (H6): cluster by item.

## 9. Discoveries

* **D-1 Sale mails later than the listing allows.** 21 sale mails match a post of the same item, quantity and price exactly but arrive 2.2–7.6 h after that post's listing ended (2 h posts at 4.2–8.5 h). Either the mail time (estimated by the scanner from days left) is late for sale mails, or the sale mail is held longer than the 1 h the game is known for. Both old pairings have the same 2 h slack and also miss them. Not widened here (unknown beats a false positive); an in-game check (note the time of a sale and the mail) would settle it.
* **D-2 Expiry mails are a precise clock.** 180 of 184 within 60 s of the listing end: expiry is the strongest evidence available without an auction id.
* **D-3 No exact pairs.** Only 5 posts in the backup have a trusted in-game id and none equals one of the 54 API ids found for sale mails. The in-game id ↔ API id identity is unverified on real data; the journal's confirmed ids (2.8.0+, after this backup) will show it.
* **D-4 Old calibration cases miss partial sales.** A needs the same quantity: 12 posts with partial commodity sales never reached calibration, offsets or promise checks.
* **D-5 Losses are gear.** The top losers are all random-suffix gear relisted until the deposits exceeded any sale (e.g. Skullcrusher Mace of Strength −1.52 g, Crescent Edge of the Boar −1.27 g, both still in Jhul's bags and planned for the disenchant tests).
* **D-6 No journal links yet in this backup** (journal from 13-12 18:38): `dj_outcome` is exercised in tests only on this data.

## 10. Migration 25 on the real copy

Steps ≤ 24 then 25 alone: 73 tables, **0 changed** but `meta` (version), integrity ok, step 25 in 0.0 s (dj_outcome empty). The three new tables come with the schema. First reconciliation: 459 mail versions, 1,290 post versions; second run: 0. Report hash `ea5e3aae02a9cec7` (deterministic: same hash on a second run, §11).

## 11. Tests

`tests/test_outcomes.py` (29): classes, expiry timing, suffix, ids, unknown duration, partial sales, rounds, contention, order independence, point in time (horizon, later post), unresolved ≠ 0, unknown deposit, append-only versions, pairing_fix, freeze, decision outcomes (POST, VENDOR confirmed / reversed, DE no value, WAIT held), idempotency, migration 25, legacy comparison and its determinism. `tests/test_accounting.py` (9): realized only from reconciled sales, unknown cost never zero, FIFO cost before the sale (paper and later buys ignored), transfers and untracked not wealth, INGPAH not computable and labelled proxies, observed AH time, negative evidence, independence, empty database. Existing migration tests updated for step 25. App: 780 pass; ruff and mypy clean.

## 12. Limitations

* One backup, 12 days, one active seller character; conclusions do not generalize.
* The engine needs posts logged by Price Broker; Blizzard-tab posts stay unknown.
* Sale mail times are estimated (D-1); expiry timing is measured.
* Crafted and gathered items have no cost basis here (unknown, never zero).
* AH time needs 2.7.0+ ledgers; INGPAH needs a baseline on the same opportunities (journal + a counterfactual policy): not built.
* Ambiguous mails stay ambiguous: no probabilistic split.

## 13. Rollback

Revert the branch; migration 25 is additive (nullable columns, new tables); nothing reads the new tables but the report.

## 14. Not in scope (kept)

No pricing optimisation, recalibration, automatic action, A2-01 or corrections 2–6, causal claims; the old pages are not switched to the engine (a separate, approved PR). In-game validation status is unchanged.
