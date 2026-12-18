# 41 — App accuracy G2: status strip, five tabs and card registry (10G.2-G)

Status: implementation PR, **unmerged** until an independent review and the PO's authorization of the exact SHA.
Base: main d6a8669 (PR 140 merged; release app 2.0.535, Price Broker 2.12.0, Scanner 1.10.0).
Spec: report 39 §5–§6 and §8 G2, PO decisions Q2 and Q5 (17-12-2026), plan `PLAN_10G4_G2.md` §3 (PO decision 3, 18-12-2026).

## 1. What changes

- **New `accuracy.py`.** A registry of 24 cards. Each card declares:
  - its tab;
  - its source (module and call);
  - its evidence class (report 39 §5);
  - its freshness limit;
  - its missing-data text.

  `state()` turns a card and the page data into the status line. `strip()` builds the status strip. Three read-only helpers add the page's extra sources:
  - `vintages()`: newest `kpi_checks.computed_at` per kind, the newest complete in-game scan and the newest own post;
  - `last_run()`: the newest `kpi_snapshot_runs` row, without its settings;
  - `gold()`: rows, characters and newest row of `gold_ledger`.
- **`MarketData.accuracy(market)`** returns `checks(market)` unchanged, plus `vintage`, `run`, `gold` and `settings_hash`.
- **`gui/page_checks.py`** is rewritten into the new layout (title *App accuracy*):
  - the status strip;
  - five tabs: Market data, Forecasts, Strategy, Economic performance and Model Lab;
  - *Learn*: the six ideas, the evidence classes, the decision guide, the routine and the glossary.

  The cards of the old page keep:
  - their checks_guide readings;
  - their tables, which are the same functions as before;
  - their (i) texts;
  - their G1 *What would settle this?* / *Reconfigure (operational)* window.

  Model Lab has **Compute readiness**. It runs `validationcenter.readiness()` on the live database, for display only, like the Validation Center button.
- **Methodology.** New section **44** "App accuracy: status strip, five tabs and evidence classes". Section 15 now describes the tabs.
- **Tests.**
  - `tests/test_accuracy.py` (13 tests).
  - The golden file `tests/data/accuracy_golden_d6a8669.json`: the old page's readings, tables and decision guide on main d6a8669, for the fixture of `test_checks_page.py`.
  - Two existing GUI tests were adapted, because the cards sit in tabs and the tiles became cards. They check the same things.

**Not changed:** no number, reading, advice, setting, default, price, model, calibration, objective or policy; no migration; G1's read-only rules stay as they are.

## 2. Status strip

| Item | Source | Missing data |
|---|---|---|
| Statistics | `kpi_snapshot_runs`: published at, data cutoff, market in view | `[?] No statistics run yet` |
| Recorded forecasts | readiness gate, Track C confirmatory-eligible decisions | `[?] Not computed yet: open Model Lab` |
| Confirmatory evaluations | `readiness10g.APPROVED_MANIFESTS` (empty) | always `none` |
| Readiness | readiness gate: READY / NOT READY + project status | `[?] Not computed yet` |
| Validation Center | button | – |

The readiness gate is not stored. It is computed on demand, as in the Validation Center. Report 39 §6.1 assigns the display to Model Lab (Q3). The Validation Center keeps its own button in this PR: `validationcenter.py` and its page are not touched. Removing that button needs coordination with the programme.

## 3. Cards

These cards follow plan §3.3.

