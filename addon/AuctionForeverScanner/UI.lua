-- Auction Forever Scanner: window shown next to the auction house (10G.2-F3).
--
-- Compact by default: one status line (mark, word, sentence), one line of
-- detail, a progress bar while the progress is known, and the one useful
-- action. Expanded: the recent scans with what the app has of each, and the
-- /afs diag details. Everything shown comes from ns.Status:Model(), the
-- same data Price Broker's strip shows (AuctionForeverScanner_API.StripLine).
-- With Price Broker installed this window is not opened automatically.
local _, ns = ...

local UI = {}
ns.UI = UI

local Style = ns.Style

local COMPACT_WIDTH, WIDE_WIDTH = 340, 580
local COMPACT_HEIGHT, EXPANDED_HEIGHT = 186, 526
local PAD = 16
local INDENT = 34 -- text column, right of the status dot
local ROW_HEIGHT = Style.size.row
local VISIBLE_ROWS = 8
local COLUMN_GAP = 8
local COLUMNS = {
    { title = "Started", width = 100 },
    { title = "House", width = 74 },
    { title = "Auctions", width = 66, justify = "RIGHT" },
    { title = "Result", width = 120 },
    { title = "App", width = 140 },
}

-- What the App column says for each sync state, and its Style kind.
local SYNC_SHORT = {
    memory = { "warning", "Not sent" },
    saved = { "pending", "Waiting" },
    imported = { "ok", "Imported" },
    none = { "disabled", "Nothing to import" },
    unknown = { "unknown", "Unknown" },
    dropped = { "error", "Rows dropped" },
}

local frame
local copyBox

local function AddFill(parent, layer, name, alpha)
    local texture = parent:CreateTexture(nil, layer)
    local r, g, b = Style.RGB(name)
    texture:SetColorTexture(r, g, b, alpha or 1)
    return texture
end

local function Text(parent, font, x, y, width)
    local fs = parent:CreateFontString(nil, "OVERLAY", font)
    fs:SetPoint("TOPLEFT", x, y)
    if width then
        fs:SetWidth(width)
    end
    fs:SetJustifyH("LEFT")
    fs:SetJustifyV("TOP")
    return fs
end

local function Button(parent, width, onClick)
    local button = CreateFrame("Button", nil, parent, "UIPanelButtonTemplate")
    button:SetSize(width, Style.size.button)
    button:SetScript("OnClick", onClick)
    button:SetScript("OnEnter", function(self)
        if self.tip then
            GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
            GameTooltip:SetText(self:GetText() or "")
            GameTooltip:AddLine(self.tip, 1, 1, 1, true)
            GameTooltip:Show()
        end
    end)
    button:SetScript("OnLeave", GameTooltip_Hide)
    return button
end

local function Expanded()
    return ns.db and ns.db.ui and ns.db.ui.expanded == true
end

-- Day and time of a scan: "14:02" today, else "12-15 21:30".
local function When(timestamp, now)
    if not timestamp or timestamp == 0 then
        return "-"
    end
    if date("%Y-%m-%d", timestamp) == date("%Y-%m-%d", now or time()) then
        return date("%H:%M", timestamp)
    end
    return date("%m-%d %H:%M", timestamp)
end

local function RunAction(action)
    if action and action.enabled ~= false then
        local ok, message = ns.Status:Run(action.id, "a click on " .. (action.label or "the Scanner window"))
        if not ok and message then
            ns.Print(message)
        end
    end
    UI:Refresh()
end

