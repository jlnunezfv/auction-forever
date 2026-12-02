-- Price Broker Forever: the items in your bags that can be sold, grouped by
-- item class (Trade Goods, Consumables, Armor...).
local _, ns = ...

local Bags = {}
ns.Bags = Bags

-- Classes shown first, in this order; the rest follow by name.
local CLASS_ORDER = { 7, 0, 3, 9, 4, 2, 1, 5, 15, 12 }
local CLASS_FALLBACK = {
    [0] = "Consumable", [1] = "Container", [2] = "Weapon", [3] = "Gem", [4] = "Armor",
    [5] = "Reagent", [7] = "Trade Goods", [9] = "Recipe", [12] = "Quest", [15] = "Miscellaneous",
}

local function ItemInfoInstant(itemID)
    local fn = (C_Item and C_Item.GetItemInfoInstant) or GetItemInfoInstant
    if not fn then
        return nil
    end
    local _, _, _, _, icon, classID, subClassID = fn(itemID)
    return classID, subClassID, icon
end

function Bags.ClassName(classID)
    local fn = (C_Item and C_Item.GetItemClassInfo) or GetItemClassInfo
    local name = fn and classID and fn(classID) or nil
    return name or CLASS_FALLBACK[classID] or ("Class " .. tostring(classID))
end

local function ContainerItem(bag, slot)
    if C_Container and C_Container.GetContainerItemInfo then
        return C_Container.GetContainerItemInfo(bag, slot)
    end
    return nil
end

local function NumSlots(bag)
    if C_Container and C_Container.GetContainerNumSlots then
        return C_Container.GetContainerNumSlots(bag) or 0
    end
    return 0
end

local function CanSell(location, info)
    if info.isBound then
        return false
    end
    if C_AuctionHouse and C_AuctionHouse.IsSellItemValid and ns.ahOpen then
        local ok, valid = pcall(C_AuctionHouse.IsSellItemValid, location, false)
        if ok then
            return valid
        end
    end
    return true
end

-- Key that groups identical items: "itemID" or "itemID:suffix".
function ns.ItemKeyString(itemID, suffix)
    if suffix and suffix ~= "" then
        return itemID .. ":" .. suffix
    end
    return tostring(itemID)
end

-- Reads the bags. Returns the list of sellable items (one per item + suffix):
--   { key, itemID, suffix, link, name, icon, quality, count, classID,
--     className, location (ItemLocation of one stack), entry (app data) }
function Bags:Scan()
    local byKey, list = {}, {}
    local market = ns.Data:CurrentMarket()
    local lastBag = NUM_BAG_SLOTS or 4
    for bag = 0, lastBag do
        for slot = 1, NumSlots(bag) do
            local info = ContainerItem(bag, slot)
            if info and info.itemID then
                local location = ItemLocation:CreateFromBagAndSlot(bag, slot)
                if CanSell(location, info) then
                    local suffix = ns.Data:SuffixOf(info.hyperlink)
                    local key = ns.ItemKeyString(info.itemID, suffix)
                    local item = byKey[key]
                    if not item then
                        local classID, _, icon = ItemInfoInstant(info.itemID)
                        item = {
                            key = key, itemID = info.itemID, suffix = suffix,
                            link = info.hyperlink, name = info.itemName or info.hyperlink,
                            icon = info.iconFileID or icon, quality = info.quality,
                            count = 0, classID = classID or 15,
                            location = location,
                            entry = ns.Data:Entry(info.itemID, suffix, market),
                        }
                        item.className = Bags.ClassName(item.classID)
                        byKey[key] = item
                        list[#list + 1] = item
                    end
                    item.count = item.count + (info.stackCount or 1)
                end
            end
        end
    end
    return list
end

local function ClassRank(classID)
    for i, id in ipairs(CLASS_ORDER) do
        if id == classID then
            return i
        end
    end
    return #CLASS_ORDER + 1
end

-- Groups the scanned items for the list: { { classID, name, items = {...} } }
-- sorted by class order, items by name. Applies the "hide items without
-- app data" setting.
function Bags.Group(items, hideNoData)
    local groups, byClass = {}, {}
    for _, item in ipairs(items) do
        if not (hideNoData and not item.entry) then
            local group = byClass[item.classID]
            if not group then
                group = { classID = item.classID, name = item.className, items = {} }
                byClass[item.classID] = group
                groups[#groups + 1] = group
            end
            table.insert(group.items, item)
        end
    end
    table.sort(groups, function(a, b)
        local ra, rb = ClassRank(a.classID), ClassRank(b.classID)
        if ra ~= rb then
            return ra < rb
        end
        return a.name < b.name
    end)
    for _, group in ipairs(groups) do
        table.sort(group.items, function(a, b)
            if a.name ~= b.name then
                return (a.name or "") < (b.name or "")
            end
            return a.key < b.key
        end)
    end
    return groups
end

-- Flat rows for the scrolling list: headers and items, collapsed classes
-- without their items.
function Bags.Rows(groups, collapsed)
    local rows = {}
    for _, group in ipairs(groups) do
        local isCollapsed = collapsed and collapsed[group.classID] or false
        rows[#rows + 1] = { header = true, group = group, collapsed = isCollapsed }
        if not isCollapsed then
            for _, item in ipairs(group.items) do
                rows[#rows + 1] = { item = item }
            end
        end
    end
    return rows
end
