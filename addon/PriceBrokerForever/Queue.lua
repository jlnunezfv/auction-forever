-- Price Broker Forever: the sell queue (2.0.0).
--
-- The app sends a sell queue with the prices (PriceBrokerForever_AppData.
-- sellQueue: market, itemID, suffix, units, price, added, name, in order).
-- The Price Broker tab lists it first and, after each Post, opens the next
-- item by itself. Without a queue the tab lists first the items of your bags
-- with the most gold expected.
--
-- An entry is done once this addon posted its units after the app added it
-- (the post log, PriceBrokerForeverDB.postLog): nothing else is stored, and
-- the app drops it from the queue at its next export (sellqueue.py).
local _, ns = ...

local Queue = {}
ns.Queue = Queue

-- Items listed first when the app sent no queue.
Queue.FALLBACK = 5

-- The app's queue for a market (default: the one in use), in order, without
-- the entries already posted.
function Queue.AppEntries(market)
    local app = ns.Data:App()
    market = market or ns.Data:CurrentMarket()
    local out = {}
    for _, e in ipairs(app and app.sellQueue or {}) do
        if e.market == market and not Queue.IsDone(e) then
            out[#out + 1] = e
        end
    end
    return out
end

-- Units of the entry's item posted with this addon since the app added it.
function Queue.Posted(e, log)
    local n = 0
    local suffix = e.suffix or ""
    for _, p in ipairs(log or (ns.db and ns.db.postLog) or {}) do
        if p.itemID == e.itemID and (p.suffix or "") == suffix and (p.at or 0) >= (e.added or 0)
            and p.status == "posted" and (not p.market or not e.market or p.market == e.market) then
            n = n + (p.quantity or 0)
        end
    end
    return n
end

-- Posted all its units (an entry without units: posted any).
function Queue.IsDone(e, log)
    local posted = Queue.Posted(e, log)
    return posted > 0 and (not e.units or posted >= e.units)
end

-- Units still to post of an entry (nil = all you hold).
function Queue.UnitsLeft(e)
    if not e.units then
        return nil
    end
    return math.max(0, e.units - Queue.Posted(e))
end

-- Gold expected from selling all of a bag item at the app's price.
function Queue.ExpectedGold(item, settings)
    local price = ns.Data.AppPrice(item.entry, (settings or ns.settings).sellWithin)
    return price and price * (item.count or 1) or 0
end

-- The queue rows of the sell tab, in order: { item = bag item or nil, entry =
-- queue entry or nil, step = 1, 2... }. fromApp tells whether it is the
-- app's queue (true) or the best items of your bags (false).
function Queue.Build(items, market, settings, timingHours, now)
    settings = settings or ns.settings
    local rows = {}
    local byKey = {}
    for _, item in ipairs(items or {}) do
        byKey[ns.ItemKeyString(item.itemID, item.suffix)] = item
    end
    local entries = Queue.AppEntries(market)
    if #entries > 0 then
        for i, e in ipairs(entries) do
            rows[#rows + 1] = { step = i, entry = e, item = byKey[ns.ItemKeyString(e.itemID, e.suffix)] }
        end
        return rows, true
    end
    -- No queue from the app: the items with the most gold expected that the
    -- app does not say to wait for.
    local best = {}
    for _, item in ipairs(items or {}) do
        local gold = Queue.ExpectedGold(item, settings)
        local advice = item.entry and ns.Data.Timing(item.entry, timingHours, now)
        if gold > 0 and not (advice and advice.tone == "wait") then
            best[#best + 1] = { item = item, gold = gold }
        end
    end
    table.sort(best, function(a, b)
        if a.gold ~= b.gold then
            return a.gold > b.gold
        end
        return a.item.key < b.item.key
    end)
    for i = 1, math.min(Queue.FALLBACK, #best) do
        rows[#rows + 1] = { step = i, item = best[i].item, gold = best[i].gold }
    end
    return rows, false
end

-- The next row to open after `postedKey` was posted: the first row after it
-- that is in your bags, else the first one before it; nil when none is left.
function Queue.Next(rows, postedKey)
    local at = 0
    for i, r in ipairs(rows) do
        if r.item and r.item.key == postedKey then
            at = i
        end
    end
    for i = at + 1, #rows do
        if rows[i].item and rows[i].item.key ~= postedKey then
            return rows[i]
        end
    end
    for i = 1, at - 1 do
        if rows[i].item and rows[i].item.key ~= postedKey then
            return rows[i]
        end
    end
    return nil
end

-- One sentence for /pbf.
function Queue.Report()
    local entries = Queue.AppEntries()
    local app = ns.Data:App()
    local all = #(app and app.sellQueue or {})
    if all == 0 then
        return "Sell queue: empty (add items with Add to sell queue in the app, then /reload). The Price Broker tab lists first the items with the most gold expected."
    end
    return string.format("Sell queue: %d item(s) to post in %s (%d in every market, posted ones left out).",
        #entries, ns.Data.MarketName((ns.Data:CurrentMarket())), all)
end
