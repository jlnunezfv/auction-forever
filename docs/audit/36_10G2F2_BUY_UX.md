# 36 — 10G.2-F2 Buy UX redesign (Price Broker Forever, Buy tab)

## Status (brief §63)

| Field | Value |
|---|---|
| Workstream | 10G.2-F2 Buy UX redesign |
| Branch | `claude/10g2f2-buy-ux` |
| Baseline commit | `44b8eb9` (main after PR 126) |
| Current status | **Correction of P0-112 submitted for focused independent review** (consolidated review 17-12 reviewed `b4f9e59`; design approved, merge not authorized) |
| Scope completed | Audit (§2–4), 14 mockups + alternatives (§5), safeguard matrix (§6), PO decisions (§10), implementation `BuyUI.lua` (§12), golden + safety + layout tests (§13) |
| Remaining | Independent review → explicit PO merge approval → release PR 38 (version) → in-game session §9 |
| Dependencies | F1 `Style.lua` tokens and `Card.lua` (F1 owns, F2 only consumes); E Diagnostics UNKNOWN control (shares `ns.BuyUI.RESOLVE` / `CanResolve`); programme doc 31 design system |
| Shared-file changes | One TOC line (`BuyUI.lua`). Rebased on main after PR 129 (shell, Style.lua, `TestUI.StripLine`) merged |
| Tests executed | Addon suite 477 OK (`python -m unittest discover -s addon/tests`, same command as CI), 26 in `test_buy_ui.py` (8 new for P0-112); app suite untouched (no Python app change) |
| CI | PR #128 runs the addon workflow on the pull request |
| PR | draft, stays unmerged until independent review and explicit PO approval |
| Operational acceptance | Not started (needs the in-game session §9) |

**Prototype notice.** The images in `docs/audit/ux/f2/` are HTML prototypes drawn at the real Forever auction house size (800 × 538 at UI scale 1.0). They are not game screenshots and prove nothing about usability.

## 1. Strategic objective

Make opportunity selection → decision context → quote → explicit confirmation → result easier to read, without removing a single purchase safeguard and without touching selection or execution logic. Safety takes precedence over click reduction.

## 2. Current-state audit (Buy.lua at 44b8eb9)

Layout today (`BuyUI:Build`): list 300 px on the left; on the right a budget line, item name, a "Pay at most … · up to N units · resell at …" line, a market line, `Units [n] [Buy]`, then `[Confirm …] [Cancel]`, one message line, the 440 px info card (`Buy.InfoBlocks`, about 230 px tall) and a help paragraph at the bottom.

Flow and states, as coded:

| Step | Code | What the player sees today |
|---|---|---|
| Select | `Buy:Select` (direct search 4 s, by name 8 s) | "Searching the auction house…", then the market line |
| Quote (commodity) | `Buy:Start` → `StartCommoditiesPurchase`; `COMMODITY_PRICE_UPDATED` | Confirm button "Confirm N for T", one line "X each. If they sell at the resale price: about …" |
| Pick (gear) | `Buy:Start` → `CheapestItemAuction` | Confirm button "Buy out N for T" |
| Confirm | `Buy:Confirm`: limit (unit and total), quote age ≤ 30 s (commodity only), still wanted | "Buying…" |
| In flight | `Buy.inflight`, `INFLIGHT_WAIT 60` | "Buying N x item: waiting for the game's answer." |
| Success | `COMMODITY_PURCHASE_SUCCEEDED` / `AUCTION_HOUSE_PURCHASE_COMPLETED` | message, then `AfterPurchase` may open the next item |
| Failure | `COMMODITY_PURCHASE_FAILED` / `AUCTION_HOUSE_SHOW_ERROR` | message, then `Refresh` |
| UNKNOWN | `Buy.Unknown`: timeout or foreign auction call | orange line asking to type `/pbf buy bought` or `/pbf buy failed` |
| Resolve | `Buy.Resolve` (slash only) | message |

## 3. Research questions and falsifiable hypotheses

