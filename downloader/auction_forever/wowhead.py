"""Item names from Wowhead's WoW Forever section, one item at a time.

Wowhead has no API or data export, so the app does not download its item
list. When you open the details of an auction, the app asks Wowhead for the
name of that one item (like opening the item page in a browser) and keeps
it in history.db (`wowhead_names`), so each item is asked for only once.
"""
from __future__ import annotations

import html
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from .config import WOWHEAD_MIN_SECONDS as MIN_INTERVAL  # never faster than this

ITEM_URL = "https://www.wowhead.com/forever/item={item_id}"
USER_AGENT = "AuctionForever/1.0 (WoW Forever auction tracker; one item per click)"
TIMEOUT = 15

_XML_NAME = re.compile(r"<name>\s*(?:<!\[CDATA\[(.*?)\]\]>|([^<]*))\s*</name>", re.S)
_OG_TITLE = re.compile(r'<meta[^>]+property="og:title"[^>]+content="([^"]*)"', re.I)
_TITLE = re.compile(r"<title>(.*?)</title>", re.I | re.S)


def item_url(item_id: int) -> str:
    return ITEM_URL.format(item_id=item_id)


def name_from_xml(text: str) -> str | None:
    """The item name in Wowhead's XML item tooltip (`...&xml`)."""
    if "<error>" in text:
        return None
    m = _XML_NAME.search(text)
    name = (m.group(1) or m.group(2)).strip() if m else ""
    return html.unescape(name) or None


def name_from_page(text: str) -> str | None:
    """The item name in a Wowhead item page: its og:title, else the page
    title before " - Item" ("Linen Cloth - Item - World of Warcraft")."""
    m = _OG_TITLE.search(text)
    if m and m.group(1).strip() and "wowhead" not in m.group(1).lower():
        return html.unescape(m.group(1)).strip()
    m = _TITLE.search(text)
    if not m:
        return None
    title = html.unescape(m.group(1)).strip()
    name = re.split(r"\s+-\s+(?:Item|Objeto|Gegenstand|Objet|Oggetto)\b", title)[0].strip()
    if not name or name == title:
        return None  # not an item page (error or search page)
    return name


def _get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                               "Accept-Language": "en"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return resp.read().decode("utf-8", "replace")


def fetch_name(item_id: int, get=_get) -> str | None:
    """Ask Wowhead for one item's name. None if Wowhead does not know it.
    Raises OSError (urllib errors) when Wowhead cannot be reached, and
    preview.PreviewNetworkBlocked (an OSError) in preview, which uses no
    network (delta review 24-12, P2-4)."""
    from . import preview
    if preview.active():
        raise preview.PreviewNetworkBlocked(f"{preview.NO_NETWORK}: preview uses no network.")
    url = item_url(item_id)
    try:
        name = name_from_xml(get(url + "&xml"))
    except urllib.error.HTTPError as exc:
        if exc.code not in (404, 403):
            raise
        name = None
    if name:
        return name
    try:
        return name_from_page(get(url))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise


def save_name(db_path: Path, item_id: int, name: str) -> None:
    from . import background

    conn = sqlite3.connect(db_path, timeout=background.BUSY_SECONDS)
    try:
        with conn:
            conn.execute("INSERT OR REPLACE INTO wowhead_names VALUES (?,?,?)",
                         (item_id, name, int(time.time())))
    finally:
        conn.close()


# -- every item, one at a time -------------------------------------------------
INTERVAL = 15            # seconds between two requests (wowhead_seconds in config.json)
MAX_BACKOFF = 30 * 60    # longest pause after errors
NOT_FOUND = ""           # saved for items Wowhead does not know (not asked again)


def pending_items(db_path: Path) -> list[int]:
    """Items without a Wowhead name yet: first the ones without a Blizzard
    name (unknown to Blizzard or not looked up yet), then the rest."""
    from . import dbfiles

    conn = dbfiles.connect_ro(db_path, timeout=10)
    try:
        rows = conn.execute(
            "SELECT x.item_id FROM (SELECT item_id FROM items UNION"
            " SELECT item_id FROM latest_item_totals) x"
            " LEFT JOIN items i ON i.item_id = x.item_id"
            " WHERE x.item_id NOT IN (SELECT item_id FROM wowhead_names)"
            " ORDER BY COALESCE(i.name, '') <> '', x.item_id").fetchall()
    finally:
        conn.close()
    return [r[0] for r in rows]


class NameCrawler:
    """Asks Wowhead for the name of every item, one every INTERVAL seconds,
    in a background thread. start() / stop(); `status` says what it does."""

    def __init__(self, db_path: Path, fetch=fetch_name, interval=INTERVAL, sleep=None):
        """interval: seconds, or a function giving them (read before every
        request, so a changed setting applies at once)."""
        self.db_path = Path(db_path)
        self.fetch = fetch
        self._interval = interval
        self._stop = threading.Event()
        self._sleep = sleep or self._stop.wait
        self._thread: threading.Thread | None = None
        self.status = "Wowhead names: stopped"
        self.done = 0
        self.found = 0

    @property
    def interval(self) -> float:
        value = self._interval() if callable(self._interval) else self._interval
        return max(MIN_INTERVAL, float(value))

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self.run, daemon=True, name="wowhead-names")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self.status = f"Wowhead names: stopped ({self.found:,} names found this time)"

    def run(self) -> None:
        backoff = 0.0
        try:
            todo = pending_items(self.db_path)
        except sqlite3.Error as exc:
            self.status = f"Wowhead names: could not read the database ({exc})"
            return
        total = len(todo)
        while todo and not self._stop.is_set():
            item_id = todo[0]
            left = len(todo)
            self.status = (f"Wowhead names: asking for item {item_id}  ·  {total - left:,} of"
                           f" {total:,} done, {self.found:,} found  ·  one every"
                           f" {self.interval:g} s, about {left * self.interval / 3600:.1f} h left")
            try:
                name = self.fetch(item_id)
                save_name(self.db_path, item_id, name or NOT_FOUND)
                todo.pop(0)
                self.done += 1
                self.found += bool(name)
                backoff = 0.0
                wait = self.interval
            except urllib.error.HTTPError as exc:
                if exc.code == 403:
                    self.status = ("Wowhead names: stopped, Wowhead refused the requests"
                                   " (403). Try again later.")
                    return
                backoff = min(MAX_BACKOFF, max(60.0, backoff * 2))
                wait = _retry_after(exc) or backoff
                self.status = (f"Wowhead names: Wowhead answered {exc.code}, pausing"
                               f" {wait / 60:.0f} min before item {item_id}")
            except (OSError, sqlite3.Error) as exc:
                backoff = min(MAX_BACKOFF, max(60.0, backoff * 2))
                wait = backoff
                self.status = (f"Wowhead names: error ({exc}), pausing {wait / 60:.0f} min"
                               f" before item {item_id}")
            if self._sleep(wait):
                break
        if not self._stop.is_set():
            self.status = (f"Wowhead names: finished, {self.found:,} names found"
                           f" ({total:,} items asked)")


def _retry_after(exc: urllib.error.HTTPError) -> float | None:
    try:
        return float(exc.headers.get("Retry-After")) if exc.headers else None
    except (TypeError, ValueError):
        return None
