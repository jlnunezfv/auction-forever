"""Test helpers for report 46 (investment accuracy / FIFO, ECO-01a).

Fictitious databases only: every case is built in a temporary HistoryDB
(the app's real schema and migrations), never from user data. The builders
follow the conventions of 46_casos_prueba.md: region "eu", markets
pve_horde (H, cut 5 %), pve_alliance (A, cut 5 %) and neutral (N, cut 15 %),
item 10 ("Ore"), characters Me / Alt (Horde) and Ally (Alliance), amounts in
copper.

It also holds the canonical break-even and "if sold now" formulas agreed for
ECO-01 (an oracle for the tests; the app does not compute them yet):

    break_even_unit = ceil((acquisition_cost + confirmed_lost_deposits
                            - confirmed_net_sales) / (remaining_units x (1 - cut)))

N/A with no units left, "recovered" instead of a negative value, None when
the acquisition cost is unknown.
"""

from __future__ import annotations

import math
from pathlib import Path

from auction_forever import accounting as acc
from auction_forever import flipresults, portfolio
from auction_forever.history import HistoryDB

T0 = 1_797_000_000
H = 3600
D = 86400
ITEM = 10
HERB = 20
H_MKT, A_MKT, N_MKT = "pve_horde", "pve_alliance", "neutral"
CUT = {H_MKT: 0.05, A_MKT: 0.05, N_MKT: 0.15}


