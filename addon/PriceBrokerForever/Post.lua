-- Price Broker Forever: posting auctions.
local _, ns = ...

local Post = {}
ns.Post = Post

Post.pending = nil   -- a post waiting for the game's "are you sure?" dialog

-- Finds a bag slot holding the item again (slots change after each post).
function Post.FindLocation(item)
    for _, scanned in ipairs(ns.Bags:Scan()) do
        if scanned.key == item.key then
            return scanned.location, scanned.count
        end
    end
    return nil, 0
end

function Post.Deposit(item, location, durationIndex, quantity, isCommodity)
    if not (C_AuctionHouse and location) then
        return nil
    end
    local ok, deposit
    if isCommodity then
        ok, deposit = pcall(C_AuctionHouse.CalculateCommodityDeposit, item.itemID, durationIndex, quantity)
    else
        ok, deposit = pcall(C_AuctionHouse.CalculateItemDeposit, location, durationIndex, quantity)
    end
    return ok and deposit or nil
end

-- What the auction house showed when the item was posted, for the app's
-- "Selling results" (extra margin over the cheapest auction):
--   lowest    the cheapest unit price of the other sellers (nil: none listed
--             or the search had not answered yet),
--   ahState   "done" (the search had answered: lowest is reliable),
--             "searching" (it had not) or "none" (no search of this item),
--   others    units the other sellers had on sale,
--   appPrice  the app's recommended price for "Sell within", and the price
--             mode and "Sell within" hours used.
function Post.Market(item)
    local s = ns.Search.current
    local info = { ahState = "none" }
    if s and s.item and s.item.key == item.key then
        info.ahState = s.state == "done" and "done" or "searching"
        if s.state == "done" then
            info.lowest = ns.Data.LowestCompetitor(s.auctions)
            local units = 0
            for _, a in ipairs(s.auctions or {}) do
                if not a.mine then
                    units = units + (a.quantity or 0)
                end
            end
            info.others = units
        end
    end
    local hours = ns.settings.sellWithin or 8
    info.appPrice = ns.Data.AppPrice(item.entry, hours)
    info.sellWithin = hours
    info.priceMode = ns.settings.priceMode
    return info
end

local function Log(p, status)
    local item, m = p.item, p.market or {}
    local log = ns.db.postLog
    log[#log + 1] = {
        at = time(), itemID = item.itemID, suffix = item.suffix ~= "" and item.suffix or nil,
        name = item.name, quantity = p.quantity, unitPrice = p.unitPrice,
        duration = p.duration, suggested = p.suggested, deposit = p.deposit,
        market = (ns.Data:CurrentMarket()), realm = GetRealmName and GetRealmName() or nil,
        character = UnitName and UnitName("player") or nil, status = status,
        commodity = p.isCommodity or nil,
        lowest = m.lowest, ahState = m.ahState, others = m.others,
        appPrice = m.appPrice, sellWithin = m.sellWithin, priceMode = m.priceMode,
    }
    while #log > ns.MAX_LOG do
        table.remove(log, 1)
    end
end

local function Send(p)
    if p.isCommodity then
        return C_AuctionHouse.PostCommodity(p.location, p.duration, p.quantity, p.unitPrice)
    end
    return C_AuctionHouse.PostItem(p.location, p.duration, p.quantity, nil, p.unitPrice)
end

local function Confirm(p)
    if p.isCommodity then
        C_AuctionHouse.ConfirmPostCommodity(p.location, p.duration, p.quantity, p.unitPrice)
    else
        C_AuctionHouse.ConfirmPostItem(p.location, p.duration, p.quantity, nil, p.unitPrice)
    end
    Log(p, "posted")
end

