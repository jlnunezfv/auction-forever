"""One download run: find the selected auction houses and save their auctions."""

from __future__ import annotations

import json
import logging
import pickle
import time
from contextlib import nullcontext
import queue
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from .api import ApiError, BattleNetClient, BudgetError
from .config import Config, parallel_workers
from . import kpis, storage
from .history import HistoryDB, prepare_scan
from . import progress as P

log = logging.getLogger(__name__)

# Item names looked up per download run. The API budget (see ratelimit.py)
# also pauses lookups when an hour gets busy; missing names are retried on
# every following run until all are loaded.
ITEM_NAMES_PER_RUN = 10_000



def scan_days(cfg) -> int:
    """Days every scan is kept whole (keep_scan_days), never fewer than the
    single auctions are kept + 2 (their first and last scan stay). 0 = all."""
    if cfg.keep_scan_days <= 0:
        return 0
    return max(cfg.keep_scan_days, cfg.keep_auction_days + 2 if cfg.keep_auction_days else 0)

class DownloadIncomplete(Exception):
    """A download that must not be saved (failed or suspicious house data)."""

# Known WoW: Forever ruleset ids, used when the name is not recognisable.
KNOWN_RULESET_IDS = {1: "pvp", 2: "pve", 3: "rp", 15: "rp_pvp"}


def classify_ruleset(ruleset_id: int, name: str) -> str:
    """Map a ruleset to one of: pve, pvp, rp, rp_pvp."""
    text = (name or "").lower().replace("-", " ")
    roleplay = "roleplay" in text or "role play" in text or text.split()[:1] == ["rp"]
    pvp = "pvp" in text or "player versus player" in text
    if roleplay and pvp:
        return "rp_pvp"
    if roleplay:
        return "rp"
    if pvp:
        return "pvp"
    if "normal" in text or "pve" in text:
        return "pve"
    # A kind of ruleset added after this app was written: "other".
    return KNOWN_RULESET_IDS.get(ruleset_id, "other")


def classify_house(name: str) -> str:
    """Map an auction house name to alliance, horde or neutral."""
    text = (name or "").lower()
    if "alliance" in text:
        return "alliance"
    if "horde" in text:
        return "horde"
    return "neutral"  # Blackwater / goblin houses


def _name(value) -> str:
    # Without a locale the API returns {"en_US": "..."}; handle both forms.
    if isinstance(value, dict):
        return str(value.get("en_US") or next(iter(value.values()), ""))
    return str(value or "")


def _entries(doc: dict, *keys: str) -> list[dict]:
    """Return the first list of dicts with an `id` found under one of `keys`."""
    for key in keys:
        value = doc.get(key)
        if isinstance(value, list):
            return [v for v in value if isinstance(v, dict) and "id" in v]
    return []


@dataclass
class House:
    id: int
    name: str
    faction: str
    # A ruleset id that lists this house, used to build its URL.
    ruleset_id: int
    rulesets: list[str] = field(default_factory=list)


@dataclass
class RunResult:
    started: str
    houses_saved: int = 0
    houses_unchanged: int = 0
    auctions: int = 0
    requests: int = 0
    houses_empty: int = 0
    aborted: bool = False
    errors: list[str] = field(default_factory=list)
    houses_listed: int = 0      # houses the API lists, before the settings filter
    houses_selected: int = 0    # houses downloaded because of the settings
    new_houses: list[str] = field(default_factory=list)      # appeared since last run
    missing_houses: list[str] = field(default_factory=list)  # no longer listed
    houses_unavailable: list[str] = field(default_factory=list)  # listed, 404, never had data

    def summary(self) -> str:
        if self.aborted:
            text = self.errors[-1] if self.errors else "Download incomplete, nothing was saved"
            return f"{text} ({self.requests:,} API requests). Will retry at the next download."
        text = ""
        if self.new_houses:
            text += f"NEW auction house(s) found: {'; '.join(self.new_houses)}. "
        if self.missing_houses:
            text += f"No longer listed by the API: {'; '.join(self.missing_houses)}. "
        text += (f"{self.houses_saved} of {self.houses_selected} house(s) with new data, "
                f"{self.houses_unchanged} without new data yet, {self.auctions:,} auctions")
        if self.houses_empty:
            text += f", {self.houses_empty} empty house(s) skipped"
        if self.houses_unavailable:
            text += (f", {len(self.houses_unavailable)} listed house(s) without data yet"
                     f" ({'; '.join(self.houses_unavailable)})")
        if self.errors:
            text += f", {len(self.errors)} error(s)"
        text += f", {self.requests:,} API requests"
        return text


