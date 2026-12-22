"""Loading, validating and saving the user's settings (config.json)."""

from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

REGIONS = ("us", "eu", "kr", "tw")
RULESET_TYPES = ("pve", "pvp", "rp", "rp_pvp", "other")
FACTIONS = ("alliance", "horde", "neutral")
# Shortest pause allowed between two Wowhead requests (seconds).
WOWHEAD_MIN_SECONDS = 2


def app_dir() -> Path:
    """Folder that holds config.json and data/.

    When packaged as an .exe this is the folder of the .exe, otherwise the
    `downloader` folder of the repository. In preview (--preview), the
    preview folder (the copy).
    """
    from . import preview
    preview_root = preview.root()
    if preview_root is not None:
        return preview_root
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def parallel_workers(setting, houses: int) -> int | None:
    """Threads to use for `houses` houses; None if the setting is invalid.

    0 or "all" means one per house (all at the same time).
    """
    if isinstance(setting, str):
        text = setting.strip().lower()
        if text == "all":
            setting = 0
        elif text.isdigit():
            setting = int(text)
        else:
            return None
    if isinstance(setting, bool) or not isinstance(setting, int) or setting < 0:
        return None
    if setting == 0:
        return max(1, houses)
    return max(1, min(setting, houses))


@dataclass
class Config:
    # Battle.net API credentials from https://develop.battle.net/access/clients
    client_id: str = ""
    client_secret: str = ""
    # One of: us, eu, kr, tw
    region: str = "eu"
    locale: str = "en_US"
    # How often to download, in minutes.
    interval_minutes: int = 15
    # How many auction houses to download at the same time: a number (1 = one
    # after the other) or 0 / "all" for all of them at once. Each house being
    # downloaded can use a few hundred MB of memory. The API rate limiter
    # applies whatever the number.
    parallel_downloads: int | str = 3
    # Which kinds of servers (rulesets) to download. "other" is any new kind
    # of ruleset Blizzard adds later that is none of the four known ones.
    rulesets: dict = field(
        default_factory=lambda: {"pve": True, "pvp": True, "rp": False, "rp_pvp": False,
                                 "other": True}
    )
    # Which auction houses to download.
    factions: dict = field(
        default_factory=lambda: {"alliance": True, "horde": True, "neutral": True}
    )
    # Your own auction house of each faction (homehouse.py): the API lists
    # several houses per faction and only one is the one you see in the game.
    # 0 = automatic (the house your in-game scans match), else a house id.
    home_houses: dict = field(
        default_factory=lambda: {"alliance": 0, "horde": 0, "neutral": 0}
    )
    # Download only your own auction house of each faction once it is known:
    # the other houses of the faction are no longer downloaded. Nothing stored
    # is ever deleted because of this setting (UX-PO-05); deleting the other
    # houses' history is a manual action in Maintenance, with a preview.
    only_my_house: bool = True
    # Where to save data. Relative paths are relative to the app folder.
    data_dir: str = "data"
    # Where the automatic database backups go (backup.py). Empty = <data>/backups.
    # Another drive is safer (and needed when the data drive is nearly full).
    backup_dir: str = ""
    # Where "Archive historical market data" (Maintenance, archive.py) moves the raw
    # downloads of the other auction houses. Empty = <data>/archive/market-data.
    # Another drive is fine; archived files are never deleted by the app.
    archive_dir: str = ""
    # Raw snapshots (.json.gz) older than this many days are moved to the archive
    # folder (archive_dir, with a manifest; archive.archive_old_downloads), never
    # deleted. 0 keeps everything in the data folder.
    keep_snapshots_days: int = 3
    # Price/sales history in data/history.db (SQLite).
    history_enabled: bool = True
    # Individual ended auctions in the history database are deleted after this
    # many days. Price and sales summaries are always kept. 0 keeps everything.
    keep_auction_days: int = 30
    # In-game scans (Auction Forever Scanner) are kept whole this many days;
    # after that only the auctions with a seller (yours) stay. 0 keeps everything.
    keep_ingame_days: int = 7
    # Scans older than this keep only the first scan of each house and day
    # (with its per-item summaries); the market sums stay. 0 keeps every scan.
    keep_scan_days: int = 30
    # Market sums per hour (faction_item_hourly) older than this become one
    # row per day (the average of its hours). 0 keeps every hour.
    keep_hourly_days: int = 90
    # Optional: full path of a .lua file to also write the price table to,
    # e.g. ...\World of Warcraft\_forever_\Interface\AddOns\AuctionForeverData\Data.lua
    addon_export_path: str = ""
    # Seconds between two requests to Wowhead when "Get all Wowhead names"
    # runs (wowhead.py). At least WOWHEAD_MIN_SECONDS, to stay polite.
    wowhead_seconds: float = 15
    # The AddOns folder of WoW: Forever, where "Install / update addon" puts
    # the Auction Forever Scanner addon (addon_install.py).
    wow_addons_path: str = ""
    # The SavedVariables folder where WoW saves the addon's scans
    # (ingame.py). Empty = found from wow_addons_path:
    # _forever_/WTF/Account/<every account>/SavedVariables.
    wow_savedvariables_path: str = ""
    # After reading the scanner's file, tell the addon what was imported
    # (scanner_note.py) so it frees those auctions and mail results from its
    # saved file at the next /reload or login.
    scanner_free_imported: bool = True
    # Price Broker Forever: after every download that saved new data, write
    # the recommended prices for the addon (broker_export.py).
    broker_enabled: bool = True
    # Folder of the price data addon. Empty = <wow_addons_path>/PriceBrokerForever_Data.
    broker_data_path: str = ""
    # Installing Price Broker Forever also installs its TSM bridge (the addon
    # folder OribosExchange), so TradeSkillMaster can post at the app's prices.
    broker_tsm_bridge: bool = True
    # TradeSkillMaster's addon folder, read for its disenchanting and vendor
    # tables (tsm_data.py). Empty = <wow_addons_path>/TradeSkillMaster.
    tsm_path: str = ""
    # Every behaviour setting and threshold of the analyses (tuning.py):
    # the Settings page edits them; missing ones use their default.
    analysis: dict = field(default_factory=dict)

    def validate(self) -> list[str]:
        """Return a list of human-readable problems (empty when valid)."""
        problems = []
        if not self.client_id or not self.client_secret:
            problems.append(
                "client_id and client_secret are empty. Create a client at "
                "https://develop.battle.net/access/clients and paste them into config.json."
            )
        if self.region not in REGIONS:
            problems.append(f"region must be one of {', '.join(REGIONS)} (got {self.region!r}).")
        if not isinstance(self.interval_minutes, int) or self.interval_minutes < 1:
            problems.append("interval_minutes must be a whole number of at least 1.")
        if parallel_workers(self.parallel_downloads, 1) is None:
            problems.append('parallel_downloads must be a whole number (1 or more), or 0 or'
                            ' "all" to download all houses at the same time.')
        if (isinstance(self.wowhead_seconds, bool)
                or not isinstance(self.wowhead_seconds, (int, float))
                or self.wowhead_seconds < WOWHEAD_MIN_SECONDS):
            problems.append(f"wowhead_seconds must be a number of at least"
                            f" {WOWHEAD_MIN_SECONDS} (seconds between Wowhead requests).")
        if not any(self.rulesets.get(k) for k in RULESET_TYPES):
            problems.append(f"Enable at least one ruleset ({', '.join(RULESET_TYPES)}).")
        if not any(self.factions.get(k) for k in FACTIONS):
            problems.append(f"Enable at least one faction ({', '.join(FACTIONS)}).")
        return problems

    def data_path(self, base: Path | None = None) -> Path:
        path = Path(self.data_dir)
        if not path.is_absolute():
            path = (base or app_dir()) / path
        return path


