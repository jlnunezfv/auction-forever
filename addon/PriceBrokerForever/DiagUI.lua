-- Price Broker Forever: the Diagnostics page of the Auction Forever window
-- (10G.2-E, docs/audit/34; mockups docs/audit/ux/e/ E3-E7).
--
-- Problems first: each issue says what happened, why it matters, what it
-- affects (trading, testing, evidence), what to do and when it was checked.
-- Then status that only reads, then the controls that change something,
-- kept apart. Everything that decides an issue only READS; the controls
-- call the same functions as the slash commands (/pbf trace, /pbf journal,
-- /pbf buy), nothing else. No control posts, buys, bids or cancels.
local _, ns = ...

local DiagUI = { providers = {} }
ns.DiagUI = DiagUI

-- Severity, worst first, drawn with the design system's status marks
-- (ns.Style, report 31 §3.4): a colour, a word and an ASCII mark, never
-- colour alone.
DiagUI.SEVERITY = {
    critical = { rank = 1, style = "error", word = "Critical" },
    warning = { rank = 2, style = "warning", word = "Attention" },
    pending = { rank = 3, style = "pending", word = "Pending" },
    unknown = { rank = 4, style = "unknown", word = "Not available" },
    info = { rank = 5, style = "info", word = "Info" },
}

-- "[X] Critical" etc. in the status colour.
function DiagUI.SeverityText(severity)
    local sev = DiagUI.SEVERITY[severity] or DiagUI.SEVERITY.info
    if ns.Style and ns.Style.StatusText then
        return ns.Style.StatusText(sev.style, sev.word)
    end
    return sev.word
end

-- Thresholds of the checks (diagnostic only: they change no behaviour).
DiagUI.STALE_SECONDS = 86400          -- the Sell tab's own "stale" (UI.lua)
DiagUI.POST_WAIT_SECONDS = 60         -- a post waiting this long for the game's dialog
DiagUI.JOURNAL_NEAR_FULL = 0.8        -- of Journal.CAP waiting for the app
DiagUI.CONSTANT_LIMIT = 150000        -- project limit per saved file (report 30)
DiagUI.CONSTANT_WARN = 100000
DiagUI.CONSTANT_CRITICAL = 135000

-- provider(now) -> list of issues; registered in order. An issue:
-- { id, severity, what, why, affects = { "trading" | "testing" | "evidence" },
--   action = { text, kind = "control" | "info", run = fn } | nil,
--   checkedAt = unix seconds, at = when it started (optional) }
function DiagUI.Register(id, fn)
    DiagUI.providers[#DiagUI.providers + 1] = { id = id, fn = fn }
end

local function Issue(t, now)
    t.checkedAt = t.checkedAt or now
    t.affects = t.affects or {}
    return t
end

-- -- providers -------------------------------------------------------------------------

DiagUI.Register("appdata", function(now)
    local out = {}
    local problem = ns.Data:Problem()
    local app = ns.Data:App()
    if problem then
        out[#out + 1] = Issue({ id = "appdata.problem", severity = "critical", affects = { "trading" },
            what = app and "The app's price file is newer than this addon." or "No app prices: the data file is missing or could not be read.",
            why = "The Sell tab cannot suggest a price and Buy has no list. Nothing is posted or bought by itself.",
            action = { kind = "info", text = problem } }, now)
    elseif app then   -- PR A0: the age of the current market's newest scan
        local age, kind, at = ns.Data:MarketAge(nil, now)
        if ns.Data.AgeStale(age, DiagUI.STALE_SECONDS) then
            out[#out + 1] = Issue({ id = "appdata.stale", severity = "warning", affects = { "trading" },
                what = "The app's prices are " .. ns.Data.AgeWords(age, kind) .. ".",
                why = kind == "unknown" and "The app did not say which auction scan they come from: they may be far from today's auctions."
                    or "Markets move; prices this old may be far from today's auctions.",
                action = { kind = "info", text = "Let the app download and export, then reload." },
                at = at or app.generatedAt }, now)
        end
    end
    return out
end)

DiagUI.Register("purchase", function(now)
    local open = ns.Buy and ns.Buy.OpenPurchase()
    if not open then
        return {}
    end
    local inflight = ns.Buy.inflight
    if inflight and inflight.state == "buying" then
        return { Issue({ id = "purchase.inflight", severity = "pending", affects = { "trading" },
            what = string.format("A purchase is waiting for the game's answer: %d x %s.", open.quantity or 0,
                tostring(open.name)),
            why = "Buy is off until the game answers (usually seconds).", at = open.at }, now) }
    end
    local before = not inflight
    return { Issue({ id = "purchase.unknown", severity = "critical", affects = { "trading", "evidence" },
        what = string.format("A purchase has no known outcome: %d x %s for %s.", open.quantity or 0,
            tostring(open.name), ns.MoneyText(open.total or 0)),
        why = (before and "It was opened before a reload, so the game's answer was not seen. "
            or ("The game did not answer (" .. tostring(open.unknown or "unknown") .. "). "))
            .. "Buy stays off and its units stay counted until you say what happened.",
        action = { kind = "control", text = "Check your bags and mail, then resolve it.", control = "resolve" },
        at = open.at, before = before }, now) }
end)

DiagUI.Register("post", function(now)
    local post = ns.Post and ns.Post.pending
    if post and now - (post.at or now) > DiagUI.POST_WAIT_SECONDS then
        return { Issue({ id = "post.waiting", severity = "warning", affects = { "trading", "evidence" },
            what = string.format("A post has waited %s for the game: %d x %s.", ns.FormatAge(now - post.at),
                post.quantity or 0, post.item and tostring(post.item.name) or "?"),
            why = "The game normally answers in a second or two; the journal may record this post as unknown.",
            action = { kind = "info", text = "Look at the auction house's own messages; open My auctions to check." },
            at = post.at }, now) }
    end
    return {}
end)

