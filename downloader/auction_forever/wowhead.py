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
import time
import urllib.error
import urllib.request
from pathlib import Path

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
    Raises OSError (urllib errors) when Wowhead cannot be reached."""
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
    conn = sqlite3.connect(db_path, timeout=10)
    try:
        with conn:
            conn.execute("INSERT OR REPLACE INTO wowhead_names VALUES (?,?,?)",
                         (item_id, name, int(time.time())))
    finally:
        conn.close()
