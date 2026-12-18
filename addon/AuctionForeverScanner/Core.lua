-- Auction Forever Scanner: core (saved data, events, helpers).
local addonName, ns = ...

ns.TITLE = "Auction Forever Scanner"
-- Read from the .toc so there is a single place to change it.
local GetMetadata = (C_AddOns and C_AddOns.GetAddOnMetadata) or GetAddOnMetadata
ns.VERSION = (GetMetadata and GetMetadata(addonName, "Version")) or "unknown"
-- Build identity (10G.4-B): the short commit the build workflow writes into
-- the .toc ("## X-Build"); "dev" for a copy not built by the workflow.
local build = GetMetadata and GetMetadata(addonName, "X-Build")
ns.BUILD = (type(build) == "string" and build ~= "") and build or "dev"
-- Version of the saved file layout. The desktop app checks it before importing.
-- 2: the rows of a scan are packed in strings of CHUNK_ROWS rows
-- (scan.auctionChunks) instead of one string per row (scan.auctions).
ns.FORMAT_VERSION = 2
-- Rows per packed string. The game loads a saved file as one Lua chunk, and
-- Lua refuses a chunk with more than 262,143 different constants: with one
-- string per row, two full scans (about 290,000 different rows) made the
-- file unloadable, and the game then started the addon with no saved data
-- at all (every scan and mail result lost). Packed, a scan is a few hundred
-- strings.
ns.CHUNK_ROWS = 500
-- Field order of every auction row string (fields are separated by ";").
ns.ROW_FORMAT = "itemID;itemString;count;minBid;minIncrement;buyout;bidAmount;timeLeft;quality;level;owner;saleStatus"

ns.HOUSES = { "Alliance", "Horde", "Blackwater" }

local DEFAULTS = {
    -- The server sends a full scan at most once every 15 minutes per ACCOUNT:
    -- every character and every addon (Auctionator, TSM...) shares it.
    -- The addon counts this time from the last full scan data it saw arrive.
    cooldownSeconds = 15 * 60,
    -- While waiting for the server, ask again this often (a throttled request
    -- is simply ignored by the server, it does not reset the 15 minutes).
    retrySeconds = 60,
    -- Give up when the server has sent nothing for this long.
    maxWaitSeconds = 16 * 60,
    -- A full scan another addon received less than this long ago (auction
    -- house still open) is saved directly, without asking the server again.
    reuseSeconds = 5 * 60,
    -- Scans that keep every auction row. Older scans keep only their summary
    -- (times, count, house) so the file stays small. The app imports each
    -- scan once it is on disk, so a few are enough.
    keepFullScans = 3,
    -- Scans listed in the history (with or without rows).
    keepHistory = 100,
    -- "auto" picks the house from the auctioneer you talk to.
    houseOverride = "auto",
}

ns.DEFAULTS = DEFAULTS

-- Scans finished this session (id -> true) and mail results recorded this
-- session: they are in game memory until the game writes the file (reload,
-- logout or exit). Never saved.
ns.sessionScans = {}
ns.unsentMail = 0
-- Scans whose rows the retention limit dropped this session before the app
-- confirmed importing them: { id, at, neverSaved }.
ns.droppedUnconfirmed = {}

local REGIONS = { [1] = "us", [2] = "kr", [3] = "eu", [4] = "tw", [5] = "cn" }

local function IsSecret(value)
    return issecretvalue ~= nil and issecretvalue(value) or false
end
ns.IsSecret = IsSecret

-- Returns value unless it is a secret value the addon may not read.
function ns.Readable(value)
    if IsSecret(value) then
        return nil
    end
    return value
end

function ns.Print(message)
    print("|cff33ff99Auction Forever Scanner:|r " .. message)
end

