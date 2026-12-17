# 31 — 10G.2 programme coordination and the shared UX design system

Programme brief: the Product Owner's "10G.2 Parallel Development Programme" (16-12-2026). Branch plan and ownership: report 29 (revision 2). Baseline: `main` at `44b8eb9` (PR 126 merged).

**Status: Audit and design.** This report defines conventions and one small, behaviour-neutral code change: `Style.lua` and four extension points in the Auction Forever window shell. Nothing here changes pricing, posting, buying, scanning or the journal. The mockups are prototypes, not in-game screenshots. None of this has been checked in WoW Forever. The PR stays open until independent review and the Product Owner's explicit approval.

## 1. Why one design system

Today the two addons use 16 ad-hoc colour escapes (`|cffff6060` alone appears 18 times), six game font templates chosen file by file, and three meanings for orange: warning, the WAIT advice, and "controls that change state" (E's first draft). The PO kept the first two (§6) and the third is dropped. The workstreams F1 (Sell), F2 (Buy), F3 (Scanner), E (Diagnostics & Settings), D (Synchronization) and C (Verdicts) are drawing their interfaces at the same time. Without one vocabulary they would drift apart in the first week.

The system below is a set of rules and tokens, not a widget library. Each addon owns its own frames. They share only a copy of the tokens (`Style.lua`), so neither addon needs the other installed (brief §7).

## 2. Shell extension points (AFWindow.lua)

Report 29 §2 made the Auction Forever window the shell that later deliveries plug into. Three needs came up in the first hour of the programme, and all three would otherwise have meant editing or wrapping `AFWindow.lua` from several branches:

| Extension | For | Contract |
|---|---|---|
| `AF.ReplaceSection(id, title, order, build, refresh)` | E (Diagnostics, Settings pages) | Takes over a page. A page that was already built is dropped and built again; the shown page is rebuilt at once. Returns true. `RegisterSection` still refuses duplicate ids. |
| `AF.AddOverviewLines(id, fn)` | D (one sync line), later others | `fn()` returns a list of lines, added after the built-in Overview lines in registration order. A failing provider is counted in `AF.errors` and skipped. One provider per id. |
| `AF.RegisterCommand(word, fn, help)` | D (`/af sync`), E, others | Adds an `/af` word (case-insensitive). Built-in words cannot be taken. The help text is listed with the built-in commands. |
| `SettingsRegistry`: kinds `number` (`min`, `max`, optional `step`) and `readonly`; optional `level` (`basic` / `advanced`, default `basic`) and `scope` (`character` / `account` / `scanner` / `app`; default `character` for per-character keys, else `account`); optional `get(def)` and `set(def, value) -> ok, why` for any kind (the owner of the value, such as the event trace, the journal or the Scanner, reads and writes it); `choices` may be a function; `Registry.Get(key) -> value, state, why`, `Registry.Choices(def) -> list, why` | E | `Register` refuses unknown kinds, levels or scopes, a number whose `min`, `max` or `step` is not finite (or `step` ≤ 0), and a non-function `get`/`set`. `Get` keeps `false` as a value and tells apart `ok`, `missing` and `error` (getter failed); the page shows a failed read as "Unavailable" and a missing one as "Not set", never as Off. `Set` is strict (P1-102): a toggle takes only `true`/`false`; a number must be finite, in range and on its step (refused, never rounded or clamped); a choice must be one of the choices offered now (a failing choices function refuses with its reason); an owner's `set` must answer exactly `true`. Any refusal returns `false, why` and leaves the value as it was. `SETTINGS_CHANGED` fires after an owner's successful `set`. |

Workstreams that need these before this PR merges cherry-pick its shell commit; git applies the identical change cleanly when the PRs meet. Wrapping `AF.OverviewLines`, `AF.Slash` or `SlashCmdList.AUCTIONFOREVERWINDOW` is not allowed: two wrappers from two branches break each other silently.

## 3. Tokens (`Style.lua`, style version 1)

### 3.1 Where they live

The same file is `addon/PriceBrokerForever/Style.lua` and `addon/AuctionForeverScanner/Style.lua`. It is the first file in each TOC and is exposed as `ns.Style`. The test `addon/tests/test_style.py` fails if the two copies differ. Only the programme coordinator changes it. A workstream that needs a new token asks; it does not add a local colour.

### 3.2 Colours

| Token | Hex | Meaning | Use for text? |
|---|---|---|---|
| `bg` | 0d0b08 | Window background | – |
| `panel` | 16130e | Panels, cards | – |
| `raised` | 2a241a | Chips, the selected row, expandable headers | – |
| `edge` | 5a4a2a | Borders, dividers | – |
| `gold` | f2c55c | Titles, the one primary action, the selected item | yes |
| `text` | e8e2d4 | Body text, numbers | yes |
| `muted` | 9a917e | Labels, secondary values, help | yes |
| `disabled` | 6b6457 | Disabled controls only (never the only cue) | no |
| `ok` | 4fd16a | Done, received, within limits, the SELL advice | yes |
| `warning` | f0a030 | Needs attention; the player can go on. Also the WAIT advice (PO decision, §6) | yes |
| `error` | ff6464 | Blocked, failed, refused, an UNKNOWN purchase | yes |
| `info` | 6aa8ff | Information, pending work, links to details | yes |

### 3.3 Contrast

These are WCAG 2 contrast ratios against `panel`, computed in `test_style.py`, which requires at least 4.5:1:

| Colour | Ratio |
|---|---|
| text | 14.3 |
| gold | 11.4 |
| ok | 9.4 |
| warning | 8.6 |
| info | 7.6 |
| error | 6.4 |
| muted | 5.9 |
| disabled | 3.2 (deliberately low; never carries information alone) |

The game draws text with an outline and shadow, so these are conservative. They are not a substitute for reading the text at the player's UI scale in the game.

### 3.4 Status never by colour alone

Every state has a colour, a word and an ASCII mark: `[OK] Ready`, `[i] Info`, `[...] Pending`, `[!] Attention`, `[X] Blocked`, `[?] Unknown`, `[-] Off`. Build them with `Style.StatusText(kind, word)`. Where a frame has room, add the dot texture of `Style.status[kind].dot` beside the word.

The marks are plain characters on purpose. The game's default fonts have no dependable symbol glyphs (●, ✓, ⚠ may render as boxes, depending on the client language), so a symbol is never the only carrier. The six marks are distinct, so a colour-blind player, or a screenshot in greyscale, still tells the states apart.

### 3.5 Typography

Use the game's font templates only, which follow the player's UI scale and client language:

| Role | Template |
|---|---|
| title | GameFontNormalLarge |
| heading | GameFontNormal (gold) |
| body | GameFontHighlight (white; decision values) |
| small | GameFontHighlightSmall (rows, terms, most text) |
| label | GameFontNormalSmall (field labels) |
| muted | GameFontDisableSmall (help, secondary) |

Rules:
- No custom font files.
- Numbers in a column are right-aligned.
- Money is always shown with the game's coin format: the existing `ns.FormatMoney`, never a bare number of copper.

### 3.6 Spacing and sizes

- Spacing is on a 4-unit grid: `xs` 2, `s` 4, `m` 8, `l` 12, `xl` 16.
- Sizes: list row 18, button 22 (narrowest 64), window title bar 26, expandable header 20, row icon 16, selected-item icon 30.
- All sizes are UI units, so they scale with the player's UI scale. A layout must fit the auction house content area (about 800 × 538 at scale 1) without overlapping Blizzard's own buttons.

## 4. Conventions

### 4.1 Information hierarchy: three layers

Every trading view has three layers, in this order on screen:

1. **Decision.** What the advice is (SELL / WAIT, or BUY / SKIP), in one line with its reason. Use the advice word in its colour plus its mark, never colour alone. A probability is shown only when the model produced it for exactly that price, quantity and horizon. Otherwise the line says "not estimated for this price".
2. **Your action's terms.** What will actually happen if the player presses the primary button: unit price, quantity, duration or quote, total, deposit or cost, limits. These are the player's terms, labelled "Your post" or "Your purchase". They are never mixed with the recommendation: when the player overrides a value, the recommended value stays visible beside it, marked "recommended".
3. **Evidence on demand.** Market depth, history, own results, competitors, statistics and technical details sit in expandable sections, closed by default. A closed section shows a one-line summary. Opening it never moves the primary button.

This keeps the approved decision-first architecture of report 27. It does not remove information: everything visible today stays reachable in at most one click from the view where it is visible now.

### 4.2 Advice and warnings are different things

`Style.advice` and `Style.AdviceText(advice)` carry this rule in code: SELL in `ok`, WAIT in `warning` orange, as a word, never with the `[!]` mark.

- **Advice** (SELL, WAIT, BUY, SKIP) is a recommendation. SELL is `ok`. WAIT is orange (`warning` colour), as today: Product Owner decision of 16-12-2026 18:48 UTC. Because WAIT and warnings share a colour, they never share a mark: WAIT is always the word WAIT (with its reason), a warning line always starts with `[!]`. Colour is never the only cue.
- Apart from WAIT, the orange `warning` colour is for conditions that need attention: stale data, missing estimate, own competing auction, a quote about to expire. A warning line starts with `[!]` and says what to do: "[!] Prices are 3 h old — the app has not written new ones. Import in the app, then /reload."
- **The Post button follows the advice colour** (green for SELL, orange for WAIT): Product Owner decision of 16-12-2026 18:48 UTC. The button label never changes and it is never disabled by the advice: the player still decides. Other primary buttons (Buy, Confirm, Scan) keep the neutral gold style.

### 4.3 Estimates are labelled

Values shown to the player carry their kind where it is not obvious:
- **live**: read now from the auction house;
- **estimated**: a model's output;
- **not recorded**: the data does not exist, which is different from zero.

A daily budget or any figure that is not enforced is shown as information, never drawn as a check or a limit (F2's finding: the budget is display-only and is not a guard).

### 4.4 Buttons

- **One primary button per view**, in gold (the Post button takes the advice colour, §6): the next action, such as Post, Ask price, Confirm purchase or Start scan. Its label is a verb.
- Secondary buttons use the standard template.
- **Danger actions** (cannot be undone, or change behaviour persistently) are never primary. They always go through a confirmation (§4.7), and their label says the consequence ("Stop recording the journal").
- Protected game actions (posting, buying, the scan query) run only from the player's own click on the addon's button. Nothing is automated. A layout change must not change which click sends what.
- Disabled buttons stay visible, with the reason in their tooltip and, for the primary button, in a line next to it ("Post is off: no price yet"). A disabled primary button is never the only explanation.

### 4.5 States every view must draw

| State | Rule |
|---|---|
| Loading / waiting for the game | `[...]` plus what is awaited ("Waiting for the auction house results"). Never a blank panel. |
| Empty | Say why and what to do ("No items to sell in your bags. Items you can sell appear here."). |
| Stale data | `[!]` warning with the age and the fix. The data is still shown, marked old. |
| No data | `[?] Unknown`, not zero. Actions that need the data are disabled with the reason. |
| Pending action | `[...] Pending` with what was sent and when. No second send of the same action while pending. |
| Failed | `[X]` with the game's reason when known, and the next step. |
| UNKNOWN outcome (purchase) | `[X] Blocked`: purchases stay locked until resolved. E owns the diagnostic controls, F2 the operational screen. |
| Partial / incomplete (scan) | `[!]` with what is missing. Never drawn as complete. |

### 4.6 Expandable details

- A header row 20 high: `+` or `-`, the title, and a one-line summary on the right in `muted`.
- Open or closed state is remembered per section in the addon's saved variables (account-wide).
- Closed by default, except a section the player opened last time.
- Expanding inside a scroll frame never pushes the primary button off screen. The button lives outside the scrolling area.

### 4.7 Tooltips and confirmations

- **Tooltips** (GameTooltip): a title, then at most three lines. They explain; they are never the only place a needed fact lives.
- **Confirmations**: a dialog (StaticPopup-style, or the addon's own modal frame) for consequential changes. Each dialog states:
  - what changes;
  - for how long;
  - how to undo it.
- The confirm button names the action, never "OK".
- The existing purchase confirmation and quote flow of Broker Buy stay exactly as they are (F2 may restyle them, not reduce them).

### 4.8 Navigation and windows

| Where | What it holds |
|---|---|
| Auction house tabs | AF-Sell and AF-Buy: every Auction Forever tab on the tab row reads `AF-` + its usual name, no space (Product Owner, 17-12-2026; replaces the Sell / Buy names and the AF Sell / AF Buy switch). Frame names unchanged; Blizzard's and other addons' tabs are never renamed. Trading only. |
| Auction Forever window (`/af`, the AF button, Options > AddOns) | Overview, Tests, Diagnostics, Settings, Sync & health. Everything that is not trading. |
| Test panel | Docked beside the auction house, or detached. Collapses to an 18-unit strip. F1 and F2 may show the run's one-line status inside their layout with `TestUI.StripLine()` (§6). |
| Scanner | Its own compact window and an optional one-line status (F3's `StripLine()` contract) that Price Broker may show when the Scanner is installed. Nothing breaks when it is not. |

Every window:
- is movable;
- is clamped to the screen;
- remembers its position;
- has a close button;
- never covers the auction house's Post, Buy or Confirm buttons or Blizzard's tabs. That is checked in the game at the player's real UI scale: a clamped frame is not proof.

### 4.9 Compact and expanded

Each trading view has a compact presentation and an expanded one:
- **Compact:** decision + terms + primary action, fitting the auction house frame at UI scale 1.0 and at the player's own scale.
- **Expanded:** adds evidence sections.

The player switches between them with one control, and the choice is remembered. The compact view is the default for F3 (pending the Product Owner's answer).

### 4.10 UI scale and text length

- Layouts are checked at UI scales 0.64, 0.8, 1.0 and 1.15.
- Text that may not fit wraps, or is cut with an ellipsis and a tooltip holding the full text. It is never silently clipped.
- Long instructions (Test Center) wrap inside a scroll area.
- Mock and off-line checks of layout are not Forever compatibility evidence. They only catch arithmetic mistakes.

### 4.11 Words

- Verbs on buttons.
- The same word for the same thing in both addons: market, price, quantity, deposit, quote, scan, saved, imported, received.
- "Reload" means the game's `/reload` and is never presented as completing synchronization (report 30 §5; D owns the seven sync states).
- English everywhere in the addons and the app.

## 5. Prototype

`docs/audit/ux/31_design_system.html` shows the tokens, status marks, buttons, the three layers on a sell card (compact and expanded), the states of §4.5 and a confirmation dialog. It is drawn inside a 800 × 538 auction house frame at scale 1. It is labelled **PROTOTYPE — not an in-game screenshot**.

## 6. Decisions (coordinator, overruled where the Product Owner decided)

1. **WAIT advice is orange** (PO, 16-12-2026 18:48 UTC, answering F1's question). This overrules the coordinator's first choice (blue `info`). Orange therefore means "WAIT" or "needs attention"; the two are told apart by the word WAIT versus the `[!]` mark.
2. **The Post button takes the advice colour** (PO, same message: "different colours"). This overrules F1's proposal of one neutral colour. The advice never disables or relabels the button.
3. Orange does not mark controls that change behaviour (E's first draft). Those controls carry the text tag "changes behaviour" and, if consequential, a confirmation.
4. The test panel stays TestUI's (owner: coordinator). F1 and F2 may show the current run as an 18-unit line inside their own layout through `TestUI.StripLine()` (text without colour escapes, plus a `ns.Style` status kind; nil when no run is open) and open the panel with `TestUI.ShowPanel(true)` on click. They never reparent or edit the panel.
5. The Scanner never requires Price Broker, and Price Broker never requires the Scanner; each shows the other's status only when present.

## 7. Corrections to B carried by this PR

Workstreams found two defects in B's code (owner: the coordinator). They are fixed here as separate commits that other branches cherry-pick:
- `c1733bf`, found by D: the saved-file reader gives an empty Lua table as a list, so a file whose `tc.defs` was empty (only ad-hoc runs, or only the per-load records) was rejected whole as a malformed section and nothing in it was imported. An empty list is now an empty definitions table; a non-empty list stays malformed. Regression test in `test_testcenter.py`.
- `a2549f5`, found by C: `capture_on` said `calls:partial` without naming the missing functions, so a negative assertion such as "no post was sent" could not be decided even when all posting functions were hooked. It now carries a 4th value with the missing names (`family:NAME ...`, empty when every name is offered). Record layout unchanged otherwise.

### 7.1 Review corrections (PR 129 review, 16-12-2026 19:04)

- **P1-102 SettingsRegistry contract.** `Registry.Get` used `return ok and v or nil`, which turned a getter's legitimate `false` into `nil` and hid getter failures. Now `Get` returns `value, state, why` (`ok` / `missing` / `error`); `Text` shows "Unavailable" or "Not set" instead of Off; the Settings page refuses to toggle a value it could not read and prints the reason. `Set` rejects non-boolean toggles (no truthy coercion), NaN and infinite numbers (also typed as text), off-step numbers (no rounding) and values outside the choices; owner refusals and failing choices functions return their reason; nothing changes on refusal. `Register` rejects non-finite ranges and steps and non-function owners. `Get` falls back to `ns.DEFAULTS` so the effective value is shown.
- **P1-103 design consistency.** The PR description, this report, the prototype, `Style.lua` (`Style.advice`, button comment) and the workstream instructions now all say: WAIT is orange and is told apart from warnings by its word; the Post button takes the advice colour but the colour never changes its label or whether it can be pressed; other primary buttons keep the gold style. No other visual decision was added.

## 8. Tests of this delivery

- `test_style.py` (5 tests):
  - the copies are identical;
  - Style.lua loads first in both TOCs;
  - text colour contrast is at least 4.5:1;
  - every status has a mark and a word, and the six marks are distinct;
  - colour helpers.
- `ShellExtensionTest` (5 tests):
  - ReplaceSection on a built page;
  - Overview providers, including one that fails;
  - `/af` words;
  - registry kinds, levels and scopes, and the defaults of existing entries;
  - `TestUI.StripLine()` for host layouts.
- `ShellExtensionTest` also covers owner `get`/`set`, dynamic choices and refusal reasons; `test_missing_capability_is_recorded_not_silence` covers the missing names; `test_empty_definitions_table_is_not_malformed` covers the defs correction.
- P1-102: `test_registry_false_missing_and_failed_reads`, `test_registry_strict_numbers_and_definitions`, `test_registry_choices_failure_and_owner_refusal_keep_value`; P1-103: `AdviceTest`.
- Addon suite: 451 tests pass. App suite: see the PR (one module changed, `testcenter.py`).

## 9. Limits

The Product Owner approved the design system and the mockup decisions (16-12-2026 18:46, 18:48, 19:04); they are still not validated in the game. Contrast and fit are computed, not seen in the game. The dot textures are standard client files expected in Forever (build 71427); if one is missing, the word and mark still carry the state.
