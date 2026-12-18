-- Price Broker Forever: diagnostics (Phase 0 roadmap PR 3, "Minimum Viable
-- Diagnostics"). Everything here only READS: it never calls a function of
-- the game that posts, buys, bids or cancels, so it cannot change what
-- happens at the auction house (the addon's tests check this).
--
--   /pbf diag          versions, the app's data file (age, format, counts),
--                      market, settings, what is pending (search, post, buy)
--                      and the size of every log against its cap.
--   /pbf diag post     a dry run of the Post button: exactly what it would
--                      send for the item selected in the Price Broker tab
--                      (bag slot, link, quantity, price, duration, deposit),
--                      without sending anything.
--   /pbf trace on|off  records every auction house event (with its values and
--                      GetTime()) and every call to a posting/buying function
--                      of the game, whoever makes it, in a ring of
--                      Diag.MAX_EVENTS rows (PriceBrokerForeverDB.eventTrace).
--                      Off by default; the setting is kept across /reload.
--   /pbf events        the last rows of that ring.
local _, ns = ...

local Diag = {}
ns.Diag = Diag

Diag.MAX_EVENTS = 300  -- rows of PriceBrokerForeverDB.eventTrace
Diag.MAX_ARGS = 8      -- values kept per event

-- Auction house events recorded while the trace is on.
Diag.EVENTS = {
    "AUCTION_HOUSE_SHOW", "AUCTION_HOUSE_CLOSED", "AUCTION_HOUSE_THROTTLED_SYSTEM_READY",
    "AUCTION_HOUSE_THROTTLED_MESSAGE_SENT", "AUCTION_HOUSE_THROTTLED_MESSAGE_RESPONSE_RECEIVED",
    "AUCTION_HOUSE_THROTTLED_MESSAGE_DROPPED", "AUCTION_HOUSE_THROTTLED_MESSAGE_QUEUED",
    "AUCTION_HOUSE_SHOW_ERROR", "AUCTION_HOUSE_SHOW_NOTIFICATION",
    "AUCTION_HOUSE_SHOW_FORMATTED_NOTIFICATION", "AUCTION_HOUSE_AUCTION_CREATED",
    "AUCTION_HOUSE_PURCHASE_COMPLETED", "AUCTION_CANCELED", "AUCTION_HOUSE_AUCTIONS_EXPIRED",
    "COMMODITY_PRICE_UPDATED", "COMMODITY_PRICE_UNAVAILABLE", "COMMODITY_PURCHASE_SUCCEEDED",
    "COMMODITY_PURCHASE_FAILED", "COMMODITY_SEARCH_RESULTS_UPDATED", "ITEM_SEARCH_RESULTS_UPDATED",
    "AUCTION_HOUSE_BROWSE_RESULTS_UPDATED", "AUCTION_HOUSE_BROWSE_FAILURE", "OWNED_AUCTIONS_UPDATED",
    -- The game's own warning before a post (S-12, S-14). Registered with
    -- pcall: a client without it simply never sends it.
    "AUCTION_HOUSE_POST_WARNING",
}

-- Functions of the game that post, buy, bid or cancel. The trace records
-- every call to them (hooksecurefunc: it only watches, it never blocks).
Diag.CALLS = {
    "PostItem", "PostCommodity", "ConfirmPostItem", "ConfirmPostCommodity",
    "StartCommoditiesPurchase", "ConfirmCommoditiesPurchase", "CancelCommoditiesPurchase",
    "PlaceBid", "CancelAuction",
}

-- A value as the trace keeps it: strings, numbers, booleans and nil as they
-- are; an ItemLocation of a bag slot as "bag B slot S" (PostItem and
-- PostCommodity get one); any other table, function or object only as its
-- type. Nothing else of a game object is read.
local function Short(v)
    local kind = type(v)
    if kind == "string" or kind == "number" or kind == "boolean" or kind == "nil" then
        return v
    end
    if kind == "table" and type(v.IsBagAndSlot) == "function" and type(v.GetBagAndSlot) == "function" then
        local ok, isBag = pcall(v.IsBagAndSlot, v)
        if ok and isBag then
            local fine, bag, slot = pcall(v.GetBagAndSlot, v)
            if fine and type(bag) == "number" and type(slot) == "number" then
                return string.format("bag %d slot %d", bag, slot)
            end
        end
        return "<item location>"
    end
    return "<" .. kind .. ">"
end

function Diag.On()
    return ns.db ~= nil and ns.db.settings ~= nil and ns.db.settings.eventTrace == true
end

-- One row of the ring: { at, t, ev, a = { values } }.
function Diag.Record(ev, ...)
    local db = ns.db
    if not db then
        return
    end
    db.eventTrace = db.eventTrace or {}
    local log = db.eventTrace
    local n = math.min(select("#", ...), Diag.MAX_ARGS)
    local args = {}
    for i = 1, n do
        args[i] = Short((select(i, ...)))
    end
    log[#log + 1] = { at = time(), t = GetTime and GetTime() or nil, ev = ev, a = args, n = n }
    while #log > Diag.MAX_EVENTS do
        table.remove(log, 1)
    end
end

function Diag.SetTrace(on)
    ns.db.settings.eventTrace = on and true or nil
    Diag.Record(on and "trace on" or "trace off")
end

local hooked = false
function Diag.Hook()
    if hooked then
        return
    end
    hooked = true
    for _, ev in ipairs(Diag.EVENTS) do
        ns.RegisterEvent(ev, function(event, ...)
            if Diag.On() then
                Diag.Record(event, ...)
            end
        end)
    end
    if hooksecurefunc and C_AuctionHouse then
        for _, name in ipairs(Diag.CALLS) do
            if type(C_AuctionHouse[name]) == "function" then
                hooksecurefunc(C_AuctionHouse, name, function(...)
                    if Diag.On() then
                        Diag.Record("call " .. name, ...)
                    end
                end)
            end
        end
    end
end

local function Count(t)
    local n = 0
    for _ in pairs(t or {}) do
        n = n + 1
    end
    return n
end

local function Cap(name, rows, cap)
    local n = #(rows or {})
    local text = string.format("%s %d/%d", name, n, cap)
    return n >= cap and ("|cffff8040" .. text .. " (full: oldest rows are dropped)|r") or text
end

-- The lines of /pbf diag.
function Diag.Lines()
    local lines = {}
    local db = ns.db or {}
    local GetMetadata = (C_AddOns and C_AddOns.GetAddOnMetadata) or GetAddOnMetadata
    local dataVersion = GetMetadata and GetMetadata("PriceBrokerForever_Data", "Version") or nil
    lines[#lines + 1] = string.format("Versions: Price Broker Forever %s (build %s), saved data layout %s, data addon %s,"
        .. " data format read up to %s.", ns.VERSION, ns.BUILD, tostring(db.version or ns.DB_VERSION),
        tostring(dataVersion or "missing"), tostring(ns.Data.FORMAT_VERSION))
    local app = ns.Data:App()
    local problem = ns.Data:Problem()
    if not app then
        lines[#lines + 1] = "|cffff6060App data: " .. (problem or "missing") .. "|r"
    else
        local items, variants = 0, 0
        for _, m in pairs(app.markets) do
            items = items + Count(m.items)
            for _, v in pairs(m.variants or {}) do
                variants = variants + Count(v)
            end
        end
        lines[#lines + 1] = string.format("App data: format %s, written %s (%s ago), %d market(s), %d items"
            .. " + %d suffix variants, buy list %d, sell queue %d, craft vendor %d.%s",
            tostring(app.formatVersion), date("%Y-%m-%d %H:%M", app.generatedAt or 0),
            ns.FormatAge(time() - (app.generatedAt or 0)), Count(app.markets), items, variants,
            #(app.shopping or {}), #(app.sellQueue or {}), #(app.craftVendor or {}),
            problem and (" |cffff6060" .. problem .. "|r") or "")
    end
    local market, how = ns.Data:CurrentMarket()
    lines[#lines + 1] = string.format("Market: %s (%s). Realm: %s. Auction house %s.",
        ns.Data.MarketName(market), how == "manual" and "chosen by you" or "automatic",
        tostring(GetRealmName and GetRealmName() or "?"), ns.ahOpen and "open" or "closed")
    lines[#lines + 1] = "Settings: " .. ns.SettingsSummary() .. "."
    local s = ns.Search and ns.Search.current
    local b = ns.Buy and ns.Buy.current
    lines[#lines + 1] = string.format("Searches: sell tab %s; buy tab %s.",
        s and string.format("%s (%s)", tostring(s.state), s.item and tostring(s.item.name) or "?") or "none",
        b and string.format("%s (%s)", tostring(b.state), ns.Buy.Name(b.entry)) or "none")
    local post = ns.Post and ns.Post.pending
    lines[#lines + 1] = "Post waiting for the game's dialog: " .. (post and string.format("%d x %s at %s (since %ds)",
        post.quantity or 0, post.item and tostring(post.item.name) or "?", ns.MoneyText(post.unitPrice or 0),
        time() - (post.at or time())) or "none") .. "."
    local buy, open = ns.Buy and ns.Buy.pending, ns.Buy and ns.Buy.OpenPurchase()
    lines[#lines + 1] = string.format("Buy: quote %s; purchase open %s.",
        buy and string.format("%d x %s, %s", buy.quantity or 0, ns.Buy.Name(buy.entry), tostring(buy.state)) or "none",
        open and string.format("%d x %s (%s)", open.quantity or 0, tostring(open.name),
            open.unknown and ("UNKNOWN: " .. open.unknown) or "waiting for the game") or "none")
    lines[#lines + 1] = "Logs: " .. table.concat({
        Cap("posts", db.postLog, ns.MAX_LOG),
        Cap("purchases", db.buyLog, ns.Buy.MAX_LOG),
        Cap("buy trace", db.buyTrace, ns.Buy.MAX_TRACE),
        Cap("event trace", db.eventTrace, Diag.MAX_EVENTS),
        string.format("unit counters %d", Count(db.buyCount)),
        string.format("last prices %d", Count(db.lastPrices)),
    }, ", ") .. ". Event trace " .. (Diag.On() and "ON" or "off") .. " (/pbf trace on|off)."
    if ns.Journal then   -- PR 6: the decision journal (never blocks a post)
        for _, line in ipairs(ns.Journal.StatusLines()) do
            lines[#lines + 1] = line
        end
    end
    return lines
end

-- What the Post button would send now (/pbf diag post), or nil and why.
-- The same checks as Post:Post (ns.Post.Plan), nothing is sent.
function Diag.PostPlan()
    local ui = ns.UI
    local item = ui and ui.selected
    if not item then
        return nil, "Select an item in the Price Broker tab first."
    end
    local d = ui.d or {}
    local quantity = tonumber(d.qty and d.qty:GetText() or "")
    local price = d.money and d.money:Get() or nil
    -- The duration Post would use: the one chosen for this post in the Sell
    -- tab, else the Settings one (found by 10G.2-F1: the dry run ignored the
    -- per-post choice).
    local duration = ui.PostDurationIndex and ui:PostDurationIndex(item)
        or ns.Data.DurationIndex(ns.settings, item.entry)
    local p, why = ns.Post.Plan(item, quantity, price, duration)
    if not p then
        return nil, why
    end
    return p
end

function Diag.PostLines()
    local p, why = Diag.PostPlan()
    if not p then
        return { "Post dry run: nothing would be sent: " .. why }
    end
    local loc = p.location
    local bag, slot = loc and loc.bagID, loc and loc.slotIndex
    if loc and loc.GetBagAndSlot then
        bag, slot = loc:GetBagAndSlot()
    end
    local hours = ({ 2, 8, 24 })[p.duration or 0]
    return {
        string.format("Post dry run (nothing sent): %s %s from bag %s slot %s.",
            p.isCommodity and "PostCommodity" or "PostItem", tostring(p.item.link or p.item.name),
            tostring(bag), tostring(slot)),
        string.format("  %d x %s each = %s, duration index %s (%s h), deposit %s.",
            p.quantity, ns.MoneyText(p.unitPrice), ns.MoneyText(p.unitPrice * p.quantity),
            tostring(p.duration), tostring(hours or "?"),
            p.deposit and ns.MoneyText(p.deposit) or "unknown"),
    }
end

function Diag.EventLines(n)
    local log = ns.db and ns.db.eventTrace or {}
    local lines = { string.format("Event trace: %d rows (newest last), recording %s.", #log, Diag.On() and "ON" or "off") }
    for i = math.max(1, #log - (n or 10) + 1), #log do
        local r = log[i]
        local values = {}
        for k = 1, r.n or #(r.a or {}) do
            values[#values + 1] = tostring(r.a and r.a[k])
        end
        lines[#lines + 1] = string.format("%s %.3f %s %s", date("%H:%M:%S", r.at or 0), r.t or 0, r.ev or "?",
            table.concat(values, ", "))
    end
    return lines
end

ns.On("DB_READY", Diag.Hook)
