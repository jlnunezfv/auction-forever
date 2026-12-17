-- Auction Forever Scanner: full auction house scan.
--
-- How a scan works:
-- 1. C_AuctionHouse.ReplicateItems() asks the server for every auction at
--    once. The server sends a full scan at most once every 15 minutes per
--    account, shared by all characters and by other addons (Auctionator,
--    TSM...). A throttled request is ignored, so the addon asks again every
--    settings.retrySeconds until settings.maxWaitSeconds.
--    If another addon received a full scan a few minutes ago (auction house
--    still open), that data is saved directly without a new request.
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

-- What the running scan is doing, for the status line (reads only).
-- phase: idle, waiting, settling, reading or resolving.
function Scanner:Progress()
    local info = { phase = self.state }
    if self.state == "waiting" then
        info.waited = Now() - (self.requestedAt or Now())
        info.asks = self.askCount or 0
    elseif self.state == "settling" then
        info.count = self.lastCount or 0
    elseif self.state == "reading" then
        info.read = self.nextIndex or 0
        info.total = self.total or 0
        info.fraction = info.total > 0 and info.read / info.total or 0
        -- Time left from the reading speed so far, once there is enough of it.
        local elapsed = Now() - (self.readStartedAt or Now())
        if info.total > 0 and info.read >= info.total / 100 and elapsed > 0 then
            info.secondsLeft = elapsed / info.read * (info.total - info.read)
        end
    elseif self.state == "resolving" then
        info.missing = self.missing and #self.missing or 0
        info.fraction = 1
    end
    if self.scan then
        info.reuse = self.scan.dataSource == "other addon"
    end
    return info
end

function Scanner:IsBusy()
    return self.state ~= "idle"
end

-- Full scan data already in the game that no scan of this addon has read:
-- another addon (Auctionator, TSM...) received it while the auction house is
-- open, a short while ago. Saving it costs no request to the server.
function Scanner:ReusableData()
    local at = self.replicateAt
    if not ns.ahOpen or not at or at <= (self.consumedAt or 0) then
        return nil
    end
    if time() - at > ns.db.settings.reuseSeconds then
        return nil
    end
    if C_AuctionHouse.GetNumReplicateItems() <= 0 then
        return nil
    end
    return at
end

function Scanner:CanStart(force)
    if self:IsBusy() then
        return false, "A scan is already running."
    end
    if not ns.ahOpen then
        return false, "Open the auction house first."
    end
    if self:ReusableData() then
        return true
    end
    local wait = ns.CooldownLeft()
    if wait > 0 and not force then
        local text = "Next full scan available in " .. ns.FormatDuration(wait) .. "."
        if ns.db.lastReplicateBy == "other" then
            text = text .. " Another addon (Auctionator, TSM...) got a full scan at "
                .. ns.FormatTime(ns.db.lastReplicateAt) .. "; the server sends one per account every 15 minutes."
        end
        return false, text
    end
    return true
end

-- trigger: what started the scan, saved with it and shown in the chat, so a
-- scan nobody remembers starting can be traced.
function Scanner:Start(force, trigger)
    local ok, reason = self:CanStart(force)
    if not ok then
        ns.Print(reason)
        SetMessage(reason, "warning")
        return false
    end

    local house, houseSource = ns.DetectHouse()
    local reuseAt = self:ReusableData()
    local startedAt = reuseAt or time()
    local by = trigger and (" by " .. trigger) or ""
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
        trigger = trigger,
        dataSource = reuseAt and "other addon" or "request",
        auctionCount = 0,
        missingInfoCount = 0,
    }
    self.rows = {}
    self.missing = {}
    -- A new scan replaces the result of the previous one on the status line.
    ns.lastResult = nil
    driver:Show()

    if reuseAt then
        -- The data is already here: read it like a normal answer.
        self.state = "settling"
        self.lastCount = C_AuctionHouse.GetNumReplicateItems()
        self.countChangedAt = Now()
        ns.Print(string.format("Scan started%s for the %s auction house: saving the full scan another addon received at %s (no new request to the server).",
            by, house, ns.FormatTime(reuseAt)))
        SetMessage("Saving the full scan another addon received...")
        return true
    end

    self.requestedAt = Now()
    self.lastAskAt = Now()
    self.askCount = 1
    self.baseCount = C_AuctionHouse.GetNumReplicateItems()
    self.state = "waiting"
    ns.db.lastRequestAt = startedAt
    C_AuctionHouse.ReplicateItems()

    ns.Print(string.format("Scan started%s for the %s auction house (%s). Waiting for the server...",
        by, house, ns.FormatTime(startedAt)))
    SetMessage("Waiting for the server to send all auctions...")
    return true
end

