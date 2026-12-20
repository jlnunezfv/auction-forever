# Second review: claude/integrity-b2a-intent-counters (fixes in 3b0f664)

**Verdict: APPROVE WITH REMARKS.** One new P1 should be fixed in this PR; it is a one-line change on each side. The rest are P2s that can be follow-ups.

Every P0 and P1 of the first review is fixed. I reran the old reproductions against 3b0f664, and the P0 and P1 ones now pass. Two old reproductions still fail:
- One is P2-1, which is only partly fixed (the game's behaviour decides the rest).
- The other is P1-3. It fails only because that old script sends no `added`, and the app always sends `added` for list entries. A version that sends `added` passes.

The lock is unchanged: `Buy.AUTO_FLIPS_LOCKED = true` and `autoflip_lock.LOCKED = True`. 3b0f664 adds no new purchase path.

This review was read-only. Nothing in /home/user/wt/b2a was edited, committed or pushed.

## Tests (at 3b0f664)

| Suite | Result |
|---|---|
| Addon `python -m unittest discover -s .` | 799 tests OK (2 expected failures) |
| App `tests/test_autospend_b2a.py` | 25 passed |
| App full suite | 1710 passed (2 min 34 s) |
| `ruff check auction_forever tests run.py` | All checks passed |
| `mypy` | no issues (61 files) |
| Old reproductions `/tmp/b2a_review/test_repro*.py` | 7 of 9 pass. The 2 failures are explained in the table below. |
| New reproductions `/tmp/b2a_review2/test_repro_new.py` | 1 pass (adapted P1-3). 2 fail: these are the new N1 and N3. |

Run the new reproductions from `addon/tests`: `python /tmp/b2a_review2/test_repro_new.py`.

## Earlier findings

| # | Status | Evidence |
|---|---|---|
| P0-1: id reused after a SavedVariables restore | **Fixed** | `Intent.SeqFloor` (Intent.lua:127) runs at Load and in `Buy.Open`. It raises the counter to at least the highest acknowledged id and the highest id in `autoSpend.buys`. `AutoSpent` keys each purchase by `id@at` and keeps the higher total. The app counts the same id with another `sent_at` or `auto` as a conflict (ownresults.py:503-516). Repro `test_seq_rollback_reuses_ids` passes: the new id is `:2`, and the third ask is refused. The new tests cover the restore case and the same id at two times. |
| P0-2: incident threshold was a share of the character's gold | **Fixed** | The threshold is now a flat `GAP_MIN` (1g), and incidents are recorded only on the authorised installation with a cap above 0. Repro 3 passes: a 500g drop on a character with 500,000g opens an incident. |
| P1-1: carried units lost after a second expiry | **Fixed** | `carriedBuy` is kept and `Close` falls back to it. The repro passes, and so does the new test of two expiries. |
| P1-2: migrated intents forgot their count at expiry | **Fixed** | `Migrate` now sets `lastBuy`, and a count with no `lastBuy` is carried. The repro passes. Edge case: see N3. |
| P1-3: re-adding an entry from before B2a | **Fixed** | Readd is detected when `e.added > rec.added`. The old repro still fails because it sends no `added`. The app always exports `added` for list entries (broker_export.py:624), and an adapted repro with `added` passes (remaining = 100). |
| P1-4: log pause never lifted | **Fixed** | `Intent.Pressure()` now runs at Load and live in `AutoSpendBlocked`. The repro passes. |
| P1-5: no confirmation for a higher cap | **Fixed** | `capacity_raised` is now called in the Settings save path (page_settings.py:1171) with a before/after Yes/No dialog. `note_settings` treats a missing value as `0\|24`, so the first change is audited. The GUI path itself has no automated test. Changing the window is deliberately not confirmed: see N5. |
| P1-6: app sent `qty * unit` instead of the real total | **Fixed** | `my_buys.total` is imported and sent, and the addon counts the higher of the app's and its own total. Migration caveat: see N2. |
| P2-1: requote after Confirm | **Partly fixed** | `buyOpen.total` now follows a higher requote, and `reserve = max(total, expected)`. A requote above `expected` in the `buying` state still only asks `Buy:Cancel()`. If the game completes the purchase anyway, the old repro still reaches 20.9999g spent against a 20g cap. Whether that can happen depends on the game. Document the assumption, or test it in the game. |
| P2-2: `AUCTION_HOUSE_SHOW_ERROR` gave units to the wrong intent | **Fixed** | It now uses `GiveBack(p)`. |
| P2-3: days of missing data counted as gone | **Fixed, with a residual** | Expiry now counts from `absentFrom`, the first valid load without the flip. Days with no valid data that fall between two valid loads without the flip are still counted. |
| P2-4: `CARRY_DAYS = 30` | **Open** | This is a product-owner question and was not changed. |
| P2-5: an older Data.lua could reopen a closed id at 0 | **Fixed** | `intentClosed` now keeps closed ids. It grows without bound, but only by one small entry per removed list entry. |
| P2-6: app conflicts | **Fixed** | Conflicts can be cleared with a confirmed, audited "checked" action. The list is no longer cut at 50. Duplicates within one import batch are now detected. New edge case: see N4. |
| P2-7: incident acknowledgement race | **Fixed** | `inc.last` is set, and the acknowledgement must be at least `last` on both sides. The incident's end is still measured from `at`: see N1. |
| P2-8: app kept saying "paused" | **Fixed** | `incident()["over"]` drives the summary and the button. It is also anchored at `at` (N1), and it uses the current `window_h()` rather than the addon's "longer window until it has passed" rule. |
| P2-9: `MoneyGap` ran on every `PLAYER_ENTERING_WORLD` | **Fixed** | It now runs only on the first call of the session. `buyOpen.character` is stored and checked. |
| P2-10: rows from another region never acknowledged | **Open** | Not addressed. |
| P2-11: app downgrade | **Open** | Not documented, and the index name was not kept. |
| P2-12: dead `exclude` parameter | **Fixed** | Confirm no longer passes it, and the comments are updated. |
| P2-13: overclaiming text | **Fixed** | The tooltip, the Settings help and methodology now say that a copied WTF folder has the same installation id. |
| P2-14: `install_change` audit used the cached "before" | **Fixed** | The audit's "before" is read by a subquery that runs before the DELETE in the same statement list, which is correct. The no-op check `install == before` and the dialog text still use the GUI's cached value. That is harmless: nothing is written. |
| P2-15: unused `buyMigratedSeq` | **Fixed** | It is no longer written. |

## New findings

### P1

**N1: An incident ends one window after its first gap, so a later gap's amount stops being reserved too early.** **[reproduced]**

**Where:**
- `addon/PriceBrokerForever/Intent.lua:478` (`IncidentOver`: `now >= inc.at + WindowSeconds`)
- `downloader/auction_forever/autospend.py:315` (`"over": now >= at + window_h()*3600`)

**Scenario:** The window is 24 h.
1. At t0, a login finds a 10g gap and opens an incident.
2. At t0+23h, another crash loses an automatic purchase of 5g. At the next login `MoneyGap` adds 5g to the open incident and sets `last`.
3. At t0+24h the whole incident is over. The 5g gap stops reserving after about 1 h instead of 24 h, so the next automatic purchases may spend that 5g again within the window.

Repro: `test_second_gap_expires_with_the_first`. At t0+25h, `OpenIncident()` returns nil and spent = 0.

3b0f664 made the acknowledgement follow `last` (P2-7), but not the expiry.

**Fix:**
- In the addon, use `(inc.last or inc.at) + WindowSeconds(now, cfg)` in `IncidentOver`.
- In the app, use `last` for `over`.
- Add a test with two gaps 23 h apart.

### P2

**N2: A database migrated by f33f61a never gets `my_buys.total`.**

**Where:** `migrations.py:559-562`, `autospend.ensure_schema` (autospend.py:105)

**Scenario:** The column was added to migration 35 itself rather than to a new step. A database already at version 35, from anyone who ran f33f61a, never runs that step again. Then:
- `import_broker`'s INSERT fails with "no column named total".
- `auto_buys` catches the `OperationalError` and silently returns `[]`.

The fail-safe holds, because the addon still counts its own unacknowledged rows. Still, imports break.

**Fix:** Add the missing `total` column in `ensure_schema`, which runs at every start (it is idempotent), or add a step 36. This only matters if the branch was ever run against a real database.

**N3: A migrated count with no date is treated as 30 days old and is not carried.** **[reproduced]**

**Where:** `Intent.lua:386-388`

**Scenario:** A 2.13 counter `{ n = 30 }` with neither `at` nor `since` gets `lastBuy = max(0, 0) = 0`. `For` reads 0 as a known date more than 30 days old, so carry = 0, and after one expiry all 30 units are authorised again. Repro `test_migrated_count_without_dates_is_not_carried`: remaining = 30.

The same line falls back to `since`, which can be more than 30 days old even when the purchases were recent.

This is unlikely, since 2.13 stamps `at` on every count, but it goes against P1-2's own rule that "a count of unknown date is carried".

**Fix:** Leave `lastBuy` nil when neither date is a number.

**N4: A conflict on an id already marked checked is ignored.**

**Where:** `autospend.py:251-255` (`record_conflict`: `if uid not in known`)

**Scenario:**
1. The user confirms "conflicts checked" for id `X:5`.
2. A third content for `X:5` arrives, for example after a second restore. Because `X:5` is still in the `conflicts` list, nothing is audited and the pause does not come back.

The limit still holds, because the addon keeps and counts the unacknowledged row. Only detection and the audit trail are lost.

**Fix:** Key what was checked by id and content (or by `sent_at`). Alternatively, remove the id from `conflicts_checked` whenever a new differing content is seen.

**N5: Shortening the window from 7 days to 24 h needs no confirmation.**

**Where:** `autospend.needs_confirmation` (autospend.py:223-226)

**Scenario:** After the 7-day window has passed, a 24 h window allows the cap every day, which is up to seven times the weekly capacity. Q7 asks for a before/after confirmation for any change that increases buying capacity. The change is audited, but not confirmed.

This design was already there in f33f61a. I mention it because the confirmation dialog now exists.

**Fix:** Return True also when `window_h(new_days) < window_h(old_days)` with a cap above 0, or record the decision with the product owner.

**N6: A reserve above the real price can refuse a purchase that fits.**

**Where:** `Buy.lua:645, 714`

**Scenario:** Confirm checks `max(p.total, p.expected)`. If the requote is cheaper than the search's cost (`expected`), a purchase that exactly fits what is left is refused, for example in a 20g / 10g / 10g case where `expected` is 10.2g.

This is conservative and safe. The documented "confirms exactly once leaving 0" holds only when `total == expected`.

**Fix:** None needed. Mention it in methodology, or accept it.

**N7: More checks on unacknowledged rows (performance note only).**

**Where:** `Intent.lua:574`

**Scenario:** `AutoSpendBlocked` now calls `Pressure()` on every evaluation, including `BuyUI` refreshes (BuyUI.lua:979). Each call parses the acknowledgement ranges once per log row, for at most `MAX_LOG` = 500 rows, and only for flip entries.

This is acceptable today.

## Checked and fine

- **SeqFloor:** it uses only this installation's ids and never lowers the counter. It runs before every `NewBuyId`.
- **`id@at` key:** the log row's `at` is `openAt`, the same as `buyOpen.at`, the app's `sent_at` and the `at` the app sends back. A purchase therefore has one key on both sides, and the 20g / 10g / 10g test still counts it once. Legacy ids embed `at` on both sides.
- **Totals:** `buyOpen.reserve` is used for the open purchase, and the log row's `total` is the real total once it is bought.
- **`MoneyGap` conditions:** it is skipped when there is no `autoSpend`, the cap is 0 or this is another installation. On those installations no automatic purchase can happen.
- **`intentClosed`:** only named list ids are stored. A reopened id gets `base` equal to its closed count, so nothing is counted twice.
- **`absentFrom`:** it is reset when the flip is seen again and when a list entry takes over the intent.
- **App conflicts:**
  - The content compared is item, quantity, unit price, suffix, `auto` and `sent_at`, all built the same way at every import. An identical re-import is not a conflict.
  - `batch` catches duplicates within one import.
  - `unacked_conflicts` keeps checked ids unacknowledged.
  - `blocked_reason` uses only the unchecked ones.
  - The check needs confirmation and is audited.
- **Audit on install change:** the audit INSERT…SELECT runs before the DELETE, so its "before" is the value in the database.
- **`note_settings`:** the first save is now audited from `0|24`, and it writes nothing when the value did not change.
- **`my_buys.total` name:** I found no query that joins `my_buys` or uses a bare `total` alias on it. The full suite passes.

## Reproduction files

- `/tmp/b2a_review2/test_repro_new.py`:
  - N1: `test_second_gap_expires_with_the_first`
  - N3: `test_migrated_count_without_dates_is_not_carried`
  - P1-3 adapted: `test_old_app_list_intent_readded`
- Old reproductions: `/tmp/b2a_review/test_repro*.py`.
- Full suite log: `/tmp/b2a_review2/full_suite.txt`.
