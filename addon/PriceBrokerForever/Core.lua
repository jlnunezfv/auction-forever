-- Price Broker Forever: core (saved data, settings, events, helpers).
--
-- Two kinds of data, in two different places, so neither can overwrite the
-- other:
--   * PriceBrokerForeverDB (SavedVariables, written by WoW): this addon's own
--     settings, the last price used per item, the log of posted auctions
--     (with their deposit), the log of purchases and each character's
--     inventory (bags, bank, mail), and the recipes and vendor prices seen
--     in the game (Crafting.lua). The app only reads it.
--   * PriceBrokerForeverGold (SavedVariables too, Ledger.lua): every change
--     of each character's gold with its source, for the app's Gold page.
--   * PriceBrokerForever_AppData (the addon folder PriceBrokerForever_Data,
--     written by the Auction Forever desktop app): recommended prices and
--     the buy list (with the materials of the app's craft list).
-- WoW reads both only when you log in or type /reload.
local addonName, ns = ...

ns.TITLE = "Price Broker Forever"
local GetMetadata = (C_AddOns and C_AddOns.GetAddOnMetadata) or GetAddOnMetadata
ns.VERSION = (GetMetadata and GetMetadata(addonName, "Version")) or "unknown"
-- Build identity (10G.4-B): the short commit the build workflow writes into
-- the .toc ("## X-Build"); "dev" for a copy not built by the workflow. It
-- tells apart builds of one version (S1 could not prove rc4 from files).
local function Meta(name, field)
    if not GetMetadata then
        return nil
    end
    local ok, value = pcall(GetMetadata, name, field)   -- some clients error for a missing addon
    return ok and value or nil
end
local function BuildOf(name)
    local b = Meta(name, "X-Build")
    return (type(b) == "string" and b ~= "") and b or "dev"
end
ns.BUILD = BuildOf(addonName)
-- The Scanner's build, for the diagnostics report (nil: not installed)
function ns.ScannerBuild()
    local v = Meta("AuctionForeverScanner", "Version")
    return v and (tostring(v) .. " build " .. BuildOf("AuctionForeverScanner")) or nil
end
-- Layout of PriceBrokerForeverDB. Raise it when the layout changes.
ns.DB_VERSION = 1
-- Posted auctions kept in the log.
ns.MAX_LOG = 500

-- Sell-time targets the app computes prices for (hours).
ns.SELL_WITHIN = { 2, 8, 24 }

ns.DEFAULTS = {
    -- Which recommended price to use: the one that sells within this many
    -- hours (2, 8 or 24; the app's model aims at an 80 % chance).
    sellWithin = 8,
    -- Auction duration index (1, 2 or 3: the three durations of the game).
    -- 0 = Auto: the listing time the app recommends for the price used
    -- (lowest expected cost of posting again), else the shortest duration
    -- that covers "Sell within".
    duration = 0,
    -- How the suggested price is chosen:
    --   "app"      the app's recommended price as it is;
    --   "smart"    the app's price, but undercut the cheapest competing
    --              auction when it is cheaper (never below the floor);
    --   "undercut" always undercut the cheapest competing auction;
    --   "flip"     the original target of a flip (the resale price of the
    --              buy list entry you bought the item with), only while the
    --              app's recent sales still support it (report 45, decision
    --              12; Data:FlipCheck), else as "smart".
    priceMode = "smart",
    -- A flip's resale price is offered for this many days after the purchase.
    flipPriceDays = 14,
    -- Undercut by this percentage (0 = by the smallest coin step only).
    undercutPercent = 0,
    -- Every mode: when the cheapest competing auction is dearer than the
    -- suggested price (cheaper ones sold since the app's last download),
    -- undercut it instead, so you never sell below everybody else ...
    neverBelowCheapest = true,
    -- ... raising the price by at most this percentage.
    maxRaisePercent = 50,
    -- Never suggest less than the app's floor price (the lowest price worth
    -- posting at, from the app).
    respectFloor = true,
    -- ... and when that floor is above the cheapest other auction, suggest no
    -- price ("Wait") instead of posting behind cheaper units (/pbf floorwait).
    waitAboveCheapest = true,
    -- Market to read prices from: "auto" (this realm and auction house) or a
    -- market key such as "pve_horde".
    market = "auto",
    -- Bag list: hide items the app has no price for.
    hideNoData = false,
    -- Bag list: collapsed item classes, by class ID.
    collapsed = {},
    -- Remember the last price you posted an item at and offer it again.
    rememberPrices = true,
    -- Give TradeSkillMaster the app's prices (TSM.lua, through the bridge
    -- addon OribosExchange): /pbf tsm on|off.
    tsmPrices = true,
    -- Market of the prices TSM gets: "auto" (this realm's server type and
    -- your own faction) or a market key such as "pve_horde" (/pbf tsm <key>).
    tsmMarket = "auto",
    -- Never suggest less than the crafting cost of an item plus the AH costs
    -- (CraftCost.lua; the rules come from the app): /pbf craftfloor on|off.
    craftFloor = true,
    -- Sell tab (2.0.0): show the full card of the item (Details) under the
    -- decision and Why lines.
    showDetails = false,
    -- Sell tab: after a Post, open the next item of the sell queue.
    autoNext = true,
    -- 10G.2-B: the test panel: docked beside the auction house or detached
    -- (x, y: its top-left corner), collapsed to its title strip or not.
    testPanel = { detached = false, collapsed = false },
    -- PR 6: write a decision journal record for every post (/pbf journal
    -- off|on). Off only stops new records: the waiting ones stay, are still
    -- imported by the app and removed only once it has stored them.
    journalCapture = true,
}

