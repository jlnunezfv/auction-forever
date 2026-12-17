-- Price Broker Forever: what the app concluded about the Test Center runs
-- (10G.2-C, docs/audit/27 §17.7; report docs/audit/32).
--
-- Read-only. The app evaluates the evidence and sends, in Data.lua's optional
-- field `verdicts`, one packed string per run (newest runs):
--   label|execution|evidence|technical|observation|review|acceptance|package|assertions
-- with assertions as "id=P;id=F;..." (P pass, F fail, I inconclusive, N not
-- applicable). This file shows them on the Results page of the Auction
-- Forever window and offers TV.For(runId) to other pages. It never decides,
-- records or changes a result, and never posts, buys or changes a price.
-- Six separate dimensions are shown apart; "Passed" appears only when the
-- app says so (technical pass, complete evidence, an independent review and
-- the Product Owner's acceptance of the same evidence package).
local _, ns = ...

local TV = { runs = {}, order = {}, state = "none" }
ns.TestVerdicts = TV

TV.FIELDS = { "label", "execution", "evidence", "technical", "observation", "review", "acceptance",
              "package", "assertions" }
-- verdicts v 2 (review C4) adds the test's code and title, the run revision
-- evaluated, the addon version the run was made on, the package state and
-- the next action. A v 1 line (9 fields) is still read.
TV.FIELDS2 = { "test", "title", "rev", "addon", "pkgstate", "next" }
TV.CODE = { P = "pass", F = "fail", I = "inconclusive", N = "not applicable" }
-- status shown with a word and a mark, never by colour alone
TV.MARK = { pass = "[ok]", fail = "[X]", inconclusive = "[?]", ["not applicable"] = "[-]" }
TV.MAX_RUNS = 60

local function Split(text, sep)
    local out, from = {}, 1
    while true do
        local i = string.find(text, sep, from, true)
        if not i then
            out[#out + 1] = string.sub(text, from)
            return out
        end
        out[#out + 1] = string.sub(text, from, i - 1)
        from = i + 1
    end
end

-- One packed run, or nil and why.
function TV.Parse(text)
    if type(text) ~= "string" then
        return nil, "not a text"
    end
    local parts = Split(text, "|")
    if #parts ~= #TV.FIELDS and #parts ~= #TV.FIELDS + #TV.FIELDS2 then
        return nil, #parts .. " fields"
    end
    local v = {}
    for i, k in ipairs(TV.FIELDS) do
        v[k] = parts[i]
    end
    for i, k in ipairs(TV.FIELDS2) do
        v[k] = parts[#TV.FIELDS + i]
    end
    v.list = {}
    for item in string.gmatch(v.assertions, "[^;]+") do
        local id, code = string.match(item, "^(.+)=([PFIN])$")
        if id then
            v.list[#v.list + 1] = { id = id, status = TV.CODE[code] }
        end
    end
    return v
end

-- Reads Data.lua's `verdicts` (nil: an older app, or nothing to show).
function TV.Read(field)
    TV.runs, TV.order, TV.bad = {}, {}, 0
    TV.state, TV.engine, TV.at = "none", nil, nil
    if field == nil then
        return
    end
    if type(field) ~= "table" or type(field.runs) ~= "table" then
        TV.state = "malformed"
        return
    end
    TV.engine, TV.at = tostring(field.engine or "?"), tonumber(field.at)
    for id, text in pairs(field.runs) do
        local v = type(id) == "string" and TV.Parse(text)
        if v and #TV.order < TV.MAX_RUNS then
            TV.runs[id] = v
            TV.order[#TV.order + 1] = id
        else
            TV.bad = TV.bad + 1
        end
    end
    table.sort(TV.order, function(a, b) return a > b end)
    TV.state = "ok"
end

function TV.For(runId)
    return TV.runs[runId]
end

-- Design-system status (ns.Style, docs/audit/31) when the shared shell is
-- loaded: colour, mark and word together; plain mark and word otherwise.
TV.STYLE = { pass = "ok", fail = "error", inconclusive = "unknown", ["not applicable"] = "disabled" }
function TV.Status(status)
    local Style = ns.Style
    if Style and Style.StatusText then
        return Style.StatusText(TV.STYLE[status] or "unknown", status)
    end
    return (TV.MARK[status] or "[?]") .. " " .. tostring(status)
end

local function Word(x)
    return (tostring(x or "none"):gsub("_", " "))
end

-- Why the app's result may no longer describe the run (C4): the run changed
-- in the game after the app evaluated it, it was made on another release,
-- or its evidence package is outdated or does not verify.
function TV.Stale(id, v)
    local why = {}
    local run = ns.TestCenter and ns.TestCenter.Run and ns.TestCenter.Run(id)
    if run and tonumber(v.rev) and (tonumber(run.rev) or 0) > tonumber(v.rev) then
        why[#why + 1] = "the run changed after the app checked it (reload and import again)"
    end
    if v.addon and v.addon ~= "" and ns.VERSION and v.addon ~= ns.VERSION then
        why[#why + 1] = "made on Price Broker " .. v.addon .. ", not on this release (" .. ns.VERSION .. ")"
    end
    if v.pkgstate == "outdated" then
        why[#why + 1] = "its evidence package is outdated: a newer one is needed"
    elseif v.pkgstate == "damaged" then
        why[#why + 1] = "its evidence package does not verify"
    end
    return why
end

-- The lines of one run: test code and title first, then the run, the six
-- dimensions apart, each assertion, what is stale and what to do next.
function TV.Lines(id, v)
    local head = v.test and (v.test .. (v.title ~= "" and ("  " .. v.title) or "")) or id
    local out = { head .. ":  " .. v.label,
        "   Run " .. id .. (v.rev and ("  (revision " .. v.rev .. ")") or ""),
        "   Execution: " .. Word(v.execution) .. "   Evidence: " .. Word(v.evidence)
            .. "   Technical: " .. Word(v.technical),
        "   Your observation: " .. Word(v.observation) .. "   Independent review: " .. Word(v.review)
            .. "   Acceptance: " .. Word(v.acceptance)
            .. (v.package ~= "" and ("   Package " .. v.package) or "") }
    for _, a in ipairs(v.list) do
        out[#out + 1] = "      " .. TV.Status(a.status) .. " " .. a.id
    end
    for _, why in ipairs(TV.Stale(id, v)) do
        out[#out + 1] = "   " .. TV.Mark("warning", "Stale") .. " " .. why
    end
    if v.next and v.next ~= "" and v.next ~= "none" then
        out[#out + 1] = "   Next: " .. v.next
    end
    return out
end

function TV.Mark(kind, word)
    local Style = ns.Style
    if Style and Style.StatusText then
        return Style.StatusText(kind, word)
    end
    return "[!] " .. word
end

function TV.PageLines()
    if TV.state == "none" then
        return { "No results from the app yet.",
            "The app checks the evidence of each run after it imports the saved file; its conclusions appear here after"
                .. " the next reload. Finishing the steps of a test never passes it." }
    end
    if TV.state == "malformed" then
        return { "The app's results could not be read (malformed). Update the app or reload." }
    end
    local lines = { string.format("Results published by the app at %s (engine %s). Read-only: a test is Passed"
        .. " only after its independent review and your acceptance in the app.",
        TV.at and date("%Y-%m-%d %H:%M", TV.at) or "?", TV.engine), " " }
    if #TV.order == 0 then
        lines[#lines + 1] = "No run evaluated yet."
    end
    for _, id in ipairs(TV.order) do
        for _, l in ipairs(TV.Lines(id, TV.runs[id])) do
            lines[#lines + 1] = l
        end
        lines[#lines + 1] = " "
    end
    if (TV.bad or 0) > 0 then
        lines[#lines + 1] = TV.bad .. " result line(s) could not be read."
    end
    return lines
end

ns.DataExt.On("verdicts", TV.Read)

local AF = ns.AF
AF.RegisterSection("results", "Results", 25, function(page)
    page.text = AF.TextPage(page, -4)
end, function(page)
    page.text:SetLines(TV.PageLines())
end)
