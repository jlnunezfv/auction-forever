-- Auction Forever Scanner: window shown next to the auction house.
local _, ns = ...

local UI = {}
ns.UI = UI

local WIDTH, HEIGHT = 460, 420
local ROW_HEIGHT = 16
local COLUMNS = {
    { title = "Started", width = 120 },
    { title = "Finished", width = 120 },
    { title = "Auctions", width = 60, justify = "RIGHT" },
    { title = "House", width = 70 },
    { title = "Status", width = 60 },
}

local frame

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

    local close = CreateFrame("Button", nil, frame, "UIPanelCloseButton")
    close:SetPoint("TOPRIGHT", -6, -6)

    local title = frame:CreateFontString(nil, "OVERLAY", "GameFontNormalLarge")
    title:SetPoint("TOP", 0, -18)
    title:SetText("Auction Forever Scanner")

    -- House line with a button that cycles Auto / Alliance / Horde / Blackwater.
    frame.house = frame:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
    frame.house:SetPoint("TOPLEFT", 22, -48)

    local houseButton = CreateFrame("Button", nil, frame, "UIPanelButtonTemplate")
    houseButton:SetSize(110, 22)
    houseButton:SetPoint("TOPRIGHT", -22, -44)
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
    frame.scanButton:SetSize(200, 26)
    frame.scanButton:SetPoint("TOPLEFT", 20, -74)
    frame.scanButton:SetText("Scan all auctions")
    frame.scanButton:SetScript("OnClick", function()
        ns.Scanner:Start(IsShiftKeyDown())
    end)
    frame.scanButton:SetScript("OnEnter", function(self)
        GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
        GameTooltip:SetText("Scan all auctions")
        GameTooltip:AddLine("Downloads every auction of this house. The server allows one full scan about every 15 minutes.", 1, 1, 1, true)
        GameTooltip:AddLine("Shift-click to ignore the addon's cooldown.", 1, 1, 1, true)
        GameTooltip:Show()
    end)
    frame.scanButton:SetScript("OnLeave", GameTooltip_Hide)

    local reloadButton = CreateFrame("Button", nil, frame, "UIPanelButtonTemplate")
    reloadButton:SetSize(170, 26)
    reloadButton:SetPoint("TOPRIGHT", -20, -74)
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

    frame.status = frame:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
    frame.status:SetPoint("TOPLEFT", 22, -108)
    frame.status:SetPoint("RIGHT", -22, 0)
    frame.status:SetJustifyH("LEFT")

    frame.cooldown = frame:CreateFontString(nil, "OVERLAY", "GameFontDisableSmall")
    frame.cooldown:SetPoint("TOPLEFT", 22, -124)

    local historyTitle = frame:CreateFontString(nil, "OVERLAY", "GameFontNormal")
    historyTitle:SetPoint("TOPLEFT", 22, -146)
    historyTitle:SetText("Recent scans")

    -- Column headers.
    local x = 22
    for _, column in ipairs(COLUMNS) do
        local header = frame:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
        header:SetPoint("TOPLEFT", x, -166)
        header:SetWidth(column.width)
        header:SetJustifyH(column.justify or "LEFT")
        header:SetText(column.title)
        x = x + column.width + 6
    end

    local scroll = CreateFrame("ScrollFrame", "AuctionForeverScannerScroll", frame, "UIPanelScrollFrameTemplate")
    scroll:SetPoint("TOPLEFT", 18, -182)
    scroll:SetPoint("BOTTOMRIGHT", -36, 18)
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
    row.cells = {}
    local x = 0
    for i, column in ipairs(COLUMNS) do
        local cell = row:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
        cell:SetPoint("LEFT", x, 0)
        cell:SetWidth(column.width)
        cell:SetJustifyH(column.justify or "LEFT")
        row.cells[i] = cell
        x = x + column.width + 6
    end
    row:EnableMouse(true)
    row:SetScript("OnEnter", function(self)
        if not self.scan then
            return
        end
        local scan = self.scan
        GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
        GameTooltip:SetText(scan.house .. " - " .. scan.status)
        GameTooltip:AddLine("Character: " .. (scan.character or "") .. " (" .. (scan.realm or "") .. ")", 1, 1, 1)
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
    row:SetScript("OnLeave", GameTooltip_Hide)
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
    else
        frame.cooldown:SetText("A full scan is available now.")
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
    self:RefreshCooldown()

    local scans = ns.db.scans
    for i, scan in ipairs(scans) do
        local row = GetRow(i)
        row.scan = scan
        row.cells[1]:SetText(ns.FormatTime(scan.startedAt))
        row.cells[2]:SetText(ns.FormatTime(scan.finishedAt))
        row.cells[3]:SetText(tostring(scan.auctionCount or 0))
        row.cells[4]:SetText(scan.house or "")
        row.cells[5]:SetText(scan.status or "")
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
