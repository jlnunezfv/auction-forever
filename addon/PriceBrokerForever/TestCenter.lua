-- Price Broker Forever: the guided Test Center engine (10G.2-B,
-- docs/audit/27 §8, §17.2-17.6; report docs/audit/30).
--
-- What it does: runs a test of the app's catalog step by step, keeps the
-- run's state across reloads (checkpoints, pause, resume, expected reload),
-- and captures the evidence the test needs into a buffer of its own.
-- What it never does: it never posts, buys, bids, cancels or changes a
-- price, and it never decides whether a test passed. The app checks the
-- evidence (10G.2-C); the Product Owner accepts. Completing the steps only
-- says that the steps were done.
--
-- Saved data (PriceBrokerForeverDB.tc, layout 2):
--   tev    test evidence records, one string each (one Lua constant):
--            install|session|seq|run|kind|at|t|payload
--          seq grows by one per record within a session, so the app sees
--          gaps. The payload is a list of values separated by ","; values
--          are percent-encoded without loss (Enc). A captured value longer
--          than MAX_VALUE is cut at a whole UTF-8 character and ends with
--          the marker %T; %Z is a missing value (nil), %U<type> a value of
--          an unsupported type, %M<n> says that n more values were dropped.
--          A record leaves the buffer only when the app's receipt lists
--          its exact identity AND the content hash of exactly this record
--          (review P0-97). When CAP records wait for the app, capture of
--          detail rows stops (the run's evidence becomes incomplete, and
--          says so): never a record removed that the app has not stored.
--   runs   one string per run (RunText, 30 fields, lossless); at most
--          MAX_RUNS. Any change of a run's contents raises its revision
--          (SaveRun), so one revision has one content. A run is removed
--          only when it is finished and the receipt lists that revision
--          with the hash of exactly that text.
--   defs   the exact test definition (packed text) each kept run started
--          with, by its hash: a run never resumes against a procedure the
--          app changed later (review P1-101).
-- The legacy rings (eventTrace, buyTrace) are not touched, except the
-- start and stop markers of a run and, for steps that ask for it, the
-- event trace switch, which is put back afterwards.
local _, ns = ...

local TC = {}
ns.TestCenter = TC

TC.LAYOUT = 2
TC.CAP = 2000           -- records waiting for the app's acknowledgement
TC.RESERVE = 50         -- of CAP, kept for control records (stop, checkpoint, overflow)
TC.MAX_RUNS = 60
TC.MAX_CHECKPOINTS = 8
TC.MAX_VALUE = 120      -- bytes kept of one captured (descriptive) value
TC.MAX_VALUES = 8       -- values kept of one captured event
TC.MAX_TITLE = 60       -- bytes kept of an ad-hoc run's title
TC.RECEIPT_LAYOUT = 2
TC.HASH_P = 4294967291  -- content hash modulus (a prime below 2^32)

-- Run states (27 §17.3). prepared and ready are states of a test before a
-- run exists (TC.TestState); evaluating belongs to the app.
TC.STATES = { running = true, paused = true, waiting_event = true, waiting_maturity = true,
              interrupted = true, done = true, expired = true, abandoned = true }
TC.TERMINAL = { done = true, expired = true, abandoned = true }
TC.STATE_LABEL = {
    running = "Running", paused = "Paused", waiting_event = "Waiting for an event",
    waiting_maturity = "Waiting (time must pass)", interrupted = "Interrupted",
    done = "Steps done", expired = "Expired", abandoned = "Abandoned",
}
TC.ORIGIN_LABEL = { game = "checked now", app = "at planning", player = "you said", none = "not verifiable" }
TC.ANSWER_CODE = { ["as expected"] = "a", ["not as expected"] = "n", ["unsure"] = "u" }
TC.ANSWER_TEXT = { a = "as expected", n = "not as expected", u = "unsure" }

