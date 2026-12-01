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

local function Log(item, quantity, unitPrice, durationIndex, suggested, status, deposit)
    local log = ns.db.postLog
    log[#log + 1] = {
        at = time(), itemID = item.itemID, suffix = item.suffix ~= "" and item.suffix or nil,
        name = item.name, quantity = quantity, unitPrice = unitPrice,
        duration = durationIndex, suggested = suggested, deposit = deposit,
        market = (ns.Data:CurrentMarket()), realm = GetRealmName and GetRealmName() or nil,
        character = UnitName and UnitName("player") or nil, status = status,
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
    Log(p.item, p.quantity, p.unitPrice, p.duration, p.suggested, "posted", p.deposit)
end

-- Posts `quantity` of `item` at `unitPrice` copper each. Returns true when
-- the post was sent (or is waiting for the game's confirmation), or false
-- and the reason.
function Post:Post(item, quantity, unitPrice, durationIndex, suggested)
    if not ns.ahOpen then
        return false, "The auction house is closed."
    end
    unitPrice = ns.RoundPrice(unitPrice)
    if not unitPrice or unitPrice <= 0 then
        return false, "Type a price first."
    end
    local location, count = Post.FindLocation(item)
    if not location then
        return false, "The item is no longer in your bags."
    end
    quantity = math.floor(tonumber(quantity) or 0)
    if quantity < 1 then
        return false, "Type how many to sell."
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
    Log(item, quantity, unitPrice, durationIndex, suggested, "posted", p.deposit)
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

ns.RegisterEvent("AUCTION_HOUSE_AUCTION_CREATED", function()
    ns.Fire("AUCTION_CREATED")
end)
