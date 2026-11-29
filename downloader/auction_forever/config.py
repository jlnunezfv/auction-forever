"""Loading, validating and saving the user's settings (config.json)."""

from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

REGIONS = ("us", "eu", "kr", "tw")
RULESET_TYPES = ("pve", "pvp", "rp", "rp_pvp", "other")
FACTIONS = ("alliance", "horde", "neutral")


def app_dir() -> Path:
    """Folder that holds config.json and data/.

    When packaged as an .exe this is the folder of the .exe, otherwise the
    `downloader` folder of the repository.
    """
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
    # Where to save data. Relative paths are relative to the app folder.
    data_dir: str = "data"
    # Raw snapshots (.json.gz) older than this are deleted. 0 keeps everything.
    keep_snapshots_days: int = 3
    # Price/sales history in data/history.db (SQLite).
    history_enabled: bool = True
    # Individual ended auctions in the history database are deleted after this
    # many days. Price and sales summaries are always kept. 0 keeps everything.
    keep_auction_days: int = 30
    # Optional: full path of a .lua file to also write the price table to,
    # e.g. ...\World of Warcraft\_forever_\Interface\AddOns\AuctionForeverData\Data.lua
    addon_export_path: str = ""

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


def load_config(path: Path) -> tuple[Config, bool]:
    """Load config from `path`. Creates it with defaults if missing.

    Returns (config, created) where `created` is True when a new file was written.
    """
    if not path.exists():
        cfg = Config()
        save_config(cfg, path)
        return cfg, True
    raw = json.loads(path.read_text(encoding="utf-8"))
    defaults = asdict(Config())
    known = {k: raw[k] for k in defaults if k in raw}
    cfg = Config(**{**defaults, **known})
    # Fill in missing keys inside the nested dictionaries.
    cfg.rulesets = {**defaults["rulesets"], **(cfg.rulesets or {})}
    cfg.factions = {**defaults["factions"], **(cfg.factions or {})}
    cfg.region = str(cfg.region).lower()
    return cfg, False


def save_config(cfg: Config, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(cfg), indent=2) + "\n", encoding="utf-8")
