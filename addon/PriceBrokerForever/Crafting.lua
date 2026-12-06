-- Price Broker Forever: records recipes, vendor prices and item details for
-- the Crafting page of the Auction Forever app.
--
-- Saved in PriceBrokerForeverDB (the app only reads it):
--   recipes[recipeID] = { profession, professionID, name, category, item,
--                         min, max, reagents = { { itemID, quantity }, ... },
--                         seenAt }
--       every recipe of a profession window you open, learned or not
--       (read once per profession, character and game session)
--       (C_TradeSkillUI.GetAllRecipeIDs). `item` is nil for recipes that
--       make no item (enchantments). Only the required reagents are kept.
--   known["Name-Realm"][profession] = { rank, maxRank, scannedAt,
--                                       recipes = { [recipeID] = true } }
--       the recipes each of your characters has learned.
--   vendorPrices[itemID] = { price, stack, at, npc }
--       what a vendor asks for one unit (price / stack), recorded when you
--       talk to a vendor. Only items with an unlimited supply and paid in
--       gold are kept.
--   items[itemID] = { name, quality, level, classID, subclassID, sellPrice,
--                     bind, equipLoc, at }
--       details of the recipe items and reagents (GetItemInfo): vendor sell
--       price, item level and class (disenchanting), bind type (bind on
--       pickup items cannot be sold at the auction house).
--   trainerRecipes[profession][recipe name] = { cost, skill, at, npc }
--       the recipes a profession trainer offers (every one, learned or not),
--       recorded when you talk to the trainer: the app shows which unknown
--       recipes a trainer teaches and for how much.
--
-- Read from the app's data (PriceBrokerForever_Data, Send to addon on the
-- app's Crafting page): craftList (what to make: printed when you open the
-- profession window and by /pbf crafting) and craftVendor (reagents to buy
-- from vendors: printed when you talk to a vendor who sells them). The
-- reagents to buy at the auction house are on the buy list, tagged (craft).
local _, ns = ...

local Crafting = {}
ns.Crafting = Crafting

-- Layout of the crafting part of PriceBrokerForeverDB.
Crafting.FORMAT = 1
Crafting.SCAN_DELAY = 1     -- seconds to wait for the profession window to settle
Crafting.lastScan = nil     -- { profession, recipes, new } of the last scan

