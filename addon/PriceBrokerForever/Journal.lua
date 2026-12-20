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
Journal.TARGET_SECONDS = 10     -- an item clicked while a spell was targeting, kept this long
Journal.MAX_OVERFLOW = 500      -- overflow strings kept (then folded into one)
Journal.MAX_ACK_LOADS = 50      -- 10G.4-B: ack-load lines kept (dj.ackLoads, newest last)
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
    "em",   -- how: post / merchant / spell / timeout / timeout_changed / left_bags /
            -- expired / evicted / interrupted
    "oq0",  -- units in the bags when the opportunity opened (parent: the rest left)
    "oq",   -- units in the bags at this record (before the action)
    "qa",   -- units that came into the bags while it was open
    "bl",   -- units that left the bags while it was open with no action seen
    "ob",   -- the previous opportunity of the same character, market, item, suffix
    "ols",  -- the last time it was looked at (evaluated)
    -- (review P0-37 / P0-39)
    "qr",   -- units of the previous action of the key that showed in the bags again
            -- (not confirmed consumed, failed, or bought back): never new inventory
    "oc",   -- observation: empty = continuous as far as known; interrupted = journal
            -- off or an older addon in between (no holding is inferred across it)
}

-- An open opportunity (dj.open[key]), "|"-separated, "%"-escaped. PR 6
-- wrote the first five; the others are then unknown. qp / pd / pc: the units
-- of the previous action of the key still explainable, its decision, 1 once
-- it is confirmed; ic: 1 when observation was interrupted; rd..dd: the
-- recommendation shown (review P1-40), kept for every record that ends it.
Journal.OPEN_FIELDS = { "id", "at", "rev", "parent", "rp", "rk", "rt", "seen", "q0", "q",
                        "ob", "qa", "bl", "qr", "qp", "pd", "pc", "ic", "rd", "rq", "rm", "rh",
                        "rc", "x", "ta", "ts", "tc", "tp", "tl", "mv", "dd" }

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
            -- reload / ledger_exact / ledger_inexact / ledger_ambiguous / merchant_closed /
            -- bags_unchanged / spellcast / attribution_off / target_still_there / buyback /
            -- buyback_ambiguous / buyback_unattributed / buyback_unconfirmed)
    "dt",   -- detail
}

-- Closed list of reason codes (extended only by adding): 06 §5, plus
-- FLOOR_RAISE, FLIP_RESALE, APP_QUEUE_PRICE, NEVER_BELOW (PR 6),
-- USER_DURATION, USER_QUANTITY, SETTINGS_CHANGED (review P1-20) and
-- FLIP_TARGET_UNSUPPORTED, USER_FLIP_TARGET (report 45, decision 12):
-- FLIP_RESALE = the recommendation is the flip's original target, checked
-- as still selling; FLIP_TARGET_UNSUPPORTED = flip mode, but the original
-- target was not supported (or could not be checked), so the recommendation
-- is the current exit price; USER_FLIP_TARGET = you posted at the original
-- target with the "Flip price" button, against the recommendation.
Journal.CODES = {
    "BASE_UNDERCUT", "APP_PRICE", "WALL", "WALL_CAPPED_P75", "FLOOR_WAIT", "RESERVE_WAIT",
    "CRAFT_FLOOR_WAIT", "CRAFT_FLOOR_RAISE", "GEAR_POST", "GEAR_VENDOR", "GEAR_DE", "GEAR_WAIT",
    "NO_DATA", "STALE_DATA", "SEARCH_INCOMPLETE", "USER_PRICE", "USER_MODE",
    "FLOOR_RAISE", "FLIP_RESALE", "APP_QUEUE_PRICE", "NEVER_BELOW",
    "USER_DURATION", "USER_QUANTITY", "SETTINGS_CHANGED",
    "FLIP_TARGET_UNSUPPORTED", "USER_FLIP_TARGET",
}