class Book46:
    """One fictitious account in a throwaway database."""

    def __init__(self, tmp_path: Path):
        self.db = HistoryDB(tmp_path / "history.db")
        self.c = self.db.conn
        self._n = 0
        self.c.execute("INSERT INTO houses (region, house_id, name, faction, server_type)"
                       " VALUES ('eu', 1, 'Horde', 'horde', 'pve')")
        self.c.execute("INSERT INTO houses (region, house_id, name, faction, server_type)"
                       " VALUES ('eu', 2, 'Alliance', 'alliance', 'pve')")
        for item, name in ((ITEM, "Ore"), (HERB, "Herb")):
            self.c.execute("INSERT INTO items (item_id, name, fetched_at) VALUES (?, ?, 1)",
                           (item, name))
        self.c.commit()

    def close(self) -> None:
        self.db.close()

    # -- events -------------------------------------------------------------------------
    def buy(self, char: str, mkt: str, t: int, qty: int, unit: int, sfx: str = "",
            buy_for: str | None = "flip", item: int = ITEM, note: str | None = None,
            source: str = "buy tab") -> int:
        cur = self.c.execute(
            "INSERT INTO my_buys (region, market, character, bought_at, item_id, suffix,"
            " quantity, unit_price, source, paper, buy_for, note)"
            " VALUES ('eu',?,?,?,?,?,?,?,?,0,?,?)",
            (mkt, char, t, item, sfx, qty, unit, source, buy_for, note))
        self.c.commit()
        return int(cur.lastrowid or 0)

    def post(self, char: str, mkt: str, t: int, qty: int, unit: int, dur_h: int = 24,
             deposit: int | None = 0, sfx: str = "", item: int = ITEM) -> None:
        self._n += 1
        self.c.execute(
            "INSERT INTO my_posts (region, character, posted_at, item_id, suffix, quantity,"
            " unit_price, duration_h, deposit, market, imported_at, ident)"
            " VALUES ('eu',?,?,?,?,?,?,?,?,?,?,?)",
            (char, t, item, sfx, qty, unit, dur_h, deposit, mkt, t, f"n.{self._n}"))
        self.c.commit()

    def _mail(self, char: str, t: int, outcome: str, qty: int, item: int, sfx: str,
              gross: int | None, cut: int | None, net: int | None,
              auction_id: int | None = None, house_id: int | None = None) -> None:
        self._n += 1
        unit = gross // qty if gross is not None and qty else None
        self.c.execute(
            "INSERT INTO my_auction_results (region, character, mail_key, received_at, outcome,"
            " item_id, suffix, quantity, unit_price, gross, cut, deposit, net, auction_id,"
            " house_id, imported_at) VALUES ('eu',?,?,?,?,?,?,?,?,?,?,NULL,?,?,?,?)",
            (char, f"m{self._n}", t, outcome, item, sfx, qty, unit, gross, cut, net,
             auction_id, house_id, t))
        self.c.commit()

    def sold(self, char: str, t: int, qty: int, gross: int | None, cut: int | None,
             sfx: str = "", item: int = ITEM, net: int | None = None,
             auction_id: int | None = None, house_id: int | None = None) -> None:
        if net is None and gross is not None and cut is not None:
            net = gross - cut
        self._mail(char, t, "sold", qty, item, sfx, gross, cut, net, auction_id, house_id)

    def expired(self, char: str, t: int, qty: int, sfx: str = "", item: int = ITEM) -> None:
        """The game's expiry mail carries no deposit (deposit NULL)."""
        self._mail(char, t, "expired", qty, item, sfx, None, None, 0)

    def snap(self, char: str, mkt: str, t: int, count: int, item: int = ITEM, sfx: str = "",
             location: str = "bags") -> None:
        """An inventory picture (my_inventory keeps only the newest per location)."""
        self.c.execute(
            "INSERT OR REPLACE INTO my_inventory (region, character, market, item_id, suffix,"
            " name, location, count, updated_at) VALUES ('eu',?,?,?,?,'x',?,?,?)",
            (char, mkt, item, sfx, location, count, t))
        self.c.commit()

    def api_auction(self, auction_id: int, t: int, qty: int, unit: int, sfx: str,
                    item: int = ITEM, house_id: int = 1) -> None:
        self.c.execute(
            "INSERT INTO auctions (region, house_id, auction_id, item_id, unit_price,"
            " start_quantity, quantity, sold_quantity, first_seen, last_seen, ended_at,"
            " outcome, suffix) VALUES ('eu',?,?,?,?,?,0,?,?,?,?,'sold',?)",
            (house_id, auction_id, item, unit, qty, qty, t - H, t, t, sfx))
        self.c.commit()

    def kpi(self, mkt: str, price: int, item: int = ITEM, sfx: str = "", t: int = T0) -> None:
        self.c.execute(
            "INSERT OR REPLACE INTO item_kpis (region, scope, item_id, suffix, computed_at,"
            " window_hours, price_24h_80, p50, min_price_now, grade)"
            " VALUES ('eu',?,?,?,?,336,?,?,?,'A')", (mkt, item, sfx, t, price, price, price))
        self.c.commit()

    # -- the screens' functions ---------------------------------------------------------
    def portfolio(self, now: int, days: int = 30) -> portfolio.Portfolio:
        """Results > Portfolio and the Home card (same function)."""
        return portfolio.load(self.c, "eu", H_MKT, now=now, days=days)

    def my_flips(self, now: int, days: int = 90) -> flipresults.FlipResults:
        """Buy > My flips."""
        return flipresults.load(self.c, "eu", H_MKT, now=now, days=days)

    def report(self, since: int, until: int, cutoff: int, horizon_h: int = 168) -> dict:
        """accounting.report: the reconciled book (cost_basis, realized)."""
        return acc.report(self.c, "eu", since, until, horizon_h=horizon_h, cutoff=cutoff)


# -- canonical formulas (oracle for ECO-01b) ---------------------------------------------
RECOVERED = "recovered"
NOT_APPLICABLE = "N/A"


def break_even_unit(acquisition_cost: int | None, confirmed_lost_deposits: int,
                    confirmed_net_sales: int, remaining_units: int, cut: float):
    """The canonical break-even price per unit (ECO-01): rounded up to the
    next copper; N/A with no units; "recovered" instead of a negative or zero
    value; None when the acquisition cost is unknown (never computed with 0)."""
    if acquisition_cost is None:
        return None
    if remaining_units <= 0:
        return NOT_APPLICABLE
    need = acquisition_cost + confirmed_lost_deposits - confirmed_net_sales
    if need <= 0:
        return RECOVERED
    return math.ceil(need / (remaining_units * (1 - cut)))


def if_sold_now(units: int, unit_price: int, cut: float, capital_at_cost: int,
                lost_deposits: int) -> dict:
    """Estimated exit value and estimated total result (both estimates)."""
    exit_value = round(units * unit_price * (1 - cut))
    before = exit_value - capital_at_cost
    return {"kind": "estimate", "estimated_exit_value": exit_value,
            "before_lost_deposits": before, "estimated_total_result": before - lost_deposits}
