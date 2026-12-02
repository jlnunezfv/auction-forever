"""Item suffixes ("of the Bear", "of the Eagle", ...) of WoW: Forever.

In WoW: Forever an item's random suffix comes as a bonus ID in the auction's
`item.bonus_lists`. The Battle.net API has no endpoint that turns a bonus ID
into its name, so the names of the known suffix bonus IDs are listed here.
Bonus IDs that are not in this list are still stored (auctions.bonus_lists)
and shown as numbers, so nothing is lost; add them here when they are known.
"""

from __future__ import annotations

import json

# Bonus ID -> suffix name (English, as in the game).
BONUS_SUFFIXES: dict[int, str] = {
    12688: "of Intellect",
    12689: "of Spirit",
    12690: "of Stamina",
    12691: "of the Owl",
    12718: "of the Eagle",
    12719: "of the Whale",
    12721: "of the Monkey",
    12722: "of the Bear",
    12723: "of the Gorilla",
    12724: "of the Falcon",
    12725: "of the Boar",
    12726: "of the Wolf",
    12727: "of the Tiger",
    12728: "of Agility",
    12729: "of Intellect",
    12730: "of Spirit",
    12731: "of Stamina",
    12732: "of Strength",
    12733: "of Power",
    12734: "of Magic",
    12735: "of Healing",
    12736: "of Defense",
    12737: "of Regeneration",
    12738: "of Concentration",
    12739: "of Eluding",
    12740: "of Arcane Protection",
    12741: "of Fire Protection",
    12742: "of Frost Protection",
    12743: "of Nature Protection",
    12744: "of Shadow Protection",
    12745: "of the Sorcerer",
    12746: "of the Elder",
    12747: "of the Channeler",
    12748: "of the Physician",
    12749: "of the Prophet",
    12750: "of the Hierophant",
    12751: "of the Bandit",
    12752: "of the Beast",
    12753: "of the Champion",
    12754: "of the Defender",
    12755: "of the Knight",
    12756: "of Arcane Wrath",
    12757: "of Fiery Wrath",
    12758: "of Frozen Wrath",
    12759: "of Holy Wrath",
    12760: "of Nature's Wrath",
    12761: "of Shadow Wrath",
    12963: "of Arcane Resistance",
    12986: "of Frost Resistance",
    12987: "of Nature Resistance",
    12988: "of Shadow Resistance",
    12989: "of Fire Resistance",
}


def bonus_ids(auction: dict) -> list[int]:
    item = auction.get("item")
    if not isinstance(item, dict):
        return []
    out = []
    for value in item.get("bonus_lists") or ():
        try:
            out.append(int(value))
        except (TypeError, ValueError):
            pass
    return out


def suffix_of(auction: dict) -> str:
    """The suffix name of an auction's item, or "" when it has none.

    Uses the suffix bonus ID; for items that carry an old-style random
    property id (`item.rand`) instead, that id is shown.
    """
    for bonus in bonus_ids(auction):
        name = BONUS_SUFFIXES.get(bonus)
        if name:
            return name
    item = auction.get("item") or {}
    rand = item.get("rand") if isinstance(item, dict) else None
    if rand:
        return f"(random property {rand})"
    return ""


def modifiers_text(auction: dict) -> str | None:
    """The item's modifiers (and other extra fields) as compact JSON, or None."""
    item = auction.get("item")
    if not isinstance(item, dict):
        return None
    extra = {k: v for k, v in item.items() if k not in ("id", "bonus_lists")}
    return json.dumps(extra, separators=(",", ":"), sort_keys=True) if extra else None


def full_name(name: str | None, suffix: str | None) -> str:
    """'Bandit's Cloak' + 'of the Monkey' -> "Bandit's Cloak of the Monkey"."""
    return f"{name} {suffix}".strip() if suffix else (name or "")