DiagUI.Register("journal", function(now)
    local J = ns.Journal
    if not J then
        return {}
    end
    local out = {}
    local dj = ns.db and ns.db.dj or {}
    if not J.CaptureOn() then
        out[#out + 1] = Issue({ id = "journal.off", severity = "warning", affects = { "evidence", "testing" },
            what = "The decision journal is off: new posts are not recorded.",
            why = "The app cannot check its advice for posts made while it is off.",
            action = { kind = "control", text = "Turn it back on.", control = "journal" } }, now)
    end
    if #(dj.overflow or {}) > 0 then
        out[#out + 1] = Issue({ id = "journal.overflow", severity = "critical", affects = { "evidence" },
            what = string.format("The journal lost records: %d overflow line(s).", #dj.overflow),
            why = "Each line says how many records could not be written and why; the app reads them.",
            action = { kind = "control", text = "Save and send to the app so it can make room.", control = "reload" } }, now)
    end
    local waiting = J.unacked or 0
    if waiting > 0 then
        local near = waiting >= (J.CAP or 2000) * DiagUI.JOURNAL_NEAR_FULL
        out[#out + 1] = Issue({ id = "journal.waiting", severity = near and "warning" or "info",
            affects = { "evidence" },
            what = string.format("%d journal record(s) are waiting for the app.", waiting),
            why = "The game writes them to disk only at a reload or logout; until then a crash would lose them.",
            action = { kind = "control", text = "Save and send to the app (reload).", control = "reload" } }, now)
    end
    if (J.errors or 0) > 0 then
        out[#out + 1] = Issue({ id = "journal.errors", severity = "warning", affects = { "evidence" },
            what = string.format("The journal had %d error(s) this session.", J.errors),
            why = "Records may be missing; posting was never blocked.",
            action = { kind = "info", text = "Last: " .. tostring(J.lastError or "?") } }, now)
    end
    return out
end)

DiagUI.Register("tests", function(now)
    local TC = ns.TestCenter
    local out = {}
    if TC and TC.full then
        out[#out + 1] = Issue({ id = "tests.full", severity = "critical", affects = { "evidence", "testing" },
            what = string.format("The test evidence buffer is full (%d of %d): capture of new detail stopped.",
                TC.Waiting(), TC.CAP),
            why = "Nothing is deleted, but runs capturing now are marked incomplete until the records are acknowledged.",
            action = { kind = "control", text = "Save and send to the app (reload), wait for the import, reload again.",
                       control = "reload" } }, now)
    end
    local active = TC and TC.Active and TC.Active()
    if ns.Diag.On() and not active then
        out[#out + 1] = Issue({ id = "trace.left_on", severity = "warning", affects = { "testing" },
            what = "The event trace is on, and no test step needs it.",
            why = "It fills its 300 rows in minutes and drops the oldest; it is meant for a test step or a bug hunt.",
            action = { kind = "control", text = "Turn it off.", control = "trace" } }, now)
    end
    return out
end)

DiagUI.Register("tsm", function(now)
    -- Only when TradeSkillMaster itself is loaded: without TSM there is
    -- nothing to feed, so nothing to warn about.
    if ns.settings and ns.settings.tsmPrices ~= false and OEMarketInfo == nil and TSM_API ~= nil then
        return { Issue({ id = "tsm.bridge", severity = "warning", affects = { "trading" },
            what = "TSM prices are on, but the bridge addon OribosExchange is not loaded.",
            why = "TradeSkillMaster cannot see the app's prices.",
            action = { kind = "info", text = "Install or enable OribosExchange (the app's Settings), or turn TSM prices off in Advanced settings." } }, now) }
    end
    return {}
end)

DiagUI.Register("window", function(now)
    local n = (ns.AF and ns.AF.errors or 0) + (ns.DataExt and ns.DataExt.errors or 0)
    if n > 0 then
        return { Issue({ id = "window.errors", severity = "warning", affects = { "testing" },
            what = string.format("%d error(s) in the Auction Forever window or its data readers.", n),
            why = "A page or an optional field of the app's file could not be shown.",
            action = { kind = "info", text = tostring((ns.AF and ns.AF.lastError) or (ns.DataExt and ns.DataExt.lastError) or "") } }, now) }
    end
    return {}
end)

DiagUI.Register("storage", function(now)
    local est = DiagUI.storage
    if not est then
        return {}
    end
    local severity = est.constants >= DiagUI.CONSTANT_CRITICAL and "critical"
        or est.constants >= DiagUI.CONSTANT_WARN and "warning" or nil
    if not severity then
        return {}
    end
    return { Issue({ id = "storage.constants", severity = severity, affects = { "evidence", "trading" },
        what = string.format("The saved file is close to its limit: about %d constants of %d.", est.constants,
            DiagUI.CONSTANT_LIMIT),
        why = "Past the game's limit the whole saved file fails to load and the addon starts with no saved data.",
        action = { kind = "control", text = "Save and send to the app so acknowledged records can be removed.",
                   control = "reload" },
        checkedAt = est.at }, now) }
end)