| # | Hypothesis (brief §45) | How it could be false | Result |
|---|---|---|---|
| H1 | Quote/confirm can be clearer without weakening safety | A clearer layout needs a logic change (e.g. a new check) | **Supported on paper**: every proposal is display only (§6) |
| H2 | Some technical info is better as actionable warnings | The messages are already actionable | **Partly**: messages are actionable but appear only after a refused click and are overwritten by the next refresh |
| H3 | Pending and UNKNOWN need distinct treatments | They are already distinct | **Supported**: both are one plain/orange line in the same spot |
| H4 | Costs and constraints together help understanding | The four numbers already sit together | **Supported**: limit, still wanted, listed ≤ limit and cheapest are spread over two lines plus the card |
| H5 | Some clicks are essential barriers | All clicks can be merged | **Supported**: Ask price and Confirm are separate protected calls (quote, then purchase); the game requires a hardware event for each; merging would remove the quote check |

## 4. Findings (including contrary ones)

1. **Budget is not a guard.** `Buy.Budget` is display only; `Buy:Confirm` never reads it. An earlier F draft showed it as a ✓ check. Showing it as a check would claim a protection that does not exist. Mockups now tag it "info, not a limit". Whether the budget *should* block purchases is a PO decision outside F2 (it changes purchase behaviour).
2. **Stale quote costs a refused click.** After 30 s Confirm is still enabled; clicking it is refused and cancels the quote; the player then needs Buy and Confirm again. Proposal: disable Confirm at 30 s (display only; the check inside `Buy:Confirm` stays).
3. **Gear has no quote and no expiry.** The listing comes from the last search; its age is never shown. Proposal: show "searched HH:MM:SS · N s ago".
4. **The quote's unit price is an average.** The guards ensure total ≤ limit × units and total ≤ the search's cost, not that each unit is ≤ the limit (review of PR 2, finding 4). Mockups say "average of the N".
5. **Messages are volatile.** One `Buy.lastMessage` line; `AfterPurchase` and `Refresh` replace it ("Searching…"), so a success or failure can disappear before it is read. Proposal: a result banner that stays until the next action.
6. **Cap reached is discovered by a refusal.** At 0 still wanted, Buy stays enabled for commodities and `Buy:Start` refuses. Proposal: DONE decision and Ask price dimmed with the reason.
7. **UNKNOWN needs a slash command.** Proposal: two-step buttons calling `Buy.Resolve`, hidden while the purchase is still "buying". Same wording as the Diagnostics control (E).
8. **"Cancel" while buying reads as an undo.** It only asks the game to stop (`CancelCommoditiesPurchase`); the units stay counted. Proposal: label "Ask the game to stop".
9. **Contrary finding:** the current list sections (your list / craft / flips) already separate the sources well; they are kept as is.
10. **Contrary finding:** the pre-purchase bag count and the gold at send time are not recorded, so the UNKNOWN screen cannot show "before" values; it says "not recorded" rather than inventing them.
11. **Space:** the Buy panel is 786 × 480. The info card alone takes about half the right side; it must be closed by default for the action box to stay visible without scrolling.

## 5. Proposed design (mockups `docs/audit/ux/f2/`)

Layout A, recommended: **three columns like the Sell tab (F1)**: list (205 px) · decision, four binding terms and evidence tabs (Listings / Prices / My purchases / Why) · a "Your purchase" ticket (236 px) with the single primary button at its bottom. Alternatives in `balt.png`: A′ two columns (dropped for consistency with Sell), B guided queue (only its "Next item ▸" kept), C inline table (rejected for safety).

| Mockup | Brief §43 |
|---|---|
| `b01.png` | 1 Opportunity list |
| `b02.png` | 2 Opportunity detail (flip: why, estimated profit tagged) |
| `b03.png` | 3 Quantity selection (limits explained before the click) |
| `b04.png` | 4 Valid quote (guards as ✓ rows; budget/resale apart) |
| `b05.png` | 5 Explicit confirmation (gear buy-out, search age) |
| `b06.png` | 6 Stale quote |
| `b07.png` | 7 Requote |
| `b08.png` | 8 Successful purchase |
| `b09.png` | 9 Failed purchase |
| `b10.png` | 10 Pending purchase |
| `b11.png` | 11 UNKNOWN resolution (two steps) |
| `b12.png` | 12 Purchase cap reached |
| `b13.png` | 13 No valid opportunities |
| `b14.png` | 14 Buy with the Test Center panel |

