"""Window preferences (theme, names, columns, layout...) kept in prefs.json
next to config.json. Separate from config.json: these change while you use
the window and are not download settings (settings.py: where each setting
lives)."""

from __future__ import annotations

import json
import logging
from pathlib import Path

log = logging.getLogger(__name__)

DEFAULTS = {
    "theme": "system",          # system / light / dark
    "names": "blizzard",        # blizzard / wowhead
    "market": "",               # context: auction house shown, e.g. pve_horde (markets.py);
                                # "" = My auction house (home_market)
    "page": "home",
    "ingame_seen": 0,           # start time of the newest in-game scan already seen
    "show_downloads": "latest",  # latest / last / all
    "last_downloads": 3,
    "chart_days": 7,
    "home_market": "",          # My auction house ("" = of the latest in-game scan, else PvE Horde)
    "old_data_dir": "",         # data folder left behind by Move data..., until deleted
    "assistant_hours": 8,
    "opportunity_discount": 0.2,
    "flips_notified": {},       # item:suffix -> computed_at of the last flip notice
    "flips_near": False,        # Opportunities: also show the near misses
    "flip_budget": 0,           # Opportunities, budget picker: gold to spend (copper)
    "flip_budget_hours": 0,     # ... and the flip time: 2, 8, 24 or 0 = any
    "craft_profit_rule": "",    # Crafting: profit filter ("", "gold" or "pct")
    "shuffle_only_profit": False,  # Crafting Shuffle: "Only profitable" ticked
    "gold_characters": None,    # Gold page: characters chosen (None = all)
    "gold_period": 0,           # Gold page: days shown (0 = the Settings default, -3 today)
    "bags_character": "",       # Sell > In your bags: character shown ("" = all)
    "gold_bucket": "",          # Gold page: chart bars ("" automatic, hour, day, week)
    "settings_tab": 0,
    "settings_view": "simple",  # Settings: simple / advanced
    "setup_done": False,        # First-time setup finished or closed once
    "auto_buy_list_b1": False,  # PR B1: automatic buy list turned off once and the notice shown
    "pro_columns": False,       # tables: every analyst column (True) or the Simple view
    "hidden_columns": {},       # table key -> [column keys]
    "column_widths": {},        # table key -> {column key: width}
    "column_order": {},         # table key -> [column keys, left to right] (moved by dragging)
    "window": None,             # saved geometry (base64)
    # UX N-10 (plan 25 §5): the interface. The classic window ignores these keys.
    "ui_shell": "classic",      # classic (MainWindow) / new (ShellWindow); switched in the window
    "ui_shell_fallback": "",    # why the new interface last failed to start ("" = it did not)
    "shell_page": "",           # route of the new interface shown last ("dest/sub[#tab]")
    "dev_tools": False,         # new interface: Show developer tools (the Lab destination)
    # UX N-11 (doc 21 §5.1): the keyboard shortcuts of the new interface (gui/shortcuts.py).
    "shortcut_scheme": "new",   # new / classic (temporary): Ctrl+4 ... Ctrl+8 of the new window
    "shortcut_hint_until": 0,   # end of the hints after a key that changed (0 = not started)
    "shortcut_hint_counts": {},  # key -> hints shown (at most 3 per key)
    "what_moved_seen": "",      # version whose "What moved" card was closed ("" = not yet)
    "sync_state": None,         # new interface: the App -> game sync stage (gui/ui/sync.py,
                                # SyncModel.to_dict), kept across restarts (plan 25 §3.4)
    "sync_reload_minutes": 30.0,  # new interface, Settings › Advanced: "type /reload" shown
                                # this long after a write, then "load not confirmed"
    "splitters": {},
}


class Prefs:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.values = dict(DEFAULTS)
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                self.values.update({k: v for k, v in loaded.items() if k in DEFAULTS})
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as exc:
            log.warning("Ignoring unreadable %s: %s", self.path, exc)

    def __getitem__(self, key: str):
        return self.values.get(key, DEFAULTS.get(key))

    def __setitem__(self, key: str, value) -> None:
        self.values[key] = value
        self.save()

    def reload(self) -> None:
        """Read the file again (after Import settings)."""
        self.values = Prefs(self.path).values

    def save(self) -> None:
        from .settings import write_atomic
        try:
            write_atomic(self.path, json.dumps(self.values, indent=2))
        except OSError as exc:
            log.warning("Could not save %s: %s", self.path, exc)

    # per-table settings
    def hidden(self, table: str) -> set[str]:
        return set(self["hidden_columns"].get(table, []))

    def set_hidden(self, table: str, keys: set[str]) -> None:
        hidden = dict(self["hidden_columns"])
        hidden[table] = sorted(keys)
        self["hidden_columns"] = hidden
