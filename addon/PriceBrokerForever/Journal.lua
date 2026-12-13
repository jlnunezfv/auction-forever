-- Price Broker Forever: the decision journal (Phase 0 PR 6, MVP).
--
-- Each post made from the Price Broker tab is written down as one decision:
-- what the app and the addon recommended at that moment, what you did (POST
-- at the recommendation, or OVERRIDE: another price, a post where the
-- advice was to wait, or another listing time), what the game answered, and
-- which data and settings the recommendation came from. The app imports the
-- decisions (Import in-game) and tells the addon, in its next price file,
-- which ones it has stored; only those are ever removed here.
--
-- The journal only records. It never changes a price, never blocks or
-- delays a post, and any error inside it is caught and counted.
--
-- Storage (SavedVariables PriceBrokerForeverDB.dj), sized for the 262,143
-- constants a Lua chunk may hold (in-game case I-04):
--   ring      one string per decision (Journal.FIELDS, "|"-separated,
--             "%"-escaped), newest last
--   overflow  one string per session whose decisions could not be written
--             (journal full or a record that could not be built):
--             "<session id>|<first seq>|<last seq>|<count>|<cause>"
--   open      the opportunity of each (character, market, item, suffix)
--             evaluated and not posted yet, one string each
--   install   a random id of this saved file (kept for good)
--
-- Identity: a decision is "<install>:<session>:<seq>". A new session starts
-- at every load of the addon (login or /reload) with the login time, a load
-- counter and a random part, and seq counts the decisions of that session
-- from 1. So two characters of one name on two realms, two installations,
-- a counter that starts again, a restored saved file or two sessions in
-- the same second never share an id. The auction id is never part of it.
local _, ns = ...

local Journal = {}
ns.Journal = Journal

Journal.VERSION = 1             -- record layout (Journal.FIELDS)
Journal.CAP = 2000              -- decisions kept waiting for the app's import
Journal.WARN = 0.75             -- share of CAP that warns
Journal.KEEP_ACKED = 500        -- decisions already stored by the app kept here a while
Journal.KEEP_ACKED_DAYS = 7     --   (a restored app database can read them again)
Journal.OPEN_HOURS = 24         -- an opportunity not acted on is forgotten after this
Journal.MAX_OVERFLOW = 500      -- overflow strings kept (then folded into one)