-- Remembers that full scan data arrived now (the server's 15 minutes start).
function Scanner:MarkReplicate(count, by)
    self.replicateCount = count
    self.replicateAt = time()
    ns.db.lastReplicateAt = self.replicateAt
    ns.db.lastReplicateBy = by
end

function Scanner:OnReplicateListUpdate()
    if self.state == "waiting" then
        self:BeginSettling()
    elseif self.state == "idle" and ns.ahOpen then
        -- Not our request. The event also fires while items load into the
        -- cache, so only a new number of auctions means a new full scan.
        local count = C_AuctionHouse.GetNumReplicateItems()
        if count > 0 and count ~= self.replicateCount then
            self:MarkReplicate(count, "other")
            local text = string.format("Another addon (Auctionator, TSM...) got a full scan of %d auctions. The server sends one per account every 15 minutes; click Scan all auctions within %d minutes to save this one too.",
                count, math.floor(ns.db.settings.reuseSeconds / 60))
            ns.Print(text)
            SetMessage(text, "warning")
        end
    end
end

function Scanner:BeginSettling()
    self.state = "settling"
    self.lastCount = C_AuctionHouse.GetNumReplicateItems()
    self.countChangedAt = Now()
    SetMessage("Receiving auctions...")
end

function Scanner:OnAuctionHouseShow()
    -- Data left from an earlier visit is not a new full scan.
    self.replicateCount = C_AuctionHouse.GetNumReplicateItems()
    self.replicateAt = nil
end

function Scanner:OnAuctionHouseClosed()
    self.replicateAt = nil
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
        local settings = ns.db.settings
        local waited = Now() - self.requestedAt
        local count = C_AuctionHouse.GetNumReplicateItems()
        if count > 0 and count ~= self.baseCount then
            -- Data arrived without the event (or the event came first).
            self:BeginSettling()
        elseif waited > settings.maxWaitSeconds then
            self:Finish("failed", string.format("The server sent no full scan in %s (asked %d times). The account gets one every 15 minutes, shared by all your characters and by addons such as Auctionator or TSM; one of them probably used it. Try again later.",
                ns.FormatDuration(waited), self.askCount))
        elseif Now() - self.lastAskAt >= settings.retrySeconds then
            -- A request the server throttled is ignored: ask again.
            self.lastAskAt = Now()
            self.askCount = self.askCount + 1
            C_AuctionHouse.ReplicateItems()
            SetMessage(string.format("Waiting for the server (%s). The 15-minute full scan limit is per account (other characters, Auctionator, TSM). Asking again every %d s; keep the auction house open.",
                ns.FormatDuration(waited), settings.retrySeconds), "warning")
        end
    elseif self.state == "settling" then
        local count = C_AuctionHouse.GetNumReplicateItems()
        if count ~= self.lastCount then
            self.lastCount = count
            self.countChangedAt = Now()
        elseif Now() - self.countChangedAt >= SETTLE_SECONDS then
            self.total = count
            if self.scan.dataSource == "request" then
                self:MarkReplicate(count, "self")
            end
            self.consumedAt = self.replicateAt
            self.replicateCount = count
            self.nextIndex = 0
            self.nextProgressPercent = 10
            self.readStartedAt = Now()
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
    -- Auctions the server announced and rows the game could not read at all
    -- (shown by /afs diag).
    scan.expected = maxIndex
    scan.holes = maxIndex - #rows
    if status == "complete" then
        scan.auctionChunks = ns.PackRows(rows)
    end
    self.scan, self.rows, self.missing, self.total = nil, nil, nil, nil

    self:Store(scan)
    -- This session's result (shown until the next scan starts); a complete
    -- scan stays "in game memory" until the game writes the file.
    ns.lastResult = scan
    if status == "complete" then
        ns.sessionScans[scan.id] = true
    end

    if status == "complete" then
        ns.unsent = true
        local text = string.format("Scan saved: %d auctions in %s (%s - %s). Send it to the app now? Click \"Send to the app\" (or type /reload, or log out): the game writes the scan to disk only then, and the Auction Forever app sees it a few minutes later.",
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
                -- Retention as before. What it costs is now said (10G.2-F3
                -- P1-114): rows the app has not confirmed importing are lost.
                local before = ns.Status and ns.Status:Sync(scans[i]) or "unknown"
                scans[i].auctionChunks = nil
                scans[i].rowsDropped = true
                if before ~= "imported" then
                    ns.droppedUnconfirmed[#ns.droppedUnconfirmed + 1] = {
                        id = scans[i].id, at = time(), neverSaved = before == "memory" }
                    ns.sessionScans[scans[i].id] = nil
                    ns.Print(string.format("|cffff6464The rows of the scan of %s were dropped before the app confirmed importing them|r (the addon keeps %d scans with every auction; %s).",
                        ns.FormatTime(scans[i].startedAt), settings.keepFullScans,
                        before == "memory" and "it was never written to disk: send scans to the app before scanning again"
                            or "the app may not have read it"))
                end
            end
        end
    end
    while #scans > settings.keepHistory do
        table.remove(scans)
    end
end
