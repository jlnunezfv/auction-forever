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
- lists **covered** controls: a control whose centre, on the window, belongs to another widget
  drawn over it (`QWidget.childAt` of the top-level window at the control's centre is neither the
  control nor one of its children);
- lists texts cut short (a `QLabel` that does not wrap, a button or a check box whose size hint is wider than the widget);
- lists horizontal scroll bars shown (tables and other scroll areas);
- records the smallest font, start-up time and page switch times (first visit and cached),
  plus any error the app logs while a page loads;
- opens the dialogs that open without side effects (first-time setup, the purchase / buy list
  forms, price alert, a check's explanation, auction details, order book), checks whether they
  fit each size **by size and by position** (placed as Qt places them: centred on the window, which
  is at the top-left of the available space, then kept on the available space when they fit; a
  dialog moved on purpose keeps its offset from the window), lists their controls outside, clipped
  or covered at each size, and closes them without accepting. The others are listed with the reason
  they are skipped (Reconfigure, the Validation Center's modal dialogs, confirmations);
- records whether the window's size differs from the one asked for (`size_differs`) and whether
  something other than Qt made it smaller (`runner_clamped`: the size is smaller than
  max(asked, minimum), which Qt alone never does, e.g. Windows kept the window within the screen,
  below its minimum; `below_minimum`); on a real screen also the window's and the screen's
  geometry;
- writes `SUMMARY.md` (it starts with a short "Key results" list, one line per size),
  `report.json` and `ui_matrix.zip`. The summary has a side-by-side table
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
- Under `QT_SCALE_FACTOR` on a runner at 100 % Windows scaling, Windows does not scale the native
  frame, so the measured frame (in logical px) is about 1/scale of the real frame at 125/150 %
  (≈ 3–13 px too much inner area). Read the 125/150 % numbers with that in mind.

The window cannot be made smaller than its minimum size (Qt enforces it: per dimension the
explicit `minimumSize()` when one is set, else `minimumSizeHint()`; `ui_matrix.min_size`, used for
`expected_window`, `below_minimum`, `minimum_window` and the dialogs' minimum). When the minimum is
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
- No publishing, no release. The artifact holds the PNGs, JSON, `SUMMARY.md` and `report.json`.
- The job runs with `permissions: contents: read` (it needs no write access).
- **The summary is printed in the job log and on the run's page** (`$GITHUB_STEP_SUMMARY`), so the
  results can be read without downloading the artifact.

### Retention: under 24 hours (corrected)

The job sets `retention-days: 7`, but **the artifact is kept only until the next clean, that is
less than 24 hours and possibly only minutes**. `.github/workflows/clean-artifacts.yml` runs every
day at 03:17 UTC (`cron: "17 3 * * *"`) **and also after every completed "Build downloader" or
"Build addon" run on `main`** (`workflow_run`, job condition `head_branch == 'main'`). Each run
keeps, for each artifact name, the 3 newest artifacts **of `main`** and deletes every other
artifact that has not expired. `ui-captures` never runs on `main`, so every copy is deleted at the
next 03:17 UTC **or at the next completed build of `main`, whichever comes first**: a push to
`main` a few minutes after the captures run deletes the artifact at once. (A build of another
branch does not start the clean: its `workflow_run` job is skipped.)

So:
- **Download the artifact at once** after the run (or read the summary in the log / run page).
- **The N-00 Windows baseline is not the artifact.** Once a run is accepted, its `SUMMARY.md`,
  `report.json` and the PNGs are kept in the project files (like the offscreen baseline,
  `BASELINE_OFFSCREEN.md`), and later PRs compare against that copy.
- **Option for the PO (not done in this PR; it changes another workflow and needs explicit
  approval):** give `ui-captures` its own keep rule in `clean-artifacts.yml`, for example
  keep the newest 2 `ui-captures` artifacts whatever the branch (they still expire after their
  7 days). The `$kept` part of the jq filter would become:

  ```jq
  (map(select(.expired | not)) | group_by(.name)
   | map(if .[0].name == "ui-captures"
         then sort_by(.created_at) | reverse | .[:2]
         else map(select(.workflow_run.head_branch == "main"))
              | sort_by(.created_at) | reverse | .[:$keep] end
         | map(.id)) | add // []) as $kept
  ```

  Cost: at most 2 × ≈ 120 MB ≈ 0.24 GB stored at a time (≈ 0.24 GB-months per month if runs
  are frequent; less if they expire), against ≈ 134 MB of live artifacts today.
- The job tries to set the runner's screen to 1920×1080 (`Set-DisplayResolution`; the default
  is 1024×768). If that fails, it carries on. The window is still captured at its fixed
  logical size, and the JSON records the screen and whether Windows clamped the window
  (`size_differs`, `runner_clamped`, `below_minimum`).

### Estimated cost per run with `ui_captures`

Measured locally (Linux offscreen, 4 shared CPUs): the full matrix takes **≈ 1.5 min**
(414 page captures + 14 dialogs). The ZIP is **75 MB** at scale 1.

| Item | Estimate |
|---|---|
| `ui-captures` job, wall time | 5–8 min: checkout + Python + PySide6 ≈ 1–2 min; 3 processes (one per scaling) × 2 themes ≈ 2–5 min, since the real Windows QPA and the larger PNGs at 125/150 % are slower than offscreen; upload ≈ 1 min |
| Billed minutes (Windows counts 2×) | **≈ 10–16 min** per run (each job is rounded up to the whole minute) |
| Jobs a manual run already started before this PR | `test` ≈ 4 min Linux, plus `windows-exe` ≈ 10 min wall = 20 billed (last manual run, 20-12). These do not change, but they run too, so a run with captures costs ≈ 34–40 billed minutes in total |
| Artifact size | ≈ 100–150 MB. 75 MB at scale 1; at 125 % and 150 % the PNGs have 1.56× and 2.25× the pixels: (1 + 1.56 + 2.25) / 3 ≈ 1.6 × 75 MB ≈ 120 MB |
| Artifact storage | ≈ 120 MB for **less than 24 h** (deleted by the next daily clean or the next build of `main`, see above) ≈ 0.12 GB-days ≈ **0.004 GB-months per run**. While it is kept, it roughly doubles the repository's live artifacts (≈ 134 MB on 22-12). With the optional keep rule (2 newest): ≈ 240 MB for as long as they are the newest |

To make it cheaper, run the tool by hand with fewer sizes, pages or themes (`--sizes`,
`--pages`, `--themes`), or delete the artifact after downloading it.

### Limits of the checks

- Covered controls: only the control's centre is tested (a control partly covered at its
  edge is not reported).
- Cut texts compare the size hint with the width; a fixed-width button whose text fits can be
  reported (its size hint includes a minimum button width).
- Dialog position: modelled for the 9 sizes (the runner's own screen is one screen only); on a
  real screen the JSON also records whether the dialog was on the runner's screen (`on_screen`).

## Files

- `downloader/tools/ui_matrix.py`: the capture tool.
- `downloader/tools/ui_fake_data.py`: the fictitious database (adapted from the audit's
  `make_fake_db.py`).
- `downloader/tests/test_ui_matrix.py`: the 9 sizes, determinism of the data, the
  prototype's numbers, and a run on 1 size × 2 pages.
- `docs/audit/desktop-ux-n00/BASELINE_OFFSCREEN.md`: the summary of the local offscreen run
  (no PNGs in the repository).
