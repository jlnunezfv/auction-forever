# 35 — 10G.2-F1 Sell UX redesign

## Status (brief §63)

| Field | Value |
|---|---|
| Workstream | 10G.2-F1 Sell UX |
| Branch | `claude/project-thread-wo3pv9` (stands in for `claude/10g2f1-sell-ux`: the session may push only to this branch) |
| Baseline | main `44b8eb9` (PR 126 merged) |
| Status | **Awaiting Product Owner design feedback** |
| Scope done | current-state audit, 3 layouts compared, recommended layout, 12 state mockups, interaction counts |
| Remaining | layout lock after PO feedback; implementation in `UI.lua` (+ new `SellUI*.lua` if needed); golden tests; in-game usability plan |
| Dependencies | design system (report 31, `Style.lua` by the programme coordinator); Scanner strip contract from F3 (`AuctionForeverScanner_API.apiVersion = 2`, `StripLine`); test strip from TestUI (coordinator) |
| Shared files | none changed yet. Planned: `Core.lua` / `.toc` one-line appends only |
| PR | none yet (opened with the implementation, kept unmerged until independent review and PO approval) |
| CI | not run (docs and mockups only) |
| Operational acceptance | not started |

Mockups (PROTOTYPES, not game screenshots): `docs/audit/ux/f1/` (`f1_sell_mockups.html`, built by `build_f1_mockups.py`, rendered by `render_f1.js`):
`f1_00_today` (audit) · `f1_01_layouts` (three layouts) · `f1_02_commodity` · `f1_03_gear` · `f1_04_wait` · `f1_05_states` (override, other quantity, no chance, stale data, no app data, own auctions, post pending, post failed) · `f1_06_test_panel` · `f1_07_conventions` · `f1_08_clicks`.
The earlier combined drafts `docs/audit/ux/f01_*`–`f08_*` are superseded for Sell by this folder; F2 and F3 own the Buy and Scanner drafts.

## 1. Problem

The Sell tab works, but the player must assemble the decision from several places: the decision line reflects the typed price, the app's own recommendation sits in a hidden card, deposit and warnings share one truncated line, settings push the tab down, and the result of a post (listed or refused) is not shown. The goal is a faster, clearer everyday sale with the economic engine untouched.

## 2. Current-state audit (UI.lua 2.11.0)

| # | Finding | Evidence |
|---|---|---|
| 1 | Settings are a box that pushes the bag list and detail down; changing *Sell within* takes 3 clicks (Settings, value, Close). | `CreateSettingsBar`, `ToggleSettings`, `PlaceContent` |
| 2 | The bar uses two rows (48 px); the second is the scanner strip with two buttons and a long text. | `CreateSettingsBar` row 2 |
| 3 | The decision line is built from the **typed** price and quantity (`UI.Decision(entry, d.money:Get(), qty…)`). The app's recommendation itself is only in the Details card; when the player types a price, *Why* becomes "your price" and the recommendation leaves the screen. | `RefreshDecision`, `money` OnChanged |
| 4 | *Details* shows the card and moves the auctions list down; rows disappear (`FitRows`). | `PlaceAuctions` |
| 5 | The Post button changes its words and tint with the advice ("Post now" green, "Post (wait)" orange). Action and advice are mixed, and the tint is a nudge. | `POST_TONES`, `RefreshPostTone` |
| 6 | Price source buttons and the duration share one row; the duration is a button that cycles (1–3 clicks, right-click resets). | `CreateDetail` post row 2 |
| 7 | Duration, total, deposit, "above the app's maximum" and the stack warning share one line cut with "…"; the warning can be invisible without hovering. | `RefreshTotals` |
| 8 | Own auctions appear only as "You" in the seller column; the "you have N listed" note is inside the hidden card. | `SellBlocks` (`e.mine`) |
| 9 | After Post the tab and chat say "Posted N x …" when the call is **sent**. The server's answer (`AUCTION_HOUSE_AUCTION_CREATED`) or a refusal (`AUCTION_HOUSE_SHOW_ERROR`) is seen only by the journal. | `Post:Post`, `Journal.lua` |
| 10 | Gear and commodities share one hierarchy; for gear the "chance" is the item + suffix history, explained only in the card. | `SellBlocks`, `Data.VariantText` |
| 11 | Good and kept: chance only where estimated for this price/quantity/horizon (`Data.ChanceFor`, PR 4); WAIT says how long; sell queue + auto-next; click an auction to undercut. | |

Most frequent journeys (from the sell queue design and the journal): (J1) post the next queued commodity at the suggestion; (J2) post with a typed price; (J3) decide to wait; (J4) post gear one by one.

## 3. Research questions and hypotheses

