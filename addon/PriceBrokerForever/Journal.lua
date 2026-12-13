-- Price Broker Forever: the decision journal (Phase 0 PR 6, MVP).
--
-- Each post made from the Price Broker tab is written down as one decision:
-- the recommendation as it was shown (captured once, when it was produced,
-- and never changed afterwards), what you did (POST at the recommendation,
-- or OVERRIDE), and how far the game is known to have carried it out. The
-- app imports the records (Import in-game) and tells the addon, in its next
-- price file, which ones it has stored; only those are ever removed here.
--
-- The journal only records. It never changes a price, never blocks or
-- delays a post, and any error inside it is caught and counted.
--
-- Execution evidence (review P0-17) is recorded only as far as it goes:
--   captured   the decision (Journal.Capture, before anything is sent)
--   sent       the post call returned without error (NOT a listing seen)
--   error:...  the call itself failed; cancelled / expired / replaced: the
--              game's confirmation dialog was not accepted (never sent)
-- and later, as separate execution records (E1|...):
--   confirmed  AUCTION_HOUSE_AUCTION_CREATED arrived while this post was the
--              only one waiting and nothing else posted (idMatch "single")
--   failed     the auction house showed an error while this post was the
--              only one waiting and no purchase or foreign post was open
--   unknown    an event that cannot be attributed to this post alone, no
--              event within Post.ID_WINDOW seconds, or a /reload first
--
-- Storage (SavedVariables PriceBrokerForeverDB.dj), sized for the 262,143
-- constants a Lua chunk may hold (in-game case I-04):
--   ring      one string per record (decisions: Journal.FIELDS; execution
--             records: Journal.EXEC_FIELDS), "|"-separated, "%"-escaped
--   overflow  one string per run of records that could not be written
--             (journal full, a record that could not be built):
--             "<session id>|<first seq>|<last seq>|<count>|<cause>"
--   open      the opportunity of each (character, market, item, suffix)
--             evaluated and not posted yet, one string each
--   waiting   decisions sent and not yet confirmed, failed or unknown
--   install   a random id of this saved file (kept for good)
--
-- Identity: a record is "<install>:<session>:<seq>". A new session starts
-- at every load of the addon (login or /reload) with the login time, a load
-- counter and a random part, and seq counts the records of that session
-- from 1 (decisions and execution records share it). The decision id is
-- made before the post is sent and written into the post log entry
-- (postLog[n].decision), so the app links the two explicitly. The auction
-- id is never part of an id.
local _, ns = ...

local Journal = {}
ns.Journal = Journal

Journal.VERSION = 1             -- record layout (Journal.FIELDS, Journal.EXEC_FIELDS)
Journal.CAP = 2000              -- records kept waiting for the app's import
Journal.WARN = 0.75             -- share of CAP that warns
Journal.KEEP_ACKED = 500        -- records already stored by the app kept here a while
Journal.KEEP_ACKED_DAYS = 7     --   (a restored app database can read them again)
Journal.OPEN_HOURS = 24         -- an opportunity not acted on is forgotten after this
Journal.MAX_OVERFLOW = 500      -- overflow strings kept (then folded into one)