@dataclass
class Staged:
    """A downloaded house written to a temporary raw file, waiting to be saved."""
    tmp: object             # Path of the temporary .json.gz.tmp file
    final: object           # its name once the download is saved
    last_modified: str | None
    taken_at: datetime
    count: int              # auctions + commodities
    broken: int             # auctions without id or item
    summary: dict           # storage.summarize(), for the latest/ files
    prepared: object = None  # Path of the pickled history.PreparedScan (or None)


class Downloader:
    """Downloads the selected auction houses and saves the new scans.

    It computes no statistics: once a download is saved it marks its hours
    as waiting for the statistics job (statsjob.py, its own process) and
    calls on_saved(), so the statistics start while this process goes on
    with the files and the item names.
    """

    def __init__(self, cfg: Config, client: BattleNetClient | None = None, base_dir=None,
                 on_saved=None):
        from . import tuning
        tuning.apply(cfg.analysis)  # the download process uses the user's settings
        self.on_saved = on_saved
        self.cfg = cfg
        self.client = client or BattleNetClient(cfg.client_id, cfg.client_secret,
                                                cfg.region, cfg.locale)
        self.base_dir = base_dir
        self.data_dir = cfg.data_path(base_dir)
        # Remembers the Last-Modified header per house so unchanged data is skipped.
        self._last_modified: dict[int, str] = {}
        self.history = (HistoryDB(self.data_dir / "history.db")
                        if cfg.history_enabled else None)
        self.limiter = getattr(self.client, "limiter", None)
        if self.limiter and self.history:
            # Requests made before a restart still count for the hourly limit.
            self.limiter.preload(self.history.api_request_times(time.time() - 3600))
        self._run_requests = 0
        self.catalog: dict[int, House] = {}
        self.progress = P.DownloadProgress(
            request_counter=lambda: self.limiter.total if self.limiter else 0)

    def _save_request_counts(self) -> None:
        if not self.limiter:
            return
        times = self.limiter.take_unsaved()
        self._run_requests += len(times)
        if self.history and times:
            self.history.add_api_requests(times)

    def close(self) -> None:
        if self.history:
            self.history.close()

    def _known_last_modified(self, house_id: int) -> str | None:
        if house_id not in self._last_modified and self.history:
            value = self.history.last_modified(self.cfg.region, house_id)
            if value:
                self._last_modified[house_id] = value
        return self._last_modified.get(house_id)

    # -- discovery ----------------------------------------------------------
    def find_houses(self) -> list[House]:
        """The houses to download, asked to the API at every run.

        Nothing is hard-coded: every ruleset in the index is listed and the
        houses of each are read, so houses Blizzard adds are picked up at the
        next download. `self.catalog` keeps every house the API listed (also
        those the settings leave out), to spot new and removed houses.
        """
        index, _ = self.client.get("/data/wow/ruleset/index")
        rulesets = _entries(index, "rulesets", "results", "items")
        houses: dict[int, House] = {}
        catalog: dict[int, House] = {}
        for rs in rulesets:
            rs_type = classify_ruleset(int(rs["id"]), _name(rs.get("name")))
            # The trailing slash is required by the API.
            house_index, _ = self.client.get(f"/data/wow/ruleset/{rs['id']}/auctions/")
            for h in _entries(house_index, "auctions", "houses", "auction_houses"):
                name = _name(h.get("name"))
                faction = classify_house(name)
                for target, wanted in ((catalog, True),
                                       (houses, bool(self.cfg.rulesets.get(rs_type))
                                        and bool(self.cfg.factions.get(faction)))):
                    if not wanted:
                        continue
                    house = target.setdefault(int(h["id"]), House(int(h["id"]), name, faction,
                                                                  int(rs["id"])))
                    if rs_type not in house.rulesets:
                        house.rulesets.append(rs_type)
        self.catalog = catalog
        if getattr(self.cfg, "only_my_house", False) and self.history is not None:
            # Your house of a faction is known: the others are other servers.
            from . import homehouse
            home = homehouse.stored_home(self.history.conn, self.cfg.region)
            houses = {i: h for i, h in houses.items()
                      if not homehouse.is_skipped(i, h.faction, home)}
        return sorted(houses.values(), key=lambda h: h.id)

    def _not_open_yet(self, house: House, error: Exception) -> bool:
        """A 404 for a house that never had auctions stored."""
        if getattr(error, "status", None) != 404:
            return False
        if self.history is None:
            return True
        return not self.history.last_auction_count(self.cfg.region, house.id)

    def _check_house_list(self, houses: list[House], result: RunResult, now: datetime) -> None:
        """Compare the houses the API lists now with the last run's list."""
        catalog = getattr(self, "catalog", {}) or {h.id: h for h in houses}
        result.houses_listed = len(catalog)
        result.houses_selected = len(houses)
        if not self.history:
            return
        known_text = self.history.get_meta(f"known_houses_{self.cfg.region}")
        known = {int(k): v for k, v in json.loads(known_text).items()} if known_text else None

        def label(h: House, selected: bool) -> str:
            text = f"{h.id} {h.name} ({', '.join(h.rulesets)})"
            return text if selected else text + " - not downloaded, see your settings"

        selected = {h.id for h in houses}
        if known is not None:
            result.new_houses = [label(h, h.id in selected)
                                 for i, h in sorted(catalog.items()) if i not in known]
            result.missing_houses = [f"{i} {known[i]}" for i in sorted(known)
                                     if i not in catalog]
        for text in result.new_houses:
            log.warning("New auction house listed by the API: %s", text)
        for text in result.missing_houses:
            log.warning("Auction house no longer listed by the API: %s", text)
        self.history.set_meta(f"known_houses_{self.cfg.region}",
                              json.dumps({str(i): h.name for i, h in sorted(catalog.items())}))
        if result.new_houses or result.missing_houses:
            changes = {"at": int(now.timestamp()), "new": result.new_houses,
                       "missing": result.missing_houses}
            self.history.set_meta(f"house_changes_{self.cfg.region}", json.dumps(changes))

    # -- download -----------------------------------------------------------
    def _resolve_list(self, value, *keys) -> list[dict]:
        """`value` may be an inline list or a {"href": ...} link to follow."""
        if isinstance(value, list):
            return value
        if isinstance(value, dict) and "href" in value:
            doc, _ = self.client.get(value["href"])
            return _entries(doc or {}, *keys) if doc else []
        return []

    def _get(self, path: str, on_bytes=None, **kwargs):
        """client.get with a byte counter when the client supports it."""
        if isinstance(self.client, BattleNetClient):
            return self.client.get(path, on_bytes=on_bytes, **kwargs)
        return self.client.get(path, **kwargs)

    def fetch_house(self, house: House, if_modified_since: str | None = None
                    ) -> tuple[list, list, str | None] | None:
        """Return (auctions, commodities, last_modified), or None when unchanged.

        Safe to call from several threads (no database access).
        """
        def counted(n: int) -> None:
            self.progress.update(house.id, add_bytes=n)

        self.progress.update(house.id, stage=P.DOWNLOADING)
        doc, headers = self._get(
            f"/data/wow/ruleset/{house.ruleset_id}/auctions/{house.id}",
            if_modified_since=if_modified_since, on_bytes=counted,
        )
        if doc is None:
            return None
        last_modified = headers.get("Last-Modified")
        auctions = self._resolve_list(doc.get("auctions"), "auctions")
        commodities_ref = doc.get("commodities")
        if isinstance(commodities_ref, (list, dict)):
            commodities = self._resolve_list(commodities_ref, "auctions", "commodities")
        else:
            try:
                self.progress.update(house.id, stage=P.COMMODITIES)
                cdoc, _ = self._get(
                    f"/data/wow/ruleset/{house.ruleset_id}/auctions/{house.id}/commodities",
                    on_bytes=counted)
                commodities = _entries(cdoc or {}, "auctions", "commodities")
            except ApiError as exc:
                if exc.status != 404:
                    raise
                commodities = []
        return auctions, commodities, last_modified

    def _item_name(self, item_id: int) -> tuple[int, str, str | None] | None:
        try:
            doc, _ = self.client.get(f"/data/wow/item/{item_id}",
                                     namespace=f"static-forever-{self.cfg.region}",
                                     optional=True)
        except BudgetError as exc:
            self._name_error = str(exc)
            return None  # too many requests this hour: try again later
        except ApiError as exc:
            if exc.status == 404:
                return item_id, "", None  # unknown item: do not ask again
            self._name_error = f"item {item_id}: {exc}"
            return None  # try again next run
        doc = doc or {}
        quality = doc.get("quality")
        if isinstance(quality, dict):
            quality = quality.get("type")
        klass = (doc.get("item_class") or {}).get("id") if isinstance(
            doc.get("item_class"), dict) else None
        sub = (doc.get("item_subclass") or {}).get("id") if isinstance(
            doc.get("item_subclass"), dict) else None
        sell = doc.get("sell_price")
        if isinstance(sell, dict):  # some namespaces nest it
            sell = sell.get("value")
        sell = int(sell) if isinstance(sell, (int, float)) else 0
        level = doc.get("level") if isinstance(doc.get("level"), int) else None
        return item_id, _name(doc.get("name")), quality, sell, klass, sub, level

    def fetch_item_names(self, now: datetime) -> int:
        """Look up names of items that are not in the cache yet."""
        if not self.history:
            return 0
        missing = self.history.items_without_name(ITEM_NAMES_PER_RUN, now)
        if not missing:
            return 0
        self._name_error = None
        with ThreadPoolExecutor(max_workers=8) as pool:
            found = [r for r in pool.map(self._item_name, missing) if r is not None]
        if len(found) < len(missing):
            log.warning("%d of %d item name lookups failed, e.g. %s",
                        len(missing) - len(found), len(missing), self._name_error)
        self.history.save_items(found, now)
        return len(found)

    def run_once(self) -> RunResult:
        now = datetime.now(timezone.utc)
        result = RunResult(started=now.isoformat(timespec="seconds"))
        self._save_request_counts()  # anything left from before belongs to no run
        self._run_requests = 0
        self.catalog: dict[int, House] = {}
        self.progress.start_run(parallel_workers(self.cfg.parallel_downloads, 1) or 1)
        try:
            return self._run(now, result)
        finally:
            self._save_request_counts()
            result.requests = self._run_requests
            self.progress.finish_run(result.summary())
            if self.history:
                self.history.set_last_run_requests(self._run_requests, now)

    def _run(self, now: datetime, result: RunResult) -> RunResult:
        """Download every selected house, then save them all together.

        If any house fails or looks wrong, nothing from this download is
        saved (no partial scans); the next scheduled download tries again.
        """
        self._saved_hours: set[int] = set()
        self._unavailable = result.houses_unavailable
        houses = self.find_houses()
        if not getattr(self, "catalog", None) and not houses:
            # Never true for the real API: treat it as an API problem.
            result.aborted = True
            result.errors.append("Download incomplete, nothing was saved: the API listed"
                                 " no auction houses at all")
            return result
        self._check_house_list(houses, result, now)
        if not houses:
            result.errors.append("No auction houses matched your ruleset/faction settings.")
            return result
        self.progress.set_houses(houses)
        exported = {}
        raw_files = []          # (temporary path, final path) of the saved houses
        staged_files = []       # every temporary file written (deleted unless saved)
        new_last_modified = {}  # applied only once the download is saved
        try:
            staged = self._download_all(houses, now, staged_files)
            # Everything is downloaded and on disk: only now take the write
            # lock, for the saving alone (not for the network time).
            self.progress.set_phase("saving the new scans")
            with (self.history.run_transaction() if self.history else nullcontext()):
                for house, data in staged:
                    try:
                        self._save_house(house, data, result, exported, raw_files,
                                         new_last_modified)
                    except DownloadIncomplete as exc:
                        self.progress.update(house.id, stage=P.FAILED, error=str(exc))
                        raise
                if self.history and self._saved_hours:
                    # Saved with the scans: the statistics job picks them up
                    # even if this process stops right after.
                    self.history.mark_stats_pending(self.cfg.region, sorted(self._saved_hours))
        except DownloadIncomplete as exc:
            for tmp in staged_files:
                tmp.unlink(missing_ok=True)
            result.aborted = True
            result.houses_saved = 0
            result.auctions = 0
            result.errors.append(f"Download incomplete, nothing was saved: {exc}")
            log.warning("Download incomplete, nothing was saved: %s", exc)
            return result
        except BaseException:
            for tmp in staged_files:
                tmp.unlink(missing_ok=True)
            raise

        # Saved: now publish the files and update the in-memory state.
        if result.houses_saved and self.on_saved is not None:
            try:
                self.on_saved()
            except Exception:  # telling is optional: the job also runs later
                log.exception("Could not start the statistics")
        self.progress.set_phase("writing files and totals")
        published = set()
        for tmp, final in raw_files:
            tmp.replace(final)
            published.add(tmp)
        for tmp in staged_files:
            if tmp not in published:
                tmp.unlink(missing_ok=True)  # unchanged data: not kept
        self._last_modified.update(new_last_modified)
        stats = None
        if self.history and result.houses_saved:
            # The statistics published last (the new ones follow from the
            # statistics job, which also sends them to Price Broker Forever).
            stats = kpis.load_core(self.history.conn, self.cfg.region)
        if exported:
            storage.write_latest(self.data_dir, self.cfg.region, exported, now,
                                 self.cfg.addon_export_path, stats)
        if self.cfg.keep_snapshots_days > 0:
            # After the raw files were renamed to their final names: the files of this
            # download (today's folder) and any .tmp are never touched. Capped per run.
            from . import archive

            self.progress.set_phase("archiving old raw downloads")
            storage.prune_snapshots(
                self.data_dir, self.cfg.keep_snapshots_days, now,
                archive.archive_folder(self.data_dir, self.cfg.archive_dir, self.base_dir),
                self.history.conn if self.history else None)
        if self.history:
            self.history.prune_auctions(self.cfg.keep_auction_days, now)
            self.history.prune_ingame(self.cfg.keep_ingame_days, now)
            self.history.thin_scans(scan_days(self.cfg), now)
            self.history.thin_market_hours(self.cfg.keep_hourly_days, now)
            self.progress.set_phase("looking up item names")
            self._lookup_names(now)
        return result

    def _download_all(self, houses: list[House], now: datetime,
                      staged_files: list) -> list[tuple[House, Staged | None]]:
        """Fetch up to `parallel_downloads` houses at the same time.

        Each worker thread downloads a house and writes it to a temporary
        raw file (then frees its memory), so nothing big is held and no
        database lock is taken while downloading. Returns (house, Staged or
        None when unchanged) in house order; raises DownloadIncomplete when
        a house failed (nothing is saved then).
        """
        workers = parallel_workers(self.cfg.parallel_downloads, len(houses)) or 1
        self.progress.set_parallel(workers)
        # Read the database here, not in the worker threads.
        since = {h.id: self._known_last_modified(h.id) for h in houses}
        stop = threading.Event()
        files_lock = threading.Lock()

        results: queue.Queue = queue.Queue()
        todo: queue.Queue = queue.Queue()
        for h in houses:
            todo.put(h)

        def worker():
            while not stop.is_set():
                try:
                    house = todo.get_nowait()
                except queue.Empty:
                    return
                try:
                    data = self.fetch_house(house, since[house.id])
                    if data is None:
                        self.progress.update(house.id, stage=P.UNCHANGED)
                        results.put((house, None, None))
                        continue
                    staged = self._stage(house, data, now)
                    data = None  # free the memory before the next house
                    with files_lock:
                        staged_files.append(staged.tmp)
                        if staged.prepared is not None:
                            staged_files.append(staged.prepared)
                    if stop.is_set():
                        return
                    self.progress.update(house.id, stage=P.DOWNLOADED, auctions=staged.count)
                    results.put((house, staged, None))
                except ApiError as exc:
                    results.put((house, None, exc))
                except Exception as exc:  # unexpected: still report it
                    results.put((house, None, ApiError(str(exc))))

        threads = [threading.Thread(target=worker, name=f"house-{i}", daemon=True)
                   for i in range(workers)]
        for t in threads:
            t.start()
        staged: dict[int, Staged | None] = {}
        try:
            for _ in houses:
                house, data, error = results.get()
                if error is not None and self._not_open_yet(house, error):
                    # Listed but its auctions are not published (yet): a
                    # house that never had data does not block the others.
                    log.warning("House %s (%s) is listed but has no auction data yet: %s",
                                house.id, house.name, error)
                    self._unavailable.append(f"{house.id} {house.name}")
                    self.progress.update(house.id, stage=P.EMPTY,
                                         error="listed, but no auction data yet (404)")
                    continue
                if error is not None:
                    self.progress.update(house.id, stage=P.FAILED, error=str(error))
                    raise DownloadIncomplete(
                        f"house {house.id} ({house.name}): {error}") from error
                staged[house.id] = data
        finally:
            stop.set()
            for t in threads:
                t.join(timeout=1)  # a fetch still in flight finishes on its own
        return [(h, staged[h.id]) for h in houses if h.id in staged]

    def _stage(self, house: House, data, now: datetime) -> Staged:
        """Write a downloaded house to its temporary raw file."""
        auctions, commodities, last_modified = data
        taken_at = now
        if last_modified:
            try:
                taken_at = parsedate_to_datetime(last_modified)
            except (TypeError, ValueError):
                pass
        everything = auctions + commodities
        broken = sum(1 for a in everything
                     if "id" not in a or not isinstance(a.get("item"), dict))
        tmp, final = storage.save_snapshot(self.data_dir, self.cfg.region, house, auctions,
                                           commodities, taken_at, temporary=True)
        staged = Staged(tmp, final, last_modified, taken_at, len(everything), broken,
                        storage.summarize(house, auctions, commodities))
        if self.history and everything:
            # The per item summaries and the auction details, computed here
            # (in this download thread, no database): saving only writes them.
            staged.prepared = tmp.with_name(tmp.name[:-len(".tmp")] + ".prep.tmp")
            with open(staged.prepared, "wb") as fh:
                pickle.dump(prepare_scan(everything), fh, protocol=pickle.HIGHEST_PROTOCOL)
        return staged

    def _save_house(self, house: House, staged: Staged | None, result: RunResult,
                    exported: dict, raw_files: list, new_last_modified: dict) -> None:
        if staged is None:  # 304 Not Modified
            result.houses_unchanged += 1
            return
        self.progress.update(house.id, stage=P.SAVING)
        log.info("House %s (%s): %d auctions, Last-Modified: %s", house.id, house.name,
                 staged.count, staged.last_modified or "not sent")
        if staged.last_modified:
            new_last_modified[house.id] = staged.last_modified
        if not staged.count:
            before = self.history.last_auction_count(self.cfg.region, house.id) \
                if self.history else None
            if before:
                raise DownloadIncomplete(
                    f"house {house.id} ({house.name}) returned 0 auctions but had {before:,}"
                    " last time")
            result.houses_empty += 1  # a house without auctions: nothing to store
            self.progress.update(house.id, stage=P.EMPTY)
            return
        if staged.broken > staged.count * 0.01:
            raise DownloadIncomplete(f"house {house.id}: {staged.broken:,} malformed auctions")
        if self.history:
            with open(staged.prepared, "rb") as fh:
                prepared = pickle.load(fh)  # our own file, written by _stage
            saved = self.history.record(self.cfg.region, house, None, staged.taken_at,
                                        staged.last_modified,
                                        self.progress.download_seconds(house.id),
                                        prepared=prepared)
            prepared = None
            if not saved:
                # Same data as the previous download (Blizzard has not published
                # a new data set yet), or already stored before a restart.
                log.info("House %s: no new data since the last download", house.id)
                result.houses_unchanged += 1
                self.progress.update(house.id, stage=P.UNCHANGED)
                return
        ts = int(staged.taken_at.timestamp())
        self._saved_hours.add(ts - ts % 3600)
        raw_files.append((staged.tmp, staged.final))
        exported[house.id] = staged.summary
        result.houses_saved += 1
        result.auctions += staged.count
        self.progress.update(house.id, stage=P.SAVED)

    def _lookup_names(self, now: datetime) -> None:
        try:
            named = self.fetch_item_names(now)
            if named:
                log.info("Looked up %d item names", named)
        except Exception as exc:  # names are nice to have; never fail the run
            log.warning("Item name lookup failed: %s", exc)
