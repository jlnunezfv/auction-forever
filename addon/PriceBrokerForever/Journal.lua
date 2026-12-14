-- Price Broker Forever: the decision journal (Phase 0 PR 6 MVP, PR 8 full
-- decision coverage).
--
-- Every item you look at in the Price Broker tab opens an opportunity (one
-- per character, market, item and suffix). It stays the same opportunity
-- across re-selection, search refresh, tab switch, closing and reopening the
-- auction house and /reload, and it ends with exactly one record:
--
--   explicit   POST / OVERRIDE (a post from the tab), VENDOR (the item used
--              at an open merchant: the game's sell click), DISENCHANT (the
--              Disenchant spell sent on it). What you did, never more.
--   inferred   WAIT / NONE: nothing was done for INFER_HOURS since the last
--              look (or OPEN_HOURS since it opened) and the units were still
--              in the bags: you held them. WAIT when a recommendation was
--              shown for them, NONE when none could be given. Never a choice
--              you made: only that you did not act.
--   unknown    UNRESOLVED: the units left the bags with no action this
--              addon saw (mail, bank, trade, crafting, destroy...: never
--              called a sale), the opportunity of another character expired
--              unseen, or it was evicted from a full table of open ones.
--
-- A recommendation (rk) is what was shown; it never stands for what you did.
-- How far the game carried out an explicit action comes later, as an
-- execution record: confirmed / failed / unknown / reversed (a vendor sale
-- bought back). Units are kept per opportunity: when it opened (oq0), added
-- (qa) and gone with no action seen (bl) while it was open, and at its end
-- (oq). An action on part of the units opens the rest as a new opportunity
-- whose parent is the first; every opportunity names the previous one of the
-- same character, market and item (ob).
--
-- The app imports the records (Import in-game) and tells the addon, in its
-- next price file, which ones it has stored; only those are ever removed here.
--
-- The journal only records. It never changes a price, never blocks or
-- delays a post, a vendor sale or a spell, and any error inside it is caught
-- and counted.
--
-- Execution evidence of a post (review P0-17) is recorded only as far as it
-- goes:
--   captured   the decision (Journal.Capture, before anything is sent)
--   sent       the post call returned without error (NOT a listing seen)
--   error:...  the call itself failed; cancelled / expired / replaced: the
--              game's confirmation dialog was not accepted (never sent)
-- and later, as separate execution records (E<version>|...):
--   confirmed  AUCTION_HOUSE_AUCTION_CREATED arrived while this post was the
--              only one waiting and nothing else posted (idMatch "single");
--              a vendor sale: the gold of exactly the expected amount came
--              (the gold ledger, "ledger_exact"); a disenchant: the spell
--              succeeded (UNIT_SPELLCAST_SUCCEEDED of that cast, "spellcast")
--   failed     the auction house showed an error while this post was the
--              only one waiting and no purchase or foreign post was open; the
--              Disenchant cast failed or was interrupted
--   unknown    an event that cannot be attributed to this decision alone, no
--              event within Post.ID_WINDOW seconds, or a /reload first
--   reversed   the item of a confirmed vendor sale was bought back
--
-- Storage (SavedVariables PriceBrokerForeverDB.dj), sized for the 262,143
-- constants a Lua chunk may hold (in-game case I-04):
--   ring      one string per record (decisions: Journal.FIELDS; execution
--             records: Journal.EXEC_FIELDS), "|"-separated, "%"-escaped
--   overflow  one string per run of records that could not be written
--             (journal full, a record that could not be built):
--             "<session id>|<first seq>|<last seq>|<count>|<cause>[:<ACTION>]"
--   open      the open opportunities, one string each (Journal.OPEN_FIELDS),
--             at most MAX_OPEN (beyond: the one seen longest ago is closed
--             UNRESOLVED/evicted, with its record)
--   closed    per key, the last opportunity that ended ("id|at|rest units"):
--             the previous-opportunity and parent links, LINK_DAYS at most
--   waiting   posts sent and not yet confirmed, failed or unknown
--   pending   vendor sales and disenchants sent and not yet resolved
--   install   a random id of this saved file (kept for good)
--
-- Identity: a record is "<install>:<session>:<seq>". A new session starts
-- at every load of the addon (login or /reload) with the login time, a load
-- counter and a random part, and seq counts the records of that session
-- from 1 (decisions and execution records share it). The decision id is
-- made before the post is sent and written into the post log entry
-- (postLog[n].decision), so the app links the two explicitly. The auction
-- id is never part of an id. An opportunity is "<install>:<session>:o<n>"
-- of the session that opened it; it keeps its id across later sessions.
local _, ns = ...