-- Which code a reason of Data.Suggest (and of UI:ApplySuggestion) stands
-- for: the reasons are fixed sentences, matched in this order.
Journal.REASON_CODES = {
    { "original target of the flip %(.-%) not used", "FLIP_TARGET_UNSUPPORTED" },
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
    { "flip resale price", "FLIP_RESALE" },
    { "sell queue", "APP_QUEUE_PRICE" },
    { "^No app price and no auctions", "NO_DATA" },
    { "still reading the auctions", "SEARCH_INCOMPLETE" },
    -- review R-01: no automatic price until the live auctions answer
    { "^Checking live market", "SEARCH_INCOMPLETE" },
    { "^Could not check the live market", "SEARCH_INCOMPLETE" },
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
    dj.ackLoads = type(dj.ackLoads) == "table" and dj.ackLoads or {}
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
        if Journal.attempts then
            Journal.attempts[decision] = nil
        end
        -- the units of the attempt (review P0-37): consumed only once confirmed
        local st = ({ confirmed = "c", failed = "f", unknown = "u" })[result]
        if st and Journal.AttemptResult then
            Journal.AttemptResult(dj, decision, st)
        end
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
    -- vendor sales, disenchants and buybacks sent: "<at>|<action>". What the
    -- bags settle now is settled first (Resolve); a buyback with no gold
    -- did not happen and is dropped (it was never a record)
    local dueSet, dueAction = {}, {}
    for decision, text in pairs(dj.pending) do
        local at, action = tostring(text):match("^(%d+)|?(%u*)")
        if all or now - (tonumber(at) or 0) > window then
            dueSet[decision], dueAction[decision] = true, action
        end
    end
    if next(dueSet) then
        Journal.Resolve(now, dueSet)
    end
    for decision, action in pairs(dueAction) do
        if dj.pending[decision] then
            if action == "BUYBACK" then
                dj.pending[decision] = nil
                Journal.attempts[decision] = nil
            else
                due[#due + 1] = { decision, action == "VENDOR" and ("no attributable gold of this "
                    .. "sale within " .. window .. " s") or ("no result of the spell within "
                    .. window .. " s") }
            end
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
    -- an older addon (no journal of this version) loaded in between: what
    -- is open was not observed then (review P0-39)
    if dj.lastLoads ~= nil and tonumber(dj.lastLoads) ~= tonumber(dj.loads) then
        Journal.pendingInterrupt = "loaded by an older addon version in between"
    end
    dj.loads = (tonumber(dj.loads) or 0) + 1
    dj.lastLoads = dj.loads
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
    -- 10G.4-B (I-1): which receipt this load applied, so "the game loaded the
    -- journal acknowledgement" is observable from the saved file. A line of
    -- its own, never a journal record (records are unchanged):
    -- "L|session|at|generatedAt|acked|released|ringBefore|ringAfter|version|build|state"
    -- generatedAt 0 = no app data loaded (nothing could be acknowledged).
    -- state (PO 18-12): what this load found, told apart
    --   no_data      no app data (Data.lua) loaded
    --   no_ack       app data loaded, no journal acknowledgement for this install
    --   ack_invalid  an acknowledgement for this install that is not a table
    --   no_match     a valid acknowledgement for this install that named none of the records here
    --   applied      a valid acknowledgement that named at least one record here
    local before = #isAcked
    local state
    local mine = app and type(app.journalAck) == "table" and app.journalAck[dj.install] or nil
    if not app then
        state = "no_data"
    elseif mine == nil then
        state = "no_ack"
    elseif type(mine) ~= "table" then
        state = "ack_invalid"
    elseif #acked == 0 then
        state = "no_match"
    else
        state = "applied"
    end
    Journal.ackLoad = { gen = app and tonumber(app.generatedAt) or 0, acked = #acked,
                        released = before - #ring, before = before, after = #ring, state = state }
    local loads = dj.ackLoads
    loads[#loads + 1] = string.format("L|%s|%d|%d|%d|%d|%d|%d|%s|%s|%s", Journal.session, now,
        Journal.ackLoad.gen, #acked, before - #ring, before, #ring, tostring(ns.VERSION),
        tostring(ns.BUILD), state)
    while #loads > Journal.MAX_ACK_LOADS do
        table.remove(loads, 1)
    end
    -- PR 8: the parent links of PR 6 (dj.rest) become closed entries; old
    -- links are dropped (LINK_DAYS, MAX_CLOSED: links only, never a record)
    -- PR 6 kept only the id: the rest is unknown ("?", review P0-37), the
    -- parent link is kept
    if type(dj.rest) == "table" then
        for key, id in pairs(dj.rest) do
            if type(id) == "string" and id ~= "" and not dj.closed[key] then
                dj.closed[key] = id .. "|" .. now .. "|?||"
            end
        end
        dj.rest = nil
    end
    Journal.PruneClosed(dj, now)
    if Journal.pendingInterrupt then
        Journal.Interrupt(Journal.pendingInterrupt)
        Journal.pendingInterrupt = nil
    end
    -- opportunities are never forgotten: the ones of other characters
    -- unseen for OTHER_DAYS end UNRESOLVED; this character's wait for a
    -- reading of the bags (the auction house, a merchant)
    Journal.SweepOpen(now, false)
    -- posts sent in an earlier session never got evidence: unknown
    Journal.Sweep(now, true)
end

-- For the diagnostics report: the receipt this load applied (10G.4-B).
function Journal.AckLoadText()
    local a = Journal.ackLoad
    if not a then
        return nil
    end
    if a.state == "no_data" then
        return "Decision journal: no app data at this load, nothing acknowledged ("
            .. a.after .. " record(s) kept)."
    end
    local when = date("%Y-%m-%d %H:%M", a.gen)
    if a.state == "no_ack" then
        return string.format("Decision journal: the app data of %s holds no acknowledgement for"
            .. " this install; all %d record(s) kept.", when, a.after)
    elseif a.state == "ack_invalid" then
        return string.format("Decision journal: the acknowledgement in the app data of %s could"
            .. " not be read; all %d record(s) kept.", when, a.after)
    elseif a.state == "no_match" then
        return string.format("Decision journal: the acknowledgement in the app data of %s named"
            .. " none of the %d record(s) here; all kept.", when, a.after)
    end
    return string.format("Decision journal: this load applied the receipt of the app data of %s:"
        .. " %d record(s) acknowledged, %d released, %d kept.",
        date("%Y-%m-%d %H:%M", a.gen), a.acked, a.released, a.after)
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

local function Unescape(text)
    return (text:gsub("%%(%x%x)", function(h) return string.char(tonumber(h, 16)) end))
end

local NUMERIC_OPEN = { at = true, rev = true, rp = true, rt = true, seen = true, q0 = true, q = true,
                       qa = true, bl = true, qr = true, qp = true, pc = true, ic = true, rd = true,
                       rq = true, ta = true, ts = true, tc = true, tp = true, tl = true, dd = true }

-- An open entry as a table (nil: it does not read). PR 6 entries have the
-- first five fields only: their units are unknown and their observation is
-- not known to be continuous (ic).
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
        if v ~= nil and v ~= "" then
            v = Unescape(v)
            o[name] = NUMERIC_OPEN[name] and tonumber(v) or v
        end
    end
    o.rev = o.rev or 0
    o.seen = o.seen or o.at
    o.qa, o.bl, o.qr, o.qp = o.qa or 0, o.bl or 0, o.qr or 0, o.qp or 0
    if #parts <= 5 then
        o.ic = 1         -- PR 6: what happened to the units in between was never observed
    end
    return o
end

local function OpenText(o)
    local out = {}
    for i, name in ipairs(Journal.OPEN_FIELDS) do
        out[i] = Escape(o[name])
    end
    return table.concat(out, "|")
end

-- The last opportunity of a key that ended: { id, at, rest (units the
-- action left; nil = unknown, a PR 6 link), units (of the action), d (its
-- decision), st (its execution: p pending / c confirmed / f failed /
-- u unknown / r reversed; nil: not an action) }.
local function ParseClosed(text)
    local parts = Split(text or "")
    local id, at = parts[1], tonumber(parts[2])
    if not id or id == "" or not at then
        return nil
    end
    return { id = id, at = at, rest = tonumber(parts[3]), units = tonumber(parts[4]),
             d = parts[5] ~= "" and parts[5] or nil, st = parts[6] ~= "" and parts[6] or nil,
             gone = parts[7] == "1", unknownRest = parts[3] == "?" }
end

-- "id|at|rest|units|decision|state|gone": gone = 1 once a reading of the
-- bags after the action showed only the rest (review P0-37b).
local function ClosedText(c)
    return table.concat({ c.id, tostring(c.at), c.unknownRest and "?" or tostring(c.rest or 0),
                          tostring(c.units or ""), c.d or "", c.st or "", c.gone and "1" or "" },
                        "|")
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

-- Units that came into or left the bags while the opportunity was open
-- (review P0-37). Units of the previous action of the key that was not
-- confirmed to have consumed them (qp, its decision pd) are explained first:
-- a higher count is first those units still or again in the bags (qr), never
-- new inventory; a lower count first takes them out again. Only the rest is
-- added (qa) or gone with no action seen (bl). Counts, not units: the same
-- count does not prove the same units.
local function Touch(o, count)
    count = tonumber(count)
    if not count then
        return
    end
    if o.q == nil then
        o.q, o.q0 = count, o.q0 or count
        return
    end
    local d = count - o.q
    if d > 0 then
        local r = math.min(d, math.max(0, o.qp - o.qr))
        o.qr = o.qr + r
        o.qa = o.qa + (d - r)
    elseif d < 0 then
        local r = math.min(-d, o.qr)
        o.qr = o.qr - r
        if o.pc == 1 then
            o.qp = math.max(0, o.qp - r)    -- confirmed: those units have now left for good
        end
        o.bl = o.bl + (-d - r)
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

-- The bags were read (BAG_UPDATE_DELAYED): an action of this character whose
-- key now holds no more than the rest it left has been seen gone (review
-- P0-37b). Evidence only from a reading, never from time.
function Journal.NoteBags()
    local dj = DB()
    if not (dj and Journal.session) then
        return
    end
    local me, counts = ns.CharKey(), nil
    for key, text in pairs(dj.closed) do
        local c = ParseClosed(text)
        if c and c.units and c.d and not c.gone and not c.unknownRest and KeyParts(key) == me then
            counts = counts or Journal.BagCounts()
            local n = CountOf(counts, key)
            if not counts then
                return
            end
            if n and n <= (c.rest or 0) then
                c.gone = true
                dj.closed[key] = ClosedText(c)
            end
        end
    end
end


-- The recommendation shown, kept on the opportunity for every record that
-- ends it (review P1-40): the frozen observation of Journal.Recommend.
local REC_KEPT = { "rd", "rq", "rm", "rh", "x", "ta", "ts", "tc", "tp", "tl", "mv", "dd" }
local function KeepRec(o, rec)
    if type(rec) ~= "table" then
        return
    end
    for _, k in ipairs(REC_KEPT) do
        o[k] = rec[k]
    end
    local codes = {}
    for _, code in ipairs(rec.codes or {}) do
        codes[#codes + 1] = code
    end
    o.rc = Journal.Codes(rec.reason, codes)
end

local Dispose   -- defined below

-- Opens a new opportunity for `key`. The previous one of the key (ended
-- within LINK_DAYS) is its ob; when that one ended with an action that left
-- units (or a PR 6 link whose rest is unknown), it is also its parent. The
-- units of that action stay explainable (qp) until it is confirmed and they
-- have left the bags.
local function OpenNew(dj, key, now, count, price, kind, rec)
    Journal.oseq = Journal.oseq + 1
    local o = { id = string.format("%s:%s:o%d", dj.install, Journal.session, Journal.oseq),
                at = now, rev = 0, rp = price, rk = kind, rt = kind and now or nil, seen = now,
                qa = 0, bl = 0, qr = 0, qp = 0 }
    KeepRec(o, rec)
    local prev = ParseClosed(dj.closed[key])
    if prev and now - prev.at <= Journal.LINK_DAYS * 86400 then
        o.ob = prev.id
        if prev.unknownRest or (prev.rest or 0) > 0 then
            o.parent = prev.id
        end
        if prev.d and prev.units then
            -- the rest the action left, and its units still explainable
            o.q0, o.q = prev.rest, prev.rest
            o.qp, o.pd = prev.units, prev.d
            if prev.st == "c" then
                -- confirmed: consumed. Once the bags were seen without them,
                -- more units are new; before that (the bags not refreshed yet)
                -- a higher count may still be them: returned-or-lagging (qr),
                -- never new, and taken out again when the bags catch up
                o.pc = 1
                if prev.gone then
                    o.qp = 0
                end
            end
            Touch(o, count)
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

-- Ends opportunity `o` of `key` that nobody acted on (review P0-39):
--   observation interrupted (journal off, an older addon loaded): UNRESOLVED
--     (interrupted), never a holding inferred across the gap
--   units still in the bags: held, WAIT (a recommendation was shown) or NONE
--     (none could be given), "timeout"; "timeout_changed" when units came or
--     went in between (a qualified inference: the same count is not the same
--     units)
--   none left: UNRESOLVED (left_bags)
--   count nil, the bags were not read (another character): UNRESOLVED (expired)
local function Infer(dj, key, o, count, now)
    if count == nil then
        return Dispose(dj, key, o, "UNRESOLVED", "expired", nil, nil, now)
    end
    Touch(o, count)
    if o.ic == 1 then
        return Dispose(dj, key, o, "UNRESOLVED", "interrupted", nil, nil, now)
    end
    if (o.q or 0) <= 0 then
        return Dispose(dj, key, o, "UNRESOLVED", "left_bags", nil, nil, now)
    end
    local action = (o.rk == nil or o.rk == "NONE") and "NONE" or "WAIT"
    local changed = o.qa > 0 or o.bl > 0 or o.qr > 0
    return Dispose(dj, key, o, action, changed and "timeout_changed" or "timeout", o.q, nil, now)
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

-- Observation is no longer continuous for every open opportunity (journal
-- off, an older addon loaded): none of them can later be inferred held.
function Journal.Interrupt(why)
    local dj = DB()
    if not dj then
        return
    end
    for key, text in pairs(dj.open) do
        local o = Journal.ParseOpen(text)
        if o and o.ic ~= 1 then
            o.ic = 1
            dj.open[key] = OpenText(o)
        end
    end
    dj.interruptions = (tonumber(dj.interruptions) or 0) + 1
    dj.lastInterruption = tostring(why)
end

-- /pbf journal off|on (Core): off interrupts the observation of what is open.
function Journal.CaptureChanged(on)
    if not on then
        pcall(Journal.Interrupt, "journal off")
    end
end

-- The recommendation shown for `item` (UI:ApplySuggestion; `kind` POST /
-- WAIT / VENDOR / DE / NONE; `rec` the frozen observation): opens the
-- opportunity the first time, else counts a revision when the price or the
-- kind changed. A re-selection, a search refresh, a tab switch, the auction
-- house closed and reopened or a /reload is the same opportunity; one not
-- looked at for INFER_HOURS (or open OPEN_HOURS) ends first (Infer) and a
-- new one opens.
function Journal.Evaluated(item, price, now, kind, rec)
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
            OpenNew(dj, key, now, tonumber(item.count), price, kind, rec)
            return
        end
        if o.rp ~= price or (kind and o.rk ~= kind) then
            o.rev, o.rp, o.rt = o.rev + 1, price, now
            o.rk = kind or o.rk
        end
        if rec then
            KeepRec(o, rec)
        end
        Touch(o, item.count)
        o.seen = now
        dj.open[key] = OpenText(o)
    end)
    if not ok then
        Journal.errors = (Journal.errors or 0) + 1
        Journal.lastError = tostring(err)
    end
end

-- The record fields an opportunity gives every record that ends it.
local function OppFields(c, o)
    c.o, c.oat, c.orv, c.op = o.id, o.at, o.rev, o.parent
    c.oq0, c.oq, c.qa, c.bl, c.qr, c.ob, c.ols = o.q0, o.q, o.qa, o.bl, o.qr, o.ob, o.seen
    c.oc = o.ic == 1 and "interrupted" or nil
end

-- Writes the record that ends opportunity `o` of `key` with `action` (how:
-- `method`; `units` acted on or held; `extra` fields) and closes it. An
-- explicit action is an attempt: its units stay explainable for the next
-- opportunity of the key until its execution is known. Returns the
-- decision id.
Dispose = function(dj, key, o, action, method, units, extra, now)
    local id, seq = NextId(dj)
    local char, market, itemID, suffix = KeyParts(key)
    local ev = Journal.EVIDENCE[action]
    local c = { v = Journal.VERSION, d = id, c = char, t = now, m = market, i = itemID,
                s = suffix ~= "" and suffix or nil, rt = o.rt, rk = o.rk, rp = o.rp, a = action,
                aq = units, av = ns.VERSION, ev = ev, em = method, rc = o.rc }
    for _, k in ipairs(REC_KEPT) do
        c[k] = o[k]
    end
    c.ag = c.ts and c.ts > 0 and (now - c.ts) or nil
    OppFields(c, o)
    for k, v in pairs(extra or {}) do
        c[k] = v
    end
    dj.open[key] = nil
    local closed = { id = o.id, at = now, rest = 0 }
    if ev == "explicit" and units and o.q then
        closed.rest, closed.units, closed.d, closed.st = math.max(0, o.q - units), units, id, "p"
    end
    dj.closed[key] = ClosedText(closed)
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

-- The execution of the explicit action `decision` became known (Evidence):
-- the closed entry of its key and an open successor learn it (review P0-37).
-- c confirmed: its units are consumed (once they left the bags); f / u: they
-- may still be held; r reversed: they came back.
function Journal.AttemptResult(dj, decision, st, units)
    for key, text in pairs(dj.closed) do
        local c = ParseClosed(text)
        if c and c.d == decision then
            c.st = st
            dj.closed[key] = ClosedText(c)
        end
    end
    for key, text in pairs(dj.open) do
        local o = Journal.ParseOpen(text)
        if o and o.pd == decision then
            if st == "c" then
                o.pc, o.qp = 1, o.qr          -- only units still showing (bags lag) explainable
            elseif st == "r" then
                o.pc, o.qp = nil, o.qp + (units or 0)
            else
                o.pc = nil
            end
            dj.open[key] = OpenText(o)
        end
    end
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
        o = OpenNew(dj, key, now, count, nil, nil, nil)
    else
        Touch(o, count)
    end
    return o
end

local function ItemKey(info, link)
    local suffix = ns.Data and ns.Data:SuffixOf(link or info.hyperlink) or ""
    local market = ns.Data and (ns.Data:CurrentMarket()) or "?"
    return KeyOf(ns.CharKey(), market, info.itemID, suffix or "")
end

-- Attempts waiting for evidence (this session): decision -> { kind, key,
-- held (units of the key in the bags at the attempt), units, ... }.
Journal.attempts = {}

-- Vendor sales -----------------------------------------------------------------------

-- A stack used at an open merchant (the gold ledger's hook of
-- UseContainerItem): VENDOR, an explicit attempt. Its execution needs the
-- gold and the bags (VendorMoney, Resolve). `each`: the vendor price of one
-- unit. Returns the decision id, nil when the item has no opportunity.
-- Never raises.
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
        held = math.max(held or 0, units)
        local o = ActionOpportunity(dj, key, held, now)
        if not o then
            return nil
        end
        local d = Dispose(dj, key, o, "VENDOR", "merchant", units, { ap = each, ex = "sent" }, now)
        dj.pending[d] = now .. "|VENDOR"
        Journal.attempts[d] = { kind = "VENDOR", key = key, held = held, units = units,
                                itemID = info.itemID, link = info.hyperlink }
        return d
    end)
    if ok then
        return out
    end
    Journal.errors = (Journal.errors or 0) + 1
    Journal.lastError = tostring(out)
    return nil
