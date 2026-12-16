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
    elseif app and now - (app.generatedAt or 0) > DiagUI.STALE_SECONDS then
        out[#out + 1] = Issue({ id = "appdata.stale", severity = "warning", affects = { "trading" },
            what = "The app's prices are " .. ns.FormatAge(now - (app.generatedAt or 0)) .. " old.",
            why = "Markets move; prices this old may be far from today's auctions.",
            action = { kind = "info", text = "Let the app download and export, then reload." },
            at = app.generatedAt }, now)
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

-- outcome = "bought" | "failed": the same function as /pbf buy.
function DiagUI.Resolve(outcome)
    if outcome ~= "bought" and outcome ~= "failed" then
        return false, "Choose what happened."
    end
    return ns.Buy.Resolve(outcome)
end
