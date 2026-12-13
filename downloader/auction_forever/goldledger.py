"""Gold of your characters: where it comes from and where it goes (Gold page,
docs: Formulas & methodology, section "Gold ledger").

Price Broker Forever (Ledger.lua, 1.11.0+) writes one row for every change of
a character's gold, with its source (loot, quests, vendors, the auction house,
repairs, mail, flights...), the gold after it and, for vendor and auction
trades, the item. The rows are saved in PriceBrokerForever.lua as the
variable PriceBrokerForeverGold, packed 200 per string, and read here
(import_gold, called by ownresults.check) into gold_ledger and
gold_characters (addon.db).

load() computes everything the Gold page shows for a period and a set of
characters: balances over time (each character and the total), income and
expenses by source and by group, per period, the items bought and sold the
most, the zones that pay, gold per hour played and the ledger itself.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .dbtx import addon_tx

log = logging.getLogger(__name__)

VARIABLE = "PriceBrokerForeverGold"

# Settings (tuning.py, tab "Gold")
DEFAULT_DAYS = 30            # period the Gold page opens with
TOP_ITEMS = 25               # rows of the top items bought / sold
MAX_LINES = 8                # characters drawn as lines of their own (the rest only in Total)
SESSION_IDLE_MIN = 30.0      # a session with no logout ends this long after its last row
MIN_PLAY_HOURS = 0.5         # gold per hour shown from this much play time
HOURLY_UP_TO_DAYS = 3        # bars per hour for periods up to this many days
WEEKLY_FROM_DAYS = 120       # bars per week for periods from this many days (else per day)
MAX_BARS = 2000              # most bars in a chart (a finer bar size chosen by hand is widened)
OWN_TRANSFERS = True         # gold moved between your characters is a transfer, not income
COUNT_UNTRACKED = False      # count gold changed while the addon was off as income / expense
# Sent to the addon with the prices (broker_export.ledger_settings)
ADDON_MATCH_SECONDS = 10     # an action / a window just closed explains a change this long
ADDON_KEEP_DAYS = 400        # rows kept in the game's file
ADDON_MAX_ROWS = 60000       # rows kept per character in the game's file

# Every source: (name shown, group). Groups in the order shown.
GROUPS = ("Farming", "Auction house", "Vendors", "Services", "Mail and trade", "Guild bank",
          "Transfers", "Other")
SOURCES: dict[str, tuple[str, str]] = {
    "loot_mob": ("Loot from mobs", "Farming"),
    "loot_object": ("Loot from objects (chests...)", "Farming"),
    "loot_item": ("Loot from containers (lockboxes...)", "Farming"),
    "loot": ("Loot (other, party shares)", "Farming"),
    "quest": ("Quest rewards", "Farming"),
    "ah_sale": ("Auction sales (price)", "Auction house"),
    "ah_cut": ("Auction house cut", "Auction house"),
    "ah_deposit": ("Auction deposits", "Auction house"),
    "ah_deposit_back": ("Deposits returned on sale", "Auction house"),
    "ah_buy": ("Auction purchases", "Auction house"),
    "ah_refund": ("Outbid refunds", "Auction house"),
    "ah_cancel": ("Auction cancel fees", "Auction house"),
    "ah_other": ("Auction house (other)", "Auction house"),
    "vendor_sell": ("Vendor sales", "Vendors"),
    "vendor_buy": ("Vendor purchases", "Vendors"),
    "buyback": ("Vendor buybacks", "Vendors"),
    "repair": ("Repairs", "Vendors"),
    "flight": ("Flights", "Services"),
    "training": ("Training", "Services"),
    "talents": ("Talent resets", "Services"),
    "barber": ("Barber", "Services"),
    "transmog": ("Transmogrification", "Services"),
    "mail": ("Mail (gold sent / received)", "Mail and trade"),
    "postage": ("Postage", "Mail and trade"),
    "cod": ("Cash on delivery", "Mail and trade"),
    "trade": ("Trade", "Mail and trade"),
    "guild_bank": ("Guild bank", "Guild bank"),
    "transfer": ("Between your characters", "Transfers"),
    "untracked": ("Untracked (addon off)", "Other"),
    "other": ("Other", "Other"),
}
# PR 5: "resume" = the game came back from a /reload (Price Broker 2.7.0);
# ah_open / ah_close / mail_open / mail_close = when the windows opened and
# closed (2.7.0). None of them is gold.
SESSION_SOURCES = ("login", "logout", "resume", "ah_open", "ah_close", "mail_open", "mail_close")
WINDOW_SOURCES = {"ah": ("ah_open", "ah_close"), "mail": ("mail_open", "mail_close")}
RELOAD_GAP_MIN = 5.0         # rows this soon after a logout: it was a /reload (PR 5, A4-35)
SOLD_SOURCES = ("ah_sale", "vendor_sell")
BOUGHT_SOURCES = ("ah_buy", "vendor_buy", "buyback")
FARM_SOURCES = ("loot_mob", "loot_object", "loot_item", "loot", "quest")
TRANSFER_SOURCES = ("mail", "cod", "trade")


def source_name(code: str) -> str:
    return SOURCES.get(code, (code.replace("_", " ").capitalize(), "Other"))[0]


def group_of(code: str) -> str:
    return SOURCES.get(code, ("", "Other"))[1]


# ---------------------------------------------------------------- import
def _num(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _list(v) -> list:
    if isinstance(v, list):
        return v
    if isinstance(v, dict):
        return [v[k] for k in sorted(v, key=lambda x: (not isinstance(x, int), x))]
    return []


def parse_rows(char: dict) -> list[tuple]:
    """(seq, at, source, amount, balance, item_id, count, zone, detail) of the
    packed chunks and the loose rows of one character."""
    lines: list[str] = []
    for chunk in _list(char.get("chunks")):
        if isinstance(chunk, str):
            lines += chunk.split("\n")
    lines += [r for r in _list(char.get("rows")) if isinstance(r, str)]
    out = []
    for line in lines:
        f = line.split(";")
        if len(f) < 5:
            continue
        seq, at, amount, balance = _num(f[0]), _num(f[1]), _num(f[3]), _num(f[4])
        if seq is None or at is None or amount is None or balance is None or not f[2]:
            continue
        f += [""] * (9 - len(f))
        out.append((seq, at, f[2], amount, balance, _num(f[5]), _num(f[6]), f[7] or None,
                    ";".join(f[8:]) or None))
    return out


def import_gold(conn, gold: dict | None, region: str) -> int:
    """Stores the new rows of every character of PriceBrokerForeverGold.
    Returns the number of new rows."""
    if not isinstance(gold, dict):
        return 0
    chars = gold.get("chars")
    if not isinstance(chars, dict):
        return 0
    rows, people = [], []
    for key, char in chars.items():
        if not isinstance(char, dict):
            continue
        key = str(key)
        name, _, realm = key.partition("-")
        people.append((region, key, char.get("name") or name, char.get("realm") or realm,
                       char.get("faction"), char.get("class"), _num(char.get("level")),
                       _num(char.get("money")), _num(char.get("updatedAt"))))
        for r in parse_rows(char):
            rows.append((region, key, r[1], r[0]) + r[2:])
    if not people:
        return 0
    before = conn.total_changes
    with addon_tx(conn):  # addon.db only
        conn.executemany(
            "INSERT OR IGNORE INTO gold_ledger (region, character, at, seq, source, amount,"
            " balance, item_id, count, zone, detail) VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
        new = conn.total_changes - before
        conn.executemany(
            "INSERT INTO gold_characters (region, character, name, realm, faction, class, level,"
            " money, updated_at) VALUES (?,?,?,?,?,?,?,?,?)"
            " ON CONFLICT (region, character) DO UPDATE SET name=excluded.name,"
            " realm=excluded.realm, faction=COALESCE(excluded.faction, faction),"
            " class=COALESCE(excluded.class, class), level=COALESCE(excluded.level, level),"
            " money=COALESCE(excluded.money, money),"
            " updated_at=MAX(COALESCE(excluded.updated_at, 0), COALESCE(updated_at, 0))",
            people)
    return new


# ---------------------------------------------------------------- analysis
@dataclass
class Filters:
    start: int
    end: int
    characters: list[str] | None = None   # None: every character
    sources: list[str] | None = None      # None: every source
    realm: str = ""                       # "" any
    faction: str = ""                     # "" any
    bucket: str = ""                      # bar size: "" automatic, "hour", "day" or "week"


@dataclass
class GoldReport:
    characters: list[dict] = field(default_factory=list)  # every known character (filters)
    selected: list[str] = field(default_factory=list)
    summary: dict = field(default_factory=dict)
    sources: list[dict] = field(default_factory=list)
    groups: list[dict] = field(default_factory=list)
    series: list[tuple[str, list[tuple[int, float]]]] = field(default_factory=list)
    buckets: list[dict] = field(default_factory=list)
    bucket: str = "day"
    bucket_widened: bool = False          # the bar size asked for gave too many bars
    days: list[dict] = field(default_factory=list)
    items_sold: list[dict] = field(default_factory=list)
    items_bought: list[dict] = field(default_factory=list)
    zones: list[dict] = field(default_factory=list)
    ledger: list[dict] = field(default_factory=list)
    realms: list[str] = field(default_factory=list)
    factions: list[str] = field(default_factory=list)


BUCKET_SECONDS = {"hour": 3600, "day": 86400, "week": 7 * 86400}


def bucket_size(start: int, end: int, wanted: str = "") -> str:
    """The bar size of the charts: the one asked for ("hour", "day", "week"),
    widened to the next one while it would give more than MAX_BARS bars, or
    with "" the automatic one from the length of the period."""
    if wanted in BUCKET_SECONDS:
        order = list(BUCKET_SECONDS)
        for size in order[order.index(wanted):]:
            if (end - start) / BUCKET_SECONDS[size] < MAX_BARS:
                return size
        return "week"
    days = (end - start) / 86400
    if days <= HOURLY_UP_TO_DAYS:
        return "hour"
    if days >= WEEKLY_FROM_DAYS:
        return "week"
    return "day"


def bucket_start(t: int, size: str) -> int:
    d = datetime.fromtimestamp(t)
    if size == "hour":
        d = d.replace(minute=0, second=0, microsecond=0)
    else:
        d = d.replace(hour=0, minute=0, second=0, microsecond=0)
        if size == "week":
            d -= timedelta(days=d.weekday())
    return int(d.timestamp())


def next_bucket(t: int, size: str) -> int:
    d = datetime.fromtimestamp(t)
    step = {"hour": timedelta(hours=1), "day": timedelta(days=1),
            "week": timedelta(weeks=1)}[size]
    if size == "hour":
        return t + 3600
    return bucket_start(int((d + step).timestamp()), size)


def _own_name(detail: str | None, names: set[str]) -> bool:
    if not detail:
        return False
    return detail.split("-")[0].strip().lower() in names


def classify(row: dict, own_names: set[str]) -> str:
    """The source a row counts under: gold mailed or traded with one of your
    own characters is a transfer (OWN_TRANSFERS)."""
    if OWN_TRANSFERS and row["source"] in TRANSFER_SOURCES and _own_name(row.get("detail"),
                                                                         own_names):
        return "transfer"
    return row["source"]


def counts(source: str) -> bool:
    """Whether a source counts as income / expense."""
    if source in SESSION_SOURCES or source == "transfer":
        return False
    if source == "untracked":
        return COUNT_UNTRACKED
    return True


def sessions(rows: list[dict], start: int, end: int) -> float:
    """Hours played of one character inside [start, end], from its login and
    logout rows (rows sorted by time). A session with no logout ends
    SESSION_IDLE_MIN after its last row.

    PR 5 (A4-35): the game writes a logout at every /reload and, before
    Price Broker 2.7.0, no login after it, so the rest of the session was not
    counted. A "resume" row (2.7.0), or any row within RELOAD_GAP_MIN of a
    logout, continues the session from that logout; a row later than that
    with no login starts a session at that row (its real start is unknown)."""
    total = 0.0
    begin: int | None = None
    last = 0
    ended: int | None = None     # the last logout, while no session is open

    def close(stop):
        nonlocal total
        if begin is not None:
            a, b = max(begin, start), min(stop, end)
            if b > a:
                total += b - a

    for r in rows:
        if r["source"] == "login":
            if begin is not None:
                close(min(last + SESSION_IDLE_MIN * 60, r["at"]))
            begin = last = r["at"]
            ended = None
        elif r["source"] == "logout":
            if begin is not None:
                close(r["at"])
                ended = r["at"]
            begin = None
        elif begin is not None:
            last = r["at"]
        else:
            # after a logout with no login: a /reload (resume, or soon after)
            # continues from the logout; else a session starts at this row
            reload = ended is not None and (r["source"] == "resume"
                                            or r["at"] - ended <= RELOAD_GAP_MIN * 60)
            begin = ended if reload else r["at"]
            last = r["at"]
            ended = None
    if begin is not None:
        close(last + SESSION_IDLE_MIN * 60)
    return total / 3600


def window_time(rows: list[dict], start: int, end: int, window: str = "ah") -> dict:
    """PR 5 (A4-36, review P1-15): how long the auction house (window "ah")
    or the mailbox ("mail") was open inside [start, end], from the open /
    close rows of Price Broker 2.7.0 (rows sorted by time). This is time the
    window was OPEN, not active economic time (a player can leave it open
    and do nothing).

    - observed: the window closed at a known time: its close row, or the
      logout row (logging out or /reload tears the window down). Never capped,
      however long (a 2 h session at the auction house counts 2 h).
    - estimated: the close is unknown: the next row is a login, a resume or
      another open of the same window (a disconnect or a lost row), or no
      later row at all. The window ends at that next row, but never later
      than SESSION_IDLE_MIN after it opened, because the real close may be
      much earlier.
    - unknown_closes: how many windows had no known close (each one is in
      "estimated").
    Every interval is clipped to [start, end]. All zero without such rows
    (files older than 2.7.0: unknown, not zero activity)."""
    opened_src, closed_src = WINDOW_SOURCES[window]
    out = {"observed": 0.0, "estimated": 0.0, "unknown_closes": 0}
    opened: int | None = None

    def close(stop: int, known: bool) -> None:
        if opened is None:
            return
        if not known:
            stop = min(stop, opened + int(SESSION_IDLE_MIN * 60))
        a, b = max(opened, start), min(stop, end)
        if b > a:
            out["observed" if known else "estimated"] += (b - a) / 60
        if not known and (b > a or start <= opened <= end):
            out["unknown_closes"] += 1

    for r in rows:
        src = r["source"]
        if src == opened_src:
            close(r["at"], False)
            opened = r["at"]
        elif opened is not None and src in (closed_src, "logout"):
            close(r["at"], True)
            opened = None
        elif opened is not None and src in ("login", "resume"):
            close(r["at"], False)
            opened = None
    if opened is not None:
        close(opened + int(SESSION_IDLE_MIN * 60), False)
    return out


def window_minutes(rows: list[dict], start: int, end: int, window: str = "ah") -> float:
    """Observed plus estimated minutes of window_time (see there)."""
    t = window_time(rows, start, end, window)
    return t["observed"] + t["estimated"]


def repair(rows: list[dict]) -> list[dict]:
    """Fixes the rows of one character (sorted by time) written by Price Broker
    1.11.0-1.13.0, where GetMoney() already answered 0 at logout: a logout
    row keeps the gold of the row before it, and an untracked change is the
    gold at login minus that gold (dropped when nothing changed)."""
    out = []
    prev: int | None = None
    for r in rows:
        if r["source"] == "logout":
            if prev is not None:
                r["balance"] = prev
        elif r["source"] == "untracked" and prev is not None:
            r["amount"] = r["balance"] - prev
            if r["amount"] == 0:
                continue
        prev = r["balance"]
        out.append(r)
    return out


def characters(conn, region: str) -> list[dict]:
    """Every character with its gold now: the gold after its last row that saw
    it (the saved money of 1.11.0-1.13.0 was 0 after a logout)."""
    cur = conn.execute(
        "SELECT c.character, c.name, c.realm, c.faction, c.class, c.level, c.money,"
        " c.updated_at, (SELECT MIN(at) FROM gold_ledger g WHERE g.region = c.region AND"
        " g.character = c.character) AS first_at, (SELECT g.balance FROM gold_ledger g"
        " WHERE g.region = c.region AND g.character = c.character AND g.source <> 'logout'"
        " ORDER BY g.at DESC, g.seq DESC LIMIT 1) AS last_balance"
        " FROM gold_characters c WHERE c.region = ?", (region,))
    cols = [d[0] for d in cur.description]
    out = []
    for r in cur.fetchall():
        p = dict(zip(cols, r))
        last = p.pop("last_balance")
        if last is not None:
            p["money"] = last
        out.append(p)
    out.sort(key=lambda p: (-(p["money"] or 0), p["character"]))
    return out


def load(conn, region: str, filters: Filters, item_names=None, ledger_limit: int = 5000
         ) -> GoldReport:
    """Everything the Gold page shows (see the module docstring)."""
    rep = GoldReport()
    try:
        people = characters(conn, region)
    except Exception:  # an older database without the tables
        return rep
    rep.characters = people
    rep.realms = sorted({p["realm"] for p in people if p.get("realm")})
    rep.factions = sorted({p["faction"] for p in people if p.get("faction")})
    own_names = {(p.get("name") or p["character"].split("-")[0]).lower() for p in people}
    chosen = [p for p in people
              if (filters.characters is None or p["character"] in filters.characters)
              and (not filters.realm or p.get("realm") == filters.realm)
              and (not filters.faction or p.get("faction") == filters.faction)]
    rep.selected = [p["character"] for p in chosen]
    if not chosen:
        rep.summary = summarize_empty()
        return rep
    start, end = filters.start, filters.end
    wanted = set(filters.sources) if filters.sources else None
    marks = ",".join("?" * len(rep.selected))
    cur = conn.execute(
        "SELECT character, at, seq, source, amount, balance, item_id, count, zone, detail"
        f" FROM gold_ledger WHERE region = ? AND character IN ({marks}) AND at <= ?"
        " ORDER BY character, at, seq", (region, *rep.selected, end))
    cols = [d[0] for d in cur.description]
    by_char: dict[str, list[dict]] = {}
    for r in cur.fetchall():
        row = dict(zip(cols, r))
        row["kind"] = classify(row, own_names)
        by_char.setdefault(row["character"], []).append(row)
    by_char = {c: repair(rows) for c, rows in by_char.items()}

    size = bucket_size(start, end, filters.bucket)
    rep.bucket = size
    rep.bucket_widened = bool(filters.bucket) and size != filters.bucket
    edges: list[int] = []
    t = bucket_start(start, size)
    while t <= end and len(edges) < 5000:
        edges.append(t)
        t = next_bucket(t, size)

    src: dict[str, dict] = {}
    per_bucket: dict[int, dict] = {e: {"at": e, "income": 0, "expense": 0} for e in edges}
    per_day: dict[str, dict] = {}
    sold: dict[int, dict] = {}
    bought: dict[int, dict] = {}
    zones: dict[str, dict] = {}
    ledger = []
    char_stats = {p["character"]: p for p in chosen}
    for p in chosen:
        p.update(income=0, expense=0, net=0, play_h=0.0, ah_min=0.0, mail_min=0.0,
                 ah_min_observed=0.0, ah_min_estimated=0.0, ah_unknown_closes=0,
                 mail_min_observed=0.0, mail_min_estimated=0.0, mail_unknown_closes=0,
                 per_hour=None, start_balance=None,
                 end_balance=None, transfers=0)
    totals = {"income": 0, "expense": 0, "transfers": 0, "untracked": 0}
    for char, rows in by_char.items():
        cs = char_stats[char]
        before = [r for r in rows if r["at"] < start]
        inside = [r for r in rows if r["at"] >= start]
        cs["start_balance"] = (before[-1]["balance"] if before else
                               (inside[0]["balance"] - inside[0]["amount"] if inside else None))
        cs["end_balance"] = rows[-1]["balance"] if rows else None
        cs["play_h"] = sessions(rows, start, end)
        for w in ("ah", "mail"):
            wt = window_time(rows, start, end, w)
            cs[w + "_min"] = wt["observed"] + wt["estimated"]
            cs[w + "_min_observed"] = wt["observed"]
            cs[w + "_min_estimated"] = wt["estimated"]
            cs[w + "_unknown_closes"] = wt["unknown_closes"]
        for r in inside:
            kind = r["kind"]
            if kind in SESSION_SOURCES:
                continue
            if wanted is not None and kind not in wanted and r["source"] not in wanted:
                continue
            amount = r["amount"]
            if kind == "transfer":
                totals["transfers"] += amount
                cs["transfers"] += amount
            if kind == "untracked":
                totals["untracked"] += amount
            s = src.setdefault(kind, {"source": kind, "name": source_name(kind),
                                      "group": group_of(kind), "income": 0, "expense": 0,
                                      "count": 0})
            s["count"] += 1
            if amount > 0:
                s["income"] += amount
            else:
                s["expense"] -= amount
            ledger.append({**r, "source_name": source_name(kind)})
            if not counts(kind):
                continue
            key = "income" if amount > 0 else "expense"
            totals[key] += abs(amount)
            cs[key] += abs(amount)
            b = per_bucket.get(bucket_start(r["at"], size))
            if b is not None:
                b[key] += abs(amount)
            day = datetime.fromtimestamp(r["at"]).strftime("%Y-%m-%d")
            d = per_day.setdefault(day, {"day": day, "income": 0, "expense": 0,
                                         "farming": 0, "auction": 0, "vendors": 0,
                                         "services": 0})
            d[key] += abs(amount)
            grp = group_of(kind)
            col = {"Farming": "farming", "Auction house": "auction", "Vendors": "vendors",
                   "Services": "services"}.get(grp)
            if col:
                d[col] += amount
            item = r.get("item_id")
            if item and kind in SOLD_SOURCES:
                e = sold.setdefault(item, {"item_id": item, "units": 0, "gold": 0, "times": 0,
                                           "ah": 0, "vendor": 0})
                e["units"] += r.get("count") or 0
                e["gold"] += amount
                e["times"] += 1
                e["ah" if kind == "ah_sale" else "vendor"] += amount
            elif item and kind in BOUGHT_SOURCES:
                e = bought.setdefault(item, {"item_id": item, "units": 0, "gold": 0,
                                             "times": 0, "ah": 0, "vendor": 0})
                e["units"] += r.get("count") or 0
                e["gold"] -= amount
                e["times"] += 1
                e["ah" if kind == "ah_buy" else "vendor"] -= amount
            if kind in FARM_SOURCES:
                z = zones.setdefault(r.get("zone") or "?", {
                    "zone": r.get("zone") or "?", "loot": 0, "quest": 0, "gold": 0,
                    "times": 0})
                z["quest" if kind == "quest" else "loot"] += amount
                z["gold"] += amount
                z["times"] += 1
    for p in chosen:
        p["net"] = p["income"] - p["expense"]
        p["per_hour"] = (p["net"] / p["play_h"]) if p["play_h"] >= MIN_PLAY_HOURS else None
        p["play_hours"] = round(p["play_h"], 1)

    income_total = sum(s["income"] for s in src.values() if counts(s["source"])) or 1
    expense_total = sum(s["expense"] for s in src.values() if counts(s["source"])) or 1
    for s in src.values():
        s["net"] = s["income"] - s["expense"]
        s["income_share"] = s["income"] / income_total \
            if counts(s["source"]) and s["income"] else None
        s["expense_share"] = s["expense"] / expense_total \
            if counts(s["source"]) and s["expense"] else None
    order = {g: i for i, g in enumerate(GROUPS)}
    rep.sources = sorted(src.values(), key=lambda s: (order.get(s["group"], 99), -abs(s["net"])))
    groups: dict[str, dict] = {}
    for s in rep.sources:
        g = groups.setdefault(s["group"], {"group": s["group"], "income": 0, "expense": 0,
                                           "count": 0})
        g["income"] += s["income"]
        g["expense"] += s["expense"]
        g["count"] += s["count"]
    for g in groups.values():
        g["net"] = g["income"] - g["expense"]
    rep.groups = sorted(groups.values(), key=lambda g: order.get(g["group"], 99))

    for b in per_bucket.values():
        b["net"] = b["income"] - b["expense"]
    rep.buckets = [per_bucket[e] for e in edges]
    rep.days = sorted(per_day.values(), key=lambda d: d["day"], reverse=True)
    for d in rep.days:
        d["net"] = d["income"] - d["expense"]

    def no_names(_ids) -> dict:
        return {}

    names = item_names or no_names
    known = names(list(set(sold) | set(bought)))
    for e in list(sold.values()) + list(bought.values()):
        e["name"] = known.get(e["item_id"]) or f"Item {e['item_id']}"
        e["each"] = e["gold"] / e["units"] if e["units"] else None
    rep.items_sold = sorted(sold.values(), key=lambda e: -e["gold"])[:TOP_ITEMS]
    rep.items_bought = sorted(bought.values(), key=lambda e: -e["gold"])[:TOP_ITEMS]
    rep.zones = sorted(zones.values(), key=lambda z: -z["gold"])
    ledger.sort(key=lambda r: (r["at"], r["seq"]), reverse=True)
    rep.ledger = ledger[:ledger_limit]
    for r in rep.ledger:
        r["item_name"] = None
    ids = [r["item_id"] for r in rep.ledger if r.get("item_id")]
    if ids:
        more = names(list(set(ids)))
        for r in rep.ledger:
            if r.get("item_id"):
                r["item_name"] = more.get(r["item_id"]) or f"Item {r['item_id']}"

    rep.series = balance_series(by_char, rep.selected, edges, start, end, size)
    play = sum(p["play_h"] for p in chosen)
    start_bal = sum(p["start_balance"] or 0 for p in chosen if p["start_balance"] is not None)
    end_bal = sum(p["end_balance"] or 0 for p in chosen if p["end_balance"] is not None)
    net = totals["income"] - totals["expense"]
    rep.summary = {
        "balance_start": start_bal, "balance_end": end_bal, "change": end_bal - start_bal,
        "income": totals["income"], "expense": totals["expense"], "net": net,
        "transfers": totals["transfers"], "untracked": totals["untracked"],
        "play_h": play, "per_hour": net / play if play >= MIN_PLAY_HOURS else None,
        # PR 5: minutes the auction house / mailbox was OPEN (Price Broker 2.7.0+),
        # split into observed (known close) and estimated (close unknown, capped)
        **{f"{w}{k}": sum(p[f"{w}{k}"] for p in chosen)
           for w in ("ah", "mail")
           for k in ("_min", "_min_observed", "_min_estimated", "_unknown_closes")},
        "characters": len(chosen), "rows": len(ledger),
        "best": max(rep.sources, key=lambda s: s["income"] if counts(s["source"]) else -1,
                    default=None),
        "worst": max(rep.sources, key=lambda s: s["expense"] if counts(s["source"]) else -1,
                     default=None),
    }
    return rep


def summarize_empty() -> dict:
    return {"balance_start": 0, "balance_end": 0, "change": 0, "income": 0, "expense": 0,
            "net": 0, "transfers": 0, "untracked": 0, "play_h": 0.0, "per_hour": None,
            "ah_min": 0.0, "mail_min": 0.0, "ah_min_observed": 0.0,
            "ah_min_estimated": 0.0, "ah_unknown_closes": 0, "mail_min_observed": 0.0,
            "mail_min_estimated": 0.0, "mail_unknown_closes": 0, "characters": 0, "rows": 0, "best": None, "worst": None}


def balance_series(by_char: dict[str, list[dict]], selected: list[str], edges: list[int],
                   start: int, end: int, size: str) -> list[tuple[str, list[tuple[int, float]]]]:
    """The gold of each character at the end of every bucket and their total.
    Before its first row a character counts with the gold of that row before
    it changed (it had that gold, the addon was not running yet)."""
    if not edges:
        return []
    ends = [min(next_bucket(e, size) - 1, end) for e in edges]
    lines: dict[str, list[tuple[int, float]]] = {}
    total = [0.0] * len(ends)
    for char in selected:
        rows = by_char.get(char) or []
        if not rows:
            continue
        first = rows[0]["balance"] - rows[0]["amount"]
        pts = []
        i = 0
        value = first
        for k, t in enumerate(ends):
            while i < len(rows) and rows[i]["at"] <= t:
                value = rows[i]["balance"]
                i += 1
            pts.append((edges[k], float(value)))
            total[k] += value
        lines[char] = pts
    out: list[tuple[str, list[tuple[int, float]]]] = []
    if len(lines) > 1:
        out.append(("Total", [(edges[k], total[k]) for k in range(len(ends))]))
    ranked = sorted(lines, key=lambda c: -lines[c][-1][1])
    for char in ranked[:MAX_LINES]:
        out.append((char, lines[char]))
    return out


def status_line(new_rows: int, gold: dict | None) -> str:
    if not isinstance(gold, dict) or not isinstance(gold.get("chars"), dict):
        return ""
    return f"gold ledger of {len(gold['chars'])} character(s), {new_rows} new gold change(s)"
