# 25A — D1 safety change: the sale check stays a diagnostic

Phase 0, follow-up to PR 10F (report 25 §13.4 and §17). This is a separate, minimal change. It must not be merged or deployed before independent review and explicit approval.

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
| Reconfigure plan | proposed switching the correction on | never proposes it; one step says the factor is a diagnostic |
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

The exception is the Checks page and the Reconfigure plan. Their D1 texts change, and the plan no longer proposes the correction.

**Not changed:**

- the label classifier, the unknown weights, D4 and every other model;
- the plan's other D1-based suggestions (undercut, expiry clock, hidden flow) are untouched. They are advice shown to you, not automatic changes.

## 5. Migration, recompute and stored statistics

- **No database migration.** The schema and `SCHEMA_VERSION` are unchanged. The diagnostic lives in the `detail` JSON of the existing total row. A restart reads it back unchanged (tested).
- **Stored diagnostic rows.** The next statistics run rewrites them in the new format. An old-format row is still read correctly by the Checks page, as "not applied".
- **Stored statistics.** The live statistics may still carry × 1.333 from the run before PR 4 (report 25 §2.1). The next recompute drops it, with or without this change, because the current rule already leaves only 3 posts. This change does not add or remove anything there.
- **Export.** Follows the statistics. No change today (§4).
- **Unavailable evidence.** If the check cannot read its evidence, it now writes a total row with status `unavailable` instead of leaving the previous run's rows. Nothing is applied either way.

## 6. Rollback

Revert the PR's commit.

- There is no migration to undo.
- Old code reads the new total rows: `value2` is the candidate, `None` below 30. The old Checks page then shows "Only n checked auctions".
- After a rollback, the old setting "Sale check: correct the demand" comes back with its default (on). The risk this change contains would then be back too.

## 7. Tests

`tests/test_d1_safety.py` (17 tests):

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
- The Reconfigure plan still uses the D1 diagnostic as a hint for other settings (undercut, expiry clock, hidden flow). Reviewing that advice belongs with 10G's Track A, not here.
