"""The wall rule for materials (Formulas & methodology, section 22).

Settings only: Price Broker Forever applies the rule in the game, on the
live order book it reads when you select a commodity (Data.WallPrice). The
app exports these values with Data.lua (broker_export.wall_settings) and the
two numbers per item the rule needs: the P75 of its sales (field p75) and
the units bought in a usual day (d24).

The rule: among the first LEVELS price levels of the other sellers, the one
with the most units is the wall. When the units of the levels below it are at
most GUARD of a usual day of sales (they will be bought soon), post just
under the wall instead of just under the cheapest auction; never above the
P75 of the sales (or the cheapest auction when that is dearer). Back-test on
your house: +3.5 % gold per unit (median of 211 items, better on 93 % of
them), still sold within 8 h 97 % of the time against 99 % for the cheapest
- 1c.
"""

ENABLED = True       # Price Broker: post under the wall instead of the cheapest
LEVELS = 10          # price levels looked at
GUARD = 0.25         # units below the wall at most this share of a usual day of sales
CAP_P75 = True       # never above the P75 of the sales (or the cheapest when dearer)
BATCH = True         # say when the quantity is more than the market buys in the listing time
DURATION = True      # Duration Auto: the shortest listing time that covers the expected wait
COVER = 1.5          # ... times the expected time to sell