end

-- An attempt (vendor sale or buyback token) whose gold cannot be attributed
-- to it: a vendor sale becomes unknown; a buyback reverses nothing, and
-- every confirmed sale it could have bought back becomes unknown.
local FitsOf     -- defined below
local function Doubt(dj, token, method, why, now)
    local a = Journal.attempts[token]
    if a and a.kind == "BUYBACK" then
        Journal.attempts[token] = nil
        dj.pending[token] = nil
        for _, s in ipairs(FitsOf(a.key, a.units)) do
            s.doubted = true            -- never reversed later by another buyback
            Journal.Evidence(s.d, "unknown", nil, method, why, now)
        end
        return
    end
    Journal.Evidence(token, "unknown", nil, method, why, now)
end

-- A change of gold the ledger matched (review P0-35). `picked`: the pending
-- operation the ledger took (its journal decision or buyback token, if
-- any); `exacts`: every pending operation (any source) that expected
-- exactly this amount; `merchantOpen`: the merchant window is open now (not
-- its grace period). An attempt gets the gold only when it is the one
-- operation that expected it and the merchant is open; several (vendor
-- sales, a mail, anything) make each attempt among them unknown: the order
-- they were sent in is no proof. The gold alone never confirms: the bags
-- must agree (Resolve). The ledger's own choice is never changed.
function Journal.LedgerMoney(picked, exacts, delta, merchantOpen, now)
    local dj = DB()
    if not dj then
        return
    end
    now = now or time()
    exacts = exacts or {}
    if #exacts > 1 then
        for _, p in ipairs(exacts) do
            if p.journal and dj.pending[p.journal] then
                Doubt(dj, p.journal, p.source == "buyback" and "buyback_ambiguous"
                    or "ledger_ambiguous", #exacts .. " pending operations expected "
                    .. tostring(delta), now)
            end
        end
        return
    end
    if not (picked and picked.journal and dj.pending[picked.journal]) then
        return
    end
    local a = Journal.attempts[picked.journal]
    if #exacts == 0 or exacts[1] ~= picked then
        Doubt(dj, picked.journal, picked.source == "buyback" and "buyback_unattributed"
            or "ledger_inexact", "gold " .. tostring(delta) .. " did not match the expected amount", now)
    elseif not merchantOpen then
        Doubt(dj, picked.journal, "merchant_closed",
            "the gold came after the merchant window closed", now)
    elseif a then
        a.money = delta
        Journal.Resolve(now)
    end
