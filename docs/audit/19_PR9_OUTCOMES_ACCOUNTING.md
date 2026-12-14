# 19 — PR 9: Unified outcomes and economic accounting

Phase 0, 14-12-2026. Branch `claude/pr9-outcomes-1797256289`. **Unmerged until an independent review and explicit approval.** No pricing, recommendation, statistics or in-game behaviour changes: the two old pairings and every page that uses them are unchanged; this PR adds the single engine, its versioned outcomes and an accounting report, and measures them on a copy of the real data.

Code: `downloader/auction_forever/outcomes.py` (engine, versions, comparison with the old pairings, API links), `accounting.py` (report), migration 25, step "reconciling your posts with your mails" in the in-game import (`addonjob.py`). Methodology section 32. Evidence: `docs/audit/evidence/pr9_real_copy_check.py`, report `/mnt/project-files/phase0/pr9/pr9-real-copy-20261213-v2.json` (backup 20261213-130333; the first report, before the review, is kept as `pr9-real-copy-20261213.json`).

**Revised after the independent review of 14-12-2026 (P0-41..P0-46, P1-47): §15 answers each finding, §16 the discovery questions, §17 what changed against the first version of this report.** Sections 2–12 describe the revised engine and numbers.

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

Each mail gets exactly one class: **exact** (confirmed identity: the same auction id on both sides **in one id namespace**, and no item, suffix, time or quantity evidence against it), **unique** (a heuristic match: exactly one post fits the mail's own evidence and has room for its units), **ambiguous** (several posts fit, or mails contend for one post: candidates kept, **no unit given**), **unknown** (no post fits; the failing rule is kept as the reason).

**Ids.** A post's trusted id (`my_posts.auction_id`, `id_match` single / same / fifo) is the **game client's** auction id. A sale mail's id (`my_auction_results.auction_id`) is an **API auction found by matching** (`ingame.match_mails`: house, item, quantity, unit price, time; a heuristic). The two are not known to be one namespace: on the real copy, none of the 5 client ids equals one of the 54 inferred API ids. So `ID_NAMESPACES_EQUIVALENT = False`: ids neither confirm nor exclude a pairing, and **no mail is exact today**. With one namespace (a switch for when evidence shows it), an id match is still checked against item, suffix, time, price and quantity (`id_contradicted:<rule>`), several mails claiming one post beyond its units are all `id_contended` (never first fit), and an id on two posts is `id_shared`.

Evidence per outcome, always same character, item and **suffix**; also same **realm** and same **house** (the post's market faction against the mail's house label) when both sides know them:

* **sold**: unit price within 0.2 % (basis `price_window`); a sale mail with no price is basis `window_no_price` (weaker, never shown as price evidence); mail after post − 10 min and before the end of the listing + 2 h;
* **expired**: mail within **15 min of posted_at + duration** (measured: §4); a post of unknown duration is never a candidate. An expiry of the whole post is **full**, of the units left after a partial sale **residual**;
* **cancelled**: inside the listing time (weaker: "window").

Mail-to-post reconciliation is evidence about **your own** outcomes. Linking a post to an **API auction** (needed to validate the API classifier's labels) is a separate measurement (`outcomes.api_links`, §16): it never feeds the pairing.

Decided in rounds: units taken by an exact or unique mail can make another mail unique; two mails that uniquely point at one post without room for both stay ambiguous. Deterministic and independent of input order (tested with shuffles and on the real copy: 5 shuffles identical). No id is made up, no ambiguous mail is split.

## 3. Versioned outcomes (append-only)

Tables (addon.db, migration 25 additive): `mail_reconciliation` (one version per change of a mail's class), `post_outcome` (every post at **24 / 72 / 168 h**), `dj_outcome` (journal decisions, created empty by PR 6, gains 12 nullable columns), `outcome_runs` (the run manifest: code version, policy version, input hash, counts, the journal hash, every parameter, the conservation check).

* **Times kept apart:** event time (`posted_at`, mail `received_at`), availability (`imported_at`; per outcome `evidence_available_at` and `late_imported_qty`), the evaluation **cutoff** (`posted_at + horizon`), computation (`computed_at`) and evidence vintage (`evidence_vintage`, the latest mail used). An outcome is a reconstruction at **event time** from the evidence imported so far (`reconstruction = event_time_retrospective`), **not** a replay of what the app knew at the cutoff: mails imported after the cutoff are counted as late, not hidden.
* **Point in time:** the outcome at horizon h uses the posts made and the mails received by its cutoff; a later mail never leaks into an earlier horizon (tested, also with a replay time earlier than mails already in the database).
* **States:** **provisional** until cutoff + 24 h (imports lag), **mature**, **frozen** after cutoff + 7 days. Only a version computed mature (or frozen) is frozen: a run that happens after the freeze point on provisional figures writes the mature figures as a new version (reason `matured` when only the state changed). A frozen version is kept even when later evidence would change it (the mail's own reconciliation keeps being recorded).
* **Versions:** a row is added only when its content changes: `first`, `late_evidence`, `matured`, `pairing_fix` (a new `ENGINE` code version, even after freezing). Older versions are never updated or deleted (real copy: every row of the first run still present after a run ten days later).
* **Per-post horizons are not summable.** Each post uses its own cutoff, so one mail can sit on one post at one cutoff and on another at a later cutoff (tested). Money is never added up from `post_outcome`: the accounting reconciles once at a common cutoff (§5).
* **Decisions:** POST / OVERRIDE take their post's outcome (via `my_posts.decision_id`, never guessed) and name the post version used (`links = post=<key>#v<n>`); several posts naming one decision → `conflict / several_posts`, no values, all posts listed; the execution status is the one recorded **by the cutoff** (`exec_status_at`): a later buyback never changes an earlier horizon; VENDOR gold only when confirmed by then (reversed = 0); **DISENCHANT never has a realized value**; VENDOR / DISENCHANT carry `validation = operationally_unvalidated`; WAIT / NONE are an **inferred** holding (`held_qty`), not proof of the same units held throughout, and unknown when the observation was interrupted; decisions with contradicted evidence (PR 8 rules, `decisionjournal.decision_conflicts`: conflicting closure, decision copy, execution copy, incompatible execution; plus an ambiguous post link) are `conflict` with no values.
* Posts whose listing ended with no mail that can be given to them are **unresolved**, never "not sold"; units still listed are **pending**; an unknown deposit stays NULL; the deposit splits exactly into returned / lost / unresolved.

## 4. Reconciliation on the real copy (backup 20261213-130333)

430 posts, 459 mails (270 sold, 189 expired, 0 cancelled).

| Mails | exact | unique | ambiguous | unknown | reliable |
|---|---|---|---|---|---|
| expired | 0 | **184** | 0 | 5 | **97.4 %** |
| sold | 0 | 222 | 11 | 37 | 82.2 % |

* **Expiry timing is precise:** of the 184 expiry mails tied to a post, 180 arrived within 60 s of posted_at + duration, 3 at 6 min, 1 one minute early. The 15 min tolerance covers all of them with room; 5 expiry mails are far from any logged post's end (posts not in `my_posts`).
* **Negative evidence about your own posts:** 184 expiry mails are tied to their post by timing (183 full, 1 residual after a partial sale). This is **mail-to-post** evidence of your outcomes. It is not by itself a link to an API auction: validating the API's labels needs a post-to-API-auction link, measured apart in §16 (125 of these negative outcomes have one, heuristic).
* **exact = 0** in this backup, and by design today: the client's ids and the API ids are not known to be one namespace (§2); none of the 5 client ids equals one of the 54 inferred API ids (§9, D-3).
* Basis of the 459 mails: 233 `price_window`, 184 `expiry_time`, 0 `window_no_price` (every sale mail has a price here), 42 none (unknown).
* **Conservation at one cutoff:** 1,429 mail units: 1,105 given to posts, 324 not given (ambiguous or unknown); 0 mails on two posts, 0 mails split, 0 posts over their quantity. Per-post horizon outcomes put no mail on two posts in this backup at 24, 72 or 168 h (the case exists in tests).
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

263 posts and 263 ledger deposit rows. Ledger deposits 20.26 g vs posts' deposits 21.04 g; ledger sales 78.35 g vs reconciled gross 71.73 g; cut 3.91 vs 3.58 g; deposits returned 9.19 vs 8.37 g (now taken from the sale mails' own deposit field, not a proportional estimate). The ledger books sale gold when taken from the mailbox (including sales of posts made before the period and the 48 sale mails not reliably reconciled); the posts count deposits of posts made in the period. Same order, differences explained by period edges and unreconciled sales.

## 5. Accounting specification (`accounting.report`)

**One reconciliation at one common cutoff** (`Book`): every post and mail up to the cutoff is reconciled once, so each mail, sale, deposit and unit counts once (`conservation`, in every report). Compared periods use the same cutoff.

| Scope | Meaning |
|---|---|
| Cash-flow period | ledger rows by time |
| Posting cohort | posts made in the period |
| Outcome horizon | inside the one reconciliation, only the mails a post received by post time + horizon count for it |
| Evidence cutoff | the common cutoff (default: now) |
| Activity-time period | ledger sessions and AH / mailbox windows in the period |
| Inventory snapshot | **none**: asking prices of unresolved units are history, not the value of anything held |

| Layer | Definition | Unknown component (reported apart, never 0) |
|---|---|---|
| Gross proceeds | gross of reconciled sales | sold units whose mail has no gross |
| After known cut | gross − cut where the cut is known | gross of sales with unknown cut |
| AH contribution | after known cut − deposits lost on expired / cancelled units | posts with unknown deposit; deposit of pending / unresolved units (`deposit_unresolved`) |
| Realized profit | contribution − **attributable** acquisition cost | units with no cost; deposits lost on earlier failed listings of the same units (not attributable) |
| Deposit | split exactly: returned (sold units; the sale mails' own deposit when every one says it, else proportional), lost (expired / cancelled units), unresolved | |
| Cost basis | one lot ledger over all history (`my_buys`, not paper), per character, item, suffix; consumed by every reconciled sale and confirmed vendor sale in the time order of each one's own evidence; never a lot bought after the post; craft purchases consumed; all **estimated** (FIFO on an incomplete inventory history); `actual_linked` = 0 (no lot id travels with the items) | units with no lot, by reason |
| Journal dispositions | VENDOR / DISENCHANT per execution status, conflicts left out, `operationally_unvalidated`; vendor gold already in the cash flow | |
| Time | logged-in hours; AH and mailbox open time (observed / estimated / unknown closes) | AH time before 2.7.0 |
| North Star proxy (07 §2) | ledger AH net cash, **purchases included**, per logged-in hour | |
| Other proxies | AH contribution per logged-in hour; per observed AH hour | |
| INGPAH | not computable: no baseline on the same opportunities, inadequate cost and time coverage | |

Policy `accounting-2`, engine `pairing-2`, both stored with every version and run.

## 6. Accounting on the real copy (all posts, 01-12 → 13-12, horizon 168 h; 72 h identical)

| | gold |
|---|---|
| Gross proceeds (826 units, every gross known) | 97.10 |
| AH cut (every cut known) | −4.84 |
| Deposits lost, known (279 units expired) | −15.73 |
| **AH contribution, known components** | **76.53** |
| of which **fully supported** (369 posts: every unit resolved by unique evidence, every amount known) | **73.47** |
| Deposit of unresolved / pending units (unknown) | 2.14 → loss range 15.73–17.87 |
| Posts with unknown deposit (before 1.8.0) | 22 posts, 45 expired units |
| Deposits paid (known) / returned (from sale mails) | 27.99 / 10.12 |
| **Acquisition cost: estimated** | **0 units** |
| Acquisition cost: **unknown** (826 units, 100 %) | proceeds after cut 92.26 g — not profit |
| Historical ask of unresolved units (not inventory value) | 11.68 |

* **Cost:** 806 units have no purchase; the 20 units the first report costed (one flip, −1.13 g) were bought by **another character** and nothing shows how they reached the seller: unknown now (D-7).
* **Concentration:** 177 items. Top 5 = 52.4 % of known deposits lost; top 5 losers = 91.2 % of net losses (−7.18 g). Items with two or more failed listings: 39, holding 12.60 of 15.73 g known deposits lost (80 %).
* **Gear** (a random suffix, or weapon / armour in `game_items`; `game_items` lacks the class of most items, so this undercounts): 41 items, **63.5 % of known deposits lost**, **58.4 % of net losses**. Item 1523, the largest loser, has no suffix and no class in `game_items`; it is not counted as gear.
* **Time:** this backup predates the AH/mail open-close rows (2.7.0): AH time **unavailable**, not zero. Logged-in 63.4 h (6 characters, includes questing).
* **North Star proxy (07 §2):** ledger AH net cash 22.34 g (purchases included) / 63.4 h = **0.35 g per logged-in hour**. AH contribution (cohort, purchases excluded) = 1.21 g per logged-in hour. Neither is INGPAH.

## 7. Hypotheses (supported / contradicted / not evaluable)

Each one with evidence for, against, and what prevents a conclusion. Rules were not adjusted to confirm any of them.

| # | Hypothesis | Supports | Contradicts | Prevents evaluation |
|---|---|---|---|---|
| H1 | Gross revenue overstates performance | contribution is 21 % below gross (cut 5 %, deposits 16 %) | — | no cost for 100 % of sold units: profit is **unknown**, not gross |
| H2 | A few items dominate profits, losses or capital | top 5 = 52 % of deposits lost, 91 % of losses | profits are spread (177 items) | one backup, 12 days |
| H3 | Reconciling expiries changes sale probability | per-post attribution changes (A: 14 posts, B: 4) | pooled sell-through 74.8 % vs 75.1 % old B | the **126 unresolved units move it more** (67.1 %–77.3 %) |
| H4 | Activities look poor after counting time | — | — | **not evaluable**: no AH time; logged-in time includes questing |
| H5 | VENDOR/DE can beat repeated listings | — | per failed attempt with a vendor price (31), the deposit lost was **never** as large as the vendor value of the units that came back (median 0.20 of it) | 139 attempts have no vendor price; no counterfactual; DE never valued; VENDOR/DE unvalidated |
| H6 | Repeated posts are not independent | within-item agreement 0.72 vs 0.51 permutation mean (95 % 0.47–0.55, p ≈ 0.0005; 83 items, 691 pairs) | — | descriptive only, not a cause |
| H7 (user) | Repeated gear relisting destroys more value than a poor first price | gear holds 64 % of deposits lost; one item failed 18 times and never sold | 20 of 23 relisted gear items **eventually sold**; their gross 34.36 g vs 8.72 g deposits lost | no cost basis, no vendor counterfactual, no price-path comparison |
| H8 (user) | Unreconciled sales matter more for calibration than the pairing choice | unresolved units move sell-through by 10 points; algorithm by 0.3 | — | calibration itself not rerun (out of scope) |
| H9 (user) | Apparent profitability disappears with acquisition, deposits and time | deposits remove 16 % of gross | — | acquisition 100 % unknown and AH time unavailable: **not evaluable** |
| H10 (user) | A liquidation policy's value is concentrated in few items | losses 91 % in 5 items | — | no policy evaluated |
| H11 (user) | Some FIFO flip profits were wrong inventory assignments | the only costed flip of the first report used another character's lot | — | one case |
| H12 (user) | The client / API id mismatch limits validating statistical corrections | 0 of 5 client ids equal an API id; only heuristic post-to-API links (183 unique of 389 reliable outcomes) | the heuristic links agree with the API on 66 of 68 decided negative outcomes | ids unverified; journal ids (2.8.0+) postdate this backup |

## 8. Coverage and uncertainty

* Mail reconciliation: 89.1 % reliable overall (406 / 459); expired 97.4 %, sold 82.2 %.
* Units: 1,105 of 1,243 posted (88.9 %) have a reliable outcome; 126 unresolved, 12 pending.
* Money: gross and cut known for 100 % of sold units; deposit known for 408 of 430 posts.
* Cost basis: **0 %** estimated, 0 % linked, 100 % unknown.
* Time: 0 % (AH), logged-in only.
* Post-to-API links: 183 unique, 88 ambiguous, 118 none of 389 reliable post outcomes.
* Rates over posts are not independent (H6): cluster by item.

## 9. Discoveries

* **D-1 Sale mails later than the listing allows.** 21 sale mails match a post of the same item, quantity and price but arrive 2.2–7.6 h after its listing ended. Mail time estimated late, or mail held longer: not widened (unknown beats a false positive); an in-game check would settle it.
* **D-2 Expiry mails are a precise clock.** 180 of 184 within 60 s of the listing end.
* **D-3 Two id namespaces.** 0 of 5 client ids equal one of the 54 API ids found for sale mails. The first version of this report treated equal numbers as identity; it no longer does.
* **D-4 Old calibration cases miss partial sales** (A needs the same quantity: 12 posts).
* **D-5 Losses are mostly gear**, by the corrected definition (§6): 64 % of deposits lost, 58 % of losses.
* **D-6 No journal decisions in this backup** (journal from 13-12 18:38): `dj_outcome` is exercised in tests only.
* **D-7 Cost basis is empty.** The one purchase the first report used belongs to another character; the honest cost coverage of this backup is 0 %.
* **D-8 Post-to-API links can check API labels.** Of 125 own negative outcomes with a unique API link, the API said expired 66, unknown 57, **sold 2** (two API "sales" of auctions that came back by mail: candidate false sales); of 57 own full sales, API sold 51, unknown 5, expired 1.
* **D-9 Vendor prices are missing** for 139 of 170 failed attempts (`game_items.sell_price`).

## 10. Migration 25, duration and the write lock

Steps ≤ 24 then 25 alone on the copy: 73 tables, **0 changed** but `meta` (version), integrity ok, step 25 in 0.0 s. First reconciliation: 459 mail versions, 1,290 post versions; second run: 0; a run ten days later: 1,126 post versions (`matured`, now frozen), every earlier row kept. **Duration:** planning (reads) 0.09 s, **write lock 0.009 s**; the import step plans outside the lock and re-plans inside only if the inputs changed meanwhile. The accounting report with API links takes 0.4 s. Results hash `535d4df8ed436706`; the accounting report is identical on a second run, and two halves of the period add up to the whole for sold units, gross, deposits lost, contribution, costs, unknown-cost units and ledger AH cash.

## 11. Tests

`tests/test_outcomes.py` (46) and `tests/test_accounting.py` (16), including the review's regressions: realm, house, ids not one namespace, id contradicted by suffix / time / price / quantity, competing exact mails, shared ids, missing price, partial vs full expiry; one mail on two posts across per-post cutoffs but counted once by the accounting; several posts per decision; provisional never frozen by a late run, matured versions, frozen kept; late imports; replay at an earlier time; execution evidence by the cutoff (later buyback, future execution); post / decision version consistency; run manifest with journal and policy; all PR 8 conflict types, ambiguous link, incompatible execution, unvalidated actions, interrupted WAIT; lots across two periods and prior sales, buy after post, other character, craft consumed, partial sales at their own mail times; unknown gross, cut, deposit, cancellation, repeated failed listings; journal dispositions; permutation reference; empty database. App: full suite, ruff and mypy clean.

## 12. Limitations

* One backup, 12 days, one active seller character; conclusions do not generalize.
* The engine needs posts logged by Price Broker; Blizzard-tab posts stay unknown.
* Outcomes are event-time reconstructions from the evidence imported so far, not replays of what the app knew.
* Sale mail times are estimated (D-1); expiry timing is measured.
* Cost basis: no lot travels with the items; FIFO is an estimate; mail transfers between characters are not followed.
* Gear and vendor prices depend on `game_items`, which is incomplete.
* AH time needs 2.7.0+ ledgers; INGPAH needs a baseline on the same opportunities: not built.
* Ambiguous mails stay ambiguous: no probabilistic split.

## 13. Rollback

Revert the branch; migration 25 is additive (nullable columns, new tables); nothing reads the new tables but the report.

## 14. Not in scope (kept)

No pricing optimisation, recalibration, automatic action, A2-01 or corrections 2–6, causal claims; the old pages are not switched to the engine. PR 6 and PR 8 operational validation status unchanged (VENDOR / DISENCHANT unvalidated).

## 15. Independent review of 14-12-2026: answers per finding

### P0-41 Reconciliation identity and evidence — **Confirmed**
* **Code evidence:** `_evidence` compared `my_posts.auction_id` (client id) with `my_auction_results.auction_id`, which `ingame.match_mails` fills with an **API** auction found by matching; equality made a mail `exact`, inequality excluded the post. Realm and house were not checked; `if m.unit_price and ...` let a mail without price pass as `price_window`; exact mails were taken in time order (first fit).
* **Reproduction:** real copy: 0 of 5 client ids equal an API id; tests `test_ids_are_neither_evidence...`, `test_competing_exact_mails...`.
* **Correction:** `ID_NAMESPACES_EQUIVALENT = False`; `Post.client_id` / `Mail.api_id`; exact only with one namespace and no contradiction; competing exact mails `id_contended`; realm and house rules; `window_no_price`; `expiry_kind` full / residual / partial; `api_links` (§16) separate from pairing.
* **Tests:** realm, house, ids, contradiction × 4, competing and shared ids, missing price, partial / full expiry.
* **Residual:** heuristic `unique` stays heuristic; the namespace question needs journal-confirmed ids (2.8.0+).

### P0-42 Global transaction conservation — **Confirmed**
* **Code evidence:** `accounting.realized` summed the latest `post_outcome` rows, each at its own cutoff; `by_decision[(id, h)] = ...` kept the last post silently.
* **Reproduction:** `test_per_post_cutoffs_can_put_one_mail_on_two_posts...` (one mail on two posts at 24 h). On the real copy the case does not occur (0 at every horizon).
* **Correction:** `accounting.Book` reconciles once at a common cutoff; `outcomes.conservation` in every report and run manifest; `horizon_overlap` reports the per-post case; several posts per decision → `conflict / several_posts`, all listed.
* **Residual:** per-post horizon outcomes remain a historical evaluation, documented as not summable.

### P0-43 Event time, availability and maturity — **Confirmed**
* **Code evidence:** freezing tested `now > cutoff + 7 d` regardless of the version's own state; decisions used the final `exec_status`; the manifest hashed posts and mails only; the outcome was described as "point in time".
* **Correction:** states provisional / mature / frozen, `_keep` freezes only mature-computed versions; `cutoff`, `evidence_available_at`, `late_imported_qty`, `reconstruction`; `exec_status(..., until=cutoff)`; decisions name the post version; `journal_hash` and all parameters in `inputs_hash` and the manifest. No general versioning system.
* **Tests:** provisional never frozen, matured, frozen kept; late import; replay earlier; later buyback; future execution; post / decision version; manifest.
* **Residual:** "what the app knew at the cutoff" would need import-time replay of every table: not built (labelled instead).

### P0-44 Cost basis and lot conservation — **Confirmed**
* **Code evidence:** `_lots` rebuilt per report; only the period's sales consumed lots; `lot[0] > at` compared with the sale's mail time, so a lot bought after the post could pay; no character; every sale of a post used the latest mail's time.
* **Reproduction:** real copy: the one costed flip used another character's lot.
* **Correction:** one lot ledger over all history, consumed by every reconciled sale and confirmed vendor sale in the order of each one's own evidence; lots per character; never after the post; craft consumed; categories `actual_linked` (0) / `fifo_estimated` / `unknown_cost` by reason.
* **Tests:** two periods, prior sales, post-before-buy, other character, craft, partial sales at their own times.
* **Residual:** mail transfers between characters are not followed; FIFO stays an estimate.

### P0-45 Unknown monetary components — **Confirmed**
* **Code evidence:** `gross += g` with `g = unit_price or 0`; `tot["cut"] += p["cut"] or 0`; proportional deposits only, with integer remainders lost; `realized_profit` mixed proceeds without lost deposits.
* **Correction:** gross / cut None when unknown; layers gross → after known cut → contribution → profit; `incomplete` block; deposit split exactly (returned from the sale mails, lost, unresolved); `fully_supported`; known-cost profit labelled estimated and excluding non-attributable deposits.
* **Tests:** unknown gross, cut, deposit, cancellation, repeated failures.
* **Residual:** cancellation deposits follow the game rule assumed (lost); no cancellation in this backup.

### P0-46 PR 8 evidence guarantees — **Confirmed**
* **Code evidence:** `_decision_outcomes` read `exec_status` only; no conflict check; VENDOR / DE values without validation label; WAIT `not_applicable`.
* **Correction:** `decisionjournal.decision_conflicts` (the PR 8 coverage rules, applied to every decision) → `conflict`; ambiguous post link → conflict; `validation = operationally_unvalidated` for VENDOR / DE; WAIT / NONE `inferred`, interrupted → unknown.
* **Tests:** decision, execution, closure conflicts, incompatible execution, ambiguous link, unvalidated actions, interrupted WAIT.

### P1-47 Measurement semantics — **Confirmed**
* **Correction:** per-attempt vendor comparison, never summed; "historical ask of unresolved units" labelled, not inventory; scopes named; North Star proxy of 07 §2 restored first; journal dispositions with validation, vendor gold not added to AH figures; permutation reference (seeded, 2,000 shuffles), described as descriptive.
* **Residual:** distinct holdings behind relisted posts are not identifiable from posts alone.

## 16. Discovery questions (corrected real report)

1. **How much of the 76.53 g remains fully supported?** 73.47 g (369 posts with every unit resolved by unique evidence and every amount known). The 3.06 g difference comes from sales on posts that also have unresolved or ambiguous units. Unknown monetary components here: 2.14 g of deposits on unresolved units and 22 posts with unknown deposit; gross and cut are known for every sale.
2. **How much cost basis remains reliable, estimated or unknown?** Reliable (linked): 0. Estimated (FIFO): 0 units (the first report's 20 units used another character's lot). Unknown: 826 units, 92.26 g after cut.
3. **Concentration of known deposit losses after conservation:** unchanged by conservation on this backup (no reassignment occurs): top 5 items 52.4 %, items failed twice or more 80 %, gear 63.5 %.
4. **Full non-sales vs residual expiries:** 183 full, 1 residual.
5. **Negative outcomes linked independently to API auctions:** 125 of the reliable negative post outcomes have a unique heuristic API link; the API says expired 66, unknown 57, sold 2.
6. **Sensitivity to unresolved outcomes:** sell-through 74.8 % on resolved units, 67.1 %–77.3 % over the 126 unresolved units; deposits lost 15.73–17.87 g.
7. **Repeated gear relisting — what can and cannot be inferred:** 23 gear items were posted twice or more; 20 eventually sold, 3 never (one after 18 posts); their gross 34.36 g against 8.72 g deposits lost. Relisting is costly on a few items but most relisted gear sold. Not inferable: what a different first price, a vendor sale or a disenchant would have given (no counterfactual, missing vendor prices, unknown acquisition cost, DE unvalidated).
8. **Evidence needed to evaluate a stop-relisting policy:** journal decisions with confirmed executions on the same items (each relist as an opportunity linked to the previous one); vendor prices for every item (`game_items`); DE outcomes validated in game (J-15/16) and material prices at the time; the acquisition cost of gear; a pre-registered rule ("stop after n failures") evaluated in the point-in-time replay on equivalent opportunities, then a sized shadow comparison (roadmap PR 10). **Not introduced here.**

Contrary evidence kept: H5 (no attempt lost more deposit than the vendor value), H7 (most relisted gear sold), D-8 (API and own outcomes agree on 66 of 68 decided negatives).

## 17. What changed against the first version of this report

* `exact` no longer comes from equal id numbers (0 in both versions on this backup, now by design).
* Realized gold is computed from one reconciliation at a common cutoff, not from per-post horizon rows: the 76.53 g is unchanged on this backup, now labelled "AH contribution, known components", with 73.47 g fully supported and 2.14 g of unknown deposit reported apart.
* Cost basis: 20 units / −1.13 g estimated → **0 units**: the lot belonged to another character.
* Deposits returned come from the sale mails (same 10.12 g here).
* Proxy: 1.21 g net per logged-in hour → North Star proxy **0.35 g/h** (purchases included, 07 §2) first; 1.21 g/h kept as a labelled cohort proxy.
* Vendor comparison: "14 of 25 items, 10.14 g vs 19.51 g" (relisted units counted again) → per attempt only: 0 of 31 attempts lost a deposit as large as the vendor value.
* Independence reference: 0.50 → permutation 0.51 (95 % 0.47–0.55).
* Losses are gear: 91 % of losses in the top 5 items stays; the gear share is now measured (58 % of losses, 64 % of deposits).
* New: states, late imports, API links (183 unique, D-8), conservation and period-consistency checks, write-lock timing.

## 18. Final review of 14-12-2026 (merge conditions): answers per finding

Real copy v3: `pr9-real-copy-20261213-v3.json` (backup 20261213-130333; results hash `b7830c3982348d7c`, shuffled input orders identical, accounting deterministic, every period check equal, conservation ok). Code: `accounting.py`, `outcomes.py`, `addonjob.py`; methodology section 32 updated.

### P0-44b Cost basis alignment and identity — **Confirmed**
* **Horizon:** `cost_basis(..., horizon_h)` reports only the cohort's sales whose mail arrived by `min(cutoff, posted_at + h)`, the same units as `realized()`; every earlier sale still consumes its lots. New field `sold_units_reported`. Real copy: 826 = 826 at 24, 72 and 168 h (`cost_units_by_horizon.aligned`); on this backup every sale mail arrives within 24 h of its post, so the three horizons coincide.
* **Identity:** a character is (name, realm); `Name-Realm` in `my_buys` and the post's realm; the same name on two known realms is two characters; an unknown realm matches either.
* **Lots with no character:** never used by the clean first in first out and never called "another character"; reason `lot_character_unknown`. Real copy: 0 such lot units.
* **Vendor dispositions:** a journal VENDOR sale (operationally unvalidated, or conflicted) never consumes a lot cleanly: it holds the units (`vendor_units_holding_lots` by reason), and an auction sale that needs them gets `lot_possibly_used_by_vendor_sale`. Real copy: no confirmed VENDOR decision in this backup (0).
* **Unknown proceeds:** `estimated_profit` only on units with known proceeds; `units_proceeds_unknown` and `cost_of_units_proceeds_unknown` apart.
* **Tests:** shorter horizons (24/72/168 and a later period seeing the lot used), missing character, same name on another realm, unvalidated and conflicted vendor sales, unknown proceeds.
* **Real result:** unchanged: estimated 0 units; unknown 826 units (806 no purchase, 20 another character: a lot of another named character, not a missing one), 92.26 g after cut.

### P0-45b Fully supported and deposits — **Confirmed**
* **Fully supported** now also needs `pending_qty == 0` and `unresolved_qty == 0` and a known, consistent deposit.
* **Deposits:** returned = observed in the sale mail (`mail`) or proportional estimate; lost = derived from the original deposit (no mail states it); when returned + lost exceed the deposit the post is `contradictory`: all three parts are None and the post is counted apart (`posts_deposit_contradictory`, `deposits_paid_contradictory`, `failed_units_deposit_contradictory`), never clipped. New `realized.deposits` block. `deposit_lost_range_label`: "conditional on the known original deposits".
* **Tests:** pending units exclude a post; a contradictory deposit counted apart; observed vs proportional.
* **Real result:** 0 contradictory posts; returned 10.12 g, all observed in mails (0 proportional); lost 15.73 g (derived); range 15.73–17.87 g conditional on known deposits (22 posts with unknown deposit outside it). Fully supported unchanged: **369 posts, 73.47 g** (the 12 pending units were already on posts outside it).

### P0-48 API link validation — **Confirmed**
* **Universe:** `outcomes.api_links` is run on every post up to the cutoff (430), not the reliable sample; an auction is unique only when no other post lists it among its candidates (a post with several candidates counts for each).
* **Houses:** only houses seen in the character's mails whose faction matches the post's market and whose realm matches (when both known); a post of an unknown character or house stays `no_house`.
* **Binary sample:** only own outcomes with every unit resolved (sold = quantity, or 0 sold and expired + cancelled = quantity; nothing pending or unresolved); `unique_links_not_full_observations` counts the rest. Grade `heuristic_unique`. The API classifier is unchanged.
* **Tests:** a post listing two auctions makes another post's single candidate ambiguous; houses of another faction or realm excluded; unknown character `no_house`; partial excluded; disagreement record content.
* **Real result:** unique 183, ambiguous 88, none 118 (unchanged); confusion table: not_sold:expired 66, not_sold:sold 2, not_sold:unknown 57, sold:sold 51, sold:unknown 5, sold:expired 1; partial 1 now excluded.
* **Evidence records (`api_link.disagreements`):**
  1. Post Jhul 248694 (Waylaid Crate) ×1 at 114c, 8 h, posted 1796588003; expiry mail 1796616809 (expected end 1796616803, `expiry_time`, unique). API auction 482244347: first seen 1796593187, last seen 1796614126, gone by 1796617751, labelled `sold` with `cancel_signal = relist`. The API's own relist signal already marks it as not a genuine sale.
  2. Post Jhul 5216 "of Arcane Wrath" ×1 at 2.00 g, 8 h, posted 1796588010; expiry mail 1796616813 (expected end 1796616810). API auction 482246884: last seen 1796614126, gone by 1796617751, labelled `sold` (cancel_signal empty). It disappeared between two pictures that bracket its own expiry time: an expiry the API took for a sale.
  3. (sold:expired) Post Jhul 8193 ×1 at 1.17 g, 2 h, posted 1796883439; sale mail 1796884105. API auction 545577743 first and last seen 1796885173 (after the sale mail), gone by 1796892406, labelled `expired`: a stale API picture.
  Descriptive only: two candidate false sales out of 68 decided negatives, both ending inside the picture gap around their expiry time; no classifier change.

### §5 Times, clean datasets and the write check — **Confirmed**
* **Times:** report scopes give `evidence_event_cutoff` (posted / received by), `evidence_available_until` (latest import in the book), `evidence_available_by` (optional filter: only evidence imported by then) and `computed_at`. Real: event cutoff 1797162588, available until 1797159209, computed 1797267173.
* **Clean datasets:** `outcomes.clean_outcomes(conn, region, h)` returns the latest post and decision outcomes minus those of decisions conflicted now (also when found after a frozen row was written: `*_frozen` reasons); frozen rows are never rewritten. Real copy: 430 posts, 0 decisions, 0 excluded per horizon.
* **Write check:** `outcomes.guard` = inputs (posts, mails) + the journal fields used (now also opportunity units, dispatch, character, item, suffix, execution auction id) + stored version state (count, latest computation, version sum of the three outcome tables); `addonjob` compares it inside the write lock and re-plans when it differs. Real: guard equals the plan's, 0.17 s; plan 0.07 s, write lock 0.007 s.
* **Tests:** a conflict found after freezing excludes both outcomes without changing stored rows; a journal field change and a written version change the guard.

Tests: 819 app tests pass, ruff and mypy clean. Nothing here changes a price, a recommendation, a production page or anything in game; no correction is activated.