Reading order: **decision** (BUY / CONFIRM? / CHECK / EXPIRED / BUYING / UNKNOWN / DONE / NOT NOW, each a word plus a symbol) → **four binding terms** (pay at most, still wanted, listed ≤ limit, cheapest) → **evidence tabs** (live listings first, read only, your own listings marked "skipped") → **ticket**: what the next click does, the quote, the guards as ✓ rows, then "not checked, for information" (budget, resale estimate), then the only protected button. As in Sell, advice never tints the action button. Pending (blue, clock) and UNKNOWN (red, ✖) have distinct colours, words and symbols. Visual tokens follow F1 and doc 31; orange always carries "!", status is never colour alone.

## 6. Safeguard preservation matrix

Every safeguard stays in `Buy.lua`, which F2 does not change outside the UI block. Each has an existing test; F2 adds golden tests that drive the new UI and assert the same calls and traces.

| Safeguard | Code | Existing test | UI change |
|---|---|---|---|
| Quote over limit refused and cancelled | `COMMODITY_PRICE_UPDATED` | `test_quote_over_the_limit_is_cancelled` | banner only |
| Quote dearer than the search refused | same | `test_quote_dearer_than_the_search_is_refused_even_under_the_limit` | banner only |
| New price must be confirmed again | same (`p.at` reset) | `test_new_price_after_the_quote_must_be_confirmed_again` | old total struck through |
| Quote ≤ 30 s at Confirm | `Buy:Confirm` | `test_stale_quote_is_not_confirmed` | Confirm dimmed at 30 s (extra, not instead) |
| Requote over limit while buying cancels | price event | `test_requote_over_the_limit_while_buying_is_cancelled` | none |
| Units ≤ still wanted / ≤ listed ≤ limit | `Buy:Start`, `Buy:Confirm` | `test_quantity_above_units_under_the_limit_is_refused` | explained while typing |
| Unit cap per entry, counted at Confirm | `Buy.Count`, `Buy.Counter` | `test_unit_cap_outlives_the_purchase_log`, `test_unit_counter_lifecycle` | DONE state |
| One purchase in flight | `Buy:Start` | `test_timeout_is_unknown_and_blocks_the_next_purchase` | lock banner in the list |
| 60 s → UNKNOWN, never "failed" | `Buy.Unknown` | same | distinct red state |
| Foreign auction call → UNKNOWN | `Buy.HookForeign` | `test_purchase_by_the_blizzard_tab_makes_the_answer_ambiguous` | none |
| Own cancel not foreign | `Buy.ownCall` | `test_own_cancel_does_not_make_the_answer_ambiguous` | renamed label |
| Cancel while buying keeps it counted | `Buy:Cancel` | `test_cancel_while_buying_does_not_assume_nothing_was_bought` | renamed label |
| Late answers matched to the sent purchase | `Answered`, `Settled` | `test_delayed_failure_of_an_unknown_purchase_gives_the_units_back` | "late answer" shown |
| Open purchase survives reload / AH close | `ns.db.buyOpen` | `test_unknown_purchase_survives_closing_the_auction_house_and_reload` | "opened before a reload" |
| Resolve refused while buying | `Buy.Resolve` | (new golden test) | buttons hidden while buying |
| Purchase logging and trace | `Buy.Log`, `Buy.Trace` | `test_buy_search_results_are_logged`, journal tests | none |

## 7. Implementation plan (after PO feedback)

