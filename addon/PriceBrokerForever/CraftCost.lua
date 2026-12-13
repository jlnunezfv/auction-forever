-- Price Broker Forever: the crafting cost floor. What you craft is never
-- suggested below what it cost to make plus the auction house costs.
--
-- Every craft (the game's TRADE_SKILL_ITEM_CRAFTED_RESULT: item and units
-- made, multicraft included) is recorded with its cost: the recipe's
-- reagents (recorded by Crafting.lua) each priced at
--   1. the average price you paid for it in the Broker Buy tab in the last
--      buyDays days (Buy.lua's purchase log),
--   2. else the app's material price now (Data.lua craftFloor.markets),
--   3. else the vendor price seen in the game (Crafting.lua).
-- A craft with a reagent of unknown price is not recorded.
--
-- Saved in PriceBrokerForeverDB (account wide, so an item mailed to another
-- character keeps its cost):
--   craftCosts[itemID] = { { at, units, cost (copper per unit), recipe }, ... }
--
-- Floor of an item (CraftCost.Floor), the "mixed" rule:
--   cost  = average cost per unit of its crafts of the last recordDays days,
--           else today's material cost from the app (items one of your
--           characters can craft);
--   floor = (cost x (1 + margin) + deposit of one unit) / (1 - cut).
-- The rules come from the app (Settings, Crafting); /pbf craftfloor on|off
-- switches the floor in this addon.
local _, ns = ...

local CraftCost = {}
ns.CraftCost = CraftCost

CraftCost.MAX_PER_ITEM = 50     -- crafts kept per item
CraftCost.KEEP_DAYS = 365       -- crafts older than this are dropped
CraftCost.CAST_SECONDS = 120    -- a recipe started this long ago can still be the one crafted

-- Used when the app's data has no craftFloor (an older app).
CraftCost.DEFAULTS = {
    enabled = true, recorded = true, current = true, recordDays = 30, buyDays = 30,
    margin = 0, deposit = true, wait = true, cut = 0.05,
}

CraftCost.SOURCE_TEXT = {
    recorded = "cost when you crafted it",
    current = "today's material cost",
}

local lastRecipe = nil   -- { id, at }: the recipe last started in the profession window
local sessionCrafts, sessionSkipped = 0, 0

function CraftCost.InitDB(db)
    db.craftCosts = db.craftCosts or {}
end

local function App()
    return ns.Data and ns.Data.App and ns.Data:App() or nil
end

-- The rules: the app's, over the defaults.
function CraftCost.Settings()
    local out = {}
    for k, v in pairs(CraftCost.DEFAULTS) do
        out[k] = v
    end
    local app = App()
    local s = app and type(app.craftFloor) == "table" and app.craftFloor.settings
    if type(s) == "table" then
        for k, v in pairs(s) do
            out[k] = v
        end
    end
    return out
end

-- Today's costs from the app for `market` (else the market the app sent them
-- for): { items = { [itemID] = copper per unit }, mats = { [reagent] = copper } }.
function CraftCost.Today(market)
    local app = App()
    local all = app and type(app.craftFloor) == "table" and app.craftFloor.markets
    if type(all) ~= "table" then
        return nil
    end
    market = market or (ns.Data and ns.Data:CurrentMarket())
    if market and all[market] then
        return all[market]
    end
    for _, m in pairs(all) do
        return m
    end
    return nil
end

-- Average price paid per unit for an item in the Broker Buy tab in the last
-- `days` days, or nil.
function CraftCost.Paid(itemID, days, now)
    if not days or days <= 0 then
        return nil
    end
    local since = (now or time()) - days * 86400
    local units, spent = 0, 0
    for _, b in ipairs(ns.db and ns.db.buyLog or {}) do
        if b.itemID == itemID and (b.at or 0) >= since and (b.quantity or 0) > 0
            and (b.unitPrice or 0) > 0 then
            units = units + b.quantity
            spent = spent + b.quantity * b.unitPrice
        end
    end
    if units == 0 then
        return nil
    end
    return spent / units
end

-- Price of one unit of a reagent now: price, where it comes from ("paid",
-- "market", "vendor") or nil.
function CraftCost.ReagentPrice(itemID, settings, market, now)
    local paid = CraftCost.Paid(itemID, settings.buyDays, now)
    if paid then
        return paid, "paid"
    end
    local today = CraftCost.Today(market)
    local price = today and type(today.mats) == "table" and today.mats[itemID]
    if price and price > 0 then
        return price, "market"
    end
    local vendor = ns.db and ns.db.vendorPrices and ns.db.vendorPrices[itemID]
    if vendor and (vendor.price or 0) > 0 then
        return vendor.price, "vendor"
    end
    return nil
