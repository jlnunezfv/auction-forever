# UX phase 1: navigable demo on fictitious data

Plan 25 §12 asks, at the end of phase 1, for a navigable PySide6 demo with
fictitious data, comparison captures and an acceptance script of about 15
minutes, reviewed by the product owner before phase 2 is authorised. This
branch (`claude/ux-phase1-demo`, based on the phase 1 integration branch)
adds only tools and this page: no app code changes.

## Run it

Requirements: Python 3.12 or newer, and once, in `downloader/`:
`pip install -r requirements.txt`.

- Windows: double-click `downloader/tools/demo_new_ui.bat`.
- Any system, from `downloader/`:

```
python tools/demo_new_ui.py                  # the new layout
python tools/demo_new_ui.py --classic        # the classic window on the same data
python tools/demo_new_ui.py --sync-scenarios # show Data › Status › Simulate
python tools/demo_new_ui.py --prepare-only   # build the folder, print the commands
python tools/demo_new_ui.py --folder <demo>  # start again on a folder it prepared
```

What it does:

1. Makes a NEW folder (a fresh temporary folder, or `--folder` naming a new or
   empty one; never inside the app folder).
2. Builds the invented database of `tools/ui_fake_data.py` in `<folder>/data`
   (fixed random seed, timed to the current hour so the data shows as fresh).
3. Writes `config.json` with fictitious API keys and EMPTY game folders
   (AddOns, SavedVariables, Price Broker, extra export, TSM), `prefs.json`
   with `ui_shell = new` (setup done, dark theme), the preview marker
   `AF-PREVIEW-COPY.txt` and `AF-DEMO-FICTITIOUS.json` (what made the folder).
4. Starts the real app: `python -m auction_forever --preview <folder>`
   (`--classic` added with `--classic`). In preview nothing is written outside
   the folder (N-05: no download, import, export, backup or addon install;
   the red band "PREVIEW · nothing is written to the game"), and the app
   makes no network request at all: no Wowhead name lookup ("Not fetched in
   preview"), no Battle.net, no GitHub (delta review 24-12; the audit hook
   refuses every connection and name lookup).

The folder stays after the app closes; delete it when done.

### Game sync in preview, and the simulated scenarios

Preview never writes Data.lua (PO decision 23-12, UX N-12), so the top bar
and Data › Status show the neutral **"Preview · Game sync disabled"**: no
red, no "Data.lua not written — Retry", nothing read or kept. To see the
sync stages in the demo, open **Data › Status › Simulate** and pick one
(Saved, not written · Writing · Error (write failed) · Pending /reload ·
Loaded: unknown (no receipt) · Loaded (valid receipt)). The Simulate button
appears only in preview, and only with **Settings › Show developer tools** on
or with `AF_DEMO_SYNC_SCENARIOS=1` set for the app (`--sync-scenarios` sets it;
on Windows: `set AF_DEMO_SYNC_SCENARIOS=1` before `demo_new_ui.bat`). Each
scenario is a fake model fed by fake events, labelled "Simulated", and writes
nothing; "Stop simulation" (or turning the developer tools off) shows the
preview state again.

### D-04 in the classic window

PO decision D-04 (23-12) applies to both windows: with `--classic`, Results ›
Profit, Holdings and My flips show the same ECO-01 warning band as the new
layout, and the realised-profit / capital-at-cost cards ("Profit made", "Not
yet made", "Money won / lost", "Profitability") are hidden; "Made in 7 days"
is shown as "Cash flow, 7 d".

### With a built AuctionForever.exe

The exe accepts the same `--preview <folder>` and `--classic` options, so
`--prepare-only` prints both commands, e.g.

```
"AuctionForever.exe" --preview "C:\Users\<you>\AppData\Local\Temp\af-demo-ui-xxxx"
```

Limits: the folder still has to be prepared with Python (the fictitious
database is built by the tool, not by the exe); keep the exe in another
folder than the demo folder; use an exe built from the same commit (the
database schema must match). The `windows-exe` job builds an exe for a
branch only in a manual run (Run workflow), after the Windows tests pass, and
`clean-artifacts.yml` deletes branch artifacts at its next run (under 24 h):
download it at once.

## Comparison captures

```
QT_QPA_PLATFORM=offscreen python tools/demo_captures.py --out <folder>
    [--sizes 1920x1032,1366x720,853x432] [--theme dark|light]
```

Classic (left) vs new (right), one composed PNG per screen and size, plus
`INDEX.md`: Today, the "What moved" card, Sell queue, Flips, Results ›
Overview (D-04 in both windows: ECO-01 band, no realised-profit cards),
Data › Status as the demo shows it in preview ("Preview · Game sync
disabled"), Data › Status at three sync stages outside preview (Loaded with
a receipt, loaded: unknown, error; set with invented reads of the app's
records, as `tests/test_status_n12.py` does; nothing is exported) and Help ›
Shortcuts. Each window is captured in its own process, on the fictitious
database, with the network off. When the classic window cannot be as small
as asked, the caption gives the size it kept (its minimum size).

## Test

`tests/test_demo_new_ui.py`: `--prepare-only` builds the folder (marker,
stamp, database, config with empty game folders, `ui_shell = new`, no
preview refusal), a used folder or one inside the app folder is refused, and
the real app started on the folder offscreen runs in preview with the new
layout (it writes its route and its preview temp folder inside the copy;
the sync stage is never "loaded"), then is stopped. It also checks that the
commands printed name "Preview · Game sync disabled", Data › Status ›
Simulate, the developer tools / `AF_DEMO_SYNC_SCENARIOS=1` and D-04 in the
classic window, that `--sync-scenarios` sets the variable, and that the
captures show the preview state (no "Data.lua not written").
