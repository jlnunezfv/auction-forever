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
-- Saved data (PriceBrokerForeverDB.tc):
--   tev    test evidence records, one string each (one Lua constant):
--            install|session|seq|run|kind|at|t|payload
--          seq grows by one per record within a session, so the app sees
--          gaps. The payload is a list of values separated by "," with
--          "%", ",", "|" and new lines percent-encoded.
--          A record leaves the buffer only after the app has acknowledged
--          its exact install, session and seq (Data.lua receipt), at a
--          load. When CAP records wait for the app, capture of detail rows
--          stops (the run's evidence becomes incomplete): never a record
--          removed that the app has not stored.
--   runs   one string per run (Run/RunText); at most MAX_RUNS. A run is
--          removed only when it is finished and the app acknowledged its
--          latest revision.
-- The legacy rings (eventTrace, buyTrace) are not touched, except the
-- start and stop markers of a run and, for steps that ask for it, the
-- event trace switch, which is put back afterwards.
local _, ns = ...

local TC = {}
ns.TestCenter = TC

TC.LAYOUT = 1
TC.CAP = 2000           -- records waiting for the app's acknowledgement
TC.RESERVE = 50         -- of CAP, kept for control records (stop, checkpoint, overflow)
TC.MAX_RUNS = 60
TC.MAX_CHECKPOINTS = 8
TC.MAX_VALUE = 120      -- characters kept of one captured value
TC.MAX_VALUES = 8       -- values kept of one captured event

-- Run states (27 §17.3). prepared and ready are states of a test before a
-- run exists (TC.TestState); evaluating belongs to the app.
TC.TERMINAL = { done = true, expired = true, abandoned = true }
TC.STATE_LABEL = {
    running = "Running", paused = "Paused", waiting_event = "Waiting for an event",
    waiting_maturity = "Waiting (time must pass)", interrupted = "Interrupted",
    done = "Steps done", expired = "Expired", abandoned = "Abandoned",
}
TC.ORIGIN_LABEL = { game = "checked now", app = "at planning", player = "you said", none = "not verifiable" }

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

-- Detail rows (dropped when the buffer is full); every other kind is a
-- control record and may use the reserve.
local DETAIL = { ev = true, call = true, buy = true }

TC.install, TC.session, TC.seq, TC.rseq = nil, nil, 0, 0
TC.catalog = nil          -- the prepared session from Data.lua (ParseCatalog)
TC.runs = {}              -- parsed runs, same order as db.tc.runs
TC.capture = nil          -- { run = id, families = set, step = n } while capture is on
TC.confirmed = {}         -- testId -> prerequisite id -> true ("you said", this session)
TC.answers = {}           -- runId -> observation index -> answer (this session)
TC.received = {}          -- runId -> records the app acknowledged at this load
TC.receipt = { state = "none" }
TC.errors = 0

-- -- small helpers ---------------------------------------------------------------------

local function Enc(v)
    local s = tostring(v)
    if #s > TC.MAX_VALUE then
        s = s:sub(1, TC.MAX_VALUE) .. "~"
    end
    return (s:gsub("[%%,|\n\r]", function(c) return string.format("%%%02X", c:byte()) end))
end
TC.Enc = Enc

local function Dec(s)
    return (tostring(s or ""):gsub("%%(%x%x)", function(h) return string.char(tonumber(h, 16)) end))
end
TC.Dec = Dec

local function Payload(...)
    local out = {}
    for i = 1, select("#", ...) do
        local v = select(i, ...)
        out[#out + 1] = v == nil and "" or Enc(v)
    end
    return table.concat(out, ",")
end

local function Split(text, sep)
    local out = {}
    for part in (tostring(text or "") .. sep):gmatch("(.-)" .. sep:gsub("%p", "%%%0")) do
        out[#out + 1] = part
    end
    return out
end
TC.Split = Split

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
    return tc
end

-- The record's parts: install, session, seq (number), run, kind, at, t, payload.
function TC.ParseRecord(text)
    if type(text) ~= "string" then
        return nil
    end
    local install, session, seq, run, kind, at, t, payload =
        text:match("^([^|]*)|([^|]*)|(%d+)|([^|]*)|([^|]*)|(%d+)|([^|]*)|(.*)$")
    if not install then
        return nil
    end
    return { install = install, session = session, seq = tonumber(seq), run = run, kind = kind,
             at = tonumber(at), t = t, payload = payload }
end

-- -- receipt (27 §17.6): what the app has stored -------------------------------------

local function Ranges(text)
    local out = {}
    for a, b in tostring(text or ""):gmatch("(%d+)%-?(%d*)") do
        out[#out + 1] = { tonumber(a), tonumber(b ~= "" and b or a) }
    end
    return out
end

local function InRanges(ranges, n)
    for _, r in ipairs(ranges or {}) do
        if n >= r[1] and n <= r[2] then
            return true
        end
    end
    return false
end

-- The receipt of the loaded Data.lua, for this install only: { state,
-- tev = session -> ranges, runs = runId -> rev, importedAt, savedSha,
-- generatedAt }. A receipt of another install (or none) acknowledges
-- nothing, so it can never remove a record the app has not stored.
function TC.ReadReceipt(app)
    local r = app and app.receipt
    if type(r) ~= "table" then
        return { state = "none", tev = {}, runs = {} }
    end
    if r.install ~= TC.install then
        return { state = "other_install", install = tostring(r.install), tev = {}, runs = {} }
    end
    local out = { state = "ok", tev = {}, runs = {}, importedAt = tonumber(r.importedAt),
                  savedSha = r.savedSha, generatedAt = tonumber(app.generatedAt) }
    for session, text in pairs(type(r.tev) == "table" and r.tev or {}) do
        out.tev[tostring(session)] = Ranges(text)
    end
    for run, rev in pairs(type(r.runs) == "table" and r.runs or {}) do
        out.runs[tostring(run)] = tonumber(rev)
    end
    return out
end

function TC.IsAcked(receipt, rec)
    return receipt.state == "ok" and rec.install == TC.install
        and InRanges(receipt.tev[rec.session], rec.seq or -1)
end

-- -- runs ----------------------------------------------------------------------------------

local RUN_FIELDS = { "id", "test", "tver", "csha", "state", "step", "rev", "started", "updated",
                     "char", "market", "dataAt", "trace", "reloads", "overflow", "lost",
                     "deadline", "pending", "adhoc", "why", "title", "cps" }
local RUN_NUMBERS = { tver = true, step = true, rev = true, started = true, updated = true,
                      dataAt = true, reloads = true, overflow = true, lost = true,
                      deadline = true, pending = true, adhoc = true }

function TC.RunText(run)
    local out = {}
    for i, k in ipairs(RUN_FIELDS) do
        local v = run[k]
        if k == "cps" then
            v = table.concat(run.cps or {}, ";")
        end
        out[i] = v == nil and "" or Enc(v)
    end
    return table.concat(out, "|")
end

function TC.ParseRun(text)
    if type(text) ~= "string" then
        return nil
    end
    local parts = Split(text, "|")
    if #parts ~= #RUN_FIELDS then
        return nil
    end
    local run = {}
    for i, k in ipairs(RUN_FIELDS) do
        local v = Dec(parts[i])
        if RUN_NUMBERS[k] then
            run[k] = tonumber(v) or 0
        elseif k == "cps" then
            run.cps = v ~= "" and Split(v, ";") or {}
        else
            run[k] = v
        end
    end
    if run.id == "" or run.test == "" then
        return nil
    end
    return run
end

local function SaveRuns()
    local tc = DB()
    if not tc then
        return
    end
    local out = {}
    for i, run in ipairs(TC.runs) do
        out[i] = run.raw and not run.dirty and run.raw or TC.RunText(run)
    end
    tc.runs = out
end

local function Touch(run)
    run.rev = (run.rev or 0) + 1
    run.updated = Now()
    run.dirty = true
    SaveRuns()
end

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
        if not TC.TERMINAL[run.state] then
            out[#out + 1] = run
        end
    end
    return out
end

function TC.Active()
    for _, run in ipairs(TC.runs) do
        if run.state == "running" then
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
-- removes one.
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
            run.dirty = true
            SaveRuns()
        end
        TC.full = true
        return false
    end
    TC.seq = TC.seq + 1
    tc.tev[n + 1] = table.concat({ TC.install, TC.session, TC.seq, runId or "", kind, Now(), Clock(),
                                   payload or "" }, "|")
    return true
end

-- -- the catalog (Data.lua tests) --------------------------------------------------------

local function Flag(v)
    return v == "1"
end

-- One packed test (testcatalog.pack) as a table, or nil and why.
function TC.ParseTest(text)
    if type(text) ~= "string" then
        return nil, "not a text"
    end
    local test = { prereqs = {}, steps = {}, observations = {}, assertions = {} }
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
        elseif tag == "P" and #f == 9 then
            local args = {}
            for a in f[5]:gmatch("[^,]+") do
                args[#args + 1] = a
            end
            test.prereqs[#test.prereqs + 1] = { id = f[2], origin = f[3], check = f[4], args = args,
                required = Flag(f[6]), plan = f[7], planAt = tonumber(f[8]) or 0, text = f[9] }
        elseif tag == "S" and #f == 7 then
            local capture = {}
            for c in f[4]:gmatch("[^,]+") do
                capture[#capture + 1] = c
            end
            test.steps[#test.steps + 1] = { id = f[2], reload = f[3], capture = capture,
                legacyTrace = Flag(f[5]), wait = f[6] ~= "-" and f[6] or nil, text = f[7] }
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
                         text = "Do what you want to test, then press Done." } } }
end

function TC.TestOf(run)
    if run.adhoc == 1 then
        return TC.AdhocTest(run.title ~= "" and run.title or nil)
    end
    local test = TC.catalog and TC.catalog.byId[run.test]
    if test and test.version == run.tver then
        return test
    end
    return nil   -- the prepared session no longer has this version of the test
end

-- -- live prerequisites (27 §17.4) -------------------------------------------------------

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

-- Seen in the Sell tab within the journal's memory (open or closed key)?
local function SeenRecently(itemID)
    local dj = ns.db and ns.db.dj
    if type(dj) ~= "table" then
        return nil
    end
    local pattern = "|" .. tostring(itemID) .. "|"
    for _, set in ipairs({ dj.open or {}, dj.closed or {} }) do
        for key in pairs(set) do
            if type(key) == "string" and key:find(pattern, 1, true) then
                return true
            end
        end
    end
    return false
end

TC.CHECKS = {
    ah_open = function() return ns.ahOpen == true, "the auction house is not open" end,
    merchant_open = function() return TC.merchantOpen == true, "no merchant window is open" end,
    mailbox_open = function() return TC.mailOpen == true, "the mailbox is not open" end,
    app_data = function() local p = ns.Data:Problem(); return p == nil, p end,
    app_data_age_max_h = function(h)
        local app = ns.Data:App()
        local age = app and (Now() - (app.generatedAt or 0)) or nil
        return age ~= nil and age <= (tonumber(h) or 0) * 3600,
            age and ("the app's data is " .. ns.FormatAge(age) .. " old") or "no app data"
    end,
    addon_version_min = function(v)
        return VersionKey(ns.VERSION) >= VersionKey(v), "Price Broker " .. tostring(ns.VERSION) .. " is older"
    end,
    journal_capture_on = function()
        return ns.Journal ~= nil and ns.Journal.CaptureOn(), "the decision journal is off (/pbf journal on)"
    end,
    item_in_bags = function(itemID, count)
        local n = ItemCount(tonumber(itemID))
        return n ~= nil and n >= (tonumber(count) or 1),
            string.format("%s in your bags, %s needed", tostring(n or "?"), tostring(count))
    end,
    gold_min = function(copper)
        local money = GetMoney and GetMoney() or nil
        return money ~= nil and money >= (tonumber(copper) or 0), "not enough gold"
    end,
    no_open_purchase = function()
        return not (ns.Buy and ns.Buy.OpenPurchase()), "a Broker Buy purchase waits to be resolved (/pbf buy)"
    end,
    key_not_seen_7d = function(itemID)
        local seen = SeenRecently(itemID)
        if seen == nil then
            return false, "the journal's memory cannot be read"
        end
        return not seen, "looked at in the Sell tab in the last 7 days"
    end,
}

-- One prerequisite now: { ok = true/false/nil, label, why }. ok nil means
-- not verifiable (never counted as satisfied for a required one).
function TC.CheckPrereq(test, p)
    local label = TC.ORIGIN_LABEL[p.origin] or p.origin
    if p.origin == "game" then
        local fn = TC.CHECKS[p.check]
        if not fn then
            return { ok = false, label = label, why = "unknown check " .. tostring(p.check) }
        end
        local ok, result, why = pcall(fn, unpack(p.args or {}))
        if not ok then
            return { ok = false, label = label, why = "check failed: " .. tostring(result) }
        end
        return { ok = result and true or false, label = label, why = not result and why or nil }
    elseif p.origin == "app" then
        local at = p.planAt and p.planAt > 0 and date("%H:%M", p.planAt) or "?"
        local ok = nil
        if p.plan == "ok" then
            ok = true
        elseif p.plan == "fail" then
            ok = false
        end
        return { ok = ok,
                 label = label .. " " .. at, why = p.plan ~= "ok" and ("at planning: " .. tostring(p.plan)) or nil,
                 informational = true }
    elseif p.origin == "player" then
        local said = TC.confirmed[test.id] and TC.confirmed[test.id][p.id] or false
        return { ok = said, label = label, why = not said and "not confirmed yet" or nil, statement = true }
    end
    return { ok = nil, label = label, why = "cannot be verified in the game" }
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
        if test.conflicts[run.test] or (TC.catalog and TC.catalog.byId[run.test]
                and TC.catalog.byId[run.test].conflicts[test.id]) then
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
        if run.test == test.id and run.tver == test.version and run.adhoc ~= 1 then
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
    run.dirty = true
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
        TC.Record(cur.run, "capture_off", Payload(cur.step, was and was.overflow or 0))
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
        TC.capture = { run = run.id, step = run.step, families = want, key = key }
        TC.Record(run.id, "capture_on", Payload(run.step, table.concat(list, " ")))
        if step.legacyTrace and not ns.Diag.On() and run.trace ~= "set" then
            ns.Diag.SetTrace(true)
            run.trace = "set"
            TC.Record(run.id, "trace_on", Payload("eventTrace", "was off"))
        end
    elseif run and run.trace == "set" and not (step and step.legacyTrace) then
        RestoreTrace(run)
    end
    SaveRuns()
end

local function Capturing(family)
    return TC.capture ~= nil and TC.capture.families[family] == true
end

local function Values(...)
    local n = math.min(select("#", ...), TC.MAX_VALUES)
    local out = {}
    for i = 1, n do
        local v = select(i, ...)
        local kind = type(v)
        out[i] = (kind == "string" or kind == "number" or kind == "boolean") and tostring(v)
            or (kind == "nil" and "nil" or ("<" .. kind .. ">"))
    end
    return unpack(out, 1, n)
end

function TC.OnEvent(family, event, ...)
    if not Capturing(family) then
        return
    end
    if family == "spell" and select(1, ...) ~= "player" then
        return
    end
    if family == "money" then
        TC.Record(TC.capture.run, "ev", Payload(event, GetMoney and GetMoney() or "?"))
        return
    end
    TC.Record(TC.capture.run, "ev", Payload(event, Values(...)))
end

function TC.OnCall(name, ...)
    if Capturing("calls") then
        TC.Record(TC.capture.run, "call", Payload(name, Values(...)))
    end
end

function TC.OnBuyTrace(ev, row)
    if not Capturing("buy") then
        return
    end
    local keys = {}
    for k in pairs(row or {}) do
        if k ~= "at" and k ~= "t" and k ~= "ev" then
            keys[#keys + 1] = k
        end
    end
    table.sort(keys)
    local parts = { ev }
    for _, k in ipairs(keys) do
        parts[#parts + 1] = k .. "=" .. tostring(row[k])
    end
    TC.Record(TC.capture.run, "buy", Payload(unpack(parts)))
end

-- -- the run lifecycle ------------------------------------------------------------------

local function Checkpoint(run, kind)
    local text = string.format("%d:%d:%s:%d:%s", run.step, Now(), TC.session, TC.seq + 1, kind)
    if #run.cps < TC.MAX_CHECKPOINTS then
        run.cps[#run.cps + 1] = text
    else
        run.cps[TC.MAX_CHECKPOINTS] = text     -- the newest one replaces the last kept
    end
    TC.Record(run.id, "checkpoint", Payload(run.step, kind, ns.CharKey()))
end

local function EnterStep(run, test)
    local step = test.steps[run.step]
    if step then
        run.state = step.wait and ("waiting_" .. step.wait) or "running"
        TC.Record(run.id, "step", Payload(run.step, step.id, step.reload, run.state))
    end
end

local function Settings()
    local s = ns.settings or {}
    return string.format("%s;%sh;%s", tostring(s.priceMode), tostring(s.sellWithin), tostring(s.market))
end

-- Starts a run of `test` (a catalog test, or TC.AdhocTest). Returns the
-- run, or nil and why. Every required prerequisite is checked again now.
function TC.Start(test)
    if not TC.session then
        return nil, "the Test Center is not ready"
    end
    local why = TC.Blocked(test)
    if why then
        return nil, why
    end
    TC.rseq = TC.rseq + 1
    local app = ns.Data:App()
    local market = ns.Data:CurrentMarket()
    local run = { id = string.format("%s:%s:r%d", TC.install, TC.session, TC.rseq), test = test.id,
                  tver = test.version, csha = test.adhoc and "" or (TC.catalog and TC.catalog.sha or ""),
                  state = "running", step = 1, rev = 0, started = Now(), char = ns.CharKey(),
                  market = market, dataAt = app and app.generatedAt or 0, trace = "", reloads = 0,
                  overflow = 0, lost = 0, deadline = Now() + (test.deadlineHours or 24) * 3600,
                  pending = 0, adhoc = test.adhoc and 1 or 0, why = "",
                  title = test.adhoc and test.title or "", cps = {} }
    TC.runs[#TC.runs + 1] = run
    TC.Record(run.id, "run_start", Payload(test.id, test.version, run.csha, run.dataAt, run.char,
        tostring(market), ns.VERSION, Settings(), ns.Diag.On() and "trace on" or "trace off"))
    for _, p in ipairs(test.prereqs) do
        local r = TC.CheckPrereq(test, p)
        TC.Record(run.id, r.statement and "said" or "prereq", Payload(p.id, p.origin,
            r.ok == true and "ok" or (r.ok == false and "not ok" or "not verifiable"), r.label))
    end
    ns.Mark("tc start " .. run.id .. " " .. test.id)
    EnterStep(run, test)
    Touch(run)
    TC.UpdateCapture()
    ns.Fire("TESTS_CHANGED")
    return run
end

local function Finish(run, state, why)
    run.state = state
    run.why = why or ""
    TC.UpdateCapture()
    RestoreTrace(run)
    TC.Record(run.id, state == "done" and "stop" or state, Payload(why or "", run.overflow or 0, run.lost or 0))
    ns.Mark("tc " .. (state == "done" and "stop" or state) .. " " .. run.id .. " " .. run.test)
    Touch(run)
    ns.Fire("TESTS_CHANGED")
end

-- The current step is done (the player says so): checkpoint, next step.
function TC.StepDone(run)
    local test = TC.TestOf(run)
    if not test or TC.TERMINAL[run.state] or run.state == "interrupted" or run.state == "paused" then
        return false
    end
    local step = test.steps[run.step]
    if not step then
        return false
    end
    TC.Record(run.id, "step_done", Payload(run.step, step.id))
    Checkpoint(run, "step")
    run.step = run.step + 1
    run.pending = 0
    if test.steps[run.step] then
        EnterStep(run, test)
    else
        run.state = "running"   -- observing: the questions of the test, then Finish
        TC.Record(run.id, "observing", Payload(#test.observations))
    end
    Touch(run)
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
-- said ("as expected" / "not as expected" / "unsure").
function TC.Answer(run, index, answer)
    local test = TC.TestOf(run)
    local q = test and test.observations[index]
    if not q then
        return false
    end
    TC.answers[run.id] = TC.answers[run.id] or {}
    TC.answers[run.id][index] = answer
    TC.Record(run.id, "observation", Payload(index, answer, q))
    Touch(run)
    ns.Fire("TESTS_CHANGED")
    return true
end

function TC.FinishRun(run)
    if not TC.Observing(run) then
        return false
    end
    Finish(run, "done", "steps done")
    return true
end

function TC.Pause(run)
    if run.state == "paused" or TC.TERMINAL[run.state] then
        return false
    end
    run.resumeState = run.state
    run.state = "paused"
    TC.Record(run.id, "pause", Payload(run.step))
    Touch(run)
    TC.UpdateCapture()
    ns.Fire("TESTS_CHANGED")
    return true
end

-- Resume a paused, waiting or interrupted run (another run must not be running).
function TC.Resume(run)
    if not (run.state == "paused" or run.state == "interrupted" or run.state:find("^waiting_")) then
        return false, "the run is " .. tostring(run.state)
    end
    local active = TC.Active()
    if active and active ~= run then
        return false, "another run is running: pause it first"
    end
    local test = TC.TestOf(run)
    if not test then
        return false, "the prepared session no longer has this test (version " .. tostring(run.tver) .. ")"
    end
    if run.state == "interrupted" and not test.resumable then
        return false, "this test cannot be resumed: start it again"
    end
    run.state = "running"
    run.why = ""
    TC.Record(run.id, "resume", Payload(run.step, ns.CharKey()))
    Touch(run)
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
    return TC.Record(run.id, "mark", Payload(note or "", run.step))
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

function TC.SaveEvidence()
    local ok, why = TC.CanSave()
    if not ok then
        return false, why
    end
    local run = TC.Active()
    if run then
        run.pending = 1
        TC.Record(run.id, "save_requested", Payload(run.step))
        Touch(run)
    end
    if ReloadUI then
        ReloadUI()
    end
    return true
end

-- -- load: reloads, expiry, acknowledgement ---------------------------------------------

-- What a reload or a logout means for each open run (27 §17.3): expected
-- = checkpoint and the step is done; allowed = checkpoint; not allowed =
-- interrupted. Waiting and paused runs only note it.
local function AfterLoad(now)
    for _, run in ipairs(TC.runs) do
        if not TC.TERMINAL[run.state] then
            run.reloads = (run.reloads or 0) + 1
            local test = TC.TestOf(run)
            local step = test and test.steps[run.step]
            TC.Record(run.id, "session", Payload(ns.CharKey(), tostring(ns.Data:CurrentMarket()),
                ns.VERSION, run.state, run.step))
            if now > (run.deadline or 0) then
                TC.Record(run.id, "reload_seen", Payload(run.step, run.state))
                Finish(run, "expired", "the deadline of the test passed")
            elseif run.state == "running" and step then
                TC.Record(run.id, "reload_seen", Payload(run.step, step.reload, run.pending == 1 and "saved" or "typed"))
                if step.reload == "expected" then
                    Checkpoint(run, "expected_reload")
                    run.step = run.step + 1
                    run.pending = 0
                    if test.steps[run.step] then
                        EnterStep(run, test)
                    else
                        TC.Record(run.id, "observing", Payload(#test.observations))
                    end
                elseif step.reload == "allowed" then
                    Checkpoint(run, "reload")
                    run.pending = 0
                else
                    run.state = "interrupted"
                    run.why = "a reload or logout during a step that does not allow it"
                    TC.Record(run.id, "interrupted", Payload(run.step, run.why))
                    RestoreTrace(run)
                end
                run.dirty = true
            else
                TC.Record(run.id, "reload_seen", Payload(run.step, run.state))
                if run.trace == "set" then   -- not capturing now: put the trace back
                    RestoreTrace(run)
                end
                run.dirty = true
            end
            run.rev = (run.rev or 0) + 1
            run.updated = now
        end
    end
end

-- At load: identities, the receipt, acknowledged records removed, runs read.
function TC.Load(now)
    local tc = DB()
    if not tc then
        return
    end
    now = now or Now()
    local dj = ns.db.dj
    if type(dj) == "table" and type(dj.install) == "string" and dj.install ~= "" then
        TC.install = dj.install        -- one install id with the decision journal
    else
        if type(tc.install) ~= "string" or tc.install == "" then
            tc.install = string.format("%08x", math.random(0, 0x7fffffff)) .. string.format("%x", now % 65536)
        end
        TC.install = tc.install
    end
    TC.session = (ns.Journal and ns.Journal.session)
        or string.format("%x-t-%02x", now, math.random(0, 255))
    TC.seq, TC.rseq, TC.capture, TC.full = 0, 0, nil, false
    TC.catalog = TC.ParseCatalog(ns.Data:App())
    TC.receipt = TC.ReadReceipt(ns.Data:App())
    -- the records the app has stored leave the buffer; nothing else does
    local keep, received = {}, {}
    for _, text in ipairs(tc.tev) do
        local rec = TC.ParseRecord(text)
        if rec and TC.IsAcked(TC.receipt, rec) then
            received[rec.run] = (received[rec.run] or 0) + 1
        else
            keep[#keep + 1] = text
        end
    end
    tc.tev = keep
    TC.received = received
    TC.receivedTotal = 0
    for _, n in pairs(received) do
        TC.receivedTotal = TC.receivedTotal + n
    end
    TC.runs = {}
    TC.badRuns = 0
    for _, text in ipairs(tc.runs) do
        local run = TC.ParseRun(text)
        if run then
            run.raw = text
            TC.runs[#TC.runs + 1] = run
        else
            TC.badRuns = TC.badRuns + 1
            TC.runs[#TC.runs + 1] = { id = "?", test = "?", state = "done", raw = text, broken = true, cps = {} }
        end
    end
    AfterLoad(now)
    TC.PruneRuns()
    SaveRuns()
    TC.full = #tc.tev >= TC.CAP - TC.RESERVE
end

function TC.RunAcked(run)
    return TC.receipt.state == "ok" and TC.receipt.runs[run.id] ~= nil
        and TC.receipt.runs[run.id] >= (run.rev or 0)
end

-- Finished runs the app has at their latest revision may go, oldest first,
-- only to keep MAX_RUNS.
function TC.PruneRuns()
    local over = #TC.runs - TC.MAX_RUNS
    if over <= 0 then
        return
    end
    local out = {}
    for _, run in ipairs(TC.runs) do
        if over > 0 and TC.TERMINAL[run.state] and not run.broken and not run.dirty and TC.RunAcked(run) then
            over = over - 1
        else
            out[#out + 1] = run
        end
    end
    TC.runs = out
end

function TC.RunsFull()
    if #TC.runs < TC.MAX_RUNS then
        return false
    end
    for _, run in ipairs(TC.runs) do
        if TC.TERMINAL[run.state] and not run.broken and not run.dirty and TC.RunAcked(run) then
            return false
        end
    end
    return true
end

-- -- synchronization, as the player sees it (27 §17.6) -----------------------------------

-- Counts of a run's records (or all, runId nil) by state: "memory"
-- (recorded this session, not saved yet), "saved" (saved at an earlier
-- reload or logout, waiting for the app), "received" (acknowledged at this
-- load).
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
    if r.state == "ok" then
        return string.format("App receipt: imported %s, loaded with the app data of %s.",
            r.importedAt and date("%Y-%m-%d %H:%M", r.importedAt) or "?",
            r.generatedAt and date("%Y-%m-%d %H:%M", r.generatedAt) or "?")
    elseif r.state == "other_install" then
        return "App receipt: for another installation of the addon, ignored."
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
        lines[#lines + 1] = string.format("  %s %s: %s, step %d.", run.test, run.id,
            TC.STATE_LABEL[run.state] or run.state, run.step)
    end
    if TC.errors > 0 then
        lines[#lines + 1] = string.format("|cffff6060Test Center errors: %d (last: %s)|r", TC.errors,
            tostring(TC.lastError))
    end
    return lines
end

-- -- wiring -----------------------------------------------------------------------------

local function Guard(fn, ...)
    local ok, err = pcall(fn, ...)
    if not ok then
        TC.errors = TC.errors + 1
        TC.lastError = tostring(err)
    end
end

function TC.Hook()
    if TC.hooked then
        return
    end
    TC.hooked = true
    TC.FAMILIES.ah = ns.Diag.EVENTS
    for family, events in pairs(TC.FAMILIES) do
        for _, ev in ipairs(events) do
            ns.RegisterEvent(ev, function(event, ...)
                if TC.capture then
                    Guard(TC.OnEvent, family, event, ...)
                end
            end)
        end
    end
    if hooksecurefunc and C_AuctionHouse then
        for _, name in ipairs(ns.Diag.CALLS) do
            if type(C_AuctionHouse[name]) == "function" then
                hooksecurefunc(C_AuctionHouse, name, function(...)
                    if TC.capture then
                        Guard(TC.OnCall, name, ...)
                    end
                end)
            end
        end
    end
    ns.On("BUY_TRACE", function(ev, row)
        if TC.capture then
            Guard(TC.OnBuyTrace, ev, row)
        end
    end)
    ns.RegisterEvent("MERCHANT_SHOW", function() TC.merchantOpen = true end)
    ns.RegisterEvent("MERCHANT_CLOSED", function() TC.merchantOpen = false end)
    ns.RegisterEvent("MAIL_SHOW", function() TC.mailOpen = true end)
    ns.RegisterEvent("MAIL_CLOSED", function() TC.mailOpen = false end)
end

ns.On("DB_READY", function()
    Guard(TC.Load)
    Guard(TC.Hook)
    Guard(TC.UpdateCapture)
    ns.Fire("TESTS_CHANGED")
end)
