"""Read side of the window beyond the download lists: item search, the item
sheet (history, selling statistics per faction, order book), opportunities,
the watchlist and its price alerts, and the home page summary.

All reads use short read-only connections, like dashboard_data. The only
writes are the watchlist (WatchlistStore).
"""

from __future__ import annotations

import logging
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import dbfiles, markets
from .dashboard_data import DashboardData

FACTIONS = markets.FACTIONS


@dataclass
class Context:
    """What the window looks at: one market, every auction house of a server
    type and faction together (markets.py), e.g. 'pve_horde'."""
    market: str = markets.DEFAULT_MARKET

    @property
    def scope(self) -> str:
        """item_kpis scope of this context."""
        return self.market

    @property
    def faction(self) -> str:
        return markets.faction_of(self.market)

    @property
    def name(self) -> str:
        return markets.name(self.market)


@dataclass
class Alert:
    item_id: int
    suffix: str
    name: str
    price: int
    reason: str
    data_time: int


def _dicts(cur) -> list[dict]:
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


class MarketData(DashboardData):
    def __init__(self, db_path: Path, region: str = "eu"):
        super().__init__(db_path)
        self.region = region

    def _query(self, sql: str, args=(), names: bool = False) -> list[dict]:
        conn = self._connect()
        if conn is None:
            return []
        try:
            return _dicts(conn.execute(self._names(sql) if names else sql, args))
        except sqlite3.OperationalError:
            return []  # database still being created or from an older version
        finally:
            conn.close()

    # -- context ----------------------------------------------------------
    def houses(self) -> list[dict]:
        """Houses of the region (for managing the data only): house_id, name,
        faction, server_type, market."""
        return self._query(
            "SELECT h.house_id, COALESCE(h.name, 'House ' || h.house_id) AS name,"
            " COALESCE(h.faction, '') AS faction, COALESCE(h.server_type, 'pve') AS server_type,"
            f" {markets.MARKET_SQL} AS market FROM houses h WHERE h.region = ?"
            " ORDER BY CASE h.faction WHEN 'alliance' THEN 0 WHEN 'horde' THEN 1"
            " ELSE 2 END, name", (self.region,))

    def home_houses(self) -> dict[str, int]:
        """faction -> your auction house found from the in-game scans
        (homehouse.py; the Settings choice is not applied here)."""
        from . import homehouse
        conn = self._connect()
        if conn is None:
            return {}
        try:
            return homehouse.detect(conn, self.region)
        except sqlite3.OperationalError:
            return {}
        finally:
            conn.close()

    def markets(self) -> list[dict]:
        """The markets of the region with data: market, name, houses."""
        rows = self._query(
            f"SELECT {markets.MARKET_SQL} AS market, COUNT(*) AS houses FROM houses h"
            " WHERE h.region = ? AND EXISTS (SELECT 1 FROM snapshots s WHERE s.region = h.region"
            " AND s.house_id = h.house_id) GROUP BY 1", (self.region,))
        for r in rows:
            r["name"] = markets.name(r["market"])
        return sorted(rows, key=lambda r: markets.order(r["market"]))

    def home_market(self, preferred: str = "") -> str:
        """The market the window opens on: the one chosen in Settings, else
        the market of the latest in-game scan, else PvE Horde, else the first."""
        keys = [m["market"] for m in self.markets()]
        if preferred in keys:
            return preferred
        rows = self._query(
            f"SELECT {markets.MARKET_SQL} AS m FROM addon_scans s JOIN houses h"
            " ON h.region = s.region AND h.house_id = s.api_house_id WHERE s.region = ?"
            " ORDER BY s.started_at DESC LIMIT 1", (self.region,))
        if rows and rows[0]["m"] in keys:
            return rows[0]["m"]
        if markets.DEFAULT_MARKET in keys or not keys:
            return preferred or markets.DEFAULT_MARKET
        return keys[0]

    def events(self) -> list[dict]:
        return self._query("SELECT day, label FROM events ORDER BY day DESC, label")

    def downloads(self) -> list[dict]:
        """Every stored download, newest first (history.list_downloads)."""
        from .history import list_downloads
        conn = self._connect()
        if conn is None:
            return []
        try:
            return list_downloads(conn, self.db_path.parent)
        except sqlite3.OperationalError:
            return []
        finally:
            conn.close()

    def my_auctions(self, progress=None):
        """The auctions of my characters and their analysis (myauctions.py)."""
        from . import myauctions
        conn = self._connect()
        if conn is None:
            return myauctions.MyAuctions()
        try:
            return myauctions.load(conn, self.region, progress=progress)
        finally:
            conn.close()

    def item_analysis(self, item_id: int, suffix: str | None, market: str):
        """Everything the Item analysis section shows (analysis.item_analysis)."""
        from . import analysis
        conn = self._connect()
        if conn is None:
            return None
        try:
            return analysis.item_analysis(conn, self.region, item_id, suffix or "", market)
        except sqlite3.OperationalError:
            return None
        finally:
            conn.close()

    def house_ids(self, ctx: Context) -> list[int]:
        """The houses of the market of the context."""
        return [h["house_id"] for h in self.houses() if h["market"] == ctx.market]

    # -- search -------------------------------------------------------------
    def search_items(self, text: str, limit: int = 30) -> list[dict]:
        """Items whose ID is `text` or whose Blizzard or Wowhead name contains
        every word of it: item_id, name, wowhead_name. Seen items first."""
        text = text.strip()
        if not text:
            return []
        where, args = [], []
        starts = ""  # names that start with the first word come first
        if text.isdigit():
            where.append("x.item_id = ?")
            args.append(int(text))
        else:
            for word in text.split():
                escaped = word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                where.append("(COALESCE(i.name, '') || ' ' || COALESCE(w.name, ''))"
                             " LIKE ? ESCAPE '\\'")
                args.append(f"%{escaped}%")
                starts = starts or f"{escaped}%"
        return self._query(
            "SELECT x.item_id, i.name AS name, w.name AS wowhead_name FROM"
            " (SELECT item_id FROM items UNION SELECT item_id FROM wowhead_names) x"
            " LEFT JOIN items i ON i.item_id = x.item_id"
            " LEFT JOIN wowhead_names w ON w.item_id = x.item_id"
            f" WHERE {' AND '.join(where)}"
            " ORDER BY x.item_id IN (SELECT item_id FROM latest_item_totals) DESC,"
            " COALESCE(i.name, w.name, '') LIKE ? ESCAPE '\\' DESC,"
            " length(COALESCE(i.name, w.name, '')), x.item_id LIMIT ?", (*args, starts, limit))

    def item_info(self, item_id: int) -> dict:
        rows = self._query(
            "SELECT ? AS item_id, i.name AS name, i.quality AS quality, w.name AS wowhead_name"
            " FROM (SELECT 1) LEFT JOIN items i ON i.item_id = ?"
            " LEFT JOIN wowhead_names w ON w.item_id = ?", (item_id, item_id, item_id))
        info = rows[0] if rows else {"item_id": item_id}
        info["suffixes"] = [r["suffix"] for r in self._query(
            "SELECT DISTINCT suffix FROM item_kpis WHERE region = ? AND item_id = ?"
            " AND suffix <> '' ORDER BY suffix", (self.region, item_id))]
        return info

    def display_name(self, info: dict) -> str:
        if self.name_source == "wowhead" and info.get("wowhead_name"):
            return info["wowhead_name"]
        name = info.get("name")
        if name:
            return name
        return info.get("wowhead_name") or f"Item {info.get('item_id')}"

    # -- selling statistics ---------------------------------------------------
    def kpis(self, item_id: int, suffix: str, scope: str) -> dict | None:
        rows = self._query("SELECT * FROM item_kpis WHERE region = ? AND scope = ?"
                           " AND item_id = ? AND suffix = ?",
                           (self.region, scope, item_id, suffix))
        return rows[0] if rows else None

    def kpis_by_market(self, item_id: int, suffix: str = "") -> dict[str, dict]:
        """Selling statistics of the item in every market and the region."""
        rows = self._query("SELECT * FROM item_kpis WHERE region = ? AND item_id = ?"
                           " AND suffix = ?", (self.region, item_id, suffix))
        return {r["scope"]: r for r in rows
                if r["scope"] == "all" or markets.is_market(r["scope"])}

    # -- history (charts) -------------------------------------------------------
    def price_history(self, item_id: int, ctx: Context, since: int,
                      daily: bool = False) -> list[dict]:
        """Listed prices over time: t (unix), min_price, median_price, quantity,
        from the houses of the market combined hour by hour (faction_item_hourly)."""
        sql = ("SELECT hour AS t, MIN(min_price) AS min_price,"
               " CAST(SUM(median_price * quantity) / MAX(SUM(quantity), 1) AS INTEGER)"
               " AS median_price, SUM(quantity) AS quantity FROM faction_item_hourly"
               " WHERE region = ? AND faction = ? AND item_id = ? AND hour >= ?"
               " GROUP BY hour")
        args = (self.region, ctx.market, item_id, since)
        if daily:
            sql = ("SELECT t - t % 86400 AS t, MIN(min_price) AS min_price,"
                   " CAST(AVG(median_price) AS INTEGER) AS median_price,"
                   f" CAST(AVG(quantity) AS INTEGER) AS quantity FROM ({sql}) GROUP BY 1")
        return self._query(f"SELECT * FROM ({sql}) ORDER BY t", args)

    def sales_history(self, item_id: int, ctx: Context, since: int,
                      daily: bool = False) -> list[dict]:
        """Estimated units bought: t (unix), sold, sold_value."""
        houses = self.house_ids(ctx) or [-1]
        bucket = 86400 if daily else 3600
        return self._query(
            f"SELECT hour - hour % {bucket} AS t, SUM(sold) AS sold,"
            " SUM(sold_value) AS sold_value FROM sales_hourly WHERE region = ?"
            f" AND house_id IN ({','.join('?' * len(houses))}) AND item_id = ? AND hour >= ?"
            " GROUP BY 1 ORDER BY 1", (self.region, *houses, item_id, since))

    # -- order book now -----------------------------------------------------------
    def book_now(self, item_id: int, ctx: Context, suffix: str | None = None) -> list[dict]:
        """Every auction of the item listed now (in the latest scan of each
        house of the context), cheapest first."""
        houses = self.house_ids(ctx) or [-1]
        parts, args = [], []
        for house_id in houses:
            parts.append("SELECT region, house_id, auction_id FROM auctions"
                         " INDEXED BY ix_auctions_open_item"
                         " WHERE region = ? AND house_id = ? AND item_id = ?"
                         " AND ended_at IS NULL")
            args += [self.region, house_id, item_id]
        where = ""
        if suffix is not None:
            where = " WHERE COALESCE(a.suffix, '') = ?"
            args.append(suffix)
        return self._query(
            "SELECT a.house_id, COALESCE(h.name, 'House ' || a.house_id) AS house,"
            " a.auction_id, COALESCE(a.suffix, '') AS suffix, a.quantity, a.unit_price,"
            " a.unit_price * a.quantity AS total, a.time_left, a.first_seen, x.seller"
            f" FROM ({' UNION ALL '.join(parts)}) k JOIN auctions a ON a.region = k.region"
            " AND a.house_id = k.house_id AND a.auction_id = k.auction_id"
            " LEFT JOIN houses h ON h.region = a.region AND h.house_id = a.house_id"
            " LEFT JOIN addon_sellers x ON x.region = a.region AND x.house_id = a.house_id"
            " AND x.auction_id = a.auction_id"
            f"{where} ORDER BY a.unit_price IS NULL, a.unit_price, a.auction_id", args)

    def velocity(self, item_id: int, ctx: Context, suffix: str | None = None) -> float | None:
        """Units bought per hour in the context (all modifiers when suffix is None)."""
        if suffix is None:
            rows = self._query("SELECT SUM(velocity_per_hour) AS v FROM item_kpis"
                               " WHERE region = ? AND scope = ? AND item_id = ?",
                               (self.region, ctx.scope, item_id))
        else:
            rows = self._query("SELECT velocity_per_hour AS v FROM item_kpis WHERE region = ?"
                               " AND scope = ? AND item_id = ? AND suffix = ?",
                               (self.region, ctx.scope, item_id, suffix))
        return rows[0]["v"] if rows else None

    # -- opportunities (flipping.py, 12.12) ---------------------------------------
    FLIP_COLUMNS = (
        "k.item_id, k.suffix, i.name AS name, w.name AS wowhead_name, k.grade,"
        " k.min_price_now, k.buy_vwap, k.fair_value, k.flip_z, k.half_life_h,"
        " k.flip_units, k.flip_max_buy, k.flip_cost, k.flip_resell, k.flip_prob,"
        " k.flip_profit, k.flip_roi, k.flip_exit_h, k.flip_cvar, k.flip_kelly, k.flip_score,"
        " k.flip_ok, k.flip_why, k.flip_support, k.flip_support_units, k.flip_recent_units,"
        " k.flip_recent_median, k.velocity_per_hour, k.days_of_supply, k.top3_share,"
        " k.price_vs_normal, k.normal_min_price, k.max_price, k.floor_price,"
        " k.price_24h_80, k.computed_at")

    def opportunities(self, ctx: Context, discount: float | None = None, limit: int = 300,
                      grades: tuple[str, ...] = ("A", "B"), near: bool = False) -> list[dict]:
        """Flips: listings well under their fair value that can be posted again
        with a net profit after the cut and the deposit (flipping.py). near:
        also the ones that miss a check (flip_why says which). discount is
        kept for old callers and ignored."""
        marks = ",".join("?" * len(grades))
        ok = "k.flip_units > 0" if near else "k.flip_ok = 1"
        return self._query(
            f"SELECT {self.FLIP_COLUMNS} FROM item_kpis k LEFT JOIN items i ON i.item_id ="
            " k.item_id"
            f" WHERE k.region = ? AND k.scope = ? AND {ok} AND k.grade IN ({marks})"
            " ORDER BY k.flip_ok DESC, k.flip_score DESC LIMIT ?",
            (self.region, ctx.scope, *grades, limit), names=True)

    def vendor_flips(self, ctx: Context, limit: int = 300) -> list[dict]:
        """Listings cheaper than what a vendor pays for the item."""
        return self._query(
            "SELECT k.item_id, k.suffix, i.name AS name, w.name AS wowhead_name,"
            " i.sell_price, k.min_price_now, k.vendor_units, k.vendor_profit"
            " FROM item_kpis k LEFT JOIN items i ON i.item_id = k.item_id"
            " WHERE k.region = ? AND k.scope = ? AND k.vendor_profit > 0"
            " ORDER BY k.vendor_profit DESC LIMIT ?", (self.region, ctx.scope, limit),
            names=True)

    def spreads(self, ctx: Context, limit: int = 300) -> list[dict]:
        """Buy in this auction house, sell in another of the same server type:
        the 24 h price there after its cut (and the neutral cut to move the
        goods across factions) against the buying price here."""
        from . import flipping, markets as mk
        from . import sellmodel as sm
        here = ctx.scope
        if here == "all":
            return []
        server = here.rsplit("_", 1)[0]
        mine = mk.faction_of(here)
        out = []
        for other in ("alliance", "horde", "neutral"):
            if other == mine:
                continue
            there = f"{server}_{other}"
            move = 0.0 if "neutral" in (mine, other) else sm.CUT_NEUTRAL
            cut = sm.cut_of(other)
            rows = self._query(
                "SELECT a.item_id, a.suffix, i.name AS name, w.name AS wowhead_name,"
                " a.buy_vwap AS buy, a.buy_units, b.price_24h_80 AS sell, b.grade,"
                " b.velocity_per_hour FROM item_kpis a JOIN item_kpis b ON b.region = a.region"
                " AND b.item_id = a.item_id AND b.suffix = a.suffix AND b.scope = ?"
                " LEFT JOIN items i ON i.item_id = a.item_id"
                " WHERE a.region = ? AND a.scope = ? AND a.buy_vwap > 0 AND b.price_24h_80 > 0"
                " AND b.grade IN ('A', 'B')", (there, self.region, here), names=True)
            for r in rows:
                net = r["sell"] * (1 - cut) * (1 - move)
                roi = net / r["buy"] - 1
                if roi >= flipping.SPREAD_MIN_ROI:
                    r.update(market=there, market_name=mk.name(there), net=int(net), roi=roi,
                             profit=int((net - r["buy"]) * (r["buy_units"] or 1)),
                             move_cut=move)
                    out.append(r)
        out.sort(key=lambda r: -r["profit"])
        return out[:limit]

    def flip_count(self, scope: str) -> int:
        """Flips that pass every check in a market (the sidebar badge)."""
        rows = self._query("SELECT COUNT(*) AS n FROM item_kpis WHERE region = ? AND scope = ?"
                           " AND flip_ok = 1", (self.region, scope))
        return rows[0]["n"] if rows else 0

    def flip_notices(self, scope: str, min_profit: int) -> list[dict]:
        return self._query(
            f"SELECT {self.FLIP_COLUMNS} FROM item_kpis k LEFT JOIN items i ON i.item_id ="
            " k.item_id"
            " WHERE k.region = ? AND k.scope = ? AND k.flip_ok = 1 AND k.flip_profit >= ?"
            " ORDER BY k.flip_profit DESC LIMIT 20", (self.region, scope, min_profit),
            names=True)

    # -- portfolio -----------------------------------------------------------------
    def portfolio(self, home_market: str, days: int = 30, character: str | None = None):
        """Holdings, profit and loss and paper trades (portfolio.py);
        character: only that character's holdings (None = all)."""
        from . import portfolio
        conn = self._connect()
        if conn is None:
            return portfolio.Portfolio()
        try:
            return portfolio.load(conn, self.region, home_market, days=days,
                                  character=character)
        finally:
            conn.close()

    def gold(self, filters):
        """The Gold page: balances, income and expenses by source, top items
        (goldledger.py) for goldledger.Filters."""
        from . import goldledger
        conn = self._connect()
        if conn is None:
            return goldledger.GoldReport(summary=goldledger.summarize_empty())
        try:
            def names(ids):
                if not ids:
                    return {}
                import json
                sql = self._names("SELECT x.item_id, i.name FROM (SELECT CAST(value AS INTEGER)"
                                  " AS item_id FROM json_each(?)) x"
                                  " LEFT JOIN items i ON i.item_id = x.item_id")
                try:
                    return {r[0]: r[1] for r in conn.execute(sql, (json.dumps(ids),)) if r[1]}
                except sqlite3.Error:
                    return {}
            return goldledger.load(conn, self.region, filters, item_names=names)
        finally:
            conn.close()

    def flip_results(self, home_market: str, days: int | None = None):
        """The flips you really tried and how they ended (flipresults.py)."""
        from . import flipresults
        conn = self._connect()
        if conn is None:
            return flipresults.FlipResults(summary=flipresults.summarize([]))
        try:
            return flipresults.load(conn, self.region, home_market, days=days)
        finally:
            conn.close()

    def sell_results(self, days: int | None = None, market: str = ""):
        """Your Price Broker posts, their results and the extra margin over the
        cheapest auction (sellresults.py), with the chances promised against
        what sold (ownresults.promised) for `market`."""
        from . import ownresults, sellresults
        conn = self._connect()
        if conn is None:
            return sellresults.SellResults(summary=sellresults.summarize([]))
        try:
            out = sellresults.load(conn, self.region, days=days)
            if market:
                out.promised = ownresults.promised(conn, self.region, market)
            return out
        finally:
            conn.close()

    def checks(self, market: str) -> dict:
        """The checks of sections 15 and 16 for one market (the Checks of the
        method page): {kind: rows} for the sale check, the hidden flow, the
        backtest and the A/B arms (checks.rows), the kept-aside scores and
        grades, the in-game timing, promised vs achieved and the results per
        price mode."""
        from . import checks, holdout, intrahour
        conn = self._connect()
        if conn is None:
            return {}
        try:
            out: dict = {kind: checks.rows(conn, self.region, market, kind)
                         for kind in ("sale_check", "hidden_flow", "backtest", "ab",
                                      "abr")}
            # quant review 2 / 5 / 7 / 11
            out["holdout"] = holdout.report(conn, self.region, market)
            out["intrahour"] = intrahour.stats(conn)
            # your own auctions: promised vs achieved and results per price mode
            from . import ownresults, sellresults
            out["promised"] = ownresults.promised(conn, self.region, market)
            try:
                out["by_mode"] = sellresults.by_mode(sellresults.load(conn, self.region).posts)
            except sqlite3.OperationalError:
                out["by_mode"] = []
            return out
        finally:
            conn.close()

    def accuracy(self, market: str) -> dict:
        """The App accuracy page (accuracy.py): the checks above plus, read only,
        when each was computed, the last statistics run, the gold ledger summary
        and the settings hash in use now."""
        from . import accuracy, kpisnapshot
        out = self.checks(market)
        conn = self._connect()
        if conn is None:
            return out
        try:
            out["vintage"] = accuracy.vintages(conn, self.region, market)
            out["run"] = accuracy.last_run(conn, self.region, market)
            out["global_run"] = accuracy.global_run(conn)
            out["gold"] = accuracy.gold(conn, self.region)
        finally:
            conn.close()
        out["settings_hash"] = kpisnapshot.settings_hash()
        return out

    def broker_status(self) -> str:
        """One sentence on the Price Broker Forever file (ownresults.status_text)."""
        from . import ownresults
        rows = self._query("SELECT value FROM meta WHERE key = ?", (ownresults.STATUS_KEY,))
        return ownresults.status_text(rows[0]["value"] if rows else None)

    def shopping(self) -> list[dict]:
        """The buy list with what is on sale now (last download): lowest price
        and units listed in the entry's auction house, and for_sale = "yes"
        (listed at or under the most to pay), "above" (listed, but dearer) or
        "no" (not listed)."""
        rows = self._query(
            "SELECT s.market, s.item_id, s.suffix, i.name AS name, w.name AS wowhead_name,"
            " s.max_price, s.units, s.resell, s.note, s.added_at,"
            # report 45 B2a (Q1): units bought for this entry (its intent) as
            # imported, and for the same item in the 30 days before it was added
            # (shown when an entry is added again). A named entry also counts the
            # unnamed buy-list purchases made after it was added: Price Broker
            # 2.13 sends no intent id, and 2.14 sends "list" (or "legacy") while
            # the game still has a Data.lua of before the entry was named (RC1
            # compat review 1, P2-1). Display only; a purchase is one row, so it
            # counts once; one of another named intent is not counted.
            " (SELECT SUM(b.quantity) FROM my_buys b WHERE b.region = s.region"
            "  AND b.market = s.market AND b.item_id = s.item_id AND b.suffix = s.suffix"
            "  AND b.paper = 0 AND ((s.intent_id IS NOT NULL AND (b.intent_id = s.intent_id"
            "   OR (b.buy_for = 'list' AND (b.intent_id IS NULL OR b.intent_id IN ('list', 'legacy'))"
            "       AND b.bought_at >= s.added_at)))"
            "  OR (s.intent_id IS NULL AND b.buy_for = 'list' AND b.bought_at >= s.added_at)))"
            " AS bought,"
            " (SELECT SUM(b.quantity) FROM my_buys b WHERE b.region = s.region"
            "  AND b.market = s.market AND b.item_id = s.item_id AND b.suffix = s.suffix"
            "  AND b.paper = 0 AND b.buy_for IN ('list', 'flip')"
            "  AND b.bought_at < s.added_at AND b.bought_at >= s.added_at - 30 * 86400)"
            " AS bought_before,"
            " k.min_price_now, k.listed_units FROM my_shopping s"
            " LEFT JOIN items i ON i.item_id = s.item_id"
            " LEFT JOIN item_kpis k ON k.region = s.region AND k.scope = s.market"
            " AND k.item_id = s.item_id AND k.suffix = s.suffix WHERE s.region = ?"
            " ORDER BY s.added_at DESC", (self.region,), names=True)
        for r in rows:
            low = r.get("min_price_now")
            r["for_sale"] = "no" if not low else ("yes" if low <= r["max_price"] else "above")
        return rows

    def prepared_for_addon(self, home: str = "") -> dict:
        """What the next export sends to the Buy tab of Price Broker Forever,
        grouped, and what is held back with the reason (buylist.prepared)."""
        from . import buylist
        conn = self._connect()
        if conn is None:
            return {"rows": [], "groups": {k: [] for k, _ in buylist.GROUPS}, "auto": False,
                    "last_written": None}
        try:
            return buylist.prepared(conn, self.region, home)
        finally:
            conn.close()

    def sell_queue(self, market: str | None = None) -> list[dict]:
        """The sell queue in order (sellqueue.entries): market, item_id, suffix,
        name, units, price (stored, not sent), position, added_at, armed_at,
        posted (units posted since it was armed)."""
        from . import sellqueue
        conn = self._connect()
        if conn is None:
            return []
        try:
            return sellqueue.entries(conn, self.region, market)
        finally:
            conn.close()

    def in_sell_queue(self, market: str, item_id: int, suffix: str = "") -> bool:
        return any(r["item_id"] == item_id and (r["suffix"] or "") == (suffix or "")
                   for r in self.sell_queue(market))

    def buys(self, limit: int = 500) -> list[dict]:
        return self._query(
            "SELECT b.id, b.market, b.character, b.bought_at, b.item_id, b.suffix,"
            " i.name AS name, w.name AS wowhead_name, b.quantity, b.unit_price, b.source,"
            " b.paper, b.target_price FROM my_buys b LEFT JOIN items i ON i.item_id = b.item_id"
            " WHERE b.region = ? ORDER BY b.bought_at DESC LIMIT ?", (self.region, limit),
            names=True)

    # -- watchlist -----------------------------------------------------------------
    def watchlist(self, ctx: Context) -> list[dict]:
        """Followed items with their selling statistics in the context."""
        return self._query(
            "SELECT x.item_id, x.suffix, x.alert_price, x.alert_below_normal, x.added_at,"
            " i.name AS name, w.name AS wowhead_name, k.min_price_now, k.price_vs_normal,"
            " k.max_price, k.floor_price, k.velocity_per_hour, k.days_of_supply, k.grade,"
            " k.sell_prob_8h, k.trend_3d_vs_14d, k.normal_min_price"
            " FROM watchlist x LEFT JOIN items i ON i.item_id = x.item_id"
            " LEFT JOIN item_kpis k ON k.region = ? AND k.scope = ? AND k.item_id = x.item_id"
            " AND k.suffix = x.suffix ORDER BY COALESCE(i.name, w.name, ''), x.suffix",
            (self.region, ctx.scope), names=True)

    def watched(self, item_id: int, suffix: str = "") -> dict | None:
        rows = self._query("SELECT * FROM watchlist WHERE item_id = ? AND suffix = ?",
                           (item_id, suffix))
        return rows[0] if rows else None

    def check_alerts(self, ctx: Context) -> list[Alert]:
        """Watched items whose lowest price now triggers their alert, once per
        download (compared with watchlist.last_alert)."""
        alerts = []
        data_time = self.latest_totals()[0] or int(time.time())
        for row in self.watchlist(ctx):
            price = row.get("min_price_now")
            if not price:
                continue
            reason = ""
            if row.get("alert_price") and price <= row["alert_price"]:
                reason = "at or below your alert price"
            elif (row.get("alert_below_normal") and row.get("price_vs_normal") is not None
                  and row["price_vs_normal"] <= -abs(row["alert_below_normal"])):
                reason = f"{abs(row['price_vs_normal']) * 100:.0f}% below its usual price"
            if reason:
                name = row.get("name") or row.get("wowhead_name") or f"Item {row['item_id']}"
                if row["suffix"]:
                    name = f"{name} {row['suffix']}"
                alerts.append(Alert(row["item_id"], row["suffix"], name, price, reason,
                                    data_time))
        last = {(r["item_id"], r["suffix"]): r["last_alert"] or 0 for r in self._query(
            "SELECT item_id, suffix, last_alert FROM watchlist")}
        return [a for a in alerts if last.get((a.item_id, a.suffix), 0) < a.data_time]

    # -- home page -----------------------------------------------------------------
    def sales_since(self, since: int) -> list[dict]:
        """Estimated units bought and their value per market since `since`."""
        return self._query(
            f"SELECT {markets.MARKET_SQL} AS market, SUM(x.sold) AS sold,"
            " SUM(x.sold_value) AS sold_value FROM sales_hourly x LEFT JOIN houses h"
            " ON h.region = x.region AND h.house_id = x.house_id"
            " WHERE x.region = ? AND x.hour >= ? GROUP BY 1", (self.region, since))

    def sold_since(self, ctx: Context, since: int) -> tuple[int, int]:
        """(units, money) bought in the context since `since` (estimated)."""
        houses = self.house_ids(ctx) or [-1]
        rows = self._query(
            "SELECT COALESCE(SUM(sold), 0) AS sold, COALESCE(SUM(sold_value), 0) AS value"
            f" FROM sales_hourly WHERE region = ? AND house_id IN ({','.join('?' * len(houses))})"
            " AND hour >= ?", (self.region, *houses, since))
        return (rows[0]["sold"], rows[0]["value"]) if rows else (0, 0)

    def top_sellers(self, ctx: Context, limit: int = 8) -> list[dict]:
        return self._query(
            "SELECT k.item_id, k.suffix, i.name AS name, w.name AS wowhead_name,"
            " k.velocity_per_hour, k.p50, k.min_price_now, k.grade FROM item_kpis k"
            " LEFT JOIN items i ON i.item_id = k.item_id"
            " WHERE k.region = ? AND k.scope = ? AND k.velocity_per_hour > 0"
            " ORDER BY k.velocity_per_hour * COALESCE(k.p50, 0) DESC LIMIT ?",
            (self.region, ctx.scope, limit), names=True)


    # -- in-game scans (ingame.py) ---------------------------------------------
    def ingame_status(self) -> dict:
        from .ingame import status

        return status(self.db_path)

    def ingame_latest_start(self) -> int:
        rows = self._query("SELECT MAX(started_at) AS t FROM addon_scans WHERE region = ?",
                           (self.region,))
        return (rows[0]["t"] or 0) if rows else 0

    def ingame_new_scans(self, seen: int) -> int:
        """Complete in-game scans newer than `seen` (for the sidebar badge)."""
        rows = self._query("SELECT COUNT(*) AS n FROM addon_scans WHERE region = ?"
                           " AND status = 'complete' AND started_at > ?", (self.region, seen or 0))
        return rows[0]["n"] if rows else 0

    def ingame_scans(self, limit: int = 500) -> list[dict]:
        """The in-game scans read from the addon file, newest first."""
        return self._query(
            "SELECT s.scan_id, s.realm, s.house_label, s.character, s.started_at,"
            " s.finished_at, s.status, s.auction_count, s.rows_stored, s.api_house_id,"
            " s.api_taken_at, s.matched, s.ambiguous, s.unmatched, s.note, s.imported_at,"
            " h.name AS api_house, h.faction, h.server_type,"
            " CASE WHEN s.rows_stored > 0 THEN 1.0 * s.matched / s.rows_stored END AS match_pct"
            " FROM addon_scans s LEFT JOIN houses h ON h.region = s.region"
            " AND h.house_id = s.api_house_id WHERE s.region = ?"
            " ORDER BY s.started_at DESC LIMIT ?", (self.region, limit))

    def ingame_auctions(self, scan_id: str, match: str = "", name: str = "",
                        limit: int | None = None):
        """The auctions of one in-game scan with how they matched the API.
        With a limit: (the first `limit` rows, number of matching rows)."""
        where, args = ["x.scan_id = ?"], [scan_id]
        if match:
            where.append("x.match = ?")
            args.append(match)
        for word in name.split():
            if word.isdigit():
                where.append("x.item_id = ?")
                args.append(int(word))
            else:
                where.append("(i.name LIKE ? OR x.suffix LIKE ? OR x.seller LIKE ?)")
                args += [f"%{word}%"] * 3
        rows = self._query(
            "SELECT x.row_no, x.item_id, i.name AS name, x.suffix, x.quantity, x.unit_price, x.buyout,"
            " x.min_bid, x.bid, x.time_left, x.seller, x.match, x.auction_id, x.candidates,"
            " s.api_house_id AS house_id, a.first_seen, a.ended_at, a.outcome"
            " FROM addon_auctions x JOIN addon_scans s ON s.scan_id = x.scan_id"
            " LEFT JOIN items i ON i.item_id = x.item_id"
            " LEFT JOIN auctions a ON a.region = s.region AND a.house_id = s.api_house_id"
            " AND a.auction_id = x.auction_id"
            f" WHERE {' AND '.join(where)}"
            " ORDER BY CASE x.match WHEN 'matched' THEN 0 WHEN 'ambiguous' THEN 1 ELSE 2 END,"
            " i.name, x.suffix, x.unit_price" + (f" LIMIT {int(limit)}" if limit else ""),
            args, names=True)
        if limit is None:
            return rows
        if len(rows) < limit:
            return rows, len(rows)
        count = self._query(
            "SELECT COUNT(*) AS n FROM addon_auctions x JOIN addon_scans s"
            " ON s.scan_id = x.scan_id LEFT JOIN items i ON i.item_id = x.item_id"
            f" WHERE {' AND '.join(where)}", args, names=True)
        return rows, (count[0]["n"] if count else len(rows))