end

local function KnownBy(char, recipeID)
    for _, prof in pairs(ns.db and ns.db.known and ns.db.known[char] or {}) do
        if prof.recipes and prof.recipes[recipeID] then
            return true
        end
    end
    return false
end

-- The recipe that made `itemID`: the one last started when it makes this
-- item, else one of yours that makes it, else any recorded one.
function CraftCost.FindRecipe(itemID, now)
    local recipes = ns.db and ns.db.recipes or {}
    if lastRecipe and (now or time()) - lastRecipe.at <= CraftCost.CAST_SECONDS then
        local r = recipes[lastRecipe.id]
        if r and r.item == itemID then
            return lastRecipe.id, r
        end
    end
    local char = ns.Inventory and ns.Inventory.CharKey() or "?"
    local anyID, any
    for id, r in pairs(recipes) do
        if r.item == itemID and r.reagents and #r.reagents > 0 then
            if KnownBy(char, id) then
                return id, r
            end
            if not anyID or id < anyID then
                anyID, any = id, r
            end
        end
    end
    return anyID, any
end

function CraftCost.NoteRecipe(recipeID, now)
    if recipeID then
        lastRecipe = { id = recipeID, at = now or time() }
    end
end

-- Records one craft: `quantity` units of `itemID`, `returned` = the game's
-- resourcesReturned ({ { itemID, quantity }, ... }, reagents given back).
-- Returns the cost per unit, or nil (and why) when it cannot be known.
function CraftCost.Record(itemID, quantity, returned, now)
    now = now or time()
    if not (ns.db and itemID and itemID > 0) then
        return nil, "no item"
    end
    quantity = quantity and quantity > 0 and quantity or 1
    local recipeID, recipe = CraftCost.FindRecipe(itemID, now)
    if not recipe then
        sessionSkipped = sessionSkipped + 1
        return nil, "recipe not recorded (open the profession window once)"
    end
    local settings = CraftCost.Settings()
    local total = 0
    for _, r in ipairs(recipe.reagents or {}) do
        local price = CraftCost.ReagentPrice(r[1], settings, nil, now)
        if not price then
            sessionSkipped = sessionSkipped + 1
            return nil, "no price for reagent " .. tostring(r[1])
        end
        total = total + price * (r[2] or 1)
    end
    for _, back in ipairs(type(returned) == "table" and returned or {}) do
        local id = back.itemID or (type(back.reagent) == "table" and back.reagent.itemID) or back[1]
        local n = back.quantity or back[2] or 0
        local price = id and CraftCost.ReagentPrice(id, settings, nil, now)
        if price and n > 0 then
            total = total - price * n
        end
    end
    if total <= 0 then
        sessionSkipped = sessionSkipped + 1
        return nil, "no cost"
    end
    local cost = total / quantity
    local list = ns.db.craftCosts[itemID] or {}
    ns.db.craftCosts[itemID] = list
    list[#list + 1] = { at = now, units = quantity, cost = math.floor(cost + 0.5), recipe = recipeID }
    while #list > CraftCost.MAX_PER_ITEM
        or (#list > 0 and now - (list[1].at or 0) > CraftCost.KEEP_DAYS * 86400) do
        table.remove(list, 1)
    end
    sessionCrafts = sessionCrafts + 1
    return cost
end

-- Average recorded cost per unit of the crafts of the last `days` days:
-- cost, units (nil when none).
function CraftCost.Recorded(itemID, days, now)
    local since = (now or time()) - (days or 30) * 86400
    local units, spent = 0, 0
    for _, c in ipairs(ns.db and ns.db.craftCosts and ns.db.craftCosts[itemID] or {}) do
        if (c.at or 0) >= since and (c.units or 0) > 0 and (c.cost or 0) > 0 then
            units = units + c.units
            spent = spent + c.units * c.cost
        end
    end
    if units == 0 then
        return nil
    end
    return spent / units, units
end

-- The cost the floor uses: cost per unit and its source ("recorded" or
-- "current"), or nil.
function CraftCost.Cost(itemID, settings, market, now)
    settings = settings or CraftCost.Settings()
    if settings.recorded ~= false then
        local cost = CraftCost.Recorded(itemID, settings.recordDays, now)
        if cost then
            return cost, "recorded"
        end
    end
    if settings.current ~= false then
        local today = CraftCost.Today(market)
        local cost = today and type(today.items) == "table" and today.items[itemID]
        if cost and cost > 0 then
            return cost, "current"
        end
    end
    return nil
end

-- The crafting floor of an item: { price, cost, source, wait } or nil when
-- off or the item has no crafting cost. depositPerUnit: the deposit of one
-- unit for the chosen duration (nil = unknown, counted as 0).
function CraftCost.Floor(itemID, depositPerUnit, market, now)
    local settings = CraftCost.Settings()
    if settings.enabled == false or (ns.settings and ns.settings.craftFloor == false) then
        return nil
    end
    local cost, source = CraftCost.Cost(itemID, settings, market, now)
    if not cost then
        return nil
    end
    -- PR 4: the cut of the market sold in (5 % faction, 15 % neutral); the
    -- app's craftFloor cut is that of its home market only.
    local cut = ns.Data and ns.Data.Cut and ns.Data.Cut(market) or settings.cut or 0.05
    if cut >= 1 then
        cut = 0.05
    end
    local deposit = settings.deposit ~= false and depositPerUnit or 0
    local value = (cost * (1 + (settings.margin or 0)) + (deposit or 0)) / (1 - cut)
    local step = ns.PriceStep and ns.PriceStep() or 1
    return {
        price = math.ceil(value / step) * step, cost = cost, source = source,
        wait = settings.wait ~= false,
    }
end

-- One line for the load message and /pbf craftfloor.
function CraftCost.Report()
    local settings = CraftCost.Settings()
    local on = settings.enabled ~= false and not (ns.settings and ns.settings.craftFloor == false)
    local items, crafts = 0, 0
    for _, list in pairs(ns.db and ns.db.craftCosts or {}) do
        items = items + 1
        crafts = crafts + #list
    end
    local today = CraftCost.Today()
    local priced = 0
    for _ in pairs(today and type(today.items) == "table" and today.items or {}) do
        priced = priced + 1
    end
    local rule = {}
    if settings.recorded ~= false then
        rule[#rule + 1] = "cost when crafted"
    end
    if settings.current ~= false then
        rule[#rule + 1] = "today's material cost"
    end
    local text = string.format("Crafting floor: %s (%s, + AH cut%s%s). %d craft(s) of %d item(s) recorded; today's cost of %d item(s) from the app.",
        on and "on" or "off", #rule > 0 and table.concat(rule, ", else ") or "no cost used",
        settings.deposit ~= false and " and deposit" or "",
        (settings.margin or 0) > 0 and string.format(", + %d %% profit", math.floor(settings.margin * 100 + 0.5)) or "",
        crafts, items, priced)
    if sessionCrafts + sessionSkipped > 0 then
        text = text .. string.format(" This session: %d recorded, %d without a cost.", sessionCrafts, sessionSkipped)
    end
    return text
end

-- Events -------------------------------------------------------------------------------

ns.On("DB_READY", function()
    CraftCost.InitDB(ns.db)
    if hooksecurefunc and C_TradeSkillUI and type(C_TradeSkillUI.CraftRecipe) == "function" then
        hooksecurefunc(C_TradeSkillUI, "CraftRecipe", function(recipeID)
            CraftCost.NoteRecipe(recipeID)
        end)
    end
end)

ns.RegisterEvent("UNIT_SPELLCAST_SUCCEEDED", function(_, unit, _, spellID)
    if unit == "player" and spellID and ns.db and ns.db.recipes and ns.db.recipes[spellID] then
        CraftCost.NoteRecipe(spellID)
    end
end)

ns.RegisterEvent("TRADE_SKILL_ITEM_CRAFTED_RESULT", function(_, data)
    if type(data) ~= "table" or not data.itemID or data.itemID == 0 or data.isEnchant == true then
        return
    end
    local itemID, quantity = ns.Readable(data.itemID), ns.Readable(data.quantity)
    if not itemID then
        return
    end
    local ok, err = pcall(CraftCost.Record, itemID, quantity, data.resourcesReturned)
    if not ok then
        ns.Print("Crafting cost not recorded: " .. tostring(err))
    end
end)
