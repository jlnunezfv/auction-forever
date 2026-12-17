# 35 — 10G.2-F1 Sell UX redesign

## Status (brief §63)

| Field | Value |
|---|---|
| Workstream | 10G.2-F1 Sell UX |
| Branch | `claude/project-thread-wo3pv9` (stands in for `claude/10g2f1-sell-ux`: the session may push only to this branch) |
| Baseline | main `44b8eb9` (PR 126 merged) |
| Status | **Review findings P0-110 and P1-111 corrected (§13), awaiting focused independent review** (PR unmerged; nothing tested in game) |
| Scope done | audit, 3 layouts, recommended layout, 12 state mockups, click counts; PO decisions 16-12 applied; layout B built in `UI.lua`; golden behaviour test; Scanner API v2 line with fallback |
| Remaining | independent review; PO approval; in-game usability session (§9) after merge and deployment |
| Dependencies | design system `Style.lua` and the shell (PR 129, merged to main c518144; main merged into this branch 5832ca0, so the PR diff is F1 only); F3 Scanner API v2 (PR #127, used when present, fallback otherwise); TestUI.StripLine (not used: the test panel docks outside the frame, §12.13) |
| Shared files | `UI.lua` (owned by F1). `broker_mock.lua`: +2 lines (LockHighlight/UnlockHighlight state). No change to `Core.lua`, `.toc`, `Data.lua`, `Post.lua`, `Queue.lua`, journal |
| PR | see the PR on this branch (unmerged) |
| CI | addon suite 473 tests green locally (`python -m unittest discover -s addon/tests`) |
| Operational acceptance | not started (needs the game) |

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
* **Right, "Your post":** quantity (of N, Max), unit price, source links (Suggested · Last · Flip), duration (segmented Auto/2/8/24 h, the advice shown under it), total, deposit, net after cut, one line comparing to the app's price, warnings as stacked notes starting with `[!]` / `[X]`, **Post** (always the word "Post"; green for SELL, orange for WAIT; says why only when it cannot post, e.g. "Type a price"), post status line.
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
* Post keeps the advice tint (PO decision): a player could read orange as "blocked". Mitigation: the button always says "Post" and stays enabled; the reason is in the recommendation box.
* The scanner footer depends on F3's contract; fallback keeps today's line.
* WAIT stays orange (PO decision) while orange also means "warning" in the design system; warnings always carry `[!]` and words, so the two are told apart without colour.

## 9. In-game usability plan (after implementation, release session)

Tasks J1–J4 on real items, with the measures of doc 27 §17.10 (clicks, slash commands, active time, corrections), at the player's UI scale, with the Test Center panel open once (TC-04 overlap check). Compared with the same tasks on 2.11.0 recorded first.

## 10. Residual limitations

Counts in `f1_08_clicks` are from code, not measurements. Mockups approximate the game's fonts and textures. The post failure text depends on the game's error codes, which are not documented for Forever.

## 11. Product Owner decisions (16-12, "Del sell: 1 si, 2 distintos colores, 3 naranja, 4 si, 5 si")

1. Layout B (order ticket): **yes**.
2. Post button: **distinct colours** (green SELL, orange WAIT). Clarified with the design system (report 31): Post always says "Post" and the advice never disables it.
3. WAIT colour: **orange**.
4. Scanner as a one-line footer: **yes**.
5. Bag search box: **yes**.

## 12. Implementation report (brief §64)

### 12.1 Executive summary
The Sell tab is rebuilt as layout B in `UI.lua`: settings chips on one bar, bag search, "The app recommends" box over evidence tabs, a "Your post" ticket with everything Post will send, a post status line and a one-line scanner footer. A golden test recorded on unchanged main shows the suggestions and Post calls are identical. Nothing is tested in game yet.

### 12.2 Strategic objective
Faster, clearer everyday selling with the recommendation and the actual post terms visible together, without touching the economic engine (brief Part V, §36).

### 12.3 Current-state findings
§2 (findings 1–11). Two more found while building: `Diag.PostPlan` ignores the per-post duration override (pre-existing, E's area, reported to E, not changed here); the preview renderer (`layout.py`) draws text unclipped, so long lines look overlapped in previews while the game cuts them (nowrap lines with fixed width).

### 12.4 Implemented solution
* **Bar** (`CreateSettingsBar`): Settings (opens the existing settings box, unchanged), chips *Price*, *Sell within*, *Duration* (`UI.CHIPS`, `UI:OpenChipMenu`, each choice calls the existing `ns.SetSetting`), market and data age (`UI.DataAgeText`: `[X] No app prices`, `[!] prices N old` past 24 h).
* **Bag list** (214 px, was 270): search box (`UI.bagFilter`, `UI.MatchesFilter`, `UI.FilterItems`, opens hidden sections while filtering), Rescan, Priced only.
* **Middle** (`CreateDetail`): item, **The app recommends** (decision and Why from `UI.Decision` with the *suggested* price and quantity, not the typed ones; hover = full card), tabs *Auctions · Prices · My history* (`UI.EV_TABS`, `UI:ShowEvidence`; same blocks as the old card, split with `UI.SplitBlocks` / `UI.HistoryBlocks`).
* **Your post** (`CreateTicket`): quantity of N + Max, unit price, Suggested / Last price / Flip price, duration buttons Auto/2/8/24 h (`UI:SetPostDuration`, per post only, reset for the next item), Total, Deposit (lost if unsold), You get after the cut, a line against the suggestion (`UI.VsSuggestion`), up to 4 notes (`UI.TicketNotes`: problem `[X]`, stale `[!]`, above max `[!]`, stack warning `[!]`, own listed, chance or "Chance not estimated for N at P"), **Post**, status line.
* **Post status** (`UI.POST_STATUS`, `UI:SetPostStatus`): bound to one post; Listed / Refused only with exact attribution, otherwise sent or unknown (§13.1, superseding the first version, which used any created auction and a 30 s error window). Read only; no retry.
* **Footer**: Scanner line. With `AuctionForeverScanner_API.apiVersion >= 2`, `UI.ScannerLineV2` draws `Style.StatusText(kind, word)` + the Scanner's text (+ progress %), the two buttons show the Scanner's `action` / `secondary` and run them with `Run(id)`; a click on the line calls `OpenDetails()`. Otherwise (or if `StripLine` fails) the old `UI.ScannerLine` with Scan now / Send to the app.

### 12.5 Architectural changes
All in `UI.lua`. No new files, no new SavedVariables (the search text and the duration override live in memory only). No new events registered beyond the three post events the tab now listens to.

### 12.6 Data-contract changes
None to the app or SavedVariables. Consumes the F3 Scanner API v2 contract read-only (`StripLine`, `Run`, `OpenDetails`, `Status` for the house switch).

### 12.7 UX changes
See §5 and the mockups `f1_02`–`f1_06` (updated to the PO decisions: Post green/orange, label "Post", `[!]` warnings). Text changes: "Send to the app (reloads the game UI)" → "Send to the app" (the tooltip says it reloads); the Post button no longer says "Post now" / "Post (wait)" but always "Post" (tint kept).

### 12.8 Evidence supporting the implementation
Golden behaviour test (§12.9); layout solver previews (`addon/tests/layout.py`, `PREVIEW_DIR`) for 8 states: simple, details, wait, wait details, queue, settings open, craft, empty, with no overlap reported by the solver; mockups.

### 12.9 Regression tests
* `addon/tests/test_sell_golden.py` + `sell_golden.json`, **recorded on main 44b8eb9 before the redesign** (commit 251f1da): 10 scenarios (default commodity, live undercut, WAIT then typed price, typed override, duration override, warning dialog, app mode, undercut %, sell within 24 h, Settings duration 2 h). For each: suggested price and quantity, decision verb, and the exact arguments of every Post call (item, quantity, unit price, duration). Passes unchanged after the redesign.
* Updated: `test_price_broker.py` (duration buttons, flip vs suggestion), `test_sell_queue.py` (tabs, chips, footer, Scanner v2 line, actions and fallback), `test_layout.py` (overlap rules for the three columns, notes above Post).
* Full addon suite: **449 tests, OK**.

### 12.10 Integration tests
Scanner API v2 against a mock of the contract (`test_scanner_api_v2_line_and_actions`), including fallback when `StripLine` errors. Not yet run against the real F3 branch combined; the combined run is part of the rebased-combination step before release (report 38). `git merge-tree` with current main: clean.

### 12.11 Performance measurements
Mock only (lupa, not the game): `RefreshDetail` 0.56 ms per call; filter + `RefreshBagRows` with 123 bag items 0.15 ms per keystroke. The footer refresh stays once per second as before. No SavedVariables growth.

### 12.12 Expected discoveries and actual findings
Expected: the decision line had to move to the suggested values without changing any suggestion; confirmed by the golden test. Found: `Diag.PostPlan` ignores the duration override (§12.3); the mock returned a function for unknown fields, so highlight assertions needed a real `LockHighlight` state in the mock.

### 12.13 Remaining limitations
* Nothing tested in the game: fonts, real widths at the player's UI scale and the auction-house error texts are unverified.
* The test strip (`TestUI.StripLine`) is not drawn in the Sell tab: the Test Center panel docks outside the frame, so the Sell layout needs no room for it. If the PO wants the strip inside, it is one line above the recommendation box.
* "Listed" needs idMatch "single" and "Refused" needs the journal's one-post-waiting rule; bursts of posts, foreign posts and purchases end as "not confirmed" (unknown), by design (§13.1).
* Advice colours come from `ns.Style.advice` (coordinator af688ec, cherry-picked): the SELL/WAIT words via `Style.AdviceText`, the Post tint and the bag-list WAIT price via `Style.color`. Other literal colours in `UI.lua` (scanner fallback line, muted greys) are not yet tokens; cosmetic, left for the release pass.

### 12.14 In-game acceptance plan
§9, after merge and deployment, in this order: (1) open the auction house at real scale, check no text overflows and no Blizzard/other-addon tab is covered; (2) J1 sell a queued commodity at the suggestion; (3) J2 WAIT item: type a price and post, check the journal records the override; (4) J3 change Sell within and Duration from the chips; (5) J4 search the bags; (6) watch the status line through dialog → sent → listed, and one refused post (not enough gold) if it happens naturally; (7) Scanner line: Scan now / Send to the app from the footer; (8) TC-04 with the Test Center panel open. Count clicks against `f1_08_clicks`.

### 12.15 Deployment and rollback considerations
Addon-only change, no data migration, no SavedVariables change: rollback = install the previous Price Broker zip. No version bump here (release PR, report 38).

### 12.16 What has not changed
`Data.Suggest`, price modes, floors, craft-cost floor, `Data.ChanceFor`, `Data.Timing`, duration advice, WAIT semantics (empty price, typed price posted and journaled as override), `Post.Plan` / `Post:Post` / the warning dialog hook, journal capture and attribution, sell queue rules and auto-next, Settings values and their storage, the settings box itself, Buy tab, Scanner addon, app code.

## 13. Independent review 17-12 (PR 132 at 4abe886): findings and corrections

### 13.1 P0-110 Posting status attribution: **Confirmed**

Evidence (4abe886, `UI.lua`): the `AUCTION_CREATED` handler set "listed" whenever the shown status was "sent", for any auction the game created (another addon's, the Blizzard Sell tab's, an earlier post of ours); the `AUCTION_HOUSE_SHOW_ERROR` handler set "error" for any error within `POST_ERROR_WINDOW` (30 s), including a purchase's. Reproduction: post A, post B, the game creates A's auction: B showed "Listed" (test `test_created_auction_of_an_earlier_post_does_not_list_this_one`).

Correction (minimal; no change to Post.lua, Journal.lua, the post log or the journal contract):
* `UI.postWatch` binds the status to one post: set in `DoPost` before sending (POST_SENT can come before `Post:Post` returns), then `UI:BindSentPost(p)` on POST_SENT keeps the post table and its post log entry (the entry `Log` wrote just before, checked by `seq`, item, quantity and unit price; with a dialog, only the post that dialog holds).
* Listed: `UI.PostCreatedResult`: only when the watched entry got the auction id with `idMatch == "single"` from `Post.NoteAuctionID` (the existing rule that confirms a decision in the journal). Another match (same, fifo, foreign) → unknown; the id given to another post → still sent.
* Refused: `UI.PostErrorResult`: "failed" only when the watched post is the only post of ours waiting in `Post.ID_WINDOW`, no purchase is open and nothing foreign posted (the rule of `Journal.AuctionError`); else unknown; nothing once the post was answered.
* `UI:CheckPostStatus` (footer timer, 1 s): no answer within `Post.ID_WINDOW` (60 s) → unknown ("no answer"); a dialog closed or expired without accepting → unknown ("Not posted"). A later created auction does not turn an unknown back into Listed.
* The sell queue moving to the next item keeps the status of the posted item (texts name the posted item and quantity).
* States: sending, dialog, sent, listed `[OK]`, failed `[X]`, unknown `[?]`, refused `[X]` (Post said no), colours from `ns.Style`.

Tests (`addon/tests/test_sell_status.py`, 12): single post listed; foreign post → unknown; earlier post's auction does not list this one, later fifo guess → unknown; error with one post waiting → failed; error during a purchase → unknown; error with two posts waiting → unknown; error after listed changes nothing; timeout → unknown and stays unknown; dialog accepted → sent → listed; dialog cancelled → not posted; refused by Post; queue advance keeps the posted item.

### 13.2 P1-111 Recommendation versus actual posting terms: **Confirmed**

Evidence (4abe886): `RefreshDetail` set `recQuantity` to the bag count when no sell-queue units, and `RefreshDecision` showed "SELL 27 at …", a chance for 27 and "~X after the cut" as if 27 were recommended; `RefreshDecision` used the ticket's duration override for the box's chance (your duration rewrote the recommendation); `TicketChance` lacked the gear variant-history wording; `TicketNotes` dropped notes past 4 silently; ticket notes used Card's older orange/red, not Style.

Correction:
* `UI:RecommendedQuantity`: only the sell queue's units left (the quantity `Journal.Recommend` already records); otherwise nil. With one, the box says "SELL 10 at P … (units from your sell queue)" with its chance; without, `UI.DecisionHeadline`: "SELL at P each · sell within 8 h", no quantity, no chance, no proceeds.
* The box always uses the Settings duration (Auto = app advice), the suggested price and the recommended quantity; ticket edits (quantity, price, duration buttons, auction click, Last/Flip) never change it (tests).
* The chance is in the ticket for the post's own terms: "Chance for this post (N at P, H h listing): X % in W h (source, estimated)", else "Chance not estimated for N at P", and for gear the variant history worded as not a chance at this price (review P1-10 semantics kept).
* Proceeds: "If all sell, after the 5 % cut" in the ticket; "~X after the cut if all sell" where `UI.Decision` shows it.
* Notes: all notes kept in order of importance; past `UI.MAX_NOTES` the last line says "N more notes: hover here", prefixed `[!]` in warning colour when a hidden one is a warning; the tooltip lists all. Colours `error`, `warning`, `info`, `muted`, `text` from `ns.Style` (added to `Card.COLORS` under those names; existing names unchanged for other cards). Literal colours introduced by F1 (data age, separators, problem line) now use `ns.Style.Wrap`.
* Post label and advice colours (PO decision) and the disabled reasons ("Type a price", "Set quantity") are unchanged.

Tests: `test_sell_status.py` (5: queue units are the recommended quantity and ticket edits never rewrite the box; bag quantity not shown as recommended; typed price keeps the recommendation; ticket chance states its terms, gear history is not a chance; hidden warnings reachable) and the updated `test_decision_and_why_lines`.

### 13.3 Golden equivalence and suite

The ten-scenario golden test (`test_sell_golden.py`, recorded on 44b8eb9) passes unchanged: suggestions, filled-in price/quantity/duration and every Post call are the same. Full addon suite: 473 tests OK (after B1–B3).

### 13.4 Expected discoveries

* "The new interface improves clarity without altering economic decisions": supported by the golden test; clarity itself is unmeasured until the in-game session.
* "Execution feedback requires stricter attribution than a generic event": confirmed (13.1). Contrary evidence looked for: none; the stricter rule shows more "not confirmed" in bursts of posts, which is the honest state.
* "Recommendation quantity and default posting quantity are not the same concept": confirmed. The engine itself already kept them apart (the journal records a quantity only for sell-queue units); only the display merged them. Note: for commodities the wall rule reads the typed quantity (`UI.SuggestContext`), so the suggested *price* can depend on the ticket's quantity; that is pre-existing engine behaviour, left unchanged (no economic change allowed), and the box still shows the suggestion, not your price.

### 13.4b Focused check of 53ca9ac: B1–B3

* **B1 (P1) status left at "Sending...": Confirmed.** `AfterPost` of a sell-queue post accepted later in the game's dialog set `UI.advanced`; the next `DoPost` saw it and set no status, so a refused post showed "Sending..." and a sent, non-queued post stayed "Sending..." even once listed. Fix: `DoPost` clears `advanced` before sending; `AfterPost` sets it, and changes the status line, only for the watched post (`postWatch.post == p`). Tests `test_refused_post_after_a_dialog_post_of_the_queue_is_not_left_sending` and `test_sent_post_after_a_dialog_post_of_the_queue_is_listed`: both fail on 53ca9ac, pass now.
* **B2 (P2) wording of an untraceable error: Confirmed.** Purchases and cancels in Blizzard's own tabs are not seen by the foreign-post hook, so "refused, nothing was listed" claimed too much. The state stays `failed` (the journal's rule), worded "The auction house showed an error just after N x Item: it was probably not listed. Check the Auctions tab."
* **B3 (P2) `PostErrorResult` returned unknown for an answered post: Confirmed** (`e and nil or "unknown"` is always "unknown"). Fixed: no entry, unknown; entry with an auction id, nil. Test `test_error_result_without_a_log_entry_is_unknown`.

### 13.5 Residual limitations

Nothing tested in game. If `Post.NoteAuctionID` never gets an id (the game does not send `AUCTION_HOUSE_AUCTION_CREATED` on Forever for some post kinds), every post ends as "not confirmed" after 60 s; to be checked in the in-game session. The old bag-list and scanner fallback colours remain literals (pre-existing, not introduced by F1).