-- Copy report: a box with every diagnostic line, selected for Ctrl+C
-- (addons cannot write the clipboard).
local function ShowCopyBox()
    if not copyBox then
        local box = CreateFrame("Frame", nil, frame, "BackdropTemplate")
        box:SetPoint("TOPLEFT", 12, -40)
        box:SetPoint("BOTTOMRIGHT", -12, 12)
        box:SetFrameLevel((frame:GetFrameLevel() or 1) + 10)
        local fill = AddFill(box, "BACKGROUND", "bg", 0.98)
        fill:SetAllPoints()
        local hint = Text(box, Style.font.muted, 10, -8)
        hint:SetText("Ctrl+C copies the selected text. Esc or Close hides this box.")
        local edit = CreateFrame("EditBox", nil, box)
        edit:SetMultiLine(true)
        edit:SetFontObject(Style.font.small)
        edit:SetPoint("TOPLEFT", 10, -26)
        edit:SetPoint("BOTTOMRIGHT", -10, 36)
        edit:SetAutoFocus(false)
        edit:SetScript("OnEscapePressed", function() box:Hide() end)
        local close = Button(box, 80, function() box:Hide() end)
        close:SetPoint("BOTTOMRIGHT", -10, 8)
        close:SetText("Close")
        box.edit = edit
        copyBox = box
        frame.copyBox = box
    end
    local lines = { ns.TITLE .. " v" .. ns.VERSION }
    for _, line in ipairs(ns.DiagLines()) do
        lines[#lines + 1] = line
    end
    copyBox:Show()
    copyBox.edit:SetText(table.concat(lines, "\n"))
    copyBox.edit:HighlightText()
    copyBox.edit:SetFocus()
end

local function CreateWindow()
    frame = CreateFrame("Frame", "AuctionForeverScannerFrame", UIParent, "BackdropTemplate")
    frame:SetSize(COMPACT_WIDTH, COMPACT_HEIGHT)
    frame:SetFrameStrata("HIGH")
    frame:SetClampedToScreen(true)
    frame:SetBackdrop({
        bgFile = "Interface\\DialogFrame\\UI-DialogBox-Background",
        edgeFile = "Interface\\DialogFrame\\UI-DialogBox-Border",
        tile = true, tileSize = 32, edgeSize = 32,
        insets = { left = 11, right = 12, top = 12, bottom = 11 },
    })
    frame:SetMovable(true)
    frame:EnableMouse(true)
    frame:RegisterForDrag("LeftButton")
    frame:SetScript("OnDragStart", frame.StartMoving)
    frame:SetScript("OnDragStop", frame.StopMovingOrSizing)
    frame:Hide()
    tinsert(UISpecialFrames, "AuctionForeverScannerFrame")

    -- Nearly opaque background so the game world does not show through.
    local shade = AddFill(frame, "BACKGROUND", "bg", 0.95)
    shade:SetPoint("TOPLEFT", 11, -12)
    shade:SetPoint("BOTTOMRIGHT", -12, 11)

    -- Title bar: title, house, expand, close.
    local close = CreateFrame("Button", nil, frame, "UIPanelCloseButton")
    close:SetPoint("TOPRIGHT", -6, -6)
    frame.title = Text(frame, Style.font.heading, PAD, -18)
    frame.title:SetText("AF Scanner")
    frame.expand = Button(frame, 26, function()
        ns.db.ui.expanded = not Expanded()
        UI:Layout()
        UI:Refresh()
    end)
    frame.expand:SetPoint("TOPRIGHT", -34, -13)
    frame.expand.tip = "Recent scans and details."
    frame.house = frame:CreateFontString(nil, "OVERLAY", Style.font.small)
    frame.house:SetPoint("RIGHT", frame.expand, "LEFT", -8, 0)
    frame.house:SetJustifyH("RIGHT")

    -- Status: dot, line, detail, progress, actions.
    frame.dot = frame:CreateTexture(nil, "ARTWORK")
    frame.dot:SetSize(12, 12)
    frame.dot:SetPoint("TOPLEFT", PAD + 2, -44)
    frame.status = Text(frame, Style.font.body, INDENT, -42)
    frame.status:SetWordWrap(true)
    if frame.status.SetMaxLines then
        frame.status:SetMaxLines(2)
    end
    frame.detail = Text(frame, Style.font.muted, INDENT, -74)
    frame.detail:SetWordWrap(true)
    if frame.detail.SetMaxLines then
        frame.detail:SetMaxLines(4)
    end
    frame.detail:SetSpacing(1)

    frame.barBack = AddFill(frame, "ARTWORK", "raised", 1)
    frame.barBack:SetPoint("TOPLEFT", INDENT, -128)
    frame.barBack:SetHeight(6)
    frame.barFill = AddFill(frame, "OVERLAY", "info", 1)
    frame.barFill:SetPoint("TOPLEFT", frame.barBack, "TOPLEFT")
    frame.barFill:SetHeight(6)

    frame.primary = Button(frame, 150, function(self) RunAction(self.action) end)
    frame.primary:SetPoint("TOPLEFT", INDENT, -140)
    frame.secondary = Button(frame, 130, function(self) RunAction(self.action) end)
    frame.secondary:SetPoint("LEFT", frame.primary, "RIGHT", Style.space.s, 0)
    frame.actionHint = frame:CreateFontString(nil, "OVERLAY", Style.font.muted)
    frame.actionHint:SetPoint("LEFT", frame.primary, "RIGHT", Style.space.m, 0)

    -- Expanded part: recent scans and details.
    local more = CreateFrame("Frame", nil, frame)
    more:SetPoint("TOPLEFT", 12, -172)
    more:SetPoint("BOTTOMRIGHT", -12, 12)
    frame.more = more

    local scansTitle = Text(more, Style.font.label, 4, -4)
    scansTitle:SetText("RECENT SCANS")
    local x = 6
    for _, column in ipairs(COLUMNS) do
        local header = Text(more, Style.font.label, x, -22, column.width)
        header:SetJustifyH(column.justify or "LEFT")
        header:SetText(column.title)
        x = x + column.width + COLUMN_GAP
    end
    local line = AddFill(more, "ARTWORK", "edge", 0.8)
    line:SetPoint("TOPLEFT", 2, -37)
    line:SetPoint("TOPRIGHT", -24, -37)
    line:SetHeight(1)

    local scroll = CreateFrame("ScrollFrame", "AuctionForeverScannerScroll", more, "UIPanelScrollFrameTemplate")
    scroll:SetPoint("TOPLEFT", 2, -40)
    scroll:SetPoint("TOPRIGHT", -24, -40)
    scroll:SetHeight(ROW_HEIGHT * VISIBLE_ROWS)
    local content = CreateFrame("Frame", nil, scroll)
    content:SetSize(WIDE_WIDTH - 60, ROW_HEIGHT)
    scroll:SetScrollChild(content)
    frame.content = content
    frame.rows = {}

    local detailsY = -46 - ROW_HEIGHT * VISIBLE_ROWS
    local detailsTitle = Text(more, Style.font.label, 4, detailsY)
    detailsTitle:SetText("DETAILS  |cff" .. Style.hex.muted .. "read only, asks the server nothing|r")
    frame.copy = Button(more, 100, ShowCopyBox)
    frame.copy:SetPoint("TOPRIGHT", -4, detailsY + 4)
    frame.copy:SetText("Copy report")
    frame.copy.tip = "Shows every detail in a box to select and copy (Ctrl+C)."
    frame.houseButton = Button(more, 150, function()
        AuctionForeverScanner_API.CycleHouse()
    end)
    frame.houseButton:SetPoint("RIGHT", frame.copy, "LEFT", -Style.space.s, 0)
    frame.houseButton.tip = "Auto finds the house from the auctioneer. A fixed house labels every later scan with it. Click to change: Auto, Alliance, Horde, Neutral (Blackwater)."
    frame.details = Text(more, Style.font.small, 6, detailsY - 22, WIDE_WIDTH - 50)
    frame.details:SetWordWrap(true)
    frame.details:SetSpacing(2)

    -- Refreshes once a second while the window is open (cooldown, progress).
    frame.elapsed = 0
    frame:SetScript("OnUpdate", function(self, elapsed)
        self.elapsed = self.elapsed + (elapsed or 0)
        if self.elapsed >= 1 then
            self.elapsed = 0
            UI:Refresh()
        end
    end)
    frame:SetScript("OnShow", function()
        UI:Layout()
        UI:Refresh()
    end)
end

local function GetRow(index)
    local row = frame.rows[index]
    if row then
        return row
    end
    row = CreateFrame("Frame", nil, frame.content)
    row:SetSize(WIDE_WIDTH - 60, ROW_HEIGHT)
    row:SetPoint("TOPLEFT", 4, -(index - 1) * ROW_HEIGHT)
    if index % 2 == 0 then
        local stripe = AddFill(row, "BACKGROUND", "text", 0.05)
        stripe:SetAllPoints()
    end
    row.hover = AddFill(row, "ARTWORK", "gold", 0.12)
    row.hover:SetAllPoints()
    row.hover:Hide()
    row.cells = {}
    local x = 2
    for i, column in ipairs(COLUMNS) do
        local cell = row:CreateFontString(nil, "OVERLAY", Style.font.small)
        cell:SetPoint("LEFT", x, 0)
        cell:SetWidth(column.width)
        cell:SetJustifyH(column.justify or "LEFT")
        cell:SetWordWrap(false)
        row.cells[i] = cell
        x = x + column.width + COLUMN_GAP
    end
    row:EnableMouse(true)
    row:SetScript("OnEnter", function(self)
        local scan = self.scan
        if not scan then
            return
        end
        self.hover:Show()
        local _, word = ns.Status:Result(scan)
        GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
        GameTooltip:SetText((scan.house or "") .. " - " .. word)
        GameTooltip:AddLine("Character: " .. (scan.character or "") .. " (" .. (scan.realm or "") .. ")", 1, 1, 1)
        GameTooltip:AddLine("Started: " .. ns.FormatTime(scan.startedAt), 1, 1, 1)
        if scan.trigger then
            GameTooltip:AddLine("Started by: " .. scan.trigger, 1, 1, 1, true)
        end
        if scan.dataSource == "other addon" then
            GameTooltip:AddLine("Data: full scan received by another addon.", 1, 1, 1, true)
        end
        GameTooltip:AddLine("Finished: " .. ns.FormatTime(scan.finishedAt), 1, 1, 1)
        GameTooltip:AddLine("Duration: " .. ns.FormatDuration((scan.finishedAt or scan.startedAt) - scan.startedAt), 1, 1, 1)
        if scan.expected then
            GameTooltip:AddLine(string.format("Expected %s, saved %s, unreadable %s, without item data %s.",
                ns.Status.Number(scan.expected), ns.Status.Number(scan.auctionCount), ns.Status.Number(scan.holes),
                ns.Status.Number(scan.missingInfoCount)), 1, 1, 1, true)
        end
        GameTooltip:AddLine("In game: " .. ns.Status:Local(scan), 1, 1, 1, true)
        GameTooltip:AddLine("App: " .. (ns.Status:SyncText(scan)), 1, 1, 1, true)
        if scan.rowsDropped or scan.rowsImported then
            GameTooltip:AddLine("Only the summary is kept in the game file.", 0.7, 0.7, 0.7, true)
        end
        if scan.reason then
            GameTooltip:AddLine(scan.reason, 1, 0.4, 0.4, true)
        end
        GameTooltip:Show()
    end)
    row:SetScript("OnLeave", function(self)
        self.hover:Hide()
        GameTooltip_Hide()
    end)
    frame.rows[index] = row
    return row
end

-- Size and visible parts for compact or expanded.
function UI:Layout()
    if not frame then
        return
    end
    local expanded = Expanded()
    local width = expanded and WIDE_WIDTH or COMPACT_WIDTH
    frame:SetSize(width, expanded and EXPANDED_HEIGHT or COMPACT_HEIGHT)
    frame.status:SetWidth(width - INDENT - PAD)
    frame.detail:SetWidth(width - INDENT - PAD)
    frame.barBack:SetWidth(width - INDENT - PAD)
    if expanded then
        frame.more:Show()
    else
        frame.more:Hide()
    end
    frame.expand:SetText(expanded and "-" or "+")
    frame.expand.tip = expanded and "Back to the compact view." or "Recent scans and details."
end

local function SetAction(button, action)
    button.action = action
    if not action then
        button:Hide()
        return
    end
    button:Show()
    button:SetText(action.label)
    button:SetEnabled(action.enabled ~= false)
    button.tip = action.tip
end

function UI:RefreshHistory(now)
    local scans = ns.db.scans
    for i, scan in ipairs(scans) do
        local row = GetRow(i)
        row.scan = scan
        row.cells[1]:SetText(When(scan.startedAt, now))
        row.cells[2]:SetText(scan.house == "Blackwater" and "Neutral" or (scan.house or ""))
        row.cells[3]:SetText(ns.Status.Number(scan.auctionCount))
        local kind, word = ns.Status:Result(scan)
        row.cells[4]:SetText(Style.StatusText(kind, word))
        local short = SYNC_SHORT[ns.Status:Sync(scan, now)] or SYNC_SHORT.unknown
        row.cells[5]:SetText(Style.StatusText(short[1], short[2]))
        row:Show()
    end
    for i = #scans + 1, #frame.rows do
        frame.rows[i]:Hide()
        frame.rows[i].scan = nil
    end
    frame.content:SetHeight(math.max(ROW_HEIGHT, #scans * ROW_HEIGHT))
    frame.details:SetText(table.concat(ns.DiagLines(), "\n"))
    local house = ns.db.settings.houseOverride
    frame.houseButton:SetText("House: " .. (house == "auto" and "Auto" or house == "Blackwater" and "Neutral" or house))
end

function UI:Refresh()
    if not frame or not frame:IsShown() or not ns.db then
        return
    end
    local now = time()
    local m = ns.Status:Model(now)
    local style = Style.status[m.kind] or Style.status.unknown
    frame.dot:SetTexture(style.dot)
    frame.status:SetText(Style.StatusText(m.kind, m.word) .. (m.text ~= "" and (" · " .. m.text) or ""))
    frame.detail:SetText(m.detail or "")

    -- Progress bar only while the progress is known.
    if m.progress then
        frame.barBack:Show()
        frame.barFill:Show()
        frame.barFill:SetWidth(math.max(1, (frame:GetWidth() or COMPACT_WIDTH) - INDENT - PAD) * math.min(1, m.progress))
    else
        frame.barBack:Hide()
        frame.barFill:Hide()
    end

    SetAction(frame.primary, m.action)
    SetAction(frame.secondary, m.secondary)
    -- A disabled scan button says why next to it (also in its tooltip).
    if m.action and m.action.id == "scan" and m.action.enabled == false and not m.secondary and ns.ahOpen then
        frame.actionHint:SetText("/afs scan force: ask anyway")
    elseif m.action and m.action.id == "send" and not m.secondary then
        frame.actionHint:SetText("reloads the interface")
    else
        frame.actionHint:SetText("")
    end

    -- House chip: plain when Auto, a warning when set by hand.
    local house, source = ns.DetectHouse()
    local name = house == "Blackwater" and "Neutral" or house
    if source == "manual" then
        frame.house:SetText(Style.Wrap("warning", "[!] " .. name .. " · set by you"))
    else
        frame.house:SetText(Style.Wrap("muted", name))
    end

    if Expanded() then
        self:RefreshHistory(now)
    end
end

-- Shows the window; expanded = true opens the history and details.
function UI:Show(expanded)
    if not frame then
        CreateWindow()
    end
    if expanded ~= nil and ns.db then
        ns.db.ui.expanded = expanded and true or false
    end
    frame:ClearAllPoints()
    if AuctionHouseFrame and AuctionHouseFrame:IsShown() then
        frame:SetPoint("TOPLEFT", AuctionHouseFrame, "TOPRIGHT", 4, 0)
    else
        frame:SetPoint("CENTER")
    end
    frame:Show()
    self:Layout()
    self:Refresh()
end

function UI:Hide()
    if frame then
        frame:Hide()
    end
end

function UI:IsShown()
    return frame ~= nil and frame:IsShown()
end

function UI:Toggle()
    if frame and frame:IsShown() then
        self:Hide()
    else
        self:Show()
    end
end

-- For tests: the window's frame (nil until first shown).
function UI:Frame()
    return frame
end
