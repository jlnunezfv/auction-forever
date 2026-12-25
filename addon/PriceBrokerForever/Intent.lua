-- Price Broker Forever: purchase identity, buy intents and the automatic
-- spending limit (report 45 B2a, product owner decisions of 20-12-2026).
--
-- * Every purchase sent from the Buy tab gets an id "<install>:<seq>" at
--   Confirm (before the game answers), kept in buyOpen and in its buyLog row.
--   The app stores purchases by that id and acknowledges them
--   (AppData.buyAck, like the journal's journalAck): a row with an id is never
--   trimmed from buyLog before the app has stored it.
-- * Buy intents: the units of a resale entry (your buy list or an automatic
--   flip) count per intent, keyed by market + item + suffix (Intent.Key), not
--   per start time. Editing an entry, re-exporting, /reload, the source
--   changing (yours -> automatic) or an automatic flip leaving the list and
--   coming back within AUTO_DAYS of valid data keep the intent and what was
--   bought. Removing an entry in the app and adding it again is a new intent
--   (the app sends a new intentId). An automatic flip never widens the units
--   of an intent you opened (decision 10), and a later, larger recommendation
--   never widens its own first authorisation.
-- * Automatic spending limit (decision Q4): automatic purchases of the last
--   24 h (or 7 days) on one account and region, whatever the character,
--   market, session, export or /reload. A purchase counts once (a union by id
--   and time of Confirm of the app's list, this addon's log and the open
--   purchase); the one being decided is not open yet and is added by the most
--   it may cost. Purchases waiting for an answer, and gold that left a
--   character without a record (a crash before the game saved), reserve the
--   limit. Automatic purchases are only
--   allowed on the one installation the app names (several installations
--   cannot share a limit strictly between two exports).
--
-- Crafting materials keep their own counter (Buy.Counter, decision Q3).
-- Automatic flips are still locked (Buy.AUTO_FLIPS_LOCKED, report 45 §18):
-- these rules decide nothing while the lock is on.
local _, ns = ...

local Intent = {}
ns.Intent = Intent

Intent.AUTO_DAYS = 7            -- an automatic intent ends this long after its last valid sighting
Intent.LOG_HARD = 2000          -- unacknowledged purchase rows that stop automatic purchases
Intent.CLOCK_SLACK = 300        -- the game clock may be this far behind the newest purchase
Intent.KEEP_DAYS = 8            -- acknowledged rows kept at least this long (the 7-day window + 1)
Intent.VALID_DATA_H = 24        -- a load counts as a valid sighting with app data this fresh
Intent.GAP_MIN = 10000          -- 1g: smaller unexplained gold drops are ignored (absolute)

local function DB()
    return ns.db
end

local function Ranges(text)
    local out = {}
    for a, b in tostring(text or ""):gmatch("(%d+)%-?(%d*)") do
        out[#out + 1] = { tonumber(a), tonumber(b ~= "" and b or a) }
    end
    return out
end

-- Identity --------------------------------------------------------------------------------

-- The id of this installation: the decision journal's (one per account
-- SavedVariables file), else one of its own.
function Intent.Install()
    local db = DB()
    if not db then
        return nil
    end
    local dj = db.dj
    if type(dj) == "table" and type(dj.install) == "string" and dj.install ~= "" then
        return dj.install
    end
    if type(db.buyInstall) ~= "string" or db.buyInstall == "" then
        local parts = {}
        for _ = 1, 4 do
            parts[#parts + 1] = string.format("%02x", math.random(0, 255))
        end
        db.buyInstall = table.concat(parts) .. string.format("%x", (time() or 0) % 65536)
    end
    return db.buyInstall
end

function Intent.NewBuyId(seq)
    local install = Intent.Install()
    if not (install and seq) then
        return nil
    end
    return install .. ":" .. tostring(seq)
end

-- The id the app gives a purchase row of 2.13 (no id): the same text on both
-- sides, so a legacy automatic purchase counts once too.
function Intent.LegacyId(b)
    return string.format("legacy:%s:%s:%s:%s", tostring(b.at or 0), tostring(b.itemID or 0),
        tostring(b.quantity or 0), tostring(b.unitPrice or 0))
end

function Intent.SplitId(id)
    local install, seq = tostring(id or ""):match("^([^:]+):(%d+)$")
    return install, tonumber(seq)
end

-- Was purchase `id` stored by the app (AppData.buyAck[install] = "1-57,59")?
function Intent.IsAcked(id, app)
    local install, seq = Intent.SplitId(id)
    app = app or ns.Data:App()
    local acks = app and type(app.buyAck) == "table" and app.buyAck[install] or nil
    if not (seq and acks) then
        return false
    end
    for _, r in ipairs(Ranges(acks)) do
        if seq >= r[1] and seq <= r[2] then
            return true
        end
    end
    return false
end

local function MaxAcked(app, install)
    local acks = app and type(app.buyAck) == "table" and app.buyAck[install] or nil
    local top = 0
    for _, r in ipairs(Ranges(acks)) do
        top = math.max(top, r[2] or 0)
    end
    return top
end

-- Never give an id the app already holds: after a restored or copied
-- SavedVariables file the counter may be behind (independent review P0-1).
function Intent.SeqFloor()
    local db = DB()
    if not db then
        return
    end
    local install = Intent.Install()
    local app = ns.Data:App()
    local top = math.max(db.buyOpenSeq or 0, MaxAcked(app, install))
    local cfg = Intent.SpendConfig(app)
    for _, b in ipairs(cfg and type(cfg.buys) == "table" and cfg.buys or {}) do
        local i, seq = Intent.SplitId(b.id)
        if i == install and seq and seq > top then
            top = seq
        end
    end
    db.buyOpenSeq = top
end

-- Unacknowledged rows (they pause automatic purchases past LOG_HARD).
function Intent.Pressure()
    local db = DB()
    if not db then
        return nil
    end
    local app = ns.Data:App()
    local unacked = 0
    for _, b in ipairs(db.buyLog or {}) do
        if b.id and not Intent.IsAcked(b.id, app) then
            unacked = unacked + 1
        end
    end
    db.buyLogPressure = unacked > Intent.LOG_HARD and unacked or nil
    return db.buyLogPressure
end

-- The purchase log may only drop rows the app has stored: legacy rows (no
-- id; automatic ones only past KEEP_DAYS, they still count in the spending
-- window) and acknowledged rows older than KEEP_DAYS go first. Rows the app has
-- not stored are kept; past LOG_HARD of them automatic purchases stop
-- (db.buyLogPressure) until the app imports them.
function Intent.Trim(log, cap, now)
    now = now or time()
    local app = ns.Data:App()
    local old = now - Intent.KEEP_DAYS * 86400
    local i = 1
    while #log > cap and i <= #log do
        local b = log[i]
        local legacy = not b.id and (b.source ~= "flip" or (b.at or 0) < old)
        if legacy or (b.id and Intent.IsAcked(b.id, app) and (b.at or 0) < old) then
            table.remove(log, i)
        else
            i = i + 1
        end
    end
    Intent.Pressure()
end

-- Buy intents -----------------------------------------------------------------------------

-- The intent key of an entry: market + item + suffix + "resale" for your buy
-- list and automatic flips; nil for crafting materials (their own counter).
function Intent.Key(e)
    if not e or e.source == "craft" then
        return nil
    end
    return string.format("%s:%s:%s:resale", e.market or "", tostring(e.itemID), e.suffix or "")
end

local function Store()
    local db = DB()
    if not db then
        return nil
    end
    if type(db.intents) ~= "table" then
        Intent.Migrate()
    end
    db.intentPast = type(db.intentPast) == "table" and db.intentPast or {}
    if type(db.intentUsed) ~= "table" then
        -- fourth review P1-1: every unit bought on a key, by any intent, never
        -- lowered by closing one (only a failed purchase gives units back). A
        -- file of an early B2a build without it starts from what it holds
        db.intentUsed = {}
        for ik, past in pairs(db.intentPast) do
            db.intentUsed[ik] = math.max(db.intentUsed[ik] or 0, tonumber(past.n) or 0)
        end
        for ik, rec in pairs(db.intents) do
            db.intentUsed[ik] = math.max(db.intentUsed[ik] or 0, (rec.base or 0) + (rec.n or 0))
        end
    end
    return db.intents
end

-- Units bought on intent key `ik` so far, by every intent (yours and automatic).
function Intent.Used(ik)
    local db = DB()
    if not (db and ik and Store()) then
        return 0
    end
    return db.intentUsed[ik] or 0
end

local function NoteUsed(ik, units)
    local db = DB()
    if db and ik and type(db.intentUsed) == "table" then
        db.intentUsed[ik] = math.max(0, (db.intentUsed[ik] or 0) + units)
    end
end

local function Close(ik, rec, now)
    local db = DB()
    local n = (rec.base or 0) + (rec.n or 0)
    db.intentPast[ik] = { id = rec.id, n = n, lastBuy = rec.lastBuy or rec.carriedBuy,
                          closed = now, origin = rec.origin }
    -- a closed id never opens again at 0 (an older Data.lua after a restore)
    db.intentClosed = type(db.intentClosed) == "table" and db.intentClosed or {}
    if rec.origin == "list" and rec.id ~= "list" and rec.id ~= "legacy" then
        db.intentClosed[rec.id] = n
    end
    db.intents[ik] = nil
end

-- Delta review 2, D-2 (back to Price Broker 2.13.0 and forward again): 2.13
-- counts your entries only in its counter per start time (buyCount, kept up to
-- date by this version too: Buy's LegacyCount), and this version read that
-- counter only once (Migrate). An entry's intent remembers how far it has
-- seen the counter (rec.legacy); units the counter gained without this
-- version (bought with 2.13) are added once to the intent's base and to
-- intentUsed. It never lowers anything, and while only this version buys the
-- counter moves with the intent, so nothing is counted twice.
local function LegacyCounter(rec, e)
    local db = DB()
    local key = ns.Buy and ns.Buy.EntryKey and ns.Buy.EntryKey(e)
    local c = key and type(db.buyCount) == "table" and db.buyCount[key]
    local since = type(c) == "table" and tonumber(c.since)
    if since and rec.added and since == tonumber(rec.added) then
        return c, since
    end
    return nil
end

-- `baseline`: a new intent replacing another one of the same start time (the
-- counter's units are the other one's): it starts from what the counter holds.
local function Reconcile(ik, rec, e, baseline)
    if not (rec and rec.origin == "list" and e and e.source == "list") then
        return
    end
    local c, since = LegacyCounter(rec, e)
    if not c then
        return
    end
    local n = tonumber(c.n) or 0
    local seen = type(rec.legacy) == "table" and tonumber(rec.legacy.since) == since
                 and tonumber(rec.legacy.n) or nil
    local more = 0
    if seen then
        more = n - seen
    elseif not baseline then
        more = n - Intent.Consumed(rec)     -- first look (an older 2.14 build): never more than it holds
    end
    if more > 0 then
        rec.base = (rec.base or 0) + more
        NoteUsed(ik, more)
    end
    rec.legacy = { since = since, n = n }
end

-- Buy's LegacyCount / Resolve moved the 2.13 counter `c` of entry key `ik`
-- with this version's own purchase: the intent has seen it.
function Intent.LegacySeen(ik, c)
    local intents = ik and type(c) == "table" and Store()
    local rec = intents and intents[ik]
    local since = tonumber(c and c.since)
    if rec and rec.origin == "list" and since and rec.added and since == tonumber(rec.added) then
        rec.legacy = { since = since, n = tonumber(c.n) or 0 }
    end
end

-- The current intent of entry `e` (made when missing); nil for crafting.
function Intent.For(e, now)
    local ik = Intent.Key(e)
    local intents = ik and Store()
    if not intents then
        return nil
    end
    now = now or time()
    local rec = intents[ik]
    if e.source == "list" then                 -- your buy list: the app names the intent
        local id = e.intentId or "list"        -- an older app sends none: one intent per key
        Reconcile(ik, rec, e)                  -- D-2: what 2.13 bought meanwhile, before anything closes
        local replaced = rec and rec.added     -- the start time of an intent closed below
        if rec and rec.id ~= id then
            local unnamed = rec.id == "legacy" or rec.id == "list"
            -- an entry of before B2a removed and added again in the app has a
            -- newer `added` (an edit keeps it): a new intent (review P1-3)
            local readded = unnamed and e.added and rec.added and e.added > rec.added
            -- RC1 (going back to app 2.0.619): an older app sends the same
            -- entry (the same `added`: never removed) without its intentId.
            -- It keeps its named intent and what it bought
            local older = not e.intentId and not unnamed and rec.origin == "list"
                          and not rec.expired and e.added and rec.added and e.added == rec.added
            if older then
                id = rec.id
            elseif rec.expired or readded or (rec.origin == "list" and not unnamed) then
                Close(ik, rec, now)            -- removed and added again in the app: a new one
                rec = nil
            elseif rec.origin == "flip" and tostring(rec.id):sub(1, 5) == "auto:" then
                if rec.fromList and rec.fromList ~= id then
                    -- the automatic intent that followed a removed entry of
                    -- yours, and now a new entry: a new intent (fifth review P2-A)
                    Close(ik, rec, now)
                    rec = nil
                else
                    -- an automatic flip becoming yours keeps what this intent
                    -- bought, never what earlier intents bought (carried only
                    -- for automatic purchases); the same entry back keeps its
                    -- own count (fifth review P2-B)
                    local closed = DB().intentClosed
                    rec.base = closed and closed[id] or 0
                    rec.id = id
                end
            else
                rec.id = id                    -- migrated or unnamed so far: the same
            end                                -- units (changing the source keeps them)
        end
        local fresh = not rec
        if not rec then
            local closed = DB().intentClosed
            rec = { id = id, origin = "list", opened = now, n = 0,
                    base = closed and closed[id] or 0 }
            intents[ik] = rec
        end
        rec.origin = "list"
        rec.expired, rec.absentFrom = nil, nil
        rec.authorised = e.units
        rec.added = e.added or rec.added
        rec.lastSeen = now
        Reconcile(ik, rec, e, fresh and replaced ~= nil and e.added ~= nil
                  and tonumber(replaced) == tonumber(e.added))
        return rec
    end
    -- an automatic flip. The app never sends a flip and an entry of yours for
    -- the same key, so an entry's intent found here was removed from your list:
    -- it no longer authorises anything (fourth review P1-1) and ends
    -- What the intent it replaces authorised still caps the new one, it never
    -- widens it: an entry of yours (decision 10: 100 of 100 bought, 0 left for a
    -- flip of 4,302) or an expired automatic intent (decision 3; fourth review
    -- P2-8: an export without flips that looked like an absence widens nothing)
    local cap, fromList
    if rec and (rec.expired or rec.origin == "list") then
        cap = tonumber(rec.authorised)
        fromList = rec.origin == "list" and rec.id or nil
        Close(ik, rec, now)
        rec = nil
    end
    if not rec then
        local past = DB().intentPast[ik]
        -- Q2 + PO decision 3 (20-12 20:16): an expiry, or any time passing (30,
        -- 60, 180 days...), never authorises a full buy again. Every unit
        -- bought on this key before, by earlier automatic intents or by your
        -- own entries, stays consumed until B2b can show the position was
        -- closed (exposure). Your own entries and manual buys are not limited
        local carry = math.max(Intent.Used(ik), past and tonumber(past.n) or 0)
        local carriedBuy = carry > 0 and past and past.lastBuy or nil
        local authorised = e.units
        if cap and (not authorised or cap < authorised) then
            authorised = cap
        end
        rec = { id = "auto:" .. ik .. ":" .. now, origin = "flip", opened = now, n = 0, base = carry,
                carriedBuy = carriedBuy, authorised = authorised, lastSeen = now, fromList = fromList }
        intents[ik] = rec
    end
    if rec.origin == "flip" and e.units and (not rec.authorised or e.units < rec.authorised) then
        rec.authorised = rec.authorised or e.units   -- never widened by a later, larger recommendation
    end
    return rec
end

function Intent.Consumed(rec)
    return (rec and ((rec.base or 0) + (rec.n or 0))) or 0
end

-- Units still wanted of a resale entry (nil = no limit). Your entry: its
-- units minus what its intent bought. An automatic flip: what is left of the
-- intent's authorisation (yours when you opened it), and never more than
-- the units recommended now.
function Intent.Remaining(e)
    if not e.units then
        return nil
    end
    local rec = Intent.For(e)
    if not rec then
        return e.units
    end
    local used = Intent.Consumed(rec)
    if e.source == "flip" then
        return math.max(0, math.min((rec.authorised or e.units) - used, e.units))
    end
    return math.max(0, e.units - used)
end

function Intent.Count(e, units, now)
    local rec = Intent.For(e, now)
    if rec then
        rec.n = math.max(0, (rec.n or 0) + units)
        NoteUsed(Intent.Key(e), units)
        if units > 0 then
            rec.lastBuy = now or time()
        end
    end
end

-- Gives back the units of a failed open purchase, to the intent it was sent for.
function Intent.GiveBack(o)
    local intents = Store()
    local rec = intents and o and o.ik and intents[o.ik]
    if rec and rec.id == o.intentId then
        rec.n = math.max(0, (rec.n or 0) - (o.quantity or 0))
        NoteUsed(o.ik, -(o.quantity or 0))
        return true
    end
    return false
end

-- R-01: a purchase confirmed with Price Broker 2.13 (no intent) that was still
-- open when B2a migrated the counters, answered "failed" afterwards: its units
-- were moved into the migrated intent's base, so they go back there.
function Intent.GiveBackLegacy(o)
    local intents = Store()
    if not (intents and o and not o.ik and o.key) then
        return false
    end
    local market, item, suffix, source = tostring(o.key):match("^([^:]*):([^:]*):([^:]*):([^:]*)$")
    if source ~= "list" and source ~= "flip" then
        return false
    end
    local ik = string.format("%s:%s:%s:resale", market, item, suffix)
    local rec = intents[ik]
    local migrated = rec and tonumber(rec.migratedAt)
    if not (migrated and (tonumber(o.at) or 0) <= migrated and (rec.base or 0) > 0) then
        return false                 -- confirmed after the migration: not in the base
    end
    -- fourth review P2-1: only a purchase the migrated counter held (2.13
    -- gave units back only to the counter of the same start time, as Buy does)
    local since = rec.legacySince and rec.legacySince[source]
    if since == nil or tonumber(o.since) ~= since then
        return false                 -- fifth review P2-F: no counter of that start migrated
    end
    rec.base = math.max(0, (rec.base or 0) - (o.quantity or 0))
    NoteUsed(ik, -(o.quantity or 0))
    return true
end

-- A valid sighting: app data at most VALID_DATA_H old. Missing data, a failed
-- export or no export at all never count as an automatic flip having left.
function Intent.ValidLoad(app, now)
    now = now or time()
    local at = app and tonumber(app.generatedAt)
    return at ~= nil and now - at <= Intent.VALID_DATA_H * 3600 and now >= at - Intent.CLOCK_SLACK
end

-- At every load: sightings of the entries of the list and the end of the
-- automatic intents not seen for AUTO_DAYS of valid data.
function Intent.Seen(now)
    local intents = Store()
    if not intents then
        return
    end
    now = now or time()
    local app = ns.Data:App()
    if not Intent.ValidLoad(app, now) then
        return
    end
    local present = {}
    for _, e in ipairs(app.shopping or {}) do
        local ik = Intent.Key(e)
        if ik then
            present[ik] = true
            local rec = intents[ik]
            if rec and not rec.expired then
                rec.lastSeen, rec.absentFrom = now, nil
            end
        end
    end
    -- an automatic intent ends after AUTO_DAYS of valid data without it. Only
    -- the time between two valid loads both lacking it counts, and a gap with no
    -- valid data longer than VALID_DATA_H counts as nothing: days without
    -- information are never evidence that it stayed away (review P2-3, R-02)
    local db = DB()
    local prev = tonumber(db.intentValidAt)
    for ik, rec in pairs(intents) do
        if not present[ik] and rec.origin == "flip" and not rec.expired then
            if rec.absentFrom == nil then
                rec.absentFrom, rec.absentFor = math.max(now, rec.lastSeen or 0), 0
            elseif prev and prev >= rec.absentFrom and now > prev
                    and now - prev <= Intent.VALID_DATA_H * 3600 then
                rec.absentFor = (rec.absentFor or 0) + (now - prev)
            end
            if (rec.absentFor or 0) >= Intent.AUTO_DAYS * 86400 then
                rec.expired = true
            end
        end
    end
    db.intentValidAt = now
end

-- First load with B2a: the counters of 2.13 (buyCount, per start time) are
-- carried over as the base of the intents, never added to the purchase log
-- again (rows without an id are legacy). buyCount itself is kept, so an
-- older addon still works after a downgrade.
function Intent.Migrate()
    local db = DB()
    if not db or type(db.intents) == "table" then
        return
    end
    db.intents = {}
    db.intentPast = type(db.intentPast) == "table" and db.intentPast or {}
    db.intentUsed = type(db.intentUsed) == "table" and db.intentUsed or {}
    for key, c in pairs(db.buyCount or {}) do
        local market, item, suffix, source = tostring(key):match("^([^:]*):([^:]*):([^:]*):([^:]*)$")
        if (source == "list" or source == "flip") and type(c) == "table" then
            local ik = string.format("%s:%s:%s:resale", market, item, suffix)
            local rec = db.intents[ik] or { id = "legacy", origin = source, opened = c.since or time(),
                                            n = 0, base = 0, migratedAt = time() }
            rec.base = (rec.base or 0) + (c.n or 0)
            db.intentUsed[ik] = (db.intentUsed[ik] or 0) + (c.n or 0)
            if tonumber(c.since) then
                rec.legacySince = rec.legacySince or {}
                rec.legacySince[source] = tonumber(c.since)
            end
            if (c.n or 0) > 0 then           -- 2.13 stamps c.at at every count
                local when = tonumber(c.at) or tonumber(c.since)
                if when then                 -- no date: unknown, always carried (review N3)
                    rec.lastBuy = math.max(rec.lastBuy or 0, when)
                end
            end
            if source == "list" then
                rec.origin = "list"
                rec.added = tonumber(c.since)  -- 2.13 counted your entries from `added`
                rec.legacy = tonumber(c.since) and { since = tonumber(c.since), n = c.n or 0 } or nil
            end
            db.intents[ik] = rec
        end
    end
end

-- Automatic spending limit ----------------------------------------------------------------

-- The limit the app sends (AppData.autoSpend): cap in copper, window in
-- hours, the one installation allowed. nil from an older app.
function Intent.SpendConfig(app)
    app = app or ns.Data:App()
    local a = app and app.autoSpend
    if type(a) ~= "table" then
        return nil
    end
    return a
end

-- The window in seconds. A shorter window set in the app never frees the
-- limit at once: the longer one applies until it has passed since the change.
function Intent.WindowSeconds(now, cfg)
    now = now or time()
    cfg = cfg or Intent.SpendConfig()
    local h = tonumber(cfg and cfg.windowH)
    -- the app's record of a shortened window (third review P1-B): it survives a
    -- restored or new SavedVariables file and a Data.lua without autoSpend
    local hold = 0
    if cfg and tonumber(cfg.holdH) and now < (tonumber(cfg.holdUntil) or 0) then
        hold = tonumber(cfg.holdH)
    end
    local db = DB()
    if not h then
        -- no limit sent (older app, export error): nothing is recorded, so a
        -- missing value never looks like a change of the window
        local w = db and type(db.autoWindow) == "table" and db.autoWindow or nil
        return math.max(w and w.h or 24, hold) * 3600
    end
    if not db then
        return math.max(h, hold) * 3600
    end
    local w = type(db.autoWindow) == "table" and db.autoWindow or nil
    if not w then
        db.autoWindow = { h = h, changed = now }
        return math.max(h, hold) * 3600
    end
    if w.h ~= h then
        w.prev, w.h, w.changed = w.h, h, now
    end
    if w.prev and w.prev > h and now < (w.changed or now) + w.prev * 3600 then
        return math.max(w.prev, hold) * 3600
    end
    return math.max(h, hold) * 3600
end

-- Gold that left a character without a record (Ledger, at login): reserves the
-- limit and stops automatic purchases until the window has passed or you
-- confirm in the app that no automatic purchase was lost. The first time is
-- kept: logging in again does not start it again.
function Intent.MoneyGap(charName, delta, money, now)
    local db = DB()
    if not db or not delta or delta >= 0 then
        return
    end
    -- only where automatic purchases can be made: here a crash could have
    -- lost one. The threshold is fixed (GAP_MIN), never a share of the
    -- gold: on a rich character a share would hide several limits (review P0-2)
    local cfg = Intent.SpendConfig()
    if not (cfg and (tonumber(cfg.cap) or 0) > 0 and cfg.install == Intent.Install()) then
        return
    end
    local drop = -delta
    local o = db.buyOpen                       -- a purchase still open explains its own gold
    if type(o) == "table" and tonumber(o.total) and (not o.character or o.character == charName) then
        drop = drop - tonumber(o.total)
    end
    if drop < Intent.GAP_MIN then
        return
    end
    now = now or time()
    local inc = db.autoIncident
    if type(inc) == "table" and not Intent.IncidentOver(inc, now) then
        inc.amount = (inc.amount or 0) + drop    -- a second gap adds to the open one
        inc.last = now                           -- ...and needs its own acknowledgement
        return
    end
    -- a new incident. One the app sent back (this file was restored without
    -- it) still reserves beside it: OpenIncident joins them (fourth review P1-2)
    db.autoIncident = { at = now, last = now, char = charName, amount = drop }
end

function Intent.IncidentOver(inc, now, cfg)
    if type(inc) ~= "table" then
        return true
    end
    now = now or time()
    cfg = cfg or Intent.SpendConfig()
    if cfg and tonumber(cfg.incidentAck) and tonumber(cfg.incidentAck) >= (inc.last or inc.at or 0) then
        return true
    end
    -- a later gap reserves for a whole window too (second review N1)
    return now >= (inc.last or inc.at or 0) + Intent.WindowSeconds(now, cfg)
end

function Intent.OpenIncident(now)
    local db = DB()
    local inc = db and db.autoIncident
    local mine = type(inc) == "table" and not Intent.IncidentOver(inc, now) and inc or nil
    -- the one the app imported and sends back (third review P1-A): a restored
    -- SavedVariables file without it keeps the pause
    local cfg = Intent.SpendConfig()
    local sent = cfg and cfg.incident
    if not (type(sent) == "table" and tonumber(sent.at) and not Intent.IncidentOver(sent, now, cfg)) then
        sent = nil
    end
    if not (mine and sent) then
        return mine or sent
    end
    -- both open (fourth review P1-2): every incident once, by its start, with
    -- its larger amount. The app sends the incidents it holds (parts; an older
    -- app one total), so the one this file holds is never counted twice
    -- (fifth review P2-C) and the one the app kept is never hidden by a new gap
    local parts = {}
    local function add(at, amount)
        at, amount = tonumber(at), tonumber(amount) or 0
        if at then
            parts[at] = math.max(parts[at] or 0, amount)
        end
    end
    if type(sent.parts) == "table" and #sent.parts > 0 then
        for _, p in ipairs(sent.parts) do
            if type(p) == "table" then
                add(p.at, p.amount)
            end
        end
    else
        add(sent.at, sent.amount)
    end
    add(mine.at, mine.amount)
    local amount = 0
    for _, a in pairs(parts) do
        amount = amount + a
    end
    -- never less than the total the app sent (sixth review P2-2: damaged parts)
    amount = math.max(amount, tonumber(sent.amount) or 0)
    return { at = math.min(tonumber(mine.at), tonumber(sent.at)),
             last = math.max(tonumber(mine.last or mine.at), tonumber(sent.last or sent.at)),
             char = mine.char or sent.char, amount = amount }
end

-- Automatic purchases of the window: the app's list, this addon's log and the
-- open purchase, each id once, without `exclude`; an open incident reserves its
-- amount. (total spent, newest purchase time)
function Intent.AutoSpent(now, exclude)
    now = now or time()
    local cfg = Intent.SpendConfig()
    local from = now - Intent.WindowSeconds(now, cfg)
    -- one purchase = one id at one time of Confirm: the same id at another
    -- time (a counter set back by a restored file) is another purchase, and
    -- when the app and the addon both hold it the higher total counts
    local totals, ats, newest = {}, {}, 0
    local function add(id, at, total)
        at, total = tonumber(at) or 0, tonumber(total) or 0
        newest = math.max(newest, at)
        if not id or id == exclude then
            return
        end
        local key = tostring(id) .. "@" .. at
        if not totals[key] or total > totals[key] then
            totals[key], ats[key] = total, at
        end
    end
    for _, b in ipairs(cfg and type(cfg.buys) == "table" and cfg.buys or {}) do
        add(b.id, b.at, b.total)
    end
    local db = DB()
    for _, b in ipairs(db and db.buyLog or {}) do
        if b.auto and b.id then
            add(b.id, b.at, b.total or (b.quantity or 0) * (b.unitPrice or 0))
        elseif not b.id and b.source == "flip" then   -- a 2.13 row: automatic, no id yet
            add(Intent.LegacyId(b), b.at, (b.quantity or 0) * (b.unitPrice or 0))
        end
    end
    local o = db and db.buyOpen
    if o and o.auto and o.id then
        add(o.id, o.at, math.max(tonumber(o.total) or 0, tonumber(o.reserve) or 0))
    end
    local spent = 0
    for key, total in pairs(totals) do
        if ats[key] >= from then
            spent = spent + total
        end
    end
    local inc = Intent.OpenIncident(now)
    if inc then
        spent = spent + (inc.amount or 0)
    end
    return spent, newest
end

-- What is left of the limit now (copper, never negative), or nil without one.
function Intent.AutoLeft(now)
    local cfg = Intent.SpendConfig()
    if not cfg then
        return nil
    end
    local spent = Intent.AutoSpent(now)
    return math.max(0, (tonumber(cfg.cap) or 0) - spent), spent, tonumber(cfg.cap) or 0
end

-- Why an automatic purchase of `total` copper (nil: only that some limit is
-- left) may not be made now: (text, trace code) or nil. `exclude`: an id
-- left out of the spending (none at Ask price and Confirm: the purchase being
-- decided is not open yet).
function Intent.AutoSpendBlocked(e, total, exclude, now)
    if not (e and e.source == "flip") then
        return nil
    end
    now = now or time()
    local app = ns.Data:App()
    local cfg = Intent.SpendConfig(app)
    if not cfg then
        return "Automatic flip: this app data has no spending limit (an older app). Not bought.",
            "autoNoLimit"
    end
    local install = Intent.Install()
    if not cfg.install or cfg.install == "" or cfg.install ~= install then
        return string.format("Automatic purchases are allowed only on the installation chosen in the"
            .. " app (this one is %s). Not bought.", tostring(install)), "autoInstall"
    end
    if cfg.blocked then
        return "Automatic purchases are paused by the app: " .. tostring(cfg.blocked), "autoAppBlocked"
    end
    local db = DB()
    if db and Intent.Pressure() then
        return string.format("Automatic purchases are paused: %d purchases are not in the app yet."
            .. " Let the app import them (/reload, then wait for the import).", db.buyLogPressure),
            "autoLogFull"
    end
    if db then
        db.buyAckSeen = type(db.buyAckSeen) == "table" and db.buyAckSeen or {}
        local seenTop, nowTop = db.buyAckSeen[install] or 0, MaxAcked(app, install)
        if nowTop < seenTop then
            return "Automatic purchases are paused: the app acknowledges fewer purchases than before"
                .. " (a restored database?). Let the app import again.", "autoAckBack"
        end
    end
    local inc = Intent.OpenIncident(now)
    if inc then
        return string.format("Automatic purchases paused: %s left %s without a record on %s (the game"
            .. " may have closed before saving). Resumes on %s or when you confirm in the app.",
            ns.MoneyString(inc.amount or 0), tostring(inc.char or "?"), date("%d-%m %H:%M", inc.at or now),
            -- a later gap reserves a whole window too: the unlock counts from it (third review P2-1)
            date("%d-%m %H:%M", (inc.last or inc.at or now) + Intent.WindowSeconds(now, cfg))), "autoIncident"
    end
    local spent, newest = Intent.AutoSpent(now, exclude)
    if newest > now + Intent.CLOCK_SLACK then
        return "Automatic purchases are paused: the game clock is behind the newest purchase.", "autoClock"
    end
    local cap = tonumber(cfg.cap) or 0
    local hours = Intent.WindowSeconds(now, cfg) / 3600
    if spent + (total or 1) > cap then
        return string.format("Automatic flips: %s of %s spent in the last %s%s.",
            ns.MoneyString(spent), ns.MoneyString(cap), hours >= 48 and (hours / 24 .. " days") or (hours .. " h"),
            total and (": this purchase (" .. ns.MoneyString(total) .. ") does not fit") or ""), "autoSpend"
    end
    return nil
end

-- One line for /pbf buy: the automatic spending limit as this addon sees it.
function Intent.StatusLine(now)
    local cfg = Intent.SpendConfig()
    if not cfg then
        return "Automatic purchases: no spending limit in the app data (none is made)."
    end
    local left, spent, cap = Intent.AutoLeft(now)
    local hours = Intent.WindowSeconds(now, cfg) / 3600
    local why = Intent.AutoSpendBlocked({ source = "flip" }, nil, nil, now)
    return string.format("Automatic flips: %s of %s spent in the last %s, %s left%s.", ns.MoneyString(spent),
        ns.MoneyString(cap), hours >= 48 and (hours / 24 .. " days") or (hours .. " h"), ns.MoneyString(left),
        why and (" (" .. why .. ")") or "")
end

-- At load: remember the highest acknowledgement seen (a later file that
-- acknowledges fewer purchases is not trusted) and apply the window change.
function Intent.Load(now)
    local db = DB()
    if not db then
        return
    end
    local app = ns.Data:App()
    local install = Intent.Install()
    db.buyAckSeen = type(db.buyAckSeen) == "table" and db.buyAckSeen or {}
    local top = MaxAcked(app, install)
    if top > (db.buyAckSeen[install] or 0) then
        db.buyAckSeen[install] = top
    end
    Intent.WindowSeconds(now)
    Intent.Seen(now)
    -- D-2: at load, the entries of your list take in what 2.13 bought meanwhile
    -- (visible in intentUsed even before the Buy tab shows them)
    local intents = Store()
    for _, e in ipairs(intents and app and app.shopping or {}) do
        local ik = e.source == "list" and e.units and Intent.Key(e)
        if ik and intents[ik] and intents[ik].origin == "list" then
            Reconcile(ik, intents[ik], e)
        end
    end
    Intent.SeqFloor()
    Intent.Pressure()
end

ns.On("DB_READY", function()
    Intent.Migrate()
    Intent.Load()
end)
