-- Price Broker Forever: the "Price Broker" tab of the auction house window.
--
--   +----------------------------------------------------------------+
--   | settings: market, sell within, duration, price mode, undercut  |
--   +------------------+---------------------------------------------+
--   | your bags,       | the selected item: app prices, the current  |
--   | grouped by class | auctions, quantity, price (filled in), Post |
--   +------------------+---------------------------------------------+
--
-- Built from plain frames and the most basic Blizzard templates only
-- (buttons, check boxes, input boxes, the auction house tab), so it does not
-- depend on UI templates that may differ in WoW: Forever.
local _, ns = ...

local UI = {}
ns.UI = UI

UI.DISPLAY_MODE = {}     -- our own auction house display mode (shows no Blizzard frame)
local ROW_HEIGHT = 18
local LIST_WIDTH = 270
local AUCTION_ROWS = 7     -- rows of the current auctions list (the info card takes the rest)
local QUALITY_FALLBACK = { [0] = "ff9d9d9d", "ffffffff", "ff1eff00", "ff0070dd", "ffa335ee", "ffff8000" }

local function QualityColor(quality)
    if ITEM_QUALITY_COLORS and quality and ITEM_QUALITY_COLORS[quality] and ITEM_QUALITY_COLORS[quality].hex then
        return ITEM_QUALITY_COLORS[quality].hex
    end
    return "|c" .. (QUALITY_FALLBACK[quality or 1] or "ffffffff")
end

local function DurationLabel(index)
    local text = ({ AUCTION_DURATION_ONE, AUCTION_DURATION_TWO, AUCTION_DURATION_THREE })[index]
    return text or ({ "2 h", "8 h", "24 h" })[index]
end

local function TimeLeftText(a)
    if a.timeLeftSeconds then
        return ns.FormatAge(a.timeLeftSeconds)
    end
    local bands = { [0] = "< 30 min", "30 min - 2 h", "2 - 12 h", "> 12 h" }
    return a.timeLeft and bands[a.timeLeft] or "?"
end

-- Small widgets ------------------------------------------------------------------

local function Background(frame, alpha)
    local tex = frame:CreateTexture(nil, "BACKGROUND")
    tex:SetAllPoints()
    tex:SetColorTexture(0, 0, 0, alpha or 0.35)
    return tex
end

local function Label(parent, text, template)
    local fs = parent:CreateFontString(nil, "OVERLAY", template or "GameFontNormalSmall")
    fs:SetText(text or "")
    fs:SetJustifyH("LEFT")
    return fs
end

local function Button(parent, text, width, onClick)
    local b = CreateFrame("Button", nil, parent, "UIPanelButtonTemplate")
    b:SetSize(width or 60, 20)
    b:SetText(text)
    b:SetScript("OnClick", onClick)
    return b
end

