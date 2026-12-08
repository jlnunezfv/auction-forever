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
local AUCTION_ROWS = 14    -- most rows of the current auctions list (it shows the ones that fit)
local BAG_PRICE_WIDTH = 78 -- the price column of the bag list
local POST_HEIGHT = 92     -- the post box at the bottom of the item detail
local QUALITY_FALLBACK = { [0] = "ff9d9d9d", "ffffffff", "ff1eff00", "ff0070dd", "ffa335ee", "ffff8000" }

local function QualityColor(quality)
    if ITEM_QUALITY_COLORS and quality and ITEM_QUALITY_COLORS[quality] and ITEM_QUALITY_COLORS[quality].hex then
        return ITEM_QUALITY_COLORS[quality].hex
    end
    return "|c" .. (QUALITY_FALLBACK[quality or 1] or "ffffffff")
end

-- Short duration labels ("8 h"), from the game's own ("8 Hours") so they
-- follow the durations of this server, short so they fit their buttons.
local function DurationLabel(index)
    local text = ({ AUCTION_DURATION_ONE, AUCTION_DURATION_TWO, AUCTION_DURATION_THREE })[index]
    local hours = type(text) == "string" and text:match("%d+")
    return hours and (hours .. " h") or ({ "2 h", "8 h", "24 h" })[index]
end
UI.DurationLabel = DurationLabel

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

-- A one-line text that is cut ("...") at `width` instead of running over
-- what is next to it.
local function Line(parent, text, template, width)
    local fs = Label(parent, text, template)
    if fs.SetWordWrap then
        fs:SetWordWrap(false)
    end
    if width then
        fs:SetWidth(width)
    end
    return fs
end

local function Tooltip(frame, title, body)
    frame:SetScript("OnEnter", function(self)
        GameTooltip:SetOwner(self, "ANCHOR_BOTTOM")
        GameTooltip:SetText(type(title) == "function" and title() or title, 1, 1, 1, 1, true)
        if body then
            GameTooltip:AddLine(body, 1, 1, 1, true)
        end
        GameTooltip:Show()
    end)
    frame:SetScript("OnLeave", function() GameTooltip:Hide() end)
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
    for _, part in ipairs({ { "gold", 50, "g" }, { "silver", 24, "s" }, { "copper", 24, "c" } }) do
        local eb = NumberBox(parent, part[2], onChanged)
        eb:SetMaxLetters(part[1] == "gold" and 7 or 2)
        local unit = Label(parent, part[3], "GameFontHighlightSmall")
        unit:SetPoint("LEFT", eb, "RIGHT", 2, 0)
        if previous then
            eb:SetPoint("LEFT", previous, "RIGHT", 10, 0)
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