-- Other workstreams' issues: Sync (D) and the Scanner (F3), when present.
local function External(list, prefix, now, map)
    local out = {}
    for i, row in ipairs(type(list) == "table" and list or {}) do
        out[#out + 1] = Issue({ id = prefix .. "." .. tostring(row.id or i), severity = map[row.severity] or "info",
            affects = type(row.affects) == "table" and row.affects or { "evidence" },
            what = tostring(row.what or row.text or "?"), why = row.why,
            action = row.action and { kind = "info", text = tostring(type(row.action) == "table"
                and row.action.text or row.action) } or nil,
            checkedAt = tonumber(row.checkedAt) or now, source = prefix }, now)
    end
    return out
end

local EXTERNAL_SEVERITY = { error = "critical", warning = "warning", info = "info" }

DiagUI.Register("sync", function(now)
    if ns.Sync and type(ns.Sync.Issues) == "function" then
        local ok, list = pcall(ns.Sync.Issues)
        return ok and External(list, "sync", now, EXTERNAL_SEVERITY) or {}
    end
    return {}
end)

DiagUI.Register("scanner", function(now)
    local api = AuctionForeverScanner_API
    if type(api) == "table" and (tonumber(api.apiVersion) or 0) >= 2 and type(api.Issues) == "function" then
        local ok, list = pcall(api.Issues)
        local out = ok and External(list, "scanner", now, EXTERNAL_SEVERITY) or {}
        for _, issue in ipairs(out) do
            if #issue.affects == 0 or issue.affects[1] == "evidence" then
                issue.affects = { "trading" }
            end
        end
        return out
    end
    return {}
end)

-- All issues, worst first (then oldest first). A provider that fails is
-- itself reported, never silently skipped.
function DiagUI.Issues(now)
    now = now or time()
    local all = {}
    for _, p in ipairs(DiagUI.providers) do
        local ok, list = pcall(p.fn, now)
        if ok then
            for _, issue in ipairs(list or {}) do
                all[#all + 1] = issue
            end
        else
            all[#all + 1] = Issue({ id = "check." .. p.id, severity = "unknown", affects = {},
                what = "The check \"" .. p.id .. "\" could not run.", why = tostring(list) }, now)
        end
    end
    for i, issue in ipairs(all) do
        issue.order = i
    end
    table.sort(all, function(a, b)
        local ra = (DiagUI.SEVERITY[a.severity] or DiagUI.SEVERITY.info).rank
        local rb = (DiagUI.SEVERITY[b.severity] or DiagUI.SEVERITY.info).rank
        if ra ~= rb then
            return ra < rb
        end
        return a.order < b.order
    end)
    return all
end

-- -- storage and memory -----------------------------------------------------------------

-- An estimate of the constants the game needs to load a saved table: its
-- distinct strings and numbers (keys and values). Bounded by `cap` visits;
-- an estimate, labelled as such (docs/audit/34 F-E6).
function DiagUI.CountConstants(root, cap)
    cap = cap or 400000
    local strings, numbers, seen = {}, {}, {}
    local ns_, nn, visits, truncated = 0, 0, 0, false
    local function add(v)
        local kind = type(v)
        if kind == "string" then
            if not strings[v] then
                strings[v] = true
                ns_ = ns_ + 1
            end
        elseif kind == "number" then
            if not numbers[v] then
                numbers[v] = true
                nn = nn + 1
            end
        end
    end
    local function walk(t)
        if seen[t] then
            return
        end
        seen[t] = true
        for k, v in pairs(t) do
            visits = visits + 1
            if visits > cap then
                truncated = true
                return
            end
            add(k)
            if type(v) == "table" then
                walk(v)
            else
                add(v)
            end
        end
    end
    if type(root) == "table" then
        walk(root)
    end
    return ns_ + nn, truncated
end

function DiagUI.MeasureStorage(now)
    local constants, truncated = DiagUI.CountConstants(PriceBrokerForeverDB)
    DiagUI.storage = { constants = constants, truncated = truncated, at = now or time() }
    return DiagUI.storage
end

-- Addon memory in KB, or nil when the client does not answer (shown as
-- "not available", never as OK: docs/audit/34 F-E7).
function DiagUI.MemoryKB()
    local update = UpdateAddOnMemoryUsage
    local get = GetAddOnMemoryUsage or (C_AddOns and C_AddOns.GetAddOnMemoryUsage)
    if type(update) ~= "function" or type(get) ~= "function" then
        return nil
    end
    local ok = pcall(update)
    if not ok then
        return nil
    end
    local fine, kb = pcall(get, "PriceBrokerForever")
    return fine and type(kb) == "number" and kb or nil
end

-- -- controls (each one = a slash command) ----------------------------------------------

DiagUI.RESOLVE = {   -- F2's keys and wording; ns.BuyUI.RESOLVE replaces it when present
    title = "What happened to this purchase?",
    check = "Check your bags and mail first.",
    arrived = "It arrived", arrivedYes = "Yes, it arrived",
    arrivedConfirm = "%d x %s for %s: logged as bought. Its units stay counted.",
    notArrived = "It did not arrive", notArrivedYes = "Yes, it did not arrive",
    notArrivedConfirm = "%d x %s: logged as failed. Its units are given back to the buy list.",
    cancel = "Cancel",
}

function DiagUI.ResolveTexts()
    return ns.BuyUI and type(ns.BuyUI.RESOLVE) == "table" and ns.BuyUI.RESOLVE or DiagUI.RESOLVE
end

function DiagUI.CanResolve()
    if ns.BuyUI and type(ns.BuyUI.CanResolve) == "function" then
        local ok, can = pcall(ns.BuyUI.CanResolve)
        return ok and can and true or false
    end
    local p = ns.Buy and ns.Buy.inflight
    return ns.Buy ~= nil and ns.Buy.OpenPurchase() ~= nil and not (p and p.state == "buying")
end

