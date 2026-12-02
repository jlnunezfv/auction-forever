"""Where every setting lives, in one place.

There are two settings files, next to the app (AuctionForever.exe):

* config.json: what the downloads, the jobs and the formulas use (API
  client, region, folders, Settings > Background work and the formula
  settings under "analysis"). Written by Settings > Save; every value
  has its explaining comment (config.py).
* prefs.json: what the window remembers while you use it (theme, columns,
  the auction house shown, "My auction house"...). Saved at every change
  (prefs.py).

The database holds no settings, only data and the state of the jobs (meta).

This module is the only code that knows the two file names and how they are
written (atomically: a crash never leaves half a file), reads a window
choice that a background job needs (home_market), and saves / restores both
files together (Settings > Files > Export settings / Import settings; every
backup also keeps a copy, backup.py).
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

CONFIG_FILE = "config.json"
PREFS_FILE = "prefs.json"
BUNDLE_FORMAT = 1
SECRET_KEYS = ("client_secret",)  # never written to an export or a backup


def config_path(base) -> Path:
    return Path(base) / CONFIG_FILE


def prefs_path(base) -> Path:
    return Path(base) / PREFS_FILE


def write_atomic(path, text: str) -> None:
    """Write a whole file or nothing: a temporary file renamed over it."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def home_market(base) -> str:
    """The "My auction house" chosen in the window, or "" (prefs.json)."""
    if base is None:
        return ""
    value = _read_json(prefs_path(base)).get("home_market")
    return value if isinstance(value, str) else ""


class BundleError(ValueError):
    pass


def bundle(base) -> dict:
    """Both settings files as one document (without the API secret)."""
    from .config import parse_config_text

    try:
        config = parse_config_text(config_path(base).read_text(encoding="utf-8-sig"))
    except OSError:
        config = {}
    for key in SECRET_KEYS:
        config.pop(key, None)
    return {"format": BUNDLE_FORMAT, "app": "Auction Forever", "saved_at": int(time.time()),
            "config": config, "prefs": _read_json(prefs_path(base))}


def save_bundle(base, path) -> Path:
    path = Path(path)
    write_atomic(path, json.dumps(bundle(base), indent=1))
    return path


def restore_bundle(base, path) -> list[str]:
    """Put the settings of an exported file (or a backup) back. The API
    secret of the current config.json is kept; the files replaced are kept
    as .bak. Returns the files written. The app must restart to use them."""
    from .config import _config_values, parse_config_text, render_config

    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise BundleError(f"The file cannot be read: {exc}") from exc
    if not isinstance(data, dict) or data.get("app") != "Auction Forever" \
            or not isinstance(data.get("config"), dict) or not isinstance(data.get("prefs"), dict):
        raise BundleError("This is not a settings file of Auction Forever.")
    if int(data.get("format", 0)) > BUNDLE_FORMAT:
        raise BundleError("These settings come from a newer version of the app: update it first.")
    cfg_file = config_path(base)
    try:
        current = parse_config_text(cfg_file.read_text(encoding="utf-8-sig"))
    except OSError:
        current = {}
    config = dict(data["config"])
    for key in SECRET_KEYS:
        if key in current:
            config[key] = current[key]
    values, extra = _config_values(config)
    written = []
    for file, text in ((cfg_file, render_config(values, extra)),
                       (prefs_path(base), json.dumps(data["prefs"], indent=2))):
        if file.exists():
            file.with_name(file.name + ".bak").write_bytes(file.read_bytes())
        write_atomic(file, text)
        written.append(file.name)
    return written
