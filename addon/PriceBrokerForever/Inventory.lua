-- Price Broker Forever: what your characters hold, for the Portfolio page of
-- the Auction Forever app.
--
-- Saved in PriceBrokerForeverDB.inventory["Name-Realm"]:
--   { updatedAt, realm, market, items = { { itemID, suffix, name, count, location } },
--     parts = { bags = {...}, bank = {...}, mail = {...} } }
-- location is "bags", "bank" or "mail". The bank can only be read while it is
-- open and the mailbox while it is open, so their last reading is kept in
-- `parts` and the items list is rebuilt from the three parts. Soulbound items
-- are left out (they cannot be sold).
local _, ns = ...

local Inventory = {}
ns.Inventory = Inventory

local function CharKey()
    local name = UnitName and UnitName("player") or "?"
    local realm = GetRealmName and GetRealmName() or "?"
    return name .. "-" .. realm
end
Inventory.CharKey = CharKey

local function NumSlots(bag)
    if C_Container and C_Container.GetContainerNumSlots then
        return C_Container.GetContainerNumSlots(bag) or 0
    end
    return 0
end

local function Add(part, itemID, suffix, name, count)
    local key = ns.ItemKeyString(itemID, suffix)
    local e = part[key]
    if not e then
        e = { itemID = itemID, suffix = suffix ~= "" and suffix or nil, name = name, count = 0 }
        part[key] = e
    end
    e.count = e.count + (count or 1)
end

-- Reads the given bags into a part: { key = { itemID, suffix, name, count } }.
-- Also returns what was seen: { slots, items (any item, bound or not), bound }.
function Inventory.ReadBags(bags)
    local part, seen = {}, { slots = 0, items = 0, bound = 0 }
    if not (C_Container and C_Container.GetContainerItemInfo) then
        return part, seen
    end
    for _, bag in ipairs(bags) do
        local slots = NumSlots(bag)
        seen.slots = seen.slots + slots
        for slot = 1, slots do
            local info = C_Container.GetContainerItemInfo(bag, slot)
            if info and info.itemID then
                seen.items = seen.items + 1
                if info.isBound then
                    seen.bound = seen.bound + 1
                else
                    Add(part, info.itemID, ns.Data:SuffixOf(info.hyperlink) or "",
                        info.itemName, info.stackCount or 1)
                end
            end
        end
    end
    return part, seen
end

