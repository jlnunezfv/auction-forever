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
local LIST_WIDTH = 270
local AUCTION_ROWS = 14    -- most rows of the current auctions list (it shows the ones that fit)
local BAG_PRICE_WIDTH = 78 -- the price column of the bag list
local POST_HEIGHT = 76     -- the post box at the bottom of the item detail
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

-- Top bar and settings (2.0.0) ----------------------------------------------------
--
--   [gear] Smart, 8 h, duration Auto      PvE Horde (auto) · prices 2.0 h old
--   Full scan: 14 min ago (Horde) · next in 1 min     [Scan now] [Send to the app]
--
-- The gear opens the settings under the bar; the bags and the item move down.

local BAR_HEIGHT = 48
local SETTINGS_HEIGHT = 56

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

    -- Row 1: the gear, the settings in a few words, the market and the age of the prices.
    local gear = Button(bar, "Settings", 74, function() UI:ToggleSettings() end)
    gear:SetPoint("TOPLEFT", bar, "TOPLEFT", 4, -2)
    Tooltip(gear, "Settings", "Market, sell within, duration, price mode, undercut and the safety limits."
        .. " Market, price mode, undercut and sell within are kept for each character.")
    controls.gear = gear
    local status = Line(bar, "", "GameFontDisableSmall", 300)
    status:SetPoint("TOPRIGHT", bar, "TOPRIGHT", -8, -6)
    status:SetJustifyH("RIGHT")
    controls.status = status
    local summary = Line(bar, "", "GameFontHighlightSmall")
    summary:SetPoint("TOPLEFT", bar, "TOPLEFT", 84, -6)
    summary:SetPoint("TOPRIGHT", status, "TOPLEFT", -8, 0)
    controls.summary = summary

    -- Row 2: the in-game scanner (Auction Forever Scanner) as a strip.
    local send = Button(bar, "Send to the app (reloads the game UI)", 226, function() UI:SendScansToApp() end)
    send:SetPoint("TOPRIGHT", bar, "TOPRIGHT", -4, -25)
    Tooltip(send, "Send to the app", "The game writes the scans to disk only when the interface"
        .. " reloads (or at logout). This reloads it now, so the Auction Forever app imports them"
        .. " a few minutes later.")
    local scan = Button(bar, "Scan now", 74, function() UI:StartFullScan() end)
    scan:SetPoint("RIGHT", send, "LEFT", -4, 0)
    Tooltip(scan, "Scan now", "A full scan of this auction house for the app (Auction Forever Scanner)."
        .. " The server allows one full scan every 15 minutes per account, shared with Auctionator and TSM.")
    local strip = Line(bar, "", "GameFontHighlightSmall")
    strip:SetPoint("TOPLEFT", bar, "TOPLEFT", 8, -30)
    strip:SetPoint("TOPRIGHT", scan, "TOPLEFT", -8, -5)
    local stripHover = CreateFrame("Frame", nil, bar)
    stripHover:SetPoint("TOPLEFT", bar, "TOPLEFT", 0, -24)
    stripHover:SetPoint("BOTTOMRIGHT", scan, "BOTTOMLEFT", -4, -2)
    stripHover:EnableMouse(true)
    stripHover:SetScript("OnEnter", function(self)
        GameTooltip:SetOwner(self, "ANCHOR_BOTTOM")
        GameTooltip:SetText("Auction Forever Scanner", 1, 1, 1)
        GameTooltip:AddLine(UI.scannerTip or "", 1, 1, 1, true)
        GameTooltip:Show()
    end)
    stripHover:SetScript("OnLeave", function() GameTooltip:Hide() end)
    stripHover.elapsed = 0
    stripHover:SetScript("OnUpdate", function(self, elapsed)
        self.elapsed = self.elapsed + (elapsed or 0)
        if self.elapsed >= 1 then
            self.elapsed = 0
            UI:RefreshScanner()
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
        flip = "Flip: the resale price the app calculated for the flip (items you bought from"
            .. " the buy list). Items that are not a flip get the Smart price.",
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


    -- The scanner's auction house (it finds it by itself): only here.
    local house = Button(box, "", 150, function()
        local api = UI.ScannerAPI()
        if api and api.CycleHouse then
            api.CycleHouse()
        end
        UI:RefreshScanner()
    end)
    house:SetPoint("TOPRIGHT", box, "TOPRIGHT", -6, -5)
    Tooltip(house, "Scanner auction house", "The scanner finds the auction house by itself (Auto)."
        .. " Click to set it by hand: Alliance, Horde, Blackwater, then Auto again.")
    controls.house = house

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
    self.bagFrame:SetPoint("BOTTOMLEFT", self.panel, "BOTTOMLEFT", 0, 0)
    self.bagFrame:SetWidth(LIST_WIDTH)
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
    c.summary:SetText(ns.SettingsSummary())
    local app = ns.Data:App()
    if ns.Data:Problem() then
        c.status:SetText(text .. "  ·  |cffff6060No app prices|r (/pbf)")
    else
        c.status:SetText(text .. "  ·  prices " .. ns.FormatAge(time() - (app.generatedAt or 0)) .. " old")
    end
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

function UI:RefreshScanner()
    if not self.strip then
        return
    end
    local api = UI.ScannerAPI()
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
    local house = self.controls and self.controls.house
    if house then
        house:SetShown(status ~= nil)
        house:SetText("Scanner: " .. ((status and status.houseSource == "manual" and status.house) or "Auto"))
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
    list:SetPoint("TOPLEFT", frame, "TOPLEFT", 2, -30)
    list:SetPoint("BOTTOMRIGHT", frame, "BOTTOMRIGHT", -2, 4)
    self.bagList = list
    self.bagFrame = frame
    self.empty = Label(frame, "", "GameFontDisableSmall")
    self.empty:SetPoint("TOPLEFT", frame, "TOPLEFT", 8, -34)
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
        return "|cffff8c1a" .. money .. "|r", "orange = the app's price, but it advises to wait: " .. advice.text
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

function UI:RefreshBagRows()
    local queueRows, fromApp = self:QueueRows()
    self.queueRows, self.queueFromApp = queueRows, fromApp
    local rows = UI.BagRows(self.items, ns.settings, queueRows, fromApp, self:OthersOpen(fromApp),
        not self.queueClosed)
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
    -- Details: the full card of what the app knows (hidden by default).
    local details = Button(frame, "Details", 70, function()
        ns.SetSetting("showDetails", not ns.settings.showDetails)
    end)
    details:SetPoint("TOPRIGHT", frame, "TOPRIGHT", -6, -6)
    Tooltip(details, "Details", "Show or hide the app's numbers for this item: the 2 / 8 / 24 h prices,"
        .. " usual price, sales per hour, confidence, floor, maximum, craft cost and your auctions.")
    local name = Line(frame, "Choose an item on the left.", "GameFontNormalLarge")
    name:SetPoint("TOPLEFT", frame, "TOPLEFT", 42, -7)
    name:SetPoint("TOPRIGHT", details, "TOPLEFT", -6, -1)
    local owned = Line(frame, "", "GameFontHighlightSmall")
    owned:SetPoint("TOPLEFT", frame, "TOPLEFT", 42, -25)
    owned:SetPoint("TOPRIGHT", frame, "TOPRIGHT", -8, -25)
    -- The decision (SELL / WAIT, how many, the price, the chance, the gold)
    -- and why, in one line each (2.0.0); hover them for the full card.
    local decision = Line(frame, "", "GameFontNormal")
    decision:SetPoint("TOPLEFT", frame, "TOPLEFT", 8, -42)
    decision:SetPoint("TOPRIGHT", frame, "TOPRIGHT", -8, -42)
    local reason = Line(frame, "", "GameFontHighlightSmall")
    reason:SetPoint("TOPLEFT", frame, "TOPLEFT", 8, -60)
    reason:SetPoint("TOPRIGHT", frame, "TOPRIGHT", -8, -60)
    local why = CreateFrame("Frame", nil, frame)
    why:SetPoint("TOPLEFT", frame, "TOPLEFT", 4, -40)
    why:SetPoint("TOPRIGHT", frame, "TOPRIGHT", -4, -40)
    why:SetHeight(34)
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
    -- What the app knows about the item (UI.SellBlocks), as a card, under
    -- Details. Its height follows what it draws; the auctions follow its bottom.
    local stats = ns.Card.New(frame, 480)
    stats:SetPoint("TOPLEFT", frame, "TOPLEFT", 6, -78)
    stats:SetPoint("TOPRIGHT", frame, "TOPRIGHT", -8, -78)
    self.d = { icon = icon, name = name, owned = owned, stats = stats, decision = decision,
               reason = reason, why = why, details = details }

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
    self.d.auctions = auctions
    self.d.postBox = post
    self:PlaceAuctions()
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
        UI.d.reason:SetText("Why: your price.")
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

    -- 2.9.0: the auction duration of this post. A click goes to the next
    -- duration (Auto/Settings, 2 h, 8 h, 24 h); right-click goes back to
    -- the Settings duration. Choosing another item resets it.
    local durationButton = Button(post, "", 92, function(_, mouse)
        UI:CycleDuration(mouse == "RightButton")
    end)
    durationButton:RegisterForClicks("LeftButtonUp", "RightButtonUp")
    durationButton:SetPoint("LEFT", flip, "RIGHT", 12, 0)
    Tooltip(durationButton, "Auction duration of this post. Click: next duration (2 h, 8 h, 24 h)."
        .. " Right-click: back to the Settings duration (Auto = the app's advice)."
        .. " Another item starts again from the Settings duration.")
    self.d.durationButton = durationButton

    -- Row 3: what the post costs, one line cut with "..." when long; hover
    -- the box for the whole text.
    local totals = Line(post, "", "GameFontHighlightSmall")
    totals:SetPoint("TOPLEFT", post, "TOPLEFT", 8, -60)
    totals:SetPoint("TOPRIGHT", post, "TOPRIGHT", -8, -60)
    local hover = CreateFrame("Frame", nil, post)
    hover:SetPoint("TOPLEFT", post, "TOPLEFT", 0, -56)
    hover:SetPoint("BOTTOMRIGHT", post, "BOTTOMRIGHT", 0, 0)
    hover:EnableMouse(true)
    hover:SetScript("OnEnter", function(self)
        GameTooltip:SetOwner(self, "ANCHOR_TOP")
        GameTooltip:SetText(totals:GetText() or "", 1, 1, 1, 1, true)
        GameTooltip:Show()
    end)
    hover:SetScript("OnLeave", function() GameTooltip:Hide() end)

    self.d.qty, self.d.money, self.d.totals = qty, money, totals
    self.d.postButton, self.d.lastButton = postButton, last
end

-- The current auctions start under the Why line, or under the card while
-- Details is on.
function UI:PlaceAuctions()
    local d = self.d
    local show = ns.settings.showDetails and true or false
    d.stats:SetShown(show)
    d.details:SetText(show and "Less" or "Details")
    d.auctions:ClearAllPoints()
    if show then
        d.auctions:SetPoint("TOPLEFT", d.stats, "BOTTOMLEFT", 0, -6)
    else
        d.auctions:SetPoint("TOPLEFT", self.detail, "TOPLEFT", 6, -78)
    end
    d.auctions:SetPoint("BOTTOMRIGHT", d.postBox, "TOPRIGHT", -4, 4)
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
    now = { text = "Post now", color = { 0.3, 0.9, 0.3 }, tip = "The app says: sell now." },
    wait = { text = "Post (wait)", color = { 1, 0.55, 0.1 },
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
    if item then
        local app = ns.Data:App()
        tone = UI.PostTone(item.entry, self.waitSuggested, app and app.timingHours, nil, UI.LiveAuctions(item))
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
    self:RefreshDecision()
end

-- The decision line (2.0.0), the same verbs and colors as the app: "SELL 27
-- at 9s 40c  ·  62 % in 8 h (measured on market data)  ·  ~241g after the
-- cut" (or "Chance not estimated"), or "WAIT  <the
-- app's advice>". tone: UI.PostTone of the item.
UI.DECISION_COLOR = { SELL = "|cff4dff4d", WAIT = "|cffff8c1a" }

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
        return "WAIT", UI.DECISION_COLOR.WAIT .. "WAIT|r  " .. text
    end
    if not price or not quantity or quantity <= 0 then
        return nil, entry and "Type a price to post." or "The app has no price for this item: type one."
    end
    local parts = { string.format("%sSELL|r %d at %s", UI.DECISION_COLOR.SELL, quantity, ns.MoneyString(price)) }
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
    parts[#parts + 1] = "~" .. ns.MoneyString(math.floor(price * quantity * keep)) .. " after the cut"
    return "SELL", table.concat(parts, "  |cff777777·|r  ")
end

function UI:RefreshDecision()
    local item = self.selected
    if not item then
        self.d.decision:SetText("")
        return
    end
    local app = ns.Data:App()
    local settings = ns.settings
    if self.durationOverride then
        -- the duration chosen in the post box decides which chances hold
        settings = setmetatable({ duration = self.durationOverride }, { __index = ns.settings })
    end
    local _, text = UI.Decision(item.entry, self.d.money:Get(), tonumber(self.d.qty:GetText()) or 0,
        settings, (ns.Data:CurrentMarket()), self.postTone, app and app.timingHours, nil,
        self.waitSuggested and self.waitEstimate or nil, UI.LiveAuctions(item))
    self.d.decision:SetText(text or "")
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
    self.d.reason:SetText(reason and ("Why: " .. reason .. ".") or "")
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

function UI:ApplySuggestion()
    local item = self.selected
    if not item then
        return
    end
    local search = ns.Search.current
    local auctions = search and search.item and search.item.key == item.key and search.auctions or {}
    local flip, flipFrom = ns.Data:FlipPrice(item.itemID, item.suffix)
    local craft = ns.CraftCost and ns.CraftCost.Floor(item.itemID, UI.DepositPerUnit(item)) or nil
    local price, reason, estimate = ns.Data.Suggest(item.entry, auctions, ns.settings, flip, flipFrom,
        craft, nil, UI.SuggestContext(item, tonumber(self.d.qty:GetText())))
    if search and search.state ~= "done" and price then
        reason = reason .. " (still reading the auctions)"
    end
    local q = self.selectedQueue and self.selectedQueue.entry
    if q and q.price and q.price > 0 then
        price, reason = ns.RoundPrice(q.price), "the price you set in the app's sell queue"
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
        stale = appData and time() - (appData.generatedAt or 0) > 86400 or nil }) or nil
    if ns.Journal then
        ns.Journal.Evaluated(item, price, nil, kind, self.journalRec)
    end
    self.waitEstimate = self.waitSuggested and estimate or nil
    self:SetPrice(price, reason, false)
    if not price then
        self.d.reason:SetText("Why: " .. tostring(reason))
    end
    self:RefreshPostTone()
end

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

function UI:RefreshTotals()
    local item = self.selected
    if not item then
        self.d.totals:SetText("")
        self.d.postButton:Disable()
        self.d.durationButton:SetText("Duration")
        self.d.durationButton:Disable()
        return
    end
    self.d.durationButton:Enable()
    self.d.durationButton:SetText(DurationLabel(self:PostDurationIndex(item))
        .. (self.durationOverride and " (yours)" or " (auto)"))
    local quantity = tonumber(self.d.qty:GetText()) or 0
    local price = self.d.money:Get()
    local durationIndex = self:PostDurationIndex(item)
    local isCommodity = ns.Search.IsCommodity(item.location)
    local deposit = ns.Post.Deposit(item, item.location, durationIndex, math.max(1, quantity), isCommodity)
    local source = self:PostDurationSource(item)
    local parts = { "Duration " .. DurationLabel(durationIndex)
        .. (source == "app" and " (app advice)" or (source == "post" and " (your choice)" or "")) }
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
        UI.cardText = problem
        d.decision:SetText(problem and ("|cffff6060" .. problem .. "|r") or "")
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
        d.stats:Render(blocks)
        UI.cardText = ns.Card.Flatten(blocks)
    else
        local blocks = { { kind = "note", color = "gray",
            text = ns.Data:Problem() or ("The app has no price for this item in " .. ns.Data.MarketName(market) .. ".") } }
        local craftRows = UI.CraftRows(craft)
        if craftRows then
            blocks[#blocks + 1] = { kind = "grid", columns = 2, rows = craftRows }
        end
        d.stats:Render(blocks)
        UI.cardText = ns.Card.Flatten(blocks)
    end
    if (tonumber(d.qty:GetText()) or 0) > item.count or not self.qtyFor or self.qtyFor ~= item.key then
        -- a sell queue entry with units posts those (what is left of them)
        local left = self.selectedQueue and self.selectedQueue.entry and ns.Queue.UnitsLeft(self.selectedQueue.entry)
        d.qty:SetText(tostring(left and left > 0 and math.min(left, item.count) or item.count))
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
    else
        self.d.state:SetText("searching...")
    end
    self.auctionList:SetData(s.auctions)
end

function UI:SelectItem(item, queueRow)
    self.selected = item
    self.selectedQueue = item and queueRow or nil
    self.priceEdited = false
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

function UI:DoPost()
    local item = self.selected
    if not item then
        return
    end
    local ok, message = ns.Post:Post(item, tonumber(self.d.qty:GetText()), self.d.money:Get(),
        self:PostDurationIndex(item), self.suggested, self.journalRec)
    ns.Print(message)
    if self.advanced then
        self.advanced = false      -- the next item of the queue is open: AfterPost said so
    elseif ok then
        self.d.reason:SetText(message)
    else
        self.d.reason:SetText("|cffff6060" .. message .. "|r")
    end
end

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
    self.advanced = true
    if nextRow then
        self:SelectItem(nextRow.item, nextRow)
        self.d.reason:SetText(string.format("Posted %d x %s. Next in the sell queue: %s.", p.quantity or 0,
            p.item.name or "?", nextRow.item.name or "?"))
    else
        self:SelectItem(nil)
        self.d.decision:SetText(UI.DECISION_COLOR.SELL .. "Sell queue done.|r")
        self.d.reason:SetText(string.format("Posted %d x %s: nothing left to post in the queue.",
            p.quantity or 0, p.item.name or "?"))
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