def today_start() -> int:
    """Unix time of local midnight."""
    now = datetime.now()
    return int(datetime(now.year, now.month, now.day).timestamp())


# The buy list write of add_shopping: a new entry gets added_at = now; an edit
# of an existing one keeps its added_at (report 45 D-resave, interim protection
# before the per-intent counter of PR B2a) and its note when the new one is empty
# (the "Manual exception" note stays with the date it explains).
UPSERT_SHOPPING_SQL = (
    "INSERT INTO my_shopping (region, market, item_id, suffix, max_price, units,"
    " resell, note, added_at, intent_id) VALUES (?,?,?,?,?,?,?,?,?,?)"
    " ON CONFLICT (region, market, item_id, suffix) DO UPDATE SET"
    " max_price = excluded.max_price, units = excluded.units,"
    " resell = excluded.resell,"
    " note = COALESCE(NULLIF(excluded.note, ''), my_shopping.note)")


class WatchlistStore:
    """Adds, changes and removes watched items (the window's only writes).

    Every write returns True when it is saved (committed) and False when it
    waits in LateWrites (another process was writing): never say "saved"
    before. A change of a list Price Broker Forever gets (sell queue, buy
    list, craft list: listsync.py) calls on_lists_saved() once it is saved
    at once; a late one is reported by LateWrites.done(ok) instead."""

    def __init__(self, db_path: Path, late=None, on_lists_saved=None):
        from .background import LateWrites

        self.db_path = Path(db_path)
        # Writes that would make the window wait (a job is writing) are
        # made in the background instead (background.LateWrites).
        self.late = late or LateWrites()
        self.on_lists_saved = on_lists_saved

    def _write(self, sql, args=(), what: str = "") -> bool:
        """One statement, or a list of (sql, args) in one transaction. True
        when saved now, False when it waits (made later, in order)."""
        from . import background

        statements = sql if isinstance(sql, list) else [(sql, args)]
        if self.late.pending():  # keep the order of the changes (the one in flight too)
            self.late.put(self.db_path, sql, args, what)
            return False
        conn = dbfiles.connect(self.db_path, timeout=background.WINDOW_WRITE_SECONDS)
        try:
            with conn:
                for one_sql, one_args in statements:
                    conn.execute(one_sql, one_args)
        except sqlite3.OperationalError as exc:
            if not background.is_busy_error(exc):
                raise
            self.late.put(self.db_path, sql, args, what)
            return False
        finally:
            conn.close()
        return True

    def _list_write(self, statements: list, what: str) -> bool:
        """A change of a list sent to the addon, in one transaction; the
        export is asked for once it is saved (listsync.py)."""
        saved = self._write(statements, what=what)
        if saved and self.on_lists_saved is not None:
            self.on_lists_saved()
        return saved

    def add_event(self, day: str, label_text: str) -> None:
        """An event (patch, phase...) marked on the item charts (12.8)."""
        self._write("INSERT OR IGNORE INTO events (day, label) VALUES (?, ?)", (day, label_text))

    def remove_event(self, day: str, label_text: str) -> None:
        self._write("DELETE FROM events WHERE day = ? AND label = ?", (day, label_text))

    def add(self, item_id: int, suffix: str = "") -> None:
        self._write("INSERT OR IGNORE INTO watchlist (item_id, suffix, added_at) VALUES (?,?,?)",
                    (item_id, suffix, int(time.time())))

    def remove(self, item_id: int, suffix: str = "") -> None:
        self._write("DELETE FROM watchlist WHERE item_id = ? AND suffix = ?", (item_id, suffix))

    def set_alert(self, item_id: int, suffix: str, price: int | None,
                  below_normal: float | None) -> None:
        self.add(item_id, suffix)
        self._write("UPDATE watchlist SET alert_price = ?, alert_below_normal = ?, last_alert = NULL"
                    " WHERE item_id = ? AND suffix = ?", (price, below_normal, item_id, suffix))

    def alerted(self, alerts: list[Alert]) -> None:
        for a in alerts:
            self._write("UPDATE watchlist SET last_alert = ? WHERE item_id = ? AND suffix = ?",
                        (a.data_time, a.item_id, a.suffix))

    # -- buy list, purchases and paper trades (Portfolio) -------------------
    def add_shopping(self, region: str, market: str, item_id: int, suffix: str,
                     max_price: int, units: int | None = None, resell: int | None = None,
                     note: str = "") -> bool:
        """Put an item on the buy list sent to the Buy tab of Price Broker Forever.
        Adding it yourself ends an exclusion of the same key (buylist.py).

        Editing an entry that is already on the list (a new max price, units,
        resale price or note) keeps its added_at: the addon counts purchases
        against the entry's units from `added` (Buy.Since), so a new added_at
        would start the count again and authorise the units already bought a
        second time (report 45, finding D-resave). Only removing the entry and
        adding it again starts a new count: a new intent id (report 45 B2a,
        decision Q1; the id is never changed by an edit)."""
        from . import autospend, buylist
        now = int(time.time())
        return self._list_write([
            (buylist.UNEXCLUDE_SQL, buylist.unexclude_args(region, market, item_id,
                                                           suffix or "")),
            (UPSERT_SHOPPING_SQL,
             (region, market, item_id, suffix or "", int(max_price), units, resell, note,
              now, autospend.new_intent_id(now)))], "an addition to the buy list")

    def remove_shopping(self, region: str, market: str, item_id: int, suffix: str = "") -> bool:
        """Take an entry off the buy list. It means "I no longer want this
        trade": the automatic flip of the same key is excluded (buylist.py,
        report 45 decision 10)."""
        from . import buylist
        return self._list_write([
            (buylist.EXCLUDE_SQL, buylist.exclude_args(region, market, item_id, suffix or "")),
            ("DELETE FROM my_shopping WHERE region = ? AND market = ? AND item_id = ?"
             " AND suffix = ?", (region, market, item_id, suffix or ""))],
            "a removal from the buy list")

    # -- automatic spending limit (report 45 B2a, autospend.py) ---------------
    def set_auto_install(self, region: str, before: str, install: str,
                         confirmed: bool = False) -> bool:
        """Raises autospend.NeedsConfirmation when choosing one unconfirmed."""
        from . import autospend
        statements = autospend.install_change(region, before, install, confirmed)
        return bool(statements) and self._list_write(statements, "the installation for"
                                                     " automatic purchases")

    def check_auto_conflicts(self, region: str, confirmed: bool = False) -> bool:
        """Purchase ids in conflict checked: automatic purchases may resume."""
        from . import autospend, background
        conn = dbfiles.connect(self.db_path, timeout=background.WINDOW_WRITE_SECONDS)
        try:
            statements = autospend.conflicts_checked_change(conn, region, confirmed)
        finally:
            conn.close()
        return bool(statements) and self._list_write(statements, "checked purchase conflicts")

    def note_auto_spend(self, region: str) -> bool:
        """Q7: a change of the limit or window (Settings saved) goes to the audit
        log. Busy: tried again at the next save or start."""
        from . import autospend, background
        try:
            conn = dbfiles.connect(self.db_path, timeout=background.WINDOW_WRITE_SECONDS)
        except sqlite3.Error:
            return False
        try:
            with conn:
                autospend.note_settings(conn, region)
            return True
        except sqlite3.Error as exc:
            logging.getLogger(__name__).info("Automatic spending settings not audited now: %s",
                                             exc)
            return False
        finally:
            conn.close()

    def ack_auto_incident(self, region: str, incident: dict | None,
                          confirmed: bool = False) -> bool:
        from . import autospend
        statements = autospend.incident_ack_change(region, incident, confirmed)
        return bool(statements) and self._list_write(statements, "a checked gold incident")

    # -- sell queue (sellqueue.py), sent to the sell tab of Price Broker Forever
    def add_to_sell_queue(self, region: str, market: str, item_id: int, suffix: str = "",
                          units: int | None = None) -> bool:
        """Put an item at the end of the sell queue of `market` (units None =
        all you hold; never a price: the addon decides it live). An item
        already queued is kept as it is, unless it was posted already: then
        it is queued again (sellqueue.ADD_SQL)."""
        from . import sellqueue
        return self._list_write([(sellqueue.ADD_SQL,
                                  sellqueue.add_args(region, market, item_id, suffix, units))],
                                "an addition to the sell queue")

    def remove_from_sell_queue(self, region: str, market: str, item_id: int,
                               suffix: str = "") -> bool:
        from . import sellqueue
        return self._list_write([(sellqueue.REMOVE_SQL,
                                  (region, market, int(item_id), suffix or ""))],
                                "a removal from the sell queue")

    def save_test_plan(self, row: tuple) -> bool:
        """10G.2-B: a test session prepared in the Validation Center
        (testcenter.prepare); the newest one is sent to the game."""
        from . import testcenter
        return self._list_write([(testcenter.PLAN_SQL, row)], "a test session")

    # -- 10G.2-C: evidence packages, independent reviews, PO acceptance ----
    def save_evidence_package(self, row: tuple) -> None:
        """An evidence package built by evidencepkg.build (once per evidence)."""
        from . import evidencepkg
        self._write(evidencepkg.PACKAGE_SQL, row)

    def save_review(self, args: tuple) -> None:
        """An independent review the Product Owner records (verdicts.review_args)."""
        from . import verdicts
        self._write(verdicts.REVIEW_SQL, args)

    def save_acceptance(self, args: tuple) -> None:
        """The Product Owner's decision on a package (verdicts.acceptance_args)."""
        from . import verdicts
        self._write(verdicts.ACCEPTANCE_SQL, args)

    def clear_sell_queue(self, region: str, market: str | None = None) -> bool:
        """Empty the sell queue (of one market, or of every market)."""
        from . import sellqueue
        if market:
            return self._list_write([(sellqueue.CLEAR_MARKET_SQL, (region, market))],
                                    "clearing the sell queue")
        return self._list_write([(sellqueue.CLEAR_SQL, (region,))], "clearing the sell queue")

    def add_buy(self, region: str, market: str, item_id: int, suffix: str, quantity: int,
                unit_price: int, paper: bool = False, target_price: int | None = None,
                bought_at: int | None = None, note: str = "") -> None:
        """Record a purchase typed by hand, or a paper trade (paper=True)."""
        self._write("INSERT OR IGNORE INTO my_buys (region, market, character, bought_at,"
                    " item_id, suffix, quantity, unit_price, source, paper, target_price, note)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (region, market, "", int(bought_at or time.time()), item_id, suffix or "",
                     int(quantity), int(unit_price), "paper" if paper else "manual",
                     1 if paper else 0, target_price, note))

    # -- craft list (crafting.py) ---------------------------------------------
    def set_craft(self, region: str, market: str, recipe_id: int, crafts: int) -> bool:
        """Craft a recipe this many times (0 = take it off the craft list)."""
        if crafts <= 0:
            return self._list_write([("DELETE FROM craft_queue WHERE region = ? AND market = ?"
                                      " AND recipe_id = ?", (region, market, recipe_id))],
                                    "a removal from the craft list")
        return self._list_write([("INSERT OR REPLACE INTO craft_queue (region, market,"
                                  " recipe_id, crafts, added_at) VALUES (?,?,?,?,?)",
                                  (region, market, recipe_id, int(crafts), int(time.time())))],
                                "a change of the craft list")

    def clear_crafts(self, region: str, market: str) -> bool:
        return self._list_write([("DELETE FROM craft_queue WHERE region = ? AND market = ?",
                                  (region, market))], "clearing the craft list")

    def set_craft_buyers(self, region: str, chars) -> bool:
        """The characters whose Broker Buy tab gets the craft materials (none =
        all). One transaction: an export never sees the list half changed
        (no buyer would mean every character)."""
        statements = [("DELETE FROM craft_buyers WHERE region = ?", (region,))]
        statements += [("INSERT OR IGNORE INTO craft_buyers (region, character) VALUES (?, ?)",
                        (region, str(c))) for c in chars]
        return self._list_write(statements, "the craft buyers")

    def settings_changed(self, rev: int) -> bool:
        """Remember that the settings Data.lua is written with changed
        (listsync.py): an export made with older settings no longer replaces
        a newer one."""
        from . import listsync
        return self._write(listsync.SETTINGS_SQL, (int(rev),), "the settings revision")

    def remove_buy(self, buy_id: int) -> None:
        self._write("DELETE FROM my_buys WHERE id = ?", (buy_id,))