| Tab | Card | Class | Freshness | Source in G2 |
|---|---|---|---|---|
| Market data | Sale check (D1) | Diagnostic | 48 h | kpi_checks |
| | Hidden flow (D4, off) | Diagnostic, always `[-] Off` | 48 h | kpi_checks (cached) |
| | In-game timing and API delay | Operational | 24 h | intrahour.stats |
| | Data completeness L1–L4 | Monitoring | – | arrives in G3 |
| | Reappearing auctions, truth set, label integrity | Exploratory | – | study (G3) |
| Forecasts | Recorded forecasts | Monitoring (Unknown until recorded) | 7 days | readiness gate |
| | Market replay: kept-aside chances | Exploratory | 48 h | holdout.report |
| | Market replay: grades | Exploratory | 48 h | holdout.report |
| | Promised vs achieved | Monitoring (target C, self-selected) | 48 h | ownresults.promised |
| | Selection bias (10D) | Exploratory | – | study (G3) |
| Strategy | Settings replay (T5) | Exploratory | 48 h | kpi_checks |
| | Rules A/B pilot | Pilot | 8 days | kpi_checks |
| | Objective A/B | Pilot | 8 days | kpi_checks (texts of PRs 139/141) |
| | By price mode | Monitoring (self-selected) | 48 h | sellresults.by_mode |
| | Reconfigure review | Registry | static | RECONFIGURE_REVIEW, rule_kind |
| | PIT replay (7A), correction impact (7B) | Exploratory | – | study (G3) |
| Economic performance | Gold by source | Measured | 24 h | gold_ledger |
| | Selling results (older pairing until G4) | Monitoring | 24 h | sellresults.by_mode |
| | Realized AH contribution, proxy, guardrails | Measured | – | arrives in G4 |
| | INGPAH | Estimated | – | needs instrumentation (3 pieces named) |
| Model Lab | Champion | Registry | 24 h | kpi_snapshot_runs, settings hash, D1, D4 |
| | Tracks A–E and preregistration | Registry | 7 days | TRACKS, design hash, manifests |
| | Readiness gate | Registry | 7 days | validationcenter.readiness (on demand) |
| | Challengers | Registry | – | arrives in G5 |

**Rules, enforced in `accuracy.state()` and tested:**
- A card with no data shows its missing text exactly. It is never green and never `[OK]`.
- Past its freshness limit, a card shows `[!] Stale: <age> old (limit <limit>)`.
- A Diagnostic, Exploratory or Pilot reading is never green or `[OK]`, even when the old reading was green.
- A failed readiness computation shows `[X] Failed` with its message.
- Status is word + mark, never colour alone. Badges are neutral.

**Choice to review:** the old page's sale-check and backtest readings can be orange. They are shown as `[!] Attention` (word + mark), as before. The text says it is a diagnostic or exploratory reading that changes nothing (G1 wording).

## 4. Acceptance criteria (plan §3.3) and evidence

| Criterion | Evidence |
|---|---|
| Every card declares source, class, freshness and missing text; no card shows OK without data | `test_every_card_declares_source_class_freshness_and_missing_text`, `test_no_card_is_green_or_ok_without_data`, `test_missing_data_on_the_page_is_never_green` |
| Same numbers as the current page on a fixture | `test_numbers_equal_the_old_page[full|empty]`: every table cell-for-cell and every reading compared to the golden file from main d6a8669; decision guide identical. `test_the_loader_on_a_real_database_adds_only_read_only_extras`: on a built history DB, `accuracy()` returns `checks()` unchanged plus the 4 extras, writing nothing |
| No control changes a setting, price, model or policy | `test_no_control_changes_a_setting_price_model_or_policy`: the page's buttons are an allow-list, and clicking the navigation buttons leaves the settings and their hash unchanged. The G1 windows keep their own tests (`test_reconfigure.py`) |
| Qt smoke test of each tab | `test_each_tab_shows_its_cards` |
| Methodology section | section 44, section 15 updated, `docs/methodology.md` regenerated |
| PO looks at it in the real app before merge | **pending**: needs the first main build after merge, or a build of this branch |

Screenshots (fixture values, **not real data**): `docs/audit/ux/g/g2_1_market.png` … `g2_6_learn.png`.

## 5. Reproduce

```
cd downloader
pip install -r requirements-dev.txt
ruff check auction_forever tests run.py && mypy
QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_accuracy.py tests/test_checks_page.py tests/test_reconfigure.py
QT_QPA_PLATFORM=offscreen python -m pytest -q tests        # whole app suite
```

The golden file was produced on main d6a8669, before any change on this branch, from `test_checks_page.RESULT`: the page's `show_checks(RESULT)` and `show_checks({})`, every block's reading text, table HTML and tile, plus the decision guide.

## 6. Limits

- The page was not checked in the real app (§4).
- Recorded forecasts and readiness need *Compute readiness* (about 15 s) every time the page is opened. The result is not stored, as in the Validation Center today.
- The freshness of *Promised vs achieved*, *By price mode* and *Selling results* is the newest own post, not a computation time: these are computed live.
- The intrahour vintage is the newest complete in-game scan of the region.