-- The decision record, version 1. Empty = unknown or not applicable (never
-- 0 for unknown). Keep in step with the app (decisionjournal.FIELDS).
Journal.FIELDS = {
    "v",    -- journal version
    "d",    -- decision id <install>:<session>:<seq>
    "o",    -- opportunity id <install>:<session>:o<n>
    "op",   -- parent opportunity (the rest of a partly posted stack)
    "oat",  -- opportunity opened at
    "orv",  -- recommendation revisions while it was open
    "c",    -- character "Name-Realm"
    "t",    -- decision time (click on Post)
    "m",    -- market key
    "i",    -- item id
    "s",    -- suffix
    "b",    -- baseline candidate: cheapest other auction minus the price step (search done)
    -- the recommendation, one observation captured when it was produced
    "rt",   -- recommendation produced at
    "rk",   -- kind: POST / WAIT / VENDOR / DE / NONE
    "rp",   -- price (copper per unit)
    "rd",   -- listing hours shown with it
    "rq",   -- units, only when the recommendation has a quantity (sell queue)
    "rm",   -- price mode then
    "rh",   -- hash of the addon's pricing settings then
    "rc",   -- reason codes (Journal.Codes), comma-separated
    -- what you did
    "a",    -- POST (as recommended) / OVERRIDE
    "ap",   -- price posted
    "aq",   -- quantity posted
    "ad",   -- listing hours posted
    "am",   -- price mode at the click
    "ah",   -- hash of the addon's pricing settings at the click
    "ps",   -- the post's number in the post log (postSeq)
    "ex",   -- sent / error:<text> / cancelled / expired / replaced
    "p",    -- chance shown for this exact decision (Data.ChanceFor), else empty
    "ph",   -- its hours
    "av",   -- addon version
    "x",    -- experiment arm (rules:old / rules:new)
    -- the data and policy the recommendation came from (at rt)
    "ta",   -- the app's price file: generatedAt
    "ts",   -- newest statistics of the market in it (dataAt)
    "tc",   -- the market's statistics computed at (its own run)
    "tp",   -- the market's statistics published in the app at
    "tl",   -- the price file was loaded by this addon at (this session's load)
    "mv",   -- data format / app version / exported settings hash / market run settings hash
    -- the search already on screen at the click (nothing searched for it)
    "ub",   -- other sellers' units below the recommended price
    "ue",   -- other sellers' units at the recommended price
    "uo",   -- your own units at the recommended price
    "dd",   -- usual units sold a day (the app's d24)
    "ag",   -- data age at the decision: t - ts (seconds)
    "sa",   -- search age at the decision (seconds)
}

-- The execution record ("E" + version): later evidence of a sent decision.
Journal.EXEC_FIELDS = {
    "v",    -- "E1"
    "e",    -- record id <install>:<session>:<seq>
    "d",    -- the decision it is about
    "t",    -- when the evidence came
    "r",    -- confirmed / failed / unknown
    "id",   -- auction id (confirmed, or the event that could not be attributed)
    "mt",   -- how it was attributed (single / same / fifo / foreign / error / timeout / reload)
    "dt",   -- detail
}

-- Closed list of reason codes (extended only by adding): 06 §5, plus
-- FLOOR_RAISE, FLIP_RESALE, APP_QUEUE_PRICE, NEVER_BELOW (PR 6) and
-- USER_DURATION, USER_QUANTITY, SETTINGS_CHANGED (review P1-20).
Journal.CODES = {
    "BASE_UNDERCUT", "APP_PRICE", "WALL", "WALL_CAPPED_P75", "FLOOR_WAIT", "RESERVE_WAIT",
    "CRAFT_FLOOR_WAIT", "CRAFT_FLOOR_RAISE", "GEAR_POST", "GEAR_VENDOR", "GEAR_DE", "GEAR_WAIT",
    "NO_DATA", "STALE_DATA", "SEARCH_INCOMPLETE", "USER_PRICE", "USER_MODE",
    "FLOOR_RAISE", "FLIP_RESALE", "APP_QUEUE_PRICE", "NEVER_BELOW",
    "USER_DURATION", "USER_QUANTITY", "SETTINGS_CHANGED",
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

Journal.seq = 0          -- records of this session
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
    dj.waiting = type(dj.waiting) == "table" and dj.waiting or {}
    return dj
end

local function NewInstall()
    local parts = {}
    for _ = 1, 4 do
        parts[#parts + 1] = string.format("%02x", math.random(0, 255))
    end
    return table.concat(parts) .. string.format("%x", (time and time() or 0) % 65536)
end

-- Is new capture on (/pbf journal off|on)? Off never touches what is waiting.
function Journal.CaptureOn()
    return not (ns.settings and ns.settings.journalCapture == false)
end

-- The id of a record string (decision or execution record), and its
-- install, session and seq.
function Journal.IdOf(record)
    local id = type(record) == "string" and record:match("^E?%d+|([^|]+)|") or nil
    if not id then
        return nil
    end
    local install, session, seq = id:match("^([^:]+):([^:]+):(%d+)$")
    return id, install, session, tonumber(seq)
end

-- The time of a record (decision: field 8; execution record: field 4).
local function At(record)
    if record:sub(1, 1) == "E" then
        return tonumber(record:match("^E%d+|[^|]*|[^|]*|(%d+)|")) or 0
    end
    return tonumber(record:match("^%d+|[^|]*|[^|]*|[^|]*|[^|]*|[^|]*|[^|]*|(%d+)|")) or 0
end

local function Ranges(text)
    local out = {}
    for a, b in tostring(text or ""):gmatch("(%d+)%-?(%d*)") do
        out[#out + 1] = { tonumber(a), tonumber(b ~= "" and b or a) }
    end
    return out
end

-- Was this exact record stored by the app? journalAck (in the app's price
-- file) lists, per install and session, the seq numbers stored in its
-- database after a durable commit: "1-57,59". An ack of another install, an
-- old or repeated ack, or one from a restored database only lists fewer
-- records: it never removes one the app has not stored. The app leaves out
-- of it any id stored with conflicting contents (review P0-19).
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

-- Appends one record string (or counts it as overflow when the journal is
-- full). Never removes a record.
local function Append(dj, seq, record)
    if Journal.unacked >= Journal.CAP then
        Overflow(dj, seq, "full")   -- never a post blocked, never an unimported record removed
        return false
    end
    dj.ring[#dj.ring + 1] = record
    Journal.unacked = Journal.unacked + 1
    local fill = Journal.Fill()
    if fill >= Journal.WARN and not Journal.warned then
        Journal.warned = true
        ns.Print(Journal.LoadPart() or "")
    end
    return true
end

local function NextId(dj)
    Journal.seq = Journal.seq + 1
    return string.format("%s:%s:%d", dj.install, Journal.session, Journal.seq), Journal.seq
end

-- An execution record of decision `decision`: result confirmed / failed /
-- unknown (review P0-17). Never raises.
function Journal.Evidence(decision, result, auctionID, method, detail, now)
    local ok, err = pcall(function()
        local dj = DB()
        if not (dj and Journal.session and decision) then
            return
        end
        now = now or time()
        dj.waiting[decision] = nil
        local id, seq = NextId(dj)
        local values = { "E" .. Journal.VERSION, id, decision, now, result, auctionID, method, detail }
        local built, record = pcall(function()
            local out = {}
            for i = 1, #Journal.EXEC_FIELDS do
                out[i] = Journal.Escape(values[i])
            end
            return table.concat(out, "|")
        end)
        if not built then
            Overflow(dj, seq, "serialize")
            Journal.errors = (Journal.errors or 0) + 1
            Journal.lastError = tostring(record)
            return
        end
        Append(dj, seq, record)
    end)
    if not ok then
        Journal.errors = (Journal.errors or 0) + 1
        Journal.lastError = tostring(err)
    end
end

-- Sent decisions with no attributable evidence after Post.ID_WINDOW seconds
-- (or all of them: `all`, at a new session) become unknown.
function Journal.Sweep(now, all)
    local dj = DB()
    if not (dj and Journal.session) then
        return
    end
    now = now or time()
    local window = ns.Post and ns.Post.ID_WINDOW or 60
    local due = {}
    for decision, at in pairs(dj.waiting) do
        if all or now - (tonumber(at) or 0) > window then
            due[#due + 1] = decision
        end
    end
    table.sort(due)
    for _, decision in ipairs(due) do
        Journal.Evidence(decision, "unknown", nil, all and "reload" or "timeout",
            all and "a /reload or logout came before any attributable evidence"
            or "no attributable creation event within " .. window .. " s", now)
    end
end

-- The decisions sent and still waiting (oldest first), sent within the window.
local function Waiting(dj, now)
    local window = ns.Post and ns.Post.ID_WINDOW or 60
    local out = {}
    for decision, at in pairs(dj.waiting) do
        if now - (tonumber(at) or 0) <= window then
            out[#out + 1] = decision
        end
    end
    return out
end

-- The auction house showed an error (AUCTION_HOUSE_SHOW_ERROR): it is the
-- answer to our post only when exactly one post of ours is waiting and no
-- purchase or foreign post could be the one refused.
function Journal.AuctionError(code, now)
    local dj = DB()
    if not (dj and Journal.session) then
        return
    end
    now = now or time()
    local waiting = Waiting(dj, now)
    local buy = ns.Buy and (ns.Buy.inflight or ns.Buy.pending)
    local foreign = ns.Post and ns.Post.foreignAt
        and now - ns.Post.foreignAt <= (ns.Post.ID_WINDOW or 60)
    if #waiting == 1 and not buy and not foreign then
        Journal.Evidence(waiting[1], "failed", nil, "error",
            "AUCTION_HOUSE_SHOW_ERROR " .. tostring(code or ""), now)
    end
end

-- The game named a created auction and Post.NoteAuctionID gave it to the
-- post log entry `e` (how sure: `match`). Only "single" confirms.
function Journal.Created(e, auctionID, match, now)
    if not (e and e.decision) then
        return
    end
    local dj = DB()
    if not (dj and dj.waiting[e.decision]) then
        return
    end
    if match == "single" then
        Journal.Evidence(e.decision, "confirmed", auctionID, match, nil, now)
    else
        Journal.Evidence(e.decision, "unknown", auctionID, match,
            "a created auction arrived but could be another post (" .. tostring(match) .. ")", now)
    end
end

-- At load: a new session; the records the app has stored are marked (the
-- oldest of them dropped, see KEEP_ACKED); nothing else is removed.
function Journal.Start(now)
    local dj = DB()
    if not dj then
        return
    end
    now = now or time()
    if type(dj.install) ~= "string" or dj.install == "" then
        dj.install = NewInstall()
    end
    dj.activatedAt = tonumber(dj.activatedAt) or now   -- first load with the journal
    dj.loads = (tonumber(dj.loads) or 0) + 1
    Journal.session = string.format("%x-%x-%02x", now, dj.loads % 4096, math.random(0, 255))
    Journal.seq, Journal.oseq = 0, 0
    Journal.loadedAt = now
    Journal.warned = nil
    local app = ns.Data and ns.Data:App() or nil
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
    -- posts sent in an earlier session never got evidence: unknown
    Journal.Sweep(now, true)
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
    elseif not Journal.CaptureOn() then
        return "|cffffd200decision journal off (/pbf journal on)|r"
    end
    return nil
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
        if not (dj and item and Journal.session and Journal.CaptureOn()) then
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

-- -- the recommendation ---------------------------------------------------------------

local function HoursOf(index)
    return ns.Data.HOURS_OF_INDEX[index]
end

local function Freeze(t)
    return setmetatable({}, { __index = t, __newindex = function()
        error("a recorded recommendation does not change", 2)
    end, __metatable = false })
end

-- The recommendation as it is shown now, one observation (review P1-20):
-- when, kind, price, listing time, units only when the recommendation has
-- them (`rec.quantity`, e.g. the sell queue), the settings and the data it
-- came from. Returned read-only; a new recommendation is a new observation.
function Journal.Recommend(item, rec, now)
    local ok, out = pcall(function()
        now = now or time()
        rec = rec or {}
        local entry = item and item.entry
        local app = ns.Data:App()
        local market = ns.Data:CurrentMarket()
        local m = app and app.markets and app.markets[market] or nil
        local prov = app and type(app.prov) == "table" and app.prov or {}
        local r = { rt = now, rk = rec.kind or "NONE", rp = rec.price, rq = rec.quantity }
        r.rd = HoursOf(ns.Data.DurationIndex(ns.settings, entry))
        r.rm = ns.settings.priceMode or "smart"
        r.rh = Journal.SettingsHash(ns.settings)
        local extra = {}
        if r.rm ~= "smart" then
            extra[#extra + 1] = "USER_MODE"
        end
        if (ns.settings.duration or 0) ~= 0
            and HoursOf(ns.Data.DurationIndex({ sellWithin = ns.settings.sellWithin, duration = 0 }, entry)) ~= r.rd then
            extra[#extra + 1] = "USER_DURATION"
        end
        if rec.stale then
            extra[#extra + 1] = "STALE_DATA"
        end
        r.codes = extra
        r.reason = rec.reason
        r.x = entry and (entry.abOld == 1 and "rules:old" or (entry.abOld == 0 and "rules:new" or nil)) or nil
        r.ta, r.ts = app and app.generatedAt or nil, m and m.dataAt or nil
        -- the market's own statistics run (review P1-22); nil when the app does not know it
        r.tc, r.tp = m and m.computedAt or nil, m and m.publishedAt or nil
        r.tl = Journal.loadedAt
        r.mv = app and table.concat({ tostring(app.formatVersion or ""), tostring(prov.appVersion or ""),
            Journal.ExportHash(app) or "", tostring(m and m.settingsHash or ""),
            tostring(m and m.runId or "") }, "/") or nil
        r.dd = entry and tonumber(entry.d24) or nil
        r.market = market
        return Freeze(r)
    end)
    if ok then
        return out
    end
    Journal.errors = (Journal.errors or 0) + 1
    Journal.lastError = tostring(out)
    return nil
end

-- -- the decision ----------------------------------------------------------------------

-- The decision of post `p` at the click on Post: its id (made now, before
-- anything is sent), the recommendation `rec` as captured when shown, and
-- what you did. Returns nil when capture is off (/pbf journal off).
function Journal.Capture(p, rec, now)
    local dj = DB()
    if not (dj and Journal.session and Journal.CaptureOn()) then
        return nil
    end
    local id, seq = NextId(dj)
    local ok, ctx = pcall(function()
        now = now or time()
        local item = p.item
        local entry = item and item.entry
        local c = { d = id, seq = seq, t = now, m = ns.Data:CurrentMarket(), i = item.itemID,
                    s = item.suffix ~= "" and item.suffix or nil }
        rec = rec or {}
        for _, k in ipairs({ "rt", "rk", "rp", "rd", "rq", "rm", "rh", "x", "ta", "ts", "tc", "tp",
                             "tl", "mv", "dd" }) do
            c[k] = rec[k]
        end
        c.rk = c.rk or "NONE"
        c.ap, c.aq, c.ad = p.unitPrice, p.quantity, HoursOf(p.duration)
        c.am, c.ah = ns.settings.priceMode or "smart", Journal.SettingsHash(ns.settings)
        -- OVERRIDE: anything else than the recommendation as it was shown
        local codes = {}
        if c.rp and c.ap ~= c.rp then
            codes[#codes + 1] = "USER_PRICE"
        end
        if c.rd and c.ad ~= c.rd then
            codes[#codes + 1] = "USER_DURATION"
        end
        if c.rq and c.aq ~= c.rq then
            codes[#codes + 1] = "USER_QUANTITY"
        end
        if c.rh and c.ah ~= c.rh then
            codes[#codes + 1] = "SETTINGS_CHANGED"
        end
        local override = c.rk ~= "POST" or c.rp == nil or #codes > 0
        c.a = override and "OVERRIDE" or "POST"
        for _, code in ipairs(rec.codes or {}) do
            codes[#codes + 1] = code
        end
        c.rc = Journal.Codes(rec.reason, codes)
        -- the chance shown for exactly this decision, or nothing (PR 4 rule)
        local hours = ns.settings.sellWithin or 8
        local chance = ns.Data.ChanceFor(entry, c.ap, c.aq, hours, c.ad)
        if chance then
            c.p, c.ph = chance, hours
        end
        c.av = ns.VERSION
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
        c.ag = c.ts and c.ts > 0 and (now - c.ts) or nil
        -- the opportunity it closes
        local key = OpenKey(item)
        local text = dj.open[key]
        local oid, at, rev, parent = tostring(text or ""):match("^([^|]*)|(%d+)|(%d+)|([^|]*)|")
        if not oid then
            Journal.Evaluated(item, c.rp, now)
            text = dj.open[key]
            oid, at, rev, parent = tostring(text or ""):match("^([^|]*)|(%d+)|(%d+)|([^|]*)|")
        end
        c.o, c.oat, c.orv = oid, tonumber(at), tonumber(rev)
        c.op = parent ~= "" and parent or nil
        c.key = key
        return c
    end)
    if ok then
        return ctx
    end
    Journal.errors = (Journal.errors or 0) + 1
    Journal.lastError = tostring(ctx)
    return { failed = true, d = id, seq = seq }
end

-- The record string of a captured decision.
function Journal.Record(c)
    local values = {}
    for i, name in ipairs(Journal.FIELDS) do
        values[i] = Journal.Escape(c[name])
    end
    return table.concat(values, "|")
end

-- Writes the decision of post `p` with what is known of its execution:
-- sent / error:<text> / cancelled / expired / replaced. Never raises.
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
        local seq = c.seq
        if c.failed then
            Overflow(dj, seq, "capture")
            return
        end
        c.v = Journal.VERSION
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
        Append(dj, seq, record)
        if exec == "sent" then
            dj.waiting[c.d] = now or time()
            -- the posted quantity closes the opportunity; the rest of the stack
            -- opens a new one (its parent) when it is next evaluated
            if c.key then
                dj.open[c.key] = nil
                local left = p.item and p.item.count and p.quantity and p.item.count - p.quantity or 0
                if left > 0 and c.o then
                    dj.rest = type(dj.rest) == "table" and dj.rest or {}
                    dj.rest[c.key] = c.o
                end
            end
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
    local function Count(t)
        local n = 0
        for _ in pairs(t or {}) do
            n = n + 1
        end
        return n
    end
    local lines = {}
    lines[#lines + 1] = string.format("Decision journal %s: %d waiting for import of %d, %d kept after"
        .. " import, %d overflow line(s), %d open opportunity(ies), %d post(s) waiting for evidence,"
        .. " session %s, %d errors%s.",
        Journal.CaptureOn() and "on" or "OFF (/pbf journal on)",
        Journal.unacked or 0, Journal.CAP, #(dj.ring or {}) - (Journal.unacked or 0),
        #(dj.overflow or {}), Count(dj.open), Count(dj.waiting), tostring(Journal.session),
        Journal.errors or 0, Journal.lastError and (" (last: " .. Journal.lastError .. ")") or "")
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
    pcall(Journal.Sweep)
    if Journal.Fill() >= 1 then
        ns.Print(Journal.LoadPart())
    end
end)

ns.On("AH_CLOSED", function()
    pcall(Journal.Sweep)
end)

ns.On("AUCTION_CREATED", function()
    pcall(Journal.Sweep)
end)

ns.RegisterEvent("AUCTION_HOUSE_SHOW_ERROR", function(_, code)
    pcall(Journal.AuctionError, code)
end)
