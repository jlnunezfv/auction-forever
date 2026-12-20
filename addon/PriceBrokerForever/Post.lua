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
    -- PR 4 (review P1-11): a number of its own for every post, kept across
    -- /reload, so the app can tell apart two posts of the same second, item,
    -- quantity and price.
    ns.db.postSeq = (ns.db.postSeq or 0) + 1
    log[#log + 1] = {
        seq = ns.db.postSeq,
        at = time(), itemID = item.itemID, suffix = item.suffix ~= "" and item.suffix or nil,
        name = item.name, quantity = p.quantity, unitPrice = p.unitPrice,
        duration = p.duration, suggested = p.suggested, deposit = p.deposit,
        market = (ns.Data:CurrentMarket()), realm = GetRealmName and GetRealmName() or nil,
        character = UnitName and UnitName("player") or nil, status = status,
        commodity = p.isCommodity or nil,
        lowest = m.lowest, ahState = m.ahState, others = m.others,
        appPrice = m.appPrice, sellWithin = m.sellWithin, priceMode = m.priceMode,
        -- PR 6 (review P0-18): the decision behind this post, by its id (made
        -- before the post was sent), and whether the journal was recording
        -- (1) or switched off (0): the app's coverage counts these posts
        decision = p.journal and p.journal.d or nil,
        journal = ns.Journal and (ns.Journal.CaptureOn() and 1 or 0) or nil,
    }
    while #log > ns.MAX_LOG do
        table.remove(log, 1)
    end
    p.postSeq = ns.db.postSeq
    -- PR 6: the decision behind this post (never stops the post: Journal.Write
    -- catches every error of its own)
    if ns.Journal and p.journal then
        -- "sent": the call returned without error; that the auction exists
        -- is only known from later evidence (Journal.Created, review P0-17)
        ns.Journal.Write(p, status == "posted" and "sent" or status)
    end
end

-- PR 6: a post that did not happen still closes its decision record.
local function Unsent(p, exec)
    if p and ns.Journal and p.journal then
        ns.Journal.Write(p, exec)
    end
end
Post.Unsent = Unsent

local function Send(p)
    Post.ownCall = true
    local ok, result
    if p.isCommodity then
        ok, result = pcall(C_AuctionHouse.PostCommodity, p.location, p.duration, p.quantity, p.unitPrice)
    else
        ok, result = pcall(C_AuctionHouse.PostItem, p.location, p.duration, p.quantity, nil, p.unitPrice)
    end
    Post.ownCall = false
    if not ok then
        error(result, 0)
    end
    return result
end

local function Confirm(p)
    Post.ownCall = true
    local ok, err
    if p.isCommodity then
        ok, err = pcall(C_AuctionHouse.ConfirmPostCommodity, p.location, p.duration, p.quantity, p.unitPrice)
    else
        ok, err = pcall(C_AuctionHouse.ConfirmPostItem, p.location, p.duration, p.quantity, nil, p.unitPrice)
    end
    Post.ownCall = false
    if not ok then
        error(err, 0)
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

-- flipTarget: the flip's original target when you chose it with the "Flip
-- price" button (the journal records that choice, report 45 decision 12).
function Post:Post(item, quantity, unitPrice, durationIndex, suggested, rec, flipTarget)
    local p, why = Post.Plan(item, quantity, unitPrice, durationIndex, suggested)
    if not p then
        return false, why
    end
    p.flipTarget = flipTarget
    quantity, unitPrice = p.quantity, p.unitPrice
    -- The cheapest other auction now (read before posting: ours joins the list).
    p.market = Post.Market(item)
    -- PR 6: what the decision rests on, read now (before the post changes the
    -- auctions on screen). Only reads; any error inside is caught.
    if ns.Journal then
        p.journal = ns.Journal.Capture(p, rec)
    end
    local sent, needsConfirmation = pcall(Send, p)
    if not sent then
        Unsent(p, "error:" .. tostring(needsConfirmation))
        error(needsConfirmation, 0)
    end
    if ns.settings.rememberPrices then
        ns.db.lastPrices[item.key] = { price = unitPrice, at = time() }
    end
    if needsConfirmation then
        -- The game shows its own warning dialog (AUCTION_HOUSE_POST_WARNING);
        -- accepting it confirms this post (see HookWarningDialog).
        p.at = time()
        Unsent(self.pending, "replaced")   -- a post still waiting for its dialog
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
            local ok, err = pcall(Confirm, p)
            if not ok then
                Unsent(p, "error:" .. tostring(err))
                error(err, 0)
            end
            ns.Fire("POSTED", p)
            ns.Fire("POST_SENT", p)
            return
        end
        Unsent(p, "expired")
        if onAccept then
            return onAccept(...)
        end
    end
    dialog.OnCancel = function(...)
        Unsent(Post.pending, "cancelled")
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
    Unsent(Post.pending, "expired")
    Post.pending = nil