-- The record layout, version 1. Empty = unknown or not applicable (never 0
-- for unknown). Keep in step with the app (decisionjournal.FIELDS).
Journal.FIELDS = {
    "v",    -- journal version
    "d",    -- decision id <install>:<session>:<seq>
    "o",    -- opportunity id <install>:<session>:o<n>
    "op",   -- parent opportunity (the rest of a partly posted stack)
    "oat",  -- opportunity opened at
    "orv",  -- recommendation revisions while it was open
    "c",    -- character "Name-Realm"
    "t",    -- decision time
    "m",    -- market key
    "i",    -- item id
    "s",    -- suffix
    "b",    -- baseline candidate: cheapest other auction minus the price step (search done)
    "rk",   -- recommendation kind: POST / WAIT / VENDOR / DE / NONE
    "rp",   -- recommended price (copper per unit)
    "rd",   -- recommended listing hours
    "a",    -- action: POST (as recommended) / OVERRIDE
    "ap",   -- price posted
    "aq",   -- quantity posted
    "ad",   -- listing hours posted
    "ps",   -- the post's number in the post log (postSeq)
    "ex",   -- execution: posted / error:<text> / cancelled / expired / replaced
    "p",    -- chance shown for this exact decision (Data.ChanceFor), else empty
    "ph",   -- its hours
    "rc",   -- reason codes (Journal.Codes), comma-separated
    "av",   -- addon version
    "ah",   -- hash of the addon's pricing settings at the recommendation
    "x",    -- experiment arm (rules:old / rules:new)
    "ta",   -- the app's price file: generatedAt
    "ts",   -- newest statistics of the market in it (dataAt)
    "tc",   -- statistics computed at (app)
    "tp",   -- statistics published in the app at
    "tl",   -- the price file was loaded by this addon at (this session's load)
    "mv",   -- data format / app version / hash of the exported settings / app settings hash
    "ub",   -- other sellers' units below the recommended price (search done)
    "ue",   -- other sellers' units at the recommended price
    "uo",   -- your own units at the recommended price
    "dd",   -- usual units sold a day (the app's d24)
    "ag",   -- data age at the decision: t - ts (seconds)
    "sa",   -- search age at the decision (seconds)
}

-- Closed list of reason codes (extended only by adding): 06 §5, plus
-- FLOOR_RAISE, FLIP_RESALE, APP_QUEUE_PRICE and NEVER_BELOW (PR 6).
Journal.CODES = {
    "BASE_UNDERCUT", "APP_PRICE", "WALL", "WALL_CAPPED_P75", "FLOOR_WAIT", "RESERVE_WAIT",
    "CRAFT_FLOOR_WAIT", "CRAFT_FLOOR_RAISE", "GEAR_POST", "GEAR_VENDOR", "GEAR_DE", "GEAR_WAIT",
    "NO_DATA", "STALE_DATA", "SEARCH_INCOMPLETE", "USER_PRICE", "USER_MODE",
    "FLOOR_RAISE", "FLIP_RESALE", "APP_QUEUE_PRICE", "NEVER_BELOW",
}

-- Which code a reason of Data.Suggest (and of UI:ApplySuggestion) stands
-- for: the reasons are fixed sentences, matched in this order.
Journal.REASON_CODES = {
    { "^gear:", "GEAR_POST" },
    { "^Sell it to a vendor", "GEAR_VENDOR" },
    { "^Disenchant it", "GEAR_DE" },
    { "^Wait: the app's floor", "FLOOR_WAIT" },
    { "^Wait: your crafting cost", "CRAFT_FLOOR_WAIT" },
    { "the wall at", "WALL" },
    { "capped at the P75", "WALL_CAPPED_P75" },
    { "raised to the app's floor", "FLOOR_RAISE" },
    { "raised to your crafting cost", "CRAFT_FLOOR_RAISE" },
    { "your crafting cost", "CRAFT_FLOOR_RAISE" },
    { "never below the cheapest", "NEVER_BELOW" },
    { "raised by %d+ %%", "NEVER_BELOW" },
    { "undercut", "BASE_UNDERCUT" },
    { "app recommended price", "APP_PRICE" },
    { "app price for", "APP_PRICE" },
    { "app median sale price", "APP_PRICE" },
    { "resale", "FLIP_RESALE" },
    { "flip", "FLIP_RESALE" },
    { "sell queue", "APP_QUEUE_PRICE" },
    { "^No app price and no auctions", "NO_DATA" },
    { "still reading the auctions", "SEARCH_INCOMPLETE" },
}

-- What a reason sentence stands for, as up to 3 codes (nil: none known).
function Journal.Codes(reason, extra)
    local out, seen = {}, {}
    local function add(code)
        if code and not seen[code] and #out < 3 then
            seen[code] = true
            out[#out + 1] = code
        end
    end
    for _, code in ipairs(extra or {}) do
        add(code)
    end
    if type(reason) == "string" then
        for _, rule in ipairs(Journal.REASON_CODES) do
            if reason:find(rule[1]) then
                add(rule[2])
            end
        end
    end
    return #out > 0 and table.concat(out, ",") or nil
end

-- -- small helpers ----------------------------------------------------------------

local function Escape(v)
    if v == nil then
        return ""
    end
    local text = type(v) == "number" and (v == math.floor(v) and string.format("%d", v)
        or string.format("%.4f", v)) or tostring(v)
    return (text:gsub("%%", "%%25"):gsub("|", "%%7C"):gsub("\n", "%%0A"):gsub("\r", "%%0D"))
end
Journal.Escape = Escape

-- djb2 over a string, 8 hex digits (no bit library needed).
function Journal.Hash(text)
    local h = 5381
    for i = 1, #text do
        h = (h * 33 + text:byte(i)) % 4294967296
    end
    return string.format("%08x", h)
end

-- A table as sorted "key=value;" text (for the hashes).
local function Flat(t, keys)
    local parts = {}
    if type(t) ~= "table" then
        return tostring(t)
    end
    local names = keys or {}
    if not keys then
        for k in pairs(t) do
            names[#names + 1] = tostring(k)
        end
        table.sort(names)
    end
    for _, k in ipairs(names) do
        local v = t[k]
        parts[#parts + 1] = k .. "=" .. (type(v) == "table" and ("{" .. Flat(v) .. "}") or tostring(v))
    end
    return table.concat(parts, ";")
end

-- The addon settings a recommendation depends on.
Journal.PRICING_SETTINGS = { "priceMode", "undercutPercent", "sellWithin", "duration",
    "respectFloor", "neverBelowCheapest", "maxRaisePercent", "waitAboveCheapest" }

function Journal.SettingsHash(settings)
    return Journal.Hash(Flat(settings or {}, Journal.PRICING_SETTINGS))
end

-- The app's exported settings blocks (wall, gear, cut, objective).
function Journal.ExportHash(app)
    if not app then
        return nil
    end
    return Journal.Hash(Flat({ wall = app.wall, gear = app.gear, cut = app.cut,
                               objective = app.objective }))
end

-- -- state ---------------------------------------------------------------------------

Journal.seq = 0          -- decisions of this session
Journal.oseq = 0         -- opportunities of this session
Journal.session = nil
Journal.loadedAt = nil
Journal.acked = {}       -- record string -> true when the app has stored it
Journal.unacked = 0

local function DB()
    local db = ns.db
    if not db then
        return nil
    end
    local dj = db.dj
    if type(dj) ~= "table" then
        dj = {}
        db.dj = dj
    end
    dj.v = Journal.VERSION
    dj.ring = type(dj.ring) == "table" and dj.ring or {}
    dj.overflow = type(dj.overflow) == "table" and dj.overflow or {}
    dj.open = type(dj.open) == "table" and dj.open or {}
    return dj
end

local function NewInstall()
    local parts = {}
    for _ = 1, 4 do
        parts[#parts + 1] = string.format("%02x", math.random(0, 255))
    end
    return table.concat(parts) .. string.format("%x", (time and time() or 0) % 65536)
end

-- The id of a record string, and its install, session and seq.
function Journal.IdOf(record)
    local id = type(record) == "string" and record:match("^%d+|([^|]+)|") or nil
    if not id then
        return nil
    end
    local install, session, seq = id:match("^([^:]+):([^:]+):(%d+)$")
    return id, install, session, tonumber(seq)
end

local function Ranges(text)
    local out = {}
    for a, b in tostring(text or ""):gmatch("(%d+)%-?(%d*)") do
        out[#out + 1] = { tonumber(a), tonumber(b ~= "" and b or a) }
    end
    return out
end

-- Was this exact decision stored by the app? journalAck (in the app's
-- price file) lists, per install and session, the seq numbers stored in
-- its database after a durable commit: "1-57,59". An ack of another
-- install, an old or repeated ack, or one from a restored database only
-- lists fewer decisions: it never removes one the app has not stored.
function Journal.IsAcked(app, id)
    local _, install, session, seq = Journal.IdOf("1|" .. tostring(id) .. "|")
    local acks = app and type(app.journalAck) == "table" and app.journalAck[install] or nil
    local text = type(acks) == "table" and acks[session] or nil
    if not (text and seq) then
        return false
    end
    for _, r in ipairs(Ranges(text)) do
        if seq >= r[1] and seq <= r[2] then
            return true
        end
    end
    return false
end

-- At load: a new session, and the decisions the app has stored are marked
-- (the oldest of them dropped, see KEEP_ACKED); nothing else is removed.
function Journal.Start(now)
    local dj = DB()
    if not dj then
        return
    end
    now = now or time()
    if type(dj.install) ~= "string" or dj.install == "" then
        dj.install = NewInstall()
    end
    dj.loads = (tonumber(dj.loads) or 0) + 1
    Journal.session = string.format("%x-%x-%02x", now, dj.loads % 4096, math.random(0, 255))
    Journal.seq, Journal.oseq = 0, 0
    Journal.loadedAt = now
    Journal.warned = nil
    local app = ns.Data and ns.Data:App() or nil
    local function At(record)   -- field 8: the decision time
        return tonumber(record:match("^%d+|[^|]*|[^|]*|[^|]*|[^|]*|[^|]*|[^|]*|(%d+)|")) or 0
    end
    local isAcked, acked = {}, {}
    for i, record in ipairs(dj.ring) do
        local id = Journal.IdOf(record)
        isAcked[i] = id ~= nil and Journal.IsAcked(app, id)
        if isAcked[i] then
            acked[#acked + 1] = i
        end
    end
    -- the newest stored ones stay a while (KEEP_ACKED, KEEP_ACKED_DAYS)
    local keep = {}
    for n = math.max(1, #acked - Journal.KEEP_ACKED + 1), #acked do
        local i = acked[n]
        if now - At(dj.ring[i]) <= Journal.KEEP_ACKED_DAYS * 86400 then
            keep[i] = true
        end
    end
    local ring = {}
    Journal.acked, Journal.unacked = {}, 0
    for i, record in ipairs(dj.ring) do
        if not isAcked[i] then
            ring[#ring + 1] = record             -- never removed before the app stored it
            Journal.unacked = Journal.unacked + 1
        elseif keep[i] then
            ring[#ring + 1] = record
            Journal.acked[record] = true
        end
    end
    dj.ring = ring
    -- opportunities not acted on for a day are forgotten (PR 8 records them)
    for key, text in pairs(dj.open) do
        local at = tonumber(tostring(text):match("^[^|]*|(%d+)|"))
        if not at or now - at > Journal.OPEN_HOURS * 3600 then
            dj.open[key] = nil
        end
    end
end

-- Share of CAP waiting for the app's import (0..1+).
function Journal.Fill()
    return (Journal.unacked or 0) / Journal.CAP
end

-- For the load line: nil when below the warning level.
function Journal.LoadPart()
    local fill = Journal.Fill()
    if fill >= 1 then
        return string.format("|cffff6060decision journal full (%d waiting): import in the app|r",
            Journal.unacked)
    elseif fill >= Journal.WARN then
        return string.format("|cffffd200decision journal %d %% full: import in the app|r",
            math.floor(fill * 100))
    end
    return nil
end

local function Overflow(dj, seq, cause)
    local key = Journal.session .. "|"
    local last = dj.overflow[#dj.overflow]
    if last and last:sub(1, #key) == key then
        local from, to, n, c = last:match("^[^|]+|(%d+)|(%d+)|(%d+)|(.*)$")
        if from and tonumber(to) == seq - 1 and c == cause then
            dj.overflow[#dj.overflow] = string.format("%s%s|%d|%d|%s", key, from, seq,
                tonumber(n) + 1, cause)
            return
        end
    end
    dj.overflow[#dj.overflow + 1] = string.format("%s%d|%d|1|%s", key, seq, seq, cause)
    if #dj.overflow > Journal.MAX_OVERFLOW then
        -- folded, never dropped: the oldest two become one line of their count
        local a = table.remove(dj.overflow, 1)
        local b = table.remove(dj.overflow, 1)
        local n = (tonumber(a:match("|(%d+)|[^|]*$")) or 0) + (tonumber(b:match("|(%d+)|[^|]*$")) or 0)
        table.insert(dj.overflow, 1, string.format("*|0|0|%d|folded", n))
    end
end

-- -- opportunities -------------------------------------------------------------------

local function OpenKey(item)
    local market = ns.Data and (ns.Data:CurrentMarket()) or "?"
    return table.concat({ ns.CharKey(), market or "?", tostring(item.itemID), item.suffix or "" }, "|")
end

-- The recommendation shown for `item` changed (UI:ApplySuggestion): opens
-- the opportunity the first time, else counts a revision. A re-selection,
-- a tab switch or a /reload with the same price is the same opportunity.
function Journal.Evaluated(item, price, now)
    local ok, err = pcall(function()
        local dj = DB()
        if not (dj and item and Journal.session) then
            return
        end
        now = now or time()
        local key = OpenKey(item)
        local text = dj.open[key]
        if text then
            local id, at, rev, parent, last = tostring(text):match("^([^|]*)|(%d+)|(%d+)|([^|]*)|(.*)$")
            if id and now - tonumber(at) <= Journal.OPEN_HOURS * 3600 then
                if last ~= tostring(price or "") then
                    dj.open[key] = string.format("%s|%s|%d|%s|%s", id, at, tonumber(rev) + 1, parent,
                        tostring(price or ""))
                end
                return
            end
        end
        Journal.oseq = Journal.oseq + 1
        local id = string.format("%s:%s:o%d", dj.install, Journal.session, Journal.oseq)
        local parent = dj.rest and dj.rest[key] or ""
        if dj.rest then
            dj.rest[key] = nil
        end
        dj.open[key] = string.format("%s|%d|0|%s|%s", id, now, parent, tostring(price or ""))
    end)
    if not ok then
        Journal.errors = (Journal.errors or 0) + 1
        Journal.lastError = tostring(err)
    end
end

-- -- the decision ----------------------------------------------------------------------

local function HoursOf(index)
    return ns.Data.HOURS_OF_INDEX[index]
end

-- What a decision needs that is only known when you click Post (the
-- recommendation itself comes with `rec`, captured when it was shown).
function Journal.Capture(p, rec, now)
    local ok, ctx = pcall(function()
        now = now or time()
        local item = p.item
        local entry = item and item.entry
        local app = ns.Data:App()
        local market = ns.Data:CurrentMarket()
        local m = app and app.markets and app.markets[market] or nil
        local prov = app and type(app.prov) == "table" and app.prov or {}
        local c = { t = now, m = market, i = item.itemID, s = item.suffix ~= "" and item.suffix or nil }
        rec = rec or {}
        c.rk, c.rp = rec.kind or "NONE", rec.price
        c.rd = HoursOf(ns.Data.DurationIndex({ sellWithin = ns.settings.sellWithin, duration = 0 }, entry))
        c.ap, c.aq, c.ad = p.unitPrice, p.quantity, HoursOf(p.duration)
        local override = c.rp == nil or c.ap ~= c.rp or (c.rd and c.ad ~= c.rd)
        c.a = override and "OVERRIDE" or "POST"
        local extra = {}
        if override and c.rp and c.ap ~= c.rp then
            extra[#extra + 1] = "USER_PRICE"
        end
        if (ns.settings.priceMode or "smart") ~= "smart" then
            extra[#extra + 1] = "USER_MODE"
        end
        if rec.stale then
            extra[#extra + 1] = "STALE_DATA"
        end
        c.rc = Journal.Codes(rec.reason, extra)
        -- the chance shown for exactly this decision, or nothing (PR 4 rule)
        local hours = ns.settings.sellWithin or 8
        local chance = ns.Data.ChanceFor(entry, c.ap, c.aq, hours, c.ad)
        if chance then
            c.p, c.ph = chance, hours
        end
        c.av, c.ah = ns.VERSION, Journal.SettingsHash(ns.settings)
        c.x = entry and (entry.abOld == 1 and "rules:old" or (entry.abOld == 0 and "rules:new" or nil)) or nil
        c.ta, c.ts = app and app.generatedAt or nil, m and m.dataAt or nil
        c.tc, c.tp, c.tl = prov.computedAt, prov.publishedAt, Journal.loadedAt
        c.mv = app and table.concat({ tostring(app.formatVersion or ""), tostring(prov.appVersion or ""),
            Journal.ExportHash(app) or "", tostring(prov.settingsHash or "") }, "/") or nil
        -- the search already on screen: nothing is asked of the server
        local s = ns.Search.current
        if s and s.state == "done" and s.item and s.item.key == item.key then
            local lowest = ns.Data.LowestCompetitor(s.auctions)
            c.b = lowest and ns.Data.Undercut(lowest, 0) or nil
            if c.rp then
                local below, same, own = 0, 0, 0
                for _, a in ipairs(s.auctions or {}) do
                    local qty, unit = a.quantity or 0, a.unitPrice
                    if unit and a.mine and unit == c.rp then
                        own = own + qty
                    elseif unit and not a.mine and unit < c.rp then
                        below = below + qty
                    elseif unit and not a.mine and unit == c.rp then
                        same = same + qty
                    end
                end
                c.ub, c.ue, c.uo = below, same, own
            end
            c.sa = s.at and (now - s.at) or nil
        end
        c.dd = entry and tonumber(entry.d24) or nil
        c.ag = c.ts and c.ts > 0 and (now - c.ts) or nil
        -- the opportunity it closes
        local dj = DB()
        local key = OpenKey(item)
        local text = dj and dj.open[key]
        local id, at, rev, parent = tostring(text or ""):match("^([^|]*)|(%d+)|(%d+)|([^|]*)|")
        if not id then
            Journal.Evaluated(item, c.rp, now)
            text = dj and dj.open[key]
            id, at, rev, parent = tostring(text or ""):match("^([^|]*)|(%d+)|(%d+)|([^|]*)|")
        end
        c.o, c.oat, c.orv = id, tonumber(at), tonumber(rev)
        c.op = parent ~= "" and parent or nil
        c.key = key
        return c
    end)
    if ok then
        return ctx
    end
    Journal.errors = (Journal.errors or 0) + 1
    Journal.lastError = tostring(ctx)
    return { failed = true }
end

-- The record string of a captured decision.
function Journal.Record(c)
    local values = {}
    for i, name in ipairs(Journal.FIELDS) do
        values[i] = Escape(c[name])
    end
    return table.concat(values, "|")
end

-- Writes the decision of post `p` with its execution result. Never raises.
function Journal.Write(p, exec, now)
    local ok, err = pcall(function()
        local dj = DB()
        if not (dj and Journal.session) then
            return
        end
        local c = p.journal
        if not c or c.written then
            return
        end
        c.written = true
        Journal.seq = Journal.seq + 1
        local seq = Journal.seq
        if c.failed then
            Overflow(dj, seq, "capture")
            return
        end
        c.v = Journal.VERSION
        c.d = string.format("%s:%s:%d", dj.install, Journal.session, seq)
        c.c = ns.CharKey()
        c.ex = exec
        c.ps = p.postSeq
        local built, record = pcall(Journal.Record, c)
        if not built then
            Overflow(dj, seq, "serialize")
            Journal.errors = (Journal.errors or 0) + 1
            Journal.lastError = tostring(record)
            return
        end
        if Journal.unacked >= Journal.CAP then
            -- full: never a post blocked, never an unimported record removed
            Overflow(dj, seq, "full")
        else
            dj.ring[#dj.ring + 1] = record
            Journal.unacked = Journal.unacked + 1
        end
        -- the posted quantity closes the opportunity; the rest of the stack
        -- opens a new one (its parent) when it is next evaluated
        if exec == "posted" and c.key then
            dj.open[c.key] = nil
            local left = p.item and p.item.count and p.quantity and p.item.count - p.quantity or 0
            if left > 0 and c.o then
                dj.rest = type(dj.rest) == "table" and dj.rest or {}
                dj.rest[c.key] = c.o
            end
        end
        local fill = Journal.Fill()
        if fill >= Journal.WARN and not Journal.warned then
            Journal.warned = true
            ns.Print(Journal.LoadPart() or "")
        end
    end)
    if not ok then
        Journal.errors = (Journal.errors or 0) + 1
        Journal.lastError = tostring(err)
    end
end

-- /pbf journal
function Journal.StatusLines()
    local dj = ns.db and ns.db.dj or {}
    local lines = {}
    lines[#lines + 1] = string.format("Decision journal: %d waiting for import of %d, %d kept after"
        .. " import, %d overflow line(s), %d open opportunity(ies), session %s, %d errors%s.",
        Journal.unacked or 0, Journal.CAP, #(dj.ring or {}) - (Journal.unacked or 0),
        #(dj.overflow or {}), (function()
            local n = 0
            for _ in pairs(dj.open or {}) do
                n = n + 1
            end
            return n
        end)(), tostring(Journal.session), Journal.errors or 0,
        Journal.lastError and (" (last: " .. Journal.lastError .. ")") or "")
    local part = Journal.LoadPart()
    if part then
        lines[#lines + 1] = part
    end
    return lines
end

ns.On("DB_READY", function()
    local ok, err = pcall(Journal.Start)
    if not ok then
        Journal.errors = (Journal.errors or 0) + 1
        Journal.lastError = tostring(err)
    end
end)

ns.On("AH_SHOW", function()
    if Journal.Fill() >= 1 then
        ns.Print(Journal.LoadPart())
    end
end)