-- -- resolving an UNKNOWN purchase (PO rules 16-12, E4) ----------------------------------
--
-- Two steps, both by the player: (1) what happened, with the purchase's
-- identity, quantity, cost, why its outcome is unknown and what each answer
-- does, or "Not now"; (2) the exact consequence, confirmed or "Not now".
-- At the final click the open purchase is read again: if it is not the
-- same purchase (another one, already resolved, or the game is answering
-- now) nothing is changed. Bags are never counted to guess the answer, and
-- nothing is bought, retried or resolved by itself.

-- What makes a purchase the same purchase.
function DiagUI.Identity(o)
    if type(o) ~= "table" then
        return nil
    end
    return table.concat({ tostring(o.at), tostring(o.itemID), tostring(o.suffix), tostring(o.quantity),
        tostring(o.total), tostring(o.auctionID), tostring(o.key) }, "|")
end

-- A copy of what the player saw when the dialog opened.
function DiagUI.Snapshot()
    local o = ns.Buy and ns.Buy.OpenPurchase()
    if not o then
        return nil
    end
    return { id = DiagUI.Identity(o), openId = ns.Buy.OpenId and ns.Buy.OpenId(o) or nil, name = o.name, quantity = o.quantity, total = o.total,
             unitPrice = o.unitPrice, at = o.at, unknown = o.unknown, before = ns.Buy.inflight == nil }
end

-- outcome = "bought" | "failed"; snapshot from DiagUI.Snapshot(). The same
-- function as /pbf buy, after checking it is still the same purchase.
function DiagUI.Resolve(outcome, snapshot)
    if outcome ~= "bought" and outcome ~= "failed" then
        return false, "Choose what happened."
    end
    if not snapshot then
        return false, "Open the purchase again: nothing was changed."
    end
    local o = ns.Buy and ns.Buy.OpenPurchase()
    if not o then
        return false, "This purchase is no longer waiting (it was resolved elsewhere): nothing was changed."
    end
    if DiagUI.Identity(o) ~= snapshot.id then
        local stale = DiagUI.ResolveTexts().stale   -- F2's wording when present (PR 128)
        return false, "The open purchase is not the one you were shown: nothing was changed. Look again."
            .. (type(stale) == "string" and (" " .. stale) or "")
    end
    if not DiagUI.CanResolve() then
        return false, "The game may be answering this purchase now: nothing was changed. Try again in a minute."
    end
    -- Buy's own identity check too (10G.2-F2 PR 128, ns.Buy.OpenId), when present:
    -- the final check then also runs inside the single implementation.
    if ns.Buy.OpenId and snapshot.openId ~= nil then
        return ns.Buy.Resolve(outcome, snapshot.openId, true)   -- step 2 showed the impact
    end
    return ns.Buy.Resolve(outcome, nil, true)
end

local function Money(v)
    return v and ns.MoneyText(v) or "unknown"
end

-- Step 1: the dialog's text (a spec for SettingsUI.Dialog).
function DiagUI.ResolveStep1(snapshot, done)
    local R = DiagUI.ResolveTexts()
    local age = snapshot.at and ns.FormatAge(time() - snapshot.at) or "?"
    return {
        title = R.title or DiagUI.RESOLVE.title,
        height = 330,
        extra = {
            string.format("Purchase: %d x %s, total %s (%s each), started %s ago.", snapshot.quantity or 0,
                tostring(snapshot.name), Money(snapshot.total), Money(snapshot.unitPrice), age),
            "Why it is unknown: " .. (snapshot.before and "it was opened before a reload, so the game's answer was not seen."
                or ("the game did not answer (" .. tostring(snapshot.unknown or "unknown") .. ").")),
            "Only you can tell: the addon does not know whether the gold was spent. "
                .. (R.check or DiagUI.RESOLVE.check),
            "If it arrived: it is logged as bought; its units stay counted against the buy list.",
            "If it did not arrive: it is logged as failed; its units are given back, so Buy may offer them again.",
            "Not now: nothing changes; Buy stays off until you answer.",
        },
        confirmText = R.arrived or DiagUI.RESOLVE.arrived,
        otherText = R.notArrived or DiagUI.RESOLVE.notArrived,
        cancelText = "Not now",
        onConfirm = function() DiagUI.ShowResolve(snapshot, "bought", done) end,
        onOther = function() DiagUI.ShowResolve(snapshot, "failed", done) end,
    }
end

-- Step 2: the exact consequence of one answer.
function DiagUI.ResolveStep2(snapshot, outcome, done)
    local R = DiagUI.ResolveTexts()
    local bought = outcome == "bought"
    local fmt = bought and (R.arrivedConfirm or DiagUI.RESOLVE.arrivedConfirm)
        or (R.notArrivedConfirm or DiagUI.RESOLVE.notArrivedConfirm)
    local ok, text = pcall(string.format, fmt, snapshot.quantity or 0, tostring(snapshot.name), Money(snapshot.total))
    return {
        title = bought and "Log this purchase as bought?" or "Log this purchase as failed?",
        height = 220,
        extra = { ok and text or fmt, (ns.Buy.ResolveImpact and ns.Buy.ResolveImpact(outcome) or "")
            .. " This cannot be undone from the addon; the trace keeps your answer." },
        confirmText = bought and (R.arrivedYes or DiagUI.RESOLVE.arrivedYes)
            or (R.notArrivedYes or DiagUI.RESOLVE.notArrivedYes),
        cancelText = "Not now",
        onConfirm = function()
            local fine, why = DiagUI.Resolve(outcome, snapshot)
            DiagUI.lastControl = (fine and "" or "Refused: ") .. tostring(why or "")
            if done then
                done(fine, why)
            end
        end,
    }
