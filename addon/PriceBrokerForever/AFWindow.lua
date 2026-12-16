-- Price Broker Forever: the Auction Forever window (10G.2-B shell,
-- docs/audit/27 §5.2, §17.1; branch plan docs/audit/29).
--
-- One window for everything that is not selling or buying: Overview,
-- Tests (TestUI.lua), Diagnostics and Settings. Later deliveries plug into
-- it without editing this file:
--   ns.AF.RegisterSection(id, title, order, build, refresh)  a page of the window
--   ns.AF.ReplaceSection(id, title, order, build, refresh)   take over a page
--   ns.AF.AddOverviewLines(id, fn)  lines added to the Overview page
--   ns.AF.RegisterCommand(word, fn, help)  an /af word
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

-- def = { key, label, kind = "toggle" | "choice" | "number" | "readonly",
-- choices = { { value, text } } or a function returning that list, min,
-- max, step (number), help, section, level = "basic" | "advanced" (default
-- basic), scope = "character" | "account" | "scanner" | "app" (default:
-- character for ns.PER_CHARACTER keys, else account), get = function(def)
-- -> value, set = function(def, value) -> ok, why }. Without get/set the
-- value lives in ns.settings[key] (ns.DEFAULTS gives its default); with
-- them the owner of the value reads and writes it (event trace, journal,
-- the Scanner). A successful change fires SETTINGS_CHANGED with the key.
-- A readonly entry can never be set.
--
-- Reading keeps three cases apart (P1-102): a value (false is a value),
-- no value ("missing") and a getter that failed ("error"). Setting is
-- strict: a toggle takes only true or false, a number must be finite, in
-- range and on its step (never rounded or clamped), a choice must be one
-- of the choices offered now. A refused change leaves everything as it was.
Registry.KINDS = { toggle = true, choice = true, number = true, readonly = true }
Registry.LEVELS = { basic = true, advanced = true }
Registry.SCOPES = { character = true, account = true, scanner = true, app = true }

local function finite(x)
    return type(x) == "number" and x == x and x ~= math.huge and x ~= -math.huge
end
Registry.Finite = finite