def config_path(base: Path | None = None) -> Path:
    return (base or app_dir()) / "config.json"


# One-line description written after every setting in config.json.
HELP = {
    "client_id": "Battle.net API client ID, from https://develop.battle.net/access/clients",
    "client_secret": "Battle.net API client secret (keep it private)",
    "region": "Battle.net region: us, eu, kr or tw",
    "locale": "Language of item names, e.g. en_US, es_ES, de_DE, fr_FR",
    "interval_minutes": "Minutes between downloads (Blizzard publishes new data about once an hour)",
    "parallel_downloads": 'Houses downloaded at the same time: 1 = one after the other,'
                          ' 0 or "all" = all at once (each can use a few hundred MB of memory)',
    "rulesets": "Kinds of servers to download (true = download)",
    "factions": "Auction houses to download (true = download)",
    "only_my_house": "Once your auction house of a faction is known, download only it (the"
                     " other houses of the faction are no longer downloaded; what is stored of"
                     " them is kept: deleting it is a separate action in Maintenance)",
    "home_houses": "Your own auction house of each faction (house id); 0 = automatic, the one"
                   " your in-game scans match. The other houses of the faction are other servers",
    "data_dir": "Folder for the downloaded data; a relative path is inside the app folder",
    "archive_dir": "Folder for the archive of historical market data (Maintenance > Archive"
                   " historical market data); empty = archive/market-data inside the data folder",
    "keep_snapshots_days": "Archive raw downloads after: raw downloads (.json.gz) of every"
                           " auction house, yours included, older than this many days are"
                           " moved one by one to the archive folder (archive_dir, checked copy"
                           " recorded in its manifest.jsonl), never deleted; only day folders"
                           " left empty are removed; the database is not changed; restored"
                           " files stay 7 days; 0 = never archive automatically (keep them in"
                           " the data folder)",
    "history_enabled": "Keep the price and sales history in data/history.db",
    "keep_auction_days": "Delete single ended auctions from the history after this many days"
                         " (price and sales summaries are kept); 0 = keep all",
    "keep_ingame_days": "Keep in-game scans whole this many days, then only your own auctions"
                        " in them; 0 = keep all",
    "keep_scan_days": "Keep every scan's per-item summary this many days, then only the first"
                      " scan of each house and day (market sums are kept); 0 = keep all",
    "keep_hourly_days": "Keep the market sums per hour this many days, then one row per day"
                        " (the average of its hours); 0 = keep all",
    "wowhead_seconds": f"Seconds between requests to Wowhead for item names (Get all Wowhead"
                       f" names); at least {WOWHEAD_MIN_SECONDS}",
    "wow_addons_path": "AddOns folder of WoW: Forever (...\\World of Warcraft\\_forever_\\"
                       "Interface\\AddOns), for Install / update addon; empty = not set",
    "wow_savedvariables_path": "SavedVariables folder where WoW saves the addon's scans"
                               " (...\\_forever_\\WTF\\Account\\<ACCOUNT>\\SavedVariables);"
                               " empty = found from the AddOns folder",
    "scanner_free_imported": "Let the Auction Forever Scanner addon free the scans and mail"
                             " results the app already imported (smaller file, faster import)",
    "broker_enabled": "Send the recommended prices to the Price Broker Forever addon after"
                      " every download",
    "broker_tsm_bridge": "Install the TSM bridge with Price Broker Forever (TradeSkillMaster"
                         " price sources OERealm = app price, OERegion = app floor)",
    "broker_data_path": "Folder for the Price Broker Forever prices (an addon folder named"
                        " PriceBrokerForever_Data); empty = inside the AddOns folder",
    "tsm_path": "TradeSkillMaster's addon folder, read (never changed) for its disenchanting and"
                " vendor tables on the Crafting page; empty = inside the AddOns folder",
    "addon_export_path": "Optional full path of an extra .lua file with the prices, for the addon;"
                         ' empty = none',
    "analysis": "Settings and thresholds of the analyses (Settings page, analysis tabs);"
                " a missing one uses its default",
}
NESTED_HELP = {
    "home_houses": {
        "alliance": "Your Alliance auction house id (0 = automatic)",
        "horde": "Your Horde auction house id (0 = automatic)",
        "neutral": "Your neutral (Blackwater) auction house id (0 = automatic)",
    },
    "rulesets": {
        "pve": "Normal (PvE) servers",
        "pvp": "PvP servers",
        "rp": "Roleplay servers",
        "rp_pvp": "Roleplay PvP servers",
        "other": "Any new kind of server Blizzard adds later",
    },
    "factions": {
        "alliance": "Alliance auction houses",
        "horde": "Horde auction houses",
        "neutral": "Neutral (Blackwater) auction houses",
    },
}


