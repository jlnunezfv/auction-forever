-- Price Broker Forever - TSM bridge.
--
-- TradeSkillMaster (TSM) has no way for another addon to add a price source.
-- It reads prices from a few addons it knows; one of them is Oribos Exchange,
-- which it asks through the global function OEMarketInfo(itemLink, result)
-- and shows as two price sources: OERealm (result.market) and OERegion
-- (result.region). This addon has that folder name and that function, and
-- answers with Price Broker Forever's prices (PriceBrokerForever/TSM.lua):
--   OERealm  = the app's recommended price,
--   OERegion = the app's floor price.
-- Use them in a TSM Auctioning operation, for example
--   Normal price: first(OERealm, DBMarket)   Minimum price: OERegion
-- TSM loads after this addon (it lists OribosExchange as an optional
-- dependency) and keeps the values it reads until the next /reload.
-- Nothing of TSM is read, copied or changed here.
local addonName = ...

local GetMetadata = (C_AddOns and C_AddOns.GetAddOnMetadata) or GetAddOnMetadata
local VERSION = (GetMetadata and GetMetadata(addonName, "Version")) or "unknown"

function OEMarketInfo(itemLink, result)
    if type(result) ~= "table" then
        result = {}
    end
    result.market, result.region = nil, nil
    local api = PriceBrokerForever_TSM
    if api and type(api.Prices) == "function" and type(itemLink) == "string" then
        local ok, price, floor = pcall(api.Prices, itemLink)
        if ok then
            result.market, result.region = price, floor
        end
    end
    return result
end

local function IsLoaded(name)
    local loaded = (C_AddOns and C_AddOns.IsAddOnLoaded) or IsAddOnLoaded
    return loaded and loaded(name) or false
end

local frame = CreateFrame("Frame")
frame:RegisterEvent("PLAYER_LOGIN")
frame:SetScript("OnEvent", function()
    local tsm = IsLoaded("TradeSkillMaster")
    -- One load line, the same shape as the other Auction Forever addons' (Price Broker 2.0.0).
    print(string.format("|cff4fc3f7Price Broker TSM bridge|r v%s loaded - %s%s.", VERSION, tsm
        and "TradeSkillMaster can use OERealm (app price) and OERegion (app floor) in its operations"
        or "TradeSkillMaster is not loaded, so nothing uses these prices now",
        PriceBrokerForever_TSM and "" or " - |cffff6060Price Broker Forever is not loaded: TSM gets no prices|r"))
end)
