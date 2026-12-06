-- Auction Forever Scanner: window shown next to the auction house.
local _, ns = ...

local UI = {}
ns.UI = UI

local WIDTH, HEIGHT = 580, 480
local ROW_HEIGHT = 20
local COLUMN_GAP = 12
local COLUMNS = {
    { title = "Started", width = 140 },
    { title = "Took", width = 50, justify = "RIGHT" },
    { title = "Auctions", width = 70, justify = "RIGHT" },
    { title = "House", width = 80 },
    { title = "Status", width = 90 },
}

-- Scan status as shown in the list: readable word and color.
local STATUS_LOOK = {
    complete = { text = "Complete", r = 0.30, g = 0.95, b = 0.35 },
    failed = { text = "Failed", r = 1.00, g = 0.35, b = 0.35 },
    aborted = { text = "Aborted", r = 1.00, g = 0.60, b = 0.20 },
    running = { text = "Running", r = 1.00, g = 0.85, b = 0.20 },
}

-- Colors of the message box by kind (see Scanner.messageKind).
local MESSAGE_COLORS = {
    info = { 1.00, 1.00, 1.00 },
    success = { 0.45, 1.00, 0.45 },
    warning = { 1.00, 0.82, 0.25 },
    error = { 1.00, 0.50, 0.50 },
}

local frame

local function StatusLook(status)
    local look = STATUS_LOOK[status or ""]
    if look then
        return look
    end
    local text = tostring(status or "-")
    return { text = text:sub(1, 1):upper() .. text:sub(2), r = 0.75, g = 0.75, b = 0.75 }
end

-- 389723 -> "389,723"
local function FormatNumber(value)
    local text = tostring(math.floor(value or 0))
    local formatted = text:reverse():gsub("(%d%d%d)", "%1,"):reverse()
    return (formatted:gsub("^,", ""))
end

-- A flat colored rectangle (backgrounds, row stripes, lines).
local function AddFill(parent, layer, r, g, b, a)
    local texture = parent:CreateTexture(nil, layer)
    texture:SetColorTexture(r, g, b, a)
    return texture
end