-- Settings kept per character (2.0.0): each character remembers its own
-- market, price mode, undercut and sell-within time (db.charSettings).
ns.PER_CHARACTER = { market = true, priceMode = true, undercutPercent = true, sellWithin = true }

function ns.CharKey()
    local name = UnitName and UnitName("player") or "?"
    local realm = GetRealmName and GetRealmName() or "?"
    return (name or "?") .. "-" .. (realm or "?")
end

local function IsSecret(value)
    return issecretvalue ~= nil and issecretvalue(value) or false
end

function ns.Readable(value)
    if IsSecret(value) then
        return nil
    end
    return value
end

function ns.Print(message)
    print("|cff4fc3f7Price Broker Forever:|r " .. message)
end

local function CopyDefault(value)
    if type(value) ~= "table" then
        return value
    end
    local copy = {}
    for k, v in pairs(value) do
        copy[k] = CopyDefault(v)
    end
    return copy
end

function ns.InitDB()
    if type(PriceBrokerForeverDB) ~= "table" then
        PriceBrokerForeverDB = {}
    end
    local db = PriceBrokerForeverDB
    db.version = ns.DB_VERSION
    db.settings = db.settings or {}
    for key, value in pairs(ns.DEFAULTS) do
        if db.settings[key] == nil then
            db.settings[key] = CopyDefault(value)
        end
    end
    -- Last price per item key (see ns.ItemKeyString): { price = copper, at = time }.
    db.lastPrices = db.lastPrices or {}
    -- Posted auctions, newest last.
    db.postLog = db.postLog or {}
    -- Purchases made in the Broker Buy tab, newest last (Buy.lua).
    db.buyLog = db.buyLog or {}
    -- What each character holds (Inventory.lua), by "Name-Realm".
    db.inventory = db.inventory or {}
    -- This character's own settings (ns.PER_CHARACTER), over the shared ones.
    db.charSettings = db.charSettings or {}
    local mine = db.charSettings[ns.CharKey()]
    if type(mine) == "table" then
        for key in pairs(ns.PER_CHARACTER) do
            if mine[key] ~= nil then
                db.settings[key] = mine[key]
            end
        end
    end
    ns.db = db
    ns.settings = db.settings
