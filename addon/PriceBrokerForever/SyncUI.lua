-- Price Broker Forever: Sync & health (10G.2-D, docs/audit/27 §17.6 UX-21,
-- report docs/audit/33).
--
-- Where the player's records are between the game and the app, said only
-- as far as the game can know it:
--   1 Recorded - not saved yet       records of this session (the game saves
--                                    them at the next reload or logout)
--   2-3 Saved - waiting for the app  records of an earlier session that the
--                                    app's data does not cover yet (the game
--                                    cannot tell "written" from "waiting")
--   7 Received by the app            acknowledged by the receipt loaded now
-- and, from the optional `sync` field the app writes next to the receipt
-- (synchealth.py), what the app had imported (4), checked (5) and put in a
-- receipt (6) when it wrote this data. The `sync` field acknowledges
-- nothing: only the receipt (TestCenter.lua) lets a record leave, and that
-- contract is unchanged. Nothing here posts, buys, changes a price or a
-- setting, or removes a record.
--
-- For other modules (Diagnostics, DiagUI.lua):
--   ns.Sync.Issues()  -> { { id, severity = "error"|"warning"|"info", what, why,
--                           affects = { "trading"|"testing"|"evidence", ... },
--                           action, checkedAt }, ... }
--   ns.Sync.Summary() -> { state = "ok"|"waiting"|"attention"|"blocked"|"unknown", line,
--                           appDataAt, receiptAt, next }
--   ns.Sync.NextAction() -> the action of the most severe issue
--   ns.Sync.Stages()  -> the seven stages { n, name, kind = "observed"|"inferred"|
--                           "unknown"|"unavailable", text }
--   ns.Sync.Show()    opens this section of the Auction Forever window
local _, ns = ...

local Sync = { LAYOUT = 1, data = { state = "absent", installs = {}, scanner = {}, journal = {} } }
ns.Sync = Sync

Sync.SLACK = 60          -- seconds: a file written within a minute of a save may predate it
-- Status marks of the design system (Style.lua): a word and an ASCII mark
-- with the colour, never colour alone.
Sync.STATE_STYLE = { ok = { "ok", "Up to date" }, waiting = { "pending", "Waiting" },
                     attention = { "warning", "Attention" }, blocked = { "error", "Blocked" },
                     unknown = { "unknown", "Unknown" } }
Sync.SEVERITY_STYLE = { error = { "error", "Error" }, warning = { "warning", "Attention" }, info = { "info", "Info" } }

local function StatusText(kind, word)
    if ns.Style and ns.Style.StatusText then
        return ns.Style.StatusText(kind, word)
    end
    return "[" .. tostring(word) .. "]"
end

function Sync.Mark(state)
    local st = Sync.STATE_STYLE[state] or Sync.STATE_STYLE.unknown
    return StatusText(st[1], st[2])
end

function Sync.SeverityMark(severity)
    local st = Sync.SEVERITY_STYLE[severity] or Sync.SEVERITY_STYLE.info
    return StatusText(st[1], st[2])
end

local function Now()
    return time()
end

local function When(t)
    return t and t > 0 and date("%Y-%m-%d %H:%M", t) or "?"
end