def _analysis_help() -> dict:
    from .tuning import PARAMS
    return {p.key: f"{p.label}: {p.help}" for p in PARAMS}


NESTED_HELP["analysis"] = _analysis_help()


class ConfigError(ValueError):
    """config.json could not be read."""


def strip_comments(text: str) -> str:
    """Remove // and /* */ comments and trailing commas (outside strings),
    so a commented config file can be read as JSON."""
    out = []
    i, n = 0, len(text)
    in_string = False
    while i < n:
        ch = text[i]
        if in_string:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == '"':
                in_string = False
            i += 1
            continue
        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
        elif text.startswith("//", i):
            while i < n and text[i] not in "\r\n":
                i += 1
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = n if end < 0 else end + 2
        else:
            out.append(ch)
            i += 1
    # Trailing commas: a comma followed only by whitespace and } or ].
    cleaned = "".join(out)
    result = []
    in_string = False
    i = 0
    while i < len(cleaned):
        ch = cleaned[i]
        if in_string:
            result.append(ch)
            if ch == "\\" and i + 1 < len(cleaned):
                result.append(cleaned[i + 1])
                i += 2
                continue
            if ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
            result.append(ch)
        elif ch == ",":
            j = i + 1
            while j < len(cleaned) and cleaned[j] in " \t\r\n":
                j += 1
            if j >= len(cleaned) or cleaned[j] not in "}]":
                result.append(ch)
        else:
            result.append(ch)
        i += 1
    return "".join(result)