* New `BuyUI.lua` (F2, three-column layout): the `BuyUI` table moves out of `Buy.lua` unchanged in name and frame names (`PriceBrokerForeverBuyPanel`, `PriceBrokerForeverBuyTab`), then gets the new layout. `Buy.lua` logic is not edited; the diff of `Buy.lua` must show only the removed UI block.
* Display-only helpers in `BuyUI.lua`: `BuyUI.State()` (the decision verb from `Buy.current`, `Buy.pending`, `Buy.inflight`, `Buy.OpenPurchase()`), `BuyUI.QuoteRows(p)`, `BuyUI.QuoteAge(p)`, a 1 s `C_Timer` ticker only while a quote or purchase is open.
* For E: `ns.BuyUI.RESOLVE` (texts) and `ns.BuyUI.CanResolve()`; both controls call only `ns.Buy.Resolve`.
* Consumes F1's `ns.Style`; never edits `UI.lua` or `Card.lua`. One TOC line. No version bump (release PR 38).

## 8. Tests planned

* Golden behaviour: scripted sessions (select → Ask price → quote → Confirm → success/failure/timeout/foreign/reload/resolve) run through the **new buttons**; assert the exact sequence of `C_AuctionHouse` calls, `buyTrace` events, `buyLog`, `buyCount` and `buyOpen` equal those of the same session driven through `Buy:Start`/`Buy:Confirm` directly.
* Safety regression: every row of §6 driven from the UI, plus: Confirm dimmed ⇒ no call; a forced click at 31 s still refused; resolve buttons absent while buying; Ask price off while an UNKNOWN is open.
* Layout: `addon/tests/layout.py` overlap check of the new panel at 786 × 480.

## 9. In-game validation plan (operational, by the PO)

Short session at a quiet auction house, cheap commodity (≤ 1g total), after TC-01/TC-04:
1. Buy 1–5 units of a list item; time from selecting to the result banner (active time only).
2. Let a quote expire (35 s); confirm Confirm is dimmed and "Ask price again" works.
3. Buy one gear item at or under its limit.
4. Try to buy beyond "still wanted": check the explanation and that nothing is sent.
5. UNKNOWN cannot be produced on purpose safely; check its screen only via the existing reload path if it occurs, or from the Test Center's simulated state if C/B provide one.
Record clicks, refused actions and confusion points. Usability is only claimed from this session.

## 10. Product Owner decisions (16-12-2026, 18:46)

1. Layout A, three columns like Sell: **yes**.
2. Budget stays informational: **yes** (a blocking budget would be a separate proposal, outside F2).
3. Dim Confirm at 30 s: **yes**.

## 11. What does not change

Opportunity selection, flip and craft lists, prices and limits from the app, `Buy:Start`, `Buy:Confirm`, every event handler, counters, the purchase log and trace, journal semantics, `/pbf buy bought|failed`, the Test Center, and any economic rule. No autonomous purchase.

## 12. Implementation (after the PO decisions)

* `BuyUI.lua` (new, 10G.2-F2): the Buy tab's whole screen. `Buy.lua` lost its UI block (≈300 lines moved) and otherwise changed only text: "Click Ask price first.", "click Ask price again", and the UNKNOWN messages now name the buttons (the `/pbf buy bought|failed` alias is still named and still works). No line of purchase logic changed (`git diff` of `Buy.lua` = the removed block + 6 string/comment lines).
* Field names kept (`d.buy`, `d.confirm`, `d.cancel`, `d.qty`, `d.market`, `d.message`, `d.budget`, `d.info`) so every older test drives the new screen unchanged; the frame names stay (`PriceBrokerForeverBuyPanel`, `PriceBrokerForeverBuyTab`).
* Display-only helpers, each tested: `QuoteAge`, `QuoteExpired` (same rule as `Buy:Confirm`: age > `QUOTE_MAX_AGE`), `CanConfirm`, `CanResolve`, `QtyProblem` (the refusals of `Buy:Start`), `Decision`, `QuoteRows`, `UnknownRows`, `WhyText`, `Today`, `ItemPurchases`.
* For 10G.2-E: `ns.BuyUI.RESOLVE` (texts) and `ns.BuyUI.CanResolve()`. The answer is two clicks ("It arrived" → "Yes, it arrived"); the confirmation is shown in the purchase column, not a floating dialog (same two steps as mockup B-11, no frame over the protected buttons).
* "Ask price again" = `Buy:Cancel()` then `Buy:Start(units)`: the game drops the old quote first, exactly as the existing Cancel button did.
* "Ask the game to stop" (while buying, commodities only) = today's `Buy:Cancel()`; the purchase stays counted and open.
* A 1 s redraw runs only while a commodity quote or a purchase is open and stops by itself; it reads state and never changes it (test `test_ticker_only_redraws`).
* Tokens from `ns.Style` (doc 31). Marks are ASCII (`[OK]`, `[!]`, `[X]`, `[...]`, `[?]`) because the game fonts have no dependable ✓/✖ glyphs; the mockups' symbols are therefore drawn as these marks in game.
* Test strip: `ns.TestUI.StripLine()` in the top bar.
* Differences from the mockups: the gear search age is measured from when the tab saw the search finish (the search itself stores no time); bag count and gold "before sending" say "not recorded" (not stored today); the listings show no seller names (the addon does not keep them).

