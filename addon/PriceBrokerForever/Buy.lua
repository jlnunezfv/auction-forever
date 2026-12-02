-- Price Broker Forever: the "Broker Buy" tab, the buy list of the Auction
-- Forever app (flips and the items you added in the app).
--
--   +------------------+---------------------------------------------+
--   | the buy list of  | the selected item: most to pay, resale,     |
--   | this market      | units listed at or under the most to pay,   |
--   |                  | Buy (quote) -> Confirm (the real price)     |
--   +------------------+---------------------------------------------+
--
-- Buying is in two clicks: "Buy" asks the game for the price of the units
-- (StartCommoditiesPurchase), "Confirm" buys them only when the price the
-- game quotes is at most the price limit. Purchases are logged in
-- PriceBrokerForeverDB.buyLog for the app (cost of your holdings, profit).
-- Only commodities (stackable goods) can be bought here; for other items the
-- tab shows the cheapest listings, to be bought in the game's Buy tab.
local _, ns = ...

local Buy = {}
ns.Buy = Buy

Buy.DISPLAY_MODE = {}
Buy.MAX_LOG = 500
Buy.current = nil    -- { entry, itemKey, state, isCommodity, auctions }
Buy.pending = nil    -- { entry, quantity, unitPrice, total, state }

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

-- The buy list for a market (default: the one in use).
function Buy.List(market)
    local app = ns.Data:App()
    local out = {}
    market = market or ns.Data:CurrentMarket()
    for _, e in ipairs(app and app.shopping or {}) do
        if e.market == market then
            out[#out + 1] = e
        end
    end
    table.sort(out, function(a, b)
        if (a.source == "list") ~= (b.source == "list") then
            return a.source == "list"
        end
        return Buy.Name(a) < Buy.Name(b)
    end)
    return out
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

local function Send()
    local s = Buy.current
    if not s or s.state ~= "waiting" or not ns.ahOpen then
        return
    end
    if C_AuctionHouse.IsThrottledMessageSystemReady and not C_AuctionHouse.IsThrottledMessageSystemReady() then
        return
    end
    s.state = "searching"
    C_AuctionHouse.SendSearchQuery(s.itemKey, Sorts(), true)
    ns.Fire("BUY_UPDATED")
end

function Buy:Select(entry)
    self.pending = nil
    if not entry then
        self.current = nil
        ns.Fire("BUY_UPDATED")
        return
    end
    self.current = { entry = entry, itemKey = ItemKey(entry), state = "waiting", auctions = {} }
    ns.Fire("BUY_UPDATED")
    Send()
end

function Buy:Refresh()
    if self.current then
        self:Select(self.current.entry)
    end
end

-- Step 1: ask the game for the price of `quantity` units.
function Buy:Start(quantity)
    local s = self.current
    if not (s and ns.ahOpen) then
        return false, "Open the auction house first."
    end
    if s.isCommodity == false then
        return false, "This item is not a commodity: buy it in the game's Buy tab."
    end
    quantity = math.floor(tonumber(quantity) or 0)
    if quantity < 1 then
        return false, "Type how many to buy."
    end
    self.pending = { entry = s.entry, quantity = quantity, state = "quoting", at = time() }
    C_AuctionHouse.StartCommoditiesPurchase(s.entry.itemID, quantity)
    ns.Fire("BUY_UPDATED")
    return true, "Asking the game for the price..."
end

-- Step 2: buy at the quoted price (only when it is within the limit).
function Buy:Confirm()
    local p = self.pending
    if not (p and p.state == "quoted") then
        return false, "Click Buy first."
    end
    if p.unitPrice > p.entry.maxPrice then
        return false, "The price went over your limit."
    end
    p.state = "buying"
    C_AuctionHouse.ConfirmCommoditiesPurchase(p.entry.itemID, p.quantity)
    ns.Fire("BUY_UPDATED")
    return true, "Buying..."
end

function Buy:Cancel()
    if self.pending and self.pending.state == "quoted" and C_AuctionHouse.CancelCommoditiesPurchase then
        C_AuctionHouse.CancelCommoditiesPurchase()
    end
    self.pending = nil
    ns.Fire("BUY_UPDATED")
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

-- Units still to buy of an entry with a unit limit: its units minus what was
-- bought of it in this tab since the app made the entry (e.since; entries
-- without it keep their units). nil = no limit.
function Buy.Remaining(e)
    if not e.units or not e.since then
        return e.units
    end
    local bought = 0
    for _, b in ipairs(ns.db and ns.db.buyLog or {}) do
        if b.itemID == e.itemID and b.source == e.source and (b.at or 0) >= (e.since or 0) then
            bought = bought + (b.quantity or 0)
        end
    end
    return math.max(0, e.units - bought)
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

-- Game events -------------------------------------------------------------------------

ns.RegisterEvent("COMMODITY_SEARCH_RESULTS_UPDATED", function(_, itemID)
    local s = Buy.current
    if not (s and s.entry.itemID == itemID) then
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
    s.isCommodity, s.auctions, s.state, s.at = true, auctions, "done", time()
    ns.Fire("BUY_UPDATED")
end)

ns.RegisterEvent("ITEM_SEARCH_RESULTS_UPDATED", function(_, itemKey)
    local s = Buy.current
    if not (s and itemKey and itemKey.itemID == s.entry.itemID) then
        return
    end
    local auctions = {}
    for i = 1, C_AuctionHouse.GetNumItemSearchResults(itemKey) do
        local r = C_AuctionHouse.GetItemSearchResultInfo(itemKey, i)
        if r and r.buyoutAmount then
            local q = r.quantity or 1
            auctions[#auctions + 1] = { unitPrice = math.floor(r.buyoutAmount / math.max(1, q)),
                                        quantity = q, mine = r.containsOwnerItem or false }
        end
    end
    table.sort(auctions, function(a, b) return a.unitPrice < b.unitPrice end)
    s.isCommodity, s.auctions, s.state, s.at = false, auctions, "done", time()
    ns.Fire("BUY_UPDATED")
end)

ns.RegisterEvent("AUCTION_HOUSE_THROTTLED_SYSTEM_READY", Send)

ns.RegisterEvent("COMMODITY_PRICE_UPDATED", function(_, unitPrice, totalPrice)
    local p = Buy.pending
    if not (p and p.state == "quoting") then
        return
    end
    p.unitPrice, p.total, p.state = unitPrice, totalPrice, "quoted"
    if unitPrice > p.entry.maxPrice then
        p.message = string.format("The cheapest %d cost %s each, over your limit of %s: not bought.",
            p.quantity, ns.MoneyText(unitPrice), ns.MoneyText(p.entry.maxPrice))
        Buy.lastMessage = p.message
        Buy:Cancel()
        return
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

ns.RegisterEvent("COMMODITY_PURCHASE_SUCCEEDED", function()
    local p = Buy.pending
    if not (p and p.state == "buying") then
        return
    end
    Buy.Log(p.entry, p.quantity, p.unitPrice)
    Buy.lastMessage = string.format("Bought %d x %s at %s each.", p.quantity, Buy.Name(p.entry),
        ns.MoneyText(p.unitPrice))
    ns.Print(Buy.lastMessage)
    Buy.pending = nil
    Buy:Refresh()
end)

ns.RegisterEvent("COMMODITY_PURCHASE_FAILED", function()
    if Buy.pending and Buy.pending.state == "buying" then
        Buy.lastMessage = "The purchase failed (someone may have bought the units first)."
        Buy.pending = nil
        Buy:Refresh()
    end
end)

ns.On("AH_CLOSED", function()
    Buy.current, Buy.pending = nil, nil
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
        row:SetScript("OnClick", function(self) Buy:Select(self.entry) end)
        return row
    end, function(row, e)
        row.entry = e
        local tag = (e.source == "flip" and "|cff9d9d9d(flip)|r ")
            or (e.source == "craft" and "|cff66bbff(craft)|r ") or ""
        row.name:SetText(tag .. Buy.Name(e) ..
            (e.suffix and e.suffix ~= "" and (" " .. e.suffix) or ""))
        row.price:SetText("<= " .. ns.MoneyString(e.maxPrice))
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
    d.name = w.Label(right, "Choose an item of the buy list.", "GameFontNormalLarge")
    d.name:SetPoint("TOPLEFT", right, "TOPLEFT", 10, -10)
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
    d.refresh = w.Button(right, "Refresh", 70, function() Buy:Refresh() end)
    d.refresh:SetPoint("TOPRIGHT", right, "TOPRIGHT", -6, -6)
    d.message = w.Label(right, "", "GameFontHighlight")
    d.message:SetPoint("TOPLEFT", d.confirm, "BOTTOMLEFT", 0, -12)
    d.message:SetWidth(420)
    d.help = w.Label(right, "Buy asks the game for the real price of the units; Confirm buys"
        .. " them only when it is at most the price limit. The app records the purchase"
        .. " (Portfolio) after /reload or logout.", "GameFontDisableSmall")
    d.help:SetPoint("BOTTOMLEFT", right, "BOTTOMLEFT", 10, 10)
    d.help:SetWidth(420)
    self.d = d

    local holder = CreateFrame("Frame", nil, ah)
    local tab = CreateFrame("Button", "PriceBrokerForeverBuyTab", holder, "AuctionHouseFrameTabTemplate")
    tab:SetText("Broker Buy")
    tab:SetPoint("LEFT", ns.UI.tab, "RIGHT", -15, 0)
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
    local rows = Buy.List(market)
    self.title:SetText(string.format("Buy list: %s (%d)", ns.Data.MarketName(market), #rows))
    self.list:SetData(rows)
    self.empty:SetText(#rows == 0 and ("Nothing to buy in this auction house. Add items in the"
        .. " app (Opportunities, right-click) or wait for a clear flip, then /reload.") or "")
    local d, s, p = self.d, Buy.current, Buy.pending
    d.confirm:Hide()
    d.cancel:Hide()
    if not s then
        d.name:SetText("Choose an item of the buy list.")
        d.limits:SetText("")
        d.market:SetText("")
        d.buy:Disable()
        d.message:SetText(Buy.lastMessage or "")
        return
    end
    local e = s.entry
    d.name:SetText(Buy.Name(e) ..
        (e.suffix and e.suffix ~= "" and (" " .. e.suffix) or ""))
    local resell = e.resell and ("  ·  resell at " .. ns.MoneyString(e.resell)) or ""
    d.limits:SetText("Pay at most " .. ns.MoneyString(e.maxPrice) .. " each" ..
        (e.units and ("  ·  up to " .. Buy.Remaining(e) .. " units") or "") .. resell)
    if s.state ~= "done" then
        d.market:SetText("Searching the auction house...")
    else
        local units, cost = Buy.UnderLimit(s.auctions, e.maxPrice)
        local cheapest = s.auctions[1] and s.auctions[1].unitPrice
        d.market:SetText(string.format("Listed at or under the limit: %d units (%s)  ·  cheapest %s",
            units, ns.MoneyString(cost), cheapest and ns.MoneyString(cheapest) or "-"))
        if d.qty:GetText() == "" or self.qtyFor ~= e then
            local want = e.units and math.min(Buy.Remaining(e), units) or units
            d.qty:SetText(tostring(want))
            self.qtyFor = e
        end
    end
    d.buy:SetEnabled(s.state == "done" and s.isCommodity ~= false and not p)
    if p and p.state == "quoted" then
        d.confirm:SetText(string.format("Confirm %d for %s", p.quantity, ns.MoneyText(p.total)))
        d.confirm:Show()
        d.cancel:Show()
        local _, faction = ns.Data.SplitMarket(e.market)
        local keep = faction == "neutral" and 0.85 or 0.95   -- after the auction house cut
        local profit = e.resell and math.floor(p.quantity * e.resell * keep - p.total) or nil
        d.message:SetText(string.format("%s each.%s", ns.MoneyText(p.unitPrice),
            profit and ("  If they sell at the resale price: about " .. ns.MoneyText(math.max(profit, 0))
                .. (profit < 0 and " LOSS" or "") .. " after the cut.") or ""))
    elseif s.isCommodity == false then
        d.message:SetText("This item is not a commodity: buy it in the game's Buy tab"
            .. " (search its name). Listings at or under the limit are counted above.")
    else
        d.message:SetText(Buy.lastMessage or "")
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