-- Capture families: the game events each one records (27 §17.2: only what
-- the test needs). "calls" (posting and buying functions of the game) and
-- "buy" (Broker Buy's own steps) are hooks, not events.
TC.FAMILIES = {
    ah = nil,   -- the auction house events of the diagnostics trace (Diag.EVENTS), set below
    merchant = { "MERCHANT_SHOW", "MERCHANT_CLOSED", "MERCHANT_UPDATE" },
    bags = { "BAG_UPDATE_DELAYED" },
    mail = { "MAIL_SHOW", "MAIL_CLOSED", "MAIL_INBOX_UPDATE", "MAIL_SEND_SUCCESS", "MAIL_FAILED" },
    spell = { "UNIT_SPELLCAST_SENT", "UNIT_SPELLCAST_START", "UNIT_SPELLCAST_SUCCEEDED",
              "UNIT_SPELLCAST_FAILED", "UNIT_SPELLCAST_INTERRUPTED", "UNIT_SPELLCAST_STOP" },
    money = { "PLAYER_MONEY" },
}
TC.HOOK_FAMILIES = { calls = true, buy = true }

-- Prerequisite checks that state a standing condition of the whole run
-- (rechecked at Resume, which they block); the others describe the moment
-- (auction house open, items in the bags) and are only recorded again.
TC.STANDING = { journal_capture_on = true, no_open_purchase = true, key_not_seen_7d = true,
                app_data = true, addon_version_min = true }

-- Detail rows (dropped when the buffer is full); every other kind is a
-- control record and may use the reserve.
local DETAIL = { ev = true, call = true, buy = true }

TC.install, TC.session, TC.seq, TC.rseq = nil, nil, 0, 0
TC.catalog = nil          -- the prepared session from Data.lua (ParseCatalog)
TC.runs = {}              -- parsed runs, same order as db.tc.runs
TC.capture = nil          -- { run = id, families = set, step = n } while capture is on
TC.capability = {}        -- family -> { total, ok, missing = { names } } (Hook)
TC.confirmed = {}         -- testId -> prerequisite id -> true ("you said", this session)
TC.received = {}          -- runId -> records the app acknowledged at this load
TC.receipt = { state = "none", installs = {} }
TC.errors = 0

-- -- encoding ----------------------------------------------------------------------------

-- Lossless: "%", ",", "|", ";" and control characters become %XX. Used
-- for every structural value (identities, numbers, states, checkpoints).
local function Enc(v)
    return (tostring(v):gsub("[%%,|;%c]", function(c) return string.format("%%%02X", c:byte()) end))
end
TC.Enc = Enc

local function Dec(s)
    return (tostring(s or ""):gsub("%%(%x%x)", function(h) return string.char(tonumber(h, 16)) end))
end
TC.Dec = Dec

-- At most max bytes of s, never cutting a UTF-8 character in two; and
-- whether it was cut.
local function Cut(s, max)
    s = tostring(s)
    if #s <= max then
        return s, false
    end
    local n = max
    while n > 0 do
        local b = s:byte(n + 1)
        if not b or b < 0x80 or b >= 0xC0 then   -- s[n+1] starts a character
            break
        end
        n = n - 1
    end
    return s:sub(1, n), true
end
TC.Cut = Cut

-- A descriptive value (bounded): encoded, with %T when it was cut.
local function Desc(v, max)
    local s, cut = Cut(v, max or TC.MAX_VALUE)
    return Enc(s) .. (cut and "%T" or "")
end
TC.Desc = Desc

-- Structural values: lossless, nil as %Z.
local function Payload(...)
    local out = {}
    for i = 1, select("#", ...) do
        local v = select(i, ...)
        out[#out + 1] = v == nil and "%Z" or Enc(v)
    end
    return table.concat(out, ",")
end
TC.Payload = Payload

local function Split(text, sep)
    local out = {}
    for part in (tostring(text or "") .. sep):gmatch("(.-)" .. sep:gsub("%p", "%%%0")) do
        out[#out + 1] = part
    end
    return out
end
TC.Split = Split

-- Content hash of a text (8 hex digits): a polynomial hash modulo a prime
-- below 2^32, exact in Lua 5.1 numbers. It detects that two texts differ
-- (a stale or restored copy); it is not a cryptographic hash, and no hash
-- API of the game is assumed (review P0-97). testcenter.content_hash is
-- the same function in the app.
function TC.Hash(s)
    s = tostring(s)
    local h, p = 0, TC.HASH_P
    local i, n = 1, #s
    while i <= n do
        local j = math.min(i + 199, n)
        local bytes = { s:byte(i, j) }
        for k = 1, #bytes do
            h = (h * 257 + bytes[k] + 1) % p
        end
        i = j + 1
    end
    return string.format("%08x", h)
end

local function Now()
    return time()
end

local function Clock()
    return GetTime and string.format("%.3f", GetTime()) or ""
end

local function DB()
    local db = ns.db
    if not db then
        return nil
    end
    local tc = db.tc
    if type(tc) ~= "table" then
        tc = {}
        db.tc = tc
    end
    tc.v = TC.LAYOUT
    tc.tev = type(tc.tev) == "table" and tc.tev or {}
    tc.runs = type(tc.runs) == "table" and tc.runs or {}
    tc.defs = type(tc.defs) == "table" and tc.defs or {}
    return tc
end

-- The record's parts: install, session, seq (number), run, kind, at, t,
-- payload; or nil when the text is not a record of this format.
function TC.ParseRecord(text)
    if type(text) ~= "string" then
        return nil
    end
    local install, session, seq, run, kind, at, t, payload =
        text:match("^(%w+)|([%w%-]+)|(%d+)|([^|]*)|([%w_]+)|(%d+)|([%d%.]*)|(.*)$")
    if not install then
        return nil
    end
    return { install = install, session = session, seq = tonumber(seq), run = run, kind = kind,
             at = tonumber(at), t = t, payload = payload }
end

-- -- receipt (27 §17.6, review P0-97): what the app has stored --------------------------

-- "first-last:hashes" pieces separated by ";" (hashes: 8 hex digits per
-- seq, in order) -> seq -> hash, or nil when malformed: ranges must be
-- ascending, not overlapping, and hold exactly one hash per seq.
local function ParseAcks(text)
    if type(text) ~= "string" or text == "" then
        return nil
    end
    local out, last = {}, 0
    for piece in (text .. ";"):gmatch("([^;]*);") do
        local a, b, hashes = piece:match("^(%d+)%-(%d+):(%x+)$")
        a, b = tonumber(a), tonumber(b)
        if not a or a < 1 or b < a or a <= last or #hashes ~= (b - a + 1) * 8 then
            return nil
        end
        for s = a, b do
            local k = (s - a) * 8
            out[s] = hashes:sub(k + 1, k + 8):lower()
        end
        last = b
    end
    return out
end

-- The receipt of the loaded Data.lua: { state, installs = install -> {
-- tev = session -> seq -> hash, runs = runId -> { rev, hash }, fileSha,
-- importedAt } , generatedAt }. Strict: anything malformed acknowledges
-- nothing (state "malformed" for the whole receipt, or the install's
-- entry is rejected and named), so it can never remove a record.
function TC.ReadReceipt(app)
    local r = app and app.receipt
    local out = { state = "none", installs = {}, rejected = {}, generatedAt = app and tonumber(app.generatedAt) }
    if r == nil then
        return out
    end
    if type(r) ~= "table" or r.v ~= TC.RECEIPT_LAYOUT or type(r.installs) ~= "table" then
        out.state = "malformed"
        return out
    end
    out.state = "ok"
    for install, e in pairs(r.installs) do
        local ok = type(install) == "string" and install:match("^%w+$") and type(e) == "table"
            and type(e.tev) == "table" and type(e.runs) == "table"
            and type(e.fileSha) == "string" and e.fileSha:match("^%x+$")
            and tonumber(e.importedAt) ~= nil
        local entry = ok and { tev = {}, runs = {}, fileSha = e.fileSha, importedAt = tonumber(e.importedAt) }
        if entry then
            for session, text in pairs(e.tev) do
                local acks = type(session) == "string" and session:match("^[%w%-]+$") and ParseAcks(text)
                if not acks then
                    entry = nil
                    break
                end
                entry.tev[session] = acks
            end
        end
        if entry then
            for run, text in pairs(e.runs) do
                local rev, hash
                if type(text) == "string" then
                    rev, hash = text:match("^(%d+):(%x%x%x%x%x%x%x%x)$")
                end
                if not (type(run) == "string" and run:match("^%w+:[%w%-]+:r%d+$") and rev) then
                    entry = nil
                    break
                end
                entry.runs[run] = { rev = tonumber(rev), hash = hash:lower() }
            end
        end
        if entry then
            out.installs[install] = entry
        else
            out.rejected[#out.rejected + 1] = tostring(install)
        end
    end
    table.sort(out.rejected)
    return out
end

-- "acked" (identity and content listed), "mismatch" (identity listed with
-- another content: kept), or nil (not listed).
function TC.AckState(receipt, rec, text)
    local e = receipt.state == "ok" and receipt.installs[rec.install]
    local acks = e and e.tev[rec.session]
    local hash = acks and acks[rec.seq]
    if not hash then
        return nil
    end
    return hash == TC.Hash(text) and "acked" or "mismatch"
end

-- -- runs ----------------------------------------------------------------------------------

local RUN_FIELDS = { "v", "id", "test", "tver", "tsha", "csha", "state", "step", "rev", "started",
                     "updated", "char", "market", "dataAt", "trace", "reloads", "overflow", "lost",
                     "cerr", "deadline", "pending", "adhoc", "why", "title", "cps", "cpdrop", "ans",
                     "dev", "stepAt", "cov" }
TC.RUN_FIELDS = RUN_FIELDS
local RUN_NUMBERS = { tver = true, step = true, rev = true, started = true, updated = true,
                      dataAt = true, reloads = true, overflow = true, lost = true, cerr = true,
                      deadline = true, pending = true, adhoc = true, cpdrop = true, dev = true,
                      stepAt = true }
-- Set at the start, never changed (the app reports a later revision that
-- changes one as a contradiction).
TC.IMMUTABLE = { "id", "test", "tver", "tsha", "csha", "started", "char", "market", "dataAt",
                 "deadline", "adhoc", "title" }
local CHECKPOINT = "^(%d+):(%d+):([%w%-]+):(%d+):([%w_]+)$"

-- The run's text; with body true, rev and updated are left out (what
-- SaveRun compares to decide that the contents changed).
function TC.RunText(run, body)
    local out = {}
    for i, k in ipairs(RUN_FIELDS) do
        local v
        if k == "v" then
            v = TC.LAYOUT
        elseif k == "cps" then
            v = table.concat(run.cps or {}, ";")
        elseif body and (k == "rev" or k == "updated") then
            v = ""
        else
            v = run[k]
        end
        if k == "cps" then
            out[i] = v   -- checkpoints are validated parts without "|" or "," (CHECKPOINT)
        else
            out[i] = v == nil and "" or Enc(v)
        end
    end
    return table.concat(out, "|")
end

-- A run from its text, or nil and why. Strict (review P1-101): the
-- layout, every number, the state, the id and each checkpoint.
function TC.ParseRun(text)
    if type(text) ~= "string" then
        return nil, "not a text"
    end
    local parts = Split(text, "|")
    if #parts ~= #RUN_FIELDS then
        return nil, string.format("%d fields, not %d", #parts, #RUN_FIELDS)
    end
    if parts[1] ~= tostring(TC.LAYOUT) then
        return nil, "layout " .. tostring(parts[1])
    end
    local run = { cps = {} }
    for i, k in ipairs(RUN_FIELDS) do
        local raw = parts[i]
        if RUN_NUMBERS[k] then
            if not raw:match("^%-?%d+$") then
                return nil, k .. " is not a whole number"
            end
            run[k] = tonumber(raw)
        elseif k == "cps" then
            for _, cp in ipairs(raw ~= "" and Split(raw, ";") or {}) do
                if not cp:match(CHECKPOINT) then
                    return nil, "malformed checkpoint"
                end
                run.cps[#run.cps + 1] = cp
            end
        elseif k ~= "v" then
            run[k] = Dec(raw)
        end
    end
    if not run.id:match("^%w+:[%w%-]+:r%d+$") then
        return nil, "bad run id"
    end
    if run.test == "" or not TC.STATES[run.state] or run.step < 1 or run.rev < 0 then
        return nil, "bad test, state, step or revision"
    end
    if run.adhoc == 0 and not run.tsha:match("^%x%x%x%x%x%x%x%x$") then
        return nil, "no test definition hash"
    end
    if run.ans ~= "" and (run.ans .. ","):gsub("%d+=[anu],", "") ~= "" then
        return nil, "malformed answers"
    end
    return run
end

local function RunIndex(run)
    for i, r in ipairs(TC.runs) do
        if r == run then
            return i
        end
    end
    return nil
end

-- Saves one run (or all): a run whose contents changed gets the next
-- revision first (review P0-100: never two contents under one revision).
local function SaveRun(run)
    local tc = DB()
    if not tc then
        return
    end
    local function one(r, i)
        if r.broken then
            tc.runs[i] = r.raw
            return
        end
        local body = TC.RunText(r, true)
        if body ~= r.body then
            r.rev = (r.rev or 0) + 1
            r.updated = Now()
            r.body = body
        end
        tc.runs[i] = TC.RunText(r)
    end
    if run then
        local i = RunIndex(run)
        if i then
            one(run, i)
        end
        return
    end
    tc.runs = {}
    for i, r in ipairs(TC.runs) do
        one(r, i)
    end
end
TC.SaveRun = SaveRun

function TC.Run(id)
    for _, run in ipairs(TC.runs) do
        if run.id == id then
            return run
        end
    end
    return nil
end

function TC.OpenRuns()
    local out = {}
    for _, run in ipairs(TC.runs) do
        if not run.broken and not TC.TERMINAL[run.state] then
            out[#out + 1] = run
        end
    end
    return out
end

function TC.Active()
    for _, run in ipairs(TC.runs) do
        if not run.broken and run.state == "running" then
            return run
        end
    end
    return nil
end

-- -- the buffer -------------------------------------------------------------------------

function TC.Waiting()
    local tc = DB()
    return tc and #tc.tev or 0
end

-- Appends one record; false when it could not be kept (buffer full). Never
-- removes one. A record that could not be kept is counted on its run (a
-- new revision of the run).
function TC.Record(runId, kind, payload)
    local tc = DB()
    if not (tc and TC.session) then
        return false
    end
    local run = runId and TC.Run(runId) or nil
    local n = #tc.tev
    if n >= TC.CAP or (DETAIL[kind] and n >= TC.CAP - TC.RESERVE) then
        if run then
            if DETAIL[kind] then
                run.overflow = (run.overflow or 0) + 1
                if not run.overflowSaid and n < TC.CAP then
                    run.overflowSaid = true
                    TC.Record(runId, "overflow", Payload("capture stopped: buffer full", TC.CAP))
                end
            else
                run.lost = (run.lost or 0) + 1
            end
            SaveRun(run)
        end
        TC.full = true
        return false
    end
    TC.seq = TC.seq + 1
    tc.tev[n + 1] = table.concat({ TC.install, TC.session, TC.seq, runId or "", kind, Now(), Clock(),
                                   payload or "" }, "|")
    return true
end

-- A step of the procedure not done as written (review P0-98): recorded on
-- the run, counted, and shown in the panel. Never hidden, never a failure
-- by itself: the app weighs it (10G.2-C).
function TC.Deviation(run, code, detail)
    run.dev = (run.dev or 0) + 1
    TC.Record(run.id, "deviation", Payload(code, run.step, detail or ""))
    SaveRun(run)
end

-- -- the catalog (Data.lua tests) --------------------------------------------------------

local function Flag(v)
    return v == "1"
end

-- One packed test (testcatalog.pack) as a table, or nil and why. The
-- definition's identity is the hash of exactly this text (test.sha).
function TC.ParseTest(text)
    if type(text) ~= "string" then
        return nil, "not a text"
    end
    local test = { prereqs = {}, steps = {}, observations = {}, assertions = {}, raw = text,
                   sha = TC.Hash(text) }
    for line in (text .. "\n"):gmatch("(.-)\n") do
        local f = Split(line, "\t")
        local tag = f[1]
        if tag == "T" and #f == 14 then
            test.id, test.version, test.type, test.area, test.severity = f[2], tonumber(f[3]), f[4], f[5], f[6]
            test.effort, test.gold = tonumber(f[7]) or 0, tonumber(f[8]) or 0
            test.needsOther, test.finishInSession, test.resumable = Flag(f[9]), Flag(f[10]), Flag(f[11])
            test.deadlineHours = tonumber(f[12]) or 24
            test.conflicts = {}
            for c in f[13]:gmatch("[^,]+") do
                test.conflicts[c] = true
            end
            test.title = f[14]
        elseif tag == "P" and #f == 10 then
            local args = {}
            for a in f[5]:gmatch("[^,]+") do
                args[#args + 1] = a
            end
            test.prereqs[#test.prereqs + 1] = { id = f[2], origin = f[3], check = f[4], args = args,
                required = Flag(f[6]), plan = f[7], planAt = tonumber(f[8]) or 0,
                assist = f[9] ~= "-" and f[9] or nil, text = f[10] }
        elseif tag == "S" and #f == 8 then
            local capture = {}
            for c in f[4]:gmatch("[^,]+") do
                capture[#capture + 1] = c
            end
            test.steps[#test.steps + 1] = { id = f[2], reload = f[3], capture = capture,
                legacyTrace = Flag(f[5]), wait = f[6] ~= "-" and f[6] or nil,
                minHours = tonumber(f[7]) or 0, text = f[8] }
        elseif tag == "O" and #f == 2 then
            test.observations[#test.observations + 1] = f[2]
        elseif tag == "A" and #f == 2 then
            test.assertions[#test.assertions + 1] = f[2]
        elseif tag == "R" and #f == 2 then
            test.risk = f[2]
        else
            return nil, "unknown line " .. tostring(tag)
        end
    end
    if not (test.id and test.version and #test.steps > 0) then
        return nil, "incomplete"
    end
    for _, s in ipairs(test.steps) do
        if s.reload ~= "expected" and s.reload ~= "allowed" and s.reload ~= "not_allowed" then
            return nil, "bad reload rule"
        end
        if s.wait == "maturity" and not (s.minHours > 0) then
            return nil, "a maturity wait needs its hours"
        end
    end
    return test
end

-- The prepared session of Data.lua: { version, sha, preparedAt, tests,
-- byId, rejected } or nil when the app prepared none.
function TC.ParseCatalog(app)
    local t = app and app.tests
    if type(t) ~= "table" or type(t.plan) ~= "table" then
        return nil
    end
    local cat = { version = tostring(t.catalogVersion or "?"), sha = tostring(t.catalogSha or ""),
                  preparedAt = tonumber(t.preparedAt) or 0, tests = {}, byId = {}, rejected = 0 }
    for _, text in ipairs(t.plan) do
        local test = TC.ParseTest(text)
        if test and not cat.byId[test.id] then
            cat.tests[#cat.tests + 1] = test
            cat.byId[test.id] = test
        else
            cat.rejected = cat.rejected + 1
        end
    end
    return cat
end

-- The ad-hoc test (27 §8.1): evidence only, never passed (no assertions).
function TC.AdhocTest(title)
    return { id = "ADHOC", version = 1, type = "immediate", title = title or "Ad-hoc test",
             adhoc = true, effort = 0, gold = 0, deadlineHours = 24, resumable = true, conflicts = {},
             prereqs = {}, observations = { "Did it behave as you expected?" }, assertions = {},
             steps = { { id = "do", reload = "allowed", capture = { "ah", "calls", "buy", "bags" },
                         minHours = 0, text = "Do what you want to test, then press Done." } } }
end

-- The exact definition the run started with (kept in tc.defs by its
-- hash), or nil and why: then the run cannot resume safely.
function TC.TestOf(run)
    if run.adhoc == 1 then
        return TC.AdhocTest(run.title ~= "" and run.title or nil)
    end
    local tc = DB()
    local text = tc and tc.defs[run.tsha]
    if type(text) ~= "string" or TC.Hash(text) ~= run.tsha then
        return nil, "the definition this run started with is not kept"
    end
    local test, why = TC.ParseTest(text)
    if not test or test.id ~= run.test or test.version ~= run.tver then
        return nil, "the kept definition does not match the run (" .. tostring(why or "id or version") .. ")"
    end
    return test
end

-- Has the app's prepared session a different definition for this run's
-- test now (same id)? The run keeps its own; the panel says so.
function TC.DefinitionChanged(run)
    local cur = TC.catalog and TC.catalog.byId[run.test]
    return run.adhoc ~= 1 and cur ~= nil and cur.sha ~= run.tsha
end

-- -- live prerequisites (27 §17.4, review P0-99) ------------------------------------------

local function ItemCount(itemID)
    local n = 0
    if not (C_Container and C_Container.GetContainerItemInfo) then
        return nil
    end
    for bag = 0, (NUM_BAG_SLOTS or 4) do
        for slot = 1, (C_Container.GetContainerNumSlots and C_Container.GetContainerNumSlots(bag) or 0) do
            local info = C_Container.GetContainerItemInfo(bag, slot)
            if info and info.itemID == itemID then
                n = n + (info.stackCount or 1)
            end
        end
    end
    return n
end

local function VersionKey(v)
    local out = {}
    for n in tostring(v or ""):gmatch("%d+") do
        out[#out + 1] = string.format("%05d", tonumber(n))
    end
    return table.concat(out, ".")
end

-- What the decision journal's RETAINED memory says about an item for this
-- character and market (any suffix; the scope of the journal's opportunity
-- key char|market|item|suffix): "seen" (a key is kept: known seen),
-- "not_found" (no key kept; NOT proof that it was never looked at: the
-- journal keeps at most Journal.MAX_CLOSED closed keys for 7 days and does
-- not keep when capture was off) or "unknown"; and the evidence basis.
function TC.JournalMemory(itemID)
    local dj = ns.db and ns.db.dj
    if type(dj) ~= "table" or type(dj.open) ~= "table" or type(dj.closed) ~= "table" then
        return "unknown", "the journal's memory cannot be read"
    end
    local market = ns.Data and ns.Data:CurrentMarket() or "?"
    local mine = ns.CharKey() .. "|" .. tostring(market) .. "|" .. tostring(itemID) .. "|"
    local other = "|" .. tostring(itemID) .. "|"
    local others, closed = 0, 0
    for _, set in ipairs({ dj.open, dj.closed }) do
        for key in pairs(set) do
            if type(key) == "string" then
                if key:sub(1, #mine) == mine then
                    return "seen", "this character looked at it (a journal key is kept)"
                elseif key:find(other, 1, true) then
                    others = others + 1
                end
            end
        end
    end
    for _ in pairs(dj.closed) do
        closed = closed + 1
    end
    local basis = string.format("closed keys kept %d of at most %d; other characters' keys %d",
        closed, ns.Journal and ns.Journal.MAX_CLOSED or 400, others)
    if not (ns.Journal and ns.Journal.CaptureOn()) then
        return "unknown", "journal capture is off now; " .. basis
    end
    local activated = tonumber(dj.activatedAt)
    if not activated or Now() - activated < 7 * 86400 then
        return "unknown", "the journal started less than 7 days ago; " .. basis
    end
    return "not_found", "not found in the journal's retained history (bounded; periods with"
        .. " capture off are not known); " .. basis
end

-- Each check returns ok (true/false/nil = not verifiable), why, and the
-- coverage of its answer: "verified" (the game shows it now), "bounded"
-- (only a bounded history was searched) or "unknown".
TC.CHECKS = {
    ah_open = function() return ns.ahOpen == true, "the auction house is not open", "verified" end,
    merchant_open = function() return TC.merchantOpen == true, "no merchant window is open", "verified" end,
    mailbox_open = function() return TC.mailOpen == true, "the mailbox is not open", "verified" end,
    app_data = function() local p = ns.Data:Problem(); return p == nil, p, "verified" end,
    -- report 45 F9 (PR A0): the age of the market scan behind the prices
    -- (unknown age: not met); a file of an older app without scan times
    -- falls back to when it was written, labelled as such
    app_data_age_max_h = function(h)
        local app = ns.Data:App()
        if not app then
            return false, "no app data", "verified"
        end
        local age, kind = ns.Data:MarketAge(nil, Now())
        if age == nil then
            return false, "the age of the app's prices is unknown", "verified"
        end
        return age <= (tonumber(h) or 0) * 3600, kind == "file"
            and ("the app's data was exported " .. ns.FormatAge(age) .. " ago (older app: scan time not known)")
            or ("the app's prices are " .. ns.FormatAge(age) .. " old (market scan)"), "verified"
    end,
    addon_version_min = function(v)
        return VersionKey(ns.VERSION) >= VersionKey(v), "Price Broker " .. tostring(ns.VERSION) .. " is older", "verified"
    end,
    journal_capture_on = function()
        return ns.Journal ~= nil and ns.Journal.CaptureOn(), "the decision journal is off (/pbf journal on)", "verified"
    end,
    item_in_bags = function(itemID, count)
        local n = ItemCount(tonumber(itemID))
        if n == nil then
            return nil, "the bags cannot be read", "unknown"
        end
        return n >= (tonumber(count) or 1),
            string.format("%d in your bags, %s needed", n, tostring(count)), "verified"
    end,
    gold_min = function(copper)
        local money = GetMoney and GetMoney() or nil
        if money == nil then
            return nil, "the gold cannot be read", "unknown"
        end
        return money >= (tonumber(copper) or 0), "not enough gold", "verified"
    end,
    no_open_purchase = function()
        return not (ns.Buy and ns.Buy.OpenPurchase()), "a Broker Buy purchase waits to be resolved (/pbf buy)", "verified"
    end,
    key_not_seen_7d = function(itemID)
        local state, basis = TC.JournalMemory(itemID)
        if state == "seen" then
            return false, "looked at in the Sell tab: " .. basis, "verified"
        elseif state == "not_found" then
            return nil, basis, "bounded"
        end
        return nil, basis, "unknown"
    end,
}

local function Confirmed(testId, pid)
    return TC.confirmed[testId] and TC.confirmed[testId][pid] == true or false
end

-- One prerequisite now: { ok = true/false/nil, label, why, coverage }. ok
-- nil means not verifiable (never counted as satisfied for a required
-- one). A game check the game can only answer from a bounded history is
-- satisfied only with the player's statement named by the catalog
-- (assist), and is labelled so: never an independently verified absence.
function TC.CheckPrereq(test, p)
    local label = TC.ORIGIN_LABEL[p.origin] or p.origin
    if p.origin == "game" then
        local fn = TC.CHECKS[p.check]
        if not fn then
            return { ok = false, label = label, why = "unknown check " .. tostring(p.check), coverage = "unknown" }
        end
        local ok, result, why, coverage = pcall(fn, unpack(p.args or {}))
        if not ok then
            return { ok = false, label = label, why = "check failed: " .. tostring(result), coverage = "unknown" }
        end
        local r = { ok = result, label = label, why = result ~= true and why or nil, coverage = coverage or "verified",
                    basis = why }
        if result == nil and (coverage == "bounded" or coverage == "unknown") and p.assist then
            if Confirmed(test.id, p.assist) then
                r.ok, r.assisted = true, true
                r.label = coverage == "bounded" and "not found in the kept history + you said"
                    or "the game cannot check it + you said"
                r.why = nil
            else
                r.why = tostring(why) .. ". The game cannot prove this: confirm it yourself below"
            end
        end
        return r
    elseif p.origin == "app" then
        local at = p.planAt and p.planAt > 0 and date("%H:%M", p.planAt) or "?"
        local ok = nil
        if p.plan == "ok" then
            ok = true
        elseif p.plan == "fail" then
            ok = false
        end
        return { ok = ok, coverage = "unknown",
                 label = label .. " " .. at, why = p.plan ~= "ok" and ("at planning: " .. tostring(p.plan)) or nil,
                 informational = true }
    elseif p.origin == "player" then
        local said = Confirmed(test.id, p.id)
        return { ok = said, label = label, why = not said and "not confirmed yet" or nil, statement = true,
                 coverage = "statement" }
    end
    return { ok = nil, label = label, why = "cannot be verified in the game", coverage = "unknown" }
end

local function PrereqResult(r)
    return r.ok == true and "ok" or (r.ok == false and "not ok" or "not verifiable")
end

-- Records the prerequisites now (at a start, a step or a resume), with
-- their coverage and basis; returns the required ones that fail, of the
-- given kind ("standing" or nil = all).
local function RecordPrereqs(run, test, moment, only)
    local failing = {}
    for _, p in ipairs(test.prereqs) do
        if p.origin ~= "app" and (not only or (p.origin == "game" and TC.STANDING[p.check])) then
            local r = TC.CheckPrereq(test, p)
            TC.Record(run.id, moment == "start" and (r.statement and "said" or "prereq") or "prereq_check",
                Payload(p.id, p.origin, PrereqResult(r), r.label, r.coverage or "", moment)
                    .. "," .. Desc(r.basis or r.why or ""))
            if p.required and r.ok ~= true then
                failing[#failing + 1] = p
            end
        end
    end
    return failing
end

-- Do the test and the open run conflict? Both directions, by the
-- definition the run started with and by the prepared session.
local function ConflictsWith(test, run)
    if test.conflicts[run.test] then
        return true
    end
    local def = TC.TestOf(run)
    if def and def.conflicts[test.id] then
        return true
    end
    local cur = TC.catalog and TC.catalog.byId[run.test]
    return cur ~= nil and cur.conflicts[test.id] == true
end

-- Why the test cannot start now (nil when it can).
function TC.Blocked(test)
    if TC.Active() then
        return "another run is running: pause or finish it first"
    end
    for _, run in ipairs(TC.OpenRuns()) do
        if run.test == test.id and run.adhoc ~= 1 then
            return "this test already has an open run: resume it"
        end
        if ConflictsWith(test, run) then
            return "conflicts with the open run of " .. run.test
        end
    end
    if TC.RunsFull() then
        return "60 runs are kept and none can be removed yet: save evidence and let the app import"
    end
    if TC.full then
        return "the evidence buffer is full: save evidence (Reload UI) and let the app import first"
    end
    for _, p in ipairs(test.prereqs) do
        if p.required and p.origin ~= "app" then
            local r = TC.CheckPrereq(test, p)
            if r.ok ~= true then
                return p.text .. ": " .. tostring(r.why or "not satisfied")
            end
        end
    end
    return nil
end

-- What the Tests list shows for a test (prepared / ready / blocked / its run).
function TC.TestState(test)
    for i = #TC.runs, 1, -1 do
        local run = TC.runs[i]
        if not run.broken and run.test == test.id and run.tsha == test.sha and run.adhoc ~= 1 then
            return run.state, run
        end
    end
    return TC.Blocked(test) and "blocked" or "ready", nil
end

-- The next test of the prepared session that can start now and has no run.
function TC.NextCompatible()
    for _, test in ipairs(TC.catalog and TC.catalog.tests or {}) do
        local state = TC.TestState(test)
        if state == "ready" then
            return test
        end
    end
    return nil
end

-- -- capture windows -------------------------------------------------------------------

local function RestoreTrace(run)
    if run.trace ~= "set" then
        return
    end
    if ns.Diag.On() then
        ns.Diag.SetTrace(false)
        TC.Record(run.id, "restored", Payload("eventTrace", "off"))
    else
        -- the player switched it off by hand meanwhile: nothing to put back
        TC.Record(run.id, "restore_conflict", Payload("eventTrace", "already off"))
    end
    run.trace = "restored"
    SaveRun(run)
end

-- What can be captured of these families in this game (review P0-100): a
-- family whose events could not be registered or whose functions do not
-- exist is "none" or "partial", never silently "nothing happened".
function TC.CoverageOf(families)
    local out = {}
    for _, f in ipairs(families) do
        local c = TC.capability[f]
        if not c or c.total == 0 then
            out[#out + 1] = f .. ":unknown"
        elseif c.ok == 0 then
            out[#out + 1] = f .. ":none"
        elseif c.ok < c.total then
            out[#out + 1] = f .. ":partial"
        end
    end
    return table.concat(out, " ")
end

-- Switches capture to what the active run's current step needs.
function TC.UpdateCapture()
    local run = TC.Active()
    local test = run and TC.TestOf(run)
    local step = test and test.steps[run.step]
    local want = {}
    for _, f in ipairs(step and step.capture or {}) do
        want[f] = true
    end
    local key = run and step and next(want) and (run.id .. "#" .. run.step) or nil
    local cur = TC.capture
    if cur and cur.key == key then
        return
    end
    if cur then
        local was = TC.Run(cur.run)
        TC.Record(cur.run, "capture_off", Payload(cur.step, was and was.overflow or 0, was and was.cerr or 0))
        if was and was.trace == "set" and not (step and step.legacyTrace and run == was) then
            RestoreTrace(was)
        end
        TC.capture = nil
    end
    if key then
        local list = {}
        for f in pairs(want) do
            list[#list + 1] = f
        end
        table.sort(list)
        local cov = TC.CoverageOf(list)
        TC.capture = { run = run.id, step = run.step, families = want, key = key }
        -- the names the game does not offer, per family (review C: a
        -- negative assertion needs to know which functions were hooked)
        local missing = {}
        for _, f in ipairs(list) do
            local c = TC.capability[f]
            for _, name in ipairs(c and c.missing or {}) do
                missing[#missing + 1] = f .. ":" .. name
            end
        end
        TC.Record(run.id, "capture_on", Payload(run.step, table.concat(list, " "), cov) .. ","
            .. Enc(table.concat(missing, " ")))
        if cov ~= "" then
            local have = {}
            for part in tostring(run.cov or ""):gmatch("%S+") do
                have[part] = true
            end
            for part in cov:gmatch("%S+") do
                have[part] = true
            end
            local all = {}
            for part in pairs(have) do
                all[#all + 1] = part
            end
            table.sort(all)
            run.cov = table.concat(all, " ")
        end
        if step.legacyTrace and not ns.Diag.On() and run.trace ~= "set" then
            ns.Diag.SetTrace(true)
            run.trace = "set"
            TC.Record(run.id, "trace_on", Payload("eventTrace", "was off"))
        end
        SaveRun(run)
    elseif run and run.trace == "set" and not (step and step.legacyTrace) then
        RestoreTrace(run)
    end
end

local function Capturing(family)
    return TC.capture ~= nil and TC.capture.families[family] == true
end

-- Captured values, encoded: bounded (%T when cut), %Z for nil, %U<type>
-- for a type that is not kept, %M<n> when n more values were dropped.
local function Values(...)
    local total = select("#", ...)
    local n = math.min(total, TC.MAX_VALUES)
    local out = {}
    for i = 1, n do
        local v = select(i, ...)
        local kind = type(v)
        if kind == "nil" then
            out[i] = "%Z"
        elseif kind == "string" or kind == "number" or kind == "boolean" then
            out[i] = Desc(v)
        else
            out[i] = "%U" .. kind
        end
    end
    if total > n then
        out[#out + 1] = "%M" .. (total - n)
    end
    return table.concat(out, ",")
end
TC.Values = Values

local function With(head, rest)
    return rest ~= "" and (head .. "," .. rest) or head
end

function TC.OnEvent(family, event, ...)
    if not Capturing(family) then
        return
    end
    if family == "spell" and select(1, ...) ~= "player" then
        return
    end
    if family == "money" then
        TC.Record(TC.capture.run, "ev", Payload(event, GetMoney and GetMoney() or nil))
        return
    end
    TC.Record(TC.capture.run, "ev", With(Enc(event), Values(...)))
end

function TC.OnCall(name, ...)
    if Capturing("calls") then
        TC.Record(TC.capture.run, "call", With(Enc(name), Values(...)))
    end
end

function TC.OnBuyTrace(ev, row)
    if not Capturing("buy") then
        return
    end
    local keys = {}
    for k in pairs(row or {}) do
        if k ~= "at" and k ~= "t" and k ~= "ev" then
            keys[#keys + 1] = tostring(k)
        end
    end
    table.sort(keys)
    local parts = {}
    for _, k in ipairs(keys) do
        local v = row[k]
        local kind = type(v)
        parts[#parts + 1] = (kind == "string" or kind == "number" or kind == "boolean")
            and Desc(k .. "=" .. tostring(v)) or Enc(k) .. "=%U" .. kind
    end
    TC.Record(TC.capture.run, "buy", With(Enc(ev), table.concat(parts, ",")))
end

-- -- the run lifecycle (review P0-98) ------------------------------------------------------

-- The newest MAX_CHECKPOINTS are kept on the run (every checkpoint is also
-- a record of the buffer); cpdrop counts the older ones left out.
local function Checkpoint(run, kind)
    local text = string.format("%d:%d:%s:%d:%s", run.step, Now(), TC.session, TC.seq + 1, kind)
    if #run.cps >= TC.MAX_CHECKPOINTS then
        table.remove(run.cps, 1)
        run.cpdrop = (run.cpdrop or 0) + 1
    end
    run.cps[#run.cps + 1] = text
    TC.Record(run.id, "checkpoint", Payload(run.step, kind, ns.CharKey()))
end

-- The state a step puts the run in.
local function StepState(test, n)
    local step = test.steps[n]
    return step and step.wait and ("waiting_" .. step.wait) or "running"
end

local function EnterStep(run, test)
    local step = test.steps[run.step]
    run.stepAt = Now()
    if step then
        run.state = StepState(test, run.step)
        TC.Record(run.id, "step", Payload(run.step, step.id, step.reload, run.state, step.minHours or 0))
        if run.step > 1 then
            RecordPrereqs(run, test, "step")
        end
    end
end

local function Settings()
    local s = ns.settings or {}
    return string.format("%s;%sh;%s", tostring(s.priceMode), tostring(s.sellWithin), tostring(s.market))
end

-- Answers given so far: index -> code (a / n / u).
function TC.Answers(run)
    local out = {}
    for i, code in tostring(run.ans or ""):gmatch("(%d+)=([anu])") do
        out[tonumber(i)] = code
    end
    return out
end

-- Starts a run of `test` (a catalog test, or TC.AdhocTest). Returns the
-- run, or nil and why. Every required prerequisite is checked again now.
function TC.Start(test)
    if not TC.session then
        return nil, "the Test Center is not ready"
    end
    TC.CheckExpiry()
    local why = TC.Blocked(test)
    if why then
        return nil, why
    end
    TC.rseq = TC.rseq + 1
    local app = ns.Data:App()
    local market = ns.Data:CurrentMarket()
    local title, cut = "", false
    if test.adhoc then
        title, cut = Cut(test.title or "", TC.MAX_TITLE)
    else
        DB().defs[test.sha] = test.raw   -- the exact procedure this run follows
    end
    local run = { id = string.format("%s:%s:r%d", TC.install, TC.session, TC.rseq), test = test.id,
                  tver = test.version, tsha = test.adhoc and "" or test.sha,
                  csha = test.adhoc and "" or (TC.catalog and TC.catalog.sha or ""),
                  state = "running", step = 1, rev = 0, started = Now(), char = ns.CharKey(),
                  market = tostring(market or ""), dataAt = app and tonumber(app.generatedAt) or 0,
                  trace = "", reloads = 0, overflow = 0, lost = 0, cerr = 0,
                  deadline = Now() + (test.deadlineHours or 24) * 3600, pending = 0,
                  adhoc = test.adhoc and 1 or 0, why = "", title = title, cps = {}, cpdrop = 0,
                  ans = "", dev = 0, stepAt = Now(), cov = "" }
    TC.runs[#TC.runs + 1] = run
    TC.Record(run.id, "run_start", Payload(test.id, test.version, run.tsha, run.csha, run.dataAt, run.char,
        run.market, ns.VERSION, Settings(), ns.Diag.On() and "trace on" or "trace off",
        TC.catalog and TC.catalog.preparedAt or 0, cut and "title cut" or "", ns.BUILD))
    RecordPrereqs(run, test, "start")
    ns.Mark("tc start " .. run.id .. " " .. test.id)
    EnterStep(run, test)
    SaveRun(run)
    TC.UpdateCapture()
    ns.Fire("TESTS_CHANGED")
    return run
end

local function Finish(run, state, why)
    run.cont = nil
    run.state = state
    run.why = why or ""
    TC.UpdateCapture()
    RestoreTrace(run)
    TC.Record(run.id, state == "done" and "stop" or state,
        Payload(why or "", run.overflow or 0, run.lost or 0, run.cerr or 0, run.dev or 0))
    ns.Mark("tc " .. (state == "done" and "stop" or state) .. " " .. run.id .. " " .. run.test)
    SaveRun(run)
    ns.Fire("TESTS_CHANGED")
end

-- Runs past their deadline expire, at any time (not only at a load).
function TC.CheckExpiry(now)
    now = now or Now()
    local any = false
    for _, run in ipairs(TC.OpenRuns()) do
        if now > (run.deadline or 0) then
            run.cont = nil
            Finish(run, "expired", "the deadline of the test passed")
            any = true
        end
    end
    if TC.loadKind then
        TC.ContinuePending()
    end
    return any
end

-- Why Done cannot be pressed now on the run's step (nil when it can).
function TC.DoneBlocked(run, test)
    if TC.TERMINAL[run.state] or run.state == "interrupted" or run.state == "paused" then
        return "the run is " .. (TC.STATE_LABEL[run.state] or run.state)
    end
    if run.cont then
        return run.why ~= "" and run.why or "checking after the reload"
    end
    local step = test.steps[run.step]
    if not step then
        return "all steps are done"
    end
    if step.reload == "expected" then
        return "this step ends with a reload: press Save evidence (Reload UI)"
    end
    if step.wait == "maturity" then
        local left = (run.stepAt or 0) + (step.minHours or 0) * 3600 - Now()
        if left > 0 then
            return string.format("time must pass: about %dh %02dm left", math.floor(left / 3600),
                math.floor(left % 3600 / 60))
        end
    end
    return nil
end

-- The current step is done: checkpoint, next step. What Done means is
-- recorded (basis): the player did it, the player says the awaited event
-- happened, or the step's time has passed (counted by the game's clock).
-- A step that ends with a reload is done only by the reload.
function TC.StepDone(run)
    TC.CheckExpiry()
    local test, why = TC.TestOf(run)
    if not test then
        return false, why
    end
    why = TC.DoneBlocked(run, test)
    if why then
        return false, why
    end
    local step = test.steps[run.step]
    local basis = step.wait == "event" and "player_statement" or (step.wait == "maturity" and "time_elapsed"
        or "player_done")
    TC.Record(run.id, "step_done", Payload(run.step, step.id, basis, Now() - (run.stepAt or Now())))
    Checkpoint(run, "step")
    run.step = run.step + 1
    run.pending = 0
    if test.steps[run.step] then
        EnterStep(run, test)
    else
        run.state = "running"   -- observing: the questions of the test, then Finish
        TC.Record(run.id, "observing", Payload(#test.observations))
    end
    SaveRun(run)
    TC.UpdateCapture()
    ns.Fire("TESTS_CHANGED")
    return true
end

-- Is the run past its last step (asking the questions)?
function TC.Observing(run)
    local test = TC.TestOf(run)
    return test ~= nil and run.state == "running" and run.step > #test.steps
end

-- The player's answer to a question of the test: a statement, recorded as
-- said and kept on the run (it survives a reload).
function TC.Answer(run, index, answer)
    local test = TC.TestOf(run)
    local q = test and test.observations[index]
    local code = TC.ANSWER_CODE[answer]
    if not (q and code and TC.Observing(run)) then
        return false
    end
    local given = TC.Answers(run)
    given[index] = code
    local parts = {}
    for i = 1, #test.observations do
        if given[i] then
            parts[#parts + 1] = i .. "=" .. given[i]
        end
    end
    run.ans = table.concat(parts, ",")
    TC.Record(run.id, "observation", Payload(index, answer) .. "," .. Desc(q))
    SaveRun(run)
    ns.Fire("TESTS_CHANGED")
    return true
end

-- Finish after the questions. An unanswered question is recorded as
-- missing, never as answered.
function TC.FinishRun(run)
    if not TC.Observing(run) then
        return false
    end
    local test = TC.TestOf(run)
    local given, missing = TC.Answers(run), {}
    for i = 1, #test.observations do
        if not given[i] then
            missing[#missing + 1] = i
        end
    end
    if #missing > 0 then
        TC.Record(run.id, "answers_missing", Payload(#missing, table.concat(missing, " ")))
    end
    Finish(run, "done", #missing > 0 and string.format("steps done; %d answer(s) missing", #missing)
        or "steps done (not a verdict)")
    return true
end

function TC.Pause(run)
    if run.state == "paused" or run.state == "interrupted" or TC.TERMINAL[run.state] then
        return false
    end
    run.state = "paused"
    if run.cont then          -- a held continuation is dropped: the step needs its reload again
        run.cont = nil
        run.why = ""
    end
    TC.Record(run.id, "pause", Payload(run.step))
    SaveRun(run)
    TC.UpdateCapture()
    ns.Fire("TESTS_CHANGED")
    return true
end

-- Why the run cannot resume now (nil when it can): another run running, a
-- conflicting open run, the definition not kept, a test that cannot be
-- resumed after an interruption, or a standing prerequisite that fails.
function TC.ResumeBlocked(run)
    if not (run.state == "paused" or run.state == "interrupted") then
        return "the run is " .. (TC.STATE_LABEL[run.state] or tostring(run.state))
    end
    local active = TC.Active()
    if active and active ~= run then
        return "another run is running: pause it first"
    end
    local test, why = TC.TestOf(run)
    if not test then
        return "cannot resume safely: " .. why .. ". Stop it and start the test again"
    end
    if run.state == "interrupted" and not test.resumable then
        return "this test cannot be resumed: stop it and start it again"
    end
    for _, other in ipairs(TC.OpenRuns()) do
        if other ~= run and ConflictsWith(test, other) then
            return "conflicts with the open run of " .. other.test .. ": finish or stop that one first"
        end
    end
    for _, p in ipairs(test.prereqs) do
        if p.required and p.origin == "game" and TC.STANDING[p.check] then
            local r = TC.CheckPrereq(test, p)
            if r.ok ~= true then
                return p.text .. ": " .. tostring(r.why or "not satisfied")
            end
        end
    end
    return nil, test
end

-- Resume a paused or interrupted run, in the state its step needs (a
-- waiting step waits again). The prerequisites are recorded again, a
-- resume after an interruption is a deviation, and so is another
-- character (except for tests across characters).
function TC.Resume(run)
    TC.CheckExpiry()
    local why, test = TC.ResumeBlocked(run)
    if why then
        return false, why
    end
    local was = run.state
    run.state = StepState(test, run.step)
    run.why = ""
    TC.Record(run.id, "resume", Payload(run.step, ns.CharKey(), was, run.state))
    RecordPrereqs(run, test, "resume")
    if was == "interrupted" then
        TC.Deviation(run, "resumed_after_interruption", "")
    end
    local code, detail = TC.ContextChange(run, test)
    if code then
        TC.Deviation(run, code, detail)
    end
    SaveRun(run)
    TC.UpdateCapture()
    ns.Fire("TESTS_CHANGED")
    return true
end

function TC.Abandon(run)
    if TC.TERMINAL[run.state] then
        return false
    end
    Finish(run, "abandoned", "stopped by the player")
    return true
end

-- A marker of the player inside the run's evidence only (the legacy rings
-- get only the start and stop markers).
function TC.Mark(run, note)
    return TC.Record(run.id, "mark", Payload(run.step) .. "," .. Desc(note or ""))
end

function TC.Screenshot(run)
    if not Screenshot then
        return false
    end
    Screenshot()
    TC.Record(run.id, "screenshot", Payload(run.step, date("%Y-%m-%d %H:%M:%S", Now())))
    return true
end

-- Can the player save now (Reload UI)? Not inside a step that does not
-- allow a reload: pause first.
function TC.CanSave()
    local run = TC.Active()
    local test = run and TC.TestOf(run)
    local step = test and test.steps[run.step]
    if step and step.reload == "not_allowed" then
        return false, "this step does not allow a reload: finish it or pause the run first"
    end
    return true
end

-- -- reload guard (shared by Price Broker, the Scanner and D's sync advice) ------------

-- Whether a /reload is safe now: true, or false and why. A reload is refused
-- while a Test Center step forbids it, while a post waits for the game's
-- "are you sure?" dialog, and while a purchase was sent and the game has not
-- answered (an UNKNOWN purchase is saved and survives a reload, so it does
-- not block). Other deliveries add guards with TC.AddReloadGuard(name, fn),
-- fn() -> ok, why; a guard that errors refuses (fail closed). The Scanner
-- calls the global AuctionForever_ReloadCheck() under pcall and falls back
-- to its own active-scan guard when Price Broker is not installed; it
-- registers that guard here through the global AuctionForever_AddReloadGuard
-- (at PLAYER_LOGIN, when both addons are loaded).
TC.reloadGuards = TC.reloadGuards or {}

function TC.AddReloadGuard(name, fn)
    if type(name) ~= "string" or type(fn) ~= "function" then
        return false
    end
    for _, g in ipairs(TC.reloadGuards) do
        if g.name == name then
            return false
        end
    end
    TC.reloadGuards[#TC.reloadGuards + 1] = { name = name, fn = fn }
    return true
end

function TC.ReloadCheck()
    local ok, why = TC.CanSave()
    if not ok then
        return false, why
    end
    if ns.Post and ns.Post.pending then
        return false, "a post is waiting for the game's confirmation dialog"
    end
    local buy = ns.Buy and ns.Buy.inflight
    if buy and buy.state == "buying" then
        return false, "a purchase was sent and the game has not answered yet"
    end
    for _, g in ipairs(TC.reloadGuards) do
        local called, gok, gwhy = pcall(g.fn)
        if not called then
            return false, g.name .. " could not be checked: " .. tostring(gok)
        elseif not gok then
            return false, gwhy or g.name
        end
    end
    return true
end

AuctionForever_ReloadCheck = TC.ReloadCheck
AuctionForever_AddReloadGuard = TC.AddReloadGuard

function TC.SaveEvidence()
    local ok, why = TC.ReloadCheck()
    if not ok then
        return false, why
    end
    local run = TC.Active()
    if run then
        run.pending = 1
        TC.Record(run.id, "save_requested", Payload(run.step))
        SaveRun(run)
    end
    if ReloadUI then
        ReloadUI()
    end
    return true
end

-- -- load: reloads, expiry, acknowledgement ---------------------------------------------

-- What a reload or a logout means for each open run (27 §17.3): expected
-- = the step ends with the reload; allowed = checkpoint; not allowed =
-- interrupted (a deviation). Waiting and paused runs only note it.
-- A running run is not continued here (review P0-98b): whether this was a
-- reload, a new login or unknown, the character and market, and the
-- standing prerequisites are only known once the world is entered, so the
-- continuation waits for TC.OnEnterWorld (TC.ContinueAfterLoad).
local function AfterLoad(now)
    TC.loadRuns = {}
    TC.loadKind = nil
    for _, run in ipairs(TC.runs) do
        if not run.broken and not TC.TERMINAL[run.state] then
            TC.loadRuns[#TC.loadRuns + 1] = run
            run.reloads = (run.reloads or 0) + 1
            local test, defWhy = TC.TestOf(run)
            local step = test and test.steps[run.step]
            TC.Record(run.id, "session", Payload(ns.CharKey(), tostring(ns.Data:CurrentMarket()),
                ns.VERSION, run.state, run.step, ns.Data:App() and ns.Data:App().generatedAt or 0,
                ns.BUILD))
            if ns.CharKey() ~= run.char then
                TC.Record(run.id, "character_change", Payload(run.char, ns.CharKey()))
            end
            if now > (run.deadline or 0) then
                TC.Record(run.id, "reload_seen", Payload(run.step, run.state))
                Finish(run, "expired", "the deadline of the test passed")
            elseif not test then
                TC.Record(run.id, "reload_seen", Payload(run.step, run.state, "definition missing"))
                if run.state == "running" then
                    run.state = "interrupted"
                    run.why = defWhy
                    TC.Record(run.id, "interrupted", Payload(run.step) .. "," .. Desc(defWhy))
                end
            elseif run.state == "running" and step then
                TC.Record(run.id, "reload_seen", Payload(run.step, step.reload, run.pending == 1 and "saved" or "typed"))
                if step.reload == "expected" or step.reload == "allowed" then
                    if step.reload == "allowed" then
                        Checkpoint(run, "reload")
                    end
                    run.pending = 0
                    run.cont = step.reload        -- decided at TC.OnEnterWorld
                    run.why = "checking after the reload"
                else
                    run.state = "interrupted"
                    run.why = "a reload or logout during a step that does not allow it"
                    TC.Record(run.id, "interrupted", Payload(run.step) .. "," .. Desc(run.why))
                    TC.Deviation(run, "reload_not_allowed", step.id)
                    RestoreTrace(run)
                end
            else
                TC.Record(run.id, "reload_seen", Payload(run.step, run.state))
                if run.trace == "set" then   -- not capturing now: put the trace back
                    RestoreTrace(run)
                end
            end
        end
    end
end

-- Is the run's context (character, market) the one it started in? Tests
-- across characters may change character (and so market) by design.
local function ContextChange(run, test)
    if test.type == "across_characters" then
        return nil
    end
    if ns.CharKey() ~= run.char then
        return "other_character", ns.CharKey()
    end
    local market = tostring(ns.Data:CurrentMarket() or "")
    if run.market ~= "" and market ~= run.market then
        return "other_market", market
    end
    return nil
end
TC.ContextChange = ContextChange

local function Interrupt(run, why, code, detail)
    run.state = "interrupted"
    run.why = why
    TC.Record(run.id, "interrupted", Payload(run.step) .. "," .. Desc(why))
    TC.Deviation(run, code, detail or "")
    RestoreTrace(run)
end

-- The continuation of one running run after a load (review P0-98b), with
-- the same checks as a manual resume: the load kind, the context and the
-- standing prerequisites. A prerequisite the game cannot answer yet holds
-- the continuation (the run waits, Done is blocked) until it can be
-- checked; one that fails interrupts the run. Only a confirmed reload
-- completes a step that expects one; a new login completes it with a
-- deviation; an unknown load kind never does (the run is paused).
function TC.ContinueAfterLoad(run)
    if not run.cont or run.state ~= "running" or not TC.loadKind then
        return false
    end
    local test = TC.TestOf(run)
    local step = test and test.steps[run.step]
    if not step then
        run.cont = nil
        return false
    end
    local kind = TC.loadKind
    if kind == "unknown" and run.cont == "expected" then
        run.cont = nil
        run.state = "paused"
        run.why = "the game did not say whether this load was a reload: resume and reload again"
        TC.Record(run.id, "continuation", Payload(run.step, "paused", kind))
        TC.Deviation(run, "load_kind_unknown", step.id)
        RestoreTrace(run)
        return true
    end
    local code, detail = ContextChange(run, test)
    if code then
        run.cont = nil
        TC.Record(run.id, "continuation", Payload(run.step, "interrupted", kind, code))
        Interrupt(run, code == "other_character" and "the character changed during the reload: resume to continue on purpose"
            or "the market changed during the reload: resume to continue on purpose", code, detail)
        return true
    end
    local unknown = {}
    for _, p in ipairs(test.prereqs) do
        if p.required and p.origin == "game" and TC.STANDING[p.check] then
            local r = TC.CheckPrereq(test, p)
            if r.ok == false then
                run.cont = nil
                RecordPrereqs(run, test, "reload", "standing")
                TC.Record(run.id, "continuation", Payload(run.step, "interrupted", kind, p.id))
                Interrupt(run, "after the reload: " .. p.text .. ": " .. tostring(r.why or "not satisfied"),
                    "prerequisite_failed_after_reload", p.id)
                return true
            elseif r.ok ~= true then
                unknown[#unknown + 1] = p
            end
        end
    end
    if #unknown > 0 then
        local why = "after the reload, waiting until this can be checked: " .. unknown[1].text
        if run.why ~= why then        -- recorded once per reason, not at every tick
            run.why = why
            TC.Record(run.id, "continuation", Payload(run.step, "held", kind, unknown[1].id))
        end
        return false
    end
    RecordPrereqs(run, test, "reload", "standing")
    local cont = run.cont
    run.cont = nil
    run.why = ""
    TC.Record(run.id, "continuation", Payload(run.step, "continued", kind))
    if cont == "expected" then
        Checkpoint(run, "expected_reload")
        TC.Record(run.id, "step_done", Payload(run.step, step.id, kind == "reload" and "reload_observed"
            or "login_observed", Now() - (run.stepAt or Now())))
        if kind == "login" then
            TC.Deviation(run, "logout_instead_of_reload", step.id)
        end
        run.step = run.step + 1
        if test.steps[run.step] then
            EnterStep(run, test)
        else
            TC.Record(run.id, "observing", Payload(#test.observations))
        end
    end
    return true
end

-- Every held continuation, again (at the world entry, on the ticker and
-- at UI updates).
function TC.ContinuePending()
    local any = false
    for _, run in ipairs(TC.OpenRuns()) do
        if run.cont and TC.ContinueAfterLoad(run) then
            SaveRun(run)
            any = true
        end
    end
    if any then
        TC.UpdateCapture()
        ns.Fire("TESTS_CHANGED")
    end
    return any
end

-- At PLAYER_ENTERING_WORLD of a load: a confirmed reload, a new login, or
-- unknown (the game said neither). Then the held continuations.
function TC.OnEnterWorld(isInitialLogin, isReloadingUi)
    if TC.enteredWorld then
        return
    end
    TC.enteredWorld = true
    local kind = isInitialLogin and "login" or (isReloadingUi and "reload" or "unknown")
    TC.loadKind = kind
    for _, run in ipairs(TC.loadRuns or {}) do
        if not run.broken then
            TC.Record(run.id, "load_kind", Payload(kind))
        end
    end
    TC.ContinuePending()
end

-- At load: identities, the receipt, acknowledged records removed, runs read.
function TC.Load(now)
    local tc = DB()
    if not tc then
        return
    end
    now = now or Now()
    local dj = ns.db.dj
    if type(dj) == "table" and type(dj.install) == "string" and dj.install:match("^%w+$") then
        TC.install = dj.install        -- one install id with the decision journal
    else
        if type(tc.install) ~= "string" or not tc.install:match("^%w+$") then
            tc.install = string.format("%08x", math.random(0, 0x7fffffff)) .. string.format("%x", now % 65536)
        end
        TC.install = tc.install
    end
    TC.session = (ns.Journal and ns.Journal.session)
    if type(TC.session) ~= "string" or not TC.session:match("^[%w%-]+$") then
        TC.session = string.format("%x-t-%02x", now, math.random(0, 255))
    end
    TC.seq, TC.rseq, TC.capture, TC.full, TC.enteredWorld = 0, 0, nil, false, false
    TC.catalog = TC.ParseCatalog(ns.Data:App())
    local okReceipt, receipt = pcall(TC.ReadReceipt, ns.Data:App())
    TC.receipt = okReceipt and receipt or { state = "malformed", installs = {}, rejected = {} }
    -- the records the app has stored (same identity AND same content)
    -- leave the buffer; nothing else does
    local keep, received, mismatch, bad = {}, {}, {}, 0
    for _, text in ipairs(tc.tev) do
        local rec = TC.ParseRecord(text)
        local state = rec and TC.AckState(TC.receipt, rec, text)
        if state == "acked" then
            received[rec.run] = (received[rec.run] or 0) + 1
        else
            keep[#keep + 1] = text
            if state == "mismatch" then
                mismatch[#mismatch + 1] = rec.session .. ":" .. rec.seq
            elseif not rec then
                bad = bad + 1
            end
        end
    end
    tc.tev = keep
    TC.received = received
    TC.receivedTotal = 0
    for _, n in pairs(received) do
        TC.receivedTotal = TC.receivedTotal + n
    end
    TC.mismatch = #mismatch
    TC.runs = {}
    TC.badRuns = 0
    local badWhy = {}
    for _, text in ipairs(tc.runs) do
        local run, why = TC.ParseRun(text)
        if run then
            run.body = TC.RunText(run, true)
            TC.runs[#TC.runs + 1] = run
        else
            TC.badRuns = TC.badRuns + 1
            badWhy[#badWhy + 1] = why
            TC.runs[#TC.runs + 1] = { id = "?", test = "?", state = "done", raw = text, broken = true, cps = {} }
        end
    end
    -- what this load did with the receipt, bound to the Data.lua it came with
    local e = TC.receipt.installs[TC.install]
    TC.Record(nil, "receipt", Payload(TC.receipt.state, TC.receipt.generatedAt or 0, e and e.fileSha or "",
        e and e.importedAt or 0, TC.receivedTotal, #keep, #mismatch, table.concat(TC.receipt.rejected, " "), bad)
        .. "," .. Desc(table.concat(mismatch, " ")))
    for i, why in ipairs(badWhy) do
        TC.Record(nil, "run_unreadable", Payload(i) .. "," .. Desc(why))
    end
    AfterLoad(now)
    TC.PruneRuns()
    TC.PruneDefs()
    SaveRun(nil)
    TC.full = #tc.tev >= TC.CAP - TC.RESERVE
end

-- The receipt lists this revision of the run with the hash of exactly the
-- run's current text.
function TC.RunAcked(run)
    local e = TC.receipt.state == "ok" and TC.receipt.installs[TC.install]
    local r = e and e.runs[run.id]
    if not r then
        return false
    end
    return r.rev == run.rev and r.hash == TC.Hash(TC.RunText(run))
end

-- Finished runs the app has at exactly their current revision may go,
-- oldest first, only to keep MAX_RUNS.
function TC.PruneRuns()
    local over = #TC.runs - TC.MAX_RUNS
    if over <= 0 then
        return
    end
    local out = {}
    for _, run in ipairs(TC.runs) do
        if over > 0 and TC.TERMINAL[run.state] and not run.broken and run.body == TC.RunText(run, true)
                and TC.RunAcked(run) then
            over = over - 1
        else
            out[#out + 1] = run
        end
    end
    TC.runs = out
end

-- Definitions no kept run refers to are dropped.
function TC.PruneDefs()
    local tc = DB()
    local used = {}
    for _, run in ipairs(TC.runs) do
        if run.tsha and run.tsha ~= "" then
            used[run.tsha] = true
        end
    end
    for sha in pairs(tc.defs) do
        if not used[sha] then
            tc.defs[sha] = nil
        end
    end
end

function TC.RunsFull()
    if #TC.runs < TC.MAX_RUNS then
        return false
    end
    for _, run in ipairs(TC.runs) do
        if TC.TERMINAL[run.state] and not run.broken and TC.RunAcked(run) then
            return false
        end
    end
    return true
end

-- -- synchronization, as the player sees it (27 §17.6) -----------------------------------

-- Counts of a run's records (or all, runId nil) by state: "memory"
-- (recorded this session, not saved yet), "saved" (saved at an earlier
-- reload or logout, waiting for the app), "received" (acknowledged at this
-- load, content checked).
function TC.SyncCounts(runId)
    local tc = DB()
    local c = { memory = 0, saved = 0, received = 0 }
    for _, text in ipairs(tc and tc.tev or {}) do
        local rec = TC.ParseRecord(text)
        if rec and (runId == nil or rec.run == runId) then
            if rec.session == TC.session then
                c.memory = c.memory + 1
            else
                c.saved = c.saved + 1
            end
        end
    end
    c.received = runId and (TC.received[runId] or 0) or (TC.receivedTotal or 0)
    return c
end

function TC.SyncLabel(runId)
    local c = TC.SyncCounts(runId)
    local parts = {}
    if c.memory > 0 then
        parts[#parts + 1] = string.format("Recorded - not saved yet (%d)", c.memory)
    end
    if c.saved > 0 then
        parts[#parts + 1] = string.format("Saved - waiting for the app (%d)", c.saved)
    end
    if c.received > 0 then
        parts[#parts + 1] = string.format("Received by the app (%d)", c.received)
    end
    if #parts == 0 then
        return "No evidence recorded"
    end
    return table.concat(parts, "; ")
end

function TC.ReceiptLine()
    local r = TC.receipt
    local e = r.state == "ok" and r.installs[TC.install]
    if e then
        return string.format("App receipt: imported %s, loaded with the app data of %s%s.",
            date("%Y-%m-%d %H:%M", e.importedAt),
            r.generatedAt and date("%Y-%m-%d %H:%M", r.generatedAt) or "?",
            (TC.mismatch or 0) > 0 and string.format(" |cffff6060(%d record(s) differ from what the app stored: kept)|r",
                TC.mismatch) or "")
    elseif r.state == "malformed" then
        return "App receipt: unreadable, nothing removed."
    elseif r.state == "ok" then
        return "App receipt: none for this installation of the addon yet."
    end
    return "App receipt: none yet (the app writes it after it imports test evidence)."
end

-- The lines of /af test status.
function TC.StatusLines()
    local lines = {}
    local cat = TC.catalog
    lines[#lines + 1] = cat and string.format("Test session prepared by the app at %s: %d test(s), catalog %s%s.",
        date("%Y-%m-%d %H:%M", cat.preparedAt), #cat.tests, cat.version,
        cat.rejected > 0 and string.format(" (%d unreadable)", cat.rejected) or "")
        or "No test session prepared in the app (ad-hoc runs still record evidence)."
    lines[#lines + 1] = string.format("Evidence buffer: %d/%d waiting for the app%s. %s", TC.Waiting(), TC.CAP,
        TC.full and " |cffff6060(full: capture stopped)|r" or "", TC.SyncLabel(nil) .. ".")
    lines[#lines + 1] = TC.ReceiptLine()
    local open = TC.OpenRuns()
    lines[#lines + 1] = string.format("Runs: %d kept, %d open.", #TC.runs, #open)
    for _, run in ipairs(open) do
        lines[#lines + 1] = string.format("  %s %s: %s, step %d%s.", run.test, run.id,
            TC.STATE_LABEL[run.state] or run.state, run.step,
            (run.dev or 0) > 0 and string.format(", %d deviation(s)", run.dev) or "")
    end
    if TC.errors > 0 then
        lines[#lines + 1] = string.format("|cffff6060Test Center errors: %d (last: %s)|r", TC.errors,
            tostring(TC.lastError))
    end
    return lines
end

-- -- wiring -----------------------------------------------------------------------------

-- A failure of a callback is counted on the run that was capturing and
-- recorded with it (review P0-100): it survives a reload, so the app knows
-- that run's evidence may be incomplete.
local function Guard(where, fn, ...)
    local ok, err = pcall(fn, ...)
    if not ok then
        TC.errors = TC.errors + 1
        TC.lastError = tostring(err)
        local run = TC.capture and TC.Run(TC.capture.run)
        if run then
            run.cerr = (run.cerr or 0) + 1
            pcall(TC.Record, run.id, "capture_error", Payload(where) .. "," .. Desc(err))
            pcall(SaveRun, run)
        else
            pcall(TC.Record, nil, "error", Payload(where) .. "," .. Desc(err))
        end
    end
    return ok
end
TC.Guard = Guard

function TC.Hook()
    if TC.hooked then
        return
    end
    TC.hooked = true
    TC.FAMILIES.ah = ns.Diag.EVENTS
    for family, events in pairs(TC.FAMILIES) do
        local cap = { total = #events, ok = 0, missing = {} }
        for _, ev in ipairs(events) do
            local registered = ns.RegisterEvent(ev, function(event, ...)
                if TC.capture then
                    Guard("event " .. event, TC.OnEvent, family, event, ...)
                end
            end)
            if registered == false then
                cap.missing[#cap.missing + 1] = ev
            else
                cap.ok = cap.ok + 1
            end
        end
        TC.capability[family] = cap
    end
    local calls = { total = #ns.Diag.CALLS, ok = 0, missing = {} }
    for _, name in ipairs(ns.Diag.CALLS) do
        if hooksecurefunc and C_AuctionHouse and type(C_AuctionHouse[name]) == "function" then
            hooksecurefunc(C_AuctionHouse, name, function(...)
                if TC.capture then
                    Guard("call " .. name, TC.OnCall, name, ...)
                end
            end)
            calls.ok = calls.ok + 1
        else
            calls.missing[#calls.missing + 1] = name
        end
    end
    TC.capability.calls = calls
    ns.On("BUY_TRACE", function(ev, row)
        if TC.capture then
            Guard("buy " .. tostring(ev), TC.OnBuyTrace, ev, row)
        end
    end)
    TC.capability.buy = { total = 1, ok = ns.Buy and 1 or 0, missing = ns.Buy and {} or { "Broker Buy" } }
    ns.RegisterEvent("MERCHANT_SHOW", function() TC.merchantOpen = true end)
    ns.RegisterEvent("MERCHANT_CLOSED", function() TC.merchantOpen = false end)
    ns.RegisterEvent("MAIL_SHOW", function() TC.mailOpen = true end)
    ns.RegisterEvent("MAIL_CLOSED", function() TC.mailOpen = false end)
    ns.RegisterEvent("PLAYER_ENTERING_WORLD", function(_, isInitialLogin, isReloadingUi)
        Guard("enter world", TC.OnEnterWorld, isInitialLogin, isReloadingUi)
    end)
    if C_Timer and C_Timer.NewTicker then
        C_Timer.NewTicker(60, function() Guard("expiry", TC.CheckExpiry) end)
    end
end

ns.On("DB_READY", function()
    Guard("load", TC.Load)
    Guard("hook", TC.Hook)
    Guard("capture", TC.UpdateCapture)
    ns.Fire("TESTS_CHANGED")
end)