## 13. Tests added (`addon/tests/test_buy_ui.py`, 18)

* **Golden (5):** commodity purchase, failed purchase, stale quote + Ask price again, UNKNOWN resolved both ways, gear buy-out. Each runs once through the buttons and once through `Buy:Start`/`Buy:Confirm`/`Buy:Cancel`/`Buy.Resolve`; the game calls, `buyTrace` (minus times), `buyLog`, `buyCount` and `buyOpen` must be equal.
* **Safety (11):** Confirm enabled at 30 s and dimmed at 31 s (the code's boundary), a forced click at 31 s still refused and traced; quote rows list the checks and keep the budget under "not checked"; a budget far below the purchase never blocks it; quantity problems dim Ask price with `Buy:Start`'s words and typing sends nothing; cap reached = DONE + Ask price off; pending purchase locks, resolve hidden, stop request keeps it open and counted; UNKNOWN needs two clicks and Cancel records nothing; a pre-reload purchase can be answered at once; the 1 s redraw changes no state; `RESOLVE`/`CanResolve` API; messages name the new buttons.
* **Layout (2):** 15 states (nothing selected, detail, each evidence tab, quantity problem, asking, quote, requote, expired, buying, UNKNOWN, UNKNOWN confirmation, resolved, gear searching/detail/buy-out) laid out at 786 × 480 with `layout.py`: no anchor problem, no overlap. `BUY_UI_PREVIEW=<folder>` draws each state.
* All 41 earlier Buy tests (including every row of §6) pass unchanged except one string (`click Ask price again`).

Not measured yet: in-game frame time and memory of the new screen (needs the client; part of the §9 session). Usability is not claimed.

## 14. Consolidated independent review 17-12-2026: P0-112 UNKNOWN resolution identity

Reviewed head `b4f9e59` (same F2 content as `1f0e467` after the rebase on main). Correction head: see the PR.

### Verdict: Confirmed

**Code evidence (before).** `BuyUI.lua` step 1 stored only the outcome: `BuyUI.resolveAsk = "bought"` / `"failed"`.
Step 2 (`d.resolveYes`) called `Buy.Resolve(outcome)` after `BuyUI.CanResolve()`, which only checks that *some*
purchase is open and not being bought. `Buy.Resolve(outcome)` resolves whatever `ns.db.buyOpen` holds. `Refresh`
only drops `resolveAsk` when it redraws the "resolve" branch, and `BUY_UPDATED` redraws only while the tab is shown.

**Reproduction.** Purchase A becomes UNKNOWN; the player clicks *It did not arrive* (step 1). A is then resolved
elsewhere (`/pbf buy bought`, or the Diagnostics control of E) while the tab is hidden; purchase B is sent and
becomes UNKNOWN. Back on the Buy tab the pending choice is still "failed", so step 2 shows B's terms under a
choice made while looking at A, and one click records B as not arrived (its units given back). The same
happens when a click races the redraw. (Reproduced by reading the code path; the new test
`test_answer_chosen_for_a_purchase_resolved_elsewhere_does_not_apply_to_the_next` uses APIs added by the fix, so it
was not run against the old code.)

**Minimal correction.**

- `Buy.Open` gives every open purchase a per-character sequence number (`buyOpen.seq`, counter
  `PriceBrokerForeverDB.buyOpenSeq`). Nothing else in the record or in purchase execution changes.
- `Buy.OpenId(o)`: identity = seq + time opened + entry key + count period + kind + quantity + total + auction id.
  A record saved before `seq` existed is still identified by its terms.
- `Buy.Resolve(outcome, expectedId)`: the one resolution implementation. With an `expectedId` it refuses, recording
  nothing, when the open purchase is another one. Without it (`/pbf buy bought|failed`, which prints the open
  purchase first) behaviour is unchanged.
- `BuyUI.BeginResolve(outcome)` (step 1) returns `{outcome, id}` only when a purchase is answerable;
  `BuyUI.AskValid(ask)` re-checks identity and state; `BuyUI.FinishResolve(ask)` (step 2) re-checks and passes the
  id to `Buy.Resolve`. Two layers: the screen check and the check inside `Buy.Resolve`.
- `Refresh` drops a choice whose purchase changed and says so (`RESOLVE.stale`: "Nothing was recorded: the purchase
  changed or was resolved elsewhere. Check it and answer again."). The player then answers again from step 1.
- Deferring stays possible (Cancel, Refresh, another row, closing the auction house). Bag counts are shown for
  the player's own check only and never decide anything. The resolution workflow never calls a purchase function.

**Coordination with E.** E's Diagnostics control (branch `claude/10g2e-settings`, `DiagUI.Resolve`) already
snapshots its own identity and checks it before calling `ns.Buy.Resolve(outcome)`. Proposed to E: pass
`ns.Buy.OpenId` (when present) as the second argument, or use `ns.BuyUI.BeginResolve` / `FinishResolve`, so the
final identity check also runs inside the single implementation. Both controls stay on `Buy.Resolve`.
E implemented it in `3c37527` (PR 134): `DiagUI.Snapshot` keeps `ns.Buy.OpenId(o)` and `DiagUI.Resolve` calls
`ns.Buy.Resolve(outcome, snapshot.openId)` after its own check (one-argument call kept when `OpenId` is absent).

### Quote fidelity (also asked)

Checked: in the quoted state the ticket rows, the Confirm label (`Confirm N for X`) and the timer are all drawn from
`Buy.pending`, the same object `Buy:Confirm` reads (`p.quantity`, `p.total`, `p.unitPrice`, `p.at`). The units box is
hidden from Ask price until the quote ends, so it cannot disagree. A requote (`COMMODITY_PRICE_UPDATED`) redraws
the label before Confirm can be clicked again. Confirm is dimmed at `age > QUOTE_MAX_AGE`, the same comparison as the
refusal inside `Buy:Confirm`, which stays in place; the 1 s ticker can leave it lit for under a second past the
limit, and the click is then refused by the guard.

**One divergence found and fixed:** *Ask price again* re-asked with the hidden units box, which `Refresh` may reset
when the wanted count changes. It now re-asks the units of the expired quote on screen (Buy:Start still checks them).

### Regression tests (8 new, `ResolveIdentityTest`, `QuoteFidelityTest`)

Stale choice after resolution elsewhere and a new UNKNOWN (screen drops it; racing click records nothing);
`Buy.Resolve` with a wrong / right identity; `/pbf buy bought` unchanged; identity across `/reload` and for a record
without `seq`; `BeginResolve` refuses with nothing open, while buying and for a bad outcome; a second step-2 click
records nothing; resolving never calls a purchase function; the ticket shows the quote Confirm sends, including after
a requote; *Ask price again* uses the expired quote's units. Golden UI-vs-API tests unchanged and passing.

### Residual limitations

- The identity proves which *record* is answered, not what happened in the game: the answer remains the player's.
- `/pbf buy bought|failed` acts on the purchase open at the moment it is typed (it is a single typed step).
- Nothing tested in game; mock/offline evidence only (in-game plan §9).
