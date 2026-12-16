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

-- `confirm` = the consequence shown before a consequential change applies
-- (mockup E8): what changes, what does not, what is recorded.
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
    -- (tabLabels is registered by AFWindow.lua, group Display -> Everyday)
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
      confirm = "Changes the price the Sell tab suggests when cheaper units sold since the app's download.",
      help = "When cheaper units sold since the app's download, undercut the cheapest one instead." },
    { key = "maxRaisePercent", group = "Safety limits of the suggested price", level = "advanced",
      label = "... raising the price by at most", kind = "number", min = 0, max = 100, step = 1, unit = "%",
      confirm = "Changes how far above the app's price the Sell tab may suggest.",
      help = "Cap of that raise." },
    { key = "respectFloor", group = "Safety limits of the suggested price", level = "advanced",
      label = "Respect the app's floor price", kind = "toggle",
      confirm = "Off lets the Sell tab suggest prices below the lowest price the app thinks worth posting at.",
      help = "Never suggest less than the lowest price worth posting at." },
    { key = "waitAboveCheapest", group = "Safety limits of the suggested price", level = "advanced",
      label = "Floor above the cheapest auction", kind = "choice",
      choices = { { value = true, text = "Wait" }, { value = false, text = "Post at floor" } },
      confirm = "When the app's floor is above the cheapest other auction, the Sell tab suggests either no"
          .. " price (Wait) or the floor price, behind cheaper units that usually sell first.",
      help = "Was /pbf floorwait. Wait = suggest no price rather than post behind cheaper units." },
    { key = "craftFloor", group = "Safety limits of the suggested price", level = "advanced",
      label = "Never sell crafts below their cost", kind = "toggle",
      confirm = "Off lets the Sell tab suggest prices below what your crafts cost to make.",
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
    local tabs = Registry.byKey.tabLabels
    if tabs then
        tabs.group = "Everyday"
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
    local value = Registry.Get(def.key)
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

-- The consequence to confirm before `value` applies, or nil (mockup E8).
function SettingsUI.Confirmation(def, value)
    if def.kind == "toggle" then
        if value and def.confirmOn then
            return def.confirmOn
        elseif not value and def.confirmOff then
            return def.confirmOff
        end
    end
    return def.confirm
end

-- -- reset -----------------------------------------------------------------------------

-- What Reset puts back (docs/audit/34 F-E1): the shared settings and the
-- current character's own ones (PO decision 16-12-2026: Reset means
-- everything for the character in use; before, /pbf reset kept the
-- character's four). Never touched: other characters, the Scanner, test
-- runs, the journal, logs. `withCharacter` = false keeps the old meaning
-- for tests and comparison only.
function SettingsUI.ResetText(withCharacter)
    if withCharacter == nil then
        withCharacter = true
    end
    local own = {}
    for key in pairs(ns.PER_CHARACTER) do
        own[#own + 1] = key
    end
    table.sort(own)
    return withCharacter
        and ("Resets the shared settings and this character's own (" .. table.concat(own, ", ")
            .. "). Other characters keep theirs. Scanner settings, test runs, journal and logs are not touched.")
        or ("Resets the shared settings. This character's own (" .. table.concat(own, ", ")
            .. ") are kept. Scanner settings, test runs, journal and logs are not touched.")
end

function SettingsUI.Reset(withCharacter)
    if withCharacter == nil then
        withCharacter = true
    end
    local db = ns.db
    local keepTrace = db.settings.eventTrace
    db.settings = {}
    if withCharacter and db.charSettings then
        db.charSettings[ns.CharKey()] = nil
    end
    ns.InitDB()
    ns.db.settings.eventTrace = keepTrace   -- the trace has its own control
    ns.Fire("SETTINGS_CHANGED")
    return true
end

-- /pbf reset follows the same rule (no edit of Core.lua: the command is
-- wrapped here; every other /pbf command goes to Core.lua unchanged).
local coreSlash = SlashCmdList.PRICEBROKERFOREVER
SlashCmdList.PRICEBROKERFOREVER = function(text)
    if ((text or ""):lower():gsub("^%s+", ""):gsub("%s+$", "")) == "reset" then
        SettingsUI.Reset(true)
        ns.Print("Settings reset, this character's own included. " .. "Other characters keep theirs.")
        return
    end
    return coreSlash(text)
end
