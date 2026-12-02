"""Posting assistant: what price to ask so a stack sells within a given time.

Buyers take the cheapest units first, so a stack posted at price p is bought
once every unit listed below p has been bought, then the stack itself. With
`velocity` units bought per hour, it sells within H hours when

    units listed below p + quantity <= velocity x H.

The assistant picks the highest such price, one copper below an existing
price level (to be the cheapest at that level), never above the item's max
price when one is known, and warns when it falls below the usual minimum.
"""

from __future__ import annotations

from dataclasses import dataclass

HORIZONS = (1, 2, 8, 24, 48)


@dataclass
class Suggestion:
    price: int | None          # copper per unit, None if nothing can be said
    ahead: int                 # units listed cheaper than that price
    hours: float | None        # expected hours until the whole stack is bought
    notes: list[str]


def units_below(book: list[tuple[int, int]], price: int) -> int:
    """Units in the book listed strictly cheaper than `price`."""
    return sum(q for p, q in book if p is not None and p < price)


def suggest_price(book: list[tuple[int, int]], quantity: int, velocity: float | None,
                  hours: float, max_price: int | None = None,
                  floor_price: int | None = None) -> Suggestion:
    """book: (unit price, quantity) of every auction listed now."""
    book = [(p, q) for p, q in book if p is not None and q > 0]
    levels = sorted({p for p, _q in book})
    notes: list[str] = []
    quantity = max(1, int(quantity))

    def expected(price: int) -> float | None:
        return (units_below(book, price) + quantity) / velocity if velocity else None

    candidates = [p - 1 for p in levels if p > 1]
    if max_price:
        candidates.append(max_price)
    if not candidates:
        return Suggestion(None, 0, None, ["Nothing is listed and there are no selling"
                                          " statistics for this item yet."])
    if max_price:
        candidates = [p for p in candidates if p <= max_price] or [min(candidates)]
    if not velocity:
        price = levels[0] - 1 if levels and levels[0] > 1 else max_price
        notes.append("No sales seen yet, so the time to sell is unknown: the suggestion"
                     " undercuts the cheapest auction.")
        return Suggestion(price, units_below(book, price), None, notes)

    capacity = velocity * hours
    fitting = [p for p in candidates if units_below(book, p) + quantity <= capacity]
    if fitting:
        price = max(fitting)
    else:
        price = min(candidates)
        notes.append(f"More units than the about {capacity:,.0f} expected to be bought in"
                     f" {hours:g} h: even as the cheapest it takes longer.")
    if floor_price and price < floor_price:
        notes.append("This is below the usual minimum price: waiting or posting fewer"
                     " units may pay more.")
    return Suggestion(price, units_below(book, price), expected(price), notes)