def _empty(value) -> bool:
    return value is None or value == "" or value == {} or value == []


def _merge_duplicates(pairs):
    """A key written twice keeps the value that is not empty (the later one if both are)."""
    out: dict = {}
    for key, value in pairs:
        if key in out and _empty(value) and not _empty(out[key]):
            continue
        out[key] = value
    return out


def parse_config_text(text: str) -> dict:
    try:
        raw = json.loads(strip_comments(text), object_pairs_hook=_merge_duplicates)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"config.json is not valid: {exc.msg} at line {exc.lineno},"
                          f" column {exc.colno}.") from exc
    if not isinstance(raw, dict):
        raise ConfigError("config.json must contain { ... } with the settings.")
    return raw


def render_config(values: dict, extra: dict | None = None) -> str:
    """config.json text: every setting followed by a comment saying what it is."""
    lines = ["{",
             "  // Auction Forever settings. Each setting is followed by a comment that",
             "  // explains it. Missing settings are added with their default value when",
             "  // the app starts. After editing, click 'Reload config.json' in Settings."]
    items = list(values.items()) + list((extra or {}).items())
    for index, (key, value) in enumerate(items):
        last = index == len(items) - 1
        comma = "" if last else ","
        help_text = HELP.get(key, "Not used by this version of the app (kept as written)")
        if isinstance(value, dict) and key in NESTED_HELP:
            lines.append(f"  {json.dumps(key)}: {{  // {help_text}")
            sub = list(value.items())
            for j, (k, v) in enumerate(sub):
                sub_comma = "" if j == len(sub) - 1 else ","
                sub_help = NESTED_HELP[key].get(k, "Not used by this version of the app")
                lines.append(f"    {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}"
                             f"{sub_comma}  // {sub_help}")
            lines.append(f"  }}{comma}")
        else:
            lines.append(f"  {json.dumps(key)}: {json.dumps(value, ensure_ascii=False)}"
                         f"{comma}  // {help_text}")
    lines.append("}")
    return "\n".join(lines) + "\n"


def _config_values(raw: dict) -> tuple[dict, dict]:
    """(settings with defaults for missing ones, unknown keys kept as written)."""
    defaults = asdict(Config())
    values = {}
    for key, default in defaults.items():
        value = raw.get(key, default)
        if isinstance(default, dict):
            value = {**default, **value} if isinstance(value, dict) else dict(default)
        values[key] = value
    extra = {k: v for k, v in raw.items() if k not in defaults}
    return values, extra


def load_config(path: Path) -> tuple[Config, bool]:
    """Load config from `path`. Creates it with defaults if missing.

    Every time, the file is completed: missing settings are added with their
    default value and each setting gets its explaining comment. The previous
    file is kept as config.json.bak first. The user's values are never changed.
    Returns (config, created) where `created` is True when a new file was written.
    Raises ConfigError when the file cannot be read (it is then left untouched).
    """
    created = not path.exists()
    text = "" if created else path.read_text(encoding="utf-8-sig")
    raw = {} if created else parse_config_text(text)
    values, extra = _config_values(raw)
    wanted = render_config(values, extra)
    if wanted != text:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not created:
            backup = path.with_name(path.name + ".bak")
            backup.write_text(text, encoding="utf-8")
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(wanted, encoding="utf-8")
        tmp.replace(path)
    cfg = Config(**values)
    cfg.region = str(cfg.region).lower()
    from . import preview
    if preview.active():   # the game folders are not used in preview
        cfg = preview.sanitize_config(cfg)
    from . import tuning
    tuning.apply(cfg.analysis)
    return cfg, created


def save_config(cfg: Config, path: Path) -> None:
    from .settings import write_atomic
    write_atomic(path, render_config(asdict(cfg)))  # never half a file (settings.py)
