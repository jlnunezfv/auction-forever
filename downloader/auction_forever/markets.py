"""Markets: every auction house of the same server type and faction, as one.

The app analyses and shows markets, never single houses: "PvE Horde" is
the Horde auction house of the PvE realms. The API lists several houses per
faction under every ruleset, so once your own house of a faction is known
from the in-game scans (homehouse.py) only that one is in your market and
the others of the faction are "Other" (other servers you cannot see). Single houses only
appear where the data is managed (Downloads, Database management, the raw
auctions of a scan).

A market key is "<server type>_<faction>", e.g. "pve_horde" or
"rp_pvp_neutral". The server type is the ruleset of the house (pve, pvp, rp,
rp_pvp or other) and the faction is alliance, horde or neutral (the
Blackwater / goblin houses).
"""

from __future__ import annotations

SERVER_TYPES = ("pve", "pvp", "rp", "rp_pvp", "other")
FACTIONS = ("alliance", "horde", "neutral")
TYPE_NAMES = {"pve": "PvE", "pvp": "PvP", "rp": "RP", "rp_pvp": "RP-PvP", "other": "Other"}
FACTION_NAMES = {"alliance": "Alliance", "horde": "Horde", "neutral": "Neutral"}
DEFAULT_TYPE = "pve"
DEFAULT_MARKET = "pve_horde"

# The market of a house row aliased h (houses table).
MARKET_SQL = ("COALESCE(h.server_type, 'pve') || '_' || COALESCE(NULLIF(h.faction, ''),"
              " 'neutral')")


def key(server_type: str | None, faction: str | None) -> str:
    return f"{server_type or DEFAULT_TYPE}_{faction or 'neutral'}"


def split(market: str) -> tuple[str, str]:
    """'rp_pvp_horde' -> ('rp_pvp', 'horde')."""
    server_type, _, faction = (market or "").rpartition("_")
    if faction not in FACTIONS:
        return DEFAULT_TYPE, "neutral"
    return server_type or DEFAULT_TYPE, faction


def faction_of(market: str) -> str:
    return split(market)[1]


def is_market(scope: str) -> bool:
    server_type, _, faction = (scope or "").rpartition("_")
    return faction in FACTIONS and server_type in SERVER_TYPES


def name(market: str) -> str:
    """'pve_horde' -> 'PvE Horde'."""
    server_type, faction = split(market)
    return f"{TYPE_NAMES.get(server_type, server_type)} {FACTION_NAMES[faction]}"


def long_name(market: str) -> str:
    """'pve_horde' -> 'PvE Horde auction house'."""
    return f"{name(market)} auction house"


def server_type_of(rulesets) -> str:
    """The server type of a house from the rulesets that list it (the first
    known one)."""
    for r in rulesets or ():
        if r in SERVER_TYPES:
            return r
    return DEFAULT_TYPE


def order(market: str) -> tuple:
    server_type, faction = split(market)
    return (SERVER_TYPES.index(server_type) if server_type in SERVER_TYPES else 99,
            FACTIONS.index(faction))