end

-- step = nil (start), "bought" or "failed".
function DiagUI.ShowResolve(snapshot, outcome, done)
    local Dialog = ns.SettingsUI and ns.SettingsUI.Dialog
    if not Dialog then
        return false, "The dialog is not available; use /pbf buy bought|failed."
    end
    if not outcome then
        snapshot = DiagUI.Snapshot()
        if not snapshot or not DiagUI.CanResolve() then
            return false, "No purchase can be resolved now."
        end
        Dialog.Show(DiagUI.ResolveStep1(snapshot, done))
    else
        Dialog.Show(DiagUI.ResolveStep2(snapshot, outcome, done))
    end
    return true
end

-- -- details, how each check reads, the copy report -------------------------------------

DiagUI.HOW = {
    appdata = "the app's data file, as loaded at login or reload",
    purchase = "the saved open purchase and the Buy tab's state",
    post = "the post waiting for the game's dialog",
    journal = "the decision journal's own counters",
    tests = "the Test Center buffer and the event trace switch",
    trace = "the event trace switch and the running test",
    tsm = "whether TradeSkillMaster and OribosExchange are loaded",
    window = "the window's and data readers' error counters",
    storage = "an estimate counting the saved file's distinct values (not exact)",
    sync = "the sync checks of the Sync page",
    scanner = "the Auction Forever Scanner's own checks",
    check = "the check itself failed",
}

function DiagUI.How(issue)
    local prefix = tostring(issue.id or ""):match("^([^.]+)") or ""
    return DiagUI.HOW[prefix] or "this addon's saved state"
end

local function TraceLine(r)
    return string.format("%s %s%s%s%s", date("%H:%M:%S", r.at or 0), tostring(r.ev or "?"),
        r.item and (" item " .. tostring(r.item)) or "", r.qty and (" x" .. tostring(r.qty)) or "",
        (r.note or r.why) and (" - " .. tostring(r.note or r.why)) or "")
end