local pendingItems = {}     -- item IDs whose details the game is still loading
local scanQueued = false
-- Professions already read since login or /reload, by "Name-Realm|profession"
-- ("other|profession" for another player's window). Kept in memory only, so
-- every game session reads each profession of each character once.
local scannedThisSession = {}
local remindedFor = nil     -- profession whose craft list was printed since the window opened
local merchantQueued = false

local function CharKey()
    return ns.Inventory and ns.Inventory.CharKey() or "?"
end

function Crafting.InitDB(db)
    db.craftingFormat = Crafting.FORMAT
    db.recipes = db.recipes or {}
    db.known = db.known or {}
    db.vendorPrices = db.vendorPrices or {}
    db.items = db.items or {}
    db.trainerRecipes = db.trainerRecipes or {}
end

local function GetItemInfoAny(itemID)
    if C_Item and C_Item.GetItemInfo then
        return C_Item.GetItemInfo(itemID)
    end
    if GetItemInfo then
        return GetItemInfo(itemID)
    end
    return nil
end

-- Saves the details of an item, or asks the game to load them (they arrive
-- with GET_ITEM_INFO_RECEIVED).
function Crafting.RecordItem(itemID)
    if not itemID or not ns.db then
        return false
    end
    local name, _, quality, level, _, _, _, _, equipLoc, _, sellPrice, classID, subclassID, bind =
        GetItemInfoAny(itemID)
    if not name then
        pendingItems[itemID] = true
        if C_Item and C_Item.RequestLoadItemDataByID then
            C_Item.RequestLoadItemDataByID(itemID)
        end
        return false
    end
    pendingItems[itemID] = nil
    ns.db.items[itemID] = {
        name = name, quality = quality, level = level, classID = classID,
        subclassID = subclassID, sellPrice = sellPrice, bind = bind,
        equipLoc = equipLoc ~= "" and equipLoc or nil, at = time(),
    }
    return true
end

local function ProfessionInfo()
    local ui = C_TradeSkillUI
    if ui.GetBaseProfessionInfo then
        local info = ui.GetBaseProfessionInfo()
        if info and info.professionName and info.professionName ~= "" then
            return info.professionName, info.professionID, info.skillLevel, info.maxSkillLevel
        end
    end
    if ui.GetTradeSkillLine then
        local id, name, rank, maxRank = ui.GetTradeSkillLine()
        return name, id, rank, maxRank
    end
    return nil
end

local function CategoryName(categoryID)
    if not (categoryID and C_TradeSkillUI.GetCategoryInfo) then
        return nil
    end
    local ok, info = pcall(C_TradeSkillUI.GetCategoryInfo, categoryID)
    if ok and type(info) == "table" then
        return info.name
    end
    return nil
end

-- The required reagents of a recipe schematic: { { itemID, quantity }, ... }.
function Crafting.Reagents(schematic)
    local basic = Enum and Enum.CraftingReagentType and Enum.CraftingReagentType.Basic or 1
    local out = {}
    for _, slot in ipairs(schematic and schematic.reagentSlotSchematics or {}) do
        local required = slot.required
        if required == nil then
            required = slot.reagentType == basic
        end
        local first = slot.reagents and slot.reagents[1]
        if required and first and first.itemID and (slot.quantityRequired or 0) > 0 then
            out[#out + 1] = { first.itemID, slot.quantityRequired }
        end
    end
    return out
end

local function IsOwnProfession()
    local ui = C_TradeSkillUI
    if ui.IsTradeSkillLinked and ui.IsTradeSkillLinked() then
        return false
    end
    if ui.IsTradeSkillGuild and ui.IsTradeSkillGuild() then
        return false
    end
    if ui.IsNPCCrafting and ui.IsNPCCrafting() then
        return false
    end
    return true
end

-- The open profession window when it is ready to be read: profession,
-- professionID, rank, maxRank (nil when it is not).
local function OpenProfession()
    local ui = C_TradeSkillUI
    if not (ns.db and ui and ui.GetAllRecipeIDs and ui.GetRecipeSchematic) then
        return nil
    end
    if ui.IsTradeSkillReady and not ui.IsTradeSkillReady() then
        return nil
    end
    if ui.IsDataSourceChanging and ui.IsDataSourceChanging() then
        return nil
    end
    return ProfessionInfo()
end

local function SessionKey(profession, own)
    return (own and CharKey() or "other") .. "|" .. profession
end

-- Whether this profession was already read in this game session (own = false
-- for the window of another player).
function Crafting.ScannedThisSession(profession, own)
    return scannedThisSession[SessionKey(profession, own ~= false)] == true
end

-- Reads every recipe of the open profession window, even when it was already
-- read in this session. Returns the number of recipes read (nil when the
-- window is not ready).
function Crafting:Scan()
    local ui = C_TradeSkillUI
    local profession, professionID, rank, maxRank = OpenProfession()
    if not profession then
        return nil
    end
    local own = IsOwnProfession()
    local learned = {}
    local count, new = 0, 0
    for _, recipeID in ipairs(ui.GetAllRecipeIDs() or {}) do
        local info = ui.GetRecipeInfo and ui.GetRecipeInfo(recipeID) or {}
        local ok, schematic = pcall(ui.GetRecipeSchematic, recipeID, false)
        if ok and schematic then
            local reagents = Crafting.Reagents(schematic)
            local item = schematic.outputItemID
            if item == 0 then
                item = nil
            end
            if not ns.db.recipes[recipeID] then
                new = new + 1
            end
            ns.db.recipes[recipeID] = {
                profession = profession, professionID = professionID,
                name = info.name or schematic.name, category = CategoryName(info.categoryID),
                item = item, min = schematic.quantityMin or 1,
                max = schematic.quantityMax or schematic.quantityMin or 1,
                reagents = reagents, seenAt = time(),
            }
            if item then
                Crafting.RecordItem(item)
            end
            for _, r in ipairs(reagents) do
                Crafting.RecordItem(r[1])
            end
            if info.learned then
                learned[recipeID] = true
            end
            count = count + 1
        end
    end
    if own and count > 0 then
        local char = CharKey()
        ns.db.known[char] = ns.db.known[char] or {}
        ns.db.known[char][profession] = { rank = rank, maxRank = maxRank, scannedAt = time(),
                                          recipes = learned }
    end
    self.lastScan = { profession = profession, recipes = count, new = new }
    if count > 0 then
        scannedThisSession[SessionKey(profession, own)] = true
        local n = 0
        for _ in pairs(learned) do
            n = n + 1
        end
        ns.Print(string.format("%s: %d recipes recorded for the app (%d new, %d learned by %s).",
            profession, count, new, n, own and CharKey() or "another player"))
    end
    if own and remindedFor ~= profession then
        remindedFor = profession
        self:RemindCraftList(profession)
    end
    return count
end

-- What the profession window events run: reads the open profession once per
-- character and game session (login or /reload starts a new one), and only
-- prints the craft list on later openings. Returns the number of recipes
-- read, 0 when the profession was already read, nil when the window is not
-- ready.
function Crafting:AutoScan()
    local profession = OpenProfession()
    if not profession then
        return nil
    end
    local own = IsOwnProfession()
    if not scannedThisSession[SessionKey(profession, own)] then
        return self:Scan()
    end
    if own and remindedFor ~= profession then
        remindedFor = profession
        self:RemindCraftList(profession)
    end
    return 0
end

local function QueueScan()
    if scanQueued then
        return
    end
    scanQueued = true
    C_Timer.After(Crafting.SCAN_DELAY, function()
        scanQueued = false
        Crafting:AutoScan()
    end)
end

-- Vendors ---------------------------------------------------------------------------

-- price, stack, unlimited, paid in gold only
local function MerchantItem(index)
    if C_MerchantFrame and C_MerchantFrame.GetItemInfo then
        local info = C_MerchantFrame.GetItemInfo(index)
        if not info then
            return nil
        end
        return info.price, info.stackCount, info.numAvailable == -1, not info.hasExtendedCost
    end
    if GetMerchantItemInfo then
        local _, _, price, stack, available, _, _, extendedCost = GetMerchantItemInfo(index)
        return price, stack, available == -1, not extendedCost
    end
    return nil
end

-- Reads what the open vendor sells. Returns the number of prices recorded.
function Crafting:ScanMerchant()
    if not (ns.db and GetMerchantNumItems and GetMerchantItemID) then
        return 0
    end
    local npc = UnitName and UnitName("npc") or nil
    local n = 0
    local here = {}
    for i = 1, GetMerchantNumItems() or 0 do
        local itemID = GetMerchantItemID(i)
        local price, stack, unlimited, gold = MerchantItem(i)
        if itemID and price and price > 0 and unlimited and gold then
            stack = math.max(1, stack or 1)
            ns.db.vendorPrices[itemID] = { price = price / stack, stack = stack, at = time(), npc = npc }
            here[itemID] = price / stack
            n = n + 1
        end
    end
    self:RemindVendorList(here)
    return n
end

-- Prints the reagents of the app's craft list this vendor sells.
function Crafting:RemindVendorList(here)
    local app = ns.Data and ns.Data:App()
    local parts = {}
    for _, e in ipairs(app and app.craftVendor or {}) do
        if here[e.itemID] and (e.units or 0) > 0 then
            parts[#parts + 1] = string.format("%d x %s (%s each)", e.units,
                e.name ~= "" and e.name or ("item " .. e.itemID), ns.MoneyText(here[e.itemID]))
        end
    end
    if #parts > 0 then
        ns.Print("For your craft list, this vendor sells: " .. table.concat(parts, ", ") .. ".")
    end
    return parts
end

local function QueueMerchant()
    if merchantQueued then
        return
    end
    merchantQueued = true
    C_Timer.After(0.5, function()
        merchantQueued = false
        Crafting:ScanMerchant()
    end)
end

-- Trainers ------------------------------------------------------------------------

local trainerQueued, trainerBusy = false, false
local TRAINER_FILTERS = { "available", "unavailable", "used" }

local function IsProfessionTrainer()
    if C_Trainer and C_Trainer.GetTrainerType and Enum and Enum.TrainerType
        and Enum.TrainerType.Tradeskills ~= nil then
        return C_Trainer.GetTrainerType() == Enum.TrainerType.Tradeskills
    end
    return IsTradeskillTrainer and IsTradeskillTrainer() or false
end

-- Reads every recipe the open profession trainer offers (all filters on
-- while reading, then put back). Returns the number of recipes recorded.
function Crafting:ScanTrainer()
    if trainerBusy or not (ns.db and GetNumTrainerServices and GetTrainerServiceInfo)
        or not IsProfessionTrainer() then
        return 0
    end
    trainerBusy = true
    local saved = {}
    if GetTrainerServiceTypeFilter and SetTrainerServiceTypeFilter then
        for _, f in ipairs(TRAINER_FILTERS) do
            saved[f] = GetTrainerServiceTypeFilter(f)
            if not saved[f] then
                SetTrainerServiceTypeFilter(f, true)
            end
        end
    end
    local npc = UnitName and UnitName("npc") or nil
    local n, profs = 0, {}
    for i = 1, GetNumTrainerServices() or 0 do
        local name, serviceType = GetTrainerServiceInfo(i)
        local cost, isProfession = 0, false
        if GetTrainerServiceCost then
            cost, isProfession = GetTrainerServiceCost(i)
        end
        if name and serviceType ~= "header" and not isProfession then
            local profession = GetTrainerServiceSkillLine and GetTrainerServiceSkillLine(i)
            local skill
            if GetTrainerServiceSkillReq then
                local reqProfession, rank = GetTrainerServiceSkillReq(i)
                profession = (profession and profession ~= "") and profession or reqProfession
                skill = rank
            end
            if not profession or profession == "" then
                profession = "?"
            end
            ns.db.trainerRecipes[profession] = ns.db.trainerRecipes[profession] or {}
            ns.db.trainerRecipes[profession][name] = { cost = cost or 0, skill = skill,
                                                       at = time(), npc = npc }
            profs[profession] = true
            n = n + 1
        end
    end
    if SetTrainerServiceTypeFilter then
        for _, f in ipairs(TRAINER_FILTERS) do
            if saved[f] == false then
                SetTrainerServiceTypeFilter(f, false)
            end
        end
    end
    trainerBusy = false
    if n > 0 then
        local names = {}
        for p in pairs(profs) do
            names[#names + 1] = p
        end
        table.sort(names)
        ns.Print(string.format("Trainer: %d recipes of %s recorded for the app (what they cost and the skill they need).",
            n, table.concat(names, ", ")))
    end
    return n
end

local function QueueTrainer()
    if trainerQueued or trainerBusy then
        return
    end
    trainerQueued = true
    C_Timer.After(0.5, function()
        trainerQueued = false
        Crafting:ScanTrainer()
    end)
end

-- Craft list ----------------------------------------------------------------------

-- The app's craft list (what to make), merged by recipe: { { recipeID, name,
-- profession, crafts }, ... } sorted by profession and name. `profession`
-- limits it to one profession (nil = all).
function Crafting.CraftList(profession)
    local app = ns.Data and ns.Data:App()
    local byRecipe, out = {}, {}
    for _, e in ipairs(app and app.craftList or {}) do
        if (not profession or e.profession == profession) and (e.crafts or 0) > 0 then
            local row = byRecipe[e.recipeID]
            if not row then
                local name = e.name ~= "" and e.name or nil
                if not name and ns.db and ns.db.recipes[e.recipeID] then
                    name = ns.db.recipes[e.recipeID].name
                end
                row = { recipeID = e.recipeID, name = name or ("recipe " .. e.recipeID),
                        profession = e.profession or "", crafts = 0 }
                byRecipe[e.recipeID] = row
                out[#out + 1] = row
            end
            row.crafts = row.crafts + e.crafts
        end
    end
    table.sort(out, function(a, b)
        if a.profession ~= b.profession then
            return a.profession < b.profession
        end
        return a.name < b.name
    end)
    return out
end

-- Prints what the app's craft list asks to make (of one profession, or all).
-- Returns the lines printed.
function Crafting:RemindCraftList(profession)
    local rows = Crafting.CraftList(profession)
    if #rows == 0 then
        return {}
    end
    local parts = {}
    for _, r in ipairs(rows) do
        parts[#parts + 1] = string.format("%d x %s", r.crafts, r.name)
    end
    local line = (profession and ("Craft list (" .. profession .. "): ") or "Craft list: ")
        .. table.concat(parts, ", ") .. "."
    ns.Print(line)
    return { line }
end

-- Report ------------------------------------------------------------------------------

function Crafting.Report()
    local db = ns.db or {}
    local recipes, professions, prices = 0, {}, 0
    for _, r in pairs(db.recipes or {}) do
        recipes = recipes + 1
        professions[r.profession or "?"] = true
    end
    local names = {}
    for p in pairs(professions) do
        names[#names + 1] = p
    end
    table.sort(names)
    for _ in pairs(db.vendorPrices or {}) do
        prices = prices + 1
    end
    local taught = 0
    for _, byName in pairs(db.trainerRecipes or {}) do
        for _ in pairs(byName) do
            taught = taught + 1
        end
    end
    if recipes == 0 then
        return string.format("Crafting: no recipe recorded yet (open a profession window to record its recipes for the app); %d vendor prices, %d trainer recipes.", prices, taught)
    end
    return string.format("Crafting: %d recipes recorded (%s), %d vendor prices, %d trainer recipes.", recipes,
        table.concat(names, ", "), prices, taught)
end

-- Events -------------------------------------------------------------------------------

ns.On("DB_READY", function()
    Crafting.InitDB(ns.db)
end)

for _, event in ipairs({ "TRADE_SKILL_SHOW", "TRADE_SKILL_LIST_UPDATE", "TRADE_SKILL_DATA_SOURCE_CHANGED" }) do
    ns.RegisterEvent(event, QueueScan)
end

ns.RegisterEvent("TRADE_SKILL_CLOSE", function()
    remindedFor = nil
end)

ns.RegisterEvent("TRAINER_SHOW", QueueTrainer)
ns.RegisterEvent("MERCHANT_SHOW", QueueMerchant)
ns.RegisterEvent("MERCHANT_UPDATE", QueueMerchant)

ns.RegisterEvent("GET_ITEM_INFO_RECEIVED", function(_, itemID, success)
    if itemID and pendingItems[itemID] and success ~= false then
        Crafting.RecordItem(itemID)
    end
end)
