-- Price Broker Forever: the Auction Forever window (10G.2-B shell,
-- docs/audit/27 §5.2, §17.1; branch plan docs/audit/29).
--
-- One window for everything that is not selling or buying: Overview,
-- Tests (TestUI.lua), Diagnostics and Settings. Later deliveries plug into
-- it without editing this file:
--   ns.AF.RegisterSection(id, title, order, build, refresh)  a page of the window
--   ns.SettingsRegistry.Register{ key, label, kind, choices, help, section }
--                                                     a setting shown in Settings
--   ns.DataExt.On(field, fn)        called at load with an optional Data.lua field
-- Opened with /af (or /auctionforever), the AF button on the auction house
-- window, or Options > AddOns > Auction Forever. Nothing here posts, buys or
-- changes a price.
local _, ns = ...

local AF = { sections = {}, built = {} }
ns.AF = AF

-- -- tab names (27 §17.1) -------------------------------------------------------------

AF.TAB_LABELS = {
    short = { sell = "Sell", buy = "Buy" },
    af = { sell = "AF Sell", buy = "AF Buy" },
}

-- The label of our auction house tab `kind` ("sell" / "buy") under the
-- current setting. The frame names never change (PriceBrokerForeverTab,
-- PriceBrokerForeverBuyTab).
function ns.TabLabel(kind)
    local set = AF.TAB_LABELS[ns.settings and ns.settings.tabLabels or "short"] or AF.TAB_LABELS.short
    return set[kind] or tostring(kind)
end

function AF.ApplyTabLabels()
    local tabs = { { ns.UI and ns.UI.tab, "sell" }, { ns.Buy and ns.Buy.UI and ns.Buy.UI.tab, "buy" } }
    for _, t in ipairs(tabs) do
        local tab = t[1]
        if tab then
            tab:SetText(ns.TabLabel(t[2]))
            if PanelTemplates_TabResize then
                PanelTemplates_TabResize(tab, 20, nil, 70)
            end
        end
    end
    if ns.UI and ns.UI.PlaceTabs and ns.UI.tab then
        ns.UI:PlaceTabs()
    end
end

-- -- optional Data.lua fields ----------------------------------------------------------

local DataExt = { handlers = {}, errors = 0 }
ns.DataExt = DataExt

