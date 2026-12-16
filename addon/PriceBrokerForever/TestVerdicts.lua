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
    if #parts ~= #TV.FIELDS then
        return nil, #parts .. " fields"
    end
    local v = {}
    for i, k in ipairs(TV.FIELDS) do
        v[k] = parts[i]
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

-- The lines of one run (the six dimensions apart, then each assertion).
function TV.Lines(id, v)
    local out = { id .. ":  " .. v.label,
        "   Execution: " .. Word(v.execution) .. "   Evidence: " .. Word(v.evidence)
            .. "   Technical: " .. Word(v.technical),
        "   Your observation: " .. Word(v.observation) .. "   Independent review: " .. Word(v.review)
            .. "   Acceptance: " .. Word(v.acceptance)
            .. (v.package ~= "" and ("   Package " .. v.package) or "") }
    for _, a in ipairs(v.list) do
        out[#out + 1] = "      " .. TV.Status(a.status) .. " " .. a.id
    end
    return out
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
    local lines = { string.format("Results of the app (engine %s, written %s). Read-only: a test is Passed only"
        .. " after its independent review and your acceptance in the app.", TV.engine,
        TV.at and date("%Y-%m-%d %H:%M", TV.at) or "?"), " " }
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