local Journal = {}
ns.Journal = Journal

Journal.VERSION = 2             -- record layout (Journal.FIELDS, Journal.EXEC_FIELDS); 2 = PR 8
Journal.CAP = 2000              -- records kept waiting for the app's import
Journal.WARN = 0.75             -- share of CAP that warns
Journal.KEEP_ACKED = 500        -- records already stored by the app kept here a while
Journal.KEEP_ACKED_DAYS = 7     --   (a restored app database can read them again)
Journal.OPEN_HOURS = 24         -- an opportunity open this long is closed (inferred)
Journal.INFER_HOURS = 6         --   or not looked at for this long (docs/audit/06 2.1)
Journal.OTHER_DAYS = 7          -- another character's opportunity unseen this long: UNRESOLVED
Journal.MAX_OPEN = 400          -- open opportunities kept (beyond: evicted, with a record)
Journal.LINK_DAYS = 7           -- previous / parent links kept this long
Journal.MAX_CLOSED = 400        --   and for at most this many keys
Journal.BAG_LAG = 60            -- seconds after an action in which a higher bag count is stale
Journal.TARGET_SECONDS = 10     -- an item clicked while a spell was targeting, kept this long
Journal.MAX_OVERFLOW = 500      -- overflow strings kept (then folded into one)
-- The Disenchant spell (13262 in the classic client; in-game case J-15
-- checks it in Forever). Matched by id, else by the name of that spell.
Journal.DE_SPELLS = { [13262] = true }

-- The decision record, version 2 (version 1 = the first 44 fields). Empty =
-- unknown or not applicable (never 0 for unknown). Keep in step with the
-- app (decisionjournal.FIELDS).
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
    -- what you did (or what is inferred, or unresolved: see ev)
    "a",    -- POST (as recommended) / OVERRIDE / VENDOR / DISENCHANT / WAIT / NONE / UNRESOLVED
    "ap",   -- price posted (VENDOR: the vendor price of one unit)
    "aq",   -- units posted / sold to the vendor / disenchanted / held (WAIT, NONE)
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
    -- version 2 (PR 8): the evidence class and the opportunity's units
    "ev",   -- explicit (your action) / inferred (WAIT, NONE) / unknown (UNRESOLVED)
    "em",   -- how: post / merchant / spell / timeout / left_bags / expired / evicted
    "oq0",  -- units in the bags when the opportunity opened (parent: the rest left)
    "oq",   -- units in the bags at this record (before the action)
    "qa",   -- units that came into the bags while it was open
    "bl",   -- units that left the bags while it was open with no action seen
    "ob",   -- the previous opportunity of the same character, market, item, suffix
    "ols",  -- the last time it was looked at (evaluated)
}

-- An open opportunity (dj.open[key]), "|"-separated. PR 6 wrote the first
-- five; the others are then unknown.
Journal.OPEN_FIELDS = { "id", "at", "rev", "parent", "rp", "rk", "rt", "seen", "q0", "q",
                        "ob", "qa", "bl" }

-- What each action is, as evidence.
Journal.EVIDENCE = { POST = "explicit", OVERRIDE = "explicit", VENDOR = "explicit",
                     DISENCHANT = "explicit", WAIT = "inferred", NONE = "inferred",
                     UNRESOLVED = "unknown" }