function Registry.Register(def)
    if type(def) ~= "table" or type(def.key) ~= "string" or Registry.byKey[def.key] then
        return false
    end
    def.kind = def.kind or "choice"
    def.level = def.level or "basic"
    def.scope = def.scope or ((ns.PER_CHARACTER and ns.PER_CHARACTER[def.key]) and "character" or "account")
    if not (Registry.KINDS[def.kind] and Registry.LEVELS[def.level] and Registry.SCOPES[def.scope]) then
        return false
    end
    if def.kind == "number" then
        if not (finite(def.min) and finite(def.max) and def.min <= def.max) then
            return false
        end
        if def.step ~= nil and not (finite(def.step) and def.step > 0) then
            return false
        end
    end
    if (def.get ~= nil and type(def.get) ~= "function") or (def.set ~= nil and type(def.set) ~= "function") then
        return false
    end
    Registry.list[#Registry.list + 1] = def
    Registry.byKey[def.key] = def
    return true
end

-- The choices of a choice entry (a list, or what its function returns), and
-- the reason when a choices function failed.
function Registry.Choices(def)
    local c = def.choices
    if type(c) == "function" then
        local ok, list = pcall(c, def)
        if not ok then
            return {}, "The choices could not be read: " .. tostring(list)
        end
        c = list
    end
    return type(c) == "table" and c or {}
end

-- The current value: value, state, why. state is "ok" (value may be false),
-- "missing" (no value and no default) or "error" (the owner's getter failed;
-- why says how). Unknown keys are "missing".
function Registry.Get(key)
    local def = Registry.byKey[key]
    if not def then
        return nil, "missing", "Unknown setting."
    end
    local v
    if def.get then
        local ok, got = pcall(def.get, def)
        if not ok then
            return nil, "error", "Could not read it: " .. tostring(got)
        end
        v = got
    else
        v = ns.settings and ns.settings[key]
        if v == nil and ns.DEFAULTS then
            v = ns.DEFAULTS[key]
        end
    end
    if v == nil then
        return nil, "missing", "No value."
    end
    return v, "ok"
end

-- Sets a value: true, or false and a short reason for the player.
function Registry.Set(key, value)
    local def = Registry.byKey[key]
    if not def then
        return false, "Unknown setting."
    end
    if def.kind == "readonly" then
        return false, "This value is shown here only."
    elseif def.kind == "choice" then
        local choices, why = Registry.Choices(def)
        if why then
            return false, why
        end
        local ok = false
        for _, c in ipairs(choices) do
            ok = ok or (value ~= nil and c.value == value)
        end
        if not ok then
            return false, "Not one of the choices."
        end
    elseif def.kind == "toggle" then
        if type(value) ~= "boolean" then
            return false, "Must be On or Off."
        end
    elseif def.kind == "number" then
        if type(value) == "string" then
            value = tonumber(value)
        end
        if type(value) ~= "number" then
            return false, "Not a number."
        elseif not finite(value) then
            return false, "Not a usable number."
        elseif value < def.min then
            return false, "At least " .. tostring(def.min) .. "."
        elseif value > def.max then
            return false, "At most " .. tostring(def.max) .. "."
        end
        if def.step then
            local n = (value - def.min) / def.step
            if math.abs(n - math.floor(n + 0.5)) > 1e-9 then
                return false, "Must be in steps of " .. tostring(def.step) .. "."
            end
        end
    end
    if def.set then
        local ok, done, why = pcall(def.set, def, value)
        if not ok then
            return false, "Could not change it: " .. tostring(done)
        elseif done ~= true then
            return false, why or "Could not change it."
        end
        if ns.Fire then
            ns.Fire("SETTINGS_CHANGED", key)
        end
        return true
    end
    ns.SetSetting(key, value)
    return true
end

-- What the Settings page shows. A failed or missing read is never shown as
-- Off or as a choice.
function Registry.Text(def)
    local value, state, why = Registry.Get(def.key)
    if state == "error" then
        return "Unavailable"
    elseif state == "missing" then
        return "Not set"
    end
    if def.kind == "readonly" then
        return tostring(value)
    end
    if def.kind == "toggle" then
        if value == true then
            return "On"
        elseif value == false then
            return "Off"
        end
        return "Unknown (" .. tostring(value) .. ")"
    end
    for _, c in ipairs((Registry.Choices(def))) do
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

-- Replaces a section's page (report 29 §2, coordinated shell extension):
-- used by a delivery that takes over a built-in page (Diagnostics,
-- Settings). An already built page is dropped and built again when shown.
function AF.ReplaceSection(id, title, order, build, refresh)
    local old = AF.sections[id]
    if not old then
        return AF.RegisterSection(id, title, order, build, refresh)
    end
    AF.sections[id] = { id = id, title = title or old.title, order = order or old.order, build = build,
                        refresh = refresh }
    local f = AF.frame
    if f then
        if f.pages[id] then
            f.pages[id]:Hide()
            f.pages[id] = nil
        end
        if f.navButtons[id] then     -- the title may have changed
            f.navButtons[id]:SetText(AF.sections[id].title)
        end
        AF.BuildNav()
        if AF.current == id and f:IsShown() then
            AF.Show(id)
        end
    end
    return true
end

-- Lines other deliveries add to the Overview page, after the built-in
-- ones: fn() returns a list of lines. A failing provider is counted and
-- skipped, never stops the page.
AF.overviewProviders = {}
function AF.AddOverviewLines(id, fn)
    if type(id) ~= "string" or type(fn) ~= "function" or AF.overviewProviders[id] then
        return false
    end
    AF.overviewProviders[id] = fn
    AF.overviewOrder = AF.overviewOrder or {}
    AF.overviewOrder[#AF.overviewOrder + 1] = id
    return true
end

function AF.ProvidedOverviewLines()
    local out = {}
    for _, id in ipairs(AF.overviewOrder or {}) do
        local ok, lines = pcall(AF.overviewProviders[id])
        if ok and type(lines) == "table" then
            for _, line in ipairs(lines) do
                out[#out + 1] = tostring(line)
            end
        elseif not ok then
            AF.errors = (AF.errors or 0) + 1
            AF.lastError = "overview " .. id .. ": " .. tostring(lines)
        end
    end
    return out
end

-- /af words other deliveries add: AF.RegisterCommand("sync", fn, "/af sync
-- (synchronization)"). Built-in words cannot be taken.
AF.commands = {}
AF.BUILTIN_COMMANDS = { [""] = true, tests = true, test = true, ["test status"] = true, diag = true,
                        diagnostics = true, settings = true, panel = true, ["tabs short"] = true,
                        ["tabs af"] = true }
function AF.RegisterCommand(word, fn, help)
    word = type(word) == "string" and word:lower() or nil
    if not word or AF.BUILTIN_COMMANDS[word] or AF.commands[word] or type(fn) ~= "function" then
        return false
    end
    AF.commands[word] = { fn = fn, help = help }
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
    local extra = AF.ProvidedOverviewLines()
    if #extra > 0 then
        lines[#lines + 1] = " "
        for _, line in ipairs(extra) do
            lines[#lines + 1] = line
        end
    end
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
            local current, state = Registry.Get(def.key)
            local ok, why = true, nil
            if def.kind == "toggle" then
                if state == "ok" and type(current) == "boolean" then
                    ok, why = Registry.Set(def.key, not current)
                else
                    ok, why = false, "The current value could not be read; nothing was changed."
                end
            elseif def.kind == "choice" then
                local choices, at = Registry.Choices(def), 1
                for i, c in ipairs(choices) do
                    if c.value == current then
                        at = i
                    end
                end
                if #choices > 0 then
                    ok, why = Registry.Set(def.key, choices[at % #choices + 1].value)
                end
            end
            if not ok and why then
                print("|cffff6464" .. def.label .. ": " .. why .. "|r")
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
    elseif AF.commands[text] then
        AF.commands[text].fn(text)
    else
        local more = {}
        for word, c in pairs(AF.commands) do
            more[#more + 1] = c.help or ("/af " .. word)
        end
        table.sort(more)
        ns.Print("Commands: /af (the Auction Forever window), /af tests, /af test status, /af diag, /af settings,"
            .. " /af panel (show the test panel), /af tabs short|af (Sell / Buy or AF Sell / AF Buy)"
            .. (#more > 0 and (", " .. table.concat(more, ", ")) or "") .. ".")
    end
end

SLASH_AUCTIONFOREVERWINDOW1 = "/af"
SLASH_AUCTIONFOREVERWINDOW2 = "/auctionforever"
SlashCmdList.AUCTIONFOREVERWINDOW = AF.Slash

ns.On("DB_READY", function()
    DataExt.Dispatch()
    pcall(AF.RegisterOptions)
end)
