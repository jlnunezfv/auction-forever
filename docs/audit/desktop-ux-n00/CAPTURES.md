# N-00: UI captures of the classic window (Windows on demand, Linux offscreen)

PR N-00 of the desktop UX plan (plan 25 §4, §3.2, §7.2; PO decision D-10 of 22-12).
It records how the current (classic) window looks and behaves at the 9 reference sizes,
so that later PRs (N-02, N-13 and the new interface) can be compared with it.

**Only fictitious data.** The tool builds its own invented database in a temporary folder
(`downloader/tools/ui_fake_data.py`). It reads and writes nothing of a real installation:
no config, no SavedVariables, no Data.lua. The capture processes cannot open a network
connection.

## What it does

`downloader/tools/ui_matrix.py` opens the real `MainWindow` (classic UI, unchanged) and,
for each size × each sub page of `main_window.SUBS` (23) × both themes:

- saves a `QWidget.grab()` PNG and a JSON report next to it
  (`captures/<size>/<theme>/<dest>_<sub>.png|json`);
- checks whether the window fits the available space;
- lists widgets outside the visible area or clipped (by the window / available space, or by a parent);
  widgets inside a scroll area count only as "needs scrolling";
- lists texts cut short (a `QLabel` that does not wrap, a button or a check box whose size hint is wider than the widget);
- lists horizontal scroll bars shown (tables and other scroll areas);
- records the smallest font, start-up time and page switch times (first visit and cached),
  plus any error the app logs while a page loads;