-- Packs auction row strings into strings of CHUNK_ROWS rows joined by "\n".
function ns.PackRows(rows)
    local chunks = {}
    for first = 1, #rows, ns.CHUNK_ROWS do
        chunks[#chunks + 1] = table.concat(rows, "\n", first, math.min(#rows, first + ns.CHUNK_ROWS - 1))
    end
    return chunks
end

-- The old default (10 full scans) made files the game could not load.
local OLD_KEEP_FULL_SCANS = 10

function ns.InitDB()
    -- AuctionForeverScannerCheck is saved per character, in another file:
    -- it tells whether the account file held scans when it was last written.
    local check = type(AuctionForeverScannerCheck) == "table" and AuctionForeverScannerCheck or {}
    AuctionForeverScannerCheck = check
    ns.loadFailed = false
    if type(AuctionForeverScannerDB) ~= "table" then
        AuctionForeverScannerDB = {}
        -- The file had data last time but the game loaded nothing: it could
        -- not read the file (too big for the game in addon versions before 1.3.0).
        ns.loadFailed = (check.savedScans or 0) > 0 or (check.savedMail or 0) > 0
    end
    local db = AuctionForeverScannerDB
    db.formatVersion = ns.FORMAT_VERSION
    db.rowFormat = ns.ROW_FORMAT
    db.settings = db.settings or {}
    if db.settings.keepFullScans == OLD_KEEP_FULL_SCANS then
        db.settings.keepFullScans = nil
    end
    for key, value in pairs(DEFAULTS) do
        if db.settings[key] == nil then
            db.settings[key] = value
        end
    end
    db.scans = db.scans or {}
    -- Scans saved by addon versions before 1.3.0 (one string per row).
    for _, scan in ipairs(db.scans) do
        if type(scan.auctions) == "table" then
            scan.auctionChunks = ns.PackRows(scan.auctions)
            scan.auctions = nil
        end
    end
    db.mailResults = db.mailResults or {}
    -- Window preferences (10G.2-F3): compact unless the player expands it.
    db.ui = db.ui or {}
    db.lastRequestAt = db.lastRequestAt or 0
    ns.db = db
end

-- Remembers what the account file holds as the game writes it.
function ns.UpdateCheck()
    if ns.db and type(AuctionForeverScannerCheck) == "table" then
        AuctionForeverScannerCheck.savedScans = #ns.db.scans
        AuctionForeverScannerCheck.savedMail = #ns.db.mailResults
        AuctionForeverScannerCheck.savedAt = time()
    end
end

function ns.FullScanCount()
    local full = 0
    for _, scan in ipairs(ns.db.scans) do
        if scan.auctionChunks then
            full = full + 1
        end
    end
    return full
end

function ns.RegionCode()
    local id = GetCurrentRegion and GetCurrentRegion() or nil
    return REGIONS[id] or tostring(id or "unknown")
end

-- Faction auctioneers belong to Alliance or Horde. Neutral (goblin)
-- auctioneers have no faction, and they serve the Blackwater house.
function ns.DetectHouse()
    local override = ns.db and ns.db.settings.houseOverride or "auto"
    if override ~= "auto" then
        return override, "manual"
    end
    local npcFaction = ns.Readable(UnitFactionGroup("npc"))
    if npcFaction == "Alliance" or npcFaction == "Horde" then
        return npcFaction, "auctioneer"
    end
    if UnitExists("npc") then
        return "Blackwater", "auctioneer"
    end
    -- No auctioneer target (should not happen while the auction house is open).
    return ns.Readable(UnitFactionGroup("player")) or "unknown", "player"
end

-- Seconds until the server sends this account another full scan, counted
-- from the last full scan data the addon saw arrive (its own or another
-- addon's). Failed requests do not count: the server ignores them.
function ns.CooldownLeft()
    local wait = (ns.db.lastReplicateAt or 0) + ns.db.settings.cooldownSeconds - time()
    if wait < 0 then
        return 0
    end
    return wait
end

function ns.FormatTime(timestamp)
    if not timestamp or timestamp == 0 then
        return "-"
    end
    return date("%Y-%m-%d %H:%M:%S", timestamp)
end

function ns.FormatDuration(seconds)
    seconds = math.max(0, math.floor(seconds or 0))
    return string.format("%d:%02d", math.floor(seconds / 60), seconds % 60)
end

-- Event handling -------------------------------------------------------------

local eventFrame = CreateFrame("Frame")
ns.eventFrame = eventFrame
ns.ahOpen = false

eventFrame:RegisterEvent("ADDON_LOADED")
eventFrame:RegisterEvent("AUCTION_HOUSE_SHOW")
eventFrame:RegisterEvent("AUCTION_HOUSE_CLOSED")
eventFrame:RegisterEvent("PLAYER_LOGOUT")
-- After every addon has loaded: join Price Broker's shared reload check.
eventFrame:RegisterEvent("PLAYER_LOGIN")
-- Always listened to: it also tells when another addon (Auctionator, TSM...)
-- got a full scan, which uses the account's full scan for 15 minutes.
eventFrame:RegisterEvent("REPLICATE_ITEM_LIST_UPDATE")

eventFrame:SetScript("OnEvent", function(_, event, ...)
    if event == "ADDON_LOADED" then
        local loaded = ...
        if loaded == addonName then
            ns.InitDB()
            eventFrame:UnregisterEvent("ADDON_LOADED")
            -- Free what the app already imported before counting what is saved.
            ns.pruneResult = ns.Imported:Prune(ns.db)
            -- One load line, the same shape as Price Broker Forever's (2.0.0).
            print(string.format("|cff4fc3f7%s|r v%s (build %s) loaded - %d scans saved (%d with every auction), %d mail results - %s - /afs for the window.",
                ns.TITLE, ns.VERSION, ns.BUILD, #ns.db.scans, ns.FullScanCount(), #ns.db.mailResults,
                (ns.Imported:LoadText(ns.pruneResult):gsub("%.$", ""))))
            if ns.loadFailed then
                ns.Print("|cffff4040The game could not load the saved scans (the file was too big for older versions of this addon). They are lost; new scans are saved in a smaller format. Scan again at the auction house and type /reload.|r")
            end
        end
    elseif event == "PLAYER_LOGIN" then
        ns.RegisterReloadGuard()
    elseif event == "PLAYER_LOGOUT" then
        ns.UpdateCheck()
    elseif event == "AUCTION_HOUSE_SHOW" then
        ns.ahOpen = true
        if ns.Scanner then
            ns.Scanner:OnAuctionHouseShow()
        end
        ns.currentHouse, ns.currentHouseSource = ns.DetectHouse()
        -- Wait one frame so the auction house window exists and we can dock to
        -- it. With Price Broker Forever the scanner is a strip of its tab
        -- (2.0.0): no window of its own (/afs still opens it).
        C_Timer.After(0, function()
            if ns.ahOpen and ns.UI and not ns.ShownByPriceBroker() then
                ns.UI:Show()
            end
        end)
    elseif event == "AUCTION_HOUSE_CLOSED" then
        ns.ahOpen = false
        if ns.Scanner then
            ns.Scanner:OnAuctionHouseClosed()
        end
        if ns.UI then
            ns.UI:Hide()
        end
    elseif event == "REPLICATE_ITEM_LIST_UPDATE" then
        if ns.Scanner then
            ns.Scanner:OnReplicateListUpdate()
        end
    end
end)

-- Price Broker Forever shows the scanner as a strip of its tab.
function ns.ShownByPriceBroker()
    return PriceBrokerForever_ScannerStrip == true
end

-- With Price Broker Forever installed, its shared reload check (used by its
-- own buttons and the sync advice) also says "Not now" while a scan runs.
-- Optional global AuctionForever_AddReloadGuard(name, fn); fn() -> ok, why.
function ns.RegisterReloadGuard()
    local add = AuctionForever_AddReloadGuard
    if type(add) ~= "function" or ns.reloadGuardAdded then
        return false
    end
    local called, added = pcall(add, ns.TITLE, function()
        if ns.Scanner and ns.Scanner:IsBusy() then
            return false, "a full scan is running (keep the auction house open until it finishes)"
        end
        return true
    end)
    ns.reloadGuardAdded = called and added and true or false
    return ns.reloadGuardAdded
end

-- Writes the saved scans to disk by reloading the interface (the game writes
-- SavedVariables only then, or at logout), so the app can import them.
--
-- Another addon (Price Broker Forever's Test Center or a pending post or
-- purchase) may define the optional global AuctionForever_ReloadCheck():
-- ok, why. When it says no, the reload is refused with its reason; when it
-- errors or gives no answer, the reload is refused too (fail closed: that
-- addon is loaded and may have a post or purchase pending). Neither addon
-- needs the other: only when no check is defined does the scan guard alone
-- apply.
function ns.SendToApp()
    if ns.Scanner and ns.Scanner:IsBusy() then
        return false, "Wait until the scan finishes."
    end
    local check = AuctionForever_ReloadCheck
    if type(check) == "function" then
        local called, ok, why = pcall(check)
        if not called or ok == nil then
            return false, "Not now: the reload check failed."
        elseif ok == false then
            return false, "Not now: " .. tostring(why or "another addon asks not to reload yet") .. "."
        end
    end
    ReloadUI()
    return true
end

-- Diagnostics (/afs diag): what the addon holds and does now. It only reads
-- saved data and the game's read-only state (GetNumReplicateItems): it never
-- asks the server for anything.
function ns.DiagLines()
    local db = ns.db
    local lines = {}
    local function add(text, ...)
        lines[#lines + 1] = string.format(text, ...)
    end
    local s = db.settings
    add("Version %s (build %s), saved file format %d.", ns.VERSION, ns.BUILD, ns.FORMAT_VERSION)
    add("Region %s. Auction house %s%s.", ns.RegionCode(), ns.ahOpen and "open" or "closed",
        ns.ahOpen and (" (" .. tostring(ns.currentHouse or "?") .. " house)") or "")
    local state = ns.Scanner and ns.Scanner.state or "idle"
    add("Scanner: %s. Full scan available in %s (last full scan data seen %s; last request %s).",
        state, ns.FormatDuration(ns.CooldownLeft()), ns.FormatTime(db.lastReplicateAt), ns.FormatTime(db.lastRequestAt))
    if ns.ahOpen and C_AuctionHouse and C_AuctionHouse.GetNumReplicateItems then
        add("The game holds %d full scan rows now.", C_AuctionHouse.GetNumReplicateItems() or 0)
    end
    add("Settings: cooldown %ds, retry %ds, give up after %ds, reuse another addon's scan under %ds, keep %d full scans, %d in history, house %s.",
        s.cooldownSeconds, s.retrySeconds, s.maxWaitSeconds, s.reuseSeconds, s.keepFullScans, s.keepHistory, tostring(s.houseOverride))
    local last = db.scans[1]
    if last then
        local expected = last.expected and tostring(last.expected) or "?"
        local holes = last.holes and tostring(last.holes) or "?"
        add("Last scan %s: %s, %s house, %s to %s, by %s, data from %s.",
            tostring(last.id), tostring(last.status), tostring(last.house), ns.FormatTime(last.startedAt),
            ns.FormatTime(last.finishedAt), tostring(last.trigger or "?"), tostring(last.dataSource or "?"))
        add("Last scan rows: %s expected, %d saved, %s unreadable, %d without full item data%s.",
            expected, last.auctionCount or 0, holes, last.missingInfoCount or 0,
            last.auctionChunks and "" or " (rows not kept)")
        if last.reason then
            add("Last scan reason: %s", tostring(last.reason))
        end
    else
        add("No scan saved.")
    end
    add("Saved: %d scans (%d with every auction, limit %d), %d mail results (limit %d).",
        #db.scans, ns.FullScanCount(), s.keepFullScans, #db.mailResults, ns.Mail and ns.Mail.KEEP_RESULTS or 0)
    local unsavedScans, unsavedMail = 0, ns.unsentMail or 0
    for _ in pairs(ns.sessionScans) do
        unsavedScans = unsavedScans + 1
    end
    if unsavedScans + unsavedMail > 0 then
        add("Not yet written to disk: %d scans, %d mail results (type /reload to send them to the app).", unsavedScans, unsavedMail)
    else
        add("Not yet written to disk: nothing.")
    end
    if last and ns.Status then
        add("Last scan and the app: %s.", (ns.Status:SyncText(last)))
        local dropped = ns.Status:DroppedScans()
        if #dropped > 0 then
            local when = {}
            for i, scan in ipairs(dropped) do
                if i > 5 then
                    when[#when + 1] = string.format("and %d more", #dropped - 5)
                    break
                end
                when[#when + 1] = ns.FormatTime(scan.startedAt)
            end
            add("Rows dropped before the app confirmed them: scans started %s.", table.concat(when, ", "))
        end
    end
    return lines
end

-- Slash command: /afs (toggle window), /afs scan, /afs scan force, /afs diag,
-- /afs house auto|alliance|horde|neutral
SLASH_AUCTIONFOREVERSCANNER1 = "/afs"
SlashCmdList.AUCTIONFOREVERSCANNER = function(message)
    local command, argument = strsplit(" ", (message or ""):lower(), 2)
    if command == "diag" then
        ns.Print("Diagnostics (reads only, asks the server nothing):")
        for _, line in ipairs(ns.DiagLines()) do
            print("  " .. line)
        end
    elseif command == "scan" then
        ns.Scanner:Start(argument == "force", "the /afs scan command")
    elseif command == "house" then
        local ok, why = ns.Status:SetSetting("houseOverride", argument or "")
        ns.Print(ok and ("Auction house: " .. ns.db.settings.houseOverride .. ".") or why)
    elseif ns.UI then
        ns.UI:Toggle()
    end
end
