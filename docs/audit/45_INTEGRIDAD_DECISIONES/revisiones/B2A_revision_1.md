# Review: claude/integrity-b2a-intent-counters (beec461..f33f61a)

**Verdict: REQUEST CHANGES**

This review was read-only. Nothing was pushed, committed or commented on.

## Test results

- Addon: 783 tests, OK (2 expected failures).
- App: `tests/test_autospend_b2a.py` has 21 passing tests. The full app suite has 1706 passing tests (2 min 38 s).
- Scratch reproductions are in `/tmp/b2a_review/test_repro*.py`. Run them from `addon/tests`, for example `python /tmp/b2a_review/test_repro.py`. Every scenario marked **[reproduced]** below fails today.

## What is right

- **The lock still holds everywhere.**
  - `Buy.AUTO_FLIPS_LOCKED = true` (Buy.lua:55).
  - `Buy.AutoBlocked` checks the lock first, at both Start and Confirm.
  - `autoflip_lock.LOCKED = True` is unchanged.
  - No new purchase path goes around Start or Confirm. `PlaceBid` and `ConfirmCommoditiesPurchase` are still called only from `Buy:Confirm`.
- **A pending purchase is counted exactly once** in the normal lifecycle:
  - Before Confirm, the quote is not counted.
  - After Confirm, `buyOpen` is counted under its id.
  - When the purchase is bought, `Settled` clears `buyOpen` before `Buy.Log` writes a row with the same id.
  - When it fails, `buyOpen` is cleared and no row is written.
  - When it is UNKNOWN, `buyOpen` stays counted.
  - When it is resolved as bought, the row gets `id = o.id`.
  - When the app later lists the same purchase, it is deduplicated by id.
  - The 20g / 10g / 10g scenario is tested correctly (`PendingPurchaseTest`).
- **Ack and trim are correct in the common case.** Rows with an id are dropped only when acknowledged and more than 8 days old. A database restore on the app side is caught by `autoAckBack`.
- **Index change in migration 35:** the new partial unique indexes are consistent with the full old index on existing data. `INSERT OR IGNORE` still deduplicates rows without an id. No row is changed (the row counts are checked).
- **Data.lua:** the strings go through `_lua_string` (JSON), the numbers through `int()`, and an empty `buys = {  }` is valid Lua. If the app part fails, `autoSpend` is left out, and the addon then refuses every automatic purchase (`autoNoLimit`).
- **Crafting is unchanged.** `Intent.Key` returns nil for craft entries, which keep `Buy.Counter`.

---

## P0: the spending limit can be exceeded

There is no live exposure while the lock is on. Both of these must be fixed before the lock is lifted, and should be fixed in this PR, because the PR claims these guarantees.

### P0-1: After a SavedVariables restore, purchase ids are reused and the new spending is not counted **[reproduced]**