- opens the dialogs that open without side effects (first-time setup, the purchase / buy list
  forms, price alert, a check's explanation, auction details, order book), checks whether they
  fit each size, and closes them without accepting. The others are listed with the reason
  they are skipped (Reconfigure, the Validation Center's modal dialogs, confirmations);
- writes `SUMMARY.md`, `report.json` and `ui_matrix.zip`. The summary has a side-by-side table
  with the results of the prototype v2.3.1. It is for information only: nothing fails on it.

### Sizes (plan §3.2, corrected 22-12)

| Screen | Scaling | Logical | Available (logical − 48 px taskbar) | Window inside (− 16×39 frame) |
|---|---|---|---|---|
| 1280×720 | 100 % | 1280×720 | 1280×672 | 1264×633 |
| 1280×720 | 125 % | 1024×576 | 1024×528 | 1008×489 |
| 1280×720 | 150 % | 853×480 | **853×432** | 837×393 |
| 1366×768 | 100 % | 1366×768 | 1366×720 | 1350×681 |
| 1366×768 | 125 % | 1093×614 | 1093×566 | 1077×527 |
| 1366×768 | 150 % | 911×512 | 911×464 | 895×425 |
| 1920×1080 | 100 % | 1920×1080 | 1920×1032 | 1904×993 |
| 1920×1080 | 125 % | 1536×864 | 1536×816 | 1520×777 |
| 1920×1080 | 150 % | 1280×720 | 1280×672 | 1264×633 |

- **On Windows** (`--scaling qt`, the default there), there is one process per scaling, with
  `QT_SCALE_FACTOR` = 1, 1.25 or 1.5 and the window at the fixed logical size of the table. The
  frame is measured on the real screen. PNGs are in physical pixels.
- **Offscreen / Linux** (`--scaling logical`), there is one process at scale 1 with the logical
  sizes only. The frame is the assumed 16×39 px.

The window cannot be made smaller than its minimum size (Qt enforces it). When the minimum is
larger than the available space, the report says it does not fit, and shows how much of the
window is on the screen. Every widget beyond the available space counts as outside or clipped.

## Running it

```
cd downloader
QT_QPA_PLATFORM=offscreen python tools/ui_matrix.py --out ../ui-captures          # all of it
python tools/ui_matrix.py --out out --sizes 1366x768@150 --pages today/today,buy/flips --themes light
```

Options: `--no-dialogs`, `--no-zip`, `--hours N` (hours of invented scans, default 120),
`--prototype <folder>` (reads the prototype's numbers again from its `resultados` folder;
by default it uses the copy in the tool). `tests/test_ui_matrix.py` runs it on 1 size × 2
pages (offscreen) in every CI run.

The invented data is deterministic: fixed seed, and every time is relative to the newest scan.
`ui_fake_data.build()` uses a fixed clock by default (20-12-2026 12:00 UTC). `ui_matrix.py` anchors
the data at the current hour instead, because the app compares the data with the wall clock.
Otherwise every page would show it as days old.

## Windows on demand (D-10)

`.github/workflows/build-downloader.yml` gets an optional input `ui_captures` (boolean,
off by default) on its existing `workflow_dispatch`, and a new job `ui-captures`:

```yaml
if: github.event_name == 'workflow_dispatch' && inputs.ui_captures && github.ref != 'refs/heads/main'
```

- It runs **only** when someone starts the workflow by hand on a branch other than `main`
  and ticks `ui_captures`. A push, a pull request, a run on `main` and a manual run without
  the box never start it.
- The existing jobs (`test`, `windows-exe`: tests, stamping, exe build, artifact name
  `AuctionForever-windows`, 14-day retention) are not changed. As before, a manual run also
  runs `test` and `windows-exe` (`windows-exe` was already conditioned on
  `workflow_dispatch`).
- The updater is not touched. It only takes builds of `main`, and this job builds no exe:
  its artifact is called `ui-captures`.
- No publishing, no release. The artifact holds the PNGs, JSON, `SUMMARY.md` and `report.json`,
  with `retention-days: 7`. The summary is also shown on the run's page.
- The job tries to set the runner's screen to 1920×1080 (`Set-DisplayResolution`; the default
  is 1024×768). If that fails, it carries on. The window is still captured at its fixed
  logical size, and the JSON records the screen and whether Windows clamped the window
  (`runner_clamped`).

### Estimated cost per run with `ui_captures`

Measured locally (Linux offscreen, 4 shared CPUs): the full matrix takes **≈ 1.5 min**
(414 page captures + 14 dialogs). The ZIP is **75 MB** at scale 1.

| Item | Estimate |
|---|---|
| `ui-captures` job, wall time | 5–8 min: checkout + Python + PySide6 ≈ 1–2 min; 3 processes (one per scaling) × 2 themes ≈ 2–5 min, since the real Windows QPA and the larger PNGs at 125/150 % are slower than offscreen; upload ≈ 1 min |
| Billed minutes (Windows counts 2×) | **≈ 10–16 min** per run (each job is rounded up to the whole minute) |
| Jobs a manual run already started before this PR | `test` ≈ 4 min Linux, plus `windows-exe` ≈ 10 min wall = 20 billed (last manual run, 20-12). These do not change, but they run too, so a run with captures costs ≈ 34–40 billed minutes in total |
| Artifact size | ≈ 100–150 MB. 75 MB at scale 1; at 125 % and 150 % the PNGs have 1.56× and 2.25× the pixels: (1 + 1.56 + 2.25) / 3 ≈ 1.6 × 75 MB ≈ 120 MB |
| Artifact storage | ≈ 120 MB × 7 days ≈ 0.84 GB-days ≈ **0.03 GB-months per run**. While it is kept, it roughly doubles the repository's live artifacts (≈ 134 MB on 22-12) |

To make it cheaper, run the tool by hand with fewer sizes, pages or themes (`--sizes`,
`--pages`, `--themes`), or delete the artifact after downloading it.

## Files

- `downloader/tools/ui_matrix.py`: the capture tool.
- `downloader/tools/ui_fake_data.py`: the fictitious database (adapted from the audit's
  `make_fake_db.py`).
- `downloader/tests/test_ui_matrix.py`: the 9 sizes, determinism of the data, the
  prototype's numbers, and a run on 1 size × 2 pages.
- `docs/audit/desktop-ux-n00/BASELINE_OFFSCREEN.md`: the summary of the local offscreen run
  (no PNGs in the repository).