local function BagIDs()
    local ids = {}
    local last = (NUM_BAG_SLOTS or 4) + ((NUM_REAGENTBAG_SLOTS or 0) > 0 and 1 or 0)
    for bag = 0, last do
        ids[#ids + 1] = bag
    end
    return ids
end

local function BankIDs()
    local ids = { BANK_CONTAINER or -1 }
    local first = (NUM_BAG_SLOTS or 4) + 1 + ((NUM_REAGENTBAG_SLOTS or 0) > 0 and 1 or 0)
    for bag = first, first + (NUM_BANKBAGSLOTS or 7) - 1 do
        ids[#ids + 1] = bag
    end
    if REAGENTBANK_CONTAINER then
        ids[#ids + 1] = REAGENTBANK_CONTAINER
    end
    return ids
end

-- Items attached to the mails of the open mailbox (not yet taken).
function Inventory.ReadMail()
    local part = {}
    if not (GetInboxNumItems and GetInboxItem) then
        return part
    end
    local maxAttach = ATTACHMENTS_MAX_RECEIVE or 16
    for i = 1, GetInboxNumItems() or 0 do
        for a = 1, maxAttach do
            local name, itemID, _, count = GetInboxItem(i, a)
            if itemID then
                local link = GetInboxItemLink and GetInboxItemLink(i, a) or nil
                Add(part, itemID, ns.Data:SuffixOf(link) or "", name, count or 1)
            end
        end
    end
    return part
end

local function Entry()
    local db = ns.db
    db.inventory = db.inventory or {}
    local key = CharKey()
    local e = db.inventory[key]
    if type(e) ~= "table" then
        e = { parts = {} }
        db.inventory[key] = e
    end
    e.parts = e.parts or {}
    return e
end

-- Stores a fresh reading of one part ("bags", "bank" or "mail") and rebuilds
-- the items list the app reads.
function Inventory:Save(location, part)
    if not ns.db then
        return
    end
    local e = Entry()
    e.parts[location] = part
    e.updatedAt = time()
    e.money = GetMoney and GetMoney() or e.money   -- the app's flip capital (2026-12 review F2)
    e.realm = GetRealmName and GetRealmName() or nil
    e.market = (ns.Data:CurrentMarket())
    local items = {}
    for _, loc in ipairs({ "bags", "bank", "mail" }) do
        for _, it in pairs(e.parts[loc] or {}) do
            items[#items + 1] = { itemID = it.itemID, suffix = it.suffix, name = it.name,
                                  count = it.count, location = loc }
        end
    end
    table.sort(items, function(a, b)
        if a.location ~= b.location then
            return a.location < b.location
        end
        return a.itemID < b.itemID
    end)
    e.items = items
end

-- A reading with no item at all (not even a bound one) means the bags or the
-- bank cannot be read now (loading screen, logging out): the last reading is
-- kept. Returns the reading.
function Inventory:SaveBags()
    local part, seen = Inventory.ReadBags(BagIDs())
    if seen.items > 0 then
        self:Save("bags", part)
    end
    return part, seen
end

function Inventory:SaveBank()
    local part, seen = Inventory.ReadBags(BankIDs())
    if seen.items > 0 then
        self:Save("bank", part)
    end
    return part, seen
end

-- One chat line on what the bags hold now (on login and with /pbf inventory).
function Inventory:Report()
    local part, seen = self:SaveBags()
    local stacks, units = 0, 0
    for _, e in pairs(part) do
        stacks = stacks + 1
        units = units + e.count
    end
    if seen.items == 0 then
        return string.format("Inventory: the bags could not be read now (%d slots, no item)."
            .. " The last reading is kept; /pbf inventory tries again.", seen.slots)
    end
    return string.format("Inventory: %d item(s) that can be sold in your bags (%d units; %d of"
        .. " %d slots used, %d soulbound). Saved for the app on /reload or logout.",
        stacks, units, seen.items, seen.slots, seen.bound)
end

function Inventory:SaveMail()
    self:Save("mail", Inventory.ReadMail())
end

-- Number of characters and items saved (for the load report).
function Inventory.Summary()
    local chars, items = 0, 0
    for _, e in pairs(ns.db and ns.db.inventory or {}) do
        chars = chars + 1
        items = items + #(e.items or {})
    end
    return chars, items
end

-- Events ---------------------------------------------------------------------------

local bankOpen, bagsPending = false, false

ns.On("DB_READY", function()
    C_Timer.After(5, function() ns.Print(Inventory:Report()) end)
end)

ns.RegisterEvent("BAG_UPDATE_DELAYED", function()
    if bagsPending then
        return
    end
    bagsPending = true
    C_Timer.After(2, function()
        bagsPending = false
        Inventory:SaveBags()
        if bankOpen then
            Inventory:SaveBank()
        end
    end)
end)

-- Read again on logout (and /reload); an empty reading is ignored (SaveBags).
ns.RegisterEvent("PLAYER_LOGOUT", function()
    Inventory:SaveBags()
end)

ns.RegisterEvent("BANKFRAME_OPENED", function()
    bankOpen = true
    Inventory:SaveBank()
end)

ns.RegisterEvent("PLAYERBANKSLOTS_CHANGED", function()
    if bankOpen then
        Inventory:SaveBank()
    end
end)

-- Not read on close: the bank may already be unreadable then (empty).
ns.RegisterEvent("BANKFRAME_CLOSED", function()
    bankOpen = false
end)

ns.RegisterEvent("MAIL_INBOX_UPDATE", function()
    Inventory:SaveMail()
end)
