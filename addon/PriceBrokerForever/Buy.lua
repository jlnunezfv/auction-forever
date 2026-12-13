-- Price Broker Forever: the "Broker Buy" tab, the buy list of the Auction
-- Forever app (flips and the items you added in the app).
--
--   +------------------+---------------------------------------------+
--   | the buy list of  | the selected item: most to pay, resale,     |
--   | this market      | units listed at or under the most to pay,   |
--   |                  | Buy (quote) -> Confirm (the real price)     |
--   +------------------+---------------------------------------------+
--
-- Buying is in two clicks. Commodities (stackable goods): "Buy" asks the
-- game for the price of the units (StartCommoditiesPurchase), "Confirm" buys
-- them only when the price the game quotes is at most the price limit. Other
-- items (gear, recipes...): "Buy" picks the cheapest listing at or under the
-- limit and "Confirm" buys it out (PlaceBid with its buyout). Purchases are
-- logged in PriceBrokerForeverDB.buyLog for the app (cost of your holdings,
-- profit).
--
-- Finding the listings: first a search by item ID; when that finds nothing
-- (random-suffix gear has other item keys) the item is looked up by name and
-- each variant listed is searched. Every step has a time limit, so the tab
-- never stays on "Searching..." : it says "not listed" or "no answer".
local _, ns = ...

local Buy = {}
ns.Buy = Buy

Buy.DISPLAY_MODE = {}
Buy.MAX_LOG = 500
Buy.MAX_KEYS = 12    -- variants of an item searched after a search by name
-- Sections of the list, in order, by the source of the entry.
Buy.SECTIONS = { "Your buy list", "Craft materials", "Flips found by the app" }
Buy.SECTION_ORDER = { list = 1, craft = 2, flip = 3 }
Buy.SOURCE_TEXT = { list = "you added it to the buy list", craft = "craft material",
                    flip = "flip found by the app" }
Buy.current = nil    -- { entry, itemKey, state, isCommodity, auctions }
Buy.seen = setmetatable({}, { __mode = "k" })  -- entry -> what its last search found (Buy.TryResult)
Buy.pending = nil    -- { entry, quantity, unitPrice, total, state }: the quote on screen
Buy.inflight = nil   -- the purchase confirmed and sent, until it is resolved (see Confirm)
Buy.INFLIGHT_WAIT = 60  -- seconds to wait for the game's answer before the outcome is UNKNOWN
Buy.COUNT_KEEP_DAYS = 30  -- unit counters of entries gone from the list are dropped after this
Buy.QUOTE_MAX_AGE = 30  -- seconds a commodity quote may be confirmed after it arrived
Buy.MAX_TRACE = 300     -- entries of the buy trace (PriceBrokerForeverDB.buyTrace)