-- A row of buttons where one is selected (like radio buttons).
local function Segmented(parent, choices, get, set)
    local group = { buttons = {} }
    local previous
    for i, choice in ipairs(choices) do
        local b = Button(parent, choice.text, choice.width or 44, function()
            set(choice.value)
        end)
        if previous then
            b:SetPoint("LEFT", previous, "RIGHT", 2, 0)
        end
        b.value = choice.value
        group.buttons[i] = b
        previous = b
    end
    function group:SetPoint(...)
        self.buttons[1]:SetPoint(...)
    end
    function group:Refresh()
        local current = get()
        for _, b in ipairs(self.buttons) do
            if b.value == current then
                b:LockHighlight()
            else
                b:UnlockHighlight()
            end
        end
    end
    function group:Last()
        return self.buttons[#self.buttons]
    end
    return group
end

local function CheckBox(parent, text, get, set)
    local cb = CreateFrame("CheckButton", nil, parent, "UICheckButtonTemplate")
    cb:SetSize(22, 22)
    cb.label = Label(cb, text, "GameFontHighlightSmall")
    cb.label:SetPoint("LEFT", cb, "RIGHT", 0, 1)
    cb:SetScript("OnClick", function(self)
        set(self:GetChecked() and true or false)
    end)
    function cb:Refresh()
        self:SetChecked(get() and true or false)
    end
    return cb
end

local function NumberBox(parent, width, onChanged)
    local eb = CreateFrame("EditBox", nil, parent, "InputBoxTemplate")
    eb:SetSize(width, 18)
    eb:SetAutoFocus(false)
    eb:SetNumeric(true)
    eb:SetScript("OnEnterPressed", function(self) self:ClearFocus() end)
    eb:SetScript("OnEscapePressed", function(self) self:ClearFocus() end)
    eb:SetScript("OnTextChanged", function(self, userInput)
        if userInput and onChanged then
            onChanged(self)
        end
    end)
    return eb
end

-- Gold / silver / copper boxes.
local function MoneyInput(parent, onChanged)
    local m = {}
    local previous
    for _, part in ipairs({ { "gold", 60, "g" }, { "silver", 26, "s" }, { "copper", 26, "c" } }) do
        local eb = NumberBox(parent, part[2], onChanged)
        eb:SetMaxLetters(part[1] == "gold" and 7 or 2)
        local unit = Label(parent, part[3], "GameFontHighlightSmall")
        unit:SetPoint("LEFT", eb, "RIGHT", 2, 0)
        if previous then
            eb:SetPoint("LEFT", previous, "RIGHT", 14, 0)
        end
        m[part[1]] = eb
        previous = unit
    end
    function m:SetPoint(...)
        self.gold:SetPoint(...)
    end
    function m:Get()
        local g = tonumber(self.gold:GetText()) or 0
        local s = tonumber(self.silver:GetText()) or 0
        local c = tonumber(self.copper:GetText()) or 0
        local total = g * 10000 + s * 100 + c
        return total > 0 and total or nil
    end
    function m:Set(copper)
        if not copper then
            self.gold:SetText("")
            self.silver:SetText("")
            self.copper:SetText("")
            return
        end
        self.gold:SetText(tostring(math.floor(copper / 10000)))
        self.silver:SetText(tostring(math.floor(copper / 100) % 100))
        self.copper:SetText(tostring(copper % 100))
    end
    return m
end

-- A list that shows `numRows` rows and scrolls with the mouse wheel or the
-- bar on its right.
local function ScrollList(parent, numRows, createRow, updateRow)
    local list = CreateFrame("Frame", nil, parent)
    list.rows, list.data, list.offset = {}, {}, 0
    for i = 1, numRows do
        local row = createRow(list, i)
        row:SetPoint("TOPLEFT", list, "TOPLEFT", 0, -(i - 1) * ROW_HEIGHT)
        row:SetPoint("RIGHT", list, "RIGHT", -14, 0)
        row:SetHeight(ROW_HEIGHT)
        list.rows[i] = row
    end
    local bar = CreateFrame("Slider", nil, list)
    bar:SetOrientation("VERTICAL")
    bar:SetWidth(10)
    bar:SetPoint("TOPRIGHT", list, "TOPRIGHT", 0, 0)
    bar:SetPoint("BOTTOMRIGHT", list, "BOTTOMRIGHT", 0, 0)
    bar:SetThumbTexture("Interface\\Buttons\\UI-ScrollBar-Knob")
    Background(bar, 0.4)
    bar:SetMinMaxValues(0, 0)
    bar:SetValueStep(1)
    bar:SetScript("OnValueChanged", function(_, value)
        value = math.floor(value + 0.5)
        if value ~= list.offset then
            list.offset = value
            list:Update()
        end
    end)
    list.bar = bar
    list:EnableMouseWheel(true)
    list:SetScript("OnMouseWheel", function(_, delta)
        bar:SetValue(math.max(0, list.offset - delta * 3))
    end)
    function list:SetData(data)
        self.data = data or {}
        local maxOffset = math.max(0, #self.data - numRows)
        self.bar:SetMinMaxValues(0, maxOffset)
        if self.offset > maxOffset then
            self.offset = maxOffset
        end
        self.bar:SetValue(self.offset)
        self:Update()
    end
    function list:Update()
        for i, row in ipairs(self.rows) do
            local entry = self.data[i + self.offset]
            if entry then
                updateRow(row, entry)
                row:Show()
            else
                row:Hide()
            end
        end
    end
    return list
end

-- Shared with the Buy tab (Buy.lua).
ns.Widgets = { Background = Background, Label = Label, Button = Button, NumberBox = NumberBox,
               MoneyInput = MoneyInput, ScrollList = ScrollList, QualityColor = QualityColor,
               ROW_HEIGHT = ROW_HEIGHT }

-- Settings bar -------------------------------------------------------------------

function UI:CreateSettingsBar(panel)
    local bar = CreateFrame("Frame", nil, panel)
    bar:SetPoint("TOPLEFT", panel, "TOPLEFT", 0, 0)
    bar:SetPoint("TOPRIGHT", panel, "TOPRIGHT", 0, 0)
    bar:SetHeight(54)
    Background(bar)
    self.settingsBar = bar
    local s = ns.settings
    local controls = {}
    local function Changed(key, value)
        ns.SetSetting(key, value)
    end

    -- Row 1: market, sell within, duration.
    local marketLabel = Label(bar, "Market:")
    marketLabel:SetPoint("TOPLEFT", bar, "TOPLEFT", 8, -8)
    local market = Button(bar, "", 130, function()
        -- Cycles: auto -> every market in the app data -> auto.
        local keys = ns.Data:MarketKeys()
        local current = ns.settings.market
        local nextValue = keys[1] or "auto"
        if current ~= "auto" then
            nextValue = "auto"
            for i, key in ipairs(keys) do
                if key == current then
                    nextValue = keys[i + 1] or "auto"
                end
            end
        end
        Changed("market", nextValue)
    end)
    market:SetPoint("LEFT", marketLabel, "RIGHT", 4, 0)
    market:SetScript("OnEnter", function(self)
        GameTooltip:SetOwner(self, "ANCHOR_BOTTOM")
        GameTooltip:SetText("Market (server type + auction house)")
        GameTooltip:AddLine("Auto uses this realm and the auctioneer's faction. Click to choose another market of the app's data.", 1, 1, 1, true)
        GameTooltip:Show()
    end)
    market:SetScript("OnLeave", function() GameTooltip:Hide() end)
    controls.market = market

    local sellLabel = Label(bar, "Sell within:")
    sellLabel:SetPoint("LEFT", market, "RIGHT", 14, 0)
    local sell = Segmented(bar, { { text = "2 h", value = 2 }, { text = "8 h", value = 8 }, { text = "24 h", value = 24 } },
        function() return ns.settings.sellWithin end, function(v) Changed("sellWithin", v) end)
    sell:SetPoint("LEFT", sellLabel, "RIGHT", 4, 0)
    controls.sell = sell

    local durationLabel = Label(bar, "Duration:")
    durationLabel:SetPoint("LEFT", sell:Last(), "RIGHT", 14, 0)
    local duration = Segmented(bar, {
        { text = "Auto", value = 0, width = 44 }, { text = DurationLabel(1), value = 1, width = 52 },
        { text = DurationLabel(2), value = 2, width = 52 }, { text = DurationLabel(3), value = 3, width = 52 },
    }, function() return ns.settings.duration end, function(v) Changed("duration", v) end)
    duration:SetPoint("LEFT", durationLabel, "RIGHT", 4, 0)
    controls.duration = duration

    -- Row 2: price mode, undercut, floor, filter, data status.
    local modeLabel = Label(bar, "Price:")
    modeLabel:SetPoint("TOPLEFT", marketLabel, "BOTTOMLEFT", 0, -14)
    local mode = Segmented(bar, {
        { text = "Smart", value = "smart", width = 54 }, { text = "App", value = "app", width = 44 },
        { text = "Undercut", value = "undercut", width = 66 }, { text = "Flip", value = "flip", width = 40 },
    }, function() return ns.settings.priceMode end, function(v) Changed("priceMode", v) end)
    mode:SetPoint("LEFT", modeLabel, "RIGHT", 4, 0)
    for _, b in ipairs(mode.buttons) do
        b:SetScript("OnEnter", function(self)
            local help = {
                smart = "The app's price, but undercut the cheapest other auction when it is cheaper.",
                app = "Always the app's recommended price.",
                undercut = "Always undercut the cheapest other auction.",
                flip = "The resale price the app calculated for the flip (items you bought from"
                    .. " the buy list). Items that are not a flip get the Smart price.",
            }
            GameTooltip:SetOwner(self, "ANCHOR_BOTTOM")
            GameTooltip:SetText(help[self.value], 1, 1, 1, 1, true)
            GameTooltip:Show()
        end)
        b:SetScript("OnLeave", function() GameTooltip:Hide() end)
    end
    controls.mode = mode

    local undercutLabel = Label(bar, "Undercut %:")
    undercutLabel:SetPoint("LEFT", mode:Last(), "RIGHT", 14, 0)
    local undercut = NumberBox(bar, 30, function(self)
        Changed("undercutPercent", math.min(50, tonumber(self:GetText()) or 0))
    end)
    undercut:SetMaxLetters(2)
    undercut:SetPoint("LEFT", undercutLabel, "RIGHT", 8, 0)
    controls.undercut = undercut

    local floor = CheckBox(bar, "Never below floor", function() return ns.settings.respectFloor end,
        function(v) Changed("respectFloor", v) end)
    floor:SetPoint("LEFT", undercut, "RIGHT", 10, 0)
    controls.floor = floor

    local cheapest = CheckBox(bar, "Never below cheapest", function()
        return ns.settings.neverBelowCheapest ~= false end,
        function(v) Changed("neverBelowCheapest", v) end)
    cheapest:SetPoint("LEFT", floor.label, "RIGHT", 10, -1)
    cheapest:SetScript("OnEnter", function(self)
        GameTooltip:SetOwner(self, "ANCHOR_BOTTOM")
        GameTooltip:SetText("In every price mode: when the cheapest other auction on sale now is"
            .. " dearer than the suggested price (cheaper ones sold since the app's last"
            .. " download), undercut it instead (at most +50 % over the app's price).", 1, 1, 1, 1,
            true)
        GameTooltip:Show()
    end)
    cheapest:SetScript("OnLeave", function() GameTooltip:Hide() end)
    controls.cheapest = cheapest

    local hide = CheckBox(bar, "Only with app price", function() return ns.settings.hideNoData end,
        function(v) Changed("hideNoData", v) end)
    hide:SetPoint("LEFT", cheapest.label, "RIGHT", 10, 0)
    controls.hide = hide

    local status = Label(bar, "", "GameFontDisableSmall")
    status:SetPoint("TOPRIGHT", bar, "TOPRIGHT", -8, -10)
    status:SetJustifyH("RIGHT")
    controls.status = status

    self.controls = controls
end

function UI:RefreshSettings()
    local c = self.controls
    local key, how = ns.Data:CurrentMarket()
    local text = ns.Data.MarketName(key)
    if how ~= "manual" then
        text = text .. " (auto)"
    end
    c.market:SetText(text)
    c.sell:Refresh()
    c.duration:Refresh()
    c.mode:Refresh()
    if not c.undercut:HasFocus() then
        c.undercut:SetText(tostring(ns.settings.undercutPercent or 0))
    end
    c.floor:Refresh()
    c.cheapest:Refresh()
    c.hide:Refresh()
    local app = ns.Data:App()
    if ns.Data:Problem() then
        c.status:SetText("|cffff6060No app prices|r (see /pbf)")
    else
        c.status:SetText("App prices: " .. ns.FormatAge(time() - (app.generatedAt or 0)) .. " old")
    end
end

-- Bag list -----------------------------------------------------------------------

function UI:CreateBagList(panel)
    local frame = CreateFrame("Frame", nil, panel)
    frame:SetPoint("TOPLEFT", self.settingsBar, "BOTTOMLEFT", 0, -4)
    frame:SetPoint("BOTTOMLEFT", panel, "BOTTOMLEFT", 0, 0)
    frame:SetWidth(LIST_WIDTH)
    Background(frame)
    local title = Label(frame, "Your bags", "GameFontNormal")
    title:SetPoint("TOPLEFT", frame, "TOPLEFT", 6, -6)
    local refresh = Button(frame, "Rescan", 64, function() UI:RefreshBags() end)
    refresh:SetPoint("TOPRIGHT", frame, "TOPRIGHT", -4, -2)

    local rowsShown = 20
    local list = ScrollList(frame, rowsShown, function(parent)
        local row = CreateFrame("Button", nil, parent)
        row:RegisterForClicks("LeftButtonUp")
        row.highlight = row:CreateTexture(nil, "HIGHLIGHT")
        row.highlight:SetAllPoints()
        row.highlight:SetColorTexture(1, 1, 1, 0.08)
        row.selected = row:CreateTexture(nil, "BACKGROUND")
        row.selected:SetAllPoints()
        row.selected:SetColorTexture(0.2, 0.5, 1, 0.25)
        row.icon = row:CreateTexture(nil, "ARTWORK")
        row.icon:SetSize(16, 16)
        row.icon:SetPoint("LEFT", row, "LEFT", 4, 0)
        row.name = Label(row, "", "GameFontHighlightSmall")
        row.name:SetPoint("LEFT", row.icon, "RIGHT", 4, 0)
        row.name:SetWidth(140)
        row.name:SetWordWrap(false)
        row.price = Label(row, "", "GameFontHighlightSmall")
        row.price:SetPoint("RIGHT", row, "RIGHT", -2, 0)
        row.price:SetJustifyH("RIGHT")
        row:SetScript("OnClick", function(self)
            if self.entry.header then
                local collapsed = ns.settings.collapsed
                local id = self.entry.group.classID
                collapsed[id] = not collapsed[id] or nil
                UI:RefreshBagRows()
            else
                UI:SelectItem(self.entry.item)
            end
        end)
        row:SetScript("OnEnter", function(self)
            if self.entry and self.entry.item and self.entry.item.link then
                GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
                GameTooltip:SetHyperlink(self.entry.item.link)
                GameTooltip:Show()
            end
        end)
        row:SetScript("OnLeave", function() GameTooltip:Hide() end)
        return row
    end, function(row, entry)
        row.entry = entry
        if entry.header then
            row.icon:SetTexture(entry.collapsed and "Interface\\Buttons\\UI-PlusButton-Up" or "Interface\\Buttons\\UI-MinusButton-Up")
            row.name:SetText("|cffffd100" .. entry.group.name .. "|r")
            row.price:SetText("|cff9d9d9d" .. #entry.group.items .. "|r")
            row.selected:Hide()
        else
            local item = entry.item
            row.icon:SetTexture(item.icon)
            row.name:SetText(QualityColor(item.quality) .. (item.name or "?") .. "|r" ..
                (item.count > 1 and (" |cffffffffx" .. item.count .. "|r") or ""))
            local price = ns.Data.AppPrice(item.entry, ns.settings.sellWithin)
            row.price:SetText(price and ns.MoneyString(price) or "|cff9d9d9dno price|r")
            row.selected:SetShown(UI.selected ~= nil and UI.selected.key == item.key)
        end
    end)
    list:SetPoint("TOPLEFT", frame, "TOPLEFT", 2, -26)
    list:SetPoint("BOTTOMRIGHT", frame, "BOTTOMRIGHT", -2, 4)
    self.bagList = list
    self.bagFrame = frame
    self.empty = Label(frame, "", "GameFontDisableSmall")
    self.empty:SetPoint("TOPLEFT", frame, "TOPLEFT", 8, -30)
    self.empty:SetWidth(LIST_WIDTH - 16)
end

function UI:RefreshBags()
    self.items = ns.Bags:Scan()
    -- Keep the selection pointing at the fresh scan of the same item.
    if self.selected then
        local found
        for _, item in ipairs(self.items) do
            if item.key == self.selected.key then
                found = item
            end
        end
        if found then
            self.selected = found
            self:RefreshDetail()
        else
            self:SelectItem(nil)
        end
    end
    self:RefreshBagRows()
end

function UI:RefreshBagRows()
    local groups = ns.Bags.Group(self.items or {}, ns.settings.hideNoData)
    local rows = ns.Bags.Rows(groups, ns.settings.collapsed)
    self.bagList:SetData(rows)
    if #rows == 0 then
        self.empty:SetText(ns.settings.hideNoData and "No item in your bags has an app price."
            or "Nothing in your bags can be sold at the auction house.")
    else
        self.empty:SetText("")
    end
end

-- Item detail -----------------------------------------------------------------------

function UI:CreateDetail(panel)
    local frame = CreateFrame("Frame", nil, panel)
    frame:SetPoint("TOPLEFT", self.bagFrame, "TOPRIGHT", 4, 0)
    frame:SetPoint("BOTTOMRIGHT", panel, "BOTTOMRIGHT", 0, 0)
    Background(frame)
    self.detail = frame

    local icon = frame:CreateTexture(nil, "ARTWORK")
    icon:SetSize(30, 30)
    icon:SetPoint("TOPLEFT", frame, "TOPLEFT", 6, -6)
    local name = Label(frame, "Choose an item on the left.", "GameFontNormalLarge")
    name:SetPoint("LEFT", icon, "RIGHT", 6, 6)
    local owned = Label(frame, "", "GameFontHighlightSmall")
    owned:SetPoint("TOPLEFT", name, "BOTTOMLEFT", 0, -2)
    -- What the app knows about the item (UI.SellBlocks), as a card.
    local stats = ns.Card.New(frame, 480)
    stats:SetPoint("TOPLEFT", icon, "BOTTOMLEFT", 0, -6)
    stats:SetPoint("RIGHT", frame, "RIGHT", -8, 0)
    self.d = { icon = icon, name = name, owned = owned, stats = stats }

    -- Current auctions.
    local header = Label(frame, "Current auctions", "GameFontNormal")
    header:SetPoint("TOPLEFT", stats, "BOTTOMLEFT", 0, -10)
    local refresh = Button(frame, "Refresh", 70, function() ns.Search:Refresh() end)
    refresh:SetPoint("RIGHT", frame, "RIGHT", -6, 0)
    refresh:SetPoint("TOP", header, "TOP", 0, 4)
    local state = Label(frame, "", "GameFontDisableSmall")
    state:SetPoint("LEFT", header, "RIGHT", 8, 0)
    self.d.state = state

    local columns = Label(frame, "Unit price                      Quantity      Time left        Seller", "GameFontDisableSmall")
    columns:SetPoint("TOPLEFT", header, "BOTTOMLEFT", 4, -6)

    local list = ScrollList(frame, AUCTION_ROWS, function(parent)
        local row = CreateFrame("Button", nil, parent)
        row.price = Label(row, "", "GameFontHighlightSmall")
        row.price:SetPoint("LEFT", row, "LEFT", 4, 0)
        row.price:SetWidth(130)
        row.qty = Label(row, "", "GameFontHighlightSmall")
        row.qty:SetPoint("LEFT", row, "LEFT", 140, 0)
        row.left = Label(row, "", "GameFontHighlightSmall")
        row.left:SetPoint("LEFT", row, "LEFT", 210, 0)
        row.owner = Label(row, "", "GameFontHighlightSmall")
        row.owner:SetPoint("LEFT", row, "LEFT", 300, 0)
        row.highlight = row:CreateTexture(nil, "HIGHLIGHT")
        row.highlight:SetAllPoints()
        row.highlight:SetColorTexture(1, 1, 1, 0.08)
        row:SetScript("OnClick", function(self)
            -- Click an auction to undercut it.
            if self.auction and self.auction.unitPrice then
                UI:SetPrice(ns.Data.Undercut(self.auction.unitPrice, ns.settings.undercutPercent),
                    "undercut the auction you clicked", true)
            end
        end)
        return row
    end, function(row, a)
        row.auction = a
        row.price:SetText(a.unitPrice and ns.MoneyString(a.unitPrice) or "bid only")
        row.qty:SetText(tostring(a.quantity or 1))
        row.left:SetText(TimeLeftText(a))
        row.owner:SetText(a.mine and "|cff4fc3f7You|r" or (a.owner or ""))
    end)
    list:SetPoint("TOPLEFT", columns, "BOTTOMLEFT", -4, -2)
    list:SetPoint("RIGHT", frame, "RIGHT", -4, 0)
    list:SetHeight(AUCTION_ROWS * ROW_HEIGHT)
    self.auctionList = list

    -- Post box.
    local post = CreateFrame("Frame", nil, frame)
    post:SetPoint("BOTTOMLEFT", frame, "BOTTOMLEFT", 6, 6)
    post:SetPoint("BOTTOMRIGHT", frame, "BOTTOMRIGHT", -6, 6)
    post:SetHeight(84)
    Background(post, 0.3)

    local qtyLabel = Label(post, "Quantity:")
    qtyLabel:SetPoint("TOPLEFT", post, "TOPLEFT", 8, -10)
    local qty = NumberBox(post, 50, function() UI:RefreshTotals() end)
    qty:SetPoint("LEFT", qtyLabel, "RIGHT", 10, 0)
    local maxButton = Button(post, "Max", 44, function()
        if UI.selected then
            qty:SetText(tostring(UI.selected.count))
            UI:RefreshTotals()
        end
    end)
    maxButton:SetPoint("LEFT", qty, "RIGHT", 4, 0)

    local priceLabel = Label(post, "Unit price:")
    priceLabel:SetPoint("LEFT", maxButton, "RIGHT", 16, 0)
    local money = MoneyInput(post, function()
        UI.priceEdited = true
        UI.d.reason:SetText("Your price.")
        UI:RefreshTotals()
    end)
    money:SetPoint("LEFT", priceLabel, "RIGHT", 10, 0)

    local reason = Label(post, "", "GameFontDisableSmall")
    reason:SetPoint("TOPLEFT", qtyLabel, "BOTTOMLEFT", 0, -10)
    reason:SetPoint("RIGHT", post, "RIGHT", -8, 0)
    local totals = Label(post, "", "GameFontHighlightSmall")
    totals:SetPoint("TOPLEFT", reason, "BOTTOMLEFT", 0, -6)

    local postButton = Button(post, "Post", 90, function() UI:DoPost() end)
    postButton:SetPoint("BOTTOMRIGHT", post, "BOTTOMRIGHT", -6, 6)
    local suggested = Button(post, "Suggested", 80, function()
        UI.priceEdited = false
        UI:ApplySuggestion()
    end)
    suggested:SetPoint("RIGHT", postButton, "LEFT", -4, 0)
    local last = Button(post, "Last price", 80, function()
        local remembered = UI.selected and ns.db.lastPrices[UI.selected.key]
        if remembered then
            UI:SetPrice(remembered.price, "the price you used last time", true)
        end
    end)
    last:SetPoint("RIGHT", suggested, "LEFT", -4, 0)
    local flip = Button(post, "Flip price", 76, function()
        local item = UI.selected
        local price, from = nil, nil
        if item then
            price, from = ns.Data:FlipPrice(item.itemID, item.suffix)
        end
        if price then
            UI:SetPrice(ns.RoundPrice(price), ns.Data.FLIP_REASON[from], true)
        end
    end)
    flip:SetPoint("RIGHT", last, "LEFT", -4, 0)
    self.d.flipButton = flip

    self.d.qty, self.d.money, self.d.reason, self.d.totals = qty, money, reason, totals
    self.d.postButton, self.d.lastButton, self.d.postBox = postButton, last, post
end

-- What the app knows about an item to sell, as the blocks of the info card
-- (Card.lua): the price to sell within 2 / 8 / 24 h with the chosen one
-- highlighted, the usual price, floor and max, how fast it sells, the app's
-- advice on when to sell and how your own auctions of it went.
function UI.SellBlocks(e, settings, market, timingHours, now)
    local Card = ns.Card
    local function m(v)
        return v and v > 0 and ns.MoneyString(v) or "-"
    end
    local blocks = {
        { kind = "header", text = "App prices", icon = "coins",
          right = ns.Data.MarketName(market) .. ", 80 % chance to sell" },
    }
    local tiles = {}
    local chances = ns.Data.Chances(e)
    local app = ns.Data:App()
    local objective = app and app.objective or "chance"
    if chances and e.rec and (ns.Data.OnePrice(e) or objective ~= "chance") then
        -- 2026-12 review P3: one price and its chance to sell in 2, 8 and 24 h
        tiles[#tiles + 1] = { label = "Recommended", value = m(e.rec), highlight = true, weight = 1.6 }
    else
        for _, h in ipairs(ns.SELL_WITHIN) do
            tiles[#tiles + 1] = { label = "Within " .. h .. " h", value = m(e["p" .. h]),
                                  highlight = h == settings.sellWithin, weight = 1.3 }
        end
    end
    tiles[#tiles + 1] = { label = "Usual", value = m(e.p50), weight = 1.3 }
    tiles[#tiles + 1] = { label = "Sold / h", value = e.vel and string.format("%.1f", e.vel) or "-",
                          color = e.vel and Card.SpeedColor(e.vel) or "gray", weight = 0.8 }
    tiles[#tiles + 1] = { label = "Confidence", value = e.grade or "-",
                          color = Card.GRADE_COLOR[e.grade] or "gray", weight = 0.95 }
    blocks[#blocks + 1] = { kind = "tiles", tiles = tiles }
    if chances then
        for _, c in ipairs(chances) do
            local chance = c[2] or 0
            blocks[#blocks + 1] = { kind = "meter",
                label = string.format("Sells within %d h at %s", c[1], m(e.rec)),
                value = string.format("%d %%", math.floor(chance * 100 + 0.5)), fraction = chance,
                color = chance >= 0.8 and "green" or (chance >= 0.5 and "orange" or "red") }
        end
    end
    if e.up == 1 then
        blocks[#blocks + 1] = { kind = "note", color = "orange",
            text = "The cheapest listing is dearer than every recent sale: the app follows it up, so the chance is lower than usual." }
    end
    if e.mine and e.mine > 0 then
        blocks[#blocks + 1] = { kind = "note", color = "white",
            text = string.format("You have %d listed: the app does not count them as competition.", e.mine) }
    end
    blocks[#blocks + 1] = { kind = "grid", columns = 2, rows = {
        { label = "Floor (lowest price worth posting at)", value = m(e.floor) },
        { label = "Max (above this it rarely sells)", value = m(e.max) } } }
    local advice, history = ns.Data.Timing(e, timingHours, now)
    if advice then
        blocks[#blocks + 1] = { kind = "banner", tone = advice.tone,
                                text = advice.text .. (advice.forPrice and (" (" .. advice.forPrice .. ")") or "") }
    end
    if history then
        local value = string.format("%d sold, %d expired, %d cancelled", history.sold, history.expired,
            history.cancelled)
        if history.unsold > 0 then
            value = value .. string.format(", %d unsold in a row", history.unsold)
        end
        blocks[#blocks + 1] = { kind = "segments", label = "Your auctions", value = value,
            color = history.unsold > 0 and "orange" or "white",
            parts = { { count = history.sold, color = "green" }, { count = history.expired, color = "orange" },
                      { count = history.cancelled, color = "gray" } } }
    end
    return blocks
end

function UI:SetPrice(copper, reason, byUser)
    self.d.money:Set(copper)
    self.d.reason:SetText(reason and ("Suggested: " .. reason .. ".") or "")
    self.priceEdited = byUser or false
    self:RefreshTotals()
end

function UI:ApplySuggestion()
    local item = self.selected
    if not item then
        return
    end
    local search = ns.Search.current
    local auctions = search and search.item and search.item.key == item.key and search.auctions or {}
    local flip, flipFrom = ns.Data:FlipPrice(item.itemID, item.suffix)
    local price, reason = ns.Data.Suggest(item.entry, auctions, ns.settings, flip, flipFrom)
    if search and search.state ~= "done" and price then
        reason = reason .. " (still reading the auctions)"
    end
    self.suggested = price
    self:SetPrice(price, reason, false)
    if not price then
        self.d.reason:SetText(reason)
    end
end

function UI:RefreshTotals()
    local item = self.selected
    if not item then
        self.d.totals:SetText("")
        self.d.postButton:Disable()
        return
    end
    local quantity = tonumber(self.d.qty:GetText()) or 0
    local price = self.d.money:Get()
    local durationIndex = ns.Data.DurationIndex(ns.settings, item.entry)
    local isCommodity = ns.Search.IsCommodity(item.location)
    local deposit = ns.Post.Deposit(item, item.location, durationIndex, math.max(1, quantity), isCommodity)
    local auto = (ns.settings.duration or 0) == 0 and item.entry and item.entry["l" .. (ns.settings.sellWithin or 8)]
    local parts = { "Duration " .. DurationLabel(durationIndex) .. (auto and " (app)" or "") }
    if price and quantity > 0 then
        parts[#parts + 1] = "total " .. ns.MoneyString(price * quantity)
    end
    if deposit then
        parts[#parts + 1] = "deposit " .. ns.MoneyString(deposit)
    end
    local entry = item.entry
    if price and entry and entry.max and entry.max > 0 and price > entry.max then
        parts[#parts + 1] = "|cffff8040above the app's maximum " .. ns.MoneyString(entry.max) .. "|r"
    end
    local warning = ns.Data.StackWarning(entry, quantity)
    if warning then
        parts[#parts + 1] = "|cffff8040" .. warning .. "|r"
    end
    self.d.totals:SetText(table.concat(parts, "   "))
    self.d.postButton:SetEnabled(price ~= nil and quantity > 0 and ns.ahOpen)
end

function UI:RefreshDetail()
    local item = self.selected
    local d = self.d
    if not item then
        d.icon:SetTexture(nil)
        d.name:SetText("Choose an item on the left.")
        d.owned:SetText("")
        local problem = ns.Data:Problem()
        d.stats:Render(problem and { { kind = "note", color = "red", text = problem } } or {})
        d.state:SetText("")
        self.auctionList:SetData({})
        d.money:Set(nil)
        d.qty:SetText("")
        d.reason:SetText("")
        self:RefreshTotals()
        return
    end
    d.icon:SetTexture(item.icon)
    d.name:SetText(QualityColor(item.quality) .. (item.name or "?") .. "|r")
    d.owned:SetText(string.format("In your bags: %d", item.count))
    local e = item.entry
    local market = ns.Data:CurrentMarket()
    if e then
        local app = ns.Data:App()
        d.stats:Render(UI.SellBlocks(e, ns.settings, market, app and app.timingHours))
    else
        d.stats:Render({ { kind = "note", color = "gray",
            text = ns.Data:Problem() or ("The app has no price for this item in " .. ns.Data.MarketName(market) .. ".") } })
    end
    if (tonumber(d.qty:GetText()) or 0) > item.count or not self.qtyFor or self.qtyFor ~= item.key then
        d.qty:SetText(tostring(item.count))
        self.qtyFor = item.key
    end
    d.lastButton:SetEnabled(ns.db.lastPrices[item.key] ~= nil)
    local flipPrice, flipFrom = ns.Data:FlipPrice(item.itemID, item.suffix)
    d.flipButton:SetEnabled(flipPrice ~= nil)
    if flipPrice then
        d.owned:SetText(string.format("In your bags: %d   |cff40ff40Flip: resell at %s|r (%s)", item.count,
            ns.MoneyString(flipPrice), flipFrom == "bought" and "bought in Broker Buy" or "on the buy list"))
    end
    self:RefreshAuctions()
    if not self.priceEdited then
        self:ApplySuggestion()
    end
    self:RefreshTotals()
end

function UI:RefreshAuctions()
    local s = ns.Search.current
    if not s or not self.selected or s.item.key ~= self.selected.key then
        self.auctionList:SetData({})
        self.d.state:SetText("")
        return
    end
    if s.state == "done" then
        local n = 0
        for _, a in ipairs(s.auctions) do
            n = n + (a.quantity or 1)
        end
        self.d.state:SetText(#s.auctions == 0 and "none on sale" or (n .. " on sale"))
    elseif s.state == "waiting" then
        self.d.state:SetText("waiting for the server...")
    else
        self.d.state:SetText("searching...")
    end
    self.auctionList:SetData(s.auctions)
end

function UI:SelectItem(item)
    self.selected = item
    self.priceEdited = false
    self.qtyFor = nil
    if item then
        ns.Search:Query(item)
    else
        ns.Search:Clear()
    end
    self:RefreshDetail()
    self.bagList:Update()
end

function UI:DoPost()
    local item = self.selected
    if not item then
        return
    end
    local ok, message = ns.Post:Post(item, tonumber(self.d.qty:GetText()), self.d.money:Get(),
        ns.Data.DurationIndex(ns.settings, item.entry), self.suggested)
    ns.Print(message)
    if ok then
        self.d.reason:SetText(message)
    else
        self.d.reason:SetText("|cffff6060" .. message .. "|r")
    end
end

-- The tab -------------------------------------------------------------------------

function UI:Build()
    if self.panel or not AuctionHouseFrame then
        return
    end
    local ah = AuctionHouseFrame
    local panel = CreateFrame("Frame", "PriceBrokerForeverPanel", ah)
    panel:SetPoint("TOPLEFT", ah, "TOPLEFT", 8, -28)
    panel:SetPoint("BOTTOMRIGHT", ah, "BOTTOMRIGHT", -6, 30)
    UI.MakeSolid(panel)
    panel:Hide()
    self.panel = panel
    self:CreateSettingsBar(panel)
    self:CreateBagList(panel)
    self:CreateDetail(panel)

    -- Our tab sits in a holder frame so the auction house's own tab list
    -- (AuctionHouseFrame.Tabs) is left untouched.
    local holder = CreateFrame("Frame", nil, ah)
    local tab = CreateFrame("Button", "PriceBrokerForeverTab", holder, "AuctionHouseFrameTabTemplate")
    tab:SetText("Price Broker")
    self.tab = tab
    UI:PlaceTabs()
    tab:SetScript("OnClick", function()
        if PlaySound and SOUNDKIT then
            PlaySound(SOUNDKIT.IG_CHARACTER_INFO_TAB)
        end
        UI:ShowTab()
    end)
    if PanelTemplates_TabResize then
        PanelTemplates_TabResize(tab, 20, nil, 70)
    end
    if PanelTemplates_DeselectTab then
        PanelTemplates_DeselectTab(tab)
    end

    -- Any other tab (or the game opening its Sell tab) hides ours.
    hooksecurefunc(ah, "SetDisplayMode", function(_, displayMode)
        if displayMode ~= UI.DISPLAY_MODE then
            UI:HideTab()
        end
    end)
end

-- Other addons (Auctionator, TSM, ...) add their own tabs after the game's
-- three, often later than us. So our tabs are not tied to the game's last
-- tab: each time the auction house opens, the tabs on the tab row are
-- measured on screen and ours go after the right-most one. When the row is
-- full (ours would stick out of the window), ours go on a second row, under
-- the game's Buy / Sell / Auctions tabs.
local function OursOrExcluded(frame)
    local name = frame.GetName and frame:GetName() or nil
    return type(name) == "string" and name:find("^PriceBrokerForever") ~= nil
end

-- The tab row: (right-most tab, is it one of the game's, the other addons'
-- tabs on the row).
function UI.TabRow(ah)
    local tabs = ah.Tabs or {}
    local best = tabs[#tabs]
    local others = {}
    if not best or not best.GetCenter then
        return best, true, others
    end
    local _, rowY = best:GetCenter()
    local bestRight = best:GetRight()
    if not rowY or not bestRight then
        return best, true, others     -- not laid out yet: the game's last tab
    end
    local blizzard = {}
    for _, tab in ipairs(tabs) do
        blizzard[tab] = true
    end
    local function visit(frame, depth)
        for _, child in ipairs({ frame:GetChildren() }) do
            if child:IsShown() and not OursOrExcluded(child) then
                if child:IsObjectType("Button") then
                    local _, y = child:GetCenter()
                    local right = child:GetRight()
                    if y and right and math.abs(y - rowY) < 12 and child:GetHeight() < 50 then
                        if not blizzard[child] then
                            others[#others + 1] = child
                        end
                        if right > bestRight + 1 then
                            best, bestRight = child, right
                        end
                    end
                end
                if depth < 3 then
                    visit(child, depth + 1)
                end
            end
        end
    end
    visit(ah, 1)
    return best, blizzard[best] == true, others
end

function UI.RightmostTab(ah)
    local best, isBlizzard = UI.TabRow(ah)
    return best, isBlizzard
end

-- Hides our tabs; used when another addon's tab is clicked (those do not
-- always go through the game's SetDisplayMode, which hides ours too).
function UI.HideOurTabs()
    UI:HideTab()
    if ns.Buy and ns.Buy.UI then
        ns.Buy.UI:HideTab()
    end
end

local hookedTabs = setmetatable({}, { __mode = "k" })
function UI.HookOtherTabs(others)
    for _, tab in ipairs(others) do
        if not hookedTabs[tab] and tab.HookScript then
            hookedTabs[tab] = true
            tab:HookScript("OnClick", UI.HideOurTabs)
        end
    end
end

function UI:PlaceTabs()
    local ah = AuctionHouseFrame
    if not ah or not self.tab then
        return
    end
    local buyTab = ns.Buy and ns.Buy.UI and ns.Buy.UI.tab
    local anchor, isBlizzard, others = UI.TabRow(ah)
    UI.HookOtherTabs(others)
    local needed = (self.tab:GetWidth() or 0) + (buyTab and (buyTab:GetWidth() or 0) - 15 or 0)
    local anchorRight = anchor and anchor.GetRight and anchor:GetRight()
    local frameRight = ah.GetRight and ah:GetRight()
    local first = ah.Tabs and ah.Tabs[1]
    self.tab:ClearAllPoints()
    self.secondRow = false
    if first and anchorRight and frameRight and anchorRight + needed > frameRight + 4 then
        -- The row is full: a second row under the game's first tab.
        self.tab:SetPoint("TOPLEFT", first, "BOTTOMLEFT", 0, 4)
        self.secondRow = true
    elseif anchor then
        -- The game's tabs overlap by 15 pixels; other addons' tabs do not.
        self.tab:SetPoint("LEFT", anchor, "RIGHT", isBlizzard and -15 or 2, 0)
    else
        self.tab:SetPoint("TOPLEFT", ah, "BOTTOMLEFT", 300, 2)
    end
    if buyTab then
        buyTab:ClearAllPoints()
        buyTab:SetPoint("LEFT", self.tab, "RIGHT", -15, 0)
    end
    self.tabAnchor = anchor
end

-- Our panels are opaque, take the mouse and are drawn above every other
-- frame of the auction house window, so another addon's page that is still
-- shown underneath (Auctionator, TSM...) cannot show through or mix with ours.
function UI.MakeSolid(panel)
    local bg = panel:CreateTexture(nil, "BACKGROUND", nil, -8)
    bg:SetAllPoints()
    bg:SetColorTexture(0.06, 0.06, 0.06, 1)
    panel.solid = bg
    if panel.EnableMouse then
        panel:EnableMouse(true)
    end
end

function UI.RaiseOver(panel)
    local ah = AuctionHouseFrame
    local strata = ah and ah.GetFrameStrata and ah:GetFrameStrata()
    if strata then
        panel:SetFrameStrata(strata)
    end
    local level = ah and ah.GetFrameLevel and ah:GetFrameLevel()
    if level then
        panel:SetFrameLevel(math.min(level + 300, 9000))
    end
end

function UI:ShowTab()
    local ah = AuctionHouseFrame
    ah:SetDisplayMode(self.DISPLAY_MODE)  -- hides every Blizzard sub-frame
    if PanelTemplates_SetTab then
        PanelTemplates_SetTab(ah, 0)      -- no Blizzard tab selected
    end
    if PanelTemplates_SelectTab then
        PanelTemplates_SelectTab(self.tab)
    end
    self:PlaceTabs()
    UI.RaiseOver(self.panel)
    self.panel:Show()
    self:RefreshSettings()
    self:RefreshBags()
    self:RefreshDetail()
end

function UI:HideTab()
    if not self.panel then
        return
    end
    self.panel:Hide()
    if PanelTemplates_DeselectTab then
        PanelTemplates_DeselectTab(self.tab)
    end
end

function UI:IsShown()
    return self.panel ~= nil and self.panel:IsShown()
end

-- Wiring ------------------------------------------------------------------------------

ns.On("AH_UI_LOADED", function() UI:Build() end)
ns.On("AH_SHOW", function()
    UI:Build()
    UI.selected = nil
    -- Measure once the window is laid out, and again when late addons have
    -- added their tabs.
    C_Timer.After(0, function() UI:PlaceTabs() end)
    C_Timer.After(1, function() UI:PlaceTabs() end)
    C_Timer.After(3, function() UI:PlaceTabs() end)
end)
ns.On("AH_CLOSED", function()
    UI:HideTab()
    UI.selected = nil
end)

ns.On("SETTINGS_CHANGED", function(key)
    if not UI:IsShown() then
        return
    end
    UI:RefreshSettings()
    if key == "market" or key == nil then
        UI:RefreshBags()
    elseif key == "hideNoData" or key == "sellWithin" then
        UI:RefreshBagRows()
    end
    if UI.selected and key ~= "hideNoData" then
        UI.priceEdited = false
        UI:RefreshDetail()
    end
end)

ns.On("SEARCH_UPDATED", function()
    if UI:IsShown() and UI.selected then
        UI:RefreshAuctions()
        if not UI.priceEdited then
            UI:ApplySuggestion()
        end
    end
end)

ns.On("POSTED", function() ns.Print("Post confirmed.") end)

local bagTimerPending = false
ns.RegisterEvent("BAG_UPDATE_DELAYED", function()
    if not UI:IsShown() or bagTimerPending then
        return
    end
    bagTimerPending = true
    C_Timer.After(0.3, function()
        bagTimerPending = false
        if UI:IsShown() then
            UI:RefreshBags()
        end
    end)
end)

ns.On("AUCTION_CREATED", function()
    if UI:IsShown() and UI.selected then
        C_Timer.After(0.5, function()
            if UI:IsShown() and UI.selected then
                ns.Search:Refresh()
            end
        end)
    end
end)