| Q | Hypothesis (falsifiable) | How it is checked | Alternative explanation |
|---|---|---|---|
| Q1 | Showing the recommendation and the post terms side by side reduces posts at an unintended price. | In-game session: count corrections after Post (cancel + repost) before/after; journal `override` share unchanged by layout alone | Fewer corrections could come from fewer posts in the session |
| Q2 | Most card numbers are not needed before Post. | Count how often the Prices/My history tabs are opened per post in the session | Players may not open them because they don't know they exist (check by asking) |
| Q3 | Interactions per task fall for settings and duration, not for the main Post path. | Counts in `f1_08_clicks`, then measured in game | — |
| Q4 | A post-result line removes uncertainty about whether a post went through. | Session: player asked "was it listed?" without opening other tabs | The game's own chat line may already suffice |
| Q5 | Gear needs a different hierarchy. | Compare time per gear post vs commodity post | Gear may simply take longer for other reasons (more checking of stats) |

Contrary findings count as much as supporting ones; the layout is not locked until the PO has seen it.

## 4. Layouts compared (`f1_01_layouts`)

* **A · Decision stack** (refine today): smallest change; recommendation and terms 200 px apart; warnings squeeze the auctions.
* **B · Order ticket** (recommended): bags | recommendation + evidence tabs | *Your post* ticket with terms, warnings and Post. Recommendation vs actual terms are separated by place, not only by colour; warnings never move the evidence.
* **C · Queue runner**: fastest for long queues; poor for bags outside the queue and for gear. Possible later "queue mode".

## 5. Recommended design (layout B)

* **Top bar (24 px):** chips *Price ▾ · Sell within ▾ · Duration ▾ · market*; data age dot + words; ⚙ (full Settings page, owned by E) and AF. Each chip opens a small menu.
* **Left (214 px):** bag search (new, small), sell queue first, classes, *Priced only*.
* **Middle:** item; **"The app recommends"** box (verb, price, horizon, chance only where estimated, cheapest live); evidence tabs *Auctions · Prices · My history · Why* (the current card split into tabs, same numbers, same functions).
* **Right, "Your post":** quantity (of N, Max), unit price, source links (Suggested · Last · Flip), duration (segmented Auto/2/8/24 h, the advice shown under it), total, deposit, net after cut, one line comparing to the app's price, warnings as stacked notes, **Post** (one colour, says why it is off), post status line.
* **Footer (20 px):** scanner line from the Scanner addon (F3 contract), with fallback to today's `UI.ScannerLine`.
* **States:** `f1_02`–`f1_06` (standard commodity, gear, WAIT, override, other quantity, no chance, stale data, no app data, own auctions, post pending, post failed, Test Center visible).

## 6. Safety and semantic constraints (unchanged)

No change to `Data.Suggest`, price modes, floors, craft floor, `Data.ChanceFor`, `Data.Timing`, duration advice, `Post.Plan` / `Post:Post` / warning dialog hook, journal capture, sell queue rules. Post stays one explicit click; no auto-post, no auto-retry. WAIT leaves the price empty; a typed price is posted and journaled as today. No estimate is shown as observed (tags *live / estimated / not recorded*).

The post status line only **reads** events the addon already receives (`POST_SENT`, `AUCTION_CREATED`, `AUCTION_HOUSE_SHOW_ERROR`); attribution of an error to the post follows the journal's existing rule and is shown as "refused" only when the journal would mark it so.

## 7. Acceptance criteria

1. Golden behavioural-equivalence tests: for a fixed set of items/settings/live auctions, the price, quantity, duration, deposit and the arguments of every Post call are identical before and after (`addon/tests`).
2. Every value now in the card is reachable in at most one click (tab), none hidden behind truncation.
3. No text cut off at UI scale 0.64–1.15 in the mock renderer; checked again in game.
4. Recommendation and post terms visible together in every state of `f1_02`–`f1_06`.
5. In-game usability session (§9) done; measured counts reported, not claimed from mockups.

## 8. Risks

* Three columns at 800 px: the middle is ~330 px; long item names cut with tooltip. Mitigation: verified in mock renderer, checked in game.
* Changing the Post button tint removes a cue some players may rely on. The advice stays in the recommendation box.
* The scanner footer depends on F3's contract; fallback keeps today's line.
* WAIT is orange today; the programme's design system reserves orange for warnings. Needs one decision (see open questions).

## 9. In-game usability plan (after implementation, release session)

Tasks J1–J4 on real items, with the measures of doc 27 §17.10 (clicks, slash commands, active time, corrections), at the player's UI scale, with the Test Center panel open once (TC-04 overlap check). Compared with the same tasks on 2.11.0 recorded first.

## 10. Residual limitations

Counts in `f1_08_clicks` are from code, not measurements. Mockups approximate the game's fonts and textures. The post failure text depends on the game's error codes, which are not documented for Forever.

## 11. Open questions for the Product Owner

1. Layout B (order ticket) as the direction?
2. Post button: one colour always, advice only in the recommendation box?
3. WAIT colour: keep orange (today) or another colour, since orange means "warning" in the design system?
4. Scanner as a one-line footer of the Sell tab?
5. A search box over the bag list (new)?
