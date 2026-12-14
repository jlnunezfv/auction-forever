# 16 — PR 7 Point-in-Time Backtesting: design, leakage rules, baseline and first correction

Scope: roadmap 10 §PR 7 and 04 §8.2, with the priorities the user set on 14-12-2026:

1. deterministic reproducibility;
2. no look-ahead bias or data leakage;
3. truncation invariance;
4. the context that was really available at each decision;
5. the reappearing-auctions correction behind a flag that is off by default;
6. policies compared on equivalent opportunities;
7. traceability of data, configuration, code and results;
8. observed, inferred and simulated results kept apart.

- **Built:** `downloader/auction_forever/pitbacktest.py` (offline command-line tool), `downloader/tests/test_pitbacktest.py` (15 tests) and the golden file `downloader/tests/data/pit_golden_results.json`.
- **No production change.** The tool only reads a backup. It writes nothing to the app's databases and adds no setting. It changes no price, rule, model or addon. It declares no policy better (04 §4.6).
- **Not built here** (see §9): corrections 2–6 of 04 §8.1, re-running the item statistics under a correction (04 §8.2 step 4), and gear simulation.

## 1. How to run it

```
cd downloader
python -m auction_forever.pitbacktest "<data>/backups" 20261213-130333 --now 1797161449 --days 14 --out report.json
```

- The tool opens the three files of the backup (`history-`, `stats-`, `addon-<stamp>.db`) with `dataquality.open_backup`, immutable and read-only. It refuses a backup that still has a `-wal` file.
- It prints the SHA-256 of the results.
- The same backup, `now`, `--days` and code commit always give the same results and the same hash (§6).

## 2. The unit: an opportunity

An opportunity is one of your own posts (`my_posts`) made in `[now − days, now)` whose observed result is complete at `now`, meaning every unit came back by mail as sold or expired.

- Mails received after `now` are not read.
- A post with units still listed or waiting for mail is counted as `incomplete` and left out.
- A post with a cancelled unit is counted as `cancelled` and left out (censored, A3-37).
- Every policy is priced on the same opportunities.
- The pairing of posts and mails is the app's own (`sellresults.pair` / `account`). §7 checks this reproduces the Selling results.

## 3. Policies

| Policy | Price | Source, in order |
|---|---|---|
| `observed` | the price you posted | the post |
| `champion` | cheapest other auction − 1 copper (the minimum valid decrement, 04 §4.6) | the Price Broker search on screen at the click (`lowest`, only when that search had answered, `ah_state = done`); else the API order book of the newest snapshot at or before the post; else no decision (`no_book` / `empty_book`) |
| `app_rec` | the app's recommended price | the newest daily statistics picture with `available_at <= t` (`kpi_snapshots`, PR 5); else no decision (`no_snapshot`) |

None of these is tuned or optimised here.

## 4. Point in time: what a decision may read

A decision at time `t` reads only these four things.

1. **The post's own fields**, which the addon wrote at `t`: price, units, listing time, deposit, `lowest`, `ah_state`.
2. **The order book**, for each house of the market, at `S` = the newest snapshot with `taken_at <= t`:
   - only auctions with `first_seen <= S` and `last_seen >= S`;
   - counted by `start_quantity`, because `quantity` holds the units left at the *last* sighting, which is known only later;
   - only the cheapest price is used.
3. **`kpi_snapshots`** rows with `available_at <= t`, from runs with status published.
4. **The market's houses** (`houses`, `snapshots`).

A decision never reads these columns, which are filled or changed after the auction ends:

- `ended_at`;
- `outcome`;
- `sold_quantity`;
- `quantity`;
- `cancel_signal` / `cancel_ref`;
- `p_sold`.

Outcomes may read final labels, but only those known by `now`: mails are capped at `now`, and sales are read only inside the post's listing window.

## 5. Truncation invariance and the leakage tests

`truncate(conn, T)` rebuilds a **writable copy** of the database as it was at `T`:

- removes snapshots taken after `T`;
- removes auctions first seen after `T`;
- removes posts and mails after `T`;
- removes statistics pictures that became available after `T`;
- on the remaining auctions, undoes what was learnt after `T`:
  - end, outcome, signals, `p_sold` and sold units are cleared;
  - `last_seen` is moved back to the newest snapshot at or before `T`.

`decisions_at(conn, since, T)` gives every policy's decision for the posts made at or before `T`, whatever their outcome.