-- The execution record ("E" + version): later evidence of a sent decision.
Journal.EXEC_FIELDS = {
    "v",    -- "E1"
    "e",    -- record id <install>:<session>:<seq>
    "d",    -- the decision it is about
    "t",    -- when the evidence came
    "r",    -- confirmed / failed / unknown / reversed
    "id",   -- auction id (confirmed post, or the event that could not be attributed)
    "mt",   -- how it was attributed (single / same / fifo / foreign / error / timeout /
            -- reload / ledger_exact / ledger_inexact / spellcast / buyback / buyback_ambiguous)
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
    dj.pending = type(dj.pending) == "table" and dj.pending or {}
    dj.closed = type(dj.closed) == "table" and dj.closed or {}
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

local function Overflow(dj, seq, cause, action)
    if action then
        cause = cause .. ":" .. action      -- counted per action (06 section 6)
    end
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
local function Append(dj, seq, record, action)
    if Journal.unacked >= Journal.CAP then
        Overflow(dj, seq, "full", action)   -- never a post blocked, never an unimported record removed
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
        dj.pending[decision] = nil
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
-- (or all of them: `all`, at a new session) become unknown: posts waiting
-- for the auction house, vendor sales waiting for the gold, disenchants
-- waiting for the spell's result.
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
            due[#due + 1] = { decision, "no attributable creation event within " .. window .. " s" }
        end
    end
    -- vendor sales and disenchants sent: "<at>|<action>"
    for decision, text in pairs(dj.pending) do
        local at, action = tostring(text):match("^(%d+)|?(%u*)")
        if all or now - (tonumber(at) or 0) > window then
            due[#due + 1] = { decision, action == "VENDOR" and ("no gold of this sale within "
                .. window .. " s") or ("no result of the spell within " .. window .. " s") }
        end
    end
    table.sort(due, function(x, y) return x[1] < y[1] end)
    for _, d in ipairs(due) do
        Journal.Evidence(d[1], "unknown", nil, all and "reload" or "timeout",
            all and "a /reload or logout came before any attributable evidence" or d[2], now)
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
    -- PR 8: the parent links of PR 6 (dj.rest) become closed entries; old
    -- links are dropped (LINK_DAYS, MAX_CLOSED: links only, never a record)
    if type(dj.rest) == "table" then
        for key, id in pairs(dj.rest) do
            if type(id) == "string" and id ~= "" and not dj.closed[key] then
                dj.closed[key] = string.format("%s|%d|1", id, now)
            end
        end
        dj.rest = nil
    end
    Journal.PruneClosed(dj, now)
    -- opportunities are never forgotten: the ones of other characters
    -- unseen for OTHER_DAYS end UNRESOLVED; this character's wait for a
    -- reading of the bags (the auction house, a merchant)
    Journal.SweepOpen(now, false)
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

local function KeyOf(char, market, itemID, suffix)
    return table.concat({ char, market or "?", tostring(itemID), suffix or "" }, "|")
end

local function OpenKey(item)
    local market = ns.Data and (ns.Data:CurrentMarket()) or "?"
    return KeyOf(ns.CharKey(), market, item.itemID, item.suffix)
end
Journal.OpenKey = OpenKey

-- character, market, item id, suffix of a key
local function KeyParts(key)
    local char, market, itemID, suffix = tostring(key):match("^([^|]*)|([^|]*)|([^|]*)|(.*)$")
    return char, market, tonumber(itemID), suffix
end

local function Split(text)
    local parts = {}
    for part in (tostring(text) .. "|"):gmatch("([^|]*)|") do
        parts[#parts + 1] = part
    end
    return parts
end

-- An open entry as a table (nil: it does not read). PR 6 entries have the
-- first five fields only.
function Journal.ParseOpen(text)
    if type(text) ~= "string" then
        return nil
    end
    local parts = Split(text)
    if #parts < 5 or parts[1] == "" or not tonumber(parts[2]) then
        return nil
    end
    local o = {}
    for i, name in ipairs(Journal.OPEN_FIELDS) do
        local v = parts[i]
        o[name] = (v ~= nil and v ~= "") and v or nil
    end
    o.at = tonumber(o.at)
    o.rev = tonumber(o.rev) or 0
    o.rp = tonumber(o.rp)
    o.rt = tonumber(o.rt)
    o.seen = tonumber(o.seen) or o.at
    o.q0, o.q = tonumber(o.q0), tonumber(o.q)
    o.qa, o.bl = tonumber(o.qa) or 0, tonumber(o.bl) or 0
    o.parent = o.parent or nil
    return o
end

local function OpenText(o)
    local out = {}
    for i, name in ipairs(Journal.OPEN_FIELDS) do
        local v = o[name]
        out[i] = v == nil and "" or tostring(v)
    end
    return table.concat(out, "|")
end

-- The last opportunity of a key that ended: { id, at, rest (units left
-- for a child after a partial action, 0 = none) }.
local function ParseClosed(text)
    local id, at, rest = tostring(text or ""):match("^([^|]+)|(%d+)|(%d*)")
    if not id then
        return nil
    end
    return { id = id, at = tonumber(at), rest = tonumber(rest) or 0 }
end

function Journal.PruneClosed(dj, now)
    local keys = {}
    for key, text in pairs(dj.closed) do
        local c = ParseClosed(text)
        if not c or now - c.at > Journal.LINK_DAYS * 86400 then
            dj.closed[key] = nil
        else
            keys[#keys + 1] = { key, c.at }
        end
    end
    if #keys > Journal.MAX_CLOSED then
        table.sort(keys, function(x, y) return x[2] < y[2] or (x[2] == y[2] and x[1] < y[1]) end)
        for i = 1, #keys - Journal.MAX_CLOSED do
            dj.closed[keys[i][1]] = nil
        end
    end
end

-- Units that came into or left the bags while the opportunity was open.
local function Touch(o, count, now, lagUntil)
    count = tonumber(count)
    if not count then
        return
    end
    if o.q == nil then
        o.q, o.q0 = count, o.q0 or count
        return
    end
    if count > o.q and lagUntil and now <= lagUntil then
        return              -- the bags have not caught up with the action yet
    end
    if count < o.q then
        o.bl = o.bl + (o.q - count)
    elseif count > o.q then
        o.qa = o.qa + (count - o.q)
    end
    o.q = count
end

local function Stale(o, now)
    return now - (o.seen or o.at) >= Journal.INFER_HOURS * 3600
        or now - o.at >= Journal.OPEN_HOURS * 3600
end

-- Units of each item (key "itemID|suffix") in this character's bags, the
-- way Bags:Scan counts them (not soulbound). nil when the bags cannot be
-- read or look empty (not loaded yet): then nothing is inferred.
function Journal.BagCounts()
    if not (C_Container and C_Container.GetContainerItemInfo and C_Container.GetContainerNumSlots) then
        return nil
    end
    local counts, items = {}, 0
    for bag = 0, NUM_BAG_SLOTS or 4 do
        for slot = 1, C_Container.GetContainerNumSlots(bag) or 0 do
            local info = C_Container.GetContainerItemInfo(bag, slot)
            if info and info.itemID then
                items = items + 1
                if not info.isBound then
                    local suffix = ns.Data and ns.Data:SuffixOf(info.hyperlink) or ""
                    local k = info.itemID .. "|" .. (suffix or "")
                    counts[k] = (counts[k] or 0) + (info.stackCount or 1)
                end
            end
        end
    end
    if items == 0 then
        return nil
    end
    return counts
end

local function CountOf(counts, key)
    if not counts then
        return nil
    end
    local _, _, itemID, suffix = KeyParts(key)
    return counts[tostring(itemID) .. "|" .. (suffix or "")] or 0
end

local Dispose   -- defined below

-- Opens a new opportunity for `key` (the previous one of the key, if it
-- ended within LINK_DAYS, is its ob; its parent when it left units for it).
local function OpenNew(dj, key, now, count, price, kind)
    Journal.oseq = Journal.oseq + 1
    local o = { id = string.format("%s:%s:o%d", dj.install, Journal.session, Journal.oseq),
                at = now, rev = 0, rp = price, rk = kind, rt = kind and now or nil, seen = now,
                qa = 0, bl = 0 }
    local prev = ParseClosed(dj.closed[key])
    if prev and now - prev.at <= Journal.LINK_DAYS * 86400 then
        o.ob = prev.id
        if prev.rest > 0 then
            o.parent = prev.id
            o.q0, o.q = prev.rest, prev.rest     -- the rest of a partly acted stack
            Touch(o, count, now, prev.at + Journal.BAG_LAG)
        end
    end
    if o.q == nil then
        o.q0, o.q = tonumber(count), tonumber(count)
    end
    dj.open[key] = OpenText(o)
    -- a full table of open opportunities: the one seen longest ago ends
    -- (UNRESOLVED, evicted), with its record
    local n, oldest, oldestSeen = 0, nil, nil
    for k, text in pairs(dj.open) do
        n = n + 1
        if k ~= key then
            local x = Journal.ParseOpen(text)
            local seen = x and x.seen or 0
            if oldest == nil or seen < oldestSeen or (seen == oldestSeen and k < oldest) then
                oldest, oldestSeen = k, seen
            end
        end
    end
    if n > Journal.MAX_OPEN and oldest then
        local x = Journal.ParseOpen(dj.open[oldest])
        if x then
            Dispose(dj, oldest, x, "UNRESOLVED", "evicted", nil, nil, now)
        else
            dj.open[oldest] = nil
        end
    end
    return o
end

-- Ends opportunity `o` of `key` that nobody acted on: the units still in the
-- bags (`count`) were held (WAIT, or NONE when no recommendation could be
-- given for them), inferred; none left: UNRESOLVED (left_bags). count nil:
-- the bags were not read (another character): UNRESOLVED (expired).
local function Infer(dj, key, o, count, now)
    if count == nil then
        return Dispose(dj, key, o, "UNRESOLVED", "expired", nil, nil, now)
    end
    Touch(o, count, now)
    if (o.q or 0) <= 0 then
        return Dispose(dj, key, o, "UNRESOLVED", "left_bags", nil, nil, now)
    end
    local action = (o.rk == nil or o.rk == "NONE") and "NONE" or "WAIT"
    return Dispose(dj, key, o, action, "timeout", o.q, nil, now)
end

-- Ends the stale open opportunities: this character's when `readBags` (the
-- bags are read once), other characters' after OTHER_DAYS unseen. Never
-- raises.
function Journal.SweepOpen(now, readBags)
    local ok, err = pcall(function()
        local dj = DB()
        if not (dj and Journal.session) then
            return
        end
        now = now or time()
        local me = ns.CharKey()
        local due = {}
        for key, text in pairs(dj.open) do
            local o = Journal.ParseOpen(text)
            local char = KeyParts(key)
            if not o then
                -- an entry that does not read: counted, never dropped unseen
                local _, seq = NextId(dj)
                Overflow(dj, seq, "capture", "UNRESOLVED")
                dj.open[key] = nil
            elseif char == me then
                if readBags and Stale(o, now) then
                    due[#due + 1] = key
                end
            elseif now - (o.seen or o.at) > Journal.OTHER_DAYS * 86400 then
                due[#due + 1] = key
            end
        end
        if #due == 0 then
            return
        end
        table.sort(due)
        local counts = readBags and Journal.BagCounts() or nil
        for _, key in ipairs(due) do
            local o = Journal.ParseOpen(dj.open[key])
            if KeyParts(key) == me then
                if counts then
                    Infer(dj, key, o, CountOf(counts, key), now)
                end
            else
                Infer(dj, key, o, nil, now)
            end
        end
    end)
    if not ok then
        Journal.errors = (Journal.errors or 0) + 1
        Journal.lastError = tostring(err)
    end
end

-- The recommendation shown for `item` (UI:ApplySuggestion; `kind` POST /
-- WAIT / VENDOR / DE / NONE): opens the opportunity the first time, else
-- counts a revision when the price or the kind changed. A re-selection, a
-- search refresh, a tab switch, the auction house closed and reopened or a
-- /reload is the same opportunity; one not looked at for INFER_HOURS (or
-- open OPEN_HOURS) ends first (Infer) and a new one opens.
function Journal.Evaluated(item, price, now, kind)
    local ok, err = pcall(function()
        local dj = DB()
        if not (dj and item and Journal.session and Journal.CaptureOn()) then
            return
        end
        now = now or time()
        local key = OpenKey(item)
        local o = Journal.ParseOpen(dj.open[key])
        if o and Stale(o, now) then
            Infer(dj, key, o, tonumber(item.count), now)
            o = nil
        end
        if not o then
            OpenNew(dj, key, now, tonumber(item.count), price, kind)
            return
        end
        if o.rp ~= price or (kind and o.rk ~= kind) then
            o.rev, o.rp, o.rt = o.rev + 1, price, now
            o.rk = kind or o.rk
        end
        local prev = o.parent and ParseClosed(dj.closed[key]) or nil
        Touch(o, item.count, now, prev and prev.id == o.parent and prev.at + Journal.BAG_LAG or nil)
        o.seen = now
        dj.open[key] = OpenText(o)
    end)
    if not ok then
        Journal.errors = (Journal.errors or 0) + 1
        Journal.lastError = tostring(err)
    end
end

-- Writes the record that ends opportunity `o` of `key` with `action` (how:
-- `method`; `units` acted on or held; `extra` fields) and closes it. An
-- explicit action on part of the units leaves the rest to a child. Returns
-- the decision id.
Dispose = function(dj, key, o, action, method, units, extra, now)
    local id, seq = NextId(dj)
    local char, market, itemID, suffix = KeyParts(key)
    local ev = Journal.EVIDENCE[action]
    local c = { v = Journal.VERSION, d = id, o = o.id, op = o.parent, oat = o.at, orv = o.rev,
                c = char, t = now, m = market, i = itemID, s = suffix ~= "" and suffix or nil,
                rt = o.rt, rk = o.rk, rp = o.rp, a = action, aq = units, av = ns.VERSION,
                ev = ev, em = method, oq0 = o.q0, oq = o.q, qa = o.qa, bl = o.bl, ob = o.ob,
                ols = o.seen }
    for k, v in pairs(extra or {}) do
        c[k] = v
    end
    dj.open[key] = nil
    local rest = 0
    if ev == "explicit" and units and o.q then
        rest = math.max(0, o.q - units)
    end
    dj.closed[key] = string.format("%s|%d|%d", o.id, now, rest)
    local built, record = pcall(Journal.Record, c)
    if not built then
        Overflow(dj, seq, "serialize", action)
        Journal.errors = (Journal.errors or 0) + 1
        Journal.lastError = tostring(record)
        return id
    end
    Append(dj, seq, record, action)
    return id
end

-- The opportunity an explicit action outside the tab (vendor, disenchant)
-- belongs to: the open one of the key, else a new one when the key had one
-- within LINK_DAYS (the item was evaluated in the tab). nil: the item was
-- never evaluated here, nothing is recorded for it.
local function ActionOpportunity(dj, key, count, now)
    local o = Journal.ParseOpen(dj.open[key])
    if o and Stale(o, now) then
        Infer(dj, key, o, count, now)
        o = nil
    end
    if not o then
        local prev = ParseClosed(dj.closed[key])
        if not (prev and now - prev.at <= Journal.LINK_DAYS * 86400) then
            return nil
        end
        o = OpenNew(dj, key, now, count, nil, nil)
    else
        local prev = o.parent and ParseClosed(dj.closed[key]) or nil
        Touch(o, count, now, prev and prev.id == o.parent and prev.at + Journal.BAG_LAG or nil)
    end
    return o
end

local function ItemKey(info, link)
    local suffix = ns.Data and ns.Data:SuffixOf(link or info.hyperlink) or ""
    local market = ns.Data and (ns.Data:CurrentMarket()) or "?"
    return KeyOf(ns.CharKey(), market, info.itemID, suffix or "")
end

-- A stack used at an open merchant (the gold ledger's hook of
-- UseContainerItem): VENDOR, explicit, sent; the gold decides the execution
-- (VendorMoney). `each`: the vendor price of one unit. Returns the decision
-- id, nil when the item has no opportunity. Never raises.
Journal.sold = {}           -- this session's vendor decisions: { d, itemID, count }
function Journal.Vendor(info, count, each, now)
    local ok, out = pcall(function()
        local dj = DB()
        if not (dj and Journal.session and Journal.CaptureOn() and info and info.itemID) then
            return nil
        end
        now = now or time()
        local key = ItemKey(info)
        local held = CountOf(Journal.BagCounts(), key)
        local units = tonumber(count) or 1
        local o = ActionOpportunity(dj, key, math.max(held or 0, units), now)
        if not o then
            return nil
        end
        local d = Dispose(dj, key, o, "VENDOR", "merchant", units, { ap = each, ex = "sent" }, now)
        dj.pending[d] = now .. "|VENDOR"
        Journal.sold[#Journal.sold + 1] = { d = d, itemID = info.itemID, count = units }
        return d
    end)
    if ok then
        return out
    end
    Journal.errors = (Journal.errors or 0) + 1
    Journal.lastError = tostring(out)
    return nil
end

-- The gold of the vendor sale `decision` came (Ledger.OnMoney): confirmed
-- only when it was the exact expected amount.
function Journal.VendorMoney(decision, exact, delta, now)
    local dj = DB()
    if not (dj and decision and dj.pending[decision]) then
        return
    end
    if exact then
        Journal.Evidence(decision, "confirmed", nil, "ledger_exact", tostring(delta), now)
    else
        Journal.Evidence(decision, "unknown", nil, "ledger_inexact",
            "gold " .. tostring(delta) .. " did not match the expected amount", now)
    end
end

-- An item bought back from the merchant: the confirmed vendor sale of the
-- same item and units of this session is reversed; several that fit: each
-- gets unknown evidence (one of them was reversed).
function Journal.Buyback(itemID, count, now)
    local ok, err = pcall(function()
        if not itemID then
            return
        end
        local fits = {}
        for _, s in ipairs(Journal.sold) do
            if s.itemID == itemID and (count == nil or s.count == count) and not s.reversed then
                fits[#fits + 1] = s
            end
        end
        if #fits == 1 then
            fits[1].reversed = true
            Journal.Evidence(fits[1].d, "reversed", nil, "buyback",
                "bought back from the merchant: " .. tostring(count or "?"), now)
        else
            for _, s in ipairs(fits) do
                Journal.Evidence(s.d, "unknown", nil, "buyback_ambiguous",
                    #fits .. " vendor sales of this item fit a buyback", now)
            end
        end
    end)
    if not ok then
        Journal.errors = (Journal.errors or 0) + 1
        Journal.lastError = tostring(err)
    end
end

-- Disenchant ------------------------------------------------------------------------

function Journal.IsDisenchant(spellID)
    if spellID and Journal.DE_SPELLS[spellID] then
        return true
    end
    local function Name(id)
        if GetSpellInfo then
            return (GetSpellInfo(id))
        elseif C_Spell and C_Spell.GetSpellInfo then
            local info = C_Spell.GetSpellInfo(id)
            return info and info.name
        end
    end
    local ok, name = pcall(Name, spellID)
    local ok2, de = pcall(Name, 13262)
    return ok and ok2 and name ~= nil and name == de
end

-- An item clicked in the bags while a spell waits for its target
-- (hooks of UseContainerItem / PickupContainerItem).
function Journal.Target(bag, slot)
    pcall(function()
        if not (SpellIsTargeting and SpellIsTargeting() and C_Container) then
            return
        end
        local info = C_Container.GetContainerItemInfo(bag, slot)
        if info and info.itemID then
            Journal.target = { info = info, at = time() }
        end
    end)
end

Journal.casts = {}          -- cast GUID -> decision id (this session)

local function TargetNow(now)
    local t = Journal.target
    if t and now - t.at <= Journal.TARGET_SECONDS then
        return t
    end
    return nil
end

-- The Disenchant cast was sent on the item clicked: DISENCHANT, explicit,
-- sent (one unit). Returns the decision id, nil when nothing fits.
function Journal.DisenchantSent(castGUID, now)
    local ok, out = pcall(function()
        local dj = DB()
        now = now or time()
        local t = TargetNow(now)
        if not (dj and Journal.session and Journal.CaptureOn() and t) then
            return nil
        end
        Journal.target = nil
        local key = ItemKey(t.info)
        local o = ActionOpportunity(dj, key, CountOf(Journal.BagCounts(), key), now)
        if not o then
            return nil
        end
        local d = Dispose(dj, key, o, "DISENCHANT", "spell", 1, { ex = "sent" }, now)
        dj.pending[d] = now .. "|DISENCHANT"
        if castGUID then
            Journal.casts[castGUID] = d
        end
        return d
    end)
    if ok then
        return out
    end
    Journal.errors = (Journal.errors or 0) + 1
    Journal.lastError = tostring(out)
    return nil
end

-- The result of a Disenchant cast (UNIT_SPELLCAST_SUCCEEDED / FAILED /
-- INTERRUPTED). A success with no sent event seen (a client without
-- UNIT_SPELLCAST_SENT) records the decision first.
function Journal.DisenchantResult(castGUID, succeeded, event, now)
    now = now or time()
    local d = castGUID and Journal.casts[castGUID] or nil
    if not d and succeeded then
        d = Journal.DisenchantSent(nil, now)
    end
    local dj = DB()
    if not (d and dj and dj.pending[d]) then
        return
    end
    if castGUID then
        Journal.casts[castGUID] = nil
    end
    if succeeded then
        Journal.Evidence(d, "confirmed", nil, "spellcast", nil, now)
    else
        Journal.Evidence(d, "failed", nil, "spellcast", event, now)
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
        -- the opportunity it closes (opened now if it was not open)
        local key = OpenKey(item)
        local o = Journal.ParseOpen(dj.open[key])
        if not o or Stale(o, now) then
            Journal.Evaluated(item, c.rp, now, c.rk)
            o = Journal.ParseOpen(dj.open[key])
        end
        if o then
            local prev = o.parent and ParseClosed(dj.closed[key]) or nil
            Touch(o, item.count, now, prev and prev.id == o.parent and prev.at + Journal.BAG_LAG or nil)
            c.o, c.oat, c.orv, c.op = o.id, o.at, o.rev, o.parent
            c.oq0, c.oq, c.qa, c.bl, c.ob, c.ols = o.q0, o.q, o.qa, o.bl, o.ob, o.seen
        end
        c.ev, c.em = "explicit", "post"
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
        Append(dj, seq, record, c.a)
        if exec == "sent" then
            now = now or time()
            dj.waiting[c.d] = now
            -- the posted quantity closes the opportunity; the rest of the stack
            -- opens a new one (its child) when it is next evaluated
            if c.key and c.o then
                local held = c.oq or (p.item and p.item.count)
                local left = held and p.quantity and math.max(0, held - p.quantity) or 0
                if dj.open[c.key] and (Journal.ParseOpen(dj.open[c.key]) or {}).id == c.o then
                    dj.open[c.key] = nil
                end
                dj.closed[c.key] = string.format("%s|%d|%d", c.o, now, left)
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
        .. " import, %d overflow line(s), %d open opportunity(ies) (max %d), %d post(s) and %d vendor"
        .. " sale(s) / disenchant(s) waiting for evidence, session %s, %d errors%s.",
        Journal.CaptureOn() and "on" or "OFF (/pbf journal on)",
        Journal.unacked or 0, Journal.CAP, #(dj.ring or {}) - (Journal.unacked or 0),
        #(dj.overflow or {}), Count(dj.open), Journal.MAX_OPEN, Count(dj.waiting), Count(dj.pending),
        tostring(Journal.session),
        Journal.errors or 0, Journal.lastError and (" (last: " .. Journal.lastError .. ")") or "")
    local part = Journal.LoadPart()
    if part then
        lines[#lines + 1] = part
    end
    return lines
end

-- The hooks that see a Disenchant target (an item clicked while a spell
-- waits for its target). Hooks only: nothing of the click changes.
function Journal.InstallHooks()
    if Journal.hooked or not hooksecurefunc then
        return
    end
    Journal.hooked = true
    for _, t in ipairs({ C_Container or false, _G }) do
        if t then
            for _, name in ipairs({ "UseContainerItem", "PickupContainerItem" }) do
                if type(t[name]) == "function" then
                    hooksecurefunc(t, name, Journal.Target)
                end
            end
        end
    end
end

ns.On("DB_READY", function()
    local ok, err = pcall(Journal.Start)
    if not ok then
        Journal.errors = (Journal.errors or 0) + 1
        Journal.lastError = tostring(err)
    end
    pcall(Journal.InstallHooks)
end)

ns.On("AH_SHOW", function()
    pcall(Journal.Sweep)
    Journal.SweepOpen(nil, true)
    if Journal.Fill() >= 1 then
        ns.Print(Journal.LoadPart())
    end
end)

ns.On("AH_CLOSED", function()
    pcall(Journal.Sweep)
    Journal.SweepOpen(nil, true)
end)

ns.RegisterEvent("MERCHANT_SHOW", function()
    pcall(Journal.Sweep)
    Journal.SweepOpen(nil, true)
end)

ns.RegisterEvent("UNIT_SPELLCAST_SENT", function(_, unit, _, castGUID, spellID)
    if unit == "player" then
        if Journal.IsDisenchant(spellID) then
            Journal.DisenchantSent(castGUID)
        else
            Journal.target = nil        -- another spell took the item clicked
        end
    end
end)

ns.RegisterEvent("UNIT_SPELLCAST_SUCCEEDED", function(_, unit, castGUID, spellID)
    if unit == "player" and Journal.IsDisenchant(spellID) then
        pcall(Journal.DisenchantResult, castGUID, true, "UNIT_SPELLCAST_SUCCEEDED")
    end
end)

for _, event in ipairs({ "UNIT_SPELLCAST_FAILED", "UNIT_SPELLCAST_FAILED_QUIET",
                         "UNIT_SPELLCAST_INTERRUPTED" }) do
    ns.RegisterEvent(event, function(_, unit, castGUID, spellID)
        if unit == "player" and Journal.IsDisenchant(spellID) then
            pcall(Journal.DisenchantResult, castGUID, false, event)
        end
    end)
end

ns.On("AUCTION_CREATED", function()
    pcall(Journal.Sweep)
end)

ns.RegisterEvent("AUCTION_HOUSE_SHOW_ERROR", function(_, code)
    pcall(Journal.AuctionError, code)
end)
