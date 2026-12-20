-- Price Broker Forever: the current auctions of one item (auction house search).
local _, ns = ...

local Search = {}
ns.Search = Search

Search.current = nil   -- { item, itemKey, isCommodity, state, auctions, at, startedAt }

-- Seconds without an answer after which a search counts as failed (state
-- "timeout"): the Sell tab then says the live market could not be checked
-- (review R-01). A late answer still arrives and is used (state "done").
Search.TIMEOUT = 20

local function SameKey(a, b)
    if not a or not b then
        return false
    end
    return a.itemID == b.itemID and (a.itemLevel or 0) == (b.itemLevel or 0)
        and (a.itemSuffix or 0) == (b.itemSuffix or 0)
        and (a.battlePetSpeciesID or 0) == (b.battlePetSpeciesID or 0)
end
Search.SameKey = SameKey

function Search.IsCommodity(location)
    if not (location and C_AuctionHouse and C_AuctionHouse.GetItemCommodityStatus) then
        return false
    end
    -- The slot may have been emptied by a post a moment ago.
    if C_Item and C_Item.DoesItemExist and not C_Item.DoesItemExist(location) then
        return false
    end
    local ok, status = pcall(C_AuctionHouse.GetItemCommodityStatus, location)
    if not ok then
        return false
    end
    local commodity = Enum and Enum.ItemCommodityStatus and Enum.ItemCommodityStatus.Commodity or 2
    return status == commodity
end

local function Sorts(isCommodity)
    local order = Enum and Enum.AuctionHouseSortOrder or { Price = 0, Buyout = 4 }
    if isCommodity then
        return { { sortOrder = order.Price, reverseSort = false } }
    end
    return { { sortOrder = order.Buyout, reverseSort = false } }
end

local function Send()
    local s = Search.current
    if not s or s.state ~= "waiting" or not ns.ahOpen then
        return
    end
    if C_AuctionHouse.IsThrottledMessageSystemReady and not C_AuctionHouse.IsThrottledMessageSystemReady() then
        return -- sent again on AUCTION_HOUSE_THROTTLED_SYSTEM_READY
    end
    s.state = "searching"
    C_AuctionHouse.SendSearchQuery(s.itemKey, Sorts(s.isCommodity), true)
    ns.Fire("SEARCH_UPDATED", s)
end

-- Starts a search for the auctions of `item` (a row of ns.Bags:Scan()).
function Search:Query(item)
    local itemKey = C_AuctionHouse.GetItemKeyFromItem(item.location)
    local s = {
        item = item, itemKey = itemKey, isCommodity = Search.IsCommodity(item.location),
        state = "waiting", auctions = {}, startedAt = time(),
    }
    self.current = s
    ns.Fire("SEARCH_UPDATED", s)
    Send()
    if C_Timer and C_Timer.After then
        C_Timer.After(Search.TIMEOUT, function() Search.CheckTimeout(s) end)
    end
end

-- Marks search `s` as "timeout" when it is still the current one, has no
-- answer yet and has run for Search.TIMEOUT seconds (one second of slack
-- for the whole-second clock). Called too early, it checks again later.
function Search.CheckTimeout(s, now)
    now = now or time()
    if Search.current ~= s or s.state == "done" or s.state == "timeout" then
        return false
    end
    local left = Search.TIMEOUT - 1 - (now - (s.startedAt or now))
    if left > 0 then
        if C_Timer and C_Timer.After then
            C_Timer.After(left + 1, function() Search.CheckTimeout(s) end)
        end
        return false
    end
    s.state = "timeout"
    ns.Fire("SEARCH_UPDATED", s)
    return true
end

function Search:Refresh()
    if self.current then
        self:Query(self.current.item)
    end
end

function Search:Clear()
    self.current = nil
end

-- Reads the results the game has for the current search.
function Search:ReadCommodities()
    local s = self.current
    local itemID = s.itemKey.itemID
    local auctions = {}
    for i = 1, C_AuctionHouse.GetNumCommoditySearchResults(itemID) do
        local r = C_AuctionHouse.GetCommoditySearchResultInfo(itemID, i)
        if r then
            auctions[#auctions + 1] = {
                unitPrice = r.unitPrice, quantity = r.quantity,
                timeLeftSeconds = r.timeLeftSeconds,
                owner = r.owners and r.owners[1] or nil,
                mine = r.containsOwnerItem and (r.numOwnerItems or 0) >= r.quantity or false,
            }
        end
    end
    return auctions, C_AuctionHouse.HasFullCommoditySearchResults(itemID)
end

function Search:ReadItems()
    local s = self.current
    local auctions = {}
    for i = 1, C_AuctionHouse.GetNumItemSearchResults(s.itemKey) do
        local r = C_AuctionHouse.GetItemSearchResultInfo(s.itemKey, i)
        if r then
            local quantity = r.quantity or 1
            auctions[#auctions + 1] = {
                unitPrice = r.buyoutAmount and math.floor(r.buyoutAmount / math.max(1, quantity)) or nil,
                buyout = r.buyoutAmount, bid = r.bidAmount or r.minBid, quantity = quantity,
                timeLeft = r.timeLeft, timeLeftSeconds = r.timeLeftSeconds,
                owner = r.owners and r.owners[1] or nil,
                mine = r.containsOwnerItem or false,
            }
        end
    end
    table.sort(auctions, function(a, b)
        if (a.unitPrice or math.huge) ~= (b.unitPrice or math.huge) then
            return (a.unitPrice or math.huge) < (b.unitPrice or math.huge)
        end
        return (a.quantity or 0) > (b.quantity or 0)
    end)
    return auctions, C_AuctionHouse.HasFullItemSearchResults(s.itemKey)
end

local function Done(auctions, full)
    local s = Search.current
    s.state = "done"
    s.auctions = auctions
    s.full = full
    s.at = time()
    ns.Fire("SEARCH_UPDATED", s)
end

ns.RegisterEvent("COMMODITY_SEARCH_RESULTS_UPDATED", function(_, itemID)
    local s = Search.current
    if s and s.isCommodity and s.itemKey.itemID == itemID then
        Done(Search:ReadCommodities())
    end
end)

ns.RegisterEvent("ITEM_SEARCH_RESULTS_UPDATED", function(_, itemKey)
    local s = Search.current
    if s and not s.isCommodity and SameKey(s.itemKey, itemKey) then
        Done(Search:ReadItems())
    end
end)

ns.RegisterEvent("AUCTION_HOUSE_THROTTLED_SYSTEM_READY", Send)

ns.On("AH_CLOSED", function()
    Search:Clear()
end)