| Test | What it proves |
|---|---|
| `test_truncation_invariance` (T = 30 min, 2.5 h, 20 h after the first post, and `now`) | the decisions on the truncated copy equal those on the full database |
| `test_the_invariance_test_catches_a_leak` | negative control: a policy that reads the statistics picture regardless of when it was published gives different decisions on the truncated copy, so the test can fail |
| `test_future_fields_change_no_decision` | end, outcome, units left, `p_sold`, sold units and cancel signals rewritten to nonsense: no decision moves. This also covers `quantity`, which truncation cannot restore |
| `test_decisions_read_only_what_was_available_at_the_post` | a picture published one hour after the post is not used; the older one is |
| `test_the_api_book_ignores_later_listings_and_later_sales` | an auction first seen after the snapshot is not in the book; units are counted as first listed |
| `test_mails_after_now_are_not_read` | a mail received after `now` does not complete a post |

## 6. Reproducibility and traceability

The report header holds:

| Field | What it is |
|---|---|
| `report_version` | version of the report format |
| `region`, `now`, `days`, `since` | the inputs of the replay |
| `source` | the backup stamp |
| `app_version` | the app version |
| `code_commit` | `git rev-parse HEAD`, or `AF_CODE_COMMIT` |
| `settings_hash` | settings of the process that ran the replay |
| `backup_settings_sha256` | the `settings-<stamp>.json` saved with the backup |
| `policies`, `corrections` | what was replayed |
| `production_unchanged: true` | the replay changed nothing in the app |
| `database` | a fingerprint: schema version, row counts, newest snapshot, data after `now`, and a SHA-256 of every own post and mail (the yardstick, sorted whole rows, so it is the same on any schema version and row order) |

The results are hashed over canonical JSON (sorted keys, fixed separators), with no clocks and no unordered sets. The bootstrap uses a fixed seed (`SEED = 20261214`, 1,000 draws).

Determinism tests:

- the same report twice is byte-identical;
- a copy of the database gives the same results hash and fingerprint.

The golden-file test pins every number of the fixture's results. Run ids are normalised so that the test does not depend on the settings hash. Regenerate the golden file with `AF_UPDATE_GOLDEN=1` only on purpose.

## 7. Baseline S0 and corrections, kept apart

- **S0** runs with every correction flag off. It is the reproducible baseline.
- **S1** turns on `reappear` alone, and its difference from S0 is reported (`corrections["S1 reappear"]`):
  - outcomes changed, per policy;
  - net change;
  - simulator agreement before and after.
- Later corrections add S2, S3… in the order of 04 §8.1, each compared with S0. When there is more than one, cumulative runs and leave-one-out runs are added.

**S0 reproduces today's numbers.** `results.todays_numbers` compares S0's observed result of every opportunity with the app's own Selling results (`sellresults.load`) for the same post: units sold and net. `test_the_baseline_reproduces_the_apps_selling_results` checks this on the fixture.

**The `reappear` flag (A2-01).** With the flag on:

- an auction seen again at or after its end (`last_seen >= ended_at`) is not a sale;
- no sale counts more units than were listed (`min(sold_quantity, start_quantity)`).

It affects only simulated outcomes. Decisions, observed results and the app's statistics do not change.

The flag is a parameter of the replay only: it is **not** a setting in `tuning.py`. 04 §8.2 step 2 proposed one, but a production flag belongs to the PR 10 change that would propose switching it on. Adding it now would put dead code into production.

## 8. Evidence levels

| Level | Meaning |
|---|---|
| `observed` | the policy's price is the posted price, within the Selling-results tolerance (0.2 %): the mailbox result (L1) |
| `simulated` | another price, commodities only. The pricing-redesign rule: the whole stack sells within the post's listing time when at least its units were bought by others at a higher unit price in `(t, t + listing time]`; otherwise nothing sells and the deposit is lost. Net = sold × price × (1 − cut) − deposit × unsold / units |
| `not_simulated` | gear (no rule; 04 §4.6), or no listing time |
| `no_decision` | the policy had no price (no book, no statistics picture) |
| `inferred` | the simulator applied to the posted price (`inferred_sold`), reported against the observed result (`simulator_vs_observed`) |

The summary gives three views:

- **per policy and level:** counts, net, units;
- **equivalent opportunities:**
  - `equivalent`: only the opportunities where every policy is observed or simulated;
  - `pairs`: each policy against the champion, on the opportunities where both are;
  - in both, the number of simulated outcomes behind the totals, and the mean paired difference per opportunity with an item-cluster bootstrap 95 % interval;
- **a fixed note:** simulated outcomes are counterfactual estimates, and no policy is declared better from them (04 §4.6).

## 9. Limitations