**Where:**
- `addon/PriceBrokerForever/Intent.lua:80-86` (`NewBuyId` uses `db.buyOpenSeq`)
- `Intent.lua:433-458` (`AutoSpent`: the app's list is added first and wins by id)
- `downloader/auction_forever/ownresults.py:503-508` (the conflict check compares only item, quantity, unit price and suffix)

**Scenario:** The cap is 20g.
1. The addon buys 10g under id `X:1`. The app imports it, acknowledges it and lists it in `autoSpend.buys`.
2. The user restores the WTF/SavedVariables folder from a backup, or a sync tool rolls it back. `buyOpenSeq` goes back. `buyAckSeen` is in the same file, so it goes back too, and `autoAckBack` does not fire.
3. The next automatic purchase of 10g gets id `X:1` again. `AutoSpent` counts the app's `X:1` and skips the local row with the same id. A third purchase of 10g is then allowed, so 30g is spent against a 20g cap. The reproduction (`test_repro2.py::test_seq_rollback_reuses_ids`) shows spent = 10g after two purchases of 10g.
4. On the app side, the reused id has the same item, quantity, unit price and suffix (the same flip bought again at the same price), so it is not a conflict either. The second purchase is never stored, and it is acknowledged, so the addon may trim it.

The same root cause hits a cloned WTF folder on a second machine: both machines have the same `dj.install`, and both are "the authorised installation".

**Fix:**
- At load and before every `NewBuyId`, set `db.buyOpenSeq = max(db.buyOpenSeq, MaxAcked(app, install), highest seq of this install in autoSpend.buys)`. Seq values that are already acknowledged must never be reused.
- In `import_broker`, include `sent_at` (the `at` of Confirm) and `auto` in the conflict comparison, so that the same id at another time is a conflict.
- In `AutoSpent`, when the same id appears with a different `at` or total, count the larger amount or block.

### P0-2: The gold-incident threshold is relative to the character's gold, so crash-lost purchases on a rich character are never detected **[reproduced]**

**Where:** `Intent.lua:42-43, 397` (`drop < max(GAP_MIN, (money + drop) * GAP_SHARE)`)

**Scenario:**
- A character holds 500,000g and the cap is 1,000g.
- An automatic purchase of 500g is confirmed, and the game crashes before saving. `buyOpen` and the log row are lost.
- At the next login the drop is 500g. That is under 2% of the gold (10,000g), so no incident is opened and nothing is reserved. The next 1,000g of automatic purchases are allowed, so 1,500g is spent in the window.
- With 2%, any loss under 1/50 of the balance is ignored. For a typical gold-maker that is several caps.

This is exactly the case the incident logic exists for (Q5). `test_small_drops_and_open_purchases_are_no_incident` only tries a balance of 50g.

**Fix:**
- Do not scale the threshold with the balance when automatic purchases could have happened. For example, use `GAP_MIN` alone, or `min(GAP_MIN, smallest automatic purchase)`, whenever this installation is the authorised one and the cap is above 0.
- Alternatively, compare the threshold with the cap rather than with the gold.
- Keep a share-based filter only for installations that cannot buy automatically.

---

## P1: should be fixed before merge

### P1-1: The carried units of an expired automatic intent are lost after a second expiry, so the flip is fully re-authorised **[reproduced]**

**Where:** `Intent.lua:179-184` (`Close` stores `lastBuy = rec.lastBuy`), `Intent.lua:220-227` (a new intent takes `base = carry` but no `lastBuy`)

**Scenario:**
1. A flip buys 30 of 30, is absent for 7 days of valid data, and its intent expires.
2. The flip comes back. A new intent opens with `base = 30`, so 0 are left. Correct.
3. The flip leaves again for 7 days and expires. `Close` writes `intentPast.lastBuy = nil`, because the second intent never bought anything.
4. The flip comes back. `carry = 0`, so all 30 are authorised again (`test_repro.py::test_carry_lost_after_two_expiries`: remaining = 30).

This breaks "expiry alone never re-authorises a full buy if there were earlier buys".

**Fix:** When carrying, copy `lastBuy = past.lastBuy` into the new intent (or keep `past.lastBuy` in `Close` when `rec.lastBuy` is nil).

### P1-2: Migrated intents from 2.13 have no `lastBuy`, so their counts are forgotten at the first expiry **[reproduced]**

**Where:** `Intent.lua:334-336` (`Migrate` sets `base` but not `lastBuy`)

**Scenario:** A legacy counter shows a flip with `n = 30`. After migration, 0 are left. The flip disappears for 7 days, expires and comes back. `past.lastBuy` is nil, so `carry = 0` and 30 are authorised again (`test_legacy_flip_expiry_forgets`).

**Fix:** In `Migrate`, set `rec.lastBuy = c.at` (2.13 sets `c.at` on every count), falling back to `c.since`. In `For`, also treat `past.n > 0` with no `lastBuy` as a carry.

### P1-3: Removing and re-adding a buy-list entry from before B2a is not a new intent **[reproduced]**

**Where:** `Intent.lua:197-203`

**Scenario:**
1. A list entry from before B2a has `intent_id` NULL, so the addon uses the id `"list"`. 100 of 100 are bought.
2. The user removes the entry in the app and adds it again, which gives a new `intentId` `L...`.
3. Because `rec.id == "list"` is in the "adopt" branch, the old units are kept and 0 are left (`test_legacy_list_readd_not_new_intent`).

This breaks "remove+re-add in the app = new intent". Users will see "Bought 100/100" on an entry they just re-added.

**Fix:** Adopt `"list"` or `"legacy"` intents only when they cannot be a re-addition. For example, store `e.added` (the app keeps `added_at` on edit, #163) on the record, and treat a new `intentId` that comes with a newer `added` as a new intent. Alternatively, let the app send `intentId` together with the `added` it replaces.

### P1-4: `buyLogPressure` is recomputed only when a purchase is logged, so the `autoLogFull` pause never lifts on its own **[reproduced]**

**Where:** `Intent.lua:150-153` (`Trim` is the only writer), `Intent.lua:504-508`, and `Intent.Load` (which does not recompute it)

**Scenario:**
1. More than `LOG_HARD` rows are not acknowledged, and automatic purchases are paused.
2. The app imports and acknowledges all of them, and the user does `/reload` as the message says. The flag stays set (`test_pressure_not_recomputed_after_ack`: still 3 after a full acknowledgement).
3. Automatic buys stay paused until some manual purchase calls `Buy.Log`.

**Fix:** Recompute the count of unacknowledged rows in `Intent.Load`, or compute it live in `AutoSpendBlocked`.

### P1-5: A higher cap in Settings needs no before/after confirmation

**Where:**
- `downloader/auction_forever/autospend.py:218-221` (`needs_confirmation` is never called outside the tests)
- `gui/app.py:128-130`
- `autospend.py:207-215` (`note_settings` audits only after the fact)

**Scenario:** The user raises `flip_auto_spend_cap` from 0 to 10,000g and saves Settings. The value goes to Data.lua with no before/after dialog. The change is only written to the audit log afterwards.

Q7 requires an explicit before/after confirmation for every change that increases buying capacity. The installation choice and the incident acknowledgement have one; the cap does not. Also, the first `note_settings` after the upgrade records nothing (`before is None`), so a 0 → X change made on that first save is not audited at all.

**Fix:**
- In the Settings save path, compare the old and new `flip_auto_spend_cap`, call `needs_confirmation`, and show the before/after dialog. If it is not confirmed, keep the old value.
- Seed the `settings` state in migration 35 (or treat `before is None` as "0|24") so the first change is audited.

### P1-6: The app stores and sends `quantity * unit_price` instead of the purchase total, and its value wins over the addon's real total

**Where:** `autospend.py:301-303`, `ownresults.py:486-498` (the `total` field of the log row is not imported), `Intent.lua:449-451` (the app list is added first)

**Scenario:**
- An item auction of 3 units with a buyout of 100,001c is logged with `unitPrice = floor(100001/3) = 33333` (Buy.lua:1212). The app sends `total = 99,999`, and the addon's own `total = 100,001` is deduplicated away.
- A commodity's `unitPrice` from `COMMODITY_PRICE_UPDATED` is only "understood to be the average" (Buy.lua comment at 1311), so `qty * unit` can also differ from `totalPrice`.
- The cap is exceeded by up to `quantity - 1` copper for each purchase. The amount is small, but the limit is meant to be strict and the fix is trivial.

**Fix:** Import the row's `total` into a new `my_buys` column (additive) and send it. In `AutoSpent`, use `max(app total, local total)` when both exist.

---

## P2: minor

1. **A requote after Confirm leaves `buyOpen.total` stale** (Buy.lua:1321-1350). `COMMODITY_PRICE_UPDATED` in the `buying` state rewrites `p.total` but not `ns.db.buyOpen.total`, so the reserve while the purchase is open and the total the log row gets can differ. The spending limit is not checked again on a requote in the `buying` state. Above `p.expected` it asks for a cancel, but the game may already have bought (my mock reaches 21g of 20g). How much this matters depends on the game. **Fix:** update `buyOpen.total` on a requote, and refuse or cancel when `AutoSpendBlocked(e, newTotal)` fails.
2. **`AUCTION_HOUSE_SHOW_ERROR` gives units back to the wrong intent** (Buy.lua:1296-1300). It still calls `Buy.Count(e, -q)`, which gives the units back to whatever intent is current, instead of `Intent.GiveBack(p)` like the commodity path and `Resolve`. If the intent changed between Confirm and the error, a new intent loses units it never counted, which widens it. **Fix:** use `GiveBack` when `p.ik` is set.
3. **Expiry counts days of missing data as "gone"** (Intent.lua:311-315). After 10 days with only stale Data.lua, the first valid load without the flip expires its intent at once (`now - lastSeen >= 7d`). Those days were missing data, not disappearance. An expiry lets the next recommendation open a new, possibly larger, authorisation (only the units consumed are carried). **Fix:** store the time of the first valid load in which the intent is absent, and expire only 7 days after that, while it is still absent.
4. **`CARRY_DAYS = 30`** (Intent.lua:37, 223). After 30 days without a purchase, an expired automatic intent is fully re-authorised. Check with the product owner whether "never" in Q2 allows that.
5. **An older Data.lua can reopen a closed list intent** (Intent.lua:197-200). If Data.lua goes back to an older `intentId` (an app database restore), the current intent is closed and the old id is opened again at n = 0. **Fix:** keep the closed ids in `intentPast`, and never reopen a closed id as new; carry its count instead.
6. **App conflicts never clear, and only the last 50 are kept** (autospend.py:225-233, 340-342).
   - The module docstring says conflicts pause automatic purchases "until the window has passed", but `blocked_reason` returns them forever and there is no way to clear them (an unblock with confirmation and audit).
   - `(known + [uid])[-50:]` drops older conflict ids from the state. They then become acknowledged again, and the addon may trim rows whose content the app never stored.
   - A duplicate id within one import batch is never compared (both rows are in `fresh`, and `INSERT OR IGNORE` silently drops the second).
7. **Incident acknowledgement race** (Intent.lua:401-404; autospend.py:257-271). A second gap adds to the open incident and keeps its `at`. An acknowledgement exported for the first gap (`incidentAck >= at`) then also ends the second, which nobody reviewed. **Fix:** keep `lastAt` on the incident and require `incidentAck >= lastAt`, or acknowledge by amount as well.
8. **The app keeps saying "paused"** after the window has passed (autospend.py:388-392, `summary`), and the "Gold checked" button stays enabled, because the app does not check whether the window has passed.
9. **`MoneyGap` runs on every `PLAYER_ENTERING_WORLD`**, not only at login or reload (Ledger.lua:436-438). A missed `PLAYER_MONEY` event during a loading screen becomes an incident. It also subtracts an open purchase that may belong to another character, because `buyOpen` is account-wide and has no character field. **Fix:** call it only on the first call of the session (`first`), and subtract `buyOpen.total` only when the open purchase belongs to this character.
10. **Rows from another region are never acknowledged.** The addon log is per account and `buyAck` is per region, so rows from another region would build up to `autoLogFull`. This only affects users who play in several regions on one account.
11. **App downgrade.** An older app recreates the full `ix_my_buys_key` (this fails if two purchases with ids share the old key). It also re-imports rows with ids as rows without ids, with `bought_at = at` instead of `resolvedAt`, which creates duplicates in its statistics. Not a limit issue, but it should be documented, or the index name should be kept.
12. **Dead parameter.** `exclude` is always nil at Confirm (Buy.lua:645, because `p.buyId` is set later in `Buy.Open`). This is harmless, but the comments at Intent.lua:20-22 and 481-483 describe a mechanism that does nothing.
13. **Overclaiming text.** The Settings help (tuning.py:622-632) and the Prepared-for-addon tooltip claim that automatic purchases happen "only on the installation chosen". A cloned WTF folder has the same installation id on two machines. Say so (see P0-1).
14. **`install_change` audit.** It uses the GUI's cached `before`, not the database value, so the audit's "before" can be wrong if the value changed in another window (autospend.py:164-183).
15. **Unused field.** `db.buyMigratedSeq` is written (Intent.lua:343) and never read.

---

## Test quality

- `test_7_days_to_24_h_keeps_the_longer_window_until_it_has_passed`: the second check (`reload(later=7*D)`) comes after 9 days in total, so the purchase is outside both windows. It does not test that the 24 h window starts exactly when the longer one has passed since the change.
- `test_gone_for_7_days_of_valid_data_ends_it_but_keeps_what_it_bought`: covers only one expiry (it misses P1-1).
- `test_counters_of_2_13_become_the_base_of_the_intents`: never tests expiry of a migrated intent (P1-2), and does not cover re-adding a migrated list entry (P1-3).
- `test_too_many_rows_not_in_the_app_pause_automatic_purchases`: never tests that the pause lifts after acknowledgement (P1-4).
- `test_small_drops_and_open_purchases_are_no_incident`: uses a 50g balance only (P0-2).
- `test_the_same_id_with_other_content_is_a_conflict_and_pauses`: no test for the same id with the same content at another time (P0-1).
- `test_a_change_of_the_limit_is_audited_when_settings_are_saved`: tests `needs_confirmation` in isolation, which hides that nothing calls it (P1-5).
- `test_history_is_never_deleted`: a grep of the source text; it does not cover the conflict list being truncated.
- Good: `PendingPurchaseTest`, `OnceByIdTest` and the end-to-end `test_the_addon_reads_the_apps_limit_and_counts_each_purchase_once` (real Data.lua loaded into the addon) test what they claim.