-- Technical lines behind an issue (shown on "Details"); read only.
function DiagUI.Details(issue)
    local prefix = tostring(issue.id or ""):match("^([^.]+)") or ""
    local lines = {}
    if prefix == "purchase" then
        local log = ns.db and ns.db.buyTrace or {}
        lines[#lines + 1] = "Last purchase steps (buy trace, newest last):"
        for i = math.max(1, #log - 7), #log do
            lines[#lines + 1] = "  " .. TraceLine(log[i])
        end
    elseif prefix == "appdata" then
        lines = ns.Data:LoadReport()
    elseif prefix == "journal" then
        lines = ns.Journal and ns.Journal.StatusLines() or {}
    elseif prefix == "tests" or prefix == "trace" then
        lines = ns.TestCenter and ns.TestCenter.StatusLines() or {}
    elseif prefix == "scanner" then
        local api = AuctionForeverScanner_API
        if type(api) == "table" and type(api.DiagLines) == "function" then
            local ok, l = pcall(api.DiagLines)
            lines = ok and type(l) == "table" and l or { "The Scanner did not answer." }
        end
    elseif prefix == "storage" and DiagUI.storage then
        lines = { string.format("About %d constants%s, measured %s.", DiagUI.storage.constants,
            DiagUI.storage.truncated and " (counting stopped early: more)" or "",
            date("%H:%M:%S", DiagUI.storage.at)) }
    elseif prefix == "check" or prefix == "window" then
        lines = { tostring(issue.why or ""), tostring(issue.action and issue.action.text or "") }
    end
    return lines
end

local function Plain(text)
    return (tostring(text or ""):gsub("|c%x%x%x%x%x%x%x%x", ""):gsub("|r", ""))
end

-- The report for the Copy box: versions, counts, issue ids. No character,
-- realm or account names, no item names, no gold amounts (PO E3: "without
-- unnecessary sensitive info").
function DiagUI.Report(now)
    now = now or time()
    local lines = { "Auction Forever diagnostics report", "Checked: " .. date("%Y-%m-%d %H:%M:%S", now) }
    local GetMetadata = (C_AddOns and C_AddOns.GetAddOnMetadata) or GetAddOnMetadata
    lines[#lines + 1] = string.format("Price Broker Forever %s (build %s), saved layout %s, data addon %s, data format up to %s.",
        tostring(ns.VERSION), tostring(ns.BUILD), tostring(ns.db and ns.db.version or ns.DB_VERSION),
        tostring(GetMetadata and GetMetadata("PriceBrokerForever_Data", "Version") or "missing"),
        tostring(ns.Data.FORMAT_VERSION))
    lines[#lines + 1] = "Auction Forever Scanner " .. tostring(ns.ScannerBuild and ns.ScannerBuild() or "not installed") .. "."
    lines[#lines + 1] = ns.Journal and ns.Journal.AckLoadText and ns.Journal.AckLoadText() or nil
    local app = ns.Data:App()
    -- only the age and its kind: MarketAge also returns the time, which must
    -- not reach AgeWords' third parameter (`short`)
    local marketAge, ageKind = ns.Data:MarketAge(nil, now)
    lines[#lines + 1] = app and string.format("App data: format %s, written %s ago; prices of %s %s.",
        tostring(app.formatVersion), ns.FormatAge(now - (app.generatedAt or 0)),
        ns.Data.MarketName((ns.Data:CurrentMarket())), ns.Data.AgeWords(marketAge, ageKind))
        or "App data: missing or unreadable."
    local api = AuctionForeverScanner_API
    lines[#lines + 1] = "Scanner API: " .. (type(api) == "table" and tostring(api.apiVersion or "?") or "not loaded")
    local issues = DiagUI.Issues(now)
    lines[#lines + 1] = string.format("Issues: %d", #issues)
    for _, issue in ipairs(issues) do
        lines[#lines + 1] = string.format("  %s %s affects=%s checked=%s", (DiagUI.SEVERITY[issue.severity]
            or DiagUI.SEVERITY.info).word, tostring(issue.id), table.concat(issue.affects or {}, ","),
            date("%H:%M:%S", issue.checkedAt or now))
    end
    local J = ns.Journal
    if J then
        local dj = ns.db and ns.db.dj or {}
        lines[#lines + 1] = string.format("Journal: %s, waiting %d of %d, overflow %d, errors %d.",
            J.CaptureOn() and "on" or "off", J.unacked or 0, J.CAP or 0, #(dj.overflow or {}), J.errors or 0)
    end
    local TC = ns.TestCenter
    if TC then
        lines[#lines + 1] = string.format("Test Center: buffer %d of %d%s, runs %d, open %d.", TC.Waiting(), TC.CAP,
            TC.full and " (full)" or "", #TC.runs, #TC.OpenRuns())
    end
    local db = ns.db or {}
    lines[#lines + 1] = string.format("Logs: posts %d, purchases %d, buy trace %d, event trace %d (%s).",
        #(db.postLog or {}), #(db.buyLog or {}), #(db.buyTrace or {}), #(db.eventTrace or {}),
        ns.Diag.On() and "on" or "off")
    local est = DiagUI.storage
    lines[#lines + 1] = est and string.format("Saved file: about %d constants (estimate%s).", est.constants,
        est.truncated and ", partial" or "") or "Saved file: not measured."
    local kb = DiagUI.MemoryKB()
    lines[#lines + 1] = "Memory: " .. (kb and string.format("%.0f KB", kb) or "not available")
    for i, line in ipairs(lines) do
        lines[i] = Plain(line)
    end
    return table.concat(lines, "\n")
end

-- -- the page --------------------------------------------------------------------------

DiagUI.WIDTH = 520
DiagUI.REFRESH_SECONDS = 5

local function Font(role)
    return ns.Style and ns.Style.font[role] or "GameFontHighlightSmall"
end

local function Height(fs, lines)
    local h = fs.GetStringHeight and fs:GetStringHeight()
    if type(h) == "number" and h > 0 then
        return h
    end
    return 13 * (lines or 1)
end

local function Tag()
    local S = ns.Style
    return S and S.Wrap and S.Wrap("gold", "changes behaviour") or "changes behaviour"
end

DiagUI.CONTROL_TEXT = {
    resolve = "Resolve...",
    journal = "Turn the journal on",
    trace = "Turn the trace off",
    reload = "Save and send (reload)",
}

-- Runs a control. Every one is the same function as a slash command, and
-- the confirmations are the Settings page's (PO E4).
function DiagUI.RunControl(control, page)
    local SUI = ns.SettingsUI
    local by = ns.SettingsRegistry and ns.SettingsRegistry.byKey or {}
    local function after(ok, why)
        DiagUI.lastControl = ok == false and ("Refused: " .. tostring(why or "")) or (why and tostring(why) or nil)
        if page then
            DiagUI.Refresh(page)
        end
    end
    if control == "resolve" then
        local ok, why = DiagUI.ShowResolve(nil, nil, after)
        if not ok then
            after(false, why)
        end
    elseif control == "journal" and by.journalCapture and SUI then
        SUI.Request(by.journalCapture, not (ns.Journal and ns.Journal.CaptureOn()), nil)
    elseif control == "trace" and by.eventTrace and SUI then
        SUI.Request(by.eventTrace, not ns.Diag.On(), nil)
    elseif control == "reload" and SUI then
        local ok, why = SUI.SafeReload()
        if not ok then
            DiagUI.lastControl = SUI.ReloadRefusal(why)
            if page then
                DiagUI.Refresh(page)
            end
        end
    end
end

local function Block(page, i)
    local b = page.blocks[i]
    if b then
        return b
    end
    b = CreateFrame("Frame", nil, page.child)
    b:SetWidth(DiagUI.WIDTH)
    b.text = ns.AF.Label(b, Font("body"))
    b.text:SetPoint("TOPLEFT", b, "TOPLEFT", 0, 0)
    b.text:SetWidth(DiagUI.WIDTH)
    b.details = ns.AF.Button(b, "Details", 80, function()
        local id = b.issue and b.issue.id
        if id then
            page.expanded[id] = not page.expanded[id]
            DiagUI.Refresh(page)
        end
    end)
    b.control = ns.AF.Button(b, "", 170, function()
        if b.issue and b.issue.action then
            DiagUI.RunControl(b.issue.action.control, page)
        end
    end)
    b.tag = ns.AF.Label(b, Font("small"))
    b.tag:SetPoint("LEFT", b.control, "RIGHT", 6, 0)
    b.extra = ns.AF.Label(b, Font("small"))
    b.extra:SetWidth(DiagUI.WIDTH - 12)
    page.blocks[i] = b
    return b
end

-- The text of one issue: severity and what, why, affects, what to do,
-- when and how it was checked.
function DiagUI.IssueLines(issue)
    local lines = { DiagUI.SeverityText(issue.severity) .. "  " .. tostring(issue.what) }
    if issue.why then
        lines[#lines + 1] = "Why it matters: " .. tostring(issue.why)
    end
    if #(issue.affects or {}) > 0 then
        lines[#lines + 1] = "Affects: " .. table.concat(issue.affects, ", ")
    end
    if issue.action and issue.action.text then
        lines[#lines + 1] = "What to do: " .. tostring(issue.action.text)
    end
    lines[#lines + 1] = string.format("Checked %s, from %s.", date("%H:%M:%S", issue.checkedAt or time()),
        DiagUI.How(issue))
    return lines
end

function DiagUI.Build(page)
    page.expanded, page.blocks = {}, {}
    page.summary = ns.AF.Label(page, Font("heading"))
    page.summary:SetPoint("TOPLEFT", page, "TOPLEFT", 4, -6)
    page.summary:SetWidth(330)
    page.copy = ns.AF.Button(page, "Copy report", 100, function() DiagUI.ShowReport(page) end)
    page.copy:SetPoint("TOPRIGHT", page, "TOPRIGHT", -4, -4)
    page.check = ns.AF.Button(page, "Check now", 90, function()
        DiagUI.MeasureStorage()
        DiagUI.Refresh(page)
    end)
    page.check:SetPoint("RIGHT", page.copy, "LEFT", -6, 0)

    local scroll = CreateFrame("ScrollFrame", nil, page, "UIPanelScrollFrameTemplate")
    scroll:SetPoint("TOPLEFT", page, "TOPLEFT", 4, -32)
    scroll:SetPoint("BOTTOMRIGHT", page, "BOTTOMRIGHT", -26, 4)
    local child = CreateFrame("Frame", nil, scroll)
    child:SetSize(DiagUI.WIDTH, 10)
    scroll:SetScrollChild(child)
    page.scroll, page.child = scroll, child

    -- read-only status
    page.statusHead = ns.AF.Label(child, Font("heading"))
    page.statusHead:SetText("Status (read only)")
    page.status = ns.AF.Label(child, Font("small"))
    page.status:SetWidth(DiagUI.WIDTH)

    -- controls that change something, kept apart
    page.controlsHead = ns.AF.Label(child, Font("heading"))
    page.controlsHead:SetText("Controls that change something  " .. Tag())
    page.traceButton = ns.AF.Button(child, "", 170, function() DiagUI.RunControl("trace", page) end)
    page.journalButton = ns.AF.Button(child, "", 170, function() DiagUI.RunControl("journal", page) end)
    page.resolveButton = ns.AF.Button(child, "Resolve a purchase...", 170, function()
        DiagUI.RunControl("resolve", page)
    end)
    page.reloadButton = ns.AF.Button(child, "Save and send (reload)", 170, function()
        DiagUI.RunControl("reload", page)
    end)
    page.controlNote = ns.AF.Label(child, Font("small"))
    page.controlNote:SetWidth(DiagUI.WIDTH)

    -- read-only tools
    page.toolsHead = ns.AF.Label(child, Font("heading"))
    page.toolsHead:SetText("Tools (read only: nothing is sent)")
    page.postButton = ns.AF.Button(child, "Dry run of Post", 140, function()
        page.toolLines = ns.Diag.PostLines()
        DiagUI.Refresh(page)
    end)
    page.eventsButton = ns.AF.Button(child, "Last 15 events", 140, function()
        page.toolLines = ns.Diag.EventLines(15)
        DiagUI.Refresh(page)
    end)
    page.buyButton = ns.AF.Button(child, "Last purchase steps", 140, function()
        page.toolLines = DiagUI.Details({ id = "purchase.trace" })
        DiagUI.Refresh(page)
    end)
    page.toolOut = ns.AF.Label(child, Font("small"))
    page.toolOut:SetWidth(DiagUI.WIDTH)

    -- the copy box: the report selected, Ctrl+C copies it
    page.reportBox = CreateFrame("EditBox", nil, page, "InputBoxTemplate")
    page.reportBox:SetMultiLine(true)
    page.reportBox:SetAutoFocus(false)
    page.reportBox:SetSize(DiagUI.WIDTH, 200)
    page.reportBox:SetPoint("TOPLEFT", page, "TOPLEFT", 4, -32)
    page.reportBox:SetScript("OnEscapePressed", function(self)
        self:ClearFocus()
        self:Hide()
        page.scroll:Show()
    end)
    page.reportBox:Hide()

    page.toolLines, page.elapsed = nil, 0
    page:SetScript("OnUpdate", function(self, elapsed)
        self.elapsed = (self.elapsed or 0) + (elapsed or 0)
        if self.elapsed >= DiagUI.REFRESH_SECONDS then
            self.elapsed = 0
            DiagUI.Refresh(self)
        end
    end)
    DiagUI.MeasureStorage()
end

function DiagUI.ShowReport(page)
    page.report = DiagUI.Report()
    page.reportBox:SetText(page.report)
    page.scroll:Hide()
    page.reportBox:Show()
    page.reportBox:SetFocus()
    page.reportBox:HighlightText()
end

local function Place(fs, child, y)
    fs:ClearAllPoints()
    fs:SetPoint("TOPLEFT", child, "TOPLEFT", 0, -y)
end

function DiagUI.Refresh(page, now)
    if not page.child then
        return
    end
    now = now or time()
    local issues = DiagUI.Issues(now)
    page.issues = issues
    local counts = {}
    for _, issue in ipairs(issues) do
        counts[issue.severity] = (counts[issue.severity] or 0) + 1
    end
    local problems = (counts.critical or 0) + (counts.warning or 0) + (counts.unknown or 0)
    if problems + (counts.pending or 0) == 0 then   -- only notes (info): no problem
        local notes = #issues > 0 and string.format(" (%d note(s) below)", #issues) or ""
        page.summary:SetText((ns.Style and ns.Style.StatusText("ok", "No problem found") or "No problem found")
            .. " by these checks at " .. date("%H:%M:%S", now) .. notes)
    else
        page.summary:SetText(string.format("%d critical, %d need attention, %d not available, %d other",
            counts.critical or 0, counts.warning or 0, counts.unknown or 0, #issues - problems))
    end
    for _, b in ipairs(page.blocks) do
        b:Hide()
    end
    local child, y = page.child, 0
    for i, issue in ipairs(issues) do
        local b = Block(page, i)
        b.issue = issue
        b:ClearAllPoints()
        b:SetPoint("TOPLEFT", child, "TOPLEFT", 0, -y)
        local lines = DiagUI.IssueLines(issue)
        b.text:SetText(table.concat(lines, "\n"))
        local h = Height(b.text, #lines) + 4
        local details = DiagUI.Details(issue)
        local control = issue.action and issue.action.kind == "control" and issue.action.control
        b.control:SetShown(control and true or false)
        b.tag:SetShown(control and true or false)
        b.details:SetShown(#details > 0)
        if control then
            b.control:SetText(DiagUI.CONTROL_TEXT[control] or control)
            b.control:Enable()
            if control == "resolve" and not DiagUI.CanResolve() then
                b.control:Disable()
            end
            b.tag:SetText(Tag())
        end
        if control or #details > 0 then
            b.control:ClearAllPoints()
            b.control:SetPoint("TOPLEFT", b, "TOPLEFT", 0, -h)
            b.details:ClearAllPoints()
            b.details:SetPoint("TOPRIGHT", b, "TOPRIGHT", 0, -h)
            h = h + 26
        end
        local open = page.expanded[issue.id] and #details > 0
        b.extra:SetShown(open and true or false)
        if open then
            b.extra:ClearAllPoints()
            b.extra:SetPoint("TOPLEFT", b, "TOPLEFT", 12, -h)
            b.extra:SetText(table.concat(details, "\n"))
            h = h + Height(b.extra, #details) + 4
        end
        b.details:SetText(open and "Hide details" or "Details")
        b:SetHeight(h)
        b:Show()
        y = y + h + 10
    end
    if #issues == 0 then
        y = y + 4
    end

    -- status
    Place(page.statusHead, child, y)
    y = y + 18
    local status = {}
    for _, line in ipairs(ns.Diag.Lines()) do
        status[#status + 1] = line
    end
    local est = DiagUI.storage
    status[#status + 1] = est and string.format("Saved file: about %d constants of the %d limit (estimate%s, %s).",
        est.constants, DiagUI.CONSTANT_LIMIT, est.truncated and ", partial" or "", date("%H:%M:%S", est.at))
        or "Saved file: not measured yet (Check now)."
    local kb = DiagUI.MemoryKB()
    status[#status + 1] = "Addon memory: " .. (kb and string.format("%.0f KB", kb)
        or DiagUI.SeverityText("unknown") .. " (the client did not answer)")
    Place(page.status, child, y)
    page.status:SetText(table.concat(status, "\n"))
    y = y + Height(page.status, #status) + 12

    -- controls
    Place(page.controlsHead, child, y)
    y = y + 20
    page.traceButton:SetText(ns.Diag.On() and "Turn the trace off" or "Turn the trace on...")
    local journalOn = ns.Journal and ns.Journal.CaptureOn()
    page.journalButton:SetText(journalOn and "Turn the journal off..." or "Turn the journal on")
    page.journalButton:SetShown(ns.Journal ~= nil)
    page.traceButton:ClearAllPoints()
    page.traceButton:SetPoint("TOPLEFT", child, "TOPLEFT", 0, -y)
    page.journalButton:ClearAllPoints()
    page.journalButton:SetPoint("LEFT", page.traceButton, "RIGHT", 6, 0)
    page.resolveButton:ClearAllPoints()
    page.resolveButton:SetPoint("LEFT", page.journalButton, "RIGHT", 6, 0)
    if DiagUI.CanResolve() then
        page.resolveButton:Enable()
    else
        page.resolveButton:Disable()
    end
    y = y + 26
    page.reloadButton:ClearAllPoints()
    page.reloadButton:SetPoint("TOPLEFT", child, "TOPLEFT", 0, -y)
    y = y + 26
    Place(page.controlNote, child, y)
    page.controlNote:SetText(DiagUI.lastControl and DiagUI.lastControl ~= "" and DiagUI.lastControl
        or "Each control does what its slash command does (/pbf trace, /pbf journal, /pbf buy). None posts, buys or cancels.")
    y = y + 28

    -- tools
    Place(page.toolsHead, child, y)
    y = y + 20
    page.postButton:ClearAllPoints()
    page.postButton:SetPoint("TOPLEFT", child, "TOPLEFT", 0, -y)
    page.eventsButton:ClearAllPoints()
    page.eventsButton:SetPoint("LEFT", page.postButton, "RIGHT", 6, 0)
    page.buyButton:ClearAllPoints()
    page.buyButton:SetPoint("LEFT", page.eventsButton, "RIGHT", 6, 0)
    y = y + 28
    Place(page.toolOut, child, y)
    local out = type(page.toolLines) == "table" and page.toolLines or {}
    page.toolOut:SetText(table.concat(out, "\n"))
    y = y + Height(page.toolOut, #out) + 8
    child:SetHeight(math.max(10, y))
end

if ns.AF and ns.AF.ReplaceSection then
    ns.AF.ReplaceSection("diagnostics", "Diagnostics", 30, DiagUI.Build, DiagUI.Refresh)
end
ns.On("BUY_UPDATED", function() if ns.AF then ns.AF.Refresh() end end)
