-- Auction Forever Scanner: what other addons may use (2.0.0).
--
-- Price Broker Forever shows the scanner as a strip of its tab ("Full scan:
-- 14 min ago [Scan now] [Send to the app]") instead of this addon's window.
-- The scans and their file format do not change; only what you see does.
local _, ns = ...

local function LastFullScan()
    for _, scan in ipairs(ns.db and ns.db.scans or {}) do
        if scan.status == "complete" then
            return scan
        end
    end
    return nil
end

AuctionForeverScanner_API = {
    version = ns.VERSION,
    -- busy, message, messageKind, lastFullAt, lastFullHouse, lastFullCount,
    -- cooldownLeft (seconds), unsent (a scan saved since the last reload),
    -- house and houseSource ("auto" / "manual"), ahOpen.
    Status = function()
        local last = LastFullScan()
        local house, source = ns.DetectHouse()
        return {
            busy = ns.Scanner:IsBusy(), message = ns.Scanner.message, messageKind = ns.Scanner.messageKind,
            lastFullAt = last and (last.finishedAt or last.startedAt) or nil,
            lastFullHouse = last and last.house or nil, lastFullCount = last and last.auctionCount or nil,
            cooldownLeft = ns.CooldownLeft(), unsent = ns.unsent == true,
            house = house, houseSource = source, ahOpen = ns.ahOpen,
        }
    end,
    Scan = function(force)
        ns.Scanner:Start(force, "the Scan now button of Price Broker")
    end,
    SendToApp = function()
        return ns.SendToApp()
    end,
    -- Auto -> Alliance -> Horde -> Blackwater -> Auto.
    CycleHouse = function()
        local order = { "auto", "Alliance", "Horde", "Blackwater" }
        local current = ns.db.settings.houseOverride
        local nextValue = order[1]
        for i, value in ipairs(order) do
            if value == current then
                nextValue = order[i % #order + 1]
            end
        end
        ns.db.settings.houseOverride = nextValue
        if ns.UI then
            ns.UI:Refresh()
        end
        return nextValue
    end,
    OpenWindow = function()
        if ns.UI then
            ns.UI:Toggle()
        end
    end,
}