-- Posts `quantity` of `item` at `unitPrice` copper each. Returns true when
-- the post was sent (or is waiting for the game's confirmation), or false
-- and the reason.
-- What a post of `item` would send (the checks of Post:Post), or nil and
-- why. Only reads: also used by the dry run /pbf diag post (Diag.lua).
function Post.Plan(item, quantity, unitPrice, durationIndex, suggested)
    if not ns.ahOpen then
        return nil, "The auction house is closed."
    end
    unitPrice = ns.RoundPrice(unitPrice)
    if not unitPrice or unitPrice <= 0 then
        return nil, "Type a price first."
    end
    local location, count = Post.FindLocation(item)
    if not location then
        return nil, "The item is no longer in your bags."
    end
    quantity = math.floor(tonumber(quantity) or 0)
    if quantity < 1 then
        return nil, "Type how many to sell."
    end
    if quantity > count then
        quantity = count
    end
    local p = {
        item = item, location = location, duration = durationIndex, quantity = quantity,
        unitPrice = unitPrice, isCommodity = ns.Search.IsCommodity(location), suggested = suggested,
    }
    -- The deposit of the whole stack, read before posting (lost when it does
    -- not sell; the app uses it for the gold per hour of re-posting).
    p.deposit = Post.Deposit(item, location, durationIndex, quantity, p.isCommodity)
    return p
end

function Post:Post(item, quantity, unitPrice, durationIndex, suggested)
    local p, why = Post.Plan(item, quantity, unitPrice, durationIndex, suggested)
    if not p then
        return false, why
    end
    quantity, unitPrice = p.quantity, p.unitPrice
    -- The cheapest other auction now (read before posting: ours joins the list).
    p.market = Post.Market(item)
    local needsConfirmation = Send(p)
    if ns.settings.rememberPrices then
        ns.db.lastPrices[item.key] = { price = unitPrice, at = time() }
    end
    if needsConfirmation then
        -- The game shows its own warning dialog (AUCTION_HOUSE_POST_WARNING);
        -- accepting it confirms this post (see HookWarningDialog).
        p.at = time()
        self.pending = p
        return true, "Confirm the post in the game's dialog."
    end
    Log(p, "posted")
    ns.Fire("POST_SENT", p)
    return true, string.format("Posted %d x %s at %s each.", quantity, item.name or "?", ns.MoneyText(unitPrice))
end

-- The game's warning dialog confirms the posts of its own Sell tab. Make it
-- confirm ours when one is waiting.
function Post.HookWarningDialog()
    local dialog = StaticPopupDialogs and StaticPopupDialogs["AUCTION_HOUSE_POST_WARNING"]
    if not dialog or dialog.priceBrokerHooked then
        return
    end
    local onAccept, onCancel = dialog.OnAccept, dialog.OnCancel
    dialog.OnAccept = function(...)
        local p = Post.pending
        Post.pending = nil
        if p and time() - (p.at or 0) < 120 then
            Confirm(p)
            ns.Fire("POSTED", p)
            ns.Fire("POST_SENT", p)
            return
        end
        if onAccept then
            return onAccept(...)
        end
    end
    dialog.OnCancel = function(...)
        Post.pending = nil
        if onCancel then
            return onCancel(...)
        end
    end
    dialog.priceBrokerHooked = true
end

ns.On("AH_UI_LOADED", Post.HookWarningDialog)
ns.On("AH_SHOW", Post.HookWarningDialog)
ns.On("AH_CLOSED", function()
    Post.pending = nil
end)

-- The game names the auction it created: kept with the newest post of the
-- log that has none yet (posted in the last minute), so the app pairs the
-- post with its mailbox result by auction (2026-12 review T4).
function Post.NoteAuctionID(auctionID, now)
    local log = ns.db and ns.db.postLog
    if not (log and auctionID) then
        return false
    end
    now = now or time()
    for i = #log, 1, -1 do
        local e = log[i]
        if now - (e.at or 0) > 60 then
            break
        end
        if e.status == "posted" and not e.auctionID then
            e.auctionID = auctionID
            return true
        end
    end
    return false
end

ns.RegisterEvent("AUCTION_HOUSE_AUCTION_CREATED", function(_, auctionID)
    Post.NoteAuctionID(auctionID)
    ns.Fire("AUCTION_CREATED")
end)