local function CreateWindow()
    frame = CreateFrame("Frame", "AuctionForeverScannerFrame", UIParent, "BackdropTemplate")
    frame:SetSize(WIDTH, HEIGHT)
    frame:SetFrameStrata("HIGH")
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

    -- Nearly opaque background so the game world (names, spells) does not show
    -- through the text.
    local shade = AddFill(frame, "BACKGROUND", 0.04, 0.04, 0.06, 0.93)
    shade:SetPoint("TOPLEFT", 11, -12)
    shade:SetPoint("BOTTOMRIGHT", -12, 11)

    local close = CreateFrame("Button", nil, frame, "UIPanelCloseButton")
    close:SetPoint("TOPRIGHT", -6, -6)

    local title = frame:CreateFontString(nil, "OVERLAY", "GameFontNormalLarge")
    title:SetPoint("TOP", 0, -20)
    title:SetText("Auction Forever Scanner")

    -- House line with a button that cycles Auto / Alliance / Horde / Blackwater.
    frame.house = frame:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
    frame.house:SetPoint("TOPLEFT", 24, -54)

    local houseButton = CreateFrame("Button", nil, frame, "UIPanelButtonTemplate")
    houseButton:SetSize(120, 22)
    houseButton:SetPoint("TOPRIGHT", -24, -50)
    houseButton:SetText("Change house")
    houseButton:SetScript("OnClick", function()
        local order = { "auto", "Alliance", "Horde", "Blackwater" }
        local current = ns.db.settings.houseOverride
        local nextValue = order[1]
        for i, value in ipairs(order) do
            if value == current then
                nextValue = order[i % #order + 1]
            end
        end
        ns.db.settings.houseOverride = nextValue
        UI:Refresh()
    end)

    frame.scanButton = CreateFrame("Button", nil, frame, "UIPanelButtonTemplate")
    frame.scanButton:SetSize(220, 28)
    frame.scanButton:SetPoint("TOPLEFT", 22, -82)
    frame.scanButton:SetText("Scan all auctions")
    frame.scanButton:SetScript("OnClick", function()
        local shift = IsShiftKeyDown()
        ns.Scanner:Start(shift, shift and "Shift-click on Scan all auctions" or "a click on Scan all auctions")
    end)
    frame.scanButton:SetScript("OnEnter", function(self)
        GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
        GameTooltip:SetText("Scan all auctions")
        GameTooltip:AddLine("Downloads every auction of this house. The server sends one full scan every 15 minutes per account, shared by all your characters and by addons such as Auctionator or TSM.", 1, 1, 1, true)
        GameTooltip:AddLine("If the server does not answer yet, the addon keeps asking every minute while the auction house stays open.", 1, 1, 1, true)
        GameTooltip:AddLine("Shift-click to ignore the addon's cooldown.", 1, 1, 1, true)
        GameTooltip:Show()
    end)
    frame.scanButton:SetScript("OnLeave", GameTooltip_Hide)

    local reloadButton = CreateFrame("Button", nil, frame, "UIPanelButtonTemplate")
    reloadButton:SetSize(200, 28)
    reloadButton:SetPoint("TOPRIGHT", -22, -82)
    reloadButton:SetText("Write file (reload UI)")
    reloadButton:SetScript("OnClick", function()
        if ns.Scanner:IsBusy() then
            ns.Print("Wait until the scan finishes.")
            return
        end
        ReloadUI()
    end)
    reloadButton:SetScript("OnEnter", function(self)
        GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
        GameTooltip:SetText("Write file")
        GameTooltip:AddLine("The game writes saved data to disk only on reload, logout or exit. This reloads the interface so the desktop app can import the scans now.", 1, 1, 1, true)
        GameTooltip:Show()
    end)
    reloadButton:SetScript("OnLeave", GameTooltip_Hide)

    -- Message box: a fixed area of up to 3 wrapped lines, so a long message
    -- never runs into the cooldown line below it.
    local box = CreateFrame("Frame", nil, frame)
    box:SetPoint("TOPLEFT", 20, -120)
    box:SetPoint("TOPRIGHT", -20, -120)
    box:SetHeight(56)
    local boxFill = AddFill(box, "BACKGROUND", 1, 1, 1, 0.07)
    boxFill:SetAllPoints()
    frame.messageBar = AddFill(box, "ARTWORK", 1, 1, 1, 1)
    frame.messageBar:SetPoint("TOPLEFT")
    frame.messageBar:SetPoint("BOTTOMLEFT")
    frame.messageBar:SetWidth(3)

    frame.status = box:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
    frame.status:SetPoint("TOPLEFT", 12, -7)
    frame.status:SetPoint("BOTTOMRIGHT", -10, 7)
    frame.status:SetJustifyH("LEFT")
    frame.status:SetJustifyV("TOP")
    frame.status:SetWordWrap(true)
    if frame.status.SetMaxLines then
        frame.status:SetMaxLines(3)
    end
    frame.status:SetSpacing(2)

    frame.cooldown = frame:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
    frame.cooldown:SetPoint("TOPLEFT", 24, -186)
    frame.cooldown:SetPoint("RIGHT", -24, 0)
    frame.cooldown:SetJustifyH("LEFT")

    local historyTitle = frame:CreateFontString(nil, "OVERLAY", "GameFontNormal")
    historyTitle:SetPoint("TOPLEFT", 24, -214)
    historyTitle:SetText("Recent scans")

    local hint = frame:CreateFontString(nil, "OVERLAY", "GameFontDisableSmall")
    hint:SetPoint("TOPRIGHT", -24, -216)
    hint:SetText("Hover a row for details")

    -- Column headers with a line under them.
    local x = 26
    for _, column in ipairs(COLUMNS) do
        local header = frame:CreateFontString(nil, "OVERLAY", "GameFontNormal")
        header:SetPoint("TOPLEFT", x, -238)
        header:SetWidth(column.width)
        header:SetJustifyH(column.justify or "LEFT")
        header:SetText(column.title)
        x = x + column.width + COLUMN_GAP
    end
    local line = AddFill(frame, "ARTWORK", 1, 0.82, 0, 0.35)
    line:SetPoint("TOPLEFT", 22, -255)
    line:SetPoint("TOPRIGHT", -40, -255)
    line:SetHeight(1)

    local scroll = CreateFrame("ScrollFrame", "AuctionForeverScannerScroll", frame, "UIPanelScrollFrameTemplate")
    scroll:SetPoint("TOPLEFT", 18, -260)
    scroll:SetPoint("BOTTOMRIGHT", -38, 20)
    local content = CreateFrame("Frame", nil, scroll)
    content:SetSize(WIDTH - 60, ROW_HEIGHT)
    scroll:SetScrollChild(content)
    frame.content = content
    frame.rows = {}

    -- Updates the cooldown text once a second while the window is open.
    frame.elapsed = 0
    frame:SetScript("OnUpdate", function(self, elapsed)
        self.elapsed = self.elapsed + elapsed
        if self.elapsed >= 1 then
            self.elapsed = 0
            UI:RefreshCooldown()
        end
    end)
    frame:SetScript("OnShow", function()
        UI:Refresh()
    end)
end

local function GetRow(index)
    local row = frame.rows[index]
    if row then
        return row
    end
    row = CreateFrame("Frame", nil, frame.content)
    row:SetSize(WIDTH - 60, ROW_HEIGHT)
    row:SetPoint("TOPLEFT", 4, -(index - 1) * ROW_HEIGHT)
    -- Every other row is slightly lighter, so a line is easy to follow.
    if index % 2 == 0 then
        local stripe = AddFill(row, "BACKGROUND", 1, 1, 1, 0.05)
        stripe:SetAllPoints()
    end
    row.hover = AddFill(row, "ARTWORK", 1, 0.82, 0, 0.12)
    row.hover:SetAllPoints()
    row.hover:Hide()
    row.cells = {}
    local x = 4
    for i, column in ipairs(COLUMNS) do
        local cell = row:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
        cell:SetPoint("LEFT", x, 0)
        cell:SetWidth(column.width)
        cell:SetJustifyH(column.justify or "LEFT")
        cell:SetWordWrap(false)
        row.cells[i] = cell
        x = x + column.width + COLUMN_GAP
    end
    row:EnableMouse(true)
    row:SetScript("OnEnter", function(self)
        if not self.scan then
            return
        end
        local scan = self.scan
        self.hover:Show()
        GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
        GameTooltip:SetText((scan.house or "") .. " - " .. StatusLook(scan.status).text)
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
        if scan.missingInfoCount and scan.missingInfoCount > 0 then
            GameTooltip:AddLine(scan.missingInfoCount .. " auctions saved without full item data.", 1, 0.8, 0.2, true)
        end
        if scan.rowsDropped then
            GameTooltip:AddLine("Old scan: only the summary is kept.", 0.7, 0.7, 0.7, true)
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

function UI:RefreshCooldown()
    if not frame or not ns.db then
        return
    end
    local wait = ns.CooldownLeft()
    if ns.Scanner:IsBusy() then
        frame.cooldown:SetText("")
    elseif wait > 0 then
        frame.cooldown:SetText("Next full scan available in " .. ns.FormatDuration(wait) .. ".")
        frame.cooldown:SetTextColor(0.8, 0.8, 0.8)
    else
        frame.cooldown:SetText("A full scan is available now.")
        frame.cooldown:SetTextColor(0.45, 1, 0.45)
    end
    frame.scanButton:SetEnabled(ns.ahOpen and not ns.Scanner:IsBusy())
end

function UI:Refresh()
    if not frame or not frame:IsShown() or not ns.db then
        return
    end
    local house, source = ns.DetectHouse()
    local sourceText = source == "manual" and "set by you" or "auto"
    frame.house:SetText(string.format("House: |cffffffff%s|r (%s)", house, sourceText))
    frame.status:SetText(ns.Scanner.message)
    local color = MESSAGE_COLORS[ns.Scanner.messageKind or "info"] or MESSAGE_COLORS.info
    frame.status:SetTextColor(color[1], color[2], color[3])
    frame.messageBar:SetColorTexture(color[1], color[2], color[3], 0.9)
    self:RefreshCooldown()

    local scans = ns.db.scans
    for i, scan in ipairs(scans) do
        local row = GetRow(i)
        row.scan = scan
        row.cells[1]:SetText(ns.FormatTime(scan.startedAt))
        row.cells[2]:SetText(scan.finishedAt and ns.FormatDuration(scan.finishedAt - scan.startedAt) or "-")
        row.cells[3]:SetText(FormatNumber(scan.auctionCount))
        row.cells[4]:SetText(scan.house or "")
        local look = StatusLook(scan.status)
        row.cells[5]:SetText(look.text)
        row.cells[5]:SetTextColor(look.r, look.g, look.b)
        row:Show()
    end
    for i = #scans + 1, #frame.rows do
        frame.rows[i]:Hide()
        frame.rows[i].scan = nil
    end
    frame.content:SetHeight(math.max(ROW_HEIGHT, #scans * ROW_HEIGHT))
end

function UI:Show()
    if not frame then
        CreateWindow()
    end
    frame:ClearAllPoints()
    if AuctionHouseFrame and AuctionHouseFrame:IsShown() then
        frame:SetPoint("TOPLEFT", AuctionHouseFrame, "TOPRIGHT", 4, 0)
    else
        frame:SetPoint("CENTER")
    end
    frame:Show()
    self:Refresh()
end

function UI:Hide()
    if frame then
        frame:Hide()
    end
end

function UI:Toggle()
    if frame and frame:IsShown() then
        self:Hide()
    else
        self:Show()
    end
end
