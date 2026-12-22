# N-00 baseline: classic window, Linux offscreen (local run)

This is the summary of a local run of `downloader/tools/ui_matrix.py` (as fixed after review 1) on main `beec461` (classic UI,
unchanged), in a Linux container with `QT_QPA_PLATFORM=offscreen`, PySide6 6.10.1 and Python 3.13. The data
is fictitious. Command: `QT_QPA_PLATFORM=offscreen python tools/ui_matrix.py --out <tmp>`.
The PNGs are not in the repository (≈ 75 MB). A few of them are in the project's files
(`desktop-ux-audit/n00/`). How to read it, and the Windows run: [CAPTURES.md](CAPTURES.md).

**Offscreen ≠ Windows.** Offscreen has no real frame, uses Linux fonts and has no DPI scaling.
Logical sizes only: 1280×720 at 100 % and 1920×1080 at 150 % have the same logical size here.
Timings come from a container with 4 CPUs shared with other jobs, so they are only indicative.
The sizes that count are those of the Windows job (D-10).

## Headline

- **The classic window does not fit 8 of the 9 sizes.** Its minimum size is 1413×891 logical px,
  so it only fits 1920×1080 at 100 %. That minimum comes from the widest page (Validation Center,
  1203 px plus the 210 px sidebar) and the tallest one (Gold, 818 px). On the smallest approved
  space (853×432), 59 % × 44 % of the window is on the screen.
- When the window fits (1920×1080 at 100 %), no widget is outside or clipped, and no text is cut.
  The classic layout does not cut texts: it makes the window bigger instead.
- 7 dialogs were opened (in each theme). 3 of them fit every size: the purchase and buy list forms and the price alert.
  First-time setup (640×480) does not fit 2 sizes, a check's explanation (680×600) and the order book (980×560) do not fit 4,
  and auction details (620×720) does not fit 7.
- Horizontal scroll bars only appear on tables (none on page-level areas).
- No covered control (a control with another widget drawn over its centre) on any page or dialog.
  Placed as Qt places them (centred on the window, kept on the available space), the dialogs give the
  same results as by size alone. Offscreen nothing but Qt's minimum size changes the window
  (`runner_clamped` 0); on Windows the screen can clamp it (see CAPTURES.md).
- Start-up until every page has loaded took 3.5–5.7 s offscreen over four local runs (the spread is noise from the shared CPUs). Switching to a page already
  visited takes 31–45 ms median and 74–153 ms at most, depending on the size. The slowest first visit is Settings, ≈ 200 ms.

## Full summary of the run

_FICTITIOUS DATA (tools/ui_fake_data.py): every number and name is invented. Generated 2026-12-22 07:36 UTC by `downloader/tools/ui_matrix.py` (platform `offscreen`, scaling `logical`)._

Sizes: 9 · pages: 23 · themes: light,dark · captures: 414 · dialogs opened: 14 (skipped: 6).

Available = logical screen minus a 48 px taskbar (plan §3.2). The window's inside is that minus the Windows frame (assumed 16×39 px off a real screen). Off a real screen the window cannot shrink below its minimum size: then it does not fit, and every widget beyond the available space counts as outside / clipped.

### Key results

