-- Auction Forever Scanner: what other addons may use.
--
-- Price Broker Forever shows the scanner as a strip of its tab instead of
-- this addon's window. Neither addon needs the other: a caller checks
-- `apiVersion` (and that a function exists) and keeps its own behaviour
-- when it is missing. The scans and their file format do not change; only
-- what is shown does.
--
-- apiVersion 2 (10G.2-F3, docs/audit/37 §5.3) adds StripLine, Run,
-- SyncState, GetSettings, SetSetting, DiagLines, Issues and OpenDetails.
-- Version 1 functions (Status, Scan, SendToApp, CycleHouse, OpenWindow)
-- are unchanged.
local _, ns = ...

local function LastFullScan()
    for _, scan in ipairs(ns.db and ns.db.scans or {}) do
        if scan.status == "complete" then
            return scan
        end
    end
    return nil
end

local function FindScan(id)
    for _, scan in ipairs(ns.db and ns.db.scans or {}) do
        if tostring(scan.id) == tostring(id) then
            return scan
        end
    end
    return nil
end

AuctionForeverScanner_API = {
    version = ns.VERSION,
    apiVersion = 2,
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

    -- Version 2 ----------------------------------------------------------

    -- The status line, the same one the Scanner window shows:
    -- { state, kind, mark, word, text, tip, progress, action, secondary }.
    -- kind is a Style status kind (ok, info, pending, warning, error,
    -- unknown, disabled); text has no colour codes and starts with the state
    -- word, so it never depends on colour. action and secondary are
    -- { id = "scan" | "send", label, enabled, tip } or nil.
    StripLine = function(now)
        local m = ns.Status:Model(now)
        local style = ns.Style.status[m.kind] or ns.Style.status.unknown
        return {
            state = m.state, kind = m.kind, mark = style.mark, word = m.word,
            text = m.word .. (m.text and m.text ~= "" and (" · " .. m.text) or ""),
            tip = m.detail, progress = m.progress, action = m.action, secondary = m.secondary,
        }
    end,
    -- Runs an action id from StripLine ("scan" or "send"): ok, message.
    -- Only on the player's click: it may start the scan request or reload.
    Run = function(actionId)
        return ns.Status:Run(actionId, "the Scanner line of Price Broker")
    end,
    -- Sync of one scan with the app, as of the last reload: memory, saved,
    -- imported, none or unknown, the label, and the app note's time.
    SyncState = function(scanId)
        local scan = FindScan(scanId)
        if not scan then
            return "unknown", ns.Status.SYNC_LABEL.unknown, nil
        end
        local state, writtenAt = ns.Status:Sync(scan)
        return state, ns.Status.SYNC_LABEL[state], writtenAt
    end,
    -- { key, label, value, default, editable, help, choices | min, max }.
    GetSettings = function()
        return ns.Status:GetSettings()
    end,
    -- ok, or false and a short reason for the player.
    SetSetting = function(key, value)
        return ns.Status:SetSetting(key, value)
    end,
    -- The /afs diag lines (reads only, never asks the server).
    DiagLines = function()
        return ns.DiagLines()
    end,
    -- { severity = error|warning|info, text, action = scan|send|reload|nil, checkedAt }.
    Issues = function()
        return ns.Status:Issues()
    end,
    -- Opens the Scanner window expanded (history and details).
    OpenDetails = function()
        if ns.UI then
            ns.UI:Show(true)
        end
    end,
}
