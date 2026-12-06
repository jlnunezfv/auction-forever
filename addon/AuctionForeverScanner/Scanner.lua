-- Auction Forever Scanner: full auction house scan.
--
-- How a scan works:
-- 1. C_AuctionHouse.ReplicateItems() asks the server for every auction at
--    once. The server answers at most about once every 15 minutes, so the
--    addon keeps its own cooldown (settings.cooldownSeconds).
-- 2. REPLICATE_ITEM_LIST_UPDATE fires when the data arrives. The addon waits
--    until the number of auctions stops changing.
-- 3. The rows are read in small batches, a few milliseconds per frame, so
--    the game does not freeze on a large auction house.
-- 4. Some items are not in the game's item cache yet. The addon asks the game
--    to load them and reads those rows again for a short while.
-- 5. The scan is saved in AuctionForeverScannerDB, its rows packed in chunks
--    of ns.CHUNK_ROWS rows (see ns.PackRows). The game writes that file to
--    disk on /reload, logout or exit.
local _, ns = ...

local Scanner = {}
ns.Scanner = Scanner

-- Seconds to wait for the server to answer the full scan request.
local REQUEST_TIMEOUT = 120
-- The auction count must stay the same this long before reading starts.
local SETTLE_SECONDS = 1.5
-- Milliseconds of work per frame while reading rows.
local FRAME_BUDGET_MS = 8
-- Seconds to keep retrying rows whose item data was not loaded yet.
local MISSING_INFO_TIMEOUT = 20
local MISSING_INFO_RETRY = 1

Scanner.state = "idle" -- idle, waiting, settling, reading, resolving
Scanner.message = "Ready."
-- How the window colors the message: "info", "success", "warning" or "error".
Scanner.messageKind = "info"

local driver = CreateFrame("Frame")
driver:Hide()

local function Now()
    return GetTime()
end

local function Notify()
    if ns.UI then
        ns.UI:Refresh()
    end
end

local function SetMessage(text, kind)
    Scanner.message = text
    Scanner.messageKind = kind or "info"
    Notify()
end

function Scanner:IsBusy()
    return self.state ~= "idle"
end

function Scanner:CanStart(force)
    if self:IsBusy() then
        return false, "A scan is already running."
    end
    if not ns.ahOpen then
        return false, "Open the auction house first."
    end
    local wait = ns.CooldownLeft()
    if wait > 0 and not force then
        return false, "Next full scan available in " .. ns.FormatDuration(wait) .. "."
    end
    return true
end

function Scanner:Start(force)
    local ok, reason = self:CanStart(force)
    if not ok then
        ns.Print(reason)
        SetMessage(reason, "warning")
        return false
    end

    local house, houseSource = ns.DetectHouse()
    local startedAt = time()
    self.scan = {
        id = string.format("%d-%s", startedAt, house),
        status = "running",
        addonVersion = ns.VERSION,
        region = ns.RegionCode(),
        realm = ns.Readable(GetRealmName()) or "",
        character = ns.Readable(UnitName("player")) or "",
        playerFaction = ns.Readable(UnitFactionGroup("player")) or "",
        house = house,
        houseSource = houseSource,
        startedAt = startedAt,
        auctionCount = 0,
        missingInfoCount = 0,
    }
    self.rows = {}
    self.missing = {}
    self.requestedAt = Now()
    self.state = "waiting"

    ns.db.lastRequestAt = startedAt
    ns.eventFrame:RegisterEvent("REPLICATE_ITEM_LIST_UPDATE")
    C_AuctionHouse.ReplicateItems()

    driver:Show()
    ns.Print(string.format("Scan started for the %s auction house (%s). Waiting for the server...",
        house, ns.FormatTime(startedAt)))
    SetMessage("Waiting for the server to send all auctions...")
    return true
end

function Scanner:OnReplicateListUpdate()
    if self.state == "waiting" then
        self.state = "settling"
        self.lastCount = C_AuctionHouse.GetNumReplicateItems()
        self.countChangedAt = Now()
        SetMessage("Receiving auctions...")
    end
end

function Scanner:OnAuctionHouseClosed()
    if self:IsBusy() then
        -- The full scan data is gone once the auction house closes.
        self:Finish("aborted", "The auction house was closed during the scan.")
    end
end

-- Builds the row string for auction index i. Returns the row and whether the
-- game had all the item data.
local function ReadRow(index)
    local _, _, count, quality, _, level, _, minBid, minIncrement, buyout, bidAmount,
        _, _, owner, ownerFullName, saleStatus, itemID, hasAllInfo = C_AuctionHouse.GetReplicateItemInfo(index)
    if not itemID then
        return nil, false
    end
    local link = ns.Readable(C_AuctionHouse.GetReplicateItemLink(index))
    local itemString = link and link:match("|H([^|]+)|h") or ("item:" .. itemID)
    local timeLeft = C_AuctionHouse.GetReplicateItemTimeLeft(index)
    local seller = ns.Readable(ownerFullName) or ns.Readable(owner) or ""
    seller = seller:gsub(";", "")
    local row = table.concat({
        itemID,
        itemString,
        count or 0,
        minBid or 0,
        minIncrement or 0,
        buyout or 0,
        bidAmount or 0,
        timeLeft or "",
        quality or "",
        level or "",
        seller,
        saleStatus or 0,
    }, ";")
    return row, (hasAllInfo and link ~= nil) and true or false, itemID