-- "2.11.0" -> comparable numbers; nil when not a version.
local function Version(v)
    v = tostring(v or "")
    if not v:match("^%d+[%.%d]*$") then
        return nil
    end
    local out = {}
    for n in v:gmatch("%d+") do
        out[#out + 1] = tonumber(n)
    end
    return out
end

function Sync.Older(a, b)
    local x, y = Version(a), Version(b)
    if not (x and y) then
        return nil
    end
    for i = 1, math.max(#x, #y) do
        local p, q = x[i] or 0, y[i] or 0
        if p ~= q then
            return p < q
        end
    end
    return false
end

local function IsNum(v)
    return type(v) == "number" and v == v and v >= 0
end

-- -- the sync field (strict) -------------------------------------------------------------

-- The app's `sync` field, checked: state "absent" (an older app), "newer"
-- (a layout this addon does not know), "malformed" (anything not as the
-- app writes it, or written for another data generation) or "ok". An
-- install entry that is not as expected is dropped and named.
function Sync.Read(value, app)
    local out = { state = "absent", installs = {}, scanner = {}, journal = {}, rejected = {} }
    if value == nil then
        return out
    end
    if type(value) ~= "table" or not IsNum(value.v) then
        out.state, out.why = "malformed", "not a table with a layout"
        return out
    end
    if value.v > Sync.LAYOUT then
        out.state, out.why = "newer", "layout " .. value.v
        return out
    end
    if value.v ~= Sync.LAYOUT then
        out.state, out.why = "malformed", "layout " .. tostring(value.v)
        return out
    end
    if not (app and IsNum(value.gen) and value.gen == app.generatedAt) then
        out.state, out.why = "malformed", "written for another data generation"
        return out
    end
    local c, lim = value.compat, value.limits
    if type(c) ~= "table" or type(c.addonMin) ~= "string" or not IsNum(c.tcLayout) or not IsNum(c.receipt)
            or type(lim) ~= "table" or type(value.installs) ~= "table" then
        out.state, out.why = "malformed", "compat, limits or installs missing"
        return out
    end
    out.state, out.gen, out.app = "ok", value.gen, tostring(value.app or "?")
    out.compat = { addonMin = c.addonMin, tcLayout = c.tcLayout, receipt = c.receipt }
    out.limits = { dataOldHours = IsNum(lim.dataOldHours) and lim.dataOldHours or 24,
                   bufferWarn = IsNum(lim.bufferWarn) and lim.bufferWarn or 0.75 }
    for inst, e in pairs(value.installs) do
        local ok = type(inst) == "string" and inst:match("^%w+$") and type(e) == "table"
            and IsNum(e.importedAt) and IsNum(e.fileAt) and type(e.seen) == "table" and type(e.runs) == "table"
        local entry = ok and { importedAt = e.importedAt, fileAt = e.fileAt, fileSha = tostring(e.fileSha or ""),
                               seen = {}, runs = {} }
        if entry then
            for session, top in pairs(e.seen) do
                if type(session) == "string" and session:match("^[%w%-]+$") and IsNum(top) then
                    entry.seen[session] = top
                else
                    entry = nil
                    break
                end
            end
        end
        if entry then
            for run, text in pairs(e.runs) do
                -- "rev:ok" or "rev:pN", then "vM" when M records had values cut
                -- or unsupported (review P1-109)
                local rev, check, cut
                if type(text) == "string" then
                    rev, check = text:match("^(%d+):(%w+)$")
                end
                if check then
                    local head, m = check:match("^(%w-)v(%d+)$")
                    check, cut = head or check, tonumber(m or "0")
                end
                if type(run) == "string" and rev and (check == "ok" or check:match("^p%d+$")) then
                    entry.runs[run] = { rev = tonumber(rev), ok = check == "ok",
                                        problems = tonumber(check:match("^p(%d+)$") or "0"), cut = cut }
                else
                    entry = nil
                    break
                end
            end
        end
        if entry then
            out.installs[inst] = entry
        else
            out.rejected[#out.rejected + 1] = tostring(inst)
        end
    end
    table.sort(out.rejected)
    for house, sc in pairs(type(value.scanner) == "table" and value.scanner or {}) do
        if type(house) == "string" and type(sc) == "table" and IsNum(sc.scanAt) and IsNum(sc.importedAt) then
            out.scanner[house] = { scanAt = sc.scanAt, status = tostring(sc.status or "unknown"),
                                   count = IsNum(sc.count) and sc.count or 0, stored = IsNum(sc.stored) and sc.stored or 0,
                                   importedAt = sc.importedAt }
        end
    end
    for inst, at in pairs(type(value.journal) == "table" and value.journal or {}) do
        if type(inst) == "string" and IsNum(at) then
            out.journal[inst] = at
        end
    end
    return out
end

-- -- where the records are ---------------------------------------------------------------

-- The test evidence records still in the game, by state. A record of an
-- earlier session was saved at the latest when the next session began (the
-- first record of the next session: TestCenter writes one at every load).
-- Classes: memory (this session), waiting (saved; the app's data does not
-- cover it), imported_not_acked (the app stored that position but its
-- receipt did not acknowledge this content: kept), missing (the app's
-- newest import came from a file written after this save and did not hold
-- it: perhaps another account's file).
function Sync.Records()
    local tc = ns.db and ns.db.tc
    local TC = ns.TestCenter
    local c = { memory = 0, memoryRun = 0, waiting = 0, imported_not_acked = 0, missing = 0, total = 0,
                received = TC and TC.receivedTotal or 0, mismatch = TC and TC.mismatch or 0,
                oldestWaiting = nil, savedBy = {} }
    if not (tc and type(tc.tev) == "table" and TC) then
        return c
    end
    local recs, first = {}, {}
    for _, text in ipairs(tc.tev) do
        local rec = TC.ParseRecord(text)
        if rec then
            recs[#recs + 1] = rec
            if not first[rec.session] or rec.at < first[rec.session] then
                first[rec.session] = rec.at
            end
        end
    end
    local order = {}
    for session, at in pairs(first) do
        order[#order + 1] = { session = session, at = at }
    end
    table.sort(order, function(a, b)
        if a.at ~= b.at then
            return a.at < b.at
        end
        return a.session < b.session
    end)
    for i, s in ipairs(order) do
        local nextOne = order[i + 1]
        c.savedBy[s.session] = nextOne and nextOne.at or Sync.loadedAt
    end
    for _, rec in ipairs(recs) do
        c.total = c.total + 1
        if rec.session == TC.session then
            c.memory = c.memory + 1
            if rec.run ~= "" then
                c.memoryRun = c.memoryRun + 1   -- a run's evidence (not only this load's own note)
            end
        else
            local e = Sync.data.state == "ok" and Sync.data.installs[rec.install]
            local savedBy = c.savedBy[rec.session] or Sync.loadedAt or 0
            local fileAt = e and (e.fileAt > 0 and e.fileAt or e.importedAt) or 0
            if e and e.seen[rec.session] and rec.seq <= e.seen[rec.session] then
                c.imported_not_acked = c.imported_not_acked + 1
            elseif e and fileAt >= savedBy + Sync.SLACK then
                c.missing = c.missing + 1
            else
                c.waiting = c.waiting + 1
                if not c.oldestWaiting or savedBy < c.oldestWaiting then
                    c.oldestWaiting = savedBy
                end
            end
        end
    end
    return c
end

-- One run as the app knew it when it wrote this data.
function Sync.RunLine(run)
    local e = Sync.data.state == "ok" and Sync.data.installs[ns.TestCenter.install]
    local a = e and e.runs[run.id]
    local TC = ns.TestCenter
    if TC.RunAcked and TC.RunAcked(run) then
        return "receipt loaded for this revision"
    elseif not a then
        return Sync.data.state == "ok" and "not imported by the app yet" or "app state unknown"
    elseif a.rev < (run.rev or 0) then
        return string.format("changed since the app's import (app has revision %d)", a.rev)
    end
    return string.format("imported (revision %d), %s%s", a.rev,
        a.ok and "no problem detected" or string.format("%d problem(s) found", a.problems),
        (a.cut or 0) > 0 and string.format(", %d record(s) with values cut or unsupported", a.cut) or "")
end

-- -- issues -----------------------------------------------------------------------------

local function Issue(list, id, severity, what, why, affects, action)
    list[#list + 1] = { id = id, severity = severity, what = what, why = why, affects = affects,
                        action = action, checkedAt = Now() }
end

function Sync.Issues()
    local list = {}
    local app = ns.Data:App()
    local s = Sync.data
    local TC = ns.TestCenter
    local now = Now()
    if not app then
        Issue(list, "no_app_data", "error", "No data from the Auction Forever app",
            "without it there are no prices and no receipt", { "trading", "testing", "evidence" },
            "In the app: Settings > Price Broker Forever, send the prices; then /reload.")
        return list
    end
    if s.state == "absent" then
        Issue(list, "sync_absent", "info", "The app's data has no sync details",
            "an app older than this addon, or the data was written before the app was updated",
            { "testing" }, "Update the app; the details come with its next price update.")
    elseif s.state == "newer" then
        Issue(list, "sync_newer", "warning", "The app's sync details are newer than this addon",
            "this addon does not read them", { "testing" }, "Update Price Broker (the app's sidebar button).")
    elseif s.state == "malformed" then
        Issue(list, "sync_malformed", "warning", "The app's sync details could not be read",
            tostring(s.why), { "testing" }, "Nothing is removed because of it. Update the app and Price Broker together.")
    end
    if s.state == "ok" then
        if Sync.Older(ns.VERSION, s.compat.addonMin) then
            Issue(list, "version_old", "error", "Price Broker " .. tostring(ns.VERSION) .. " is older than the app needs ("
                .. s.compat.addonMin .. ")", "the app may not read what this addon records",
                { "testing", "evidence" }, "Update Price Broker (the app's sidebar button), then /reload.")
        end
        if TC and (s.compat.tcLayout ~= TC.LAYOUT or s.compat.receipt ~= TC.RECEIPT_LAYOUT) then
            Issue(list, "layout", "error", "The app and this addon use different evidence formats",
                string.format("app: runs %d, receipt %d; addon: runs %d, receipt %d", s.compat.tcLayout,
                    s.compat.receipt, TC.LAYOUT, TC.RECEIPT_LAYOUT), { "testing", "evidence" },
                "Update the app and Price Broker together. Nothing is removed until they match.")
        end
        if #s.rejected > 0 then
            Issue(list, "sync_install_rejected", "warning", "Some of the app's sync details could not be read",
                "installations " .. table.concat(s.rejected, ", "), { "testing" }, "Update the app and Price Broker together.")
        end
    end
    -- report 45 F9 (PR A0): the age of the market scan the prices were
    -- computed from, not when the file was written; a file of an older app
    -- (no scan times) falls back to when it was written, and says so
    local age, kind = ns.Data:MarketAge(nil, now)
    local oldHours = s.state == "ok" and s.limits.dataOldHours or 24
    if age == nil then
        Issue(list, "data_old", "warning", "The age of the app's prices for this market is unknown",
            "prices and the receipt are only as new as the scan they were computed from", { "trading", "testing" },
            "Start the app and let it compute the statistics again (or send the prices), then /reload.")
    elseif age > oldHours * 3600 then
        Issue(list, "data_old", "warning", kind == "file"
                and ("The app data you loaded was exported " .. ns.FormatAge(age) .. " ago (an older app: scan time not known)")
                or ("The app's prices are " .. ns.FormatAge(age) .. " old (market scan)"),
            "prices and the receipt are only as new as the scan they were computed from", { "trading", "testing" },
            "Start the app and let it download (or send the prices), then /reload.")
    end
    local market = ns.Data:CurrentMarket()
    if market and app.markets and not app.markets[market] then
        Issue(list, "market_missing", "warning", "The app has no prices for this character's market ("
            .. ns.Data.MarketName(market) .. ")", "the app data covers other markets only", { "trading" },
            "Check the market in the Sell tab's settings, or let the app download this auction house.")
    end
    if TC then
        if TC.receipt and TC.receipt.state == "malformed" then
            Issue(list, "receipt_unreadable", "error", "The app's receipt could not be read",
                "a receipt that cannot be read acknowledges nothing", { "testing", "evidence" },
                "Nothing is removed. Update the app and Price Broker together.")
        end
        if TC.full then
            Issue(list, "buffer_full", "error", "The test evidence buffer is full: detail capture stopped",
                string.format("%d records wait for the app", TC.Waiting()), { "testing", "evidence" },
                "Press Save evidence (Reload UI) once so these records are saved. Reload again only after the app has"
                .. " published a new receipt (its next price update; the app's Sync & health page shows when).")
        elseif s.state == "ok" and TC.Waiting() >= s.limits.bufferWarn * TC.CAP then
            Issue(list, "buffer_filling", "warning", string.format("The test evidence buffer is %d%% full",
                math.floor(100 * TC.Waiting() / TC.CAP)), "when it is full, detail capture stops",
                { "testing", "evidence" }, "Nothing to do now. Reload only after the app has published a new receipt"
                .. " (its next price update; the app's Sync & health page shows when).")
        end
        local r = Sync.Records()
        if r.missing > 0 then
            Issue(list, "records_missing", "warning", string.format(
                "%d saved record(s) are not in the app's newest import", r.missing),
                "the app imported a file written after they were saved (another account's file, or the file was replaced)",
                { "evidence" }, "Open Sync & health in the app: it shows which file it imported. The records stay here.")
        end
        if r.imported_not_acked + r.mismatch > 0 then
            Issue(list, "records_differ", "warning", string.format(
                "%d record(s) differ from what the app stored", math.max(r.imported_not_acked, r.mismatch)),
                "same identity, other content: kept, never removed", { "evidence" },
                "Nothing to do in the game; the app shows them as conflicts.")
        end
        if r.waiting > 0 then
            local after = s.state == "ok" and r.oldestWaiting and (app.generatedAt or 0) > r.oldestWaiting + Sync.SLACK
            Issue(list, "records_waiting", "info", string.format("%d saved record(s) wait for the app", r.waiting),
                after and "the app wrote this data after you saved them, before it imported them"
                or "the app data you loaded was written before they were saved", { "testing", "evidence" },
                "Nothing to do in the game now. The app imports your saved file within about 5 minutes and publishes a"
                .. " receipt with its next price update; reload only after that (the app's Sync & health page shows"
                .. " when). A reload before that does not help.")
        end
    end
    -- no reload advice while a reload is not safe (review P1-109): the shared
    -- check of the Test Center (PR 135: a step that forbids it, a post waiting
    -- for the game's dialog, a purchase without an answer); without it, the
    -- Test Center's own save rule
    local check = TC and (TC.ReloadCheck or TC.CanSave)
    if check then
        local called, ok, why = pcall(check)
        if not called or not ok then
            why = called and why or "the reload check failed"
            for _, i in ipairs(list) do
                if i.action:lower():find("reload", 1, true) then
                    i.action = i.action .. " Not now: " .. tostring(why or "a reload is not safe") .. "."
                    i.reloadBlocked = tostring(why or "")
                end
            end
        end
    end
    local order = { error = 1, warning = 2, info = 3 }
    table.sort(list, function(a, b)
        if order[a.severity] ~= order[b.severity] then
            return order[a.severity] < order[b.severity]
        end
        return a.id < b.id
    end)
    return list
end

function Sync.Summary()
    local app = ns.Data:App()
    local TC = ns.TestCenter
    local e = TC and TC.receipt and TC.receipt.state == "ok" and TC.receipt.installs[TC.install]
    local out = { state = "ok", appDataAt = app and app.generatedAt or nil, receiptAt = e and e.importedAt or nil }
    local worst
    for _, i in ipairs(Sync.Issues()) do   -- sorted: errors first
        if i.severity ~= "info" then
            worst = worst or i
        end
    end
    local r = Sync.Records()
    out.next = Sync.NextAction()
    if worst then
        out.state, out.line = worst.severity == "error" and "blocked" or "attention", worst.what .. "."
    elseif Sync.data.state ~= "ok" then
        out.state = "unknown"
        out.line = "Sync details from the app are not available (" .. Sync.data.state .. ")."
    elseif r.memoryRun + r.waiting > 0 then
        out.state = "waiting"
        out.line = string.format("%d run record(s) not saved yet, %d saved and waiting for the app.", r.memoryRun,
            r.waiting)
    else
        out.line = "Nothing waiting for the app as of this load (no problem detected is not proof that every record arrived)."
    end
    return out
end

-- The one thing to do next: the action of the most severe issue, or nothing.
function Sync.NextAction()
    local first = Sync.Issues()[1]   -- sorted: errors, warnings, info
    return first and first.action or "Nothing to do now."
end

-- The seven stages of UX-21 as this load can know them. kind says how:
-- observed (seen by the game, or reported by the app in this Data.lua with
-- the time the app saw it), inferred, unknown (the app's details are absent
-- or unreadable) or unavailable (only the app can see it). Nothing here is
-- live: the app's part is as of the Data.lua loaded now.
Sync.STAGES = { "Recorded in game memory", "Saved to disk", "Waiting for import", "Imported by the app",
                "Integrity checks performed", "Receipt published", "Receipt loaded by the addon" }

function Sync.Stages()
    local TC = ns.TestCenter
    local app = ns.Data:App()
    local s = Sync.data
    local r = Sync.Records()
    local e = s.state == "ok" and TC and s.installs[TC.install]
    local receipt = TC and TC.receipt and TC.receipt.state == "ok" and TC.receipt.installs[TC.install]
    local out = {}
    local function Add(kind, text)
        out[#out + 1] = { n = #out + 1, name = Sync.STAGES[#out + 1], kind = kind, text = text }
    end
    Add("observed", string.format("%d record(s) of this session", r.memory))
    Add("inferred", string.format("%d record(s) of earlier sessions are presumed saved (the game saves at a reload or"
        .. " logout; the addon cannot read its own file)", r.total - r.memory))
    Add("unavailable", r.waiting > 0 and string.format("only the app sees its file; %d saved record(s) are not in the"
        .. " app data loaded now", r.waiting) or "only the app sees its file (its Sync & health page)")
    if e then
        Add("observed", "the app reported its newest import of your file at " .. When(e.importedAt)
            .. " (file written " .. When(e.fileAt) .. ")")
    elseif s.state == "ok" then
        Add("observed", "the app reported no import of this installation's evidence")
    else
        Add("unknown", "the app's sync details are " .. s.state)
    end
    if e then
        local ok, bad, cut = 0, 0, 0
        for _, a in pairs(e.runs) do
            if a.ok then ok = ok + 1 else bad = bad + 1 end
            if (a.cut or 0) > 0 then cut = cut + 1 end
        end
        Add("observed", string.format("%d run(s) with no problem detected, %d with problems, %d with values cut or"
            .. " unsupported; integrity checks are not test acceptance", ok, bad, cut))
    else
        Add(s.state == "ok" and "observed" or "unknown", s.state == "ok" and "no run checked by the app"
            or "the app's sync details are " .. s.state)
    end
    if receipt then
        Add("observed", "in the app data written " .. When(app and app.generatedAt))
    elseif app then
        Add("observed", "the app data loaded now has no receipt for this installation")
    else
        Add("unknown", "no app data loaded")
    end
    if receipt then
        Add("observed", "at this load (" .. When(Sync.loadedAt) .. "); a newer receipt is seen only after the next"
            .. " price update and a reload")
    else
        Add(app and "observed" or "unknown", "no receipt for this installation loaded")
    end
    return out
end

Sync.KIND_WORD = { observed = "observed", inferred = "inferred", unknown = "unknown", unavailable = "not visible in game" }

-- -- the section --------------------------------------------------------------------------

function Sync.Lines()
    local lines = {}
    local app = ns.Data:App()
    local s = Sync.data
    local TC = ns.TestCenter
    local sum = Sync.Summary()
    lines[#lines + 1] = Sync.Mark(sum.state) .. " " .. sum.line
    lines[#lines + 1] = "|cffffd200Next:|r " .. sum.next
    lines[#lines + 1] = "|cff9a917eAs of this load, not real time: the game saves at a reload or logout, the app"
        .. " imports within about 5 minutes and publishes a receipt with its next price update; a reload helps only"
        .. " after that.|r"
    lines[#lines + 1] = " "
    lines[#lines + 1] = "|cffffd200The seven stages|r"
    for _, st in ipairs(Sync.Stages()) do
        lines[#lines + 1] = string.format("%d %s: [%s] %s.", st.n, st.name, Sync.KIND_WORD[st.kind], st.text)
    end
    lines[#lines + 1] = " "
    lines[#lines + 1] = "|cffffd200Where your records are|r"
    local r = Sync.Records()
    lines[#lines + 1] = string.format("Test evidence: %d recorded - not saved yet (%d of runs); %d saved - waiting for"
        .. " the app; %d differ from what the app stored; %d received by the app at this load.", r.memory, r.memoryRun,
        r.waiting,
        math.max(r.imported_not_acked, r.mismatch), r.received)
    if r.missing > 0 then
        lines[#lines + 1] = string.format("|cffffa040%d saved record(s) are not in the app's newest import.|r", r.missing)
    end
    if TC then
        local open = TC.OpenRuns()
        lines[#lines + 1] = string.format("Test runs: %d kept, %d open.", #TC.runs, #open)
        for _, run in ipairs(TC.runs) do
            if not run.broken then
                lines[#lines + 1] = string.format("  %s %s (revision %d): %s.", run.test, run.id, run.rev or 0,
                    Sync.RunLine(run))
            end
        end
    end
    if ns.Journal then
        local at = TC and s.journal[TC.install]
        lines[#lines + 1] = string.format("Decision journal: %d record(s) waiting for the app%s.", ns.Journal.unacked or 0,
            at and (", app's last import " .. When(at)) or "")
    end
    lines[#lines + 1] = " "
    lines[#lines + 1] = "|cffffd200What the app said|r"
    if app then
        lines[#lines + 1] = string.format("App data written %s (%s ago)%s.", When(app.generatedAt),
            ns.FormatAge(Now() - (app.generatedAt or 0)), s.state == "ok" and (", app " .. s.app) or "")
    end
    local e = s.state == "ok" and TC and s.installs[TC.install]
    if e then
        lines[#lines + 1] = string.format("Its newest import of your saved file: %s (file written %s).",
            When(e.importedAt), When(e.fileAt))
    elseif s.state == "ok" then
        lines[#lines + 1] = "It had not imported test evidence of this installation of the addon."
    else
        lines[#lines + 1] = "Sync details: " .. s.state .. "."
    end
    if TC then
        lines[#lines + 1] = TC.ReceiptLine()
    end
    for house, sc in pairs(s.scanner) do
        lines[#lines + 1] = string.format("Scanner %s: newest scan the app imported %s, %s, %d auction(s); imported %s.",
            house, When(sc.scanAt), sc.status, sc.count, When(sc.importedAt))
    end
    lines[#lines + 1] = " "
    lines[#lines + 1] = "|cffffd200Versions|r"
    lines[#lines + 1] = string.format("Price Broker %s, evidence layout %d, receipt layout %d%s.", tostring(ns.VERSION),
        TC and TC.LAYOUT or 0, TC and TC.RECEIPT_LAYOUT or 0,
        s.state == "ok" and string.format("; the app needs Price Broker %s or newer", s.compat.addonMin) or "")
    lines[#lines + 1] = " "
    lines[#lines + 1] = "|cffffd200Issues and what to do|r"
    local issues = Sync.Issues()
    if #issues == 0 then
        lines[#lines + 1] = "No problem detected (this is not proof that every record arrived)."
    end
    for _, i in ipairs(issues) do
        lines[#lines + 1] = string.format("%s %s. |cff9a917eWhy: %s. Affects: %s.|r Do: %s",
            Sync.SeverityMark(i.severity), i.what, i.why, table.concat(i.affects, ", "), i.action)
    end
    return lines
end

function Sync.Show()
    if ns.AF then
        ns.AF.Show("sync")
    end
end

function Sync.Load(app)
    local ok, data = pcall(Sync.Read, app and app.sync, app)
    Sync.data = ok and data or { state = "malformed", why = tostring(data), installs = {}, scanner = {}, journal = {},
                                 rejected = {} }
end

if ns.DataExt then
    ns.DataExt.On("sync", function(_, app)
        Sync.loadedAt = Now()
        Sync.Load(app)
    end)
end

if ns.AF then
    local AF = ns.AF
    AF.RegisterSection("sync", "Sync & health", 20, function(page)
        page.text = AF.TextPage(page)
    end, function(page)
        page.text:SetLines(Sync.Lines())
    end)
    -- the coordinated shell extension points (report 31 §2): one Overview
    -- line and the /af sync word; AFWindow.lua is not edited
    if AF.AddOverviewLines then
        AF.AddOverviewLines("sync", function()
            local sum = Sync.Summary()
            return { " ", Sync.Mark(sum.state) .. " |cffffd200Sync & health|r " .. sum.line,
                     "  Next: " .. sum.next .. " (details: /af sync)" }
        end)
    end
    if AF.RegisterCommand then
        AF.RegisterCommand("sync", function() AF.Show("sync") end, "/af sync (synchronization and system health)")
    end
end
