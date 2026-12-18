-- Price Broker Forever: the Settings page of the Auction Forever window
-- (10G.2-E, docs/audit/34; mockups docs/audit/ux/e/ E1, E2, E8).
--
-- Every setting the player may change, in two levels: Basic (ordinary
-- play) and Advanced (safety limits, TradeSkillMaster, records, Scanner).
-- The five behaviours that were slash-only (floorwait, craftfloor, tsm,
-- journal, trace) are here; the slash commands stay as aliases.
--
-- Nothing here changes a price rule or a default: these are the existing
-- settings with their existing defaults (ns.DEFAULTS). A value is written
-- through ns.SettingsRegistry (AFWindow.lua) and ns.SetSetting, so the Sell
-- tab's Settings button and this page always show the same value.
local _, ns = ...

local Registry = ns.SettingsRegistry
local SettingsUI = {}
ns.SettingsUI = SettingsUI

-- -- definitions -------------------------------------------------------------------------

local function MarketChoices()
    local list = { { value = "auto", text = "Automatic" } }
    for _, key in ipairs(ns.Data and ns.Data:MarketKeys() or {}) do
        list[#list + 1] = { value = key, text = ns.Data.MarketName(key) }
    end
    return list
end

-- The Scanner is another addon: its settings are read and written only
-- through its public API (apiVersion 2, owned by the Scanner workstream).
-- Without it (not installed, not loaded, an older Scanner) they are shown
-- as not available, and Price Broker works as before.
function SettingsUI.ScannerAPI()
    local api = AuctionForeverScanner_API
    if type(api) == "table" and (tonumber(api.apiVersion) or 0) >= 2
        and type(api.GetSettings) == "function" and type(api.SetSetting) == "function" then
        return api
    end
    return nil
end

function SettingsUI.ScannerSetting(key)
    local api = SettingsUI.ScannerAPI()
    if not api then
        return nil
    end
    local ok, list = pcall(api.GetSettings)
    if not ok or type(list) ~= "table" then
        return nil
    end
    for _, row in ipairs(list) do
        if row.key == key then
            return row
        end
    end
    return nil
end

local function ScannerGet(def)
    local row = SettingsUI.ScannerSetting(def.scannerKey)
    return row and row.value
end

local function ScannerSet(def, value)
    local api = SettingsUI.ScannerAPI()
    if not api then
        return false, "Auction Forever Scanner is not loaded (or is older than this page)."
    end
    return api.SetSetting(def.scannerKey, value)
end

-- `consequence` = what a change of a safety limit does (shown with its help;
-- no dialog: PO rule E4). confirmOn / confirmOff = text of a confirmation.
SettingsUI.DEFS = {
    -- Basic: selling (the same keys as the Sell tab's Settings button)
    { key = "sellWithin", group = "Selling", label = "Sell within", kind = "choice",
      choices = { { value = 2, text = "2 h" }, { value = 8, text = "8 h" }, { value = 24, text = "24 h" } },
      help = "Which of the app's prices to suggest: the one estimated to sell within this time." },
    { key = "priceMode", group = "Selling", label = "Price mode", kind = "choice",
      choices = { { value = "app", text = "App" }, { value = "smart", text = "Smart" },
                  { value = "undercut", text = "Undercut" }, { value = "flip", text = "Flip" } },
      help = "Smart: the app's price, but below the cheapest auction when that is cheaper (never under the floor)." },
    { key = "undercutPercent", group = "Selling", label = "Undercut by", kind = "number", min = 0, max = 50,
      step = 1, unit = "%", help = "0 = by the smallest coin step only." },
    { key = "duration", group = "Selling", label = "Auction duration", kind = "choice",
      choices = function()
          local label = ns.UI and ns.UI.DurationLabel or function(i) return ({ "2 h", "8 h", "24 h" })[i] end
          return { { value = 0, text = "Auto" }, { value = 1, text = label(1) }, { value = 2, text = label(2) },
                   { value = 3, text = label(3) } }
      end,
      help = "Auto: the listing time the app advises for the price used." },
    { key = "market", group = "Selling", label = "Market", kind = "choice", choices = MarketChoices,
      help = "Automatic = this realm and auction house. Choose another only to compare." },
    -- Basic: everyday
    { key = "autoNext", group = "Everyday", label = "Open the next item after Post", kind = "toggle",
      help = "Sell queue: after a post, the next item of the queue opens." },
    { key = "rememberPrices", group = "Everyday", label = "Remember my last price", kind = "toggle",
      help = "Offer again the price you last posted an item at." },
    { key = "hideNoData", group = "Everyday", label = "Hide items with no app price", kind = "toggle",
      help = "Bag list only. Nothing is sold or hidden in your bags." },
    { key = "showDetails", group = "Everyday", label = "Show item details under the decision", kind = "toggle",
      help = "The full market card stays one click away when off." },
    { key = "scannerHouse", group = "Everyday", label = "Scanner: auction house", kind = "choice", scope = "scanner",
      scannerKey = "houseOverride", get = ScannerGet, set = ScannerSet,
      choices = { { value = "auto", text = "Auto" }, { value = "Alliance", text = "Alliance" },
                  { value = "Horde", text = "Horde" }, { value = "Blackwater", text = "Neutral" } },
      help = "Auto = from the auctioneer you talk to." },
    -- Basic: records
    { key = "journalCapture", group = "Records", label = "Decision journal", kind = "toggle",
      set = function(_, value)
          ns.settings.journalCapture = value
          if ns.Journal and ns.Journal.CaptureChanged then
              ns.Journal.CaptureChanged(value)
          end
          return true
      end,
      confirmOff = "New posts will not be recorded, so the app cannot check its advice for them. The records"
          .. " already waiting are kept and still imported. A test run that needs the journal will mark its"
          .. " evidence incomplete.",
      help = "Records each post so the app can check its advice. Same as /pbf journal on|off." },

    -- Advanced: safety limits of the suggested price
    { key = "neverBelowCheapest", group = "Safety limits of the suggested price", level = "advanced",
      label = "Never below the cheapest auction", kind = "toggle",
      consequence = "Changes the price the Sell tab suggests when cheaper units sold since the app's download.",
      help = "When cheaper units sold since the app's download, undercut the cheapest one instead." },
    { key = "maxRaisePercent", group = "Safety limits of the suggested price", level = "advanced",
      label = "... raising the price by at most", kind = "number", min = 0, max = 100, step = 1, unit = "%",
      consequence = "Changes how far above the app's price the Sell tab may suggest.",
      help = "Cap of that raise." },
    { key = "respectFloor", group = "Safety limits of the suggested price", level = "advanced",
      label = "Respect the app's floor price", kind = "toggle",
      consequence = "Off lets the Sell tab suggest prices below the lowest price the app thinks worth posting at.",
      help = "Never suggest less than the lowest price worth posting at." },
    { key = "waitAboveCheapest", group = "Safety limits of the suggested price", level = "advanced",
      label = "Floor above the cheapest auction", kind = "choice",
      choices = { { value = true, text = "Wait" }, { value = false, text = "Post at floor" } },
      consequence = "When the app's floor is above the cheapest other auction, the Sell tab suggests either no"
          .. " price (Wait) or the floor price, behind cheaper units that usually sell first.",
      help = "Was /pbf floorwait. Wait = suggest no price rather than post behind cheaper units." },
    { key = "craftFloor", group = "Safety limits of the suggested price", level = "advanced",
      label = "Never sell crafts below their cost", kind = "toggle",
      consequence = "Off lets the Sell tab suggest prices below what your crafts cost to make.",
      help = "Was /pbf craftfloor. The cost rules come from the app (Settings > Crafting)." },
    { key = "flipPriceDays", group = "Safety limits of the suggested price", level = "advanced",
      label = "Flip resale price offered for", kind = "number", min = 1, max = 60, step = 1, unit = "days",
      help = "After buying from the buy list." },
    { key = "craftRules", group = "Safety limits of the suggested price", level = "advanced", scope = "app",
      label = "Crafting cost rules", kind = "readonly",
      get = function() return ns.CraftCost and ns.CraftCost.Report() or "not loaded" end,
      help = "Set in the app (Settings > Crafting), sent with the prices." },
    -- Advanced: TradeSkillMaster
    { key = "tsmPrices", group = "TradeSkillMaster", level = "advanced", label = "Give TSM the app's prices",
      kind = "toggle", reload = true, help = "Was /pbf tsm on|off. TSM reads the prices once, at load." },
    { key = "tsmMarket", group = "TradeSkillMaster", level = "advanced", label = "TSM market", kind = "choice",
      choices = MarketChoices, reload = true, help = "Was /pbf tsm <market>." },
    -- Advanced: records and evidence
    { key = "eventTrace", group = "Records and evidence", level = "advanced", label = "Event trace",
      kind = "toggle", get = function() return ns.Diag and ns.Diag.On() or false end,
      set = function(_, value) ns.Diag.SetTrace(value) return true end,
      confirmOn = "Every auction house event is recorded in a ring of 300 rows; it fills in minutes and drops"
          .. " the oldest. Meant for a test step or a bug hunt.",
      help = "Was /pbf trace on|off. Last 300 events, kept across reloads." },
    { key = "deConfirm", group = "Records and evidence", level = "advanced", scope = "account",
      label = "Confirmed disenchant evidence", kind = "readonly", experimental = true,
      get = function() return ns.Journal and ns.Journal.DE_CONFIRM and "on" or "off until in-game case J-15" end,
      help = "Experimental, fixed in this version." },
    -- Advanced: Scanner
    { key = "scannerKeepFull", group = "Auction Forever Scanner", level = "advanced", scope = "scanner",
      label = "Full scans kept with every row", kind = "number", min = 1, max = 3, step = 1,
      scannerKey = "keepFullScans", get = ScannerGet, set = ScannerSet,
      help = "Older scans keep only their summary, so the saved file stays small." },
    { key = "scannerTiming", group = "Auction Forever Scanner", level = "advanced", scope = "scanner",
      label = "Server timing", kind = "readonly",
      get = function()
          local parts = {}
          for _, k in ipairs({ "cooldownSeconds", "retrySeconds", "maxWaitSeconds", "reuseSeconds" }) do
              local row = SettingsUI.ScannerSetting(k)
              if row then
                  parts[#parts + 1] = string.format("%s %s", row.label or k, tostring(row.value))
              end
          end
          return #parts > 0 and table.concat(parts, ", ") or "Scanner not loaded"
      end,
      help = "Read only: set by the server's limit (one full scan per 15 min per account)." },
}

-- Groups in page order, per level.
SettingsUI.GROUPS = {
    basic = { "Selling", "Everyday", "Records" },
    advanced = { "Safety limits of the suggested price", "TradeSkillMaster", "Records and evidence",
                 "Auction Forever Scanner" },
}

-- Keys never shown (UI state and internal stores): docs/audit/34 §1.1.
SettingsUI.INTERNAL = { collapsed = true, testPanel = true }

function SettingsUI.RegisterAll()
    for _, def in ipairs(SettingsUI.DEFS) do
        Registry.Register(def)
    end
end
SettingsUI.RegisterAll()

-- -- values --------------------------------------------------------------------------

-- The default of a setting, or nil when it has none here (kept elsewhere).
function SettingsUI.Default(def)
    if def.get or def.kind == "readonly" then
        if def.key == "eventTrace" then
            return false
        end
        if def.scannerKey then
            local row = SettingsUI.ScannerSetting(def.scannerKey)
            return row and row.default
        end
        return nil
    end
    return ns.DEFAULTS[def.key]
end

function SettingsUI.IsChanged(def)
    local default = SettingsUI.Default(def)
    if default == nil or def.kind == "readonly" then
        return false
    end
    local value, state = Registry.Get(def.key)
    if state ~= "ok" then      -- a failed read is never reported as "changed" (P1-102)
        return false
    end
    if def.kind == "toggle" then
        return (value and true or false) ~= (default and true or false)
    end
    return value ~= default
end

-- The definitions of one level and group, in order.
function SettingsUI.Rows(level, group)
    local rows = {}
    for _, def in ipairs(Registry.list) do
        if (def.level or "basic") == level and (def.group or def.section) == group
            and not SettingsUI.INTERNAL[def.key] then
            rows[#rows + 1] = def
        end
    end
    return rows
end

-- The confirmation needed before `value` applies, or nil. PO rule E4
-- (16-12-2026): confirm only disabling the journal, manually enabling the
-- event trace, and disabling it while a running test depends on it (plus
-- Reset and UNKNOWN purchases, elsewhere). Visual preferences, re-enabling
-- the journal and other settings apply at once; their consequence is in
-- their help text. Returns { title, what, howLong, undo, confirmText }.
function SettingsUI.TraceTestRun()
    local TC = ns.TestCenter
    local run = TC and TC.Active and TC.Active()
    if run and run.trace == "set" then
        return run
    end
    return nil
end

function SettingsUI.Confirmation(def, value)
    if def.key == "journalCapture" and value == false then
        return { title = "Stop recording the decision journal?",
                 what = def.confirmOff,
                 howLong = "Until you turn it on again (here or /pbf journal on).",
                 undo = "Turn it on. Posts made while it was off stay unrecorded.",
                 confirmText = "Stop recording the journal" }
    elseif def.key == "eventTrace" and value == true then
        return { title = "Turn on the event trace?",
                 what = def.confirmOn,
                 howLong = "Until you turn it off. A test run turns it on and off by itself; this is a manual switch.",
                 undo = "Turn it off. Rows already recorded stay in the ring until newer ones push them out.",
                 confirmText = "Turn on the event trace" }
    elseif def.key == "eventTrace" and value == false then
        local run = SettingsUI.TraceTestRun()
        if run then
            return { title = "Turn off the event trace during a test?",
                     what = "Test run " .. tostring(run.id) .. " turned it on for its current step; its evidence"
                         .. " will be incomplete from now on.",
                     howLong = "Until the run's next step turns it on again.",
                     undo = "Turn it on again; the gap stays recorded in the run.",
                     confirmText = "Turn off during the test" }
        end
    end
    return nil
end

-- -- reset -----------------------------------------------------------------------------

-- Reset puts settings back to their defaults (PO decisions 16-12-2026):
--  * "basic" resets the Basic settings, "all" every setting of this addon;
--  * the current character's own settings are included (F-E1); other
--    characters keep theirs;
--  * never touched: the journal switch and the event trace (their own
--    controls and tests depend on them), the test panel's place, the
--    Scanner's settings, and every record: evidence, journal, purchase
--    history, counters, the open purchase, logs;
--  * refused while a test run is running, so no setting changes under a
--    test without the player seeing it.
SettingsUI.RESET_KEEP = { journalCapture = true, eventTrace = true, testPanel = true }

local function Copy(v)
    if type(v) ~= "table" then
        return v
    end
    local out = {}
    for k, w in pairs(v) do
        out[k] = Copy(w)
    end
    return out
end

-- The keys a reset of `level` puts back, sorted.
function SettingsUI.ResetKeys(level)
    local keys = {}
    for key in pairs(ns.DEFAULTS) do
        local def = Registry.byKey[key]
        if not SettingsUI.RESET_KEEP[key] and (level == "all" or (def and (def.level or "basic") == "basic")) then
            keys[#keys + 1] = key
        end
    end
    table.sort(keys)
    return keys
end

-- -- reload through the shared check (review P1-A) ------------------------------------
--
-- Every reload button of E goes through the shared reload check of
-- Price Broker (TestCenter: a step that forbids a reload, a post waiting
-- for its dialog, a purchase the game has not answered, guards registered
-- by other addons such as the Scanner's running scan). Fail closed: a check
-- that errors refuses. Returns true (reloading) or false, why.
function SettingsUI.SafeReload()
    local TC = ns.TestCenter
    local check
    if TC and type(TC.SaveEvidence) == "function" then
        local called, ok, why = pcall(TC.SaveEvidence)
        if not called then
            return false, "the reload check failed: " .. tostring(ok)
        end
        return ok and true or false, why
    elseif TC and type(TC.ReloadCheck) == "function" then
        check = TC.ReloadCheck
    elseif TC and type(TC.CanSave) == "function" then
        check = TC.CanSave
    elseif type(AuctionForever_ReloadCheck) == "function" then
        check = AuctionForever_ReloadCheck
    end
    if check then
        local called, ok, why = pcall(check)
        if not called then
            return false, "the reload check failed: " .. tostring(ok)
        elseif not ok then
            return false, why
        end
    end
    if ReloadUI then
        ReloadUI()
    end
    return true
end

-- "Not now: <reason>" for a refused reload.
function SettingsUI.ReloadRefusal(why)
    return "Not now: " .. tostring(why or "a reload is not safe now") .. "."
end

function SettingsUI.ResetBlocked()
    local TC = ns.TestCenter
    local run = TC and TC.Active and TC.Active()
    if run then
        return "Test run " .. tostring(run.id) .. " is running. Pause or finish it first."
    end
    return nil
end

function SettingsUI.ResetText(level)
    level = level or "all"
    local own = {}
    for key in pairs(ns.PER_CHARACTER) do
        own[#own + 1] = key
    end
    table.sort(own)
    local shown = 0
    for _, key in ipairs(SettingsUI.ResetKeys(level)) do
        if not SettingsUI.INTERNAL[key] then
            shown = shown + 1
        end
    end
    return string.format("Puts %d %ssetting(s) back to their defaults, this character's own included (%s)."
        .. " Other characters keep theirs. Not touched: the decision journal switch, the event trace,"
        .. " Scanner settings, and every record (evidence, journal, purchases, counters, logs).",
        shown, level == "basic" and "Basic " or "", table.concat(own, ", "))
end

function SettingsUI.Reset(level)
    level = level or "all"
    local why = SettingsUI.ResetBlocked()
    if why then
        return false, why
    end
    local keys = SettingsUI.ResetKeys(level)
    local mine = ns.db.charSettings and ns.db.charSettings[ns.CharKey()]
    for _, key in ipairs(keys) do
        ns.settings[key] = Copy(ns.DEFAULTS[key])
        if mine then
            mine[key] = nil
        end
    end
    if mine and next(mine) == nil then
        ns.db.charSettings[ns.CharKey()] = nil
    end
    ns.Fire("SETTINGS_CHANGED")
    return true, #keys
end

-- /pbf reset follows the same rule (no edit of Core.lua: the command is
-- wrapped here; every other /pbf command goes to Core.lua unchanged).
-- /pbf reset only says what would be reset; /pbf reset confirm does it.
local coreSlash = SlashCmdList.PRICEBROKERFOREVER
SlashCmdList.PRICEBROKERFOREVER = function(text)
    local word = ((text or ""):lower():gsub("^%s+", ""):gsub("%s+$", ""))
    if word == "reset" then   -- review P1-B option: say what would change, change nothing
        ns.Print(SettingsUI.ResetText("all") .. " Type /pbf reset confirm to do it.")
        return
    elseif word == "reset confirm" then
        local ok, n = SettingsUI.Reset("all")
        ns.Print(ok and ("Settings reset (" .. n .. "), this character's own included. Other characters keep"
            .. " theirs; the journal switch, the event trace and all records are unchanged.") or n)
        return
    end
    return coreSlash(text)
end

-- -- the confirmation dialog (shared with DiagUI.lua) -----------------------------------

-- A modal box over the Auction Forever window. spec = { title, what,
-- howLong, undo, confirmText, cancelText, onConfirm, extra = { lines } }.
-- The confirm button names the action, never "OK" (design system §4.7).
local Dialog = {}
SettingsUI.Dialog = Dialog

function Dialog.Build()
    if Dialog.frame then
        return Dialog.frame
    end
    local parent = (ns.AF and ns.AF.frame) or UIParent
    local f = CreateFrame("Frame", "AuctionForeverDialog", parent)
    f:SetSize(460, 220)
    f:SetPoint("CENTER", parent, "CENTER", 0, 0)
    f:SetFrameStrata("FULLSCREEN_DIALOG")
    f:EnableMouse(true)
    f:SetClampedToScreen(true)
    local bg = f:CreateTexture(nil, "BACKGROUND")
    bg:SetAllPoints()
    local S = ns.Style
    if S then
        bg:SetColorTexture(S.RGB("panel"))
    else
        bg:SetColorTexture(0.09, 0.07, 0.05, 1)
    end
    local edge = f:CreateTexture(nil, "BORDER")
    edge:SetPoint("TOPLEFT", f, "TOPLEFT", 0, 0)
    edge:SetPoint("TOPRIGHT", f, "TOPRIGHT", 0, 0)
    edge:SetHeight(2)
    if S then
        edge:SetColorTexture(S.RGB("gold"))
    end
    f.title = ns.AF.Label(f, S and S.font.heading or "GameFontNormal")
    f.title:SetPoint("TOPLEFT", f, "TOPLEFT", 12, -12)
    f.title:SetWidth(436)
    f.body = ns.AF.Label(f, S and S.font.small or "GameFontHighlightSmall")
    f.body:SetPoint("TOPLEFT", f.title, "BOTTOMLEFT", 0, -8)
    f.body:SetWidth(436)
    f.confirm = ns.AF.Button(f, "", 200, function()
        local spec = Dialog.spec
        Dialog.Hide()
        if spec and spec.onConfirm then
            spec.onConfirm()
        end
    end)
    f.confirm:SetPoint("BOTTOMLEFT", f, "BOTTOMLEFT", 12, 12)
    f.cancel = ns.AF.Button(f, "Cancel", 120, function()
        local spec = Dialog.spec
        Dialog.Hide()
        if spec and spec.onCancel then
            spec.onCancel()
        end
    end)
    f.cancel:SetPoint("BOTTOMRIGHT", f, "BOTTOMRIGHT", -12, 12)
    -- A second choice (e.g. "It did not arrive"), shown only when a spec
    -- has one; never the primary place.
    f.other = ns.AF.Button(f, "", 170, function()
        local spec = Dialog.spec
        Dialog.Hide()
        if spec and spec.onOther then
            spec.onOther()
        end
    end)
    f.other:SetPoint("LEFT", f.confirm, "RIGHT", 8, 0)
    f.other:Hide()
    f:Hide()
    Dialog.frame = f
    return f
end

function Dialog.Lines(spec)
    local lines = {}
    if spec.what then
        lines[#lines + 1] = "What changes: " .. spec.what
    end
    if spec.howLong then
        lines[#lines + 1] = "For how long: " .. spec.howLong
    end
    if spec.undo then
        lines[#lines + 1] = "How to undo: " .. spec.undo
    end
    for _, line in ipairs(spec.extra or {}) do
        lines[#lines + 1] = line
    end
    return lines
end

function Dialog.Show(spec)
    local f = Dialog.Build()
    Dialog.spec = spec
    f.title:SetText(spec.title or "")
    f.body:SetText(table.concat(Dialog.Lines(spec), "\n\n"))
    f.confirm:SetText(spec.confirmText or "Confirm")
    f.cancel:SetText(spec.cancelText or "Cancel")
    f.other:SetText(spec.otherText or "")
    f.other:SetShown(spec.otherText ~= nil)
    f:SetHeight(spec.height or 220)
    f:Show()
    return f
end

function Dialog.Hide()
    if Dialog.frame then
        Dialog.frame:Hide()
    end
    Dialog.spec = nil
end

function Dialog.IsShown()
    return Dialog.frame ~= nil and Dialog.frame:IsShown() and Dialog.spec ~= nil
end

-- -- changing a value from the page ----------------------------------------------------

-- Applies `value` to `def`, after a confirmation when one is needed. The
-- page shows `why` when the value is refused; a refused change leaves the
-- effective value as it was (the registry checks before it writes).
function SettingsUI.Request(def, value, page)
    local function apply()
        local ok, why = Registry.Set(def.key, value)
        SettingsUI.lastResult = { key = def.key, ok = ok and true or false, why = why }
        if page and page.status then
            page.status:SetText(ok and "" or ((ns.Style and ns.Style.StatusText("error", "Refused") or "Refused")
                .. " " .. tostring(def.label) .. ": " .. tostring(why or "")))
        end
        if ok and def.reload then
            SettingsUI.reloadNeeded = true
        end
        if ns.AF then
            ns.AF.Refresh()
        end
        return ok, why
    end
    local spec = SettingsUI.Confirmation(def, value)
    if spec then
        spec.onConfirm = apply
        Dialog.Show(spec)
        return nil, "confirm"
    end
    return apply()
end

-- The next value of a toggle or choice when its button is clicked.
-- nil when the current value cannot be read: nothing is changed then.
function SettingsUI.NextValue(def)
    local value, state = Registry.Get(def.key)
    if state ~= "ok" then
        return nil
    end
    if def.kind == "toggle" then
        return not value
    end
    local choices = Registry.Choices(def)
    local at = 0
    for i, c in ipairs(choices) do
        if c.value == value then
            at = i
        end
    end
    return choices[at % math.max(1, #choices) + 1] and choices[at % #choices + 1].value
end

-- The tags of a row: scope, reload, changed (words, never colour alone).
function SettingsUI.Tags(def)
    local tags = {}
    if def.scope == "character" then
        tags[#tags + 1] = "this character"
    elseif def.scope == "scanner" then
        tags[#tags + 1] = "Scanner"
    elseif def.scope == "app" then
        tags[#tags + 1] = "set in the app"
    else
        tags[#tags + 1] = "all characters"
    end
    if def.reload then
        tags[#tags + 1] = "needs /reload"
    end
    if def.experimental then
        tags[#tags + 1] = "experimental, fixed"
    end
    if SettingsUI.IsChanged(def) then
        tags[#tags + 1] = "changed from default"
    end
    if def.key == "eventTrace" and SettingsUI.TraceTestRun() then
        tags[#tags + 1] = "managed by a test"
    end
    return tags
end

-- -- the page ----------------------------------------------------------------------------

SettingsUI.ROW_HEIGHT = 40
SettingsUI.WIDTH = 540

local function Font(role)
    return ns.Style and ns.Style.font[role] or "GameFontHighlightSmall"
end

function SettingsUI.Build(page)
    page.settingsLevel = "basic"
    page.onlyChanged = false
    page.basicButton = ns.AF.Button(page, "Basic", 80, function() page.settingsLevel = "basic"; SettingsUI.Refresh(page) end)
    page.basicButton:SetPoint("TOPLEFT", page, "TOPLEFT", 4, -4)
    page.advancedButton = ns.AF.Button(page, "Advanced", 90, function()
        page.settingsLevel = "advanced"
        SettingsUI.Refresh(page)
    end)
    page.advancedButton:SetPoint("LEFT", page.basicButton, "RIGHT", 4, 0)
    page.changedButton = ns.AF.Button(page, "Show only changed", 140, function()
        page.onlyChanged = not page.onlyChanged
        SettingsUI.Refresh(page)
    end)
    page.changedButton:SetPoint("LEFT", page.advancedButton, "RIGHT", 12, 0)
    page.summary = ns.AF.Label(page, Font("muted"))
    page.summary:SetPoint("LEFT", page.changedButton, "RIGHT", 10, 0)
    page.summary:SetWidth(180)
    page.status = ns.AF.Label(page, Font("small"))
    page.status:SetPoint("TOPLEFT", page.basicButton, "BOTTOMLEFT", 0, -6)
    page.status:SetWidth(SettingsUI.WIDTH)

    local scroll = CreateFrame("ScrollFrame", nil, page, "UIPanelScrollFrameTemplate")
    scroll:SetPoint("TOPLEFT", page, "TOPLEFT", 4, -48)
    -- ends above the three-line note at the bottom (S1 rc4 layout check)
    scroll:SetPoint("BOTTOMRIGHT", page, "BOTTOMRIGHT", -26, 52)
    local child = CreateFrame("Frame", nil, scroll)
    child:SetSize(SettingsUI.WIDTH, 10)
    scroll:SetScrollChild(child)
    page.scroll, page.child = scroll, child
    page.rows, page.headers = {}, {}

    page.reset = ns.AF.Button(page, "Reset Basic...", 130, function() SettingsUI.AskReset(page) end)
    page.reset:SetPoint("BOTTOMRIGHT", page, "BOTTOMRIGHT", -4, 6)
    page.reload = ns.AF.Button(page, "Reload now", 100, function()
        local ok, why = SettingsUI.SafeReload()
        if not ok then
            page.status:SetText(SettingsUI.ReloadRefusal(why))
        end
    end)
    page.reload:SetPoint("RIGHT", page.reset, "LEFT", -8, 0)
    page.note = ns.AF.Label(page, Font("muted"))
    page.note:SetPoint("BOTTOMLEFT", page, "BOTTOMLEFT", 4, 10)
    page.note:SetWidth(300)
end

-- A row, reused between refreshes.
local function Row(page, i)
    local row = page.rows[i]
    if row then
        return row
    end
    local child = page.child
    row = CreateFrame("Frame", nil, child)
    row:SetSize(SettingsUI.WIDTH, SettingsUI.ROW_HEIGHT)
    row.label = ns.AF.Label(row, Font("body"))
    row.label:SetPoint("TOPLEFT", row, "TOPLEFT", 0, 0)
    row.label:SetWidth(200)
    row.button = ns.AF.Button(row, "", 140, function()
        local value = SettingsUI.NextValue(row.def)
        if value == nil then
            SettingsUI.lastResult = { key = row.def.key, ok = false, why = "unreadable" }
            page.status:SetText("Refused " .. tostring(row.def.label)
                .. ": the current value could not be read; nothing was changed.")
            return
        end
        SettingsUI.Request(row.def, value, page)
    end)
    row.button:SetPoint("TOPLEFT", row, "TOPLEFT", 206, 2)
    row.edit = CreateFrame("EditBox", nil, row, "InputBoxTemplate")
    row.edit:SetSize(60, 20)
    row.edit:SetAutoFocus(false)
    row.edit:SetPoint("TOPLEFT", row, "TOPLEFT", 212, 2)
    row.edit:SetScript("OnEnterPressed", function(self)
        self:ClearFocus()
        local value = tonumber(self:GetText())
        local ok = SettingsUI.Request(row.def, value, page)
        if ok == false then
            self:SetText(tostring(Registry.Get(row.def.key) or ""))
        end
    end)
    row.edit:SetScript("OnEscapePressed", function(self)
        self:ClearFocus()
        self:SetText(tostring(Registry.Get(row.def.key) or ""))
    end)
    row.unit = ns.AF.Label(row, Font("small"))
    row.unit:SetPoint("LEFT", row.edit, "RIGHT", 6, 0)
    row.value = ns.AF.Label(row, Font("small"))
    row.value:SetPoint("TOPLEFT", row, "TOPLEFT", 206, 0)
    row.value:SetWidth(334)
    row.tags = ns.AF.Label(row, Font("muted"))
    row.tags:SetPoint("TOPLEFT", row, "TOPLEFT", 352, 0)
    row.tags:SetWidth(188)
    row.help = ns.AF.Label(row, Font("muted"))
    row.help:SetPoint("TOPLEFT", row.label, "BOTTOMLEFT", 0, -3)
    row.help:SetWidth(SettingsUI.WIDTH)
    page.rows[i] = row
    return row
end

local function Header(page, i)
    local h = page.headers[i]
    if not h then
        h = ns.AF.Label(page.child, Font("heading"))
        h:SetWidth(SettingsUI.WIDTH)
        page.headers[i] = h
    end
    return h
end

function SettingsUI.FillRow(row, def)
    row.def = def
    row.label:SetText(def.label)
    local readonly = def.kind == "readonly"
    local number = def.kind == "number"
    row.button:SetShown(not readonly and not number)
    row.edit:SetShown(number)
    row.unit:SetShown(number)
    row.value:SetShown(readonly)
    if readonly then
        row.value:SetText(Registry.Text(def))
    elseif number then
        if not (row.edit.HasFocus and row.edit:HasFocus()) then
            local v, state = Registry.Get(def.key)
            row.edit:SetText(state == "ok" and v ~= nil and tostring(v) or Registry.Text(def))
        end
        row.unit:SetText(def.unit or "")
    else
        row.button:SetText(Registry.Text(def))
    end
    row.tags:SetShown(not readonly)
    row.tags:SetText(table.concat(SettingsUI.Tags(def), " · "))
    local help = def.help or ""
    if def.consequence then
        help = help .. " " .. def.consequence
    end
    row.help:SetText(help)
end

function SettingsUI.Refresh(page)
    if not page.child then
        return
    end
    local level = page.settingsLevel
    if level == "basic" then
        page.basicButton:LockHighlight()
        page.advancedButton:UnlockHighlight()
    else
        page.advancedButton:LockHighlight()
        page.basicButton:UnlockHighlight()
    end
    page.changedButton:SetText(page.onlyChanged and "Show all" or "Show only changed")
    local changed = 0
    for _, def in ipairs(Registry.list) do
        if not SettingsUI.INTERNAL[def.key] and SettingsUI.IsChanged(def) then
            changed = changed + 1
        end
    end
    page.summary:SetText(string.format("%d setting(s) differ from their default", changed))
    for _, r in ipairs(page.rows) do
        r:Hide()
    end
    for _, h in ipairs(page.headers) do
        h:Hide()
    end
    local y, n, nh = 0, 0, 0
    page.shown, page.rowByKey = {}, {}
    for _, group in ipairs(SettingsUI.GROUPS[level]) do
        local defs = {}
        for _, def in ipairs(SettingsUI.Rows(level, group)) do
            if not page.onlyChanged or SettingsUI.IsChanged(def) then
                defs[#defs + 1] = def
            end
        end
        if #defs > 0 then
            nh = nh + 1
            local h = Header(page, nh)
            h:ClearAllPoints()
            h:SetPoint("TOPLEFT", page.child, "TOPLEFT", 0, -y)
            h:SetText(group)
            h:Show()
            y = y + 22
            for _, def in ipairs(defs) do
                n = n + 1
                local row = Row(page, n)
                row:ClearAllPoints()
                row:SetPoint("TOPLEFT", page.child, "TOPLEFT", 0, -y)
                SettingsUI.FillRow(row, def)
                row:Show()
                page.shown[#page.shown + 1] = def.key
                page.rowByKey[def.key] = row
                y = y + SettingsUI.ROW_HEIGHT
            end
            y = y + 8
        end
    end
    page.child:SetHeight(math.max(10, y))
    page.reset:SetText(level == "basic" and "Reset Basic..." or "Reset all...")
    page.reload:SetShown(SettingsUI.reloadNeeded == true)
    page.note:SetText(SettingsUI.reloadNeeded and "A changed setting needs /reload to take effect."
        or ("Quick selling settings are also in the gear menu of the " .. (ns.TabLabel and ns.TabLabel("sell")
            or "Sell") .. " tab. Slash commands keep working (/pbf floorwait, /pbf tsm ...)."))
end

function SettingsUI.AskReset(page)
    local level = page.settingsLevel == "basic" and "basic" or "all"
    local blocked = SettingsUI.ResetBlocked()
    if blocked then
        page.status:SetText((ns.Style and ns.Style.StatusText("error", "Refused") or "Refused") .. " " .. blocked)
        return false
    end
    Dialog.Show({
        title = level == "basic" and "Reset the Basic settings?" or "Reset all settings?",
        what = SettingsUI.ResetText(level),
        howLong = "At once.",
        undo = "There is no undo: set the values again by hand.",
        confirmText = level == "basic" and "Reset Basic settings" or "Reset all settings",
        onConfirm = function()
            local ok, why = SettingsUI.Reset(level)
            if not ok then
                page.status:SetText((ns.Style and ns.Style.StatusText("error", "Refused") or "Refused") .. " " .. why)
            end
            SettingsUI.Refresh(page)
        end,
    })
    return true
end

ns.AF.ReplaceSection("settings", "Settings", 40, SettingsUI.Build, SettingsUI.Refresh)