end

function Scanner:ReadBatch()
    local deadline = debugprofilestop() + FRAME_BUDGET_MS
    local total = self.total
    while self.nextIndex < total do
        -- The game numbers replicate rows from 0.
        local index = self.nextIndex
        local row, complete, itemID = ReadRow(index)
        if row then
            self.rows[index + 1] = row
            if not complete then
                self.missing[#self.missing + 1] = index
                if itemID and C_Item and C_Item.RequestLoadItemDataByID then
                    C_Item.RequestLoadItemDataByID(itemID)
                end
            end
        end
        self.nextIndex = index + 1
        if debugprofilestop() > deadline then
            break
        end
    end
    SetMessage(string.format("Reading auctions: %d / %d", self.nextIndex, total))
    -- Progress in the chat window every 10%.
    local percent = total > 0 and math.floor(self.nextIndex * 100 / total) or 100
    if percent >= self.nextProgressPercent and percent < 100 then
        ns.Print(string.format("Scan progress: %d%% (%d / %d auctions)", percent, self.nextIndex, total))
        self.nextProgressPercent = (math.floor(percent / 10) + 1) * 10
    end
    if self.nextIndex >= total then
        if #self.missing > 0 then
            self.state = "resolving"
            self.resolveUntil = Now() + MISSING_INFO_TIMEOUT
            self.nextRetry = Now() + MISSING_INFO_RETRY
            local text = string.format("Loading item data for %d auctions...", #self.missing)
            ns.Print(text)
            SetMessage(text)
        else
            self:Finish("complete")
        end
    end
end

function Scanner:RetryMissing()
    local stillMissing = {}
    for _, index in ipairs(self.missing) do
        local row, complete = ReadRow(index)
        if row then
            self.rows[index + 1] = row
        end
        if not complete then
            stillMissing[#stillMissing + 1] = index
        end
    end
    self.missing = stillMissing
    if #stillMissing == 0 or Now() >= self.resolveUntil then
        self:Finish("complete")
    else
        self.nextRetry = Now() + MISSING_INFO_RETRY
        SetMessage(string.format("Loading item data for %d auctions...", #stillMissing))
    end
end

function Scanner:OnUpdate()
    if self.state == "waiting" then
        if Now() - self.requestedAt > REQUEST_TIMEOUT then
            self:Finish("failed", "The server sent no data. It allows one full scan about every 15 minutes; try again later.")
        end
    elseif self.state == "settling" then
        local count = C_AuctionHouse.GetNumReplicateItems()
        if count ~= self.lastCount then
            self.lastCount = count
            self.countChangedAt = Now()
        elseif Now() - self.countChangedAt >= SETTLE_SECONDS then
            self.total = count
            self.nextIndex = 0
            self.nextProgressPercent = 10
            self.state = "reading"
            ns.Print(string.format("Received %d auctions from the server. Reading them...", count))
        end
    elseif self.state == "reading" then
        self:ReadBatch()
    elseif self.state == "resolving" then
        if Now() >= self.nextRetry then
            self:RetryMissing()
        end
    end
end

driver:SetScript("OnUpdate", function()
    Scanner:OnUpdate()
end)

function Scanner:Finish(status, reason)
    local scan = self.scan
    driver:Hide()
    ns.eventFrame:UnregisterEvent("REPLICATE_ITEM_LIST_UPDATE")
    self.state = "idle"

    -- Remove holes (rows the game could not read at all).
    local rows = {}
    local maxIndex = self.total or 0
    for i = 1, maxIndex do
        if self.rows[i] then
            rows[#rows + 1] = self.rows[i]
        end
    end

    scan.status = status
    scan.reason = reason
    scan.finishedAt = time()
    scan.auctionCount = #rows
    scan.missingInfoCount = #self.missing
    if status == "complete" then
        scan.auctionChunks = ns.PackRows(rows)
    end
    self.scan, self.rows, self.missing, self.total = nil, nil, nil, nil

    self:Store(scan)

    if status == "complete" then
        local text = string.format("Scan complete: %d auctions in %s (%s - %s). Type /reload (or log out) now: the game writes the scan to disk only then, and the Auction Forever app sees it a few minutes later.",
            scan.auctionCount, ns.FormatDuration(scan.finishedAt - scan.startedAt),
            ns.FormatTime(scan.startedAt), ns.FormatTime(scan.finishedAt))
        ns.Print(text)
        SetMessage(text, "success")
    else
        ns.Print("Scan " .. status .. ": " .. (reason or ""))
        SetMessage("Scan " .. status .. ": " .. (reason or ""), "error")
    end
end

-- Adds a scan at the top of the history and trims old data.
function Scanner:Store(scan)
    local scans = ns.db.scans
    table.insert(scans, 1, scan)
    local settings = ns.db.settings
    local full = 0
    for i = 1, #scans do
        if scans[i].auctionChunks then
            full = full + 1
            if full > settings.keepFullScans then
                scans[i].auctionChunks = nil
                scans[i].rowsDropped = true
            end
        end
    end
    while #scans > settings.keepHistory do
        table.remove(scans)
    end
end