end)

-- The game names the auction it created (AUCTION_HOUSE_AUCTION_CREATED
-- gives only the id): kept with the OLDEST post of the log that has none yet
-- and was posted in the last ID_WINDOW seconds (PR 4, finding A5-04: the
-- newest one swapped the ids of two quick posts), so the app pairs the post
-- with its mailbox result by auction (2026-12 review T4).
-- FIFO assumes the game answers in the order the posts were sent and that
-- nothing else posted meanwhile; it cannot be checked. So every id says how
-- it was matched (idMatch), and the app trusts only the unambiguous ones:
--   "single"    one post was waiting and nothing else posted meanwhile
--   "same"      several were waiting, all the same item, quantity and price
--               (whichever auction it is, the post's facts are the same)
--   "fifo"      several different posts were waiting: the oldest got it
--   "foreign"   the Blizzard tabs or another addon posted in the window
Post.ID_WINDOW = 60

local function SamePost(a, b)
    return a.itemID == b.itemID and (a.suffix or "") == (b.suffix or "")
        and a.quantity == b.quantity and a.unitPrice == b.unitPrice
end

function Post.NoteAuctionID(auctionID, now)
    local log = ns.db and ns.db.postLog
    if not (log and auctionID) then
        return false
    end
    now = now or time()
    local waiting, guessed = {}, {}
    for i = #log, 1, -1 do
        local e = log[i]
        if now - (e.at or 0) > Post.ID_WINDOW then
            break
        end
        if e.status == "posted" and not e.auctionID then
            table.insert(waiting, 1, e)   -- oldest first
        elseif e.status == "posted" and e.idMatch and e.idMatch ~= "single" then
            guessed[#guessed + 1] = e     -- an earlier guess of this burst (same, fifo, foreign)
        end
    end
    local e = waiting[1]
    if not e then
        return false
    end
    local match = "single"
    for i = 2, #waiting do
        if SamePost(waiting[i], e) then
            match = match == "single" and "same" or match
        else
            match = "fifo"
        end
    end
    -- the last post of a burst is only as sure as the guesses before it: an
    -- identical post given an id a moment ago makes this one "same" too
    -- (either id could be either post), never "single" (PR 6 review P0-17b)
    for _, g in ipairs(guessed) do
        if SamePost(g, e) then
            match = match == "single" and "same" or match
        else
            match = "fifo"
        end
    end
    if Post.foreignAt and now - Post.foreignAt <= Post.ID_WINDOW then
        match = "foreign"
    end
    e.auctionID = auctionID
    e.idMatch = match
    if ns.Journal then   -- PR 6: confirms the decision only when "single"
        ns.Journal.Created(e, auctionID, match, now)
    end
    return true
end

-- A post sent by the Blizzard tabs or another addon (not by Post.Send /
-- Confirm): its created auction can arrive in our window.
function Post.HookForeign()
    if Post.hooked or not (hooksecurefunc and C_AuctionHouse) then
        return
    end
    Post.hooked = true
    for _, name in ipairs({ "PostItem", "PostCommodity", "ConfirmPostItem", "ConfirmPostCommodity" }) do
        if type(C_AuctionHouse[name]) == "function" then
            hooksecurefunc(C_AuctionHouse, name, function()
                if not Post.ownCall then
                    Post.foreignAt = time()
                end
            end)
        end
    end
end
ns.On("DB_READY", Post.HookForeign)

ns.RegisterEvent("AUCTION_HOUSE_AUCTION_CREATED", function(_, auctionID)
    Post.NoteAuctionID(auctionID)
    ns.Fire("AUCTION_CREATED")
end)
