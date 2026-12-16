# 25A — D1 safety change: the sale check stays a diagnostic

Phase 0, follow-up to PR 10F (report 25 §13.4 and §17). This is a separate, minimal change.

**Status:** version 2, after the final review of 16-12-2026 (§9). The review authorised the merge after its three corrections. **Merge is not deployment:** see §10.

**Objective.** An unsupported global correction factor must never silently change economic recommendations when the number of accepted joins reaches 30. This change contains a known risk. It does not introduce a newly calibrated factor.

## 1. The risk being contained

Before this change, `checks.sale_check` returned its factor whenever three conditions held:

- `SALE_CHECK_CORRECT` was on (the default);
- at least `SALE_CHECK_MIN` (30) auctions were checked;
- the app counted at least one sale among them.

`analysis.market_v2` then multiplied the demand of the market by that factor, and everything derived from the demand followed: velocity, days of supply, the demand series of the sell-time model, chances, prices and the export.

On the real backup the factor is dormant today. Only 3 posts pass the PR 4 identity rule. Report 25 established why it must not wake up by itself:

- it counts accepted id joins, not confirmed identities;
- its denominator is not the statistics' own;
- it depends on the label rules;
- no evidence supports a non-neutral global value.

## 2. Design

| Element | Before | After |
|---|---|---|
| Calculation | `checks.sale_check` | `checks.sale_check_diagnostic`: the same rows (guess → truth), always computed |
| Applied factor | the clamped ratio when the 3 conditions held, else none | `checks.D1_APPLIED` = 1, at any count. A constant, not a setting |
| `checks.sale_check` | returned the factor to apply | records the diagnostic and returns `D1_APPLIED` |
| Setting "Sale check: correct the demand" | on by default | **removed**. A saved value is ignored (`tuning.clean` keeps known keys only) |
| Setting "Sale check: auctions needed" (`sale_check_min`) | threshold of the correction | threshold from which a candidate is shown, never applied |
| Recorded values | total row: right share, factor (`value2`), true / counted sales | the same columns plus the detail: `n`, `true_sold`, `counted_sold`, `raw`, `candidate`, `applied`, `minimum`, `limits`, `status`, `why` |
| Checks of the method page | "factor (used / not used)" | "factor (diagnostic, not applied)", with a "Not applied" paragraph |
| Reconfigure plan (sale check) | proposed switching the correction on, and undercut, expiry clock, hidden flow and sell target changes | informational only: observations, no setting proposed (§9.1) |
| Reconfigure plan (hidden flow) | proposed switching D4 on when the sale check factor was above 1 | informational only; D1 is not used as evidence (§9.1) |
| D4 hidden flow | off by default, setting | **unchanged** |
| Offline 10F scenarios | historical D1 through `checks.sale_check` | `demandfactors.legacy_sale_check`: the old rule, offline only, used by FH and the reproduction |

**The diagnostic and the applied multiplier are separate in the code.** `sale_check_diagnostic` returns the diagnostic; `sale_check` returns what is applied. The UI shows the candidate and states that it is not applied.