end

function ns.Setting(key)
    return ns.settings[key]
end

function ns.SetSetting(key, value)
    ns.settings[key] = value
    if ns.PER_CHARACTER[key] and ns.db then
        local all = ns.db.charSettings
        all[ns.CharKey()] = all[ns.CharKey()] or {}
        all[ns.CharKey()][key] = value
    end
    ns.Fire("SETTINGS_CHANGED", key)
end

-- The settings in a few words, for the summary next to the gear button:
-- "Smart, 8 h, duration Auto, undercut 0 %".
function ns.SettingsSummary(settings)
    settings = settings or ns.settings
    local modes = { smart = "Smart", app = "App", undercut = "Undercut", flip = "Flip" }
    local duration = (settings.duration or 0) == 0 and "Auto"
        or (ns.UI and ns.UI.DurationLabel(settings.duration)) or tostring(settings.duration)
    local parts = {
        modes[settings.priceMode] or tostring(settings.priceMode),
        (settings.sellWithin or 8) .. " h",
        "duration " .. duration,
    }
    if (settings.undercutPercent or 0) > 0 then
        parts[#parts + 1] = "undercut " .. settings.undercutPercent .. " %"
    end
    return table.concat(parts, ", ")
end

-- The one load line every addon of Auction Forever prints (2.0.0):
-- "<Title> v<version> (build <id>) loaded - <status> - <status>." (build: 10G.4-B)
function ns.LoadLine(title, version, parts, build)
    local text = "|cff4fc3f7" .. title .. "|r v" .. tostring(version)
        .. (build and (" (build " .. tostring(build) .. ")") or "") .. " loaded"
    for _, part in ipairs(parts or {}) do
        if part and part ~= "" then
            text = text .. " - " .. part
        end
    end
    return text .. "."
end

-- A marker in both diagnostic rings (/pbf mark, and the start and stop of a
-- Test Center run). The app counts it once, from the buy trace (10G.2-A).
function ns.Mark(note)
    ns.Buy.Trace("mark", { note = note })
    ns.Diag.Record("mark", note)
end

-- Money -----------------------------------------------------------------------

-- "12g 34s 56c" (no colours, used in tests and chat).
function ns.MoneyText(copper)
    if not copper then
        return "-"
    end
    copper = math.floor(copper + 0.5)
    local gold = math.floor(copper / 10000)
    local silver = math.floor(copper / 100) % 100
    local cop = copper % 100
    local parts = {}
    if gold > 0 then
        parts[#parts + 1] = gold .. "g"
    end
    if silver > 0 or (gold > 0 and cop > 0) then
        parts[#parts + 1] = silver .. "s"
    end
    if cop > 0 or #parts == 0 then
        parts[#parts + 1] = cop .. "c"
    end
    return table.concat(parts, " ")
end

-- Money with coin icons where the game offers them.
function ns.MoneyString(copper)
    if not copper then
        return "-"
    end
    if GetMoneyString then
        return GetMoneyString(math.floor(copper + 0.5), true)
    end
    return ns.MoneyText(copper)
end

-- Smallest price step the auction house accepts (1 copper, or 1 silver on
-- clients that do not support copper values).
function ns.PriceStep()
    if C_AuctionHouse and C_AuctionHouse.SupportsCopperValues
        and not C_AuctionHouse.SupportsCopperValues() then
        return 100
    end
    return 1
end

function ns.RoundPrice(copper)
    if not copper then
        return nil
    end
    local step = ns.PriceStep()
    local value = math.floor(copper / step + 0.5) * step
    if value < step then
        value = step
    end
    return value
end

function ns.FormatAge(seconds)
    if not seconds or seconds < 0 then
        return "?"
    end
    if seconds < 3600 then
        return string.format("%d min", math.floor(seconds / 60))
    end
    if seconds < 86400 * 2 then
        return string.format("%.1f h", seconds / 3600)
    end
    return string.format("%d days", math.floor(seconds / 86400))
end

-- Tiny callback system between the files -------------------------------------

local listeners = {}

function ns.On(name, callback)
    listeners[name] = listeners[name] or {}
    table.insert(listeners[name], callback)
end

function ns.Fire(name, ...)
    for _, callback in ipairs(listeners[name] or {}) do
        callback(...)
    end
end

-- Game events ------------------------------------------------------------------

local eventFrame = CreateFrame("Frame")
ns.eventFrame = eventFrame
ns.ahOpen = false
local handlers = {}

-- Several files can listen to the same game event.
local registered = {}

-- Returns whether the game accepted the event (the Test Center records
-- what it cannot capture, 10G.2-B review P0-100).
function ns.RegisterEvent(event, handler)
    if not handlers[event] then
        handlers[event] = {}
        -- pcall: an event this version of the game does not have (the
        -- diagnostics trace lists many) must not stop the addon loading
        registered[event] = pcall(eventFrame.RegisterEvent, eventFrame, event) and true or false
    end
    table.insert(handlers[event], handler)
    return registered[event]
end

eventFrame:SetScript("OnEvent", function(_, event, ...)
    for _, handler in ipairs(handlers[event] or {}) do
        handler(event, ...)
    end
end)

ns.RegisterEvent("ADDON_LOADED", function(_, loaded)
    if loaded == addonName then
        ns.InitDB()
        ns.Fire("DB_READY")
        print(ns.LoadLine(ns.TITLE, ns.VERSION, ns.LoadParts(), ns.BUILD))
        local problem = ns.Data:Problem()
        if problem then
            ns.Print("|cffff6060" .. problem .. "|r")
        end
    elseif loaded == "Blizzard_AuctionHouseUI" then
        ns.Fire("AH_UI_LOADED")
    end
end)

-- What the load line says after "loaded": the age and market of the app's
-- prices, the sell queue and the buy list of this market; /pbf has the rest.
function ns.LoadParts()
    local parts = {}
    local app = ns.Data:App()
    if ns.Data:Problem() then
        parts[#parts + 1] = "|cffff6060no app prices|r"
    else
        -- PR A0: the age of the current market's newest scan behind its prices
        local age, kind = ns.Data:MarketAge()
        local text = "prices " .. ns.Data.AgeWords(age, kind) .. " (" .. ns.Data.MarketName((ns.Data:CurrentMarket())) .. ")"
        parts[#parts + 1] = ns.Data.AgeStale(age, 86400) and ("|cffff8040" .. text .. "|r") or text
        if ns.Queue then
            local n = #ns.Queue.AppEntries()
            parts[#parts + 1] = n > 0 and string.format("sell queue %d item%s", n, n == 1 and "" or "s")
                or "sell queue empty"
        end
        if ns.Buy then
            parts[#parts + 1] = "buy list " .. #ns.Buy.List()
        end
    end
    parts[#parts + 1] = ns.SettingsSummary()
    if ns.Journal then
        parts[#parts + 1] = ns.Journal.LoadPart()   -- only at 75 % full or more (PR 6)
    end
    if ns.TabLabel then
        -- 10G.2 S1: the load line names the auction house tabs (AF-Sell, AF-Buy).
        parts[#parts + 1] = "tabs " .. ns.TabLabel("sell") .. " / " .. ns.TabLabel("buy")
    end
    parts[#parts + 1] = "/pbf for details"
    return parts
end

ns.RegisterEvent("AUCTION_HOUSE_SHOW", function()
    ns.ahOpen = true
    local market, how = ns.Data:CurrentMarket()
    ns.Print(string.format("Auction house open: using %s prices (%s).", ns.Data.MarketName(market),
        how == "manual" and "chosen by you" or "automatic"))
    ns.Fire("AH_SHOW")
end)

ns.RegisterEvent("AUCTION_HOUSE_CLOSED", function()
    ns.ahOpen = false
    ns.Fire("AH_CLOSED")
end)

SLASH_PRICEBROKERFOREVER1 = "/pbf"
SLASH_PRICEBROKERFOREVER2 = "/pricebroker"
SlashCmdList.PRICEBROKERFOREVER = function(text)
    text = (text or ""):lower()
    if text == "status" or text == "" then
        print(ns.LoadLine(ns.TITLE, ns.VERSION, ns.LoadParts(), ns.BUILD))
        for _, line in ipairs(ns.Data:LoadReport()) do
            ns.Print(line)
        end
        if ns.Queue then
            ns.Print(ns.Queue.Report())
        end
        if ns.Crafting then
            ns.Print(ns.Crafting.Report())
        end
        ns.Print(ns.CraftCost.Report())
        ns.Print(ns.TSM.Report())
        if ns.Ledger and ns.Ledger.db then
            ns.Print(ns.Ledger.LoadReport())
        end
        ns.Print("Open the auction house and click the \"" .. ns.TabLabel("sell") .. "\" tab, or type /af for the"
            .. " Auction Forever window (tests, diagnostics, settings). /pbf reset puts the settings back to their defaults.")
    elseif text == "gold" or text == "ledger" then
        for _, line in ipairs(ns.Ledger.SessionReport()) do
            ns.Print(line)
        end
        ns.Print(ns.Ledger.LoadReport())
    elseif text == "inventory" or text == "inv" then
        ns.Print(ns.Inventory:Report())
    elseif text == "crafting" or text == "craft" then
        ns.Print(ns.Crafting.Report())
        if #ns.Crafting:RemindCraftList(nil) == 0 then
            ns.Print("Craft list: empty (add recipes on the app's Crafting page, then Send to addon).")
        end
        if ns.Crafting:Scan() == nil then
            ns.Print("Open a profession window to record its recipes; talk to a vendor to record its prices.")
        end
    elseif text == "floorwait" then
        ns.settings.waitAboveCheapest = ns.settings.waitAboveCheapest == false
        ns.Fire("SETTINGS_CHANGED")
        ns.Print(ns.settings.waitAboveCheapest
            and "Floor above the cheapest auction: suggest Wait (no price)."
            or "Floor above the cheapest auction: suggest the floor price.")
    elseif text == "craftfloor" or text:match("^craftfloor ") then
        local arg = text:match("^craftfloor%s+(%S+)")
        if arg == "on" or arg == "off" then
            ns.settings.craftFloor = arg == "on"
            ns.Fire("SETTINGS_CHANGED")
        end
        ns.Print(ns.CraftCost.Report())
        if not arg then
            ns.Print("/pbf craftfloor on|off. The rules (cost when crafted, today's cost, margin, deposit, Wait) are in the app: Settings, Crafting.")
        end
    elseif text == "tsm" or text:match("^tsm ") then
        local arg = text:match("^tsm%s+(%S+)")
        if arg == "on" or arg == "off" then
            ns.settings.tsmPrices = arg == "on"
            ns.Print("TSM prices are now " .. arg .. ". Type /reload so TSM reads them again.")
        elseif arg then
            ns.settings.tsmMarket = arg
            ns.Print("TSM prices now come from the " .. (arg == "auto" and "automatic"
                or ns.Data.MarketName(arg)) .. " market. Type /reload so TSM reads them again.")
        end
        ns.Print(ns.TSM.Report())
        if not arg then
            ns.Print("/pbf tsm on|off, /pbf tsm auto, /pbf tsm <market such as pve_horde>.")
        end
    elseif text == "mark" or text:match("^mark ") then
        -- a marker in the buy trace, to line a manual test up with the logs
        local note = text:match("^mark%s+(.+)$") or ""
        ns.Mark(note)
        ns.Print("Marked: " .. (note ~= "" and note or "(no name)") .. ". /pbf trace shows the last steps.")
    elseif text == "buy" or text:match("^buy ") then
        -- what happened to a Broker Buy purchase with no known outcome
        local outcome = text:match("^buy%s+(%S+)")
        local confirm = text:match("^buy%s+%S+%s+confirm$") ~= nil
        local o = ns.Buy.OpenPurchase()
        if not outcome then
            ns.Print(o and string.format("Open purchase: %d x %s (%s). Check your bags and mail, then"
                .. " /pbf buy bought or /pbf buy failed.", o.quantity or 0, o.name or "?", o.unknown or "waiting")
                or "No purchase is waiting to be resolved.")
            if ns.Intent then   -- report 45 B2a: the id the app's "Installation for automatic purchases" lists
                ns.Print("This installation: " .. tostring(ns.Intent.Install()) .. ". " .. ns.Intent.StatusLine())
            end
        else
            local _, message = ns.Buy.Resolve(outcome, nil, confirm)
            ns.Print(message)
        end
    elseif text == "journal on" or text == "journal off" then
        ns.settings.journalCapture = text == "journal on"
        if ns.Journal and ns.Journal.CaptureChanged then
            ns.Journal.CaptureChanged(ns.settings.journalCapture)
        end
        ns.Print(ns.settings.journalCapture and "Decision journal: recording your posts again."
            or "Decision journal: new posts are no longer recorded. The records already waiting"
            .. " are kept and still imported by the app (/pbf journal on to record again).")
    elseif text == "journal" then
        for _, line in ipairs(ns.Journal.StatusLines()) do
            ns.Print(line)
        end
    elseif text == "diag" then
        for _, line in ipairs(ns.Diag.Lines()) do
            ns.Print(line)
        end
    elseif text == "diag post" then
        for _, line in ipairs(ns.Diag.PostLines()) do
            ns.Print(line)
        end
    elseif text == "trace on" or text == "trace off" then
        ns.Diag.SetTrace(text == "trace on")
        ns.Print("Event trace " .. (text == "trace on" and ("ON: every auction house event and every post/buy"
            .. " call is recorded (last " .. ns.Diag.MAX_EVENTS .. "). /pbf events shows them; /pbf trace off stops.")
            or "off."))
    elseif text == "events" then
        for _, line in ipairs(ns.Diag.EventLines(15)) do
            ns.Print(line)
        end
    elseif text == "trace" then
        local log = ns.db.buyTrace or {}
        ns.Print(string.format("Buy trace: %d entries (newest last).", #log))
        for i = math.max(1, #log - 9), #log do
            local r = log[i]
            ns.Print(string.format("%s %s%s%s%s%s", date("%H:%M:%S", r.at or 0), r.ev or "?",
                r.item and (" item " .. r.item) or "", r.qty and (" x" .. r.qty) or "",
                r.total and (" total " .. ns.MoneyText(r.total)) or "",
                (r.note or r.why) and (" - " .. (r.note or r.why)) or ""))
        end
    elseif text == "reset" then
        ns.db.settings = {}
        ns.InitDB()
        ns.Fire("SETTINGS_CHANGED")
        ns.Print("Settings reset.")
    else
        ns.Print("Commands: /pbf (status), /pbf gold (gold earned and spent this session, by source), /pbf inventory (read your bags now), /pbf crafting (recipes and vendor prices recorded), /pbf floorwait (floor above the cheapest auction: wait or post at the floor), /pbf craftfloor (never sell crafts below their cost), /pbf tsm (the app's prices in TradeSkillMaster), /pbf mark <test> (marker for a manual test), /pbf trace (last purchase steps), /pbf buy bought|failed (resolve a purchase with no known outcome), /pbf journal [on|off] (the decision journal), /pbf diag (what is loaded and pending), /pbf diag post (what Post would send, nothing sent), /pbf trace on|off and /pbf events (record auction house events), /pbf reset")
    end
end
