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
-- Auction Forever Scanner: show no window of its own, its strip is in our tab (2.0.0).
PriceBrokerForever_ScannerStrip = true
local ROW_HEIGHT = 18
local LIST_WIDTH = 214
local AUCTION_ROWS = 14    -- most rows of the current auctions list (it shows the ones that fit)
local BAG_PRICE_WIDTH = 78 -- the price column of the bag list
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

-- The footer buttons' widths before a label fits them (S1 18-12: "Scan all
-- auctions" ran over "Send to the app" in a 74 px button).
local STRIP_MIN_WIDTH = setmetatable({}, { __mode = "k" })

-- A button as wide as its label needs (at least `minWidth`): the game's
-- measure when it has one, else about 6.6 px a character (GameFontNormal).
local function FitButton(button, minWidth, text)
    local fs = button.GetFontString and button:GetFontString()
    local measure = fs and (fs.GetUnboundedStringWidth or fs.GetStringWidth)
    local w = measure and measure(fs)
    if type(w) ~= "number" or w <= 0 then
        w = #(text or "") * 6.6
    end
    button:SetWidth(math.max(minWidth or 0, math.ceil(w) + 24))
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

-- Top bar, footer and settings (10G.2-F1) ------------------------------------------
--
--   [Settings] [Price: Smart v] [Sell within: 8 h v] [Duration: Auto v]   PvE Horde (auto) · prices 2 h old
--   ... bags | the app recommends + evidence | your post ...
--   Scanner: full scan 14 min ago (Horde) · next full scan in 1 min   [Scan now] [Send to the app]
--
-- The chips open a small menu (2 clicks to change one, report 35 §2 #1).
-- The gear opens every setting under the bar, as before.

local BAR_HEIGHT = 24
local FOOT_HEIGHT = 22
local SETTINGS_HEIGHT = 56
local TICKET_WIDTH = 236

-- The chips: what each one sets and its choices.
UI.CHIPS = {
    { key = "priceMode", label = "Price", width = 96, choices = {
        { value = "smart", text = "Smart" }, { value = "app", text = "App" },
        { value = "undercut", text = "Undercut" }, { value = "flip", text = "Flip" } } },
    { key = "sellWithin", label = "Sell within", width = 112, choices = {
        { value = 2, text = "2 h" }, { value = 8, text = "8 h" }, { value = 24, text = "24 h" } } },
    { key = "duration", label = "Duration", width = 104, choices = {
        { value = 0, text = "Auto" }, { value = 1 }, { value = 2 }, { value = 3 } } },
}

-- The text of a chip choice (durations use the game's names).
function UI.ChoiceText(chip, choice)
    if chip.key == "duration" and choice.value ~= 0 then
        return DurationLabel(choice.value)
    end
    return choice.text
end

-- The chip's label: "Price: Smart".
function UI.ChipText(chip, settings)
    local current = (settings or ns.settings)[chip.key]
    for _, choice in ipairs(chip.choices) do
        if choice.value == current then
            return chip.label .. ": " .. UI.ChoiceText(chip, choice)
        end
    end
    return chip.label .. ": " .. tostring(current)
end

-- The menu of a chip: one button per choice under the chip; a click sets
-- the setting (ns.SetSetting, as the settings box does) and closes it.
function UI:OpenChipMenu(chipIndex)
    local chip = UI.CHIPS[chipIndex]
    local menu = self.chipMenu
    if not menu then
        menu = CreateFrame("Frame", nil, self.panel)
        menu:SetFrameStrata("DIALOG")
        Background(menu, 0.92)
        menu.buttons = {}
        self.chipMenu = menu
    end
    if menu:IsShown() and menu.chip == chipIndex then
        menu:Hide()
        return
    end
    menu.chip = chipIndex
    for _, b in ipairs(menu.buttons) do
        b:Hide()
    end
    local anchor = self.controls.chips[chipIndex]
    menu:ClearAllPoints()
    menu:SetPoint("TOPLEFT", anchor, "BOTTOMLEFT", 0, -2)
    menu:SetSize(chip.width, #chip.choices * 20 + 4)
    for i, choice in ipairs(chip.choices) do
        local b = menu.buttons[i]
        if not b then
            b = Button(menu, "", chip.width - 4, nil)
            menu.buttons[i] = b
        end
        b:SetWidth(chip.width - 4)
        b:ClearAllPoints()
        b:SetPoint("TOPLEFT", menu, "TOPLEFT", 2, -2 - (i - 1) * 20)
        b:SetText(UI.ChoiceText(chip, choice))
        if ns.settings[chip.key] == choice.value then
            b:LockHighlight()
        else
            b:UnlockHighlight()
        end
        b:SetScript("OnClick", function()
            menu:Hide()
            ns.SetSetting(chip.key, choice.value)
        end)
        b:Show()
    end
    menu:Show()
end

function UI:CreateSettingsBar(panel)
    local bar = CreateFrame("Frame", nil, panel)
    bar:SetPoint("TOPLEFT", panel, "TOPLEFT", 0, 0)
    bar:SetPoint("TOPRIGHT", panel, "TOPRIGHT", 0, 0)
    bar:SetHeight(BAR_HEIGHT)
    Background(bar)
    self.settingsBar = bar
    local controls = {}
    local function Changed(key, value)
        ns.SetSetting(key, value)
    end

    -- The gear, the chips, the market and the age of the prices.
    local gear = Button(bar, "Settings", 64, function() UI:ToggleSettings() end)
    gear:SetPoint("TOPLEFT", bar, "TOPLEFT", 2, -2)
    Tooltip(gear, "Settings", "Every setting of the Sell tab: market, price mode, undercut and the safety limits."
        .. " Market, price mode, undercut and sell within are kept for each character.")
    controls.gear = gear
    controls.chips = {}
    local previous = gear
    for i, chip in ipairs(UI.CHIPS) do
        local b = Button(bar, "", chip.width, function() UI:OpenChipMenu(i) end)
        b:SetPoint("LEFT", previous, "RIGHT", 4, 0)
        Tooltip(b, chip.label, "Click to choose. The same setting as in Settings.")
        controls.chips[i] = b
        previous = b
    end
    local status = Line(bar, "", "GameFontDisableSmall", 220)
    status:SetPoint("TOPRIGHT", bar, "TOPRIGHT", -6, -6)
    status:SetJustifyH("RIGHT")
    controls.status = status

    -- The footer: the in-game scanner (Auction Forever Scanner) in one line.
    local foot = CreateFrame("Frame", nil, panel)
    foot:SetPoint("BOTTOMLEFT", panel, "BOTTOMLEFT", 0, 0)
    foot:SetPoint("BOTTOMRIGHT", panel, "BOTTOMRIGHT", 0, 0)
    foot:SetHeight(FOOT_HEIGHT)
    Background(foot)
    self.footer = foot
    local send = Button(foot, "Send to the app", 112, function() UI:RunStripAction("primary") end)
    send:SetPoint("TOPRIGHT", foot, "TOPRIGHT", -2, -1)
    Tooltip(send, "Send to the app", "The game writes the scans to disk only when the interface"
        .. " reloads (or at logout). This reloads it now, so the Auction Forever app imports them"
        .. " a few minutes later.")
    STRIP_MIN_WIDTH[send] = 112
    local scan = Button(foot, "Scan now", 74, function() UI:RunStripAction("secondary") end)
    -- as wide as its longest label from the start, so a countdown label
    -- ("Scan in ...") does not resize it every second (review rc4 P2-3)
    STRIP_MIN_WIDTH[scan] = math.ceil(#"Scan all auctions" * 6.6) + 24
    scan:SetPoint("RIGHT", send, "LEFT", -4, 0)
    Tooltip(scan, "Scan now", "A full scan of this auction house for the app (Auction Forever Scanner)."
        .. " The server allows one full scan every 15 minutes per account, shared with Auctionator and TSM.")
    local strip = Line(foot, "", "GameFontHighlightSmall")
    strip:SetPoint("TOPLEFT", foot, "TOPLEFT", 6, -5)
    strip:SetPoint("TOPRIGHT", scan, "TOPLEFT", -8, -4)
    local stripHover = CreateFrame("Frame", nil, foot)
    stripHover:SetPoint("TOPLEFT", foot, "TOPLEFT", 0, 0)
    stripHover:SetPoint("BOTTOMRIGHT", scan, "BOTTOMLEFT", -4, -1)
    stripHover:EnableMouse(true)
    stripHover:SetScript("OnEnter", function(self)
        GameTooltip:SetOwner(self, "ANCHOR_TOP")
        GameTooltip:SetText("Auction Forever Scanner", 1, 1, 1)
        GameTooltip:AddLine(UI.scannerTip or "", 1, 1, 1, true)
        GameTooltip:Show()
    end)
    stripHover:SetScript("OnLeave", function() GameTooltip:Hide() end)
    -- Scanner API v2: a click on the line opens the Scanner's own window.
    stripHover:SetScript("OnMouseUp", function()
        local api = UI.ScannerAPI()
        if api and (api.apiVersion or 1) >= 2 and type(api.OpenDetails) == "function" then
            pcall(api.OpenDetails)
        end
    end)
    stripHover.elapsed = 0
    stripHover:SetScript("OnUpdate", function(self, elapsed)
        self.elapsed = self.elapsed + (elapsed or 0)
        if self.elapsed >= 1 then
            self.elapsed = 0
            UI:RefreshScanner()
            UI:CheckPostStatus()
        end
    end)
    self.strip = { text = strip, scan = scan, send = send }

    -- The settings, under the bar while the gear is open.
    local box = CreateFrame("Frame", nil, panel)
    box:SetPoint("TOPLEFT", bar, "BOTTOMLEFT", 0, -2)
    box:SetPoint("TOPRIGHT", bar, "BOTTOMRIGHT", 0, -2)
    box:SetHeight(SETTINGS_HEIGHT)
    Background(box, 0.5)
    box:Hide()
    self.settingsBox = box

    -- Row 1: where and how long: market, sell within, duration; the age of
    -- the app's prices on the right.
    local marketLabel = Label(box, "Market")
    local market = Button(box, "", 124, function()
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
    market:SetPoint("TOPLEFT", box, "TOPLEFT", 50, -5)
    marketLabel:SetPoint("RIGHT", market, "LEFT", -6, 0)
    Tooltip(market, "Market (server type + auction house)",
        "Auto uses this realm and the auctioneer's faction. Click to choose another market of the app's data.")
    controls.market = market

    local sellLabel = Label(box, "Sell within")
    sellLabel:SetPoint("LEFT", market, "RIGHT", 16, 0)
    local sell = Segmented(box, { { text = "2 h", value = 2, width = 40 }, { text = "8 h", value = 8, width = 40 },
                                  { text = "24 h", value = 24, width = 42 } },
        function() return ns.settings.sellWithin end, function(v) Changed("sellWithin", v) end)
    sell:SetPoint("LEFT", sellLabel, "RIGHT", 6, 0)
    for _, b in ipairs(sell.buttons) do
        Tooltip(b, "The app's price for selling within " .. b.value .. " hours (its model aims at 80 %; the chance is shown only where the app estimated it).")
    end
    controls.sell = sell

    local durationLabel = Label(box, "Duration")
    durationLabel:SetPoint("LEFT", sell:Last(), "RIGHT", 16, 0)
    local duration = Segmented(box, {
        { text = "Auto", value = 0, width = 44 }, { text = DurationLabel(1), value = 1, width = 40 },
        { text = DurationLabel(2), value = 2, width = 40 }, { text = DurationLabel(3), value = 3, width = 42 },
    }, function() return ns.settings.duration end, function(v) Changed("duration", v) end)
    duration:SetPoint("LEFT", durationLabel, "RIGHT", 6, 0)
    Tooltip(duration.buttons[1], "Auto: the auction duration the app advises for this item.")
    controls.duration = duration


    -- Row 2: how the price is chosen: price mode, undercut, safety limits.
    local mode = Segmented(box, {
        { text = "Smart", value = "smart", width = 54 }, { text = "App", value = "app", width = 44 },
        { text = "Undercut", value = "undercut", width = 70 }, { text = "Flip", value = "flip", width = 40 },
    }, function() return ns.settings.priceMode end, function(v) Changed("priceMode", v) end)
    -- lined up with the market button above, its label right-aligned before it
    mode:SetPoint("TOPLEFT", market, "BOTTOMLEFT", 0, -6)
    local modeLabel = Label(box, "Price")
    modeLabel:SetPoint("RIGHT", mode.buttons[1], "LEFT", -6, 0)
    local help = {
        smart = "Smart: the app's price, but undercut the cheapest other auction when it is cheaper.",
        app = "App: always the app's recommended price.",
        undercut = "Undercut: always undercut the cheapest other auction.",
        flip = "Flip: the flip's original target (the resale price the app calculated when you"
            .. " bought it from the buy list), only while the app's recent sales still support it."
            .. " Otherwise, and for items that are not a flip, the Smart price.",
    }
    for _, b in ipairs(mode.buttons) do
        Tooltip(b, help[b.value])
    end
    controls.mode = mode

    local undercutLabel = Label(box, "Undercut %")
    undercutLabel:SetPoint("LEFT", mode:Last(), "RIGHT", 16, 0)
    local undercut = NumberBox(box, 28, function(self)
        Changed("undercutPercent", math.min(50, tonumber(self:GetText()) or 0))
    end)
    undercut:SetMaxLetters(2)
    undercut:SetPoint("LEFT", undercutLabel, "RIGHT", 10, 0)
    Tooltip(undercut, "How much to undercut the cheapest other auction, in % (0 = by the smallest step).")
    controls.undercut = undercut

    local floor = CheckBox(box, "Never below floor", function() return ns.settings.respectFloor end,
        function(v) Changed("respectFloor", v) end)
    floor:SetPoint("LEFT", undercut, "RIGHT", 12, 0)
    Tooltip(floor, "Never suggest less than the app's floor price (the lowest price worth posting at). When the floor is above the cheapest other auction it suggests Wait (no price) instead; /pbf floorwait switches to posting at the floor.")
    controls.floor = floor

    local cheapest = CheckBox(box, "Never below cheapest", function()
        return ns.settings.neverBelowCheapest ~= false end,
        function(v) Changed("neverBelowCheapest", v) end)
    cheapest:SetPoint("LEFT", floor.label, "RIGHT", 10, -1)
    Tooltip(cheapest, "In every price mode: when the cheapest other auction on sale now is"
        .. " dearer than the suggested price (cheaper ones sold since the app's last"
        .. " download), undercut it instead (at most +50 % over the app's price).")
    controls.cheapest = cheapest


    -- The Scanner's auction house is set on the Settings page (10G.2-E,
    -- key scannerHouse), no longer here.

    self.controls = controls
end

function UI:ToggleSettings(open)
    if open == nil then
        open = not self.settingsBox:IsShown()
    end
    self.settingsBox:SetShown(open)
    self:PlaceContent()
    self:RefreshSettings()
end

-- The bags (and the item, anchored to them) start under the bar, or under
-- the settings while they are open.
function UI:PlaceContent()
    if not self.bagFrame then
        return
    end
    local above = self.settingsBox:IsShown() and self.settingsBox or self.settingsBar
    self.bagFrame:ClearAllPoints()
    self.bagFrame:SetPoint("TOPLEFT", above, "BOTTOMLEFT", 0, -4)
    self.bagFrame:SetPoint("BOTTOMLEFT", self.footer, "TOPLEFT", 0, 3)
    self.bagFrame:SetWidth(LIST_WIDTH)
end

-- Prices older than this are called out as stale (the journal's own limit).
UI.STALE_SECONDS = 86400

-- The market and the age of the app's prices, for the top bar: a warning
-- mark and words when they are missing or stale, never colour alone.
-- PR A0 (report 45 F9): the age is that of the market's newest scan behind
-- the prices (Data.MarketAgeOf), not when the file was written; `market`
-- defaults to the current one.
function UI.DataAgeText(marketText, app, problem, now, market)
    if problem then
        return marketText .. "  ·  " .. ns.Style.Wrap("error", "[X] No app prices") .. " (/pbf)"
    end
    local age, kind = ns.Data.MarketAgeOf(app, market or (ns.Data:CurrentMarket()), now)
    if kind == "unknown" then
        return marketText .. "  ·  " .. ns.Style.Wrap("warning", "[?] prices of unknown age") .. " (/pbf)"
    end
    local words = "prices " .. ns.Data.AgeWords(age, kind)
    if age > UI.STALE_SECONDS then
        return marketText .. "  ·  " .. ns.Style.Wrap("warning", "[!] " .. words)
    end
    return marketText .. "  ·  " .. words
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
    local open = self.settingsBox:IsShown()
    c.gear:SetText(open and "Close" or "Settings")
    if open then
        c.gear:LockHighlight()
    else
        c.gear:UnlockHighlight()
    end
    for i, chip in ipairs(UI.CHIPS) do
        c.chips[i]:SetText(UI.ChipText(chip))
    end
    if self.chipMenu then
        self.chipMenu:Hide()
    end
    c.status:SetText(UI.DataAgeText(text, ns.Data:App(), ns.Data:Problem()))
    self:RefreshScanner()
end

-- The scanner strip ----------------------------------------------------------------

-- Auction Forever Scanner's API (its API.lua), or nil when it is not loaded.
function UI.ScannerAPI()
    local api = AuctionForeverScanner_API
    if type(api) == "table" and type(api.Status) == "function" then
        return api
    end
    return nil
end

-- What the strip says, from the scanner's status: text, tooltip, whether
-- Scan now can be clicked and whether Send to the app is the next step.
function UI.ScannerLine(status, now)
    if not status then
        return "|cff9d9d9dAuction Forever Scanner is not enabled: no full scans for the app.|r",
            "Enable the Auction Forever Scanner addon to scan the auction house for the app.", false, false
    end
    now = now or time()
    local next
    if status.busy then
        return "|cffffd100Scanning:|r " .. (status.message or "..."), status.message, false, false
    elseif (status.cooldownLeft or 0) > 0 then
        next = "next full scan in " .. ns.FormatAge(status.cooldownLeft)
    else
        next = "|cff4dff4da full scan is available now|r"
    end
    local tip = "Saved scans reach the app when the game writes them to disk: at a reload of the"
        .. " interface (Send to the app) or at logout."
    if status.unsent then
        return "|cff4dff4dScan saved.|r Send it to the app now?  ·  " .. next, tip, (status.cooldownLeft or 0) <= 0, true
    end
    local text
    if status.lastFullAt then
        text = string.format("Full scan: %s ago (%s)", ns.FormatAge(now - status.lastFullAt),
            status.lastFullHouse or "?")
    else
        text = "No full scan yet"
    end
    if status.house then
        tip = tip .. " Auction house: " .. status.house .. (status.houseSource == "manual" and " (set by you)." or " (auto).")
    end
    return text .. "  ·  " .. next, tip, (status.cooldownLeft or 0) <= 0, false
end

-- Scanner API v2 (10G.2-F3, docs/audit/37): the Scanner's own status line,
-- { kind, word, text, tip, progress, action, secondary }, drawn here as
-- "[mark] word" in the status colour then the rest of the text. nil when the
-- Scanner is older (apiVersion 1) or the call fails: the caller falls back to
-- UI.ScannerLine.
function UI.ScannerLineV2(api, now)
    if not api or (api.apiVersion or 1) < 2 or type(api.StripLine) ~= "function" then
        return nil
    end
    local ok, line = pcall(api.StripLine, now)
    if not ok or type(line) ~= "table" or type(line.text) ~= "string" then
        return nil
    end
    local word = line.word or ""
    local rest = line.text
    if word ~= "" and rest:sub(1, #word) == word then
        rest = rest:sub(#word + 1)
    end
    local text = ns.Style.StatusText(line.kind, word ~= "" and word or nil) .. rest
    if type(line.progress) == "number" then
        text = text .. string.format("  (%d %%)", math.floor(line.progress * 100 + 0.5))
    end
    return text, line.tip, line.action, line.secondary
end

-- One footer button from a v2 action { id, label, enabled, tip } (nil hides it).
local function ShowStripAction(button, action)
    button:SetShown(action ~= nil)
    if not action then
        return
    end
    button:SetText(action.label or action.id or "")
    FitButton(button, STRIP_MIN_WIDTH[button] or 74, action.label or action.id or "")
    button:SetEnabled(action.enabled ~= false and (action.id ~= "scan" or ns.ahOpen))
    button:UnlockHighlight()
end

-- A click on a footer button: the v2 action it shows, or (Scanner API v1)
-- Send to the app / Scan now.
function UI:RunStripAction(slot)
    local action = self.stripActions and self.stripActions[slot]
    local api = UI.ScannerAPI()
    if action and api and type(api.Run) == "function" then
        local ok, done, message = pcall(api.Run, action.id)
        if ok and not done and message then
            ns.Print(message)
        end
        self:RefreshScanner()
        return
    end
    if slot == "primary" then
        self:SendScansToApp()
    else
        self:StartFullScan()
    end
end

function UI:RefreshScanner()
    if not self.strip then
        return
    end
    local api = UI.ScannerAPI()
    local v2text, v2tip, primary, secondary = UI.ScannerLineV2(api)
    if v2text then
        self.strip.text:SetText(v2text)
        self.scannerTip = v2tip
        self.stripActions = { primary = primary, secondary = secondary }
        ShowStripAction(self.strip.send, primary)
        ShowStripAction(self.strip.scan, secondary)
        return
    end
    self.stripActions = nil
    self.strip.send:SetText("Send to the app")
    self.strip.scan:SetText("Scan now")
    local ok, status = false, nil
    if api then
        ok, status = pcall(api.Status)
        if not ok then
            status = nil
        end
    end
    local text, tip, canScan, sendNext = UI.ScannerLine(status)
    self.strip.text:SetText(text)
    self.scannerTip = tip
    self.strip.scan:SetShown(status ~= nil)
    self.strip.send:SetShown(status ~= nil)
    self.strip.scan:SetEnabled(canScan and ns.ahOpen)
    self.strip.send:SetEnabled(status ~= nil and not status.busy)
    if sendNext then
        self.strip.send:LockHighlight()
    else
        self.strip.send:UnlockHighlight()
    end
end

function UI:StartFullScan()
    local api = UI.ScannerAPI()
    if api and api.Scan then
        api.Scan()
    end
    self:RefreshScanner()
end

function UI:SendScansToApp()
    local api = UI.ScannerAPI()
    if api and api.SendToApp then
        local ok, message = api.SendToApp()
        if not ok and message then
            ns.Print(message)
        end
    end
end

-- Bag list -----------------------------------------------------------------------

function UI:CreateBagList(panel)
    local frame = CreateFrame("Frame", nil, panel)
    self.bagFrame = frame
    self:PlaceContent()
    Background(frame)
    -- Header (10G.2-F1): a search box over the bag list, rescan, then the
    -- "priced only" filter.
    local refresh = Button(frame, "Rescan", 54, function() UI:RefreshBags() end)
    refresh:SetPoint("TOPRIGHT", frame, "TOPRIGHT", -4, -3)
    Tooltip(refresh, "Read your bags again.")
    local search = CreateFrame("EditBox", nil, frame, "InputBoxTemplate")
    search:SetHeight(18)
    search:SetAutoFocus(false)
    search:SetPoint("TOPLEFT", frame, "TOPLEFT", 10, -4)
    search:SetPoint("TOPRIGHT", refresh, "TOPLEFT", -6, -1)
    search:SetScript("OnEnterPressed", function(self) self:ClearFocus() end)
    search:SetScript("OnEscapePressed", function(self)
        self:SetText("")
        self:ClearFocus()
    end)
    search:SetScript("OnTextChanged", function(self)
        UI.bagFilter = self:GetText()
        UI:RefreshBagRows()
    end)
    Tooltip(search, "Search your bags", "Type part of an item name to show only those items.")
    self.searchBox = search
    local hide = CheckBox(frame, "Priced only", function() return ns.settings.hideNoData end,
        function(v) ns.SetSetting("hideNoData", v) end)
    hide:SetPoint("TOPLEFT", frame, "TOPLEFT", 4, -24)
    Tooltip(hide, "Show only the items the app has a price for.")
    self.hideBox = hide
    local divider = frame:CreateTexture(nil, "ARTWORK")
    divider:SetColorTexture(1, 0.82, 0, 0.25)
    divider:SetPoint("TOPLEFT", frame, "TOPLEFT", 4, -48)
    divider:SetPoint("TOPRIGHT", frame, "TOPRIGHT", -4, -48)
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
            local entry = self.entry
            if entry.header then
                UI:ToggleSection(entry)
            elseif entry.item then
                UI:SelectItem(entry.item, entry.queue)
            end
        end)
        row:SetScript("OnEnter", function(self)
            if self.entry and self.entry.item and self.entry.item.link then
                GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
                GameTooltip:SetHyperlink(self.entry.item.link)
                local _, note = UI.BagPriceText(self.entry.item.entry, ns.settings)
                if note then
                    GameTooltip:AddLine(" ")
                    GameTooltip:AddLine("Price Broker: " .. note, 1, 0.82, 0, true)
                end
                GameTooltip:Show()
            end
        end)
        row:SetScript("OnLeave", function() GameTooltip:Hide() end)
        return row
    end, function(row, entry)
        row.entry = entry
        if entry.header then
            row.icon:SetTexture(entry.collapsed and "Interface\\Buttons\\UI-PlusButton-Up" or "Interface\\Buttons\\UI-MinusButton-Up")
            local title = entry.text or entry.group.name
            local color = entry.section and "|cff4fc3f7" or "|cffffd100"
            row.name:SetText(color .. title .. "|r")
            row.count:SetText("")
            row.price:SetText("|cff9d9d9d" .. (entry.count or #entry.group.items) .. " items|r")
            row.selected:Hide()
        elseif entry.missing then
            -- a sell queue entry that is not in your bags
            local q = entry.missing
            row.icon:SetTexture(nil)
            row.name:SetText(string.format("|cff9d9d9d%d. %s|r", q.step, q.entry.name ~= "" and q.entry.name
                or ("Item " .. q.entry.itemID)))
            row.count:SetText("")
            row.price:SetText("|cff9d9d9dnot in bags|r")
            row.selected:Hide()
        else
            local item = entry.item
            row.icon:SetTexture(item.icon)
            local step = entry.queue and ("|cff4fc3f7" .. entry.queue.step .. ".|r ") or ""
            row.name:SetText(step .. QualityColor(item.quality) .. (item.name or "?") .. "|r")
            row.count:SetText(item.count > 1 and ("|cffbbbbbbx" .. item.count .. "|r") or "")
            row.price:SetText(UI.BagPriceText(item.entry, ns.settings))
            row.selected:SetShown(UI.selected ~= nil and UI.selected.key == item.key)
        end
    end)
    list:SetPoint("TOPLEFT", frame, "TOPLEFT", 2, -52)
    list:SetPoint("BOTTOMRIGHT", frame, "BOTTOMRIGHT", -2, 4)
    self.bagList = list
    self.bagFrame = frame
    self.empty = Label(frame, "", "GameFontDisableSmall")
    self.empty:SetPoint("TOPLEFT", frame, "TOPLEFT", 8, -56)
    self.empty:SetWidth(LIST_WIDTH - 16)
end

-- The price column of the bag list (2.1.0) and a line that explains it:
-- the app's price for "Sell within" (or its recommended price, like the
-- suggestion), orange when the app advises to wait, grey when the app has
-- only the usual sale price (no price sells in time above the floor).
-- The live auctions can still change the price the tab fills in.
function UI.BagPriceText(entry, settings, now)
    local app = ns.Data:App()
    local hours = settings.sellWithin or 8
    local price, used = ns.Data.AppPrice(entry, hours, app and app.objective)
    if not price then
        return "|cff9d9d9dno price|r", "the app has no price for this item."
    end
    local money = ns.MoneyString(price)
    local advice = ns.Data.Timing(entry, app and app.timingHours, now)
    local wait = advice and advice.tone == "wait"
    if used == nil then
        return "|cff9d9d9d" .. money .. "|r", "grey = the app's usual sale price only: no price sells"
            .. " within " .. hours .. " h above the app's floor" .. (entry.floor and (" (" .. ns.MoneyString(entry.floor) .. ")") or "")
            .. (wait and (". " .. advice.text) or ". Open it to see the price to post.")
    elseif wait then
        return UI.DECISION_COLOR.WAIT .. money .. "|r", "orange = the app's price, but it advises to wait: " .. advice.text
    end
    return money, used == "rec" and "the app's recommended price." or
        string.format("the app's price for selling within %d h.", type(used) == "number" and used or hours)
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

-- The bag list (2.0.0): the sell queue first (the app's, else the items with
-- the most gold expected), then the rest of your bags, folded while there is
-- a queue. A header row toggles its section.
UI.QUEUE_TITLE = { [true] = "Sell queue (from the app)", [false] = "Best to sell now" }

function UI.BagRows(items, settings, queueRows, fromApp, othersOpen, queueOpen)
    local groups = ns.Bags.Group(items or {}, settings.hideNoData)
    local rows = {}
    if #queueRows > 0 then
        rows[#rows + 1] = { header = true, section = "queue", text = UI.QUEUE_TITLE[fromApp == true],
                            count = #queueRows, collapsed = not queueOpen }
        if queueOpen then
            for _, q in ipairs(queueRows) do
                if q.item then
                    rows[#rows + 1] = { item = q.item, queue = q }
                else
                    rows[#rows + 1] = { missing = q }
                end
            end
        end
        local n = 0
        for _, g in ipairs(groups) do
            n = n + #g.items
        end
        rows[#rows + 1] = { header = true, section = "others", text = "Other bag items", count = n,
                            collapsed = not othersOpen, fromApp = fromApp == true }
        if not othersOpen then
            return rows
        end
    end
    for _, r in ipairs(ns.Bags.Rows(groups, settings.collapsed)) do
        rows[#rows + 1] = r
    end
    return rows
end

function UI:QueueRows()
    local app = ns.Data:App()
    return ns.Queue.Build(self.items or {}, (ns.Data:CurrentMarket()), ns.settings, app and app.timingHours)
end

function UI:ToggleSection(entry)
    if entry.section == "queue" then
        self.queueClosed = not self.queueClosed
    elseif entry.section == "others" then
        self.othersOpen = self.othersOpen or {}
        self.othersOpen[entry.fromApp == true] = not self:OthersOpen(entry.fromApp == true)
    else
        local collapsed = ns.settings.collapsed
        local id = entry.group.classID
        collapsed[id] = not collapsed[id] or nil
    end
    self:RefreshBagRows()
end

-- The rest of your bags is folded under the app's sell queue and open under
-- the "Best to sell now" shortcut, until you click its header.
function UI:OthersOpen(fromApp)
    local open = self.othersOpen and self.othersOpen[fromApp == true]
    if open == nil then
        return not fromApp
    end
    return open
end

-- The items whose name contains `filter` (any case, plain text), all of
-- them when the filter is empty (10G.2-F1 bag search).
function UI.MatchesFilter(name, filter)
    if not filter or filter == "" then
        return true
    end
    return (name or ""):lower():find(filter:lower(), 1, true) ~= nil
end

function UI.FilterItems(items, filter)
    if not filter or filter == "" then
        return items
    end
    local out = {}
    for _, item in ipairs(items or {}) do
        if UI.MatchesFilter(item.name, filter) then
            out[#out + 1] = item
        end
    end
    return out
end

function UI:RefreshBagRows()
    local queueRows, fromApp = self:QueueRows()
    self.queueRows, self.queueFromApp = queueRows, fromApp
    local filter = self.bagFilter
    local shownQueue = queueRows
    if filter and filter ~= "" then
        shownQueue = {}
        for _, q in ipairs(queueRows) do
            local name = q.item and q.item.name or (q.entry and q.entry.name)
            if UI.MatchesFilter(name, filter) then
                shownQueue[#shownQueue + 1] = q
            end
        end
    end
    local rows = UI.BagRows(UI.FilterItems(self.items, filter), ns.settings, shownQueue, fromApp,
        self:OthersOpen(fromApp) or (filter ~= nil and filter ~= ""), not self.queueClosed)
    self.bagList:SetData(rows)
    if #rows == 0 then
        self.empty:SetText((filter and filter ~= "") and ("No item in your bags matches \"" .. filter .. "\".")
            or ns.settings.hideNoData and "No item in your bags has an app price."
            or "Nothing in your bags can be sold at the auction house.")
    else
        self.empty:SetText("")
    end
end

-- Item detail -----------------------------------------------------------------------

-- The item (10G.2-F1, report 35): three columns.
--
--   bags | the item, "The app recommends" (decision + why), then the
--        |   evidence in tabs: Auctions / Prices / My history
--        |                                   | YOUR POST: quantity, unit price,
--        |                                   | source, duration, total, deposit,
--        |                                   | after the cut, vs the app, notes,
--        |                                   | Post, what happened to the post
--
-- The recommendation and what Post sends are in different places, so the
-- one is never mistaken for the other. Nothing that changes what Post sends
-- is behind a tab.
UI.EV_TABS = { { id = "auctions", text = "Auctions" }, { id = "prices", text = "Prices" },
               { id = "history", text = "My history" } }

function UI:CreateDetail(panel)
    local frame = CreateFrame("Frame", nil, panel)
    frame:SetPoint("TOPLEFT", self.bagFrame, "TOPRIGHT", 3, 0)
    frame:SetPoint("BOTTOMRIGHT", self.footer, "TOPRIGHT", -(TICKET_WIDTH + 3), 3)
    Background(frame)
    self.detail = frame

    local icon = frame:CreateTexture(nil, "ARTWORK")
    icon:SetSize(30, 30)
    icon:SetPoint("TOPLEFT", frame, "TOPLEFT", 6, -6)
    local name = Line(frame, "Choose an item on the left.", "GameFontNormalLarge")
    name:SetPoint("TOPLEFT", frame, "TOPLEFT", 42, -7)
    name:SetPoint("TOPRIGHT", frame, "TOPRIGHT", -8, -7)
    local owned = Line(frame, "", "GameFontHighlightSmall")
    owned:SetPoint("TOPLEFT", frame, "TOPLEFT", 42, -25)
    owned:SetPoint("TOPRIGHT", frame, "TOPRIGHT", -8, -25)

    -- "The app recommends": the decision for the suggested price, and why.
    -- Hover it for the full card.
    local why = CreateFrame("Frame", nil, frame)
    why:SetPoint("TOPLEFT", frame, "TOPLEFT", 4, -40)
    why:SetPoint("TOPRIGHT", frame, "TOPRIGHT", -4, -40)
    why:SetHeight(50)
    local whyBg = why:CreateTexture(nil, "BACKGROUND")
    whyBg:SetAllPoints()
    whyBg:SetColorTexture(1, 1, 1, 0.05)
    local recLabel = Line(why, "THE APP RECOMMENDS", "GameFontDisableSmall")
    recLabel:SetPoint("TOPLEFT", why, "TOPLEFT", 6, -4)
    recLabel:SetPoint("TOPRIGHT", why, "TOPRIGHT", -6, -4)
    local decision = Line(why, "", "GameFontNormal")
    decision:SetPoint("TOPLEFT", why, "TOPLEFT", 6, -17)
    decision:SetPoint("TOPRIGHT", why, "TOPRIGHT", -6, -17)
    local reason = Line(why, "", "GameFontHighlightSmall")
    reason:SetPoint("TOPLEFT", why, "TOPLEFT", 6, -34)
    reason:SetPoint("TOPRIGHT", why, "TOPRIGHT", -6, -34)
    why:EnableMouse(true)
    why:SetScript("OnEnter", function(self)
        GameTooltip:SetOwner(self, "ANCHOR_BOTTOM")
        GameTooltip:SetText(decision:GetText() ~= "" and decision:GetText() or "Price Broker", 1, 1, 1, 1, true)
        GameTooltip:AddLine(reason:GetText() or "", 1, 1, 1, true)
        if UI.cardText and UI.cardText ~= "" then
            GameTooltip:AddLine(" ")
            GameTooltip:AddLine(UI.cardText, 0.85, 0.85, 0.85, true)
        end
        GameTooltip:Show()
    end)
    why:SetScript("OnLeave", function() GameTooltip:Hide() end)

    -- The evidence tabs.
    local tabs = {}
    local previous
    for i, t in ipairs(UI.EV_TABS) do
        local b = Button(frame, t.text, t.id == "history" and 84 or 72, function() UI:ShowEvidence(t.id) end)
        if previous then
            b:SetPoint("LEFT", previous, "RIGHT", 2, 0)
        else
            b:SetPoint("TOPLEFT", frame, "TOPLEFT", 6, -94)
        end
        b.id = t.id
        tabs[i] = b
        previous = b
    end
    -- Prices: what the app knows about the item (UI.SellBlocks, without your
    -- own history); My history: your auctions of it and the prices you used.
    local stats = ns.Card.New(frame, 300)
    stats:SetPoint("TOPLEFT", frame, "TOPLEFT", 6, -118)
    stats:SetPoint("TOPRIGHT", frame, "TOPRIGHT", -8, -118)
    local history = ns.Card.New(frame, 300)
    history:SetPoint("TOPLEFT", frame, "TOPLEFT", 6, -118)
    history:SetPoint("TOPRIGHT", frame, "TOPRIGHT", -8, -118)
    self.d = { icon = icon, name = name, owned = owned, stats = stats, history = history, decision = decision,
               reason = reason, why = why, tabs = tabs }

    -- Current auctions.
    local auctions = CreateFrame("Frame", nil, frame)
    auctions:SetPoint("TOPLEFT", frame, "TOPLEFT", 6, -118)
    auctions:SetPoint("BOTTOMRIGHT", frame, "BOTTOMRIGHT", -6, 4)
    self.d.auctions = auctions
    local header = Label(auctions, "Click a row to undercut it", "GameFontDisableSmall")
    header:SetPoint("TOPLEFT", auctions, "TOPLEFT", 0, -5)
    local refresh = Button(auctions, "Refresh", 64, function() ns.Search:Refresh() end)
    refresh:SetPoint("TOPRIGHT", auctions, "TOPRIGHT", 0, 0)
    Tooltip(refresh, "Search the auction house again.")
    local state = Line(auctions, "", "GameFontDisableSmall", 90)
    state:SetPoint("TOPRIGHT", refresh, "TOPLEFT", -6, -5)
    state:SetJustifyH("RIGHT")
    self.d.state = state

    -- Column titles sit at the same x as the row texts.
    local COLS = { price = { 4, 76 }, qty = { 82, 40 }, left = { 128, 72 }, owner = { 206 } }
    local columns = CreateFrame("Frame", nil, auctions)
    columns:SetPoint("TOPLEFT", auctions, "TOPLEFT", 0, -24)
    columns:SetPoint("BOTTOMRIGHT", auctions, "TOPRIGHT", -14, -36)
    for key, title in pairs({ price = "Unit price", qty = "Qty", left = "Time left", owner = "Seller" }) do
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

    self:CreateTicket(panel)
    self:ShowEvidence(self.evTab or "auctions")
end

-- The ticket: what Post will send, its warnings and the Post button.
function UI:CreateTicket(panel)
    local d = self.d
    local post = CreateFrame("Frame", nil, panel)
    post:SetPoint("TOPLEFT", self.detail, "TOPRIGHT", 3, 0)
    post:SetPoint("BOTTOMRIGHT", self.footer, "TOPRIGHT", 0, 3)
    Background(post)
    d.postBox = post
    local title = Label(post, "YOUR POST", "GameFontNormal")
    title:SetPoint("TOPLEFT", post, "TOPLEFT", 8, -7)

    -- Quantity of N, Max.
    local qtyLabel = Label(post, "Quantity", "GameFontNormalSmall")
    qtyLabel:SetPoint("TOPLEFT", post, "TOPLEFT", 8, -32)
    local qty = NumberBox(post, 40, function() UI:RefreshTotals() end)
    qty:SetPoint("TOPLEFT", post, "TOPLEFT", 72, -28)
    local ofCount = Line(post, "", "GameFontDisableSmall", 50)
    ofCount:SetPoint("LEFT", qty, "RIGHT", 6, 0)
    local maxButton = Button(post, "Max", 44, function()
        if UI.selected then
            qty:SetText(tostring(UI.selected.count))
            UI:RefreshTotals()
        end
    end)
    maxButton:SetPoint("TOPRIGHT", post, "TOPRIGHT", -8, -27)
    Tooltip(maxButton, "Sell all you have in your bags.")

    -- Unit price and where it comes from.
    local priceLabel = Label(post, "Unit price", "GameFontNormalSmall")
    priceLabel:SetPoint("TOPLEFT", post, "TOPLEFT", 8, -56)
    local money = MoneyInput(post, function()
        UI.priceEdited = true
        UI.priceSource = "your price"
        UI.flipTargetChosen = nil
        UI:RefreshTotals()
    end)
    money:SetPoint("TOPLEFT", post, "TOPLEFT", 72, -52)
    local suggested = Button(post, "Suggested", 72, function()
        UI.priceEdited = false
        UI:ApplySuggestion()
    end)
    suggested:SetPoint("TOPLEFT", post, "TOPLEFT", 8, -76)
    Tooltip(suggested, "The price the add-on suggests (price mode and settings).")
    local last = Button(post, "Last price", 70, function()
        local remembered = UI.selected and ns.db.lastPrices[UI.selected.key]
        if remembered then
            UI:SetPrice(remembered.price, "the price you used last time", true)
        end
    end)
    last:SetPoint("LEFT", suggested, "RIGHT", 2, 0)
    Tooltip(last, "The unit price you posted this item at last time.")
    -- Report 45, decision 12: the flip's original target is a reference of the
    -- investment; this button is the conscious manual use of it (recorded in
    -- the journal as USER_FLIP_TARGET when it is not the recommendation).
    local flip = Button(post, "Flip price", 70, function()
        local item = UI.selected
        local price, from, check = nil, nil, nil
        if item then
            price, from, check = ns.Data:FlipPrice(item.itemID, item.suffix)
        end
        if price then
            price = ns.RoundPrice(price)
            UI:SetPrice(price, UI.FlipTargetSource(from, check), true)
            UI.flipTargetChosen = price
        end
    end)
    flip:SetPoint("LEFT", last, "RIGHT", 2, 0)
    Tooltip(flip, "The flip's original target: the resale price the app calculated when you bought"
        .. " it. A reference of the investment, not a recommendation unless the app's recent sales"
        .. " still support it. Using it is your choice (recorded in the decision journal).")

    -- Duration of this post: Auto (the Settings duration, the app's advice
    -- when it is Auto) or one of the game's three. Another item starts
    -- again from Auto.
    local durLabel = Label(post, "Duration", "GameFontNormalSmall")
    durLabel:SetPoint("TOPLEFT", post, "TOPLEFT", 8, -104)
    local durButtons = {}
    local prevDur
    for i, v in ipairs({ 0, 1, 2, 3 }) do
        local b = Button(post, v == 0 and "Auto" or DurationLabel(v), 38, function()
            UI:SetPostDuration(v ~= 0 and v or nil)
        end)
        if prevDur then
            b:SetPoint("LEFT", prevDur, "RIGHT", 1, 0)
        else
            b:SetPoint("TOPLEFT", post, "TOPLEFT", 72, -100)
        end
        b.value = v
        durButtons[i] = b
        prevDur = b
    end
    Tooltip(durButtons[1], "Auto: the duration in Settings (Auto there = the app's advice for this item).")
    local totals = Line(post, "", "GameFontDisableSmall")
    totals:SetPoint("TOPLEFT", post, "TOPLEFT", 72, -124)
    totals:SetPoint("TOPRIGHT", post, "TOPRIGHT", -8, -124)

    -- Total, deposit, after the cut, and how this compares with the app.
    local divider = post:CreateTexture(nil, "ARTWORK")
    divider:SetColorTexture(1, 0.82, 0, 0.25)
    divider:SetPoint("TOPLEFT", post, "TOPLEFT", 6, -140)
    divider:SetPoint("TOPRIGHT", post, "TOPRIGHT", -6, -140)
    divider:SetHeight(1)
    local sums = {}
    for i, label in ipairs({ "Total", "Deposit (lost if unsold)", "If all sell, after the cut" }) do
        local l = Line(post, label, i == 1 and "GameFontHighlight" or "GameFontHighlightSmall", 150)
        l:SetPoint("TOPLEFT", post, "TOPLEFT", 8, -146 - (i - 1) * 16)
        local v = Line(post, "", i == 1 and "GameFontHighlight" or "GameFontHighlightSmall", 70)
        v:SetPoint("TOPRIGHT", post, "TOPRIGHT", -8, -146 - (i - 1) * 16)
        v:SetJustifyH("RIGHT")
        sums[i] = { label = l, value = v }
    end
    local vsApp = Line(post, "", "GameFontDisableSmall")
    vsApp:SetPoint("TOPLEFT", post, "TOPLEFT", 8, -196)
    vsApp:SetPoint("TOPRIGHT", post, "TOPRIGHT", -8, -196)

    -- Post, the line under it (what happened to the post), and the notes
    -- (warnings and facts about this post) over it.
    local status = Line(post, "", "GameFontDisableSmall")
    status:SetPoint("BOTTOMLEFT", post, "BOTTOMLEFT", 6, 5)
    status:SetPoint("BOTTOMRIGHT", post, "BOTTOMRIGHT", -6, 5)
    status:SetJustifyH("CENTER")
    local postButton = Button(post, "Post", 96, function() UI:DoPost() end)
    postButton:SetHeight(34)
    postButton:SetPoint("BOTTOMLEFT", post, "BOTTOMLEFT", 6, 20)
    postButton:SetPoint("BOTTOMRIGHT", post, "BOTTOMRIGHT", -6, 20)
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
    local notes = ns.Card.New(post, TICKET_WIDTH - 12)
    notes:SetPoint("BOTTOMLEFT", postButton, "TOPLEFT", 0, 4)
    notes:SetPoint("BOTTOMRIGHT", postButton, "TOPRIGHT", 0, 4)
    notes:EnableMouse(true)
    notes:SetScript("OnEnter", function(self)
        if UI.notesText and UI.notesText ~= "" then
            GameTooltip:SetOwner(self, "ANCHOR_LEFT")
            GameTooltip:SetText("Before you post", 1, 1, 1)
            GameTooltip:AddLine(UI.notesText, 1, 1, 1, true)
            GameTooltip:Show()
        end
    end)
    notes:SetScript("OnLeave", function() GameTooltip:Hide() end)

    d.qty, d.money, d.totals, d.ofCount = qty, money, totals, ofCount
    d.postButton, d.lastButton, d.flipButton, d.suggestedButton = postButton, last, flip, suggested
    d.durButtons, d.sums, d.vsApp, d.notes, d.status = durButtons, sums, vsApp, notes, status
end

-- Shows one evidence tab: the auctions list, the Prices card or My history.
function UI:ShowEvidence(id)
    self.evTab = id
    local d = self.d
    d.auctions:SetShown(id == "auctions")
    d.stats:SetShown(id == "prices")
    d.history:SetShown(id == "history")
    for _, b in ipairs(d.tabs) do
        if b.id == id then
            b:LockHighlight()
        else
            b:UnlockHighlight()
        end
    end
end

-- Kept for the settings change of 2.0.0 (showDetails): the Prices tab.
function UI:PlaceAuctions()
    self:ShowEvidence(ns.settings.showDetails and "prices" or (self.evTab or "auctions"))
end

-- The duration of this post (nil = Auto: the Settings one).
function UI:SetPostDuration(index)
    self.durationOverride = index
    self:RefreshDetail()
end

-- What the app knows about an item to sell, as the blocks of the info card
-- (Card.lua): the price to sell within 2 / 8 / 24 h with the chosen one
-- highlighted, the usual price, floor and max, how fast it sells, the app's
-- advice on when to sell and how your own auctions of it went.
-- craft: CraftCost.Floor of the item (nil when not a craft you know or the
-- crafting floor is off): adds its cost and break-even price (1.19.0).
function UI.SellBlocks(e, settings, market, timingHours, now, craft, live)
    local Card = ns.Card
    local function m(v)
        return v and v > 0 and ns.MoneyString(v) or "-"
    end
    local blocks = {
        { kind = "header", text = "App prices", icon = "coins",
          right = ns.Data.MarketName(market) },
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
            -- too few sales for a price at this horizon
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
            items[#items + 1] = { label = string.format(ns.Data.IsVariantChance(e.cs) and "Sold within %d h"
                    or "Sells within %d h", c[1]),
                value = string.format("%d %%", math.floor(chance * 100 + 0.5)), fraction = chance,
                color = chance >= 0.8 and "green" or (chance >= 0.5 and "orange" or "red") }
        end
        -- PR 4: what the chances are: at a price (the price, quantity and source
        -- they were estimated for) or, for gear, the item + suffix's history
        local label
        if ns.Data.IsVariantChance(e.cs) then
            label = "Sold in its history, this item + suffix (" .. ns.Data.ChanceSource(e.cs) .. ")"
        else
            label = string.format("Chance to sell %d at %s (%s)", ns.Data.ChanceQuantity(e), m(e.rec),
                ns.Data.ChanceSource(e.cs))
        end
        blocks[#blocks + 1] = { kind = "chances", items = items, label = label }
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
    local advice, history = ns.Data.Timing(e, timingHours, now, live)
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
    now = { text = "Post now", color = ns.Style.color[ns.Style.advice.SELL.color], tip = "The app says: sell now." },
    wait = { text = "Post (wait)", color = ns.Style.color[ns.Style.advice.WAIT.color],
             tip = "The app says: better to wait. You can still post at the price you typed." },
}

-- "now", "wait" or nil, from the app's advice and the suggestion.
function UI.PostTone(entry, waitSuggested, timingHours, now, live)
    if waitSuggested then
        return "wait"
    end
    local advice = ns.Data.Timing(entry, timingHours, now, live)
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
    if item and not self.liveCheck then
        local app = ns.Data:App()
        tone = UI.PostTone(item.entry, self.waitSuggested, app and app.timingHours, nil, UI.LiveAuctions(item))
    end
    self.postTone = tone
    local style = tone and UI.POST_TONES[tone]
    local b = self.d.postButton
    local tips = {}
    -- Post needs a price: with none (a Wait suggestion leaves the price
    -- empty) the button says so instead of looking like a Post you cannot click.
    local missing = item and UI.PostBlocker(self.d.money:Get(), tonumber(self.d.qty:GetText()) or 0, ns.ahOpen,
        self.liveCheck)
    if missing then
        b:SetText(missing.text)
        tips[#tips + 1] = missing.tip
    else
        -- 10G.2-F1 (PO 16-12): the advice colours Post (green now, orange
        -- wait) but never renames or disables it; the tooltip says why.
        b:SetText("Post")
    end
    if style then
        tips[#tips + 1] = style.tip
    end
    TintButton(b, style and style.color)
    b.toneTip = #tips > 0 and table.concat(tips, "\n") or nil
    self:RefreshDecision()
end

-- The decision line (2.0.0), the same verbs and colors as the app: "SELL 27
-- at 9s 40c  ·  62 % in 8 h (measured on market data)  ·  ~241g after the
-- cut" (or "Chance not estimated"), or "WAIT  <the
-- app's advice>". tone: UI.PostTone of the item.
-- 10G.2 design system (report 31, Style.advice): SELL in `ok` green, WAIT in
-- `warning` orange, always as the word, never the [!] mark.
UI.DECISION_COLOR = { SELL = "|cff" .. ns.Style.hex[ns.Style.advice.SELL.color],
                      WAIT = "|cff" .. ns.Style.hex[ns.Style.advice.WAIT.color] }

-- waitEstimate: the wait of the suggestion (Data.Suggest's 3rd value: the
-- floor or the crafting cost above the cheapest auction), or nil. live: the
-- auctions of the live search, when done. Every WAIT says how long (2.1.0).
function UI.Decision(entry, price, quantity, settings, market, tone, timingHours, now, waitEstimate, live)
    local hours = settings.sellWithin or 8
    if tone == "wait" then
        local text
        if waitEstimate then
            text = ns.Data.WaitHeadline(waitEstimate) .. ": " .. (waitEstimate.cause or "posting now would hardly sell")
        else
            local advice = entry and ns.Data.Timing(entry, timingHours, now, live)
            text = advice and advice.tone == "wait" and advice.text
            if not text then
                local est = ns.Data.WaitEstimate(entry, live, entry and entry.floor, now)
                text = ns.Data.WaitHeadline(est) .. ": the floor is above the cheapest auction"
            end
        end
        return "WAIT", ns.Style.AdviceText("WAIT") .. "  " .. text
    end
    if not price or not quantity or quantity <= 0 then
        return nil, entry and "Type a price to post." or "The app has no price for this item: type one."
    end
    local parts = { string.format("%s %d at %s", ns.Style.AdviceText("SELL"), quantity, ns.MoneyString(price)) }
    -- PR 4: only a chance the app estimated for this price, quantity and
    -- listing time, with what it rests on; else "Chance not estimated".
    local listingHours = ns.Data.HOURS_OF_INDEX[ns.Data.DurationIndex(settings, entry)]
    local chance, source = ns.Data.ChanceFor(entry, price, quantity, hours, listingHours)
    if chance then
        parts[#parts + 1] = string.format("%d %% in %d h (%s)", math.floor(chance * 100 + 0.5), hours, source)
    elseif entry and ns.Data.IsVariantChance(entry.cs) and ns.Data.VariantText(entry, hours) then
        -- gear (review P1-10): its history, said to be no chance at this price
        parts[#parts + 1] = ns.Data.NOT_ESTIMATED .. " for this price; " .. ns.Data.VariantText(entry, hours)
    else
        parts[#parts + 1] = ns.Data.NOT_ESTIMATED
    end
    local keep = 1 - ns.Data.Cut(market)
    -- an estimate, not gold received (review P1-111)
    parts[#parts + 1] = "~" .. ns.MoneyString(math.floor(price * quantity * keep)) .. " after the cut if all sell"
    return "SELL", table.concat(parts, "  " .. ns.Style.Wrap("muted", "·") .. "  ")
end

-- The quantity the recommendation itself has (review P1-111): the units left
-- of a sell queue entry, as the journal records it (Journal.Recommend), or
-- nil. The quantity filled in the ticket (all in your bags) is only a
-- default for your post, not something the app recommends.
function UI:RecommendedQuantity(item)
    item = item or self.selected
    local q = self.selectedQueue and self.selectedQueue.entry
    local left = q and ns.Queue.UnitsLeft(q)
    return item and left and left > 0 and math.min(left, item.count) or nil
end

-- The recommendation box without a recommended quantity: the verb, the
-- price and the horizon only. A chance needs a quantity, so it is shown in
-- the ticket, for the post's own price, quantity and listing time.
function UI.DecisionHeadline(price, settings)
    if not price then
        return nil
    end
    return string.format("%s at %s each  %s  sell within %d h", ns.Style.AdviceText("SELL"), ns.MoneyString(price),
        ns.Style.Wrap("muted", "·"), settings.sellWithin or 8)
end

function UI:RefreshDecision()
    local item = self.selected
    if not item then
        self.d.decision:SetText("")
        return
    end
    if self.liveCheck then
        self.d.decision:SetText(UI.LIVE_CHECK_DECISION[self.liveCheck])
        return
    end
    local app = ns.Data:App()
    -- 10G.2-F1 (review P1-111): the box shows what the add-on recommends,
    -- with the Settings duration (Auto = the app's advice): the duration,
    -- price and quantity chosen in the ticket never rewrite it.
    local settings = ns.settings
    local recQuantity = self:RecommendedQuantity(item)
    self.recQuantity = recQuantity
    local verb, text = UI.Decision(item.entry, self.suggested, recQuantity or (self.suggested and 1 or nil),
        settings, (ns.Data:CurrentMarket()), self.postTone, app and app.timingHours, nil,
        self.waitSuggested and self.waitEstimate or nil, UI.LiveAuctions(item))
    if verb == "SELL" and recQuantity then
        text = text .. "  " .. ns.Style.Wrap("muted", "(units from your sell queue)")
    elseif verb == "SELL" then
        text = UI.DecisionHeadline(self.suggested, settings)
    end
    self.d.decision:SetText(text or "")
end

-- Why Post cannot be clicked now ({ text, tip }), or nil when it can.
function UI.PostBlocker(price, quantity, ahOpen, liveCheck)
    if not price and liveCheck == "pending" then
        return { text = "Checking...", tip = "Checking the live market: no automatic price until the"
            .. " auctions are read. You can type a price to post anyway." }
    elseif not price then
        return { text = "Type a price", tip = "No price yet: type a unit price (or click Last price)"
            .. " to post. A Wait suggestion leaves the price empty on purpose." }
    elseif quantity <= 0 then
        return { text = "Set quantity", tip = "Type how many to post." }
    elseif not ahOpen then
        return { text = "Post", tip = "The auction house is closed." }
    end
    return nil
end

-- Fills the price of the post. The add-on's suggestion (byUser false) also
-- says why in the recommendation box; a price you chose (a click on an
-- auction, Last price, Flip price) is named in the ticket instead, so the
-- recommendation stays what the add-on recommends (10G.2-F1).
function UI:SetPrice(copper, reason, byUser)
    self.flipTargetChosen = nil
    self.d.money:Set(copper)
    if byUser then
        self.priceSource = reason
    else
        self.priceSource = nil
        self.d.reason:SetText(reason and ("Why: " .. reason .. ".") or "")
    end
    self.priceEdited = byUser or false
    self:RefreshTotals()
end

-- The deposit of one unit of the item for the duration Post would use (nil
-- when the game cannot tell), for the crafting cost floor.
function UI.DepositPerUnit(item)
    if not (ns.Post and item and item.location) then
        return nil
    end
    local durationIndex = UI:PostDurationIndex(item)
    local isCommodity = ns.Search.IsCommodity(item.location)
    return ns.Post.Deposit(item, item.location, durationIndex, 1, isCommodity)
end

-- What the wall rule and the gear plan need from the game (Data.GearPlan): the deposit of one
-- piece for each listing time and its vendor price. nil for other items.
-- Also tells the wall rule whether the item is a commodity and the quantity.
function UI.SuggestContext(item, quantity)
    if not (item and item.location and ns.Post) then
        return nil
    end
    local e = item.entry
    if ns.Search.IsCommodity(item.location) then
        return { commodity = true, qty = quantity or item.count }
    end
    if not (e and e.gpr) then
        return { commodity = false, qty = quantity or 1 }
    end
    local deposits = {}
    for index, h in ipairs({ 2, 8, 24 }) do
        deposits[h] = ns.Post.Deposit(item, item.location, index, 1, false)
    end
    local vendor
    local getInfo = (C_Item and C_Item.GetItemInfo) or GetItemInfo
    if getInfo then
        local ok, _, _, _, _, _, _, _, _, _, _, sell = pcall(getInfo, item.itemID)
        vendor = ok and sell or nil
    end
    local market = ns.Data:CurrentMarket()
    return { commodity = false, qty = 1, deposits = deposits, vendor = vendor,
             market = market, cut = ns.Data.Cut(market) }
end

-- keepPrice (review R-01): the live search answered while you had typed a
-- price: show the definitive recommendation but leave your price as it is.
function UI:ApplySuggestion(keepPrice)
    local item = self.selected
    if not item then
        return
    end
    local search = ns.Search.current
    local auctions = search and search.item and search.item.key == item.key and search.auctions or {}
    local flip, flipFrom, flipCheck = ns.Data:FlipPrice(item.itemID, item.suffix)
    local craft = ns.CraftCost and ns.CraftCost.Floor(item.itemID, UI.DepositPerUnit(item)) or nil
    local price, reason, estimate = ns.Data.Suggest(item.entry, auctions, ns.settings, flip, flipFrom,
        craft, nil, UI.SuggestContext(item, tonumber(self.d.qty:GetText())), flipCheck)
    if search and search.state ~= "done" and price then
        reason = reason .. " (still reading the auctions)"
    end
    local q = self.selectedQueue and self.selectedQueue.entry
    if q and q.price and q.price > 0 then
        price, reason = ns.RoundPrice(q.price), "the price you set in the app's sell queue"
    end
    -- review R-01: an original flip target that is not supported now needs the
    -- live auctions; until they answer there is no automatic price at all
    -- (not even an old sell queue price), only "Checking live market..."
    local searchState = search and search.item and search.item.key == item.key and search.state or nil
    self.liveCheck = ns.Data.LiveCheck(flip, flipCheck, ns.settings, searchState)
    if self.liveCheck then
        price, estimate = nil, nil
        reason = ns.Data.LiveCheckReason(self.liveCheck, flip, flipCheck)
    end
    self.suggested = price
    self.waitSuggested = price == nil and type(reason) == "string" and reason:find("^Wait") ~= nil
    -- PR 6: the recommendation as shown, kept apart from what you then type
    local kind = price and "POST" or "NONE"
    if not price and type(reason) == "string" then
        kind = (reason:find("^Wait") and "WAIT") or (reason:find("^Sell it to a vendor") and "VENDOR")
            or (reason:find("^Disenchant it") and "DE") or "NONE"
    end
    local appData = ns.Data:App()
    -- review P1-20: one read-only observation, made now (a quantity only
    -- when the recommendation has one: the units set in the sell queue)
    self.journalRec = ns.Journal and ns.Journal.Recommend(item, {
        kind = kind, price = price, reason = reason,
        quantity = (function()
            local left = q and ns.Queue.UnitsLeft(q)
            return left and left > 0 and math.min(left, item.count) or nil
        end)(),
        stale = appData and ns.Data.AgeStale((ns.Data:MarketAge()), 86400) or nil }) or nil
    if ns.Journal then
        ns.Journal.Evaluated(item, price, nil, kind, self.journalRec)
    end
    self.waitEstimate = self.waitSuggested and estimate or nil
    if keepPrice then
        self.d.reason:SetText(price and ("Why: " .. reason .. ".") or ("Why: " .. tostring(reason)))
        self:RefreshTotals()
    else
        self:SetPrice(price, reason, false)
        if not price then
            self.d.reason:SetText("Why: " .. tostring(reason))
        end
    end
    self:RefreshPostTone()
end

-- The decision line while no automatic price is offered (review R-01).
UI.LIVE_CHECK_DECISION = {
    pending = "Checking live market...",
    failed = "Live market not checked: no automatic price. Type a price to post anyway.",
}

-- The auction duration index this post uses: the one chosen in the post
-- box (2.9.0), else the Settings one (Auto = the app's advice).
function UI:PostDurationIndex(item)
    item = item or self.selected
    return self.durationOverride or ns.Data.DurationIndex(ns.settings, item and item.entry)
end

-- Where the duration of this post comes from: "post" (chosen in the post
-- box), "app" (Settings Auto with the app's advice) or "settings".
function UI:PostDurationSource(item)
    item = item or self.selected
    if self.durationOverride then
        return "post"
    end
    local hours = ns.settings.sellWithin or 8
    if (ns.settings.duration or 0) == 0 and item and item.entry
        and (item.entry["l" .. hours] or item.entry.gearHours or item.entry.wallHours) then
        return "app"
    end
    return "settings"
end

-- Post box duration button: the next duration (2 h -> 8 h -> 24 h -> 2 h),
-- back to the Settings one when the round reaches it; reset = back to the
-- Settings one at once.
function UI:CycleDuration(reset)
    local settingsIndex = ns.Data.DurationIndex(ns.settings, self.selected and self.selected.entry)
    local nextIndex = (self.durationOverride or settingsIndex) % 3 + 1
    if reset or nextIndex == settingsIndex then
        self.durationOverride = nil
    else
        self.durationOverride = nextIndex
    end
    self:RefreshDetail()
end

-- The chance of the post as typed (price, quantity, listing time), only
-- where the app estimated one for them (Data.ChanceFor, PR 4); else what
-- the history of gear says, else nil.
function UI.TicketChance(entry, price, quantity, settings)
    if not (entry and price and quantity and quantity > 0) then
        return nil
    end
    local hours = settings.sellWithin or 8
    local listingHours = ns.Data.HOURS_OF_INDEX[ns.Data.DurationIndex(settings, entry)]
    local chance, source = ns.Data.ChanceFor(entry, price, quantity, hours, listingHours)
    if chance then
        return string.format("Chance for this post (%d at %s, %d h listing): %d %% in %d h (%s, estimated).",
            quantity, ns.MoneyString(price), listingHours or 0, math.floor(chance * 100 + 0.5), hours, source), "info"
    end
    if ns.Data.IsVariantChance(entry.cs) and ns.Data.VariantText(entry, hours) then
        -- gear (review P1-10): its history, said to be no chance at this price
        return ns.Data.NOT_ESTIMATED .. " for this price; " .. ns.Data.VariantText(entry, hours) .. ".", "muted"
    end
    return ns.Data.NOT_ESTIMATED .. " for " .. quantity .. " at " .. ns.MoneyString(price) .. ".", "muted"
end

-- The line that compares the post with the add-on's suggestion.
function UI.VsSuggestion(price, suggested, wait, source)
    if wait and not suggested then
        return price and ("Your price: the recommendation is WAIT.") or "The recommendation is WAIT: no price."
    end
    if not suggested then
        -- a price you chose with a button (e.g. Flip price) is named even
        -- when there is no suggestion yet (review R-01: checking live market)
        return price and ((source and ("From " .. source) or "Your price") .. ": no suggestion to compare.")
            or "No suggested price."
    end
    if not price then
        return "Suggested " .. ns.MoneyString(suggested) .. "."
    end
    if price == suggested then
        return "Same as the suggestion (" .. ns.MoneyString(suggested) .. ")."
    end
    local diff = price - suggested
    return string.format("%s: %s%s vs the suggestion %s.", source and ("From " .. source) or "Your price",
        diff > 0 and "+" or "-", ns.MoneyString(math.abs(diff)), ns.MoneyString(suggested))
end

-- The notes of the ticket (Card blocks): what to know before Post, the
-- most important first (problems and warnings, then facts, then the
-- chance). At most UI.MAX_NOTES are drawn; when there are more, the last
-- line says how many more and whether a warning is among them, and every
-- note is in the tooltip of the notes (review P1-111). Returns the blocks
-- and the text of all notes.
UI.MAX_NOTES = 4

function UI.TicketNotes(ctx)
    local all = {}
    local function Add(text, color)
        all[#all + 1] = { kind = "note", text = text, color = color }
    end
    local e = ctx.entry
    if ctx.problem then
        Add("[X] " .. ctx.problem, "error")
    elseif ctx.age and ctx.age > UI.STALE_SECONDS then
        Add("[!] App prices " .. ns.FormatAge(ctx.age) .. " old: open the app and press Download API, then Import in-game.",
            "warning")
    elseif ctx.ageKnown == false then
        Add("[?] The age of the app's prices is unknown: open the app and press Download API, then Import in-game.",
            "warning")
    end
    if ctx.price and e and e.max and e.max > 0 and ctx.price > e.max then
        Add("[!] Above the app's maximum " .. ns.MoneyString(e.max) .. " (it rarely sells above).", "warning")
    end
    local warning = ns.Data.StackWarning(e, ctx.quantity)
    if warning then
        Add("[!] " .. warning, "warning")
    end
    if ctx.mine and ctx.mine > 0 then
        Add(string.format("You have %d listed: the app does not count them as competition; this post adds to them.",
            ctx.mine), "text")
    end
    local chance, color = UI.TicketChance(e, ctx.price, ctx.quantity, ctx.settings)
    if chance then
        Add(chance, color)
    end
    local texts = {}
    for i, n in ipairs(all) do
        texts[i] = n.text
    end
    if #all <= UI.MAX_NOTES then
        return all, table.concat(texts, "\n")
    end
    local notes = {}
    for i = 1, UI.MAX_NOTES - 1 do
        notes[i] = all[i]
    end
    local hiddenWarning = false
    for i = UI.MAX_NOTES, #all do
        if all[i].text:find("^%[[!X]%]") then
            hiddenWarning = true
        end
    end
    local more = #all - UI.MAX_NOTES + 1
    notes[UI.MAX_NOTES] = { kind = "note", color = hiddenWarning and "warning" or "muted",
        text = (hiddenWarning and "[!] " or "") .. string.format("%d more notes: hover here to read them all.", more) }
    return notes, table.concat(texts, "\n")
end

-- Your own units listed now (the live search), else the app's count.
function UI.MineListed(entry, live)
    if live then
        local n = 0
        for _, a in ipairs(live) do
            if a.mine then
                n = n + (a.quantity or 1)
            end
        end
        return n
    end
    return entry and entry.mine or 0
end

function UI:RefreshTotals()
    local item = self.selected
    local d = self.d
    if not item then
        d.totals:SetText("")
        d.postButton:Disable()
        d.ofCount:SetText("")
        for _, row in ipairs(d.sums) do
            row.value:SetText("")
        end
        d.vsApp:SetText("")
        d.notes:Render({})
        self.notesText = nil
        self:RefreshDurationButtons()
        return
    end
    local quantity = tonumber(d.qty:GetText()) or 0
    local price = d.money:Get()
    local durationIndex = self:PostDurationIndex(item)
    local isCommodity = ns.Search.IsCommodity(item.location)
    local deposit = ns.Post.Deposit(item, item.location, durationIndex, math.max(1, quantity), isCommodity)
    local source = self:PostDurationSource(item)
    d.ofCount:SetText("of " .. item.count)
    d.totals:SetText("Duration " .. DurationLabel(durationIndex)
        .. (source == "app" and " (app advice)" or (source == "post" and " (your choice)" or "")))
    local market = ns.Data:CurrentMarket()
    local total = price and quantity > 0 and price * quantity or nil
    d.sums[1].value:SetText(total and ns.MoneyString(total) or "-")
    d.sums[2].value:SetText(deposit and ns.MoneyString(deposit) or "-")
    d.sums[3].label:SetText(string.format("If all sell, after the %d %% cut", math.floor(ns.Data.Cut(market) * 100 + 0.5)))
    d.sums[3].value:SetText(total and ns.MoneyString(math.floor(total * (1 - ns.Data.Cut(market)))) or "-")
    d.vsApp:SetText(UI.VsSuggestion(price, self.suggested, self.waitSuggested, self.priceEdited and self.priceSource))
    local settings = ns.settings
    if self.durationOverride then
        settings = setmetatable({ duration = self.durationOverride }, { __index = ns.settings })
    end
    local age, ageKind = ns.Data:MarketAge(market)   -- PR A0: the market's scan
    local notes, notesText = UI.TicketNotes({
        entry = item.entry, price = price, quantity = quantity, settings = settings,
        mine = UI.MineListed(item.entry, UI.LiveAuctions(item)), problem = ns.Data:Problem(),
        age = age, ageKnown = ageKind ~= "unknown" })
    d.notes:Render(notes)
    self.notesText = notesText
    d.postButton:SetEnabled(price ~= nil and quantity > 0 and ns.ahOpen)
    self:RefreshDurationButtons()
    self:RefreshPostTone()
end

function UI:RefreshDurationButtons()
    local d = self.d
    local current = self.durationOverride or 0
    for _, b in ipairs(d.durButtons) do
        b:SetEnabled(self.selected ~= nil)
        if b.value == current then
            b:LockHighlight()
        else
            b:UnlockHighlight()
        end
    end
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
        d.history:Render({})
        UI.cardText = problem
        d.decision:SetText(problem and ns.Style.Wrap("error", problem) or "")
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
        local blocks = UI.SellBlocks(e, ns.settings, market, app and app.timingHours, nil, craft,
            UI.LiveAuctions(item))
        local prices, history = UI.SplitBlocks(blocks)
        d.stats:Render(prices)
        d.history:Render(UI.HistoryBlocks(history, ns.db.lastPrices[item.key], ns.Data:FlipPrice(item.itemID, item.suffix)))
        UI.cardText = ns.Card.Flatten(blocks)
    else
        local blocks = { { kind = "note", color = "gray",
            text = ns.Data:Problem() or ("The app has no price for this item in " .. ns.Data.MarketName(market) .. ".") } }
        local craftRows = UI.CraftRows(craft)
        if craftRows then
            blocks[#blocks + 1] = { kind = "grid", columns = 2, rows = craftRows }
        end
        d.stats:Render(blocks)
        d.history:Render(UI.HistoryBlocks({}, ns.db.lastPrices[item.key], ns.Data:FlipPrice(item.itemID, item.suffix)))
        UI.cardText = ns.Card.Flatten(blocks)
    end
    if (tonumber(d.qty:GetText()) or 0) > item.count or not self.qtyFor or self.qtyFor ~= item.key then
        -- a sell queue entry with units posts those (what is left of them)
        local left = self.selectedQueue and self.selectedQueue.entry and ns.Queue.UnitsLeft(self.selectedQueue.entry)
        d.qty:SetText(tostring(left and left > 0 and math.min(left, item.count) or item.count))
        self.qtyFor = item.key
    end
    d.lastButton:SetEnabled(ns.db.lastPrices[item.key] ~= nil)
    local flipPrice, flipFrom, flipCheck = ns.Data:FlipPrice(item.itemID, item.suffix)
    d.flipButton:SetEnabled(flipPrice ~= nil)
    if flipPrice then
        d.owned:SetText(string.format("In your bags: %d   %s", item.count, UI.FlipTargetLine(flipPrice,
            flipFrom, flipCheck)))
    end
    self:RefreshAuctions()
    if not self.priceEdited then
        self:ApplySuggestion()
    end
    self:RefreshPostTone()
    self:RefreshTotals()
end

-- The card blocks split for the evidence tabs: Prices (what the app knows)
-- and My history (your own auctions of the item: the "segments" block).
function UI.SplitBlocks(blocks)
    local prices, history = {}, {}
    for _, b in ipairs(blocks or {}) do
        if b.kind == "segments" then
            history[#history + 1] = b
        else
            prices[#prices + 1] = b
        end
    end
    return prices, history
end

-- My history: your auctions of the item, the last price you used and a
-- flip's resale price, or a note that there is none yet.
-- The flip's original target in one line (decision 12): green only while
-- the app's evidence says it still sells, else neutral with why it is not
-- the recommendation now.
function UI.FlipTargetLine(price, from, check)
    local where = from == "bought" and "bought in Broker Buy" or "on the buy list"
    if check and check.ok then
        return string.format("|cff40ff40Original target of the flip: %s|r (%s; selling recently)",
            ns.MoneyString(price), where)
    end
    return string.format("Original target of the flip: %s (%s; %s)", ns.MoneyString(price), where,
        ns.Data.FlipCheckShort(check))
end

-- How the ticket names a price set with the "Flip price" button.
function UI.FlipTargetSource(from, check)
    return string.format("the original target of the flip (%s; %s)",
        from == "bought" and "bought in Broker Buy" or "buy list", ns.Data.FlipCheckShort(check))
end

function UI.HistoryBlocks(history, last, flipPrice, flipFrom, flipCheck)
    local blocks = { { kind = "header", text = "Your history with this item", icon = "clock" } }
    for _, b in ipairs(history or {}) do
        blocks[#blocks + 1] = b
    end
    local rows = {}
    if last and last.price then
        rows[#rows + 1] = { label = "Last price you posted", value = ns.MoneyString(last.price) }
    end
    if flipPrice then
        -- a reference of the investment (decision 12), with whether it still sells
        rows[#rows + 1] = { label = flipFrom == "bought" and "Original flip target (bought in Buy)"
                                or "Original flip target (buy list)",
                            value = ns.MoneyString(flipPrice) .. " (" .. ns.Data.FlipCheckShort(flipCheck) .. ")",
                            color = flipCheck and flipCheck.ok and "purple" or "gray" }
    end
    if #rows > 0 then
        blocks[#blocks + 1] = { kind = "grid", columns = 1, rows = rows }
    end
    if #blocks == 1 then
        blocks[#blocks + 1] = { kind = "note", color = "gray", text = "No auctions of yours recorded for this item yet." }
    end
    return blocks
end

-- The auctions of `item` in the live search once it is done, else nil.
function UI.LiveAuctions(item)
    local s = ns.Search and ns.Search.current
    if item and s and s.state == "done" and s.item and s.item.key == item.key then
        return s.auctions
    end
    return nil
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
    elseif s.state == "timeout" then
        self.d.state:SetText("no answer: click Refresh")
    else
        self.d.state:SetText("searching...")
    end
    self.auctionList:SetData(s.auctions)
end

function UI:SelectItem(item, queueRow)
    self.selected = item
    self.selectedQueue = item and queueRow or nil
    self.priceEdited = false
    self.liveCheck = nil
    self.durationOverride = nil
    self.qtyFor = nil
    if item then
        ns.Search:Query(item)
    else
        ns.Search:Clear()
    end
    self:RefreshDetail()
    self.bagList:Update()
end

-- What happened to the last post of this tab (10G.2-F1, review P0-110),
-- under Post. Only shown, never acted on: nothing is posted again by itself.
--   dialog    the game asks you to confirm (its warning dialog)
--   sent      the post call returned; no answer from the auction house yet
--   listed    the game created an auction and it is THIS post's beyond doubt:
--             the post log gave it the id with idMatch "single" (one post of
--             ours waiting, nothing else posted; Post.NoteAuctionID, the same
--             rule that confirms a decision in the journal)
--   failed    the auction house showed an error while this post was the
--             only one waiting and no purchase or foreign post could be the
--             one refused (the rule of Journal.AuctionError)
--   unknown   an answer came that could be another post's (a shared id, a
--             foreign post, a purchase, several posts waiting), no answer
--             within Post.ID_WINDOW, or the dialog was never accepted
--   refused   Post itself said no (nothing was sent)
-- The status is bound to one post (postWatch: the post table and its post
-- log entry), so a later post, the sell queue opening the next item, or an
-- event of another post never changes it.
UI.POST_STATUS = {
    sending = { "pending", "Sending..." },
    dialog = { "pending", "Confirm the post in the game's dialog." },
    sent = { "pending", "Sent %s: waiting for the auction house." },
    listed = { "ok", "Listed %s at %s." },
    failed = { "error", "The auction house showed an error just after %s: it was probably not listed."
        .. " Check the Auctions tab." },
    unknown = { "unknown", "Sent %s: not confirmed. Check the Auctions tab." },
    refused = { "error" },
}

-- "20 x Linen Cloth" for the watched post.
local function WatchLabel(w)
    local p = w and w.post
    if p and p.item then
        return string.format("%d x %s", p.quantity or 0, p.item.name or "?")
    end
    return w and w.name or "?"
end

function UI:SetPostStatus(state, text)
    local w = self.postWatch
    if w then
        w.state = state
    end
    self.postStatus = { state = state, at = time() }
    local spec = UI.POST_STATUS[state]
    local kind = spec and spec[1] or "error"
    local word = text
    if not word and spec and spec[2] then
        if state == "listed" then
            word = string.format(spec[2], WatchLabel(w), date("%H:%M"))
        else
            word = string.format(spec[2], WatchLabel(w))
        end
    end
    local marks = { ok = "[OK]", pending = "[...]", error = "[X]", unknown = "[?]" }
    local colors = { ok = "ok", pending = "info", error = "error", unknown = "muted" }
    if self.d and self.d.status then
        self.d.status:SetText(ns.Style.Wrap(colors[kind] or "error", marks[kind] or "[X]") .. " " .. (word or ""))
    end
end

-- How sure the auction house's answer concerns the watched post. Created:
-- "listed" (this post got the id, "single"), "unknown" (it got an id that
-- could be another post's) or nil (another post got this id: still waiting).
function UI.PostCreatedResult(w)
    local e = w and w.entry
    if not (e and e.auctionID) then
        return nil
    end
    return e.idMatch == "single" and "listed" or "unknown"
end

-- Error: "failed" only when the watched post is the only post of ours
-- waiting in Post.ID_WINDOW, no purchase is open and nothing foreign posted
-- (Journal.AuctionError's rule); else "unknown"; nil when the watched post
-- is not waiting (already answered).
function UI.PostErrorResult(w, now)
    if not (w and w.state == "sent") then
        return nil
    end
    local e = w.entry
    if not e then
        return "unknown"      -- no post log entry to check against
    end
    if e.auctionID then
        return nil            -- already answered by a created auction
    end
    now = now or time()
    local window = ns.Post.ID_WINDOW or 60
    local waiting = 0
    for i = #(ns.db.postLog or {}), 1, -1 do
        local x = ns.db.postLog[i]
        if now - (x.at or 0) > window then
            break
        end
        if x.status == "posted" and not x.auctionID then
            waiting = waiting + 1
        end
    end
    local buy = ns.Buy and (ns.Buy.inflight or ns.Buy.pending)
    local foreign = ns.Post.foreignAt and now - ns.Post.foreignAt <= window
    if waiting == 1 and not buy and not foreign then
        return "failed"
    end
    return "unknown"
end

-- Every second (the footer's timer): a sent post with no answer within
-- Post.ID_WINDOW, or a dialog that was closed without accepting it, becomes
-- unknown.
function UI:CheckPostStatus(now)
    local w = self.postWatch
    if not w then
        return
    end
    now = now or time()
    if w.state == "sent" and now - (w.at or now) > (ns.Post.ID_WINDOW or 60) then
        self:SetPostStatus("unknown", string.format("Sent %s: no answer from the auction house. Check the Auctions tab.",
            WatchLabel(w)))
    elseif w.state == "dialog" and not w.post and ns.Post.pending ~= w.pending then
        self:SetPostStatus("unknown", string.format("Not posted: the game's dialog for %s was closed or expired.",
            WatchLabel(w)))
    end
end

function UI:DoPost()
    local item = self.selected
    if not item then
        return
    end
    -- bind the status to this post before sending: POST_SENT may come
    -- before Post:Post returns
    self.postWatch = { itemKey = item.key, name = item.name, seqBefore = ns.db.postSeq or 0, at = time() }
    self.advanced = false          -- only this post's AfterPost may set it (review B1)
    self:SetPostStatus("sending")
    local ok, message = ns.Post:Post(item, tonumber(self.d.qty:GetText()), self.d.money:Get(),
        self:PostDurationIndex(item), self.suggested, self.journalRec, self.flipTargetChosen)
    ns.Print(message)
    local w = self.postWatch
    if self.advanced then
        self.advanced = false      -- the next item of the queue is open: AfterPost said so
    elseif ok and w and w.post then
        self:SetPostStatus("sent")
    elseif ok then
        w.pending = ns.Post.pending
        self:SetPostStatus("dialog")
    else
        self:SetPostStatus("refused", message)
    end
end

-- POST_SENT of the watched post: keep the post and its post log entry
-- (Post's Log wrote it just before this event).
function UI:BindSentPost(p)
    local w = self.postWatch
    if not (w and not w.post and p and p.item and p.item.key == w.itemKey) then
        return
    end
    if w.pending and p ~= w.pending then
        return
    end
    w.post, w.at = p, time()
    local log = ns.db.postLog or {}
    local e = log[#log]
    if e and (e.seq or 0) > w.seqBefore and e.itemID == p.item.itemID and e.quantity == p.quantity
            and e.unitPrice == p.unitPrice then
        w.entry = e
    end
    if w.state == "dialog" then
        self:SetPostStatus("sent")
    end
end

ns.On("POST_SENT", function(p) UI:BindSentPost(p) end)
ns.On("AUCTION_CREATED", function()
    local w = UI.postWatch
    if w and w.state == "sent" then
        local result = UI.PostCreatedResult(w)
        if result == "unknown" then
            UI:SetPostStatus("unknown", string.format("An auction was created, but it may be another post than %s."
                .. " Check the Auctions tab.", WatchLabel(w)))
        elseif result then
            UI:SetPostStatus(result)
        end
    end
end)
ns.RegisterEvent("AUCTION_HOUSE_SHOW_ERROR", function()
    local w = UI.postWatch
    local result = UI.PostErrorResult(w)
    if result == "unknown" then
        UI:SetPostStatus("unknown", string.format("The auction house showed an error; it may concern %s or"
            .. " another action. Check the Auctions tab.", WatchLabel(w)))
    elseif result then
        UI:SetPostStatus(result)
    end
end)

-- After a post (2.0.0): the posted item leaves the sell queue when its units
-- are posted, and the next item of the queue opens by itself.
function UI:AfterPost(p)
    if not (self:IsShown() and p and p.item) then
        return
    end
    local wasQueued = false
    for _, r in ipairs(self.queueRows or {}) do
        if r.item and r.item.key == p.item.key then
            wasQueued = true
        end
    end
    self:RefreshBagRows()
    if not (wasQueued and ns.settings.autoNext) then
        return
    end
    local nextRow = ns.Queue.Next(self.queueRows or {}, p.item.key)
    -- the status line is about the watched post only (review B1): a post
    -- accepted later in the game's dialog moves the queue on but does not
    -- leave a flag for the next Post
    local watched = self.postWatch and self.postWatch.post == p
    self.advanced = watched and self.postWatch.state == "sending"
    if nextRow then
        self:SelectItem(nextRow.item, nextRow)
        if watched then
            self:SetPostStatus("sent", string.format("Sent %d x %s: waiting for the auction house. Next in the"
                .. " sell queue: %s.", p.quantity or 0, p.item.name or "?", nextRow.item.name or "?"))
        end
    else
        self:SelectItem(nil)
        self.d.decision:SetText(UI.DECISION_COLOR.SELL .. "Sell queue done.|r")
        if watched then
            self:SetPostStatus("sent", string.format("Sent %d x %s: waiting for the auction house. Nothing left"
                .. " to post in the queue.", p.quantity or 0, p.item.name or "?"))
        end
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
    tab:SetText(ns.TabLabel("sell"))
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
    -- the app's sell queue: open its first item
    if not self.selected and self.queueFromApp then
        for _, r in ipairs(self.queueRows or {}) do
            if r.item then
                self:SelectItem(r.item, r)
                break
            end
        end
    end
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
    if key == "showDetails" then
        UI:PlaceAuctions()
        return
    end
    if UI.chipMenu then
        UI.chipMenu:Hide()
    end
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
        elseif UI.liveCheck then
            -- review R-01: the definitive recommendation, your typed price kept
            UI:ApplySuggestion(true)
        end
    end
end)

ns.On("POSTED", function() ns.Print("Post confirmed.") end)
ns.On("POST_SENT", function(p) UI:AfterPost(p) end)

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
