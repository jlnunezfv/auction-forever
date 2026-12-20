"""The lock on automatic flips (report 45 §18, product owner decision of 20-12).

Automatic flips are flips the app finds by itself and sends to the Buy tab of
Price Broker Forever (source "flip", buylist.plan). They stay LOCKED until the
protections of phase 2 (B2a: per-intent counters, exclusions and cumulative
spend; B2b: committed capital) are implemented, merged, verified and
accepted, and the product owner decides to lift the lock. Merging B2 does not
lift it.

This is the one place that decides it, on purpose not a setting:

* LOCKED is a constant of the code. No setting (Simple or Advanced), imported
  or old configuration, config.json edit, preset, background or headless run
  can change it. Lifting it is a code change with its own review.
* The setting "Send clear flips to the Buy tab by themselves" and its budget
  and age settings are kept (and keep their stored values) but have no effect
  while LOCKED; Settings shows the option disabled with LOCKED_TEXT.
* buylist.plan, the only producer of automatic entries for Data.lua (manual
  and automatic exports, the Send to addon button and the background sync
  all call it), sends none while LOCKED: each candidate is held back with
  LOCKED_REASON, so "Prepared for addon" still shows what would have gone.
* Data.lua says so (autoFlip.locked); Price Broker Forever has its own lock
  (Buy.AUTO_FLIPS_LOCKED) that refuses Ask price and Confirm for automatic
  entries of an older Data.lua still loaded, and a Data.lua cannot unlock it.

Not affected: Flips as an analysis page, your own buy list entries (also the
flips you accept yourself from Buy, Flips), crafting materials, the manual
budget picker and the watchlist.
"""

from __future__ import annotations

LOCKED = True

LOCKED_REASON = ("Automatic flips are locked (product owner decision, report 45): none is sent"
                 " until the phase 2 protections are accepted. Add it yourself from Buy, Flips"
                 " if you want it")

LOCKED_TEXT = ("Locked for now: no automatic flip is sent to the game, whatever this setting"
               " says, until the phase 2 protections (counters per intent, total spend and"
               " capital committed) are built and accepted, and the product owner lifts the"
               " lock. Your value is kept. Flips, your own buy list, the flips you add"
               " yourself, crafting materials and the budget picker work as before.")


def allowed(setting_on: bool) -> bool:
    """Whether automatic flips may be sent: the setting on AND not locked."""
    return bool(setting_on) and not LOCKED