- 1280x720@100: does NOT fit (window part visible 89 %×71 %); pages with widgets outside 46/46, clipped 46, covered controls 0, cut texts 0; dialogs that fit 12/14; window size differs from the requested one in 46 captures (by the system, not Qt's minimum: 0).
- 1280x720@125: does NOT fit (window part visible 71 %×55 %); pages with widgets outside 46/46, clipped 46, covered controls 0, cut texts 0; dialogs that fit 8/14; window size differs from the requested one in 46 captures (by the system, not Qt's minimum: 0).
- 1280x720@150: does NOT fit (window part visible 59 %×44 %); pages with widgets outside 46/46, clipped 46, covered controls 0, cut texts 0; dialogs that fit 6/14; window size differs from the requested one in 46 captures (by the system, not Qt's minimum: 0).
- 1366x768@100: does NOT fit (window part visible 96 %×76 %); pages with widgets outside 46/46, clipped 46, covered controls 0, cut texts 0; dialogs that fit 12/14; window size differs from the requested one in 46 captures (by the system, not Qt's minimum: 0).
- 1366x768@125: does NOT fit (window part visible 76 %×59 %); pages with widgets outside 46/46, clipped 46, covered controls 0, cut texts 0; dialogs that fit 8/14; window size differs from the requested one in 46 captures (by the system, not Qt's minimum: 0).
- 1366x768@150: does NOT fit (window part visible 63 %×48 %); pages with widgets outside 46/46, clipped 46, covered controls 0, cut texts 0; dialogs that fit 6/14; window size differs from the requested one in 46 captures (by the system, not Qt's minimum: 0).
- 1920x1080@100: fits (window part visible 100 %×100 %); pages with widgets outside 0/46, clipped 0, covered controls 0, cut texts 0; dialogs that fit 14/14; window size differs from the requested one in 0 captures (by the system, not Qt's minimum: 0).
- 1920x1080@125: does NOT fit (window part visible 100 %×87 %); pages with widgets outside 46/46, clipped 44, covered controls 0, cut texts 0; dialogs that fit 14/14; window size differs from the requested one in 46 captures (by the system, not Qt's minimum: 0).
- 1920x1080@150: does NOT fit (window part visible 89 %×71 %); pages with widgets outside 46/46, clipped 46, covered controls 0, cut texts 0; dialogs that fit 12/14; window size differs from the requested one in 46 captures (by the system, not Qt's minimum: 0).

### Per size

| Size (screen@scaling) | Available | Window | Fits | Window part visible | Pages with widgets outside / clipped (count) | Covered controls (pages) | Cut texts (pages) | Pages with h-scroll (tables / areas) | Today below the fold px | Min font px | Dialogs that fit | Switch ms median / max (cached) | Size differs / clamped by the system |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1280x720@100 | 1280×672 | 1413×891 | **no** | 89 %×71 % | 46 / 46 of 46 (726 / 294) | 0 (0) | 0 (0) | 24 (34 / 0) | 0 | 11 | 12/14 | 51 / 100 | 46 / 0 |
| 1280x720@125 | 1024×528 | 1413×891 | **no** | 71 %×55 % | 46 / 46 of 46 (884 / 258) | 0 (0) | 0 (0) | 24 (32 / 0) | 0 | 11 | 8/14 | 40 / 108 | 46 / 0 |
| 1280x720@150 | 853×432 | 1413×891 | **no** | 59 %×44 % | 46 / 46 of 46 (966 / 268) | 0 (0) | 0 (0) | 24 (32 / 0) | 0 | 11 | 6/14 | 38 / 128 | 46 / 0 |
| 1366x768@100 | 1366×720 | 1413×891 | **no** | 96 %×76 % | 46 / 46 of 46 (588 / 348) | 0 (0) | 0 (0) | 24 (32 / 0) | 0 | 11 | 12/14 | 41 / 160 | 46 / 0 |
| 1366x768@125 | 1093×566 | 1413×891 | **no** | 76 %×59 % | 46 / 46 of 46 (854 / 276) | 0 (0) | 0 (0) | 24 (32 / 0) | 0 | 11 | 8/14 | 39 / 118 | 46 / 0 |
| 1366x768@150 | 911×464 | 1413×891 | **no** | 63 %×48 % | 46 / 46 of 46 (934 / 280) | 0 (0) | 0 (0) | 24 (32 / 0) | 0 | 11 | 6/14 | 42 / 124 | 46 / 0 |
| 1920x1080@100 | 1920×1032 | 1904×993 | yes | 100 %×100 % | 0 / 0 of 46 (0 / 0) | 0 (0) | 0 (0) | 10 (14 / 0) | 0 | 11 | 14/14 | 54 / 167 | 0 / 0 |
| 1920x1080@125 | 1536×816 | 1520×891 | **no** | 100 %×87 % | 46 / 44 of 46 (378 / 50) | 0 (0) | 0 (0) | 20 (28 / 0) | 0 | 11 | 14/14 | 52 / 202 | 46 / 0 |
| 1920x1080@150 | 1280×672 | 1413×891 | **no** | 89 %×71 % | 46 / 46 of 46 (704 / 292) | 0 (0) | 0 (0) | 24 (32 / 0) | 0 | 11 | 12/14 | 43 / 145 | 46 / 0 |

Window part visible: the window cannot be made smaller than its minimum size, so on a smaller available space only this part of it is on the screen. Size differs: the window's size is not the one asked for; clamped by the system: it is smaller than max(asked, the window's minimum), which Qt alone never does (e.g. Windows kept it within the screen, below its minimum). Covered: a control whose centre belongs to another widget drawn over it.

### Start-up and first visits

| Process (QT_SCALE_FACTOR) | Theme | Window built ms | Start-up until every page loaded ms | Default window | Minimum window | Default fits (sizes) |
|---|---|---|---|---|---|---|
| 1 | light | 4064 | 4319 | 1413×891 | 1413×891 | 1/9 |
| 1 | dark | 4600 | 4783 | 1413×891 | 1413×891 | 1/9 |

The minimum window comes from the largest pages (minimum size of the page alone, without the 210 px sidebar and the bars): widest `validation` 1203 px, `crafting` 1101 px, `shuffle` 1097 px; tallest `gold` 818 px, `item` 558 px, `ingame` 456 px.

App errors logged: at start-up 0; pages with an error or not loaded in 30 s: none.

First visit of a page (loads its data), slowest: `settings/settings` (light) 214 ms, `settings/settings` (dark) 194 ms, `explore/browser` (dark) 92 ms, `explore/browser` (light) 90 ms, `explore/market` (dark) 87 ms.

### Per page (every size and theme)

| Page | Widgets outside | Clipped | Cut texts | Captures with h-scroll |
|---|---|---|---|---|
| `buy/crafting` | 354 | 88 | 0 | 18 |
| `data/ingame` | 304 | 136 | 0 | 16 |
| `explore/browser` | 310 | 122 | 0 | 18 |
| `buy/list` | 278 | 138 | 0 | 16 |
| `buy/shuffle` | 322 | 94 | 0 | 18 |
| `sell/auctions` | 294 | 112 | 0 | 0 |
| `today/today` | 252 | 130 | 0 | 0 |
| `sell/bags` | 260 | 122 | 0 | 16 |
| `results/profit` | 260 | 122 | 0 | 0 |
| `data/downloads` | 284 | 96 | 0 | 14 |
| `results/gold` | 280 | 96 | 0 | 0 |
| `results/myflips` | 252 | 102 | 0 | 18 |
| `settings/settings` | 242 | 76 | 0 | 0 |
| `buy/flips` | 248 | 68 | 0 | 14 |
| `data/log` | 242 | 74 | 0 | 0 |
| `data/validation` | 242 | 68 | 0 | 0 |
| `results/accuracy` | 242 | 66 | 0 | 0 |
| `sell/queue` | 232 | 66 | 0 | 0 |
| `explore/market` | 226 | 70 | 0 | 18 |
| `data/synchealth` | 236 | 56 | 0 | 0 |
| `buy/watchlist` | 222 | 68 | 0 | 16 |
| `help/methodology` | 236 | 50 | 0 | 0 |
| `data/database` | 216 | 46 | 0 | 16 |

### Dialogs

Fits: the dialog's size fits the available space and, placed as Qt places it (centred on the window at the top-left, then kept on the available space; a dialog moved on purpose keeps its offset), it is wholly on it.

| Dialog | Size | Minimum | Fits in (sizes) | Skipped because |
|---|---|---|---|---|
| setup_wizard | 640×480 | 640×480 | 7/9 | |
| trade_buy | 393×183 | 393×183 | 9/9 | |
| trade_shopping_exception | 403×253 | 403×221 | 9/9 | |
| price_alert | 485×162 | 485×146 | 9/9 | |
| check_info | 680×600 | 92×126 | 5/9 | |
| auction | 620×720 | 409×157 | 2/9 | |
| order_book | 980×560 | 92×114 | 5/9 | |
| reconfigure | - | - | - | needs a computed check verdict (App accuracy); its Save button writes the settings |
| validation_dialogs | - | - | - | built inside a modal exec() whose result is acted on at once (page_validation.py) |
| confirmations | - | - | - | QMessageBox confirmations run their action when answered (delete, export, clear database) |

### Side by side with the prototype v2.3.1 (informative, not a check)

Prototype: browser simulation, 21-12-2026, its own fictitious data; the page always fits its viewport. Its layout check ran on 4 of the 9 sizes. "Today scroll" is the scroll to the first Queue button (Recent / Aging data); for the app it is how far Today runs below the fold. The two are not the same measurement.

| Size | Proto: 7 tasks ok | Proto: largest scroll in a task px | Proto: Today scroll px | Proto: layout faults | Proto: h-scroll | App: fits (part visible) | App: pages with widgets outside or clipped | App: cut texts | App: pages with h-scroll | App: Today below the fold px |
|---|---|---|---|---|---|---|---|---|---|---|
| 1280x720@100 | 7/7 | 162 | 0/0 | 0 | 0 | no (89 %×71 %) | 46/46 | 0 | 24/46 | 0 |
| 1280x720@125 | 7/7 | 405 | 0/11 | n/a | n/a | no (71 %×55 %) | 46/46 | 0 | 24/46 | 0 |
| 1280x720@150 | 7/7 | 529 | 100/102 | n/a | n/a | no (59 %×44 %) | 46/46 | 0 | 24/46 | 0 |
| 1366x768@100 | 7/7 | 114 | 0/0 | 0 | 0 | no (96 %×76 %) | 46/46 | 0 | 24/46 | 0 |
| 1366x768@125 | 7/7 | 351 | 0/0 | 0 | 0 | no (76 %×59 %) | 46/46 | 0 | 24/46 | 0 |
| 1366x768@150 | 7/7 | 474 | 68/70 | 1 | 0 | no (63 %×48 %) | 46/46 | 0 | 24/46 | 0 |
| 1920x1080@100 | 7/7 | 0 | 0/0 | n/a | n/a | yes (100 %×100 %) | 0/46 | 0 | 10/46 | 0 |
| 1920x1080@125 | 7/7 | 0 | 0/0 | n/a | n/a | no (100 %×87 %) | 46/46 | 0 | 20/46 | 0 |
| 1920x1080@150 | 7/7 | 162 | 0/0 | n/a | n/a | no (89 %×71 %) | 46/46 | 0 | 24/46 | 0 |

Total run time: 92 s.