-- The buy trace (2.4.1, Phase 0 PR 2): every step of a purchase and every
-- refusal of a guard, in the order the game answered, so a manual test can be
-- checked afterwards (/pbf trace; /pbf mark <test> writes a marker). Read only:
-- it never changes what is bought.
function Buy.Trace(ev, fields)
    local db = ns.db
    if not db then
        return
    end
    db.buyTrace = db.buyTrace or {}
    local log = db.buyTrace
    local row = { at = time(), t = GetTime and GetTime() or nil, ev = ev }
    for k, v in pairs(fields or {}) do
        row[k] = v
    end
    log[#log + 1] = row
    while #log > Buy.MAX_TRACE do
        table.remove(log, 1)
    end
end

local function TraceOf(p, extra)
    local row = { item = p.entry and p.entry.itemID, source = p.entry and p.entry.source,
                  qty = p.quantity, unit = p.unitPrice, total = p.total,
                  limit = p.entry and p.entry.maxPrice }
    for k, v in pairs(extra or {}) do
        row[k] = v
    end
    return row
end

-- Item names ------------------------------------------------------------------------

local pendingNames = {}     -- item IDs whose name the game is still loading
local namesQueued = false

-- The name to show: the app's, else the game's (GetItemInfo), else
-- "Item <id>" while the game loads it (the list is drawn again when it has).
function Buy.Name(e)
    if e.name and e.name ~= "" then
        return e.name
    end
    local getInfo = (C_Item and C_Item.GetItemInfo) or GetItemInfo
    local name = getInfo and getInfo(e.itemID) or nil
    if name and name ~= "" then
        e.name = name
        return name
    end
    if not pendingNames[e.itemID] then
        pendingNames[e.itemID] = true
        if C_Item and C_Item.RequestLoadItemDataByID then
            C_Item.RequestLoadItemDataByID(e.itemID)
        end
    end
    return "Item " .. e.itemID
end

ns.RegisterEvent("GET_ITEM_INFO_RECEIVED", function(_, itemID)
    if not (itemID and pendingNames[itemID]) then
        return
    end
    pendingNames[itemID] = nil
    if namesQueued then
        return
    end
    namesQueued = true
    C_Timer.After(0.2, function()   -- many names arrive together: draw once
        namesQueued = false
        ns.Fire("BUY_UPDATED")
    end)
end)

-- Whether an entry is for the character you play: craft materials can be
-- sent to some characters only (e.chars = { "Name-Realm", ... }; none = all).
function Buy.ForMe(e, key)
    if type(e.chars) ~= "table" or #e.chars == 0 then
        return true
    end
    key = key or (ns.Inventory and ns.Inventory.CharKey()) or "?"
    local name = key:match("^([^-]+)") or key
    for _, c in ipairs(e.chars) do
        if c == key or c == name then
            return true
        end
    end
    return false
end

-- The craft materials of the market that the app sent to other characters.
function Buy.ForOthers(market)
    local app = ns.Data:App()
    local n = 0
    market = market or ns.Data:CurrentMarket()
    for _, e in ipairs(app and app.shopping or {}) do
        if e.market == market and not Buy.ForMe(e) then
            n = n + 1
        end
    end
    return n
end

-- The buy list for a market (default: the one in use), for the character you play.
function Buy.List(market)
    local app = ns.Data:App()
    local out = {}
    market = market or ns.Data:CurrentMarket()
    for _, e in ipairs(app and app.shopping or {}) do
        if e.market == market and Buy.ForMe(e) then
            out[#out + 1] = e
        end
    end
    local order = Buy.SECTION_ORDER
    table.sort(out, function(a, b)
        local sa, sb = order[a.source] or 1, order[b.source] or 1
        if sa ~= sb then
            return sa < sb
        end
        return Buy.Name(a) < Buy.Name(b)
    end)
    return out
end

-- The rows of the list: the entries of Buy.List under a header per section
-- ({ header = true, text, count }), so what you added yourself and what the
-- app found are never mixed up.
function Buy.Rows(market)
    local rows, last = {}, nil
    for _, e in ipairs(Buy.List(market)) do
        local section = Buy.SECTION_ORDER[e.source] or 1
        if section ~= last then
            last = section
            rows[#rows + 1] = { header = true, text = Buy.SECTIONS[section], count = 0 }
        end
        rows[#rows + 1] = e
    end
    local header
    for _, r in ipairs(rows) do
        if r.header then
            header = r
        else
            header.count = header.count + 1
        end
    end
    return rows
end

-- What the app knows about a buy list entry, as the blocks of the info card
-- (Card.lua): the market now (cheapest listing, units listed), the usual
-- prices on a bar from floor to max with your limit on it, how fast it
-- sells, and the entry's own limits and profit. `now` is the time (for the
-- tests).
function Buy.InfoBlocks(e, now)
    now = now or time()
    local money = ns.MoneyString
    local Card = ns.Card
    local app = ns.Data:App()
    local entry = ns.Data:Entry(e.itemID, e.suffix or "", e.market)
    local blocks = {}
    local age = app and app.generatedAt and ns.FormatAge(now - app.generatedAt) or "?"
    blocks[#blocks + 1] = { kind = "header", text = "What the app knows", icon = "market",
                            right = ns.Data.MarketName(e.market) .. ", data " .. age .. " old" }
    local seen = entry and entry.minNow and entry.minNow > 0 and entry.minNow or nil
    local function m(v)
        return v and v > 0 and money(v) or "-"
    end
    if not entry then
        blocks[#blocks + 1] = { kind = "note", color = "gray",
                                text = "No price data for this item: it was not listed when the app last looked." }
    else
        local underLimit = seen and seen <= e.maxPrice
        blocks[#blocks + 1] = { kind = "tiles", tiles = {
            { label = "Cheapest listed", value = seen and money(seen) or "none",
              color = seen and (underLimit and "green" or "orange") or "gray" },
            { label = "Units listed", value = entry.listed and tostring(entry.listed) or "-", weight = 0.8 },
            { label = "Usual sale price", value = m(entry.p50), highlight = true },
            { label = "Sales per hour", value = entry.vel and string.format("%.2f", entry.vel) or "-", weight = 0.9,
              color = entry.vel and Card.SpeedColor(entry.vel) or "gray" },
            { label = "Confidence", value = entry.grade or "-", color = Card.GRADE_COLOR[entry.grade] or "gray",
              weight = 0.8 },
        } }
        if entry.floor and entry.max and entry.max > entry.floor then
            local marks = {
                { value = entry.p50, label = "Usual", text = m(entry.p50), color = "gold" },
                { value = e.maxPrice, label = "Your limit", text = m(e.maxPrice), color = "blue" },
                { value = seen, label = "Cheapest", text = seen and money(seen) or nil,
                  color = underLimit and "green" or "orange" },
            }
            if e.resell and e.resell > 0 then
                marks[#marks + 1] = { value = e.resell, label = "Resale", text = m(e.resell), color = "purple" }
            end
            blocks[#blocks + 1] = { kind = "range", lo = entry.floor, hi = entry.max,
                                    loLabel = "floor", loText = m(entry.floor),
                                    hiLabel = "max", hiText = m(entry.max), marks = marks }
        else
            blocks[#blocks + 1] = { kind = "grid", columns = 2, rows = {
                { label = "floor", value = m(entry.floor) }, { label = "max", value = m(entry.max) } } }
        end
        blocks[#blocks + 1] = { kind = "grid", columns = 3, rows = {
            { label = "Sells within 2 h", value = m(entry.p2) },
            { label = "8 h", value = m(entry.p8) },
            { label = "24 h", value = m(entry.p24) },
        } }
    end
    blocks[#blocks + 1] = { kind = "space", height = 4 }
    blocks[#blocks + 1] = { kind = "header", text = "This entry", icon = "entry",
                            right = (Buy.SOURCE_TEXT[e.source] or Buy.SOURCE_TEXT.list)
                                .. (e.added and (", added " .. ns.FormatAge(now - e.added) .. " ago") or "") }
    local rows = { { label = "Pay at most", value = money(e.maxPrice), color = "blue" } }
    if e.resell and e.resell > 0 then
        local _, faction = ns.Data.SplitMarket(e.market)
        local keep = faction == "neutral" and 0.85 or 0.95   -- after the auction house cut
        local profit = math.floor(e.resell * keep - e.maxPrice)
        rows[#rows + 1] = { label = "Target resale", value = money(e.resell), color = "purple" }
        rows[#rows + 1] = { label = "Profit/unit after cut",
                            value = string.format("%s%s (%+d %%)", profit < 0 and "-" or "",
                                money(math.abs(profit)), math.floor(profit / math.max(1, e.maxPrice) * 100 + 0.5)),
                            color = profit > 0 and "green" or "red" }
    end
    if e.units then
        rows[#rows + 1] = { label = "Units still wanted", value = tostring(Buy.Remaining(e) or e.units) }
    end
    blocks[#blocks + 1] = { kind = "grid", columns = #rows > 1 and 2 or 1, rows = rows }
    if e.source ~= "flip" and e.source ~= "craft" and app and (not seen or seen > e.maxPrice) then
        blocks[#blocks + 1] = { kind = "banner", tone = "warn",
            text = "The app did not see it at or under your limit at its last download"
            .. " either: the cheap listing was sold or has expired. The entry stays until you remove"
            .. " it in the app (Portfolio, Buy list)." }
    end
    return blocks
end

-- The same as plain text lines.
function Buy.InfoText(e, now)
    return ns.Card.Flatten(Buy.InfoBlocks(e, now))
end

-- Units listed at or under `maxPrice` and their cost: (units, total copper).
function Buy.UnderLimit(auctions, maxPrice)
    local units, cost = 0, 0
    for _, a in ipairs(auctions or {}) do
        if a.unitPrice and a.unitPrice <= maxPrice and not a.mine then
            units = units + (a.quantity or 0)
            cost = cost + (a.quantity or 0) * a.unitPrice
        end
    end
    return units, cost
end

local function Sorts()
    local order = Enum and Enum.AuctionHouseSortOrder or { Price = 0 }
    return { { sortOrder = order.Price, reverseSort = false } }
end

local function ItemKey(entry)
    if C_AuctionHouse and C_AuctionHouse.MakeItemKey then
        return C_AuctionHouse.MakeItemKey(entry.itemID)
    end
    return { itemID = entry.itemID, itemLevel = 0, itemSuffix = 0, battlePetSpeciesID = 0 }
end

Buy.DIRECT_WAIT = 4      -- seconds to wait for the answer to the item search
Buy.BROWSE_WAIT = 8      -- seconds to wait for the search by name / its item searches

local function KeyId(k)
    return string.format("%d:%d:%d:%d", k.itemID or 0, k.itemLevel or 0, k.itemSuffix or 0,
        k.battlePetSpeciesID or 0)
end

-- The item's name without the "Item <id>" placeholder (nil while unknown).
local function BaseName(entry)
    local name = Buy.Name(entry)
    if name == "Item " .. entry.itemID then
        return nil
    end
    return name
end

-- The name of the random suffix of an item key ("of the Bear"), when the
-- app knows the suffix ID (app.suffixes), else nil.
local function KeySuffix(k)
    local app = ns.Data:App()
    local id = k and k.itemSuffix
    if not (app and type(app.suffixes) == "table" and id and id ~= 0) then
        return nil
    end
    return app.suffixes[math.abs(id)]
end

-- Keeps the listings of the entry's variant ("of the Bear" items): the item
-- key or the listing's link names it. Listings that name nothing are kept.
local function MatchesSuffix(entry, link, key)
    local sfx = entry.suffix
    if not sfx or sfx == "" then
        return true
    end
    local named = KeySuffix(key)
    if named == sfx then
        return true
    end
    local shown = link and link:match("%[(.-)%]")
    if shown then
        return shown:find(sfx, 1, true) ~= nil
    end
    return named == nil
end

-- Sends the queued item searches the throttle lets through.
local function Send()
    local s = Buy.current
    if not s or not ns.ahOpen or not s.queue then
        return
    end
    while #s.queue > 0 do
        if C_AuctionHouse.IsThrottledMessageSystemReady and not C_AuctionHouse.IsThrottledMessageSystemReady() then
            return
        end
        local key = table.remove(s.queue, 1)
        if key == "browse" then
            C_AuctionHouse.SendBrowseQuery({ searchString = s.browseName, sorts = Sorts() })
        else
            C_AuctionHouse.SendSearchQuery(key, Sorts(), true)
        end
    end
    ns.Fire("BUY_UPDATED")
end

-- The search is over: what was found is shown (nothing found = not listed
-- in this auction house; no answer = the game did not reply in time).
local function Finish(s, noAnswer)
    if Buy.current ~= s or s.state == "done" then
        return
    end
    if s.isCommodity ~= true then
        table.sort(s.auctions, function(a, b) return a.unitPrice < b.unitPrice end)
    end
    s.state, s.at = "done", time()
    s.noAnswer = noAnswer and #s.auctions == 0 or nil
    Buy.seen[s.entry] = Buy.TryResult(s)
    Buy.LogTry(s)
    ns.Fire("BUY_UPDATED")
end

-- What a search found, for the app's fill rate of flips (2026-12 review F1):
-- there (listed at or under the limit), above (only dearer), gone (not
-- listed) or none (no answer). Kept in PriceBrokerForeverDB.buyTries.
function Buy.TryResult(s)
    if s.noAnswer then
        return "none"
    end
    if #(s.auctions or {}) == 0 then
        return "gone"
    end
    local units = Buy.UnderLimit(s.auctions, s.entry.maxPrice or 0)
    return units > 0 and "there" or "above"
end

function Buy.LogTry(s)
    local db = ns.db
    if not (db and s and s.entry) then
        return
    end
    db.buyTries = db.buyTries or {}
    local log = db.buyTries
    local app = ns.Data:App()
    local market = ns.Data:CurrentMarket()
    local m = app and app.markets and app.markets[market]
    log[#log + 1] = {
        at = time(), itemID = s.entry.itemID,
        suffix = s.entry.suffix ~= "" and s.entry.suffix or nil,
        market = market, result = Buy.TryResult(s), kind = s.entry.source,
        dataAt = m and m.dataAt or (app and app.generatedAt) or nil,
        maxPrice = s.entry.maxPrice,
        character = UnitName and UnitName("player") or nil,
    }
    while #log > Buy.MAX_LOG do
        table.remove(log, 1)
    end
end

local function Wait(s, seconds, step)
    C_Timer.After(seconds, function()
        if Buy.current == s and s.state ~= "done" and s.step == step then
            if step == "direct" then
                Buy.Browse(s)
            else
                Finish(s, true)
            end
        end
    end)
end

-- Step 2 (gear and other items whose search by item ID finds nothing, for
-- example random-suffix items like "of the Bandit"): look the item up by
-- name, then search every variant of it that the auction house lists.
function Buy.Browse(s)
    local name = BaseName(s.entry)
    if not (name and C_AuctionHouse.SendBrowseQuery) then
        Finish(s, s.step == "direct" and not s.answered)
        return
    end
    s.step, s.state, s.browseName = "browse", "searching", name
    s.queue = { "browse" }
    Wait(s, Buy.BROWSE_WAIT, "browse")
    Send()
end

function Buy:Select(entry)
    -- drops the quote on screen only: a purchase already sent stays in
    -- Buy.inflight and its answer is still counted and logged (finding 3)
    if self.pending and self.pending ~= self.inflight then
        self:Cancel()
    end
    self.pending = nil
    if not entry then
        self.current = nil
        ns.Fire("BUY_UPDATED")
        return
    end
    if not (self.current and self.current.entry == entry) then
        Buy.lastMessage = nil
    end
    local key = ItemKey(entry)
    local s = { entry = entry, itemKey = key, state = "searching", step = "direct", auctions = {},
                searched = { [KeyId(key)] = true }, waiting = { [KeyId(key)] = true }, queue = { key } }
    self.current = s
    ns.Fire("BUY_UPDATED")
    Wait(s, Buy.DIRECT_WAIT, "direct")
    Send()
end

function Buy:Refresh()
    if self.current then
        self:Select(self.current.entry)
    end
end

-- The cheapest listing of an item (not a commodity) at or under the limit,
-- and not more units than still wanted.
function Buy.CheapestItemAuction(s)
    local e = s.entry
    local remaining = Buy.Remaining(e)
    for _, a in ipairs(s.auctions or {}) do
        if a.auctionID and a.buyout and a.unitPrice <= e.maxPrice and not a.mine
            and (not remaining or a.quantity <= remaining) then
            return a
        end
    end
    return nil
end

-- Step 1: ask the game for the price of `quantity` units (commodities), or
-- pick the cheapest listing under the limit (other items).
function Buy:Start(quantity)
    local s = self.current
    if not (s and ns.ahOpen) then
        return false, "Open the auction house first."
    end
    if self.inflight or Buy.OpenPurchase() then
        local o = Buy.OpenPurchase()
        if self.inflight and self.inflight.state == "buying" then
            return false, "The last purchase is still waiting for the game's answer."
        end
        return false, string.format("The purchase of %d x %s is UNKNOWN: check your bags and mail,"
            .. " then type /pbf buy bought or /pbf buy failed.", o and o.quantity or 0, o and o.name or "?")
    end
    if s.state ~= "done" then
        return false, "Still searching the auction house."
    end
    if s.isCommodity == false then
        local a = Buy.CheapestItemAuction(s)
        if not a then
            return false, "No listing at or under your limit right now."
        end
        self.pending = { kind = "item", entry = s.entry, auctionID = a.auctionID, quantity = a.quantity,
                         unitPrice = a.unitPrice, total = a.buyout, state = "quoted", at = time() }
        Buy.Trace("pick", TraceOf(self.pending, { auction = a.auctionID }))
        ns.Fire("BUY_UPDATED")
        return true, nil
    end
    quantity = math.floor(tonumber(quantity) or 0)
    if quantity < 1 then
        return false, "Type how many to buy."
    end
    local remaining = Buy.Remaining(s.entry)
    if remaining and quantity > remaining then
        Buy.Trace("refused", { item = s.entry.itemID, qty = quantity, why = "units", left = remaining })
        return false, string.format("Only %d still wanted for this entry: type %d or fewer.", remaining, remaining)
    end
    local expected, under = Buy.CheapestCost(s.auctions, s.entry.maxPrice or 0, quantity)
    if quantity > under then
        Buy.Trace("refused", { item = s.entry.itemID, qty = quantity, why = "underLimit", under = under })
        return false, string.format("Only %d listed at or under your limit: type %d or fewer.", under, under)
    end
    self.pending = { kind = "commodity", entry = s.entry, quantity = quantity, state = "quoting",
                     at = time(), expected = expected }
    Buy.Trace("quote?", TraceOf(self.pending, { expected = expected }))
    Buy.ownCall = true
    C_AuctionHouse.StartCommoditiesPurchase(s.entry.itemID, quantity)
    Buy.ownCall = false
    ns.Fire("BUY_UPDATED")
    return true, "Asking the game for the price..."
end

-- Step 2: buy at the quoted price (only when it is within the limit).
function Buy:Confirm()
    local p = self.pending
    if not (p and p.state == "quoted") then
        return false, "Click Buy first."
    end
    local why
    if p.unitPrice > p.entry.maxPrice or p.total > p.entry.maxPrice * p.quantity then
        why = "The price went over your limit."
    elseif p.kind ~= "item" and time() - (p.at or 0) > Buy.QUOTE_MAX_AGE then
        why = string.format("The price was asked more than %d s ago: click Buy again.", Buy.QUOTE_MAX_AGE)
    else
        local remaining = Buy.Remaining(p.entry)
        if remaining and p.quantity > remaining then
            why = string.format("Only %d still wanted for this entry.", remaining)
        end
    end
    if why then
        Buy.Trace("refused", TraceOf(p, { why = why }))
        Buy.lastMessage = why
        self:Cancel()
        return false, why
    end
    Buy.Trace("confirm", TraceOf(p))
    p.state, p.sentAt = "buying", time()
    self.inflight = p
    Buy.Count(p.entry, p.quantity)  -- counted now, given back only on a failure
    Buy.Open(p)
    C_Timer.After(Buy.INFLIGHT_WAIT, function()
        if Buy.inflight == p and p.state == "buying" then
            Buy.Unknown(p, "no answer from the game")
        end
    end)
    Buy.ownCall = true
    if p.kind == "item" then
        C_AuctionHouse.PlaceBid(p.auctionID, p.total)
    else
        C_AuctionHouse.ConfirmCommoditiesPurchase(p.entry.itemID, p.quantity)
    end
    Buy.ownCall = false
    ns.Fire("BUY_UPDATED")
    return true, "Buying..."
end

-- One purchase at a time until it is resolved (review of PR 2, P0-07).
-- The game's "bought" / "failed" events for commodities do not say which
-- purchase they are about, so the addon never sends a second purchase while
-- one is unresolved: then an answer can only be about the one sent. The
-- open purchase is also saved (PriceBrokerForeverDB.buyOpen), so a /reload
-- or a crash keeps the guard. Its outcome becomes UNKNOWN (never "failed")
-- when the game does not answer in INFLIGHT_WAIT seconds, and when another
-- purchase or auction call was made meanwhile by the Blizzard tabs or
-- another addon (their answers look the same). An UNKNOWN purchase stays
-- counted and blocks Buy until it is resolved: by a late answer of the game
-- when nothing else was sent meanwhile, or by you with /pbf buy bought or
-- /pbf buy failed after checking your bags and mail.
function Buy.Open(p)
    local e = p.entry
    ns.db.buyOpen = { at = time(), kind = p.kind, itemID = e.itemID, suffix = e.suffix,
                      name = Buy.Name(e), resell = e.resell, source = e.source, market = e.market,
                      key = Buy.EntryKey(e), since = Buy.Since(e), quantity = p.quantity,
                      unitPrice = p.unitPrice, total = p.total, auctionID = p.auctionID }
end

function Buy.Unknown(p, why)
    if p.state == "unknown" then
        return
    end
    p.state, p.unknownWhy = "unknown", why
    if ns.db.buyOpen then
        ns.db.buyOpen.unknown = why
    end
    Buy.Trace("unknown", TraceOf(p, { why = why }))
    Buy.lastMessage = string.format("The purchase of %d x %s is UNKNOWN (%s). It stays counted and Buy"
        .. " stays off: check your bags and mail, then type /pbf buy bought or /pbf buy failed.",
        p.quantity, Buy.Name(p.entry), why)
    ns.Print(Buy.lastMessage)
    ns.Fire("BUY_UPDATED")
end

-- The open purchase, from memory or (after a /reload) from the saved file.
function Buy.OpenPurchase()
    return ns.db and ns.db.buyOpen
end

-- /pbf buy bought|failed: you say what happened to an UNKNOWN purchase (or
-- one from before a /reload). bought: logged as bought. failed: its units
-- are given back.
function Buy.Resolve(outcome)
    local o = Buy.OpenPurchase()
    if not o then
        return false, "No purchase is waiting to be resolved."
    end
    local p = Buy.inflight
    if p and p.state == "buying" then
        return false, "The game may still answer: wait a minute, then try again."
    end
    if outcome == "bought" then
        Buy.Log(o, o.quantity, o.unitPrice)
    elseif outcome == "failed" then
        local c = ns.db.buyCount and ns.db.buyCount[o.key]
        if c and c.since == o.since then
            c.n, c.at = math.max(0, (c.n or 0) - (o.quantity or 0)), time()
        end
    else
        return false, "Type /pbf buy bought or /pbf buy failed."
    end
    Buy.Trace("resolved", { item = o.itemID, qty = o.quantity, why = outcome })
    ns.db.buyOpen = nil
    Buy.inflight = nil
    Buy.lastMessage = string.format("The purchase of %d x %s is now marked %s.", o.quantity or 0,
        o.name or "?", outcome)
    ns.Fire("BUY_UPDATED")
    return true, Buy.lastMessage
end

-- Calls of the Blizzard tabs or other addons that can buy, post or cancel
-- while a purchase of this tab is open make its answer ambiguous.
function Buy.HookForeign()
    if Buy.hooked or not (hooksecurefunc and C_AuctionHouse) then
        return
    end
    Buy.hooked = true
    for _, name in ipairs({ "StartCommoditiesPurchase", "ConfirmCommoditiesPurchase", "PlaceBid",
                            "PostCommodity", "PostItem", "CancelAuction" }) do
        if type(C_AuctionHouse[name]) == "function" then
            hooksecurefunc(C_AuctionHouse, name, function()
                local p = Buy.inflight
                if p and not Buy.ownCall and (p.state == "buying" or p.state == "unknown") then
                    p.foreign = name
                    Buy.Unknown(p, "another auction call (" .. name .. ") was made meanwhile")
                end
            end)
        end
    end
end

-- Drops the quote on screen. A purchase already sent (Buy.inflight) is
-- only asked to stop: the game may have bought it already, so it stays
-- counted and waits for the game's answer (finding 3).
function Buy:Cancel()
    local p = self.pending or self.inflight
    if p then
        Buy.Trace("cancel", TraceOf(p, { state = p.state }))
    end
    if p and p.kind ~= "item" and (p.state == "quoted" or p.state == "buying")
        and C_AuctionHouse.CancelCommoditiesPurchase then
        Buy.ownCall = true
        C_AuctionHouse.CancelCommoditiesPurchase()
        Buy.ownCall = false
    end
    if p and p == self.inflight then
        p.cancelAsked = true
    end
    self.pending = nil
    ns.Fire("BUY_UPDATED")
end

-- The purchase a "bought" or "failed" answer of the game is about: the one
-- open, when only it can be (nothing else was sent meanwhile). An answer
-- after another auction call stays UNKNOWN: nil.
local function Answered(kind)
    local p = Buy.inflight
    if p and (p.kind == "item") == (kind == "item") and not p.foreign then
        return p
    end
    return nil
end

local function Settled(p)
    if Buy.inflight == p then
        Buy.inflight = nil
    end
    if Buy.pending == p then
        Buy.pending = nil
    end
    if ns.db then
        ns.db.buyOpen = nil
    end
end

function Buy.Log(entry, quantity, unitPrice)
    local db = ns.db
    db.buyLog = db.buyLog or {}
    local log = db.buyLog
    log[#log + 1] = {
        at = time(), itemID = entry.itemID, suffix = entry.suffix ~= "" and entry.suffix or nil,
        name = Buy.Name(entry), quantity = quantity, unitPrice = unitPrice,
        resell = entry.resell, source = entry.source,
        market = (ns.Data:CurrentMarket()), realm = GetRealmName and GetRealmName() or nil,
        character = UnitName and UnitName("player") or nil,
    }
    while #log > Buy.MAX_LOG do
        table.remove(log, 1)
    end
end

-- When the addon first saw an entry that carries no time of its own (flips:
-- the app sends none), per market, item, suffix and source. Kept in
-- PriceBrokerForeverDB.buyFirstSeen; keys of entries no longer in the app's
-- list are dropped once per session, so a flip that comes back later starts
-- again with its full units.
local firstSeenPruned = false

local function FirstSeenKey(e)
    return string.format("%s:%s:%s:%s", e.market or "", tostring(e.itemID), e.suffix or "", e.source or "")
end

Buy.EntryKey = FirstSeenKey

function Buy.PruneFirstSeen()
    local db = ns.db
    if not db then
        return
    end
    firstSeenPruned = true
    local keep = {}
    local app = ns.Data:App()
    for _, e in ipairs(app and app.shopping or {}) do
        keep[FirstSeenKey(e)] = true
    end
    for k in pairs(db.buyFirstSeen or {}) do
        if not keep[k] then
            db.buyFirstSeen[k] = nil
        end
    end
    local old = time() - Buy.COUNT_KEEP_DAYS * 86400
    for k, c in pairs(db.buyCount or {}) do
        if not keep[k] and (c.at or 0) < old then
            db.buyCount[k] = nil
        end
    end
    for _, e in ipairs(app and app.shopping or {}) do  -- counters made (seeded) at load
        if e.units then
            Buy.Counter(e)
        end
    end
end

-- The time from which purchases count against an entry's units: the app's
-- `since` (craft entries), else when you added it (`added`, your buy list),
-- else when the addon first saw it (flips).
function Buy.Since(e)
    if e.since or e.added then
        return e.since or e.added
    end
    local db = ns.db
    if not db then
        return nil
    end
    if not firstSeenPruned then
        Buy.PruneFirstSeen()
    end
    db.buyFirstSeen = db.buyFirstSeen or {}
    local key = FirstSeenKey(e)
    if not db.buyFirstSeen[key] then
        db.buyFirstSeen[key] = time()
    end
    return db.buyFirstSeen[key]
end

-- The unit counter of an entry (2.4.1, review of PR 2, finding 1): units
-- bought with this tab per entry, kept in PriceBrokerForeverDB.buyCount and
-- never trimmed like the purchase log (buyLog keeps only the last MAX_LOG
-- purchases, so counting from it alone gave an entry its units back once
-- its purchases had left the log). The identity of an entry is its market,
-- item, suffix and source (FirstSeenKey) plus its start time Buy.Since(e):
-- an entry the app sends again with other units keeps its counter; an entry
-- removed and added again (a new `added`), a craft list that changed (a new
-- `since`) or a flip that left the list and came back (a new first-seen
-- time) starts a new counter at 0. A unit is counted when the purchase is
-- sent (Confirm) and given back only when the game says it failed, so a
-- purchase whose answer never comes still counts (it may have happened).
--
-- A new counter starts from the purchases of this entry still in buyLog
-- since its start time (review of PR 2, P0-06): that carries over what was
-- bought with 2.4.0 or before. From then on only the counter counts (the
-- log is no longer read for this entry), so no purchase is counted twice.
-- Purchases that had already left the 500-row log before the counter was
-- made cannot be found again. Counters of every entry of the app's list are
-- made when the addon loads (PruneFirstSeen), so the log is read as early as
-- possible.

-- Units of entry `e` in buyLog bought at or after `since`.
function Buy.Logged(e, since)
    local logged = 0
    for _, b in ipairs(ns.db and ns.db.buyLog or {}) do
        if b.itemID == e.itemID and b.source == e.source and (b.at or 0) >= since
            and (b.suffix or "") == (e.suffix or "")
            and (not b.market or not e.market or b.market == e.market) then
            logged = logged + (b.quantity or 0)
        end
    end
    return logged
end

-- The counter of entry `e` for its current start time, made (and seeded
-- from the log) when missing. nil when there is no saved data or no start.
function Buy.Counter(e)
    local db = ns.db
    if not db then
        return nil
    end
    local since = Buy.Since(e)
    if not since then
        return nil
    end
    db.buyCount = db.buyCount or {}
    local key = FirstSeenKey(e)
    local c = db.buyCount[key]
    if not (c and c.since == since) then
        local logged = Buy.Logged(e, since)
        c = { since = since, n = logged, seeded = logged, at = time() }
        db.buyCount[key] = c
    end
    return c
end

function Buy.Count(e, units)
    local c = Buy.Counter(e)
    if c then
        c.n, c.at = math.max(0, (c.n or 0) + units), time()
    end
end

-- Units still to buy of an entry with a unit limit: its units minus what was
-- bought of it with this tab since Buy.Since(e) (same item, suffix, source
-- and, when both are known, market). nil = no limit. Before 2.4.1 only craft
-- entries counted their purchases, so a flip or a buy-list entry could be
-- bought again and again (Phase 0 audit A5-01).
function Buy.Remaining(e)
    if not e.units then
        return nil
    end
    local c = Buy.Counter(e)
    if not c then
        return e.units
    end
    return math.max(0, e.units - (c.n or 0))
end

-- What the cheapest `quantity` units at or under the limit cost in the last
-- search: (cost, units available at or under the limit). The game sells a
-- commodity from the cheapest unit up, so a quote above this cost means the
-- cheap units are gone and some would cost more than the search showed.
function Buy.CheapestCost(auctions, maxPrice, quantity)
    local levels = {}
    for _, a in ipairs(auctions or {}) do
        if a.unitPrice and a.unitPrice <= maxPrice and not a.mine then
            levels[#levels + 1] = a
        end
    end
    table.sort(levels, function(a, b) return a.unitPrice < b.unitPrice end)
    local left, cost, units = quantity, 0, 0
    for _, a in ipairs(levels) do
        units = units + (a.quantity or 0)
        if left > 0 then
            local take = math.min(left, a.quantity or 0)
            cost = cost + take * a.unitPrice
            left = left - take
        end
    end
    return cost, units
end

-- Units bought in the log, for the load report.
function Buy.Summary()
    local n, spent = 0, 0
    for _, e in ipairs(ns.db and ns.db.buyLog or {}) do
        n = n + 1
        spent = spent + (e.quantity or 0) * (e.unitPrice or 0)
    end
    return n, spent
end

-- The budget (2.0.0): the gold of the app's budget picker (AppData.budget,
-- copper), what Broker Buy bought today (since midnight) and the profit
-- expected from what is still to buy (units left x (resale x (1 - cut) -
-- most to pay), entries with a resale price). nil without a budget.
function Buy.Budget(market, now)
    local app = ns.Data:App()
    local budget = app and tonumber(app.budget)
    if not budget or budget <= 0 then
        return nil
    end
    now = now or time()
    local t = date("*t", now)
    local midnight = now - ((t.hour or 0) * 3600 + (t.min or 0) * 60 + (t.sec or 0))
    local spent = 0
    for _, b in ipairs(ns.db and ns.db.buyLog or {}) do
        if (b.at or 0) >= midnight then
            spent = spent + (b.quantity or 0) * (b.unitPrice or 0)
        end
    end
    market = market or ns.Data:CurrentMarket()
    local _, faction = ns.Data.SplitMarket(market)
    local keep = faction == "neutral" and 0.85 or 0.95
    local profit = 0
    for _, e in ipairs(Buy.List(market)) do
        local units = Buy.Remaining(e)
        if e.resell and units and units > 0 then
            profit = profit + math.max(0, units * (e.resell * keep - e.maxPrice))
        end
    end
    return { budget = budget, spent = spent, left = math.max(0, budget - spent), profit = math.floor(profit) }
end

function Buy.BudgetText(b)
    if not b then
        return "|cff9d9d9dNo budget: type one in the app (Buy, Flips, budget picker).|r"
    end
    local color = b.left > 0 and "|cff4dff4d" or "|cffff6060"
    local text = string.format("Budget left today: %s%s|r of %s", color, ns.MoneyString(b.left), ns.MoneyString(b.budget))
    if b.profit > 0 then
        text = text .. "  |cff777777·|r  ~" .. ns.MoneyString(b.profit) .. " profit expected from what is left to buy"
    end
    return text
end

-- An entry's state in the list, in words: "Bought 40/40", "Not listed",
-- "Above your limit"; nil when nothing is known yet.
Buy.STATUS_TEXT = { gone = "|cffff8040Not listed|r", above = "|cffff8040Above your limit|r",
                    none = "|cff9d9d9dNo answer|r" }

function Buy.Status(e)
    local left = Buy.Remaining(e)
    if e.units and left == 0 then
        return string.format("|cff4dff4dBought %d/%d|r", e.units, e.units)
    end
    return Buy.STATUS_TEXT[Buy.seen[e] or ""]
end

-- The entry after `e` in the list (the first one after the last), or nil.
function Buy.NextEntry(e, market)
    local list = Buy.List(market)
    local at
    for i, x in ipairs(list) do
        if x == e or (x.itemID == e.itemID and (x.suffix or "") == (e.suffix or "") and x.source == e.source) then
            at = i
        end
    end
    for i = (at or 0) + 1, #list do
        if Buy.Remaining(list[i]) ~= 0 then
            return list[i]
        end
    end
    for i = 1, (at or 1) - 1 do
        if Buy.Remaining(list[i]) ~= 0 then
            return list[i]
        end
    end
    return nil
end

-- After a purchase: the next item of the list opens by itself once this one
-- has all its units (or has no unit limit).
function Buy.AfterPurchase(e)
    local left = Buy.Remaining(e)
    if left and left > 0 then
        Buy:Refresh()
        return
    end
    local nextEntry = Buy.NextEntry(e)
    if nextEntry then
        local message = Buy.lastMessage
        Buy:Select(nextEntry)
        Buy.lastMessage = (message and (message .. " ") or "") .. "Next: " .. Buy.Name(nextEntry) .. "."
        ns.Fire("BUY_UPDATED")
    else
        Buy.current = nil
        Buy.lastMessage = (Buy.lastMessage and (Buy.lastMessage .. " ") or "") .. "Nothing left on the buy list."
        ns.Fire("BUY_UPDATED")
    end
end

-- Game events -------------------------------------------------------------------------

ns.RegisterEvent("COMMODITY_SEARCH_RESULTS_UPDATED", function(_, itemID)
    local s = Buy.current
    if not (s and s.entry.itemID == itemID and s.state ~= "done") then
        return
    end
    local auctions = {}
    for i = 1, C_AuctionHouse.GetNumCommoditySearchResults(itemID) do
        local r = C_AuctionHouse.GetCommoditySearchResultInfo(itemID, i)
        if r then
            auctions[#auctions + 1] = {
                unitPrice = r.unitPrice, quantity = r.quantity,
                mine = r.containsOwnerItem and (r.numOwnerItems or 0) >= r.quantity or false,
            }
        end
    end
    s.isCommodity, s.auctions = true, auctions
    Finish(s)
end)

ns.RegisterEvent("ITEM_SEARCH_RESULTS_UPDATED", function(_, itemKey)
    local s = Buy.current
    if not (s and itemKey and itemKey.itemID == s.entry.itemID and s.state ~= "done") then
        return
    end
    local id = KeyId(itemKey)
    if not s.waiting[id] then
        -- the game may answer with the full key of what was asked
        for k in pairs(s.waiting) do
            if k:match("^%d+") == tostring(itemKey.itemID) then
                id = k
                break
            end
        end
        if not s.waiting[id] then
            return
        end
    end
    s.waiting[id] = nil
    s.answered = true
    for i = 1, C_AuctionHouse.GetNumItemSearchResults(itemKey) do
        local r = C_AuctionHouse.GetItemSearchResultInfo(itemKey, i)
        if r and r.buyoutAmount and not MatchesSuffix(s.entry, r.itemLink, itemKey) then
            s.others = (s.others or 0) + 1     -- another variant of the item
        elseif r and r.buyoutAmount then
            local q = r.quantity or 1
            s.auctions[#s.auctions + 1] = {
                unitPrice = math.floor(r.buyoutAmount / math.max(1, q)), quantity = q,
                buyout = r.buyoutAmount, auctionID = r.auctionID, mine = r.containsOwnerItem or false }
        end
    end
    s.isCommodity = false
    if next(s.waiting) then
        ns.Fire("BUY_UPDATED")
    elseif s.step == "direct" and #s.auctions == 0 then
        Buy.Browse(s)          -- nothing under the item ID: look it up by name
    else
        Finish(s)
    end
end)

ns.RegisterEvent("AUCTION_HOUSE_BROWSE_RESULTS_UPDATED", function()
    local s = Buy.current
    if not (s and s.step == "browse" and s.state ~= "done") then
        return
    end
    -- The variants of the item on sale. A random-suffix item has many ("of
    -- the Bear", "of the Tiger"...): the ones the app names as the entry's
    -- suffix go first, the ones it names as another suffix are left out.
    local keys, unknown = {}, {}
    local sfx = s.entry.suffix or ""
    for _, r in ipairs(C_AuctionHouse.GetBrowseResults and C_AuctionHouse.GetBrowseResults() or {}) do
        local k = r.itemKey
        if k and k.itemID == s.entry.itemID and not s.searched[KeyId(k)] then
            local named = KeySuffix(k)
            if sfx == "" or named == sfx then
                keys[#keys + 1] = k
            elseif named == nil then
                unknown[#unknown + 1] = k
            else
                s.others = (s.others or 0) + 1
            end
        end
    end
    for _, k in ipairs(unknown) do
        keys[#keys + 1] = k
    end
    while #keys > Buy.MAX_KEYS do
        table.remove(keys)
    end
    if #keys == 0 then
        Finish(s)              -- not listed in this auction house right now
        return
    end
    s.step, s.queue = "keys", {}
    for _, k in ipairs(keys) do
        s.searched[KeyId(k)], s.waiting[KeyId(k)] = true, true
        s.queue[#s.queue + 1] = k
    end
    Wait(s, Buy.BROWSE_WAIT, "keys")
    Send()
end)

ns.RegisterEvent("AUCTION_HOUSE_BROWSE_FAILURE", function()
    local s = Buy.current
    if s and s.step == "browse" then
        Finish(s, true)
    end
end)

ns.RegisterEvent("AUCTION_HOUSE_THROTTLED_SYSTEM_READY", Send)

ns.RegisterEvent("AUCTION_HOUSE_PURCHASE_COMPLETED", function(_, auctionID)
    local p = Answered("item")
    if not (p and p.auctionID == auctionID) then
        return
    end
    local late = p.state == "unknown"
    Settled(p)
    Buy.Log(p.entry, p.quantity, p.unitPrice)
    Buy.Trace("bought", TraceOf(p, { late = late or nil, cancelAsked = p.cancelAsked }))
    Buy.lastMessage = string.format("Bought %d x %s for %s.", p.quantity, Buy.Name(p.entry),
        ns.MoneyText(p.total))
    ns.Print(Buy.lastMessage)
    if Buy.current and Buy.current.entry == p.entry then
        Buy.AfterPurchase(p.entry)
    else
        ns.Fire("BUY_UPDATED")
    end
end)

ns.RegisterEvent("AUCTION_HOUSE_SHOW_ERROR", function()
    local p = Answered("item")
    if p then
        Settled(p)
        Buy.Count(p.entry, -p.quantity)
        Buy.Trace("failed", TraceOf(p))
        Buy.lastMessage = "The purchase failed (someone may have bought it first, or not enough gold)."
        Buy:Refresh()
    end
end)

-- The game's price for the units asked (the first answer, or a new one when
-- the units changed before or after Confirm: Phase 0 audit A5-02/A5-03).
-- The quote is refused when its average is over the limit, or when it costs
-- more than the same units cost in the search (cheaper units gone: some of
-- these may be over the limit even if the average is not). A new price after
-- the first must be confirmed again.
-- What this guarantees (review of PR 2, finding 4): the event gives only a
-- unit price (understood to be the average, total / units: to be checked in
-- game) and a total, never the price of each unit. So the guards ensure
-- total <= limit x units and total <= the search's cost of the cheapest
-- units at or under the limit, not that every single unit is at or under
-- the limit: if cheaper units were listed at the same moment as others were
-- bought, one unit can cost more than the limit while the average and the
-- total stay within them.
ns.RegisterEvent("COMMODITY_PRICE_UPDATED", function(_, unitPrice, totalPrice)
    local p = Buy.inflight or Buy.pending
    if not (p and p.kind ~= "item" and (p.state == "quoting" or p.state == "quoted" or p.state == "buying")) then
        return
    end
    local before, again = p.total, p.state ~= "quoting"
    p.unitPrice, p.total = unitPrice, totalPrice
    Buy.Trace(again and "requote" or "quote", TraceOf(p, { before = before, state = p.state }))
    local why
    if unitPrice > p.entry.maxPrice or totalPrice > p.entry.maxPrice * p.quantity then
        why = string.format("The cheapest %d cost %s each, over your limit of %s: not bought.",
            p.quantity, ns.MoneyText(unitPrice), ns.MoneyText(p.entry.maxPrice))
    elseif p.expected and totalPrice > p.expected then
        why = string.format("The %d units now cost %s, more than the %s of the search (cheaper units are gone): not bought. Search again.",
            p.quantity, ns.MoneyText(totalPrice), ns.MoneyText(p.expected))
    end
    if why then
        if p.state == "quoting" then
            p.state = "quoted"  -- the game holds this quote: Cancel tells it to drop it
        end
        p.message = why
        Buy.lastMessage = why
        Buy.Trace("refused", TraceOf(p, { why = "quote" }))
        Buy:Cancel()
        return
    end
    if p.state == "quoting" then
        p.state, p.at = "quoted", time()
    elseif p.state == "quoted" and before ~= totalPrice then
        p.at = time()
        Buy.lastMessage = string.format("The price changed to %s: check it and click Confirm again.",
            ns.MoneyText(totalPrice))
    end
    ns.Fire("BUY_UPDATED")
end)

ns.RegisterEvent("COMMODITY_PRICE_UNAVAILABLE", function()
    if Buy.pending and Buy.pending.state == "quoting" then
        Buy.lastMessage = "The game could not give a price (the units may be gone)."
        Buy.pending = nil
        ns.Fire("BUY_UPDATED")
    end
end)

-- The answer of the game is matched to the purchase that was sent
-- (Buy.inflight), not to what the tab shows now: choosing another item,
-- Refresh, Cancel or closing the auction house while it is on its way
-- never loses it (finding 3). Only one purchase is in flight at a time
-- (Start waits for the answer), since these events do not name it.
ns.RegisterEvent("COMMODITY_PURCHASE_SUCCEEDED", function()
    local p = Answered("commodity")
    if not p then
        Buy.Trace("bought?", { why = Buy.inflight and "ambiguous" or "no purchase sent" })
        return
    end
    local late = p.state == "unknown"
    Settled(p)
    Buy.Log(p.entry, p.quantity, p.unitPrice)
    Buy.Trace("bought", TraceOf(p, { late = late or nil, cancelAsked = p.cancelAsked }))
    Buy.lastMessage = string.format("Bought %d x %s at %s each.", p.quantity, Buy.Name(p.entry),
        ns.MoneyText(p.unitPrice))
    ns.Print(Buy.lastMessage)
    if Buy.current and Buy.current.entry == p.entry then
        Buy.AfterPurchase(p.entry)
    else
        ns.Fire("BUY_UPDATED")
    end
end)

ns.RegisterEvent("COMMODITY_PURCHASE_FAILED", function()
    local p = Answered("commodity")
    if not p then
        Buy.Trace("failed?", { why = Buy.inflight and "ambiguous" or "no purchase sent" })
        return
    end
    Settled(p)
    Buy.Count(p.entry, -p.quantity)
    Buy.Trace("failed", TraceOf(p, { cancelAsked = p.cancelAsked }))
    Buy.lastMessage = "The purchase failed (someone may have bought the units first)."
    if Buy.current then
        Buy:Refresh()
    else
        ns.Fire("BUY_UPDATED")
    end
end)

ns.On("AH_CLOSED", function()
    -- a purchase in flight stays: its answer may still come (finding 3)
    Buy.current, Buy.pending = nil, nil
end)

-- First load after 2.4.0 (no counters saved yet): 2.4.0 kept no start time
-- for flips, so a flip's start is set to its oldest purchase still in the
-- log; its logged purchases then count against it (on the safe side: a
-- purchase of the same flip item made earlier also counts).
function Buy.Migrate()
    local db = ns.db
    if not db or db.buyCount then
        return
    end
    db.buyFirstSeen = db.buyFirstSeen or {}
    local app = ns.Data:App()
    for _, e in ipairs(app and app.shopping or {}) do
        local key = FirstSeenKey(e)
        if e.units and not (e.since or e.added) and not db.buyFirstSeen[key] then
            local first
            for _, b in ipairs(db.buyLog or {}) do
                if b.itemID == e.itemID and b.source == e.source and (b.suffix or "") == (e.suffix or "")
                    and (not b.market or not e.market or b.market == e.market) then
                    first = math.min(first or b.at or 0, b.at or 0)
                end
            end
            if first then
                db.buyFirstSeen[key] = first
            end
        end
    end
    db.buyCount = {}
end

ns.On("DB_READY", function()
    Buy.HookForeign()
    Buy.Migrate()
    Buy.PruneFirstSeen()  -- also makes (seeds) the unit counters
    local o = Buy.OpenPurchase()
    if o then  -- from before a /reload: no answer can come now
        ns.Print(string.format("|cffff6060A Broker Buy purchase has no known outcome: %d x %s. Check your"
            .. " bags and mail, then type /pbf buy bought or /pbf buy failed.|r", o.quantity or 0, o.name or "?"))
    end
end)

-- The tab ------------------------------------------------------------------------------

local W = function() return ns.Widgets end
local BuyUI = {}
Buy.UI = BuyUI

function BuyUI:Build()
    if self.panel or not AuctionHouseFrame or not ns.UI.tab then
        return
    end
    local w = W()
    local ah = AuctionHouseFrame
    local panel = CreateFrame("Frame", "PriceBrokerForeverBuyPanel", ah)
    panel:SetPoint("TOPLEFT", ah, "TOPLEFT", 8, -28)
    panel:SetPoint("BOTTOMRIGHT", ah, "BOTTOMRIGHT", -6, 30)
    ns.UI.MakeSolid(panel)
    panel:Hide()
    self.panel = panel

    local left = CreateFrame("Frame", nil, panel)
    left:SetPoint("TOPLEFT", panel, "TOPLEFT", 0, 0)
    left:SetPoint("BOTTOMLEFT", panel, "BOTTOMLEFT", 0, 0)
    left:SetWidth(300)
    w.Background(left)
    self.title = w.Label(left, "Buy list", "GameFontNormal")
    self.title:SetPoint("TOPLEFT", left, "TOPLEFT", 6, -6)
    local list = w.ScrollList(left, 20, function(parent)
        local row = CreateFrame("Button", nil, parent)
        row:RegisterForClicks("LeftButtonUp")
        row.highlight = row:CreateTexture(nil, "HIGHLIGHT")
        row.highlight:SetAllPoints()
        row.highlight:SetColorTexture(1, 1, 1, 0.08)
        row.selected = row:CreateTexture(nil, "BACKGROUND")
        row.selected:SetAllPoints()
        row.selected:SetColorTexture(0.2, 0.5, 1, 0.25)
        row.name = w.Label(row, "", "GameFontHighlightSmall")
        row.name:SetPoint("LEFT", row, "LEFT", 4, 0)
        row.name:SetWidth(170)
        row.name:SetWordWrap(false)
        row.price = w.Label(row, "", "GameFontHighlightSmall")
        row.price:SetPoint("RIGHT", row, "RIGHT", -2, 0)
        row.price:SetJustifyH("RIGHT")
        row.line = row:CreateTexture(nil, "ARTWORK")
        row.line:SetPoint("BOTTOMLEFT", row, "BOTTOMLEFT", 2, 1)
        row.line:SetPoint("BOTTOMRIGHT", row, "BOTTOMRIGHT", -2, 1)
        row.line:SetHeight(1)
        row.line:SetColorTexture(1, 0.82, 0, 0.6)
        row:SetScript("OnClick", function(self)
            if not self.entry.header then
                Buy:Select(self.entry)
            end
        end)
        return row
    end, function(row, e)
        row.entry = e
        row.line:SetShown(e.header == true)
        if e.header then
            -- a section title with a line under it
            row.name:SetText("|cffffd100" .. e.text .. "|r")
            row.price:SetText("|cffffd100" .. e.count .. "|r")
            row.selected:Hide()
            return
        end
        row.name:SetText("  " .. Buy.Name(e) ..
            (e.suffix and e.suffix ~= "" and (" " .. e.suffix) or ""))
        row.price:SetText(Buy.Status(e) or ("<= " .. ns.MoneyString(e.maxPrice)))
        row.selected:SetShown(Buy.current ~= nil and Buy.current.entry == e)
    end)
    list:SetPoint("TOPLEFT", left, "TOPLEFT", 2, -26)
    list:SetPoint("BOTTOMRIGHT", left, "BOTTOMRIGHT", -2, 4)
    self.list = list
    self.empty = w.Label(left, "", "GameFontDisableSmall")
    self.empty:SetPoint("TOPLEFT", left, "TOPLEFT", 8, -30)
    self.empty:SetWidth(284)

    local right = CreateFrame("Frame", nil, panel)
    right:SetPoint("TOPLEFT", left, "TOPRIGHT", 6, 0)
    right:SetPoint("BOTTOMRIGHT", panel, "BOTTOMRIGHT", 0, 0)
    w.Background(right)
    local d = {}
    d.refresh = w.Button(right, "Refresh", 70, function() Buy:Refresh() end)
    d.refresh:SetPoint("TOPRIGHT", right, "TOPRIGHT", -6, -6)
    -- The budget left today and the profit still to make (2.0.0).
    d.budget = w.Line(right, "", "GameFontHighlightSmall")
    d.budget:SetPoint("TOPLEFT", right, "TOPLEFT", 10, -10)
    d.budget:SetPoint("TOPRIGHT", d.refresh, "TOPLEFT", -8, -4)
    d.name = w.Line(right, "Choose an item of the buy list.", "GameFontNormalLarge")
    d.name:SetPoint("TOPLEFT", right, "TOPLEFT", 10, -32)
    d.name:SetPoint("TOPRIGHT", right, "TOPRIGHT", -8, -32)
    d.limits = w.Label(right, "", "GameFontHighlight")
    d.limits:SetPoint("TOPLEFT", d.name, "BOTTOMLEFT", 0, -8)
    d.market = w.Label(right, "", "GameFontHighlight")
    d.market:SetPoint("TOPLEFT", d.limits, "BOTTOMLEFT", 0, -6)
    d.qtyLabel = w.Label(right, "Units", "GameFontNormal")
    d.qtyLabel:SetPoint("TOPLEFT", d.market, "BOTTOMLEFT", 0, -16)
    d.qty = w.NumberBox(right, 60)
    d.qty:SetPoint("LEFT", d.qtyLabel, "RIGHT", 10, 0)
    d.buy = w.Button(right, "Buy", 80, function() BuyUI:Say(Buy:Start(d.qty:GetText())) end)
    d.buy:SetPoint("LEFT", d.qty, "RIGHT", 10, 0)
    d.confirm = w.Button(right, "Confirm", 220, function() BuyUI:Say(Buy:Confirm()) end)
    d.confirm:SetPoint("TOPLEFT", d.qtyLabel, "BOTTOMLEFT", 0, -14)
    d.cancel = w.Button(right, "Cancel", 70, function() Buy:Cancel() end)
    d.cancel:SetPoint("LEFT", d.confirm, "RIGHT", 6, 0)
    d.message = w.Label(right, "", "GameFontHighlight")
    d.message:SetPoint("TOPLEFT", d.confirm, "BOTTOMLEFT", 0, -12)
    d.message:SetWidth(420)
    -- What the app knows about the item (Buy.InfoBlocks), as a card.
    d.info = ns.Card.New(right, 440)
    -- A top corner and a fixed width: with a "RIGHT" point too, the game
    -- would take its height from both and ignore what the card draws.
    d.info:SetPoint("TOPLEFT", d.message, "BOTTOMLEFT", 0, -14)
    d.info:SetWidth(440)
    d.help = w.Label(right, "Buy asks the game for the real price (stackable goods) or picks the"
        .. " cheapest listing (gear and other items); Confirm buys only at or under the price limit."
        .. " The app records the purchase (Portfolio) after /reload or logout.", "GameFontDisableSmall")
    d.help:SetPoint("BOTTOMLEFT", right, "BOTTOMLEFT", 10, 10)
    d.help:SetWidth(420)
    self.d = d

    local holder = CreateFrame("Frame", nil, ah)
    local tab = CreateFrame("Button", "PriceBrokerForeverBuyTab", holder, "AuctionHouseFrameTabTemplate")
    tab:SetText("Broker Buy")
    tab:SetScript("OnClick", function()
        if PlaySound and SOUNDKIT then
            PlaySound(SOUNDKIT.IG_CHARACTER_INFO_TAB)
        end
        BuyUI:ShowTab()
    end)
    if PanelTemplates_TabResize then
        PanelTemplates_TabResize(tab, 20, nil, 70)
    end
    if PanelTemplates_DeselectTab then
        PanelTemplates_DeselectTab(tab)
    end
    self.tab = tab
    ns.UI:PlaceTabs()
    hooksecurefunc(ah, "SetDisplayMode", function(_, displayMode)
        if displayMode ~= Buy.DISPLAY_MODE then
            BuyUI:HideTab()
        end
    end)
end

function BuyUI:Say(ok, message)
    Buy.lastMessage = message
    self:Refresh()
end

function BuyUI:ShowTab()
    local ah = AuctionHouseFrame
    ah:SetDisplayMode(Buy.DISPLAY_MODE)
    if PanelTemplates_SetTab then
        PanelTemplates_SetTab(ah, 0)
    end
    if PanelTemplates_SelectTab then
        PanelTemplates_SelectTab(self.tab)
    end
    ns.UI:PlaceTabs()
    ns.UI.RaiseOver(self.panel)
    self.panel:Show()
    self:Refresh()
end

function BuyUI:HideTab()
    if not self.panel then
        return
    end
    self.panel:Hide()
    if PanelTemplates_DeselectTab then
        PanelTemplates_DeselectTab(self.tab)
    end
end

function BuyUI:IsShown()
    return self.panel ~= nil and self.panel:IsShown()
end

function BuyUI:Refresh()
    if not self.panel then
        return
    end
    local market = ns.Data:CurrentMarket()
    local rows = Buy.Rows(market)
    local entries = 0
    for _, r in ipairs(rows) do
        entries = entries + (r.header and 0 or 1)
    end
    self.title:SetText(string.format("Buy list: %s (%d)", ns.Data.MarketName(market), entries))
    self.list:SetData(rows)
    rows = Buy.List(market)
    self.empty:SetText(#rows == 0 and ("Nothing to buy in this auction house. Add items in the"
        .. " app (Opportunities, right-click) or wait for a clear flip, then /reload.") or "")
    local d, s, p = self.d, Buy.current, Buy.pending
    d.budget:SetText(Buy.BudgetText(Buy.Budget(market)))
    d.confirm:Hide()
    d.cancel:Hide()
    if not s then
        d.name:SetText("Choose an item of the buy list.")
        d.limits:SetText("")
        d.market:SetText("")
        d.buy:Disable()
        d.message:SetText(Buy.lastMessage or "")
        d.info:Clear()
        return
    end
    local e = s.entry
    d.info:Render(Buy.InfoBlocks(e))
    d.name:SetText(Buy.Name(e) ..
        (e.suffix and e.suffix ~= "" and (" " .. e.suffix) or ""))
    local resell = e.resell and ("  ·  resell at " .. ns.MoneyString(e.resell)) or ""
    d.limits:SetText("Pay at most " .. ns.MoneyString(e.maxPrice) .. " each" ..
        (e.units and ("  ·  up to " .. Buy.Remaining(e) .. " units") or "") .. resell)
    if s.state ~= "done" then
        d.market:SetText(s.step == "direct" and "Searching the auction house..."
            or ("Searching the auction house by name (" .. (s.browseName or "?") .. ")..."))
    elseif #s.auctions == 0 then
        d.market:SetText(s.noAnswer and "|cffff8040The auction house did not answer. Click Refresh to try again.|r"
            or (s.others and e.suffix and e.suffix ~= "" and ("|cffff8040No \"" .. e.suffix
                .. "\" listed right now (other variants of this item are): nothing to buy.|r"))
            or "|cffff8040Not listed in this auction house right now: nothing to buy.|r")
    else
        local units, cost = Buy.UnderLimit(s.auctions, e.maxPrice)
        local cheapest = s.auctions[1] and s.auctions[1].unitPrice
        d.market:SetText(string.format("Listed at or under the limit: %d units (%s)  ·  cheapest %s",
            units, ns.MoneyString(cost), cheapest and ns.MoneyString(cheapest) or "-"))
        local left = e.units and Buy.Remaining(e)
        if s.isCommodity ~= false and (d.qty:GetText() == "" or self.qtyFor ~= e or self.qtyLeft ~= left) then
            local want = left and math.min(left, units) or units
            d.qty:SetText(tostring(want))
            self.qtyFor, self.qtyLeft = e, left
        end
    end
    local itemAuction = s.state == "done" and s.isCommodity == false and Buy.CheapestItemAuction(s) or nil
    if s.isCommodity == false then
        d.qtyLabel:Hide()
        d.qty:Hide()
    else
        d.qtyLabel:Show()
        d.qty:Show()
    end
    d.buy:SetEnabled(s.state == "done" and not p and not Buy.inflight and not Buy.OpenPurchase() and
        ((s.isCommodity == true and #s.auctions > 0) or itemAuction ~= nil))
    if p and p.state == "quoted" then
        if p.kind == "item" then
            d.confirm:SetText(string.format("Buy out %d for %s", p.quantity, ns.MoneyText(p.total)))
        else
            d.confirm:SetText(string.format("Confirm %d for %s", p.quantity, ns.MoneyText(p.total)))
        end
        d.confirm:Show()
        d.cancel:Show()
        local _, faction = ns.Data.SplitMarket(e.market)
        local keep = faction == "neutral" and 0.85 or 0.95   -- after the auction house cut
        local profit = e.resell and math.floor(p.quantity * e.resell * keep - p.total) or nil
        d.message:SetText(string.format("%s each.%s", ns.MoneyText(p.unitPrice),
            profit and ("  If they sell at the resale price: about " .. ns.MoneyText(math.max(profit, 0))
                .. (profit < 0 and " LOSS" or "") .. " after the cut.") or ""))
    elseif Buy.inflight and Buy.inflight.state == "buying" then
        d.message:SetText(string.format("Buying %d x %s: waiting for the game's answer.",
            Buy.inflight.quantity, Buy.Name(Buy.inflight.entry)))
    elseif Buy.OpenPurchase() then
        local o = Buy.OpenPurchase()
        d.message:SetText(string.format("|cffff8040The purchase of %d x %s is UNKNOWN: check your bags and"
            .. " mail, then type /pbf buy bought or /pbf buy failed.|r", o.quantity or 0, o.name or "?"))
    elseif Buy.lastMessage then
        d.message:SetText(Buy.lastMessage)
    elseif s.state == "done" and e.units and Buy.Remaining(e) == 0 then
        d.message:SetText("You already bought the units the app asked for.")
    elseif s.state == "done" and #s.auctions > 0 and not d.buy:IsEnabled() then
        d.message:SetText("Every listing costs more than your limit: Buy stays off. Refresh later.")
    elseif s.state == "done" and s.isCommodity == false and itemAuction then
        d.message:SetText(string.format("Buy picks the cheapest listing at or under your limit (%d for %s).",
            itemAuction.quantity, ns.MoneyText(itemAuction.buyout)))
    else
        d.message:SetText("")
    end
end

ns.On("AH_UI_LOADED", function()
    ns.UI:Build()
    BuyUI:Build()
end)
ns.On("AH_SHOW", function()
    ns.UI:Build()
    BuyUI:Build()
    Buy.lastMessage = nil
end)
ns.On("AH_CLOSED", function()
    BuyUI:HideTab()
end)
ns.On("BUY_UPDATED", function()
    if BuyUI:IsShown() then
        BuyUI:Refresh()
    end
end)
ns.On("SETTINGS_CHANGED", function(key)
    if (key == "market" or key == nil) and BuyUI:IsShown() then
        Buy:Select(nil)
    end
end)
