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
- No publishing, no release. The artifact holds the PNGs, JSON, `SUMMARY.md`, `report.json`,
  `checks.json`, `windows_screen.json` and `index.html`; its download is a ZIP of all of it.
- The job runs with `permissions: contents: read` (it needs no write access).
- **The summary is printed in the job log and on the run's page** (`$GITHUB_STEP_SUMMARY`), so the
  results can be read without downloading the artifact.

### Which window: input `ui_shell` (PO decision 6, 23-12)

The manual run has a second input, `ui_shell` (choice `classic` | `new` | `both`, default
`classic`). The job passes `--shell <value>` to `tools/ui_matrix.py` **only when that
branch's tool has it** (it reads `ui_matrix.py --help`): on this branch (N-00) the tool has
no `--shell` and captures the classic window, as before; `new` or `both` on a branch whose
tool lacks them stops the job with an error instead of capturing the wrong window. The
`--shell new` / `--shell both` tool is the one of N-13 (`claude/ux-n13-sizes`, PR #175):
`both` writes `ui-captures/classic/`, `ui-captures/new/`, and `SIZES.md`, `SUMMARY.md`,
`index.html` at the top. The job still never runs on `main` nor by itself.

### Real Windows platform and the screen of each run

- The job sets `QT_QPA_PLATFORM=windows`: Qt's real Windows platform plugin (native frame,
  Segoe UI, the runner's real screen), never `offscreen`. A step after the captures
  **fails the job if any capture process reports another platform** (`runs[].platform` of
  every `report.json`).
- Each capture process records its screen in `report.json` (`runs[].screen`): geometry and
  available geometry (logical px), devicePixelRatio, logical DPI (N-13 also: physical DPI,
  screen name, number of screens). Each capture records the window's inside
  (`actual_window`), the frame (measured on the real screen), the window's frame geometry,
  the screen's geometry and available space.
- A PowerShell step writes `ui-captures/windows_screen.json`: the runner's display as
  Windows itself reports it (`System.Windows.Forms.Screen`: bounds, working area, the
  taskbar's px on each edge, AppliedDPI and its scaling %, the video mode).
- `index.html` (Screen tab) shows per process: physical px (logical × devicePixelRatio),
  logical px, available space, taskbar (side and px), devicePixelRatio, logical DPI,
  effective scaling, frame, first / minimum window and the window's inside per size.

### Report and HTML index (PO decisions 1 and 6, 23-12)

`downloader/tools/ui_index.py` (pure Python, no Qt; run by the job after the captures, and by
the N-13 tool itself) reads the `report.json` (one run, or `classic/` + `new/`) and writes
`index.html` and `checks.json`. The job also puts the checks table on the run's page.

`index.html` is static and self-contained: inline CSS, script and data, **no external URL**
(no CDN, font or link out); the captures are the PNG files next to it (relative paths), so it
works from the unzipped artifact. Texts from the reports are set with `textContent` only.

- Filters: window (classic, new, or **classic and new side by side** for the same page:
  classic routes are paired with their new route through `gui/nav.py ROUTE_ALIASES`),
  pages / dialogs, resolution, scaling, theme, page, "only with problems".
- Click a capture to see it at **full size** (its real pixels; Esc or click to close).
- Tabs: Captures, Checks, Screen, Performance, Themes.

Overflow is reported in three kinds (PO decision 1): **window** overflow (the window is larger
than the available space: px beyond it, wide / high), **page** overflow (the page itself, or a
scroll area that is not a table, scrolls sideways; for the new window its page scroll area),
**inner table** overflow (a table's columns are wider than the table: px over, per table).

The automatic checks (one row per window), each tagged with its source:

| Check | Source on the job | Source locally | Version |
|---|---|---|---|
| Window overflow (px beyond the available space) | Windows real | offscreen | N-00 tool |
| Page overflow (page / non-table scroll area h-scroll) | Windows real | offscreen | N-00 tool (new window's page scroll: N-13) |
| Inner table overflow (px) | Windows real | offscreen | N-00 tool |
| Inaccessible controls (outside, cut, covered) | Windows real | offscreen | N-00 tool |
| Truncated texts | Windows real | offscreen | N-00 tool |
| Overlaps (two visible controls / texts drawn over each other, ≥ 3×3 px of their visible parts) | Windows real | offscreen | N-13 tool ("not measured" with the N-00 tool) |
| Hidden buttons (a button outside, cut or covered) | Windows real | offscreen | N-00 tool |
| Dialogs that exceed the available space (size or position); dialog buttons visible | Windows real | offscreen | N-00 tool; buttons: N-13 |
| Every destination visible (sidebar / ☰ overlay) | Windows real | offscreen | N-13 tool (new window) |
| Every page opens and loads with no app error | Windows real | offscreen | N-00 tool |
| Differences between themes (layout light vs dark, same size and page) | Windows real | offscreen | both |
| Performance (start-up, first visit, cached switch; per size; classic vs new) | Windows real | offscreen | both |
| Screen: physical / logical size, available space, taskbar, devicePixelRatio, DPI, window inside | Windows real (`windows_screen.json` + `runs[].screen`) | offscreen (the offscreen platform's own screen: not meaningful) | both |

**Still manual** (tagged `manual` in every report, whatever the platform): real Windows
display scaling 125 / 150 % (the runner is at 100 % and the job emulates it with
`QT_SCALE_FACTOR`, whose native frame is not scaled); physical 1280×720 and 1366×768
monitors; taskbar on another edge / auto-hidden / taller, and several monitors with mixed
scaling; Windows "Make text bigger" and high contrast; keyboard only (focus order, every
destination and dialog reachable); screen reader (Narrator); visual judgement of both
themes and of the flagged captures; maximise / snap / a saved geometry from another screen.

### Retention: 14 days (PO decision 5, 23-12)

Before 23-12 the artifact was kept only until the next clean (under 24 h). Now:

- the job uploads `ui-captures` with `retention-days: 14`;
- `.github/workflows/clean-artifacts.yml` keeps every `ui-captures` artifact created in the
  last 14 days, whatever its branch. **Every other artifact keeps exactly the rule of
  before** (per name, the 3 newest of `main`; everything else is deleted). Only the `$kept`
  part of the jq filter changes:

  ```diff
   (map(select(.expired | not)) | group_by(.name)
  - | map(map(select(.workflow_run.head_branch == "main"))
  -       | sort_by(.created_at) | reverse | .[:$keep] | map(.id)) | add // []) as $kept
  + | map(if .[0].name == $ui_name
  +       then map(select(.created_at >= $ui_since))
  +       else map(select(.workflow_run.head_branch == "main"))
  +            | sort_by(.created_at) | reverse | .[:$keep] end
  +       | map(.id)) | add // []) as $kept
   | map(select(.expired | not) | select(.id as $id | $kept | index($id) | not) | .id) | .[]
  ```

  with `--arg ui_name ui-captures --arg ui_since "$(date -u -d "-14 days" +%Y-%m-%dT%H:%M:%SZ)"`.

- Dry run (jq 1.7, no network, nothing deleted) on 13 sample artifacts, "now" = 23-12-2026
  09:00 UTC (`ui_since` 2026-12-09T09:00:00Z); `tests/test_clean_artifacts.py` runs the
  filter **read from the workflow file** on the same sample in every CI run:

  | id | name | created | branch | before: deleted | after: deleted |
  |---|---|---|---|---|---|
  | 1–3 | AuctionForever-windows | 20–22-12 | main | no | no |
  | 4 | AuctionForever-windows | 19-12 | main (4th) | **yes** | **yes** |
  | 5 | AuctionForever-windows | 23-12 | claude/x | **yes** | **yes** |
  | 6 | addon | 23-12 | main | no | no |
  | 7 | addon | 01-12 | feature | **yes** | **yes** |
  | 8 | ui-captures | 23-12 (2 h) | claude/ux-n13-sizes | **yes** | no |
  | 9 | ui-captures | 14-12 (9 days) | claude/ux-n00-captures | **yes** | no |
  | 10 | ui-captures | 05-12 (18 days) | claude/ux-n00-captures | **yes** | **yes** |
  | 11, 12 | (expired) | | | no | no |
  | 13 | ui-captures | 20-12 | main | no | no |

  Deleted before: `4 5 7 8 9 10`; after: `4 5 7 10`. Without the `ui-captures` rows the two
  lists are identical (`4 5 7`): the other artifacts are not affected.

### Storage estimate (PO decision 5)

Measured locally on 23-12 (Linux offscreen, scale 1, every size × page × theme, dialogs):
classic **82 MB** (428 PNGs), new **94 MB** (756 PNGs: its dialogs are captured at each
size), `index.html` 1.1 MB. On the job the 125 % and 150 % processes write physical pixels
(1.56× and 2.25× the pixels): × ≈ 1.6. PNGs barely compress further in the artifact's ZIP.

| `ui_shell` | Artifact (estimate) | GB-months per run (× 14 / 30 days) |
|---|---|---|
| classic | ≈ 130 MB (82 × 1.6) | ≈ 0.06 |
| new | ≈ 150 MB (94 × 1.6) | ≈ 0.07 |
| both | ≈ 285 MB (176 × 1.6 + index) | ≈ 0.13 |

Stored at a time = artifact × runs in the last 14 days:

| Runs in 14 days | classic | both |
|---|---|---|
| 1 | 0.13 GB | 0.29 GB |
| 3 | 0.39 GB | 0.86 GB |
| 5 | 0.65 GB | 1.4 GB |
| 10 | 1.3 GB | 2.9 GB |

Against ≈ 134 MB of live artifacts on 22-12 (the 3 newest exes of `main` and the addon).
Additional storage = the table above (before 23-12 the `ui-captures` artifacts were deleted
within 24 h, ≈ 0.004 GB-months per run). If the account's included Actions storage is small,
a few `both` runs fill a large part of it: delete an artifact by hand once it is downloaded
and its results are kept in the project files, or run fewer sizes / pages / themes
(`--sizes`, `--pages`, `--themes`, by hand). Wall time on the runner: ≈ 5–8 min for one
window, ≈ 10–16 min for `both` (offscreen locally: 84 s classic + 121 s new); the job's
timeout is 75 min.

- The job tries to set the runner's screen to 1920×1080 (`Set-DisplayResolution`; the default
  is 1024×768). If that fails, it carries on. The window is still captured at its fixed
  logical size, and the JSON records the screen and whether Windows clamped the window
  (`size_differs`, `runner_clamped`, `below_minimum`).

### Estimated cost per run with `ui_captures`

| Item | Estimate |
|---|---|
| `ui-captures` job, wall time | classic or new 5–8 min (checkout + Python + PySide6 ≈ 1–2 min; 3 processes × 2 themes ≈ 2–5 min; upload ≈ 1 min); both ≈ 10–16 min |
| Billed minutes (Windows counts 2×) | ≈ 10–16 min per run for one window, ≈ 20–32 for `both` |
| Jobs a manual run already started before this PR | `test` ≈ 4 min Linux, plus `windows-exe` ≈ 10 min wall = 20 billed. These do not change, but they run too |
| Artifact size and storage | see the storage estimate above |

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
- `downloader/tools/ui_index.py`: `index.html` and the source-tagged checks;
  `downloader/tests/test_ui_index.py` (synthetic reports, no Qt).
- `downloader/tests/test_clean_artifacts.py`: the dry run of the clean filter (needs `jq`).
- `docs/audit/desktop-ux-n00/BASELINE_OFFSCREEN.md`: the summary of the local offscreen run
  (no PNGs in the repository).
