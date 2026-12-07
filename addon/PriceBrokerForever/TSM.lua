-- Price Broker Forever: the app's prices for TradeSkillMaster (TSM).
--
-- TSM has no way for another addon to add a price source of its own. It
-- only reads prices from a few addons it knows, by calling a function with a
-- fixed name. The small addon "OribosExchange" in this repository (folder
-- addon/OribosExchange, installed together with Price Broker Forever) gives
-- TSM that function and asks this file for the prices, so TSM gets:
--   OERealm  = the app's recommended price (as the sell tab's "app" mode:
--              "Sell within" and the app's objective, no undercut; TSM's
--              Auctioning operation does its own undercutting);
--   OERegion = the app's floor price (the lowest price worth posting at).
--
-- TSM keeps every value it reads until the next /reload, so the market is
-- the one of your own faction (not the auctioneer's): the same all session.
-- The setting "tsmMarket" chooses another one (/pbf tsm <market>).
-- Nothing of TSM is read, copied or changed here.
local _, ns = ...

local TSM = {}
ns.TSM = TSM

-- The market TSM gets prices for, and how it was chosen.
function TSM.Market()
    local chosen = ns.settings and ns.settings.tsmMarket or "auto"
    if chosen ~= "auto" then
        return chosen, "manual"
    end
    local serverType, how = ns.Data:ServerType()
    local faction = ns.Data.FACTIONS[ns.Readable(UnitFactionGroup("player"))] or "neutral"
    return serverType .. "_" .. faction, how
end

-- Recommended price and floor (copper per unit, nil when unknown) of an item
-- link for TSM.
function TSM.Prices(itemLink)
    if not ns.settings or ns.settings.tsmPrices == false or type(itemLink) ~= "string" then
        return nil, nil
    end
    local itemID = tonumber(itemLink:match("item:(%d+)"))
    if not itemID then
        return nil, nil
    end
    local app = ns.Data:App()
    local entry = ns.Data:EntryForLink(itemID, itemLink, (TSM.Market()))
    if not entry then
        return nil, nil
    end
    local price = ns.Data.AppPrice(entry, ns.settings.sellWithin, app and app.objective)
    local floor = entry.floor and entry.floor > 0 and entry.floor or nil
    return price and ns.RoundPrice(price) or nil, floor
end

-- One line for the chat: what TSM gets.
function TSM.Report()
    if ns.settings and ns.settings.tsmPrices == false then
        return "TSM prices: off (/pbf tsm on to turn them on)."
    end
    local market = TSM.Market()
    local bridge = OEMarketInfo ~= nil
    return string.format("TSM prices: OERealm = app price, OERegion = app floor, %s market%s.",
        ns.Data.MarketName(market), bridge and ""
            or " (bridge addon OribosExchange not loaded: install it from the app's Settings)")
end

-- What the bridge addon calls.
PriceBrokerForever_TSM = {
    Prices = function(itemLink)
        return TSM.Prices(itemLink)
    end,
    Version = function()
        return ns.VERSION
    end,
}