-- A list that shows up to `numRows` rows and scrolls with the mouse wheel or
-- the bar on its right. When it is anchored top and bottom, it shows only
-- the rows that fit its height (UI 1.14.0), so it never runs over what is
-- under it.
local function ScrollList(parent, numRows, createRow, updateRow)
    local list = CreateFrame("Frame", nil, parent)
    list.rows, list.data, list.offset = {}, {}, 0
    list.visible = numRows
    for i = 1, numRows do
        local row = createRow(list, i)
        -- Two points with the same y: a frame anchored at a top corner and at
        -- a side ("RIGHT") gets its height from both and runs over what is
        -- under it, so every frame here uses matching corners.
        row:SetPoint("TOPLEFT", list, "TOPLEFT", 0, -(i - 1) * ROW_HEIGHT)
        row:SetPoint("TOPRIGHT", list, "TOPRIGHT", -14, -(i - 1) * ROW_HEIGHT)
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
    -- How many rows fit the list's height (all of them when not laid out).
    function list:FitRows()
        local h = self.GetHeight and self:GetHeight() or 0
        local n = numRows
        if type(h) == "number" and h >= ROW_HEIGHT then
            n = math.max(1, math.min(numRows, math.floor(h / ROW_HEIGHT)))
        end
        if n ~= self.visible then
            self.visible = n
            self:SetData(self.data)
        end
    end
    list:SetScript("OnSizeChanged", function(self) self:FitRows() end)
    function list:SetData(data)
        self.data = data or {}
        local maxOffset = math.max(0, #self.data - self.visible)
        self.bar:SetMinMaxValues(0, maxOffset)
        if self.offset > maxOffset then
            self.offset = maxOffset
        end
        self.bar:SetValue(self.offset)
        self:Update()
    end
    function list:Update()
        for i, row in ipairs(self.rows) do
            local entry = i <= self.visible and self.data[i + self.offset]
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
ns.Widgets = { Background = Background, Label = Label, Line = Line, Tooltip = Tooltip, Button = Button, NumberBox = NumberBox,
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
    local controls = {}
    local function Changed(key, value)
        ns.SetSetting(key, value)
    end

    -- Row 1: where and how long: market, sell within, duration; the age of
    -- the app's prices on the right.
    local marketLabel = Label(bar, "Market")
    local market = Button(bar, "", 124, function()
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
    market:SetPoint("TOPLEFT", bar, "TOPLEFT", 50, -5)
    marketLabel:SetPoint("RIGHT", market, "LEFT", -6, 0)
    Tooltip(market, "Market (server type + auction house)",
        "Auto uses this realm and the auctioneer's faction. Click to choose another market of the app's data.")
    controls.market = market

    local sellLabel = Label(bar, "Sell within")
    sellLabel:SetPoint("LEFT", market, "RIGHT", 16, 0)
    local sell = Segmented(bar, { { text = "2 h", value = 2, width = 40 }, { text = "8 h", value = 8, width = 40 },
                                  { text = "24 h", value = 24, width = 42 } },
        function() return ns.settings.sellWithin end, function(v) Changed("sellWithin", v) end)
    sell:SetPoint("LEFT", sellLabel, "RIGHT", 6, 0)
    for _, b in ipairs(sell.buttons) do
        Tooltip(b, "The app's price to sell within " .. b.value .. " hours (80 % chance).")
    end
    controls.sell = sell

    local durationLabel = Label(bar, "Duration")
    durationLabel:SetPoint("LEFT", sell:Last(), "RIGHT", 16, 0)
    local duration = Segmented(bar, {
        { text = "Auto", value = 0, width = 44 }, { text = DurationLabel(1), value = 1, width = 40 },
        { text = DurationLabel(2), value = 2, width = 40 }, { text = DurationLabel(3), value = 3, width = 42 },
    }, function() return ns.settings.duration end, function(v) Changed("duration", v) end)
    duration:SetPoint("LEFT", durationLabel, "RIGHT", 6, 0)
    Tooltip(duration.buttons[1], "Auto: the auction duration the app advises for this item.")
    controls.duration = duration

    local status = Line(bar, "", "GameFontDisableSmall", 170)
    status:SetPoint("TOPRIGHT", bar, "TOPRIGHT", -8, -10)
    status:SetJustifyH("RIGHT")
    controls.status = status

    -- Row 2: how the price is chosen: price mode, undercut, safety limits.
    local mode = Segmented(bar, {
        { text = "Smart", value = "smart", width = 54 }, { text = "App", value = "app", width = 44 },
        { text = "Undercut", value = "undercut", width = 70 }, { text = "Flip", value = "flip", width = 40 },
    }, function() return ns.settings.priceMode end, function(v) Changed("priceMode", v) end)
    -- lined up with the market button above, its label right-aligned before it
    mode:SetPoint("TOPLEFT", market, "BOTTOMLEFT", 0, -6)
    local modeLabel = Label(bar, "Price")
    modeLabel:SetPoint("RIGHT", mode.buttons[1], "LEFT", -6, 0)
    local help = {
        smart = "Smart: the app's price, but undercut the cheapest other auction when it is cheaper.",
        app = "App: always the app's recommended price.",
        undercut = "Undercut: always undercut the cheapest other auction.",
        flip = "Flip: the resale price the app calculated for the flip (items you bought from"
            .. " the buy list). Items that are not a flip get the Smart price.",
    }
    for _, b in ipairs(mode.buttons) do
        Tooltip(b, help[b.value])
    end
    controls.mode = mode

    local undercutLabel = Label(bar, "Undercut %")
    undercutLabel:SetPoint("LEFT", mode:Last(), "RIGHT", 16, 0)
    local undercut = NumberBox(bar, 28, function(self)
        Changed("undercutPercent", math.min(50, tonumber(self:GetText()) or 0))
    end)
    undercut:SetMaxLetters(2)
    undercut:SetPoint("LEFT", undercutLabel, "RIGHT", 10, 0)
    Tooltip(undercut, "How much to undercut the cheapest other auction, in % (0 = by the smallest step).")
    controls.undercut = undercut

    local floor = CheckBox(bar, "Never below floor", function() return ns.settings.respectFloor end,
        function(v) Changed("respectFloor", v) end)
    floor:SetPoint("LEFT", undercut, "RIGHT", 12, 0)
    Tooltip(floor, "Never suggest less than the app's floor price (the lowest price worth posting at). When the floor is above the cheapest other auction it suggests Wait (no price) instead; /pbf floorwait switches to posting at the floor.")
    controls.floor = floor

    local cheapest = CheckBox(bar, "Never below cheapest", function()
        return ns.settings.neverBelowCheapest ~= false end,
        function(v) Changed("neverBelowCheapest", v) end)
    cheapest:SetPoint("LEFT", floor.label, "RIGHT", 10, -1)
    Tooltip(cheapest, "In every price mode: when the cheapest other auction on sale now is"
        .. " dearer than the suggested price (cheaper ones sold since the app's last"
        .. " download), undercut it instead (at most +50 % over the app's price).")
    controls.cheapest = cheapest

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
    if self.hideBox then
        self.hideBox:Refresh()
    end
    local app = ns.Data:App()
    if ns.Data:Problem() then
        c.status:SetText("|cffff6060No app prices|r (/pbf)")
    else
        c.status:SetText("Prices " .. ns.FormatAge(time() - (app.generatedAt or 0)) .. " old")
    end
end

-- Bag list -----------------------------------------------------------------------

function UI:CreateBagList(panel)
    local frame = CreateFrame("Frame", nil, panel)
    frame:SetPoint("TOPLEFT", self.settingsBar, "BOTTOMLEFT", 0, -4)
    frame:SetPoint("BOTTOMLEFT", panel, "BOTTOMLEFT", 0, 0)
    frame:SetWidth(LIST_WIDTH)
    Background(frame)
    -- Header: title, the "priced only" filter, rescan.
    local title = Label(frame, "Your bags", "GameFontNormal")
    title:SetPoint("TOPLEFT", frame, "TOPLEFT", 6, -7)
    local refresh = Button(frame, "Rescan", 58, function() UI:RefreshBags() end)
    refresh:SetPoint("TOPRIGHT", frame, "TOPRIGHT", -4, -3)
    Tooltip(refresh, "Read your bags again.")
    local hide = CheckBox(frame, "Priced only", function() return ns.settings.hideNoData end,
        function(v) ns.SetSetting("hideNoData", v) end)
    hide:SetPoint("RIGHT", refresh, "LEFT", -70, 0)
    Tooltip(hide, "Show only the items the app has a price for.")
    self.hideBox = hide
    local divider = frame:CreateTexture(nil, "ARTWORK")
    divider:SetColorTexture(1, 0.82, 0, 0.25)
    divider:SetPoint("TOPLEFT", frame, "TOPLEFT", 4, -26)
    divider:SetPoint("TOPRIGHT", frame, "TOPRIGHT", -4, -26)
    divider:SetHeight(1)

    -- Rows: icon, name (cut with "..." when long; the tooltip has it all),
    -- count, the app's price.
    local list = ScrollList(frame, 30, function(parent)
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
        row.price = Line(row, "", "GameFontHighlightSmall", BAG_PRICE_WIDTH)
        row.price:SetPoint("RIGHT", row, "RIGHT", -2, 0)
        row.price:SetJustifyH("RIGHT")
        row.count = Line(row, "", "GameFontHighlightSmall", 30)
        row.count:SetPoint("RIGHT", row.price, "LEFT", -4, 0)
        row.count:SetJustifyH("RIGHT")
        row.name = Line(row, "", "GameFontHighlightSmall")
        row.name:SetPoint("LEFT", row.icon, "RIGHT", 4, 0)
        row.name:SetPoint("RIGHT", row.count, "LEFT", -4, 0)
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
            row.count:SetText("")
            row.price:SetText("|cff9d9d9d" .. #entry.group.items .. " items|r")
            row.selected:Hide()
        else
            local item = entry.item
            row.icon:SetTexture(item.icon)
            row.name:SetText(QualityColor(item.quality) .. (item.name or "?") .. "|r")
            row.count:SetText(item.count > 1 and ("|cffbbbbbbx" .. item.count .. "|r") or "")
            local price = ns.Data.AppPrice(item.entry, ns.settings.sellWithin)
            row.price:SetText(price and ns.MoneyString(price) or "|cff9d9d9dno price|r")
            row.selected:SetShown(UI.selected ~= nil and UI.selected.key == item.key)
        end
    end)
    list:SetPoint("TOPLEFT", frame, "TOPLEFT", 2, -30)
    list:SetPoint("BOTTOMRIGHT", frame, "BOTTOMRIGHT", -2, 4)
    self.bagList = list
    self.bagFrame = frame
    self.empty = Label(frame, "", "GameFontDisableSmall")
    self.empty:SetPoint("TOPLEFT", frame, "TOPLEFT", 8, -34)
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

    -- From top to bottom: the item, what the app knows (card), the current
    -- auctions (as many rows as fit), the post box (fixed at the bottom).
    -- Each part is anchored to the one above or below it, never on top.
    local icon = frame:CreateTexture(nil, "ARTWORK")
    icon:SetSize(30, 30)
    icon:SetPoint("TOPLEFT", frame, "TOPLEFT", 6, -6)
    local name = Line(frame, "Choose an item on the left.", "GameFontNormalLarge")
    name:SetPoint("TOPLEFT", frame, "TOPLEFT", 42, -7)
    name:SetPoint("TOPRIGHT", frame, "TOPRIGHT", -8, -7)
    local owned = Line(frame, "", "GameFontHighlightSmall")
    owned:SetPoint("TOPLEFT", frame, "TOPLEFT", 42, -25)
    owned:SetPoint("TOPRIGHT", frame, "TOPRIGHT", -8, -25)
    -- What the app knows about the item (UI.SellBlocks), as a card. Its
    -- height follows what it draws; the auctions below follow its bottom.
    local stats = ns.Card.New(frame, 480)
    stats:SetPoint("TOPLEFT", frame, "TOPLEFT", 6, -42)
    stats:SetPoint("TOPRIGHT", frame, "TOPRIGHT", -8, -42)
    self.d = { icon = icon, name = name, owned = owned, stats = stats }

    -- Post box, fixed at the bottom.
    local post = CreateFrame("Frame", nil, frame)
    post:SetPoint("BOTTOMLEFT", frame, "BOTTOMLEFT", 4, 4)
    post:SetPoint("BOTTOMRIGHT", frame, "BOTTOMRIGHT", -4, 4)
    post:SetHeight(POST_HEIGHT)
    Background(post, 0.45)
    local postEdge = post:CreateTexture(nil, "ARTWORK")
    postEdge:SetColorTexture(1, 0.82, 0, 0.35)
    postEdge:SetPoint("TOPLEFT", post, "TOPLEFT", 0, 0)
    postEdge:SetPoint("TOPRIGHT", post, "TOPRIGHT", 0, 0)
    postEdge:SetHeight(1)

    -- Current auctions: a box from under the card down to the post box.
    local auctions = CreateFrame("Frame", nil, frame)
    auctions:SetPoint("TOPLEFT", stats, "BOTTOMLEFT", 0, -6)
    auctions:SetPoint("BOTTOMRIGHT", post, "TOPRIGHT", -4, 4)
    self.d.auctions = auctions
    local header = Label(auctions, "Current auctions", "GameFontNormal")
    header:SetPoint("TOPLEFT", auctions, "TOPLEFT", 0, -4)
    local refresh = Button(auctions, "Refresh", 64, function() ns.Search:Refresh() end)
    refresh:SetPoint("TOPRIGHT", auctions, "TOPRIGHT", 0, 0)
    Tooltip(refresh, "Search the auction house again.")
    local state = Line(auctions, "", "GameFontDisableSmall", 200)
    state:SetPoint("TOPLEFT", auctions, "TOPLEFT", 120, -6)
    self.d.state = state

    -- Column titles sit at the same x as the row texts.
    local COLS = { price = { 4, 112 }, qty = { 120, 52 }, left = { 182, 84 }, owner = { 274 } }
    local columns = CreateFrame("Frame", nil, auctions)
    columns:SetPoint("TOPLEFT", auctions, "TOPLEFT", 0, -24)
    columns:SetPoint("BOTTOMRIGHT", auctions, "TOPRIGHT", -14, -36)
    for key, title in pairs({ price = "Unit price", qty = "Quantity", left = "Time left", owner = "Seller" }) do
        local fs = Line(columns, title, "GameFontDisableSmall", COLS[key][2])
        fs:SetPoint("LEFT", columns, "LEFT", COLS[key][1], 0)
        if key == "qty" then
            fs:SetJustifyH("RIGHT")
        end
    end

    local function Cell(row, key, justify)
        local fs = Line(row, "", "GameFontHighlightSmall", COLS[key][2])
        fs:SetPoint("LEFT", row, "LEFT", COLS[key][1], 0)
        if justify then
            fs:SetJustifyH(justify)
        end
        return fs
    end
    local list = ScrollList(auctions, AUCTION_ROWS, function(parent)
        local row = CreateFrame("Button", nil, parent)
        row.price = Cell(row, "price")
        row.qty = Cell(row, "qty", "RIGHT")
        row.left = Cell(row, "left")
        row.owner = Cell(row, "owner")
        row.owner:SetPoint("RIGHT", row, "RIGHT", -4, 0)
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
        row:SetScript("OnEnter", function(self)
            GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
            GameTooltip:SetText("Click to undercut this auction.", 1, 1, 1)
            GameTooltip:Show()
        end)
        row:SetScript("OnLeave", function() GameTooltip:Hide() end)
        return row
    end, function(row, a)
        row.auction = a
        row.price:SetText(a.unitPrice and ns.MoneyString(a.unitPrice) or "bid only")
        row.qty:SetText(tostring(a.quantity or 1))
        row.left:SetText(TimeLeftText(a))
        row.owner:SetText(a.mine and "|cff4fc3f7You|r" or (a.owner or ""))
    end)
    list:SetPoint("TOPLEFT", auctions, "TOPLEFT", 0, -38)
    list:SetPoint("BOTTOMRIGHT", auctions, "BOTTOMRIGHT", 0, 0)
    if list.SetClipsChildren then
        list:SetClipsChildren(true)
    end
    self.auctionList = list

    -- Post box, row 1: quantity and unit price; the Post button on the right.
    local qtyLabel = Label(post, "Quantity")
    qtyLabel:SetPoint("TOPLEFT", post, "TOPLEFT", 8, -12)
    local qty = NumberBox(post, 40, function() UI:RefreshTotals() end)
    qty:SetPoint("LEFT", qtyLabel, "RIGHT", 10, 0)
    local maxButton = Button(post, "Max", 40, function()
        if UI.selected then
            qty:SetText(tostring(UI.selected.count))
            UI:RefreshTotals()
        end
    end)
    maxButton:SetPoint("LEFT", qty, "RIGHT", 4, 0)
    Tooltip(maxButton, "Sell all you have in your bags.")

    local priceLabel = Label(post, "Unit price")
    priceLabel:SetPoint("LEFT", maxButton, "RIGHT", 16, 0)
    local money = MoneyInput(post, function()
        UI.priceEdited = true
        UI.d.reason:SetText("Your price.")
        UI:RefreshTotals()
    end)
    money:SetPoint("LEFT", priceLabel, "RIGHT", 10, 0)

    local postButton = Button(post, "Post", 96, function() UI:DoPost() end)
    postButton:SetHeight(46)
    if postButton.SetMotionScriptsWhileDisabled then
        postButton:SetMotionScriptsWhileDisabled(true)   -- the tooltip says why it is off
    end
    postButton:SetScript("OnEnter", function(self)
        if self.toneTip then
            GameTooltip:SetOwner(self, "ANCHOR_TOP")
            GameTooltip:SetText(self.toneTip, 1, 1, 1, 1, true)
            GameTooltip:Show()
        end
    end)
    postButton:SetScript("OnLeave", function() GameTooltip:Hide() end)
    postButton:SetPoint("TOPRIGHT", post, "TOPRIGHT", -6, -6)

    -- Row 2: where the price comes from.
    local suggested = Button(post, "Suggested", 78, function()
        UI.priceEdited = false
        UI:ApplySuggestion()
    end)
    suggested:SetPoint("TOPLEFT", post, "TOPLEFT", 58, -32)
    local useLabel = Label(post, "Use")
    useLabel:SetPoint("LEFT", post, "TOPLEFT", 8, -42)
    Tooltip(suggested, "The price the add-on suggests (price mode and settings above).")
    local last = Button(post, "Last price", 74, function()
        local remembered = UI.selected and ns.db.lastPrices[UI.selected.key]
        if remembered then
            UI:SetPrice(remembered.price, "the price you used last time", true)
        end
    end)
    last:SetPoint("LEFT", suggested, "RIGHT", 4, 0)
    Tooltip(last, "The unit price you posted this item at last time.")
    local flip = Button(post, "Flip price", 74, function()
        local item = UI.selected
        local price, from = nil, nil
        if item then
            price, from = ns.Data:FlipPrice(item.itemID, item.suffix)
        end
        if price then
            UI:SetPrice(ns.RoundPrice(price), ns.Data.FLIP_REASON[from], true)
        end
    end)
    flip:SetPoint("LEFT", last, "RIGHT", 4, 0)
    Tooltip(flip, "The resale price the app calculated when you bought this item as a flip.")
    self.d.flipButton = flip

    -- Rows 3 and 4: why this price, then what the post costs. One line each,
    -- cut with "..." when long; hover the box for the whole text.
    local reason = Line(post, "", "GameFontDisableSmall")
    reason:SetPoint("TOPLEFT", post, "TOPLEFT", 8, -60)
    reason:SetPoint("TOPRIGHT", post, "TOPRIGHT", -8, -60)
    local totals = Line(post, "", "GameFontHighlightSmall")
    totals:SetPoint("TOPLEFT", post, "TOPLEFT", 8, -76)
    totals:SetPoint("TOPRIGHT", post, "TOPRIGHT", -8, -76)
    local hover = CreateFrame("Frame", nil, post)
    hover:SetPoint("TOPLEFT", post, "TOPLEFT", 0, -56)
    hover:SetPoint("BOTTOMRIGHT", post, "BOTTOMRIGHT", 0, 0)
    hover:EnableMouse(true)
    hover:SetScript("OnEnter", function(self)
        GameTooltip:SetOwner(self, "ANCHOR_TOP")
        GameTooltip:SetText(reason:GetText() or "", 1, 1, 1, 1, true)
        GameTooltip:AddLine(totals:GetText() or "", 1, 1, 1, true)
        GameTooltip:Show()
    end)
    hover:SetScript("OnLeave", function() GameTooltip:Hide() end)

    self.d.qty, self.d.money, self.d.reason, self.d.totals = qty, money, reason, totals
    self.d.postButton, self.d.lastButton, self.d.postBox = postButton, last, post
end

-- What the app knows about an item to sell, as the blocks of the info card
-- (Card.lua): the price to sell within 2 / 8 / 24 h with the chosen one
-- highlighted, the usual price, floor and max, how fast it sells, the app's
-- advice on when to sell and how your own auctions of it went.
-- craft: CraftCost.Floor of the item (nil when not a craft you know or the
-- crafting floor is off): adds its cost and break-even price (1.19.0).
function UI.SellBlocks(e, settings, market, timingHours, now, craft)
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
            local v = e["p" .. h]
            -- too few sales for an 80 % price at this horizon
            tiles[#tiles + 1] = { label = "Within " .. h .. " h",
                                  value = (v and v > 0) and m(v) or "no data",
                                  color = not (v and v > 0) and "gray" or nil,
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
        -- one row: the chance to sell at the recommended price in 2, 8 and 24 h
        local items = {}
        for _, c in ipairs(chances) do
            local chance = c[2] or 0
            items[#items + 1] = { label = string.format("Sells within %d h", c[1]),
                value = string.format("%d %%", math.floor(chance * 100 + 0.5)), fraction = chance,
                color = chance >= 0.8 and "green" or (chance >= 0.5 and "orange" or "red") }
        end
        blocks[#blocks + 1] = { kind = "chances", label = "Chance to sell at " .. m(e.rec), items = items }
    end
    if e.up == 1 then
        blocks[#blocks + 1] = { kind = "note", color = "orange",
            text = "The cheapest listing is dearer than every recent sale: the app follows it up, so the chance is lower than usual." }
    end
    if e.mine and e.mine > 0 then
        blocks[#blocks + 1] = { kind = "note", color = "white",
            text = string.format("You have %d listed: the app does not count them as competition.", e.mine) }
    end
    local rows = {
        { label = "Floor (lowest worth posting)", value = m(e.floor) },
        { label = "Max (rarely sells above)", value = m(e.max) } }
    local craftRows, craftRaises = UI.CraftRows(craft, e.floor)
    if craftRaises then
        -- the crafting cost is the real floor: show it there, in orange
        rows[1] = { label = "Floor (your craft cost)", value = m(craft.price), color = "orange" }
    end
    for _, r in ipairs(craftRows or {}) do
        rows[#rows + 1] = r
    end
    blocks[#blocks + 1] = { kind = "grid", columns = 2, rows = rows }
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

-- The crafting cost rows of the sell card (1.19.0): the cost per unit (when
-- you crafted it, else today's materials) and the break-even price, (cost +
-- deposit of one unit) / (1 - AH cut), under which the add-on never suggests
-- posting. Returns the rows (nil without a crafting cost) and whether the
-- break-even is above the app's floor `appFloor`.
UI.CRAFT_SOURCE_LABEL = { recorded = "Craft cost (when crafted)", current = "Craft cost (today's mats)" }

function UI.CraftRows(craft, appFloor)
    if not (craft and craft.price and craft.price > 0 and craft.cost) then
        return nil, false
    end
    local rows = {
        { label = UI.CRAFT_SOURCE_LABEL[craft.source] or "Craft cost",
          value = ns.MoneyString(math.floor(craft.cost + 0.5)), color = "yellow" },
        { label = "Break-even (+ AH costs)", value = ns.MoneyString(craft.price), color = "yellow" },
    }
    return rows, not (appFloor and appFloor >= craft.price)
end

-- The Post button follows the app's advice (1.16.0): green "Post now" when
-- the app says sell now, orange "Post (wait)" when it says wait (also when
-- the suggestion is Wait: the floor is above the cheapest auction), plain
-- "Post" when the app has no advice.
UI.POST_TONES = {
    now = { text = "Post now", color = { 0.3, 0.9, 0.3 }, tip = "The app says: sell now." },
    wait = { text = "Post (wait)", color = { 1, 0.55, 0.1 },
             tip = "The app says: better to wait. You can still post at the price you typed." },
}

-- "now", "wait" or nil, from the app's advice and the suggestion.
function UI.PostTone(entry, waitSuggested, timingHours, now)
    if waitSuggested then
        return "wait"
    end
    local advice = ns.Data.Timing(entry, timingHours, now)
    if not advice then
        return nil
    end
    if advice.tone == "wait" then
        return "wait"
    end
    return "now"     -- "now", and "stuck" (sell now at the 2 h price)
end

local function TintButton(b, color)
    local parts = { b.Left, b.Middle, b.Right }
    for _, getter in ipairs({ "GetNormalTexture", "GetPushedTexture", "GetHighlightTexture" }) do
        local ok, tex = pcall(b[getter], b)
        parts[#parts + 1] = ok and tex or nil
    end
    for _, tex in pairs(parts) do
        if type(tex) == "table" and tex.SetVertexColor then
            if tex.SetDesaturated then
                tex:SetDesaturated(color ~= nil)
            end
            if color then
                tex:SetVertexColor(color[1], color[2], color[3])
            else
                tex:SetVertexColor(1, 1, 1)
            end
        end
    end
end

function UI:RefreshPostTone()
    local item = self.selected
    local tone = nil
    if item then
        local app = ns.Data:App()
        tone = UI.PostTone(item.entry, self.waitSuggested, app and app.timingHours)
    end
    self.postTone = tone
    local style = tone and UI.POST_TONES[tone]
    local b = self.d.postButton
    local tips = {}
    -- Post needs a price: with none (a Wait suggestion leaves the price
    -- empty) the button says so instead of looking like a Post you cannot click.
    local missing = item and UI.PostBlocker(self.d.money:Get(), tonumber(self.d.qty:GetText()) or 0, ns.ahOpen)
    if missing then
        b:SetText(missing.text)
        tips[#tips + 1] = missing.tip
    else
        b:SetText(style and style.text or "Post")
    end
    if style then
        tips[#tips + 1] = style.tip
    end
    TintButton(b, style and style.color)
    b.toneTip = #tips > 0 and table.concat(tips, "\n") or nil
end

-- Why Post cannot be clicked now ({ text, tip }), or nil when it can.
function UI.PostBlocker(price, quantity, ahOpen)
    if not price then
        return { text = "Type a price", tip = "No price yet: type a unit price (or click Last price)"
            .. " to post. A Wait suggestion leaves the price empty on purpose." }
    elseif quantity <= 0 then
        return { text = "Set quantity", tip = "Type how many to post." }
    elseif not ahOpen then
        return { text = "Post", tip = "The auction house is closed." }
    end
    return nil
end

function UI:SetPrice(copper, reason, byUser)
    self.d.money:Set(copper)
    self.d.reason:SetText(reason and ("Suggested: " .. reason .. ".") or "")
    self.priceEdited = byUser or false
    self:RefreshTotals()
end

-- The deposit of one unit of the item for the duration Post would use (nil
-- when the game cannot tell), for the crafting cost floor.
function UI.DepositPerUnit(item)
    if not (ns.Post and item and item.location) then
        return nil
    end
    local durationIndex = ns.Data.DurationIndex(ns.settings, item.entry)
    local isCommodity = ns.Search.IsCommodity(item.location)
    return ns.Post.Deposit(item, item.location, durationIndex, 1, isCommodity)
end

function UI:ApplySuggestion()
    local item = self.selected
    if not item then
        return
    end
    local search = ns.Search.current
    local auctions = search and search.item and search.item.key == item.key and search.auctions or {}
    local flip, flipFrom = ns.Data:FlipPrice(item.itemID, item.suffix)
    local craft = ns.CraftCost and ns.CraftCost.Floor(item.itemID, UI.DepositPerUnit(item)) or nil
    local price, reason = ns.Data.Suggest(item.entry, auctions, ns.settings, flip, flipFrom, craft)
    if search and search.state ~= "done" and price then
        reason = reason .. " (still reading the auctions)"
    end
    self.suggested = price
    self.waitSuggested = price == nil and type(reason) == "string" and reason:find("^Wait") ~= nil
    self:SetPrice(price, reason, false)
    if not price then
        self.d.reason:SetText(reason)
    end
    self:RefreshPostTone()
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
    local parts = { "Duration " .. DurationLabel(durationIndex) .. (auto and " (app advice)" or "") }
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
    self.d.totals:SetText(table.concat(parts, "  |cff777777·|r  "))
    self.d.postButton:SetEnabled(price ~= nil and quantity > 0 and ns.ahOpen)
    self:RefreshPostTone()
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
        self.waitSuggested = false
        self:RefreshPostTone()
        self:RefreshTotals()
        return
    end
    d.icon:SetTexture(item.icon)
    d.name:SetText(QualityColor(item.quality) .. (item.name or "?") .. "|r")
    d.owned:SetText(string.format("In your bags: %d", item.count))
    local e = item.entry
    local market = ns.Data:CurrentMarket()
    local craft = ns.CraftCost and ns.CraftCost.Floor(item.itemID, UI.DepositPerUnit(item), market) or nil
    if e then
        local app = ns.Data:App()
        d.stats:Render(UI.SellBlocks(e, ns.settings, market, app and app.timingHours, nil, craft))
    else
        local blocks = { { kind = "note", color = "gray",
            text = ns.Data:Problem() or ("The app has no price for this item in " .. ns.Data.MarketName(market) .. ".") } }
        local craftRows = UI.CraftRows(craft)
        if craftRows then
            blocks[#blocks + 1] = { kind = "grid", columns = 2, rows = craftRows }
        end
        d.stats:Render(blocks)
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
    self:RefreshPostTone()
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