**Statuses** (`checks.D1_STATUSES`; the total row's detail also gives the reason):

| Status | When | `raw` | `candidate` |
|---|---|---|---|
| `unavailable` | no market house, or the evidence could not be read (missing table) | none | none |
| `no_observations` | no checked auction | none | none |
| `below_minimum` | 1 to 29 checked auctions | the ratio, when the app counted a sale | none |
| `no_counted_sales` | 30 or more, but the app counted no sale (zero denominator) | none | none |
| `diagnostic_only` | 30 or more, with a ratio | true / counted | the ratio clamped to [0.5, 2] |

`applied` is 1 in every row.

## 3. Diagnostic examples (real backup 20261213-130333, throwaway migrated copy)

**Current rule (PR 4 sure ids):**

```
n 3, true_sold 1, counted_sold 1, raw 1.0, candidate none, applied 1.0, status below_minimum
```

**Historical identity** (every recorded id, offline, as the stored run used):

```
n 189, true_sold 60, counted_sold 45, raw 1.3333, candidate 1.3333, applied 1.0, status diagnostic_only
```

The historical factor is still reproduced by the diagnostic (1.3333 from 60 / 45 on 189 auctions). It is no longer applied.

## 4. Effect on current production (expectations challenged)

**Expectation 1: neutralisation does not change the current dormant baseline. Confirmed.** The production statistics run (7B engine, full rebuild, scenario S0r, production settings, no factor patch) was run on the real backup twice in parallel: once with main (b42f4e2) and once with this change.

- Statistics: 109,334 rows on each side, none only on one side, **0 different**.
- Export: 54,436 entries on each side, **0 different**.
- The only difference in the recorded effective settings is the removed `sale_check_correct`.
- Main's run is also identical to the 10E S0r run (109,334 of 109,334 rows).

So the change modifies **no current recommendation**. The difference it prevents exists only once the check reaches 30 accepted joins.

**Expectation 2: the historical factor can still be reproduced diagnostically. Confirmed.** §3 above. Offline scenarios FH and the 10F reproduction use `demandfactors.legacy_sale_check`, tested to return 60 / 45.

**Expectation 3: the factor can no longer silently reactivate. Confirmed by tests**, at 0, 29, 30 and 31 checked auctions, with candidates below 1, above 1 and clamped, and with an old saved setting switching the correction on. The integration test is the frozen PR 10B story with 31 checked auctions and a candidate of 2:

- statistics and export equal the previous main's golden digests;
- under the legacy rule the same story's statistics change.

**Expectation 4: no unrelated consumer or correction changes. Confirmed with one exception.** The golden equivalence test (frozen story against main fd7a9a2) is identical for every table but `kpi_checks`. There the sale check's total rows carry the new detail; written in the old format, `kpi_checks` matches too.

The exception is the Checks page and the Reconfigure plans of the sale check and the hidden flow. Their texts change, and they propose no setting any more (§9.1).

**Not changed:** the label classifier, the unknown weights, D4's calculation and settings, and every other model.

## 5. Migration, recompute and stored statistics

- **No database migration.** The schema and `SCHEMA_VERSION` are unchanged. The diagnostic lives in the `detail` JSON of the existing total row. A restart reads it back unchanged (tested).
- **Stored diagnostic rows.** The next statistics run rewrites them in the new format. An old-format row is still read correctly by the Checks page, as "not applied".
- **Stored statistics.** The live statistics may still carry × 1.333 from the run before PR 4 (report 25 §2.1). The next recompute drops it, with or without this change, because the current rule already leaves only 3 posts. This change does not add or remove anything there.
- **Export.** Follows the statistics. No change today (§4).
- **Unavailable evidence.** If the check cannot read its evidence (a missing or unreadable `my_posts`, `my_auction_results` or `auctions` table), it writes a total row with status `unavailable`, replacing the previous run's rows. Version 1 could report such a failure as an empty sample (§9.3). Nothing is applied either way.

## 6. Rollback

Revert the PR's commit.

- There is no migration to undo.
- Old code reads the new total rows: `value2` is the candidate, `None` below 30. The old Checks page then shows "Only n checked auctions".
- After a rollback, the old setting "Sale check: correct the demand" comes back with its default (on). **Reverting this PR restores the historical automatic-activation risk**: the factor would again switch itself on at the 30th accepted join.

## 7. Tests

`tests/test_d1_safety.py` (24 tests in version 2; the list below is version 1, §9 adds the rest):

- 0, 29, 30 and 31 accepted observations (status, raw, candidate, applied);
- zero counted-sales denominator;
- candidates below 1 and above 1, and clamped at both limits;
- diagnostic failure (missing table), no market house, no `kpi_checks` table;
- no setting reaches the applied factor;
- old saved settings (`sale_check_correct` on, a low minimum) ignored;
- schema unchanged, restart reads the diagnostic back;
- old-format stored rows read as not applied;
- D4 defaults unchanged;
- historical factor reproducible offline;
- recompute and export with a candidate of 2 equal the golden main (and differ under the legacy rule).

Updated:

- `tests/test_flag_off_equivalence.py`: dormant baseline equivalence with the previous main, the sale check detail aside;
- `tests/test_reconfigure.py`: the correction is never proposed;
- `tests/test_demandfactors.py`: legacy rule in the historical factor mode.

## 8. Residual limitations

- The real-copy equivalence covers one backup where D1 is dormant. On a database where the check already applies a factor, this change would alter the statistics. That difference is the purpose of the change.
- The Reconfigure plans no longer propose settings from D1 or D4 (§9.1). Which advice is scientifically supported, and what evidence a parameter change needs, belongs to 10G Track A.
- The verdict rules of the Checks page are unchanged (for example `hidden_high`, which still names the sale check). They label the tile; they change no setting.

## 9. Final review of 16-12-2026 (version 2)

The review approved the neutralisation architecture and kept every finding of §4. Three localised corrections follow.

### 9.1 P0-83 — Contain unsupported Reconfigure advice: **Confirmed**

**Finding.** Version 1 removed only the proposal to switch the correction on. The sale check plan still proposed `undercut` and `expiry_clock` changes (high factor or relist / expiry disagreements) and `undercut`, `hidden_flow` off and `sell_target` +5 points (low factor). The hidden-flow plan proposed switching D4 on when the sale check factor was above 1. Report 25 established that D1 cannot identify hidden sales and that D4's sold share is not identified.

**Correction** (`reconfigure._sale_check`, `_hidden_flow`):

- **Sale check plan: informational only.** It keeps the problem text (high or low factor), the explanation and the observations: real sales taken for cancellations, real sales taken for expiries, counted sales that were not sales. It proposes no setting. Its caution says these are issues to investigate, not validated corrections.
- **Hidden-flow plan.** It explains that the listings are inventory observations, not identified sales, that the scans are irregular, and that the sale check cannot confirm hidden sales. D1 is no longer used as evidence. It proposes no setting, and the D4 setting is left as it is.
- D4's calculation and settings are unchanged. The unused `UNDERCUT_STEP` constant is removed.

**Tests** (`tests/test_reconfigure.py`):

- high and low D1 with relist, expiry and phantom disagreements: no change, every observation listed;
- near-neutral D1: no plan;
- every combination of factor (high, low, neutral, none), disagreement and settings (defaults or changed): no `undercut`, `expiry_clock`, `hidden_flow`, `sell_target` or `sale_check_min` change;
- old diagnostic rows: informational plan, read as "applied then unknown";
- hidden-flow plan with D1 high, low or none, with D4 off or on: no change and no D1 evidence.

### 9.2 P1-84 — Historical and offline applied-factor provenance: **Confirmed**

**Finding.** Version 1 recorded `applied: 1.0` in every diagnostic it wrote. That includes the offline FH scenario, which really multiplies the demand by 1.333 (or 2 in the test). A row written before the change has no policy, and version 1's Checks page read it as "not applied", which says nothing true about the statistics computed when it was written.

**Correction:**

- **Production rows** record `application_policy: "neutral"` and `applied: 1` (`checks.D1_POLICY`).
- **Offline rows record what the scenario really applies:**
  - `legacy_sale_check` rewrites its total row with `applied` = the clamped candidate (1 below the minimum) and policy `offline_legacy`;
  - the weighted mode records its factor with policy `offline_weighted`;
  - the off mode records 1 with policy `offline_off`.
- `factor_mode` records `d1_applied` (the offline policy) apart from `production_D1_APPLIED`.
- **Rows without a policy** (written before the change) are shown as "recorded before the D1 safety change: applied then unknown, not applied now". Unknown stays unknown.
- **Historical manifests** and content hashes (10E S0r, the 10F runs) are not rewritten. Old runs remain readable with their own code trees.

**Tests:**

- FH records 60 / 45 as applied with policy `offline_legacy`, and 1 below the minimum;
- off records 1 with `offline_off`;
- weighted records its clamped factor;
- production then records `neutral` / 1 on the same evidence;
- old rows read as unknown;
- the pinned historical hashes are unchanged.

### 9.3 P1-85 — Unavailable evidence is not an empty sample: **Confirmed**

**Finding.**

- `_post_rows` caught `OperationalError` on the per-post query and returned an empty list, which read as `no_observations`.
- `sellresults.load` reads a missing `my_posts` or `my_auction_results` table as empty, so a missing table also gave an empty sample.

**Correction.** `_post_rows` first reads each evidence table (`checks.EVIDENCE_TABLES`) and lets a failure propagate. `sale_check_diagnostic` turns any failure into status `unavailable`, with applied 1. The unavailable row replaces the previous diagnostic, so a stale one is never shown as current.

**Tests** on a real `HistoryDB`:

- empty tables give `no_observations`;
- dropping each of the three tables gives `unavailable`, replaces an earlier diagnostic row (40 cases, factor 1.5), shows "could not read" on the Checks page, and applies 1.

### 9.4 Focused equivalence repeated

The production statistics run (S0r, full rebuild) was repeated with version 2's code on the real backup and compared with main's run (b42f4e2): **identical**. Statistics 109,334 rows and export 54,436 entries on each side, none only on one side, 0 different; the only effective-settings difference is the removed `sale_check_correct`.

The golden flag-off test and the recompute/export integration test (candidate 2 not reaching statistics or export) pass unchanged. Tests: 1062 passed; ruff and mypy clean.

**Expected discoveries, challenged:**

- **D1 cannot influence demand directly.** Confirmed: the applied factor is a constant, and the integration test shows a candidate of 2 does not reach statistics or export.
- **D1 cannot encourage unsupported parameter changes through Reconfigure.** Confirmed for the two D1 / D4 plans. Other plans (backtest, promised, grades) are not D1-based and are unchanged.
- **Historical and offline diagnostics remain truthful.** Confirmed: offline rows carry their real applied factor, and old rows read as unknown.
- **No unrelated statistics, settings or exports change.** Confirmed on the real backup (§9.4) and the golden story. The only setting change is the removed `sale_check_correct`.
- **Missing evidence is reported accurately.** Confirmed: each of the three tables tested.

## 10. Deployment acceptance (separate from merge)

Installing the new code does not by itself make stored statistics or published exports neutral. Only the next successful recompute and export do.

**Before deployment:**

1. Verify the current effective D1 and D4 settings. In the installed version: "Sale check: correct the demand" (expected on), "Add the demand the hourly downloads miss" (expected off).
2. Take a backup and verify it (the app's backup with its integrity check) before installing.

**After deployment and a successful statistics recompute:**

1. Checks of the method > Sale check: the factor reads "diagnostic, not applied", or the "Only n checked auctions" text. The applied D1 multiplier is 1.
2. The current diagnostic is recorded with its status and count (3 auctions, below minimum, on the 13-12 data).
3. The hidden flow setting is unchanged (off), and its tile shows the same kind of values.
4. Statistics and export finish without error (data light green).
5. No unexpected recommendation change. Compared with the last export before deployment, prices and chances change only as much as an ordinary recompute changes them. The stored statistics may still carry × 1.333 from before PR 4 (report 25 §2.1); that drops at this recompute with or without this change.
6. Price Broker loads the new export (its chat line on load shows the new data time).

**Reverting this PR restores the historical automatic-activation risk.**
