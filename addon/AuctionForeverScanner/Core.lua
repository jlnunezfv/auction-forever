-- Auction Forever Scanner: core (saved data, events, helpers).
local addonName, ns = ...

ns.TITLE = "Auction Forever Scanner"
-- Read from the .toc so there is a single place to change it.
local GetMetadata = (C_AddOns and C_AddOns.GetAddOnMetadata) or GetAddOnMetadata
ns.VERSION = (GetMetadata and GetMetadata(addonName, "Version")) or "unknown"
-- Version of the saved file layout. The desktop app checks it before importing.
ns.FORMAT_VERSION = 1
-- Field order of every auction row string (fields are separated by ";").
ns.ROW_FORMAT = "itemID;itemString;count;minBid;minIncrement;buyout;bidAmount;timeLeft;quality;level;owner;saleStatus"

ns.HOUSES = { "Alliance", "Horde", "Blackwater" }

local DEFAULTS = {
    -- Minimum seconds between two full scan requests. The server only answers
    -- one full scan about every 15 minutes, so asking sooner returns nothing.
    cooldownSeconds = 15 * 60,
    -- Scans that keep every auction row. Older scans keep only their summary
    -- (times, count, house) so the file stays small.
    keepFullScans = 10,
    -- Scans listed in the history (with or without rows).
    keepHistory = 100,
    -- "auto" picks the house from the auctioneer you talk to.
    houseOverride = "auto",
}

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

function ns.InitDB()
    if type(AuctionForeverScannerDB) ~= "table" then
        AuctionForeverScannerDB = {}
    end
    local db = AuctionForeverScannerDB
    db.formatVersion = ns.FORMAT_VERSION
    db.rowFormat = ns.ROW_FORMAT
    db.settings = db.settings or {}
    for key, value in pairs(DEFAULTS) do
        if db.settings[key] == nil then
            db.settings[key] = value
        end
    end
    db.scans = db.scans or {}
    db.mailResults = db.mailResults or {}
    db.lastRequestAt = db.lastRequestAt or 0
    ns.db = db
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

function ns.CooldownLeft()
    local wait = ns.db.lastRequestAt + ns.db.settings.cooldownSeconds - time()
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

eventFrame:SetScript("OnEvent", function(_, event, ...)
    if event == "ADDON_LOADED" then
        local loaded = ...
        if loaded == addonName then
            ns.InitDB()
            eventFrame:UnregisterEvent("ADDON_LOADED")
            ns.Print(string.format("%s v%s loaded. Type /afs to open the window.", ns.TITLE, ns.VERSION))
        end
    elseif event == "AUCTION_HOUSE_SHOW" then
        ns.ahOpen = true
        ns.currentHouse, ns.currentHouseSource = ns.DetectHouse()
        -- Wait one frame so the auction house window exists and we can dock to it.
        C_Timer.After(0, function()
            if ns.ahOpen and ns.UI then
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

-- Slash command: /afs (toggle window), /afs scan, /afs scan force
SLASH_AUCTIONFOREVERSCANNER1 = "/afs"
SlashCmdList.AUCTIONFOREVERSCANNER = function(message)
    local command, argument = strsplit(" ", (message or ""):lower(), 2)
    if command == "scan" then
        ns.Scanner:Start(argument == "force")
    elseif ns.UI then
        ns.UI:Toggle()
    end
end
