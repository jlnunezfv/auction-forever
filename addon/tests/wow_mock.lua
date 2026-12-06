-- A tiny fake of the WoW client API, enough to run the addon in tests.
-- Tests drive it through the global table Mock.
Mock = {
    now = 1000,             -- GetTime()
    clock = 1767225600,     -- time()
    profile = 0,            -- debugprofilestop()
    frames = {},
    printed = {},
    replicateCalls = 0,
    auctions = {},          -- { {itemID=, count=, buyout=, hasAllInfo=, owner=, link=}, ... }
    npcFaction = "Alliance",
    npcExists = true,
    timers = {},
    reloaded = false,
}

local function noop() end

local function NewFrame(frameType, name)
    -- Frames start shown, like in the game.
    local frame = { events = {}, scripts = {}, shown = true }
    function frame:RegisterEvent(event) self.events[event] = true end
    function frame:UnregisterEvent(event) self.events[event] = nil end
    function frame:SetScript(script, handler) self.scripts[script] = handler end
    function frame:GetScript(script) return self.scripts[script] end
    function frame:Show()
        local wasShown = self.shown
        self.shown = true
        if not wasShown and self.scripts.OnShow then self.scripts.OnShow(self) end
    end
    function frame:Hide() self.shown = false end
    function frame:IsShown() return self.shown end
    function frame:CreateFontString()
        local fs = { text = "" }
        function fs:SetText(t) self.text = t end
        function fs:GetText() return self.text end
        return setmetatable(fs, { __index = function() return noop end })
    end
    function frame:CreateTexture()
        return setmetatable({}, { __index = function() return noop end })
    end
    function frame:SetText(t) self.text = t end
    function frame:SetEnabled(e) self.enabled = e end
    Mock.frames[#Mock.frames + 1] = frame
    if name then _G[name] = frame end
    return setmetatable(frame, { __index = function() return noop end })
end

CreateFrame = NewFrame
UIParent = NewFrame("Frame")
UISpecialFrames = {}
GameTooltip = setmetatable({}, { __index = function() return noop end })
GameTooltip_Hide = noop
SlashCmdList = {}

function tinsert(t, v) table.insert(t, v) end
function strsplit(sep, text, limit)
    local parts = {}
    for piece in (text .. sep):gmatch("([^" .. sep .. "]*)" .. sep) do
        parts[#parts + 1] = piece
    end
    if limit and #parts > limit then
        local rest = table.concat(parts, sep, limit)
        for i = #parts, limit, -1 do parts[i] = nil end
        parts[limit] = rest
    end
    return unpack(parts)
end
function print(...) Mock.printed[#Mock.printed + 1] = table.concat({ ... }, " ") end
function GetTime() return Mock.now end
function time() return Mock.clock end
-- Each call moves the profiler 1 ms, so a batch reads about 8 rows.
function debugprofilestop() Mock.profile = Mock.profile + 1; return Mock.profile end
function date(fmt, t) return "date(" .. tostring(t) .. ")" end
function GetCurrentRegion() return 3 end
function GetRealmName() return "Forever" end
function UnitName() return "Tester" end
function UnitExists(unit) return unit ~= "npc" or Mock.npcExists end
function UnitFactionGroup(unit)
    if unit == "npc" then return Mock.npcFaction end
    return "Horde"
end
function IsShiftKeyDown() return false end
function ReloadUI() Mock.reloaded = true end
function issecretvalue(v) return v == "SECRET" end

C_AddOns = {
    GetAddOnMetadata = function(name, field)
        return Mock.metadata and Mock.metadata[field]
    end,
}

C_Timer = { After = function(_, fn) Mock.timers[#Mock.timers + 1] = fn end }
C_Item = { RequestLoadItemDataByID = function(id) Mock.requested = (Mock.requested or 0) + 1 end }

C_AuctionHouse = {
    ReplicateItems = function() Mock.replicateCalls = Mock.replicateCalls + 1 end,
    GetNumReplicateItems = function() return #Mock.auctions end,
    GetReplicateItemInfo = function(index)
        local a = Mock.auctions[index + 1]
        if not a then return nil end
        return a.name, 1, a.count, a.quality or 1, true, a.level or 10, "", a.minBid or 0, 1,
            a.buyout or 0, a.bid or 0, nil, nil, a.owner, a.owner, 0, a.itemID, a.hasAllInfo
    end,
    GetReplicateItemLink = function(index)
        local a = Mock.auctions[index + 1]
        if not a or not a.hasAllInfo then return nil end
        return a.link or ("|cffffffff|Hitem:" .. a.itemID .. "::::::12722|h[Item]|h|r")
    end,
    GetReplicateItemTimeLeft = function() return 2 end,
}

-- Mailbox: Mock.mails = { {sender=, subject=, money=, daysLeft=, itemCount=,
-- firstItemQuantity=, firstItemLink=, invoice={type, item, player, bid, buyout,
-- deposit, cut, count}} }
Mock.mails = {}
function GetInboxNumItems() return #Mock.mails, #Mock.mails end
function GetInboxHeaderInfo(i)
    local m = Mock.mails[i]
    return nil, nil, m.sender, m.subject, m.money or 0, 0, m.daysLeft or 30, m.itemCount,
        false, false, true, false, false, m.firstItemQuantity, m.firstItemLink
end
function GetInboxInvoiceInfo(i)
    local inv = Mock.mails[i].invoice
    if not inv then return nil end
    return inv.type, inv.item, inv.player, inv.bid, inv.buyout, inv.deposit, inv.cut, 0, 0, 0, inv.count
end

-- Test helpers --------------------------------------------------------------

function Mock.FireEvent(event, ...)
    for _, frame in ipairs(Mock.frames) do
        if frame.events[event] and frame.scripts.OnEvent then
            frame.scripts.OnEvent(frame, event, ...)
        end
    end
end

function Mock.RunTimers()
    local timers = Mock.timers
    Mock.timers = {}
    for _, fn in ipairs(timers) do fn() end
end

-- Advances time and runs OnUpdate on every shown frame.
function Mock.Tick(seconds)
    Mock.now = Mock.now + seconds
    Mock.clock = Mock.clock + math.floor(seconds)
    for _, frame in ipairs(Mock.frames) do
        if frame.shown and frame.scripts.OnUpdate then
            frame.scripts.OnUpdate(frame, seconds)
        end
    end
end

-- Writes a value the way WoW writes SavedVariables files.
function Mock.Serialize(value, indent)
    indent = indent or ""
    local t = type(value)
    if t == "string" then
        return string.format("%q", value)
    elseif t == "number" or t == "boolean" or t == "nil" then
        return tostring(value)
    end
    local lines = { "{" }
    local inner = indent .. "\t"
    local n = #value
    for i = 1, n do
        lines[#lines + 1] = inner .. Mock.Serialize(value[i], inner) .. ", -- [" .. i .. "]"
    end
    local keys = {}
    for k in pairs(value) do
        if not (type(k) == "number" and k >= 1 and k <= n and k % 1 == 0) then
            keys[#keys + 1] = k
        end
    end
    table.sort(keys, function(a, b) return tostring(a) < tostring(b) end)
    for _, k in ipairs(keys) do
        local key = type(k) == "string" and string.format("[%q]", k) or "[" .. tostring(k) .. "]"
        lines[#lines + 1] = inner .. key .. " = " .. Mock.Serialize(value[k], inner) .. ","
    end
    lines[#lines + 1] = indent .. "}"
    return table.concat(lines, "\n")
end