end

-- Attempts whose gold came are settled by the bags (review P0-35b): one
-- change of the bags is never evidence for two attempts. Attempts of the
-- same kind and key that are waiting together are settled together:
--   vendor sales: confirmed only when the units of all of them with their
--     gold have left the bags (fewer gone: none of them, the allocation is
--     not known);
--   buybacks: only when the units of all of them with their gold are back,
--     and each fits exactly one confirmed sale, a different one (else every
--     sale they fit becomes unknown);
--   a disenchant (cast succeeded): its target slot no longer holds the item
--     AND one unit of that item left the bags (moving it is no evidence).
-- `final` (true, or a set of due decisions: the timeout, Sweep): what is not
-- settled then becomes unknown; a buyback without gold is dropped.
function Journal.Resolve(now, final)
    local dj = DB()
    if not dj then
        return
    end
    now = now or time()
    local counts
    local function Count(key)
        counts = counts or Journal.BagCounts()
        return CountOf(counts, key)
    end
    local function Due(d)
        return final == true or (type(final) == "table" and final[d])
    end
    -- the attempts still waiting, grouped by kind and key (sorted: deterministic)
    local groups, order = {}, {}
    local ids = {}
    for d in pairs(Journal.attempts) do
        ids[#ids + 1] = d
    end
    table.sort(ids)
    for _, d in ipairs(ids) do
        local a = Journal.attempts[d]
        if not dj.pending[d] then
            Journal.attempts[d] = nil
        else
            local g = a.kind .. "|" .. a.key
            if not groups[g] then
                groups[g] = {}
                order[#order + 1] = g
            end
            table.insert(groups[g], d)
        end
    end
    for _, g in ipairs(order) do
        local list = groups[g]
        local kind = Journal.attempts[list[1]].kind
        local key = Journal.attempts[list[1]].key
        local paid, units, allUnits, maxHeld, minHeld = {}, 0, 0, 0, nil
        for _, d in ipairs(list) do
            local a = Journal.attempts[d]
            maxHeld = math.max(maxHeld, a.held or 0)
            minHeld = math.min(minHeld or a.held or 0, a.held or 0)
            allUnits = allUnits + (a.units or 0)
            if a.money then
                paid[#paid + 1] = d
                units = units + a.units
            end
        end
        -- evidence used by a settled attempt is not there for the others of
        -- the group still waiting: their baseline moves past it
        local function Consumed(settled)
            for _, d in ipairs(list) do
                local b = Journal.attempts[d]
                if b and not settled[d] then
                    if kind == "VENDOR" then
                        b.held = math.min(b.held or 0, maxHeld - units)
                    else
                        b.held = math.max(b.held or 0, minHeld + units)
                    end
                end
            end
        end
        if kind == "VENDOR" and #paid > 0 then
            -- every sale of the item still waiting (with its gold or not) must
            -- have left: which of them a smaller change was is not known
            local left = Count(key)
            if left and left <= maxHeld - allUnits then
                local settled = {}
                for _, d in ipairs(paid) do
                    settled[d] = true
                end
                Consumed(settled)
                for _, d in ipairs(paid) do
                    local a = Journal.attempts[d]
                    Journal.Evidence(d, "confirmed", nil, "ledger_exact", "gold " .. a.money
                        .. ", bags " .. a.held .. " -> " .. left .. (#paid > 1 and (", with "
                        .. (#paid - 1) .. " other sale(s) of this item") or ""), now)
                    Journal.sold[#Journal.sold + 1] = { d = d, itemID = a.itemID, link = a.link,
                                                        key = a.key, count = a.units }
                end
            else
                for _, d in ipairs(paid) do
                    if Due(d) then
                        Journal.Evidence(d, "unknown", nil, "bags_unchanged", "gold "
                            .. Journal.attempts[d].money .. " came but the units did not all leave"
                            .. " the bags" .. (#paid > 1 and " (several sales of this item)" or ""), now)
                    end
                end
            end
        elseif kind == "BUYBACK" then
            local back = #paid > 0 and Count(key) or nil
            if back and back >= minHeld + units then
                local settled = {}
                for _, d in ipairs(paid) do
                    settled[d] = true
                end
                Consumed(settled)
                local claimed, clean = {}, true
                for _, d in ipairs(paid) do
                    local fits = FitsOf(key, Journal.attempts[d].units)
                    if #fits ~= 1 or claimed[fits[1]] then
                        clean = false
                    else
                        claimed[fits[1]] = d
                    end
                end
                for _, d in ipairs(paid) do
                    if clean then
                        local a = Journal.attempts[d]
                        Journal.attempts[d] = nil
                        dj.pending[d] = nil
                        Journal.Reverse(FitsOf(key, a.units)[1], a, now)
                    else
                        Doubt(dj, d, "buyback_ambiguous", "the buybacks of this item cannot be"
                            .. " allocated to one confirmed sale each", now)
                    end
                end
            else
                for _, d in ipairs(paid) do
                    if Due(d) then
                        Doubt(dj, d, "buyback_unconfirmed", "the buyback's gold came but the"
                            .. " units did not all come back to the bags", now)
                    end
                end
            end
            for _, d in ipairs(list) do
                local a = Journal.attempts[d]
                if a and not a.money and Due(d) then
                    Journal.attempts[d] = nil    -- no gold: the buyback did not happen
                    dj.pending[d] = nil
                end
            end
        elseif kind == "DISENCHANT" then
            for _, d in ipairs(list) do
                local a = Journal.attempts[d]
                if a.cast then
                    local info = C_Container and C_Container.GetContainerItemInfo(a.bag, a.slot)
                    local left = Count(key)
                    local gone = not (info and info.hyperlink == a.link)
                        and left ~= nil and a.held ~= nil and left <= a.held - 1
                    if gone and Journal.DE_CONFIRM then
                        Journal.Evidence(d, "confirmed", nil, "spellcast", "cast succeeded; its"
                            .. " target left its slot and the bags hold one fewer", now)
                    elseif gone then
                        Journal.Evidence(d, "unknown", nil, "attribution_off", "cast succeeded;"
                            .. " confirmed disenchant attribution is off until J-15", now)
                    elseif Due(d) then
                        Journal.Evidence(d, "unknown", nil, "target_still_there", "cast succeeded"
                            .. " but its target is still in the bags", now)
                    end
                end
            end
        end
    end
end

-- The confirmed vendor sales of this session (for buybacks).
Journal.sold = {}

-- The confirmed sales a buyback of `units` of `key` could be undoing, as
-- they stand now: never one already reversed, or made unknown by an earlier
-- buyback (review P0-35b: candidates are checked again at settlement).
FitsOf = function(key, units)
    local fits = {}
    for _, s in ipairs(Journal.sold) do
        if s.key == key and (units == nil or s.count == units) and not s.reversed
            and not s.doubted then
            fits[#fits + 1] = s
        end
    end
    return fits
end

Journal.bseq = 0            -- buyback attempts of this session

-- An item bought back from the merchant (the ledger's BuybackItem hook):
-- nothing is reversed yet. Returns a token (unique per attempt, also for
-- the same item twice in one second) the ledger keeps with its pending
-- gold; the reversal needs the gold (unique, exact, merchant open) and the
-- units back in the bags (Resolve).
function Journal.Buyback(link, count, now)
    local ok, out = pcall(function()
        local dj = DB()
        if not (dj and Journal.session and type(link) == "string") then
            return nil
        end
        now = now or time()
        local itemID = tonumber(link:match("item:(%d+)"))
        if not itemID then
            return nil
        end
        local key = ItemKey({ itemID = itemID }, link)
        local units = tonumber(count) or 1
        if #FitsOf(key, units) == 0 then
            return nil
        end
        Journal.bseq = Journal.bseq + 1
        local token = string.format("B:%s:%d", Journal.session, Journal.bseq)
        dj.pending[token] = now .. "|BUYBACK"
        Journal.attempts[token] = { kind = "BUYBACK", key = key, units = units,
                                    held = CountOf(Journal.BagCounts(), key) or 0 }
        return token
    end)
    if ok then
        return out
    end
    Journal.errors = (Journal.errors or 0) + 1
    Journal.lastError = tostring(out)
    return nil
end

-- Buyback `a` settled on sale `s` (its only fit): reversed, once.
function Journal.Reverse(s, a, now)
    if not s or s.reversed then
        return
    end
    s.reversed = true
    Journal.Evidence(s.d, "reversed", nil, "buyback",
        "bought back from the merchant: " .. tostring(a.units), now)
    local dj = DB()
    if dj then
        Journal.AttemptResult(dj, s.d, "r", s.count)
    end
end

-- Disenchant ------------------------------------------------------------------------

-- Confirmed DISENCHANT needs the cast's success AND its target slot no
-- longer holding the item (review P0-36). In-game case J-15 decides whether
-- Forever gives both; false: a successful cast stays unknown.
Journal.DE_CONFIRM = false   -- off until J-15 (user, 14-12-2026)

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
-- (hooks of UseContainerItem / PickupContainerItem). A second, different
-- item clicked while the first is still recent makes the target ambiguous.
function Journal.Target(bag, slot)
    pcall(function()
        if not (SpellIsTargeting and SpellIsTargeting() and C_Container) then
            return
        end
        local info = C_Container.GetContainerItemInfo(bag, slot)
        if not (info and info.itemID) then
            return
        end
        local now = time()
        local t = Journal.target
        if t and now - t.at <= Journal.TARGET_SECONDS and (t.bag ~= bag or t.slot ~= slot) then
            t.ambiguous, t.at = true, now
            return
        end
        Journal.target = { info = info, bag = bag, slot = slot, link = info.hyperlink, at = now }
    end)
end

Journal.casts = {}          -- cast GUID -> decision id (this session)

-- A capture this client does not support well enough to attribute: counted
-- (an overflow line "unsupported:<ACTION>"), never recorded as an action.
local function Unsupported(dj, action, why)
    local _, seq = NextId(dj)
    Overflow(dj, seq, "unsupported", action)
    Journal.unsupported = (Journal.unsupported or 0) + 1
    Journal.lastUnsupported = why
end

-- The Disenchant cast was sent: DISENCHANT, an explicit attempt on the one
-- item clicked for it (one unit). No clicked item, a stale one or two
-- different ones: counted as unsupported, nothing recorded. Returns the
-- decision id.
function Journal.DisenchantSent(castGUID, now)
    local ok, out = pcall(function()
        local dj = DB()
        now = now or time()
        if not (dj and Journal.session and Journal.CaptureOn()) then
            return nil
        end
        local t = Journal.target
        Journal.target = nil
        if not (t and now - t.at <= Journal.TARGET_SECONDS) then
            Unsupported(dj, "DISENCHANT", "no item clicked for the cast")
            return nil
        elseif t.ambiguous then
            Unsupported(dj, "DISENCHANT", "several items clicked for the cast")
            return nil
        end
        local key = ItemKey(t.info)
        local held = CountOf(Journal.BagCounts(), key)
        local o = ActionOpportunity(dj, key, held, now)
        if not o then
            return nil
        end
        local d = Dispose(dj, key, o, "DISENCHANT", "spell", 1, { ex = "sent" }, now)
        dj.pending[d] = now .. "|DISENCHANT"
        Journal.attempts[d] = { kind = "DISENCHANT", key = key, bag = t.bag, slot = t.slot,
                                link = t.link, units = 1, held = held }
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
-- INTERRUPTED) of a cast whose sent event was seen. A success with no sent
-- event is counted as unsupported (the target cannot be told), never
-- recorded.
function Journal.DisenchantResult(castGUID, succeeded, event, now)
    now = now or time()
    local dj = DB()
    local d = castGUID and Journal.casts[castGUID] or nil
    if not d then
        if succeeded and dj and Journal.session and Journal.CaptureOn() then
            Unsupported(dj, "DISENCHANT", "a cast succeeded with no sent event seen")
        end
        return
    end
    if not (dj and dj.pending[d]) then
        return                          -- already settled: repeated events change nothing
    end
    local a = Journal.attempts[d]
    if succeeded then
        if a then
            a.cast = true
            Journal.Resolve(now)
        end
    elseif a and a.cast then
        return                          -- a failure after the success: the success stands
    else
        Journal.casts[castGUID] = nil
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
        -- decision 12: the original flip target, chosen with "Flip price"
        if p.flipTarget and c.ap == p.flipTarget and c.ap ~= c.rp then
            codes[#codes + 1] = "USER_FLIP_TARGET"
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
            Journal.Evaluated(item, c.rp, now, c.rk, rec)
            o = Journal.ParseOpen(dj.open[key])
        end
        if o then
            Touch(o, item.count)
            dj.open[key] = OpenText(o)
            OppFields(c, o)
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
            -- (an attempt: its units stay explainable until its execution is
            -- known, review P0-37)
            if c.key and c.o then
                local held = c.oq or (p.item and p.item.count)
                local left = held and p.quantity and math.max(0, held - p.quantity) or 0
                if dj.open[c.key] and (Journal.ParseOpen(dj.open[c.key]) or {}).id == c.o then
                    dj.open[c.key] = nil
                end
                dj.closed[c.key] = ClosedText({ id = c.o, at = now, rest = left,
                                                units = tonumber(p.quantity), d = c.d, st = "p" })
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
    lines[#lines + 1] = string.format("Not attributable this session: %d (last: %s). Observation"
        .. " interrupted %d time(s) (last: %s). VENDOR and DISENCHANT evidence: operationally"
        .. " unvalidated until in-game cases J-12..J-16 pass; confirmed DISENCHANT %s.",
        Journal.unsupported or 0, tostring(Journal.lastUnsupported or "none"),
        tonumber(dj.interruptions) or 0, tostring(dj.lastInterruption or "none"),
        Journal.DE_CONFIRM and "ON" or "off")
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

-- the bags changed: attempts waiting for them (a vendor sale's units gone,
-- a buyback's back, a disenchant's target gone) are settled
ns.RegisterEvent("BAG_UPDATE_DELAYED", function()
    pcall(Journal.NoteBags)
    pcall(Journal.Resolve)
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