- **No ingest time is stored.** "Newest snapshot at or before `t`" uses the data time (`taken_at`), so the book is optimistic by the API delay (about 3 minutes, see ingame-timing-lag). Three quarters of the champion decisions (273 of 364) use the search on screen instead.
- **The API book includes your own auctions**, because the seller is not in the API. The search on screen excludes them.
- **No per-snapshot membership** is stored: a reappearing auction is counted in the book of a snapshot where it was briefly missing.
- **`kpi_snapshots` exist only from 13-12-2026 (PR 5).** Older backups give `app_rec` no decision. The policy becomes comparable as pictures accumulate.
- **Gear is not simulated.** Unsold stock is valued at 0: no relist value and no holding cost.
- **The simulator is a rule, not a model.** It agreed 84 % with your own commodity posts (§10). Its errors go both ways.
- **Not built:**
  - corrections 2–6 of 04 §8.1. Step 2 (duplicates and reconciliation of the truth set) and step 3 depend on the unified pairing of PR 9, and steps 4–6 change the item statistics;
  - the re-run of the statistics under a correction (04 §8.2 step 4). It needs the sandbox recompute per scenario, about 3 × 200 s per correction on the device.

  Each will be added as a flag of this tool with its own S-run when asked.
- **The truncation test runs on the fixture.** A truncated copy of the 3 GB real backup does not fit the device's 180 s limit per call. The real-data run below checks determinism and S0 against the Selling results.

## 10. First run on real data (backup 20261213-130333, schema 20)

Run on the device:

- `now` = 13-12-2026 11:30:49 UTC (the newest snapshot of the backup), 14 days, code commit `d82aac0`.
- Report: `/mnt/project-files/phase0/pr7/pit-report-real-20261213.json`.
- The device's VM reads the backup over a network folder at about 2.5 s per item. The run therefore used an extract of the backup holding:
  - every table the replay reads, whole;
  - the auctions of house 114 for the 165 items of the opportunities, whole: 2,223,431 rows.

  The extract was built in nine read-only calls. The app on your PC has no such limit and can read the backup directly.

The replay took 71 s. The same results hash `fd23429b…` came out on two runs.

| | |
|---|---|
| Own posts in the window | 430 |
| Incomplete at `now` (left out) | 37 |
| With a cancelled unit (left out) | 0 |
| Opportunities | 393 (168 commodity posts with a listing time) |
| **S0 vs the app's Selling results** | **393 of 393 identical** (units sold and net); net 774,685 c in both |
| Champion decision source | search on screen 273, API book 91, no other auction in the book 29 |
| `app_rec` | no decision on all 393: this backup predates `kpi_snapshots` |
| Champion outcome | observed 194 (the champion price *is* the posted price: you posted at cheapest − 1 c), simulated 75, not simulated 95 (gear), no decision 29 |
| Observed vs champion, 269 opportunities on 124 items | observed 603,258 c, champion 600,968.6 c (75 of them simulated); mean paired difference +8.5 c per opportunity, 95 % interval −64.3 to +85.8 c. **No difference can be read; none is declared** |
| Simulator vs observed (168 commodity posts) | 141 agree (84.0 %): 101 sold/sold, 40 unsold/unsold, 19 said unsold but sold, 8 said sold but did not |
| A2-01 rows ended in the window (items of the opportunities) | 4,027, all labelled sold; 92 sold more units than listed |
| **S1 `reappear` vs S0** | removes 5,618 of 420,029 units (1.3 %) of others' sales, in 9 of the 168 sale windows. **0 outcomes changed, net change 0**, simulator agreement unchanged (84.0 %). In these windows the units sold above the price were far more than the stack, with or without the phantom sales |

Reading: on your own posts of 29-11 to 13-12, the reappear correction does not move any replayed outcome. Its effect on the item statistics (demand, chances; 04 §8.2 step 4) is a separate question that this replay does not answer yet.

## 11. Acceptance (roadmap 10 §PR 7)

| Criterion | Status |
|---|---|
| Invariance test passes | **Pass** on the fixture (4 cut times + negative control); not run on the real backup (§9) |
| Report reproducible from (backup stamp, `now`, commit) | **Pass**: same hash twice on real data; header records all three |
| S0 reproduces today's numbers exactly | **Pass**: 393/393 posts identical to the Selling results |
| Leakage tests (A3-45) | **Pass** (§5) |
| Golden-file test on a fixture DB | **Pass** |
| Flags for each correction of 04 §8.1, default off | **Partial**: step 1 (`reappear`) built; steps 2–6 not built (§9) |
| Rollback | revert; nothing in production reads this module |

## 12. In-game validations still open (not affected by this PR)

- B-05;
- a Blizzard-tab purchase while another purchase is pending;
- PR 99 diagnostics in the client;
- J-06, J-09 (deferred by the user), J-10;
- full backup restore.

Decision Journal operational acceptance runs until 20-12-2026 18:38.
