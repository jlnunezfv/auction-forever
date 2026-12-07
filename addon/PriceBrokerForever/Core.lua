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
-- Layout of PriceBrokerForeverDB. Raise it when the layout changes.
ns.DB_VERSION = 1
-- Posted auctions kept in the log.
ns.MAX_LOG = 500

-- Sell-time targets the app computes prices for (hours).
ns.SELL_WITHIN = { 2, 8, 24 }

ns.DEFAULTS = {
    -- Which recommended price to use: the one that sells within this many
    -- hours with an 80 % chance (2, 8 or 24).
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
    --   "flip"     the resale price the app calculated for a flip (the buy
    --              list entry you bought the item with), else as "smart".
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
}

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
    ns.db = db
    ns.settings = db.settings
end

function ns.Setting(key)
    return ns.settings[key]
end

function ns.SetSetting(key, value)
    ns.settings[key] = value
    ns.Fire("SETTINGS_CHANGED", key)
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
function ns.RegisterEvent(event, handler)
    if not handlers[event] then
        handlers[event] = {}
        eventFrame:RegisterEvent(event)
    end
    table.insert(handlers[event], handler)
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
        ns.Print(string.format("v%s loaded (settings: sell within %d h, %s prices, market %s). Open the auction house and click the \"Price Broker\" or \"Broker Buy\" tab; /pbf for help.",
            ns.VERSION, ns.settings.sellWithin, ns.settings.priceMode, ns.settings.market))
        for _, line in ipairs(ns.Data:LoadReport()) do
            ns.Print(line)
        end
        if ns.Crafting then
            ns.Print(ns.Crafting.Report())
        end
        if ns.CraftCost then
            ns.Print(ns.CraftCost.Report())
        end
        if ns.Ledger and ns.Ledger.db then
            ns.Print(ns.Ledger.LoadReport())
        end
    elseif loaded == "Blizzard_AuctionHouseUI" then
        ns.Fire("AH_UI_LOADED")
    end
end)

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
        ns.Print("v" .. ns.VERSION .. ".")
        for _, line in ipairs(ns.Data:LoadReport()) do
            ns.Print(line)
        end
        if ns.Crafting then
            ns.Print(ns.Crafting.Report())
        end
        ns.Print(ns.CraftCost.Report())
        ns.Print(ns.TSM.Report())
        ns.Print("Open the auction house and click the \"Price Broker\" tab. /pbf reset puts the settings back to their defaults.")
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
    elseif text == "reset" then
        ns.db.settings = {}
        ns.InitDB()
        ns.Fire("SETTINGS_CHANGED")
        ns.Print("Settings reset.")
    else
        ns.Print("Commands: /pbf (status), /pbf gold (gold earned and spent this session, by source), /pbf inventory (read your bags now), /pbf crafting (recipes and vendor prices recorded), /pbf floorwait (floor above the cheapest auction: wait or post at the floor), /pbf craftfloor (never sell crafts below their cost), /pbf tsm (the app's prices in TradeSkillMaster), /pbf reset")
    end
end