-- fn(value, app) is called at each load with app[field] (nil when the
-- app's file has no such field: an older app). An error is counted, never
-- raised: an optional field must not stop the addon.
function DataExt.On(field, fn)
    DataExt.handlers[#DataExt.handlers + 1] = { field = field, fn = fn }
end

function DataExt.Dispatch()
    local app = ns.Data:App()
    for _, h in ipairs(DataExt.handlers) do
        local ok, err = pcall(h.fn, app and app[h.field], app)
        if not ok then
            DataExt.errors = DataExt.errors + 1
            DataExt.lastError = h.field .. ": " .. tostring(err)
        end
    end
end

-- -- settings shown in the Settings page ---------------------------------------------

local Registry = { list = {}, byKey = {} }
ns.SettingsRegistry = Registry

-- def = { key, label, kind = "toggle" | "choice", choices = { { value, text } },
-- help, section }. The value lives in ns.settings[key] (ns.DEFAULTS gives
-- its default); changing it fires SETTINGS_CHANGED with the key.
function Registry.Register(def)
    if type(def) ~= "table" or type(def.key) ~= "string" or Registry.byKey[def.key] then
        return false
    end
    Registry.list[#Registry.list + 1] = def
    Registry.byKey[def.key] = def
    return true
end

function Registry.Set(key, value)
    local def = Registry.byKey[key]
    if not def then
        return false
    end
    if def.kind == "choice" then
        local ok = false
        for _, c in ipairs(def.choices or {}) do
            ok = ok or c.value == value
        end
        if not ok then
            return false
        end
    elseif def.kind == "toggle" then
        value = value and true or false
    end
    ns.SetSetting(key, value)
    return true
end

function Registry.Text(def)
    local value = ns.settings and ns.settings[def.key]
    if def.kind == "toggle" then
        return value and "On" or "Off"
    end
    for _, c in ipairs(def.choices or {}) do
        if c.value == value then
            return c.text
        end
    end
    return tostring(value)
end

Registry.Register({
    key = "tabLabels", label = "Auction house tab names", kind = "choice", section = "Display",
    choices = { { value = "short", text = "Sell / Buy" }, { value = "af", text = "AF Sell / AF Buy" } },
    help = "Use AF Sell / AF Buy if Sell and Buy are mistaken for Blizzard's or another addon's tabs.",
})

ns.On("SETTINGS_CHANGED", function(key)
    if key == "tabLabels" then
        AF.ApplyTabLabels()
    end
    AF.Refresh()
end)

-- -- sections -------------------------------------------------------------------------

-- build(content) is called once, the first time the page is shown;
-- refresh(content) each time it is shown or the data changes.
function AF.RegisterSection(id, title, order, build, refresh)
    if AF.sections[id] then
        return false
    end
    AF.sections[id] = { id = id, title = title, order = order or 50, build = build, refresh = refresh }
    if AF.frame then
        AF.BuildNav()
    end
    return true
end

function AF.SortedSections()
    local list = {}
    for _, s in pairs(AF.sections) do
        list[#list + 1] = s
    end
    table.sort(list, function(a, b)
        if a.order ~= b.order then
            return a.order < b.order
        end
        return a.id < b.id
    end)
    return list
end

-- -- small widgets shared by the pages ------------------------------------------------------

function AF.Button(parent, text, width, onClick)
    local b = CreateFrame("Button", nil, parent, "UIPanelButtonTemplate")
    b:SetSize(width or 80, 22)
    b:SetText(text)
    b:SetScript("OnClick", onClick)
    return b
end

function AF.Label(parent, template)
    local fs = parent:CreateFontString(nil, "OVERLAY", template or "GameFontHighlightSmall")
    fs:SetJustifyH("LEFT")
    if fs.SetJustifyV then
        fs:SetJustifyV("TOP")
    end
    fs:SetWordWrap(true)
    return fs
end

-- A scrolling page of text lines: page:SetLines(lines).
function AF.TextPage(parent, top)
    local scroll = CreateFrame("ScrollFrame", nil, parent, "UIPanelScrollFrameTemplate")
    scroll:SetPoint("TOPLEFT", parent, "TOPLEFT", 4, top or -4)
    scroll:SetPoint("BOTTOMRIGHT", parent, "BOTTOMRIGHT", -26, 4)
    local child = CreateFrame("Frame", nil, scroll)
    child:SetSize(520, 10)
    scroll:SetScrollChild(child)
    local text = AF.Label(child)
    text:SetPoint("TOPLEFT", child, "TOPLEFT", 0, 0)
    text:SetWidth(520)
    scroll.text = text
    function scroll:SetLines(lines)
        local body = table.concat(lines or {}, "\n")
        self.text:SetText(body)
        self.lines = lines
        local h = self.text.GetStringHeight and self.text:GetStringHeight() or 0
        child:SetHeight(math.max(10, (h or 0) + 8))
    end
    return scroll
end

-- -- the window -------------------------------------------------------------------------

function AF.Build()
    if AF.frame then
        return AF.frame
    end
    local f = CreateFrame("Frame", "AuctionForeverFrame", UIParent)
    f:SetSize(720, 480)
    f:SetPoint("CENTER", UIParent, "CENTER", 0, 40)
    f:SetFrameStrata("DIALOG")
    f:SetClampedToScreen(true)
    f:SetMovable(true)
    f:EnableMouse(true)
    f:RegisterForDrag("LeftButton")
    f:SetScript("OnDragStart", function(self) self:StartMoving() end)
    f:SetScript("OnDragStop", function(self) self:StopMovingOrSizing() end)
    local bg = f:CreateTexture(nil, "BACKGROUND")
    bg:SetAllPoints()
    bg:SetColorTexture(0.05, 0.05, 0.06, 0.96)
    local bar = f:CreateTexture(nil, "ARTWORK")
    bar:SetPoint("TOPLEFT", f, "TOPLEFT", 0, 0)
    bar:SetPoint("TOPRIGHT", f, "TOPRIGHT", 0, 0)
    bar:SetHeight(26)
    bar:SetColorTexture(0.12, 0.2, 0.28, 1)
    local title = f:CreateFontString(nil, "OVERLAY", "GameFontNormal")
    title:SetPoint("TOPLEFT", f, "TOPLEFT", 10, -7)
    title:SetText("Auction Forever")
    f.title = title
    local close = CreateFrame("Button", nil, f, "UIPanelCloseButton")
    close:SetPoint("TOPRIGHT", f, "TOPRIGHT", 2, 2)
    close:SetScript("OnClick", function() f:Hide() end)
    f.close = close
    local nav = CreateFrame("Frame", nil, f)
    nav:SetPoint("TOPLEFT", f, "TOPLEFT", 6, -32)
    nav:SetPoint("BOTTOMLEFT", f, "BOTTOMLEFT", 6, 6)
    nav:SetWidth(130)
    f.nav = nav
    local content = CreateFrame("Frame", nil, f)
    content:SetPoint("TOPLEFT", nav, "TOPRIGHT", 8, 0)
    content:SetPoint("BOTTOMRIGHT", f, "BOTTOMRIGHT", -8, 8)
    f.content = content
    f.pages, f.navButtons = {}, {}
    f:Hide()
    if UISpecialFrames then
        table.insert(UISpecialFrames, "AuctionForeverFrame")   -- Esc closes it
    end
    f:SetScript("OnShow", function() AF.Refresh() end)
    AF.frame = f
    AF.BuildNav()
    return f
end

function AF.BuildNav()
    local f = AF.frame
    for _, b in pairs(f.navButtons) do
        b:Hide()
    end
    local previous
    for _, s in ipairs(AF.SortedSections()) do
        local b = f.navButtons[s.id]
        if not b then
            b = AF.Button(f.nav, s.title, 126, function() AF.Show(s.id) end)
            f.navButtons[s.id] = b
        end
        b:ClearAllPoints()
        if previous then
            b:SetPoint("TOPLEFT", previous, "BOTTOMLEFT", 0, -4)
        else
            b:SetPoint("TOPLEFT", f.nav, "TOPLEFT", 0, 0)
        end
        b:Show()
        previous = b
    end
end

-- Shows the window at section `id` (the last one, else Overview).
function AF.Show(id)
    local f = AF.Build()
    id = id or AF.current or "overview"
    local s = AF.sections[id] or AF.sections.overview
    if not s then
        return
    end
    for sid, page in pairs(f.pages) do
        page:SetShown(sid == s.id)
    end
    local page = f.pages[s.id]
    if not page then
        page = CreateFrame("Frame", nil, f.content)
        page:SetAllPoints(f.content)
        f.pages[s.id] = page
        local ok, err = pcall(s.build, page)
        if not ok then
            AF.errors = (AF.errors or 0) + 1
            AF.lastError = s.id .. ": " .. tostring(err)
        end
    end
    page:Show()
    for sid, b in pairs(f.navButtons) do
        if sid == s.id then
            b:LockHighlight()
        else
            b:UnlockHighlight()
        end
    end
    AF.current = s.id
    f.title:SetText("Auction Forever - " .. s.title)
    f:Show()
    AF.Refresh()
end

function AF.Toggle(id)
    if AF.frame and AF.frame:IsShown() and (id == nil or id == AF.current) then
        AF.frame:Hide()
    else
        AF.Show(id)
    end
end

-- Refreshes the page on show (and when settings or tests change).
function AF.Refresh()
    local f = AF.frame
    if not (f and f:IsShown() and AF.current) then
        return
    end
    local s = AF.sections[AF.current]
    local page = f.pages[AF.current]
    if s and page and s.refresh then
        local ok, err = pcall(s.refresh, page)
        if not ok then
            AF.errors = (AF.errors or 0) + 1
            AF.lastError = s.id .. ": " .. tostring(err)
        end
    end
end

ns.On("TESTS_CHANGED", function() AF.Refresh() end)

-- -- the built-in pages ------------------------------------------------------------------

-- Overview: what the player needs to know first, in plain words.
function AF.OverviewLines()
    local lines = {}
    local app = ns.Data:App()
    local problem = ns.Data:Problem()
    lines[#lines + 1] = "|cff4fc3f7Price Broker Forever " .. tostring(ns.VERSION) .. "|r"
    if problem then
        lines[#lines + 1] = "|cffff6060" .. problem .. "|r"
    else
        local market = ns.Data:CurrentMarket()
        lines[#lines + 1] = string.format("App prices: written %s ago, market %s.",
            ns.FormatAge(time() - (app.generatedAt or 0)), ns.Data.MarketName(market))
    end
    lines[#lines + 1] = "Selling and buying: the " .. ns.TabLabel("sell") .. " and " .. ns.TabLabel("buy")
        .. " tabs of the auction house. Settings: " .. ns.SettingsSummary() .. "."
    lines[#lines + 1] = " "
    lines[#lines + 1] = "|cffffd200Tests|r"
    local tc = ns.TestCenter
    if tc and tc.session then
        local open = tc.OpenRuns()
        lines[#lines + 1] = tc.catalog and string.format("Prepared test session: %d test(s), prepared %s.",
            #tc.catalog.tests, date("%Y-%m-%d %H:%M", tc.catalog.preparedAt))
            or "No test session prepared in the app (Validation Center, Prepare for the game)."
        lines[#lines + 1] = string.format("Open runs: %d. Evidence: %s.", #open, tc.SyncLabel(nil))
        lines[#lines + 1] = tc.ReceiptLine()
        local nextTest = tc.NextCompatible()
        if nextTest then
            lines[#lines + 1] = "Next test you can run now: " .. nextTest.id .. " " .. nextTest.title .. "."
        end
    end
    lines[#lines + 1] = " "
    lines[#lines + 1] = "|cffffd200Records|r"
    if ns.Journal then
        lines[#lines + 1] = string.format("Decision journal: %s, %d record(s) waiting for the app.",
            ns.Journal.CaptureOn() and "recording" or "OFF", ns.Journal.unacked or 0)
    end
    lines[#lines + 1] = "Event trace: " .. (ns.Diag.On() and "ON" or "off") .. "."
    lines[#lines + 1] = "The game saves what the addon recorded only at a reload or a logout;"
        .. " the app imports it within about 5 minutes and answers at the next reload."
    return lines
end

AF.RegisterSection("overview", "Overview", 10, function(page)
    page.text = AF.TextPage(page)
end, function(page)
    page.text:SetLines(AF.OverviewLines())
end)

AF.RegisterSection("diagnostics", "Diagnostics", 30, function(page)
    page.text = AF.TextPage(page)
end, function(page)
    local lines = { "|cffffd200What the addon has loaded and is waiting for (read only).|r" }
    for _, line in ipairs(ns.Diag.Lines()) do
        lines[#lines + 1] = line
    end
    if ns.TestCenter then
        lines[#lines + 1] = " "
        for _, line in ipairs(ns.TestCenter.StatusLines()) do
            lines[#lines + 1] = line
        end
    end
    lines[#lines + 1] = " "
    lines[#lines + 1] = "Controls that change something (event trace, resolve a purchase) are still the /pbf"
        .. " commands; they move here in the Diagnostics & Settings delivery."
    page.text:SetLines(lines)
end)

AF.RegisterSection("settings", "Settings", 40, function(page)
    page.rows = {}
    local previous
    for _, def in ipairs(Registry.list) do
        local label = AF.Label(page, "GameFontHighlight")
        label:SetWidth(230)
        if previous then
            label:SetPoint("TOPLEFT", previous, "BOTTOMLEFT", 0, -18)
        else
            label:SetPoint("TOPLEFT", page, "TOPLEFT", 4, -8)
        end
        label:SetText(def.label)
        local button = AF.Button(page, Registry.Text(def), 150, function()
            if def.kind == "toggle" then
                Registry.Set(def.key, not ns.settings[def.key])
            else
                local choices, at = def.choices, 1
                for i, c in ipairs(choices) do
                    if c.value == ns.settings[def.key] then
                        at = i
                    end
                end
                Registry.Set(def.key, choices[at % #choices + 1].value)
            end
        end)
        button:SetPoint("LEFT", label, "RIGHT", 8, 0)
        local help = AF.Label(page)
        help:SetPoint("TOPLEFT", label, "BOTTOMLEFT", 0, -4)
        help:SetWidth(520)
        help:SetText(def.help or "")
        page.rows[#page.rows + 1] = { def = def, button = button }
        previous = help
    end
    local note = AF.Label(page)
    if previous then
        note:SetPoint("TOPLEFT", previous, "BOTTOMLEFT", 0, -18)
    else
        note:SetPoint("TOPLEFT", page, "TOPLEFT", 4, -8)
    end
    note:SetWidth(520)
    note:SetText("The selling settings stay in the gear menu of the " .. ns.TabLabel("sell")
        .. " tab and the /pbf commands; the other settings move here in a later delivery.")
    page.note = note
end, function(page)
    for _, row in ipairs(page.rows) do
        row.button:SetText(Registry.Text(row.def))
    end
end)

-- -- ways in: the AF button, /af, Options > AddOns --------------------------------------

ns.On("AH_UI_LOADED", function()
    if AF.ahButton or not AuctionHouseFrame then
        return
    end
    local b = AF.Button(AuctionHouseFrame, "AF", 34, function() AF.Toggle() end)
    b:SetHeight(20)
    b:SetPoint("TOPRIGHT", AuctionHouseFrame, "TOPRIGHT", -28, -1)
    b:SetScript("OnEnter", function(self)
        if GameTooltip then
            GameTooltip:SetOwner(self, "ANCHOR_BOTTOMLEFT")
            GameTooltip:SetText("Auction Forever", 1, 1, 1)
            GameTooltip:AddLine("Tests, diagnostics and settings (/af).", 1, 1, 1, true)
            GameTooltip:Show()
        end
    end)
    b:SetScript("OnLeave", function() if GameTooltip then GameTooltip:Hide() end end)
    AF.ahButton = b
end)

function AF.RegisterOptions()
    if AF.options or not (Settings and Settings.RegisterCanvasLayoutCategory and Settings.RegisterAddOnCategory) then
        return
    end
    local panel = CreateFrame("Frame")
    local text = AF.Label(panel, "GameFontHighlight")
    text:SetPoint("TOPLEFT", panel, "TOPLEFT", 16, -16)
    text:SetWidth(520)
    text:SetText("Auction Forever: tests, diagnostics and settings of Price Broker Forever.")
    local open = AF.Button(panel, "Open the Auction Forever window", 240, function() AF.Show() end)
    open:SetPoint("TOPLEFT", text, "BOTTOMLEFT", 0, -12)
    local ok, category = pcall(Settings.RegisterCanvasLayoutCategory, panel, "Auction Forever")
    if ok and category then
        pcall(Settings.RegisterAddOnCategory, category)
        AF.options = category
    end
end

function AF.Slash(text)
    text = (text or ""):lower():gsub("^%s+", ""):gsub("%s+$", "")
    if text == "" then
        AF.Toggle()
    elseif text == "tests" or text == "test" then
        AF.Show("tests")
    elseif text == "test status" then
        for _, line in ipairs(ns.TestCenter.StatusLines()) do
            ns.Print(line)
        end
    elseif text == "diag" or text == "diagnostics" then
        AF.Show("diagnostics")
    elseif text == "settings" then
        AF.Show("settings")
    elseif text == "panel" then
        if ns.TestUI then
            ns.TestUI.ShowPanel(true)
        end
    elseif text == "tabs short" or text == "tabs af" then
        Registry.Set("tabLabels", text == "tabs af" and "af" or "short")
        ns.Print("Auction house tabs: " .. ns.TabLabel("sell") .. " / " .. ns.TabLabel("buy") .. ".")
    else
        ns.Print("Commands: /af (the Auction Forever window), /af tests, /af test status, /af diag, /af settings,"
            .. " /af panel (show the test panel), /af tabs short|af (Sell / Buy or AF Sell / AF Buy).")
    end
end

SLASH_AUCTIONFOREVERWINDOW1 = "/af"
SLASH_AUCTIONFOREVERWINDOW2 = "/auctionforever"
SlashCmdList.AUCTIONFOREVERWINDOW = AF.Slash

ns.On("DB_READY", function()
    DataExt.Dispatch()
    pcall(AF.RegisterOptions)
end)

-- -- 10G.2-E (docs/audit/34): coordinated append, owned by the programme
-- coordinator (doc 29). Backward compatible: RegisterSection, and the
-- "toggle" / "choice" settings above, behave as before.

-- Replaces the page `id` (the built-in Diagnostics and Settings pages are
-- replaced by DiagUI.lua and SettingsUI.lua). A page already built is
-- dropped and built again the next time it is shown.
function AF.ReplaceSection(id, title, order, build, refresh)
    local old = AF.sections[id]
    AF.sections[id] = { id = id, title = title or (old and old.title) or id,
                        order = order or (old and old.order) or 50, build = build, refresh = refresh }
    if AF.frame then
        local page = AF.frame.pages[id]
        if page then
            page:Hide()
            AF.frame.pages[id] = nil
        end
        local button = AF.frame.navButtons[id]
        if button then
            button:SetText(AF.sections[id].title)
        end
        AF.BuildNav()
    end
    return true
end

-- More kinds and fields of a setting:
--   kind = "number"   min, max, step (a value out of range or off the step
--                     is refused with a reason, never clamped)
--   kind = "readonly" shown, never changed here (value from def.get)
--   level = "basic" | "advanced"           (default "basic")
--   scope = "character" | "account" | "scanner" | "app"
--           (default: "character" for ns.PER_CHARACTER keys, else "account")
--   get(def) -> value, set(def, value) -> ok, why: for a value kept elsewhere
--   (the Scanner's file, the event trace, the journal switch).
local baseRegister = Registry.Register

function Registry.Register(def)
    if type(def) ~= "table" then
        return false
    end
    def.level = def.level or "basic"
    if not def.scope then
        def.scope = (ns.PER_CHARACTER and ns.PER_CHARACTER[def.key]) and "character" or "account"
    end
    return baseRegister(def)
end
for _, def in ipairs(Registry.list) do   -- the ones registered before this block
    def.level = def.level or "basic"
    def.scope = def.scope or ((ns.PER_CHARACTER and ns.PER_CHARACTER[def.key]) and "character" or "account")
end

-- The choices of a "choice" setting; def.choices may be a function (the
-- markets of the app's data change with the file).
function Registry.Choices(def)
    if type(def.choices) == "function" then
        local ok, list = pcall(def.choices, def)
        return ok and type(list) == "table" and list or {}
    end
    return def.choices or {}
end

function Registry.Get(key)
    local def = Registry.byKey[key]
    if def and def.get then
        local ok, value = pcall(def.get, def)
        return ok and value or nil
    end
    return ns.settings and ns.settings[key]
end

-- Why `value` cannot be stored for `def`, or nil when it can.
function Registry.Check(def, value)
    if def.kind == "readonly" then
        return "This value is shown here only; it is set elsewhere."
    elseif def.kind == "choice" then
        for _, c in ipairs(Registry.Choices(def)) do
            if c.value == value then
                return nil
            end
        end
        return "Not one of the choices."
    elseif def.kind == "number" then
        if type(value) ~= "number" or value ~= value then
            return "Type a number."
        end
        if def.min and value < def.min then
            return string.format("At least %s.", tostring(def.min))
        end
        if def.max and value > def.max then
            return string.format("At most %s.", tostring(def.max))
        end
        local step = def.step or 1
        local base = def.min or 0
        local n = (value - base) / step
        if math.abs(n - math.floor(n + 0.5)) > 1e-9 then
            return string.format("In steps of %s.", tostring(step))
        end
    end
    return nil
end

-- Returns ok, why. Same results as before for "toggle" and "choice".
function Registry.Set(key, value)
    local def = Registry.byKey[key]
    if not def then
        return false, "Unknown setting."
    end
    if def.kind == "toggle" then
        value = value and true or false
    end
    local why = Registry.Check(def, value)
    if why then
        return false, why
    end
    if def.set then
        local ok, done, reason = pcall(def.set, def, value)
        if not ok then
            return false, tostring(done)
        end
        if done == false then
            return false, reason
        end
        ns.Fire("SETTINGS_CHANGED", key)
        return true
    end
    ns.SetSetting(key, value)
    return true
end

function Registry.Text(def)
    local value = Registry.Get(def.key)
    if def.kind == "toggle" then
        return value and "On" or "Off"
    end
    for _, c in ipairs(Registry.Choices(def)) do
        if c.value == value then
            return c.text
        end
    end
    if def.kind == "number" and value ~= nil and def.unit then
        return tostring(value) .. " " .. def.unit
    end
    return value == nil and "—" or tostring(value)
end
