-- Price Broker Forever: the app's data (PriceBrokerForever_AppData) and the
-- suggested price.
--
-- The desktop app writes the global PriceBrokerForever_AppData into the
-- separate addon folder PriceBrokerForever_Data (see the README). Layout:
--   formatVersion = 1, generatedAt = unix time, region = "eu",
--   homeMarket = "pve_horde",            -- the app's "My auction house"
--   realms = { ["Realm"] = "pve" },      -- realm name -> server type
--   suffixes = { [bonusID] = "of the Bear" },
--   fields = { "p2", "p8", ... },        -- order of the values of each item
--   snapshotTimes = true,                -- PR A0: markets state their scan time
--   markets = { pve_horde = { name = "PvE Horde", dataAt = unix time,
--       marketSnapshotAt = unix time,    -- newest auction scan behind the prices
--       computedAt = .., publishedAt = .., -- the statistics run (when known)
--       items = { [itemID] = { values in the order of fields } },
--       variants = { [itemID] = { ["of the Bear"] = { values } } } } }
local _, ns = ...

local Data = {}
ns.Data = Data

Data.FORMAT_VERSION = 1
Data.FACTIONS = { Alliance = "alliance", Horde = "horde" }
Data.SERVER_TYPE_NAMES = { pve = "PvE", pvp = "PvP", rp = "RP", rp_pvp = "RP-PvP", other = "Other" }
Data.FACTION_NAMES = { alliance = "Alliance", horde = "Horde", neutral = "Neutral" }

function Data:App()
    local app = PriceBrokerForever_AppData
    if type(app) ~= "table" or type(app.markets) ~= "table" then
        return nil
    end
    return app
end

-- Problem with the app data as a sentence, or nil when it is usable.
function Data:Problem()
    local app = self:App()
    if not app then
        return "No prices from the Auction Forever app yet. In the app open Settings > Price Broker Forever, export, then type /reload."
    end
    if (app.formatVersion or 0) > self.FORMAT_VERSION then
        return "The app's price file is newer than this addon. Update Price Broker Forever."
    end
    return nil
end

-- Report 45 F9 (PR A0): how old a market's prices are. Returns
--   age (seconds, or nil when unknown), kind, at:
--   "scan"    the newest auction scan the app's statistics of the market
--             were computed from (marketSnapshotAt). Re-exporting or
--             recomputing over the same scans does not change it.
--   "file"    a file of an app before PR A0 (no snapshotTimes): only when the
--             file was written is known (generatedAt, the old behaviour),
--             always labelled as such ("exported ... ago").
--   "unknown" the file states scan times but not this market's, or the
--             market has no statistics time at all: never shown as fresh.
function Data.MarketAgeOf(app, market, now)
    now = now or time()
    local m = type(app) == "table" and type(app.markets) == "table" and app.markets[market] or nil
    local at = type(m) == "table" and tonumber(m.marketSnapshotAt) or nil
    if at and at > 0 then
        return math.max(0, now - at), "scan", at
    end
    local written = type(app) == "table" and tonumber(app.generatedAt) or nil
    if type(m) == "table" and not app.snapshotTimes and written and written > 0
        and (m.dataAt == nil or (tonumber(m.dataAt) or 0) > 0) then
        return math.max(0, now - written), "file", written
    end
    return nil, "unknown", nil
end

function Data:MarketAge(market, now)
    return Data.MarketAgeOf(self:App(), market or (self:CurrentMarket()), now)
end

-- The age as words: "2.0 h old", "exported 2.0 h ago", "of unknown age";
-- `short` (narrow places): "data 2.0 h old", "file 2.0 h old", "data age ?".
function Data.AgeWords(age, kind, short)
    if kind == "scan" then
        return (short and "data " or "") .. ns.FormatAge(age) .. " old"
    elseif kind == "file" then
        return short and ("file " .. ns.FormatAge(age) .. " old") or ("exported " .. ns.FormatAge(age) .. " ago")
    end
    return short and "data age ?" or "of unknown age"
end

-- Stale for the warnings: older than `limit`, or of unknown age.
function Data.AgeStale(age, limit)
    return age == nil or age > (limit or 86400)
end

function Data:StatusText()
    local problem = self:Problem()
    if problem then
        return problem
    end
    local app = self:App()
    local count = 0
    for _ in pairs(app.markets) do
        count = count + 1
    end
    return string.format("Prices from the app: %d market(s), exported %s ago.", count,
        ns.FormatAge(time() - (app.generatedAt or 0)))
end

-- Lines printed in chat when the addon loads (and by /pbf): what the app sent.
function Data:LoadReport()
    local problem = self:Problem()
    if problem then
        return { "|cffff6060" .. problem .. "|r" }
    end
    local app = self:App()
    local lines = {}
    local GetMetadata = (C_AddOns and C_AddOns.GetAddOnMetadata) or GetAddOnMetadata
    local dataVersion = GetMetadata and GetMetadata("PriceBrokerForever_Data", "Version") or nil
    lines[#lines + 1] = string.format("App prices: exported %s (%s ago), region %s, data format %d%s.",
        date("%Y-%m-%d %H:%M", app.generatedAt or 0), ns.FormatAge(time() - (app.generatedAt or 0)),
        tostring(app.region or "?"), app.formatVersion or 0,
        dataVersion and (", data addon " .. dataVersion) or "")
    local parts, total = {}, 0
    for _, key in ipairs(self:MarketKeys()) do
        local m = app.markets[key]
        local n = 0
        for _ in pairs(m.items or {}) do
            n = n + 1
        end
        for _, variants in pairs(m.variants or {}) do
            for _ in pairs(variants) do
                n = n + 1
            end
        end
        total = total + n
        parts[#parts + 1] = string.format("%s %d", self.MarketName(key), n)
    end
    lines[#lines + 1] = string.format("Items with a price: %d (%s).", total, table.concat(parts, ", "))
    local current = app.markets[self:CurrentMarket()]
    if current and app.timingHours then
        local index = {}
        for i, name in ipairs(app.fields or {}) do
            index[name] = i
        end
        local now, wait, slots = 0, 0, index.when
        for _, values in pairs(slots and current.items or {}) do
            local when = values[slots]
            if when == "now" or when == "stuck" then
                now = now + 1
            elseif when then
                wait = wait + 1
            end
        end
        if now + wait > 0 then
            lines[#lines + 1] = string.format("Timing (%s, %d h price): sell now %d item(s), better to wait %d.",
                self.MarketName(self:CurrentMarket()), app.timingHours, now, wait)
        end
    end
    if app.objective then
        lines[#lines + 1] = string.format("Recommended price aims at: %s (app Settings, Price algorithm).",
            app.objective)
    end
    local realms = 0
    for _ in pairs(app.realms or {}) do
        realms = realms + 1
    end
    local serverType, how = self:ServerType()
    local realm = GetRealmName and GetRealmName() or "?"
    local source = { realm = "learnt from your scans", home = "the app's My auction house", default = "default" }
    lines[#lines + 1] = string.format("Realm %s: %s server (%s); %d realm(s) known. Home market: %s.",
        realm, self.SERVER_TYPE_NAMES[serverType] or serverType, source[how] or how, realms,
        self.MarketName(app.homeMarket or "?"))
    local toBuy = ns.Buy and #ns.Buy.List(self:CurrentMarket()) or 0
    local allToBuy = type(app.shopping) == "table" and #app.shopping or 0
    local bought, spent = 0, 0
    if ns.Buy then
        bought, spent = ns.Buy.Summary()
    end
    local chars, held = 0, 0
    if ns.Inventory then
        chars, held = ns.Inventory.Summary()
    end
    lines[#lines + 1] = string.format("Buy list: %d here (%d in every market). Purchases logged: %d (%s). Inventory saved for %d character(s), %d items.",
        toBuy, allToBuy, bought, ns.MoneyText(spent), chars, held)
    local others = ns.Buy and ns.Buy.ForOthers and ns.Buy.ForOthers(self:CurrentMarket()) or 0
    if others > 0 then
        lines[#lines + 1] = string.format("Craft materials: %d %s for your other characters (app, Crafting page, \"Buy list for\").",
            others, others == 1 and "entry is" or "entries are")
    end
    local market = self:CurrentMarket()
    local age, kind, at = self:MarketAge(market)
    local m = app.markets[market]
    if m then   -- PR A0: the times behind this market's prices, each one apart
        local function When(t)
            t = tonumber(t)
            return t and t > 0 and (date("%Y-%m-%d %H:%M", t) .. " (" .. ns.FormatAge(time() - t) .. " ago)")
                or "unknown"
        end
        local loaded = ns.Journal and ns.Journal.loadedAt
        lines[#lines + 1] = string.format("Data of %s: newest scan %s; statistics computed %s, published %s; file written %s%s.",
            self.MarketName(market), kind == "scan" and When(at) or "unknown",
            When(m.computedAt or m.dataAt), When(m.publishedAt), When(app.generatedAt),
            loaded and ("; loaded " .. When(loaded)) or "")
    end
    if kind == "unknown" then
        lines[#lines + 1] = "|cffff8040The age of the prices of " .. self.MarketName(market)
            .. " is unknown: run the app, then /reload.|r"
    elseif age > 86400 then
        lines[#lines + 1] = "|cffff8040The prices are more than a day old: run the app, then /reload.|r"
    end
    return lines
end

-- Markets -----------------------------------------------------------------------

function Data.SplitMarket(key)
    local serverType, faction = (key or ""):match("^(.+)_([a-z]+)$")
    return serverType, faction
end

function Data.MarketName(key)
    local app = Data:App()
    if app and app.markets[key] and app.markets[key].name then
        return app.markets[key].name
    end
    local serverType, faction = Data.SplitMarket(key)
    if not serverType then
        return tostring(key)
    end
    return (Data.SERVER_TYPE_NAMES[serverType] or serverType) .. " " .. (Data.FACTION_NAMES[faction] or faction)
end

-- Market keys present in the app data, sorted.
function Data:MarketKeys()
    local keys = {}
    local app = self:App()
    if app then
        for key in pairs(app.markets) do
            keys[#keys + 1] = key
        end
    end
    table.sort(keys)
    return keys
end

-- Faction of the auction house you are at: the auctioneer's faction, or
-- neutral for goblin (Blackwater) auctioneers.
function Data.HouseFaction()
    local npcFaction = ns.Readable(UnitFactionGroup("npc"))
    if Data.FACTIONS[npcFaction] then
        return Data.FACTIONS[npcFaction]
    end
    if UnitExists("npc") then
        return "neutral"
    end
    local playerFaction = ns.Readable(UnitFactionGroup("player"))
    return Data.FACTIONS[playerFaction] or "neutral"
end

-- Server type of this realm: from the app (it learns realms from the
-- scanner addon), else the server type of the app's home market, else PvE.
function Data:ServerType()
    local app = self:App()
    local realm = GetRealmName and GetRealmName() or nil
    if app and app.realms and realm and app.realms[realm] then
        return app.realms[realm], "realm"
    end
    if app and app.homeMarket then
        local serverType = Data.SplitMarket(app.homeMarket)
        if serverType then
            return serverType, "home"
        end
    end
    return "pve", "default"
end

-- The market key in use and how it was chosen ("manual", "realm", "home", "default").
function Data:CurrentMarket()
    local chosen = ns.settings and ns.settings.market or "auto"
    if chosen ~= "auto" then
        return chosen, "manual"
    end
    local serverType, how = self:ServerType()
    return serverType .. "_" .. self.HouseFaction(), how
end

-- Items --------------------------------------------------------------------------

-- Parts of an item link's item string, as strings ("" for empty fields).
function Data.ItemStringParts(link)
    local itemString = type(link) == "string" and link:match("item[%-%d:]+") or nil
    if not itemString then
        return nil
    end
    local parts = {}
    local start = 1
    while true do
        local stop = itemString:find(":", start, true)
        if not stop then
            parts[#parts + 1] = itemString:sub(start)
            break
        end
        parts[#parts + 1] = itemString:sub(start, stop - 1)
        start = stop + 1
    end
    return parts
end

-- The random suffix ("of the Bear") of an item link, or "" (same rule as the
-- app: the suffix ID field or one of the bonus IDs, named by app.suffixes).
function Data:SuffixOf(link)
    local parts = self.ItemStringParts(link)
    local app = self:App()
    if not parts or not app or type(app.suffixes) ~= "table" then
        return ""
    end
    local ids = {}
    local suffixID = tonumber(parts[8])
    if suffixID then
        ids[#ids + 1] = math.abs(suffixID)
    end
    local count = tonumber(parts[14])
    if count then
        for i = 15, 14 + count do
            local bonus = tonumber(parts[i])
            if bonus then
                ids[#ids + 1] = bonus
            end
        end
    end
    for _, id in ipairs(ids) do
        if app.suffixes[id] then
            return app.suffixes[id]
        end
    end
    return ""
end

-- Turns the positional values of an item into a table by field name.
local function Named(app, values)
    if type(values) ~= "table" then
        return nil
    end
    local entry = {}
    for index, name in ipairs(app.fields or {}) do
        entry[name] = values[index]
    end
    return entry
end

-- App data of one item in one market: { p2, p8, p24, floor, ... } or nil.
function Data:Entry(itemID, suffix, market)
    local app = self:App()
    if not app or not itemID then
        return nil
    end
    local m = app.markets[market or self:CurrentMarket()]
    if not m then
        return nil
    end
    if suffix and suffix ~= "" then
        local variants = m.variants and m.variants[itemID]
        return variants and Named(app, variants[suffix]) or nil
    end
    return Named(app, m.items and m.items[itemID])
end

function Data:EntryForLink(itemID, link, market)
    return self:Entry(itemID, self:SuffixOf(link), market)
end

-- The recommended price for selling within `hours` (the app's model aims at
-- an 80 % chance; that is a target, not a measured chance), falling
-- back to the nearest other horizon. Returns price, horizon used. When the
-- app aims at the most gold per hour or a balance of both (objective, 2026-12
-- review P5), its one recommended price (rec) is used whatever `hours` is.
function Data.AppPrice(entry, hours, objective)
    if not entry then
        return nil
    end
    if objective and objective ~= "chance" and entry.rec and entry.rec > 0 then
        return entry.rec, "rec"
    end
    local order = { [2] = { 2, 8, 24 }, [8] = { 8, 24, 2 }, [24] = { 24, 8, 2 } }
    for _, h in ipairs(order[hours] or order[8]) do
        local price = entry["p" .. h]
        if price and price > 0 then
            return price, h
        end
    end
    if entry.p50 and entry.p50 > 0 then
        return entry.p50, nil
    end
    return nil
end

-- Flip resale price ------------------------------------------------------------------

-- The resale price the app calculated for a flip of this item: the one of
-- the buy list entry you bought it with in the Broker Buy tab (kept in the
-- purchase log for settings.flipPriceDays days, so it is still there when
-- the app has dropped the entry), else the one of the app's buy list now.
-- That price is the ORIGINAL TARGET of the investment, a historical
-- reference (report 45, decision 12): it is the recommended price only
-- while the app's evidence says it still sells (Data:FlipCheck).
-- Returns price (copper per unit), where it comes from and its check
-- (Data:FlipCheck), or nil. `now` is the time (for the tests).
function Data:FlipPrice(itemID, suffix, market, now)
    suffix = suffix or ""
    market = market or self:CurrentMarket()
    now = now or time()
    local days = ns.settings and ns.settings.flipPriceDays or 14
    local log = ns.db and ns.db.buyLog or {}
    local price, from
    for i = #log, 1, -1 do
        local b = log[i]
        if b.itemID == itemID and (b.suffix or "") == suffix and b.market == market
            and b.resell and b.resell > 0 then
            if now - (b.at or 0) <= days * 86400 then
                price, from = b.resell, "bought"
            end
            break
        end
    end
    if not price then
        local app = self:App()
        for _, e in ipairs(app and type(app.shopping) == "table" and app.shopping or {}) do
            if e.itemID == itemID and (e.suffix or "") == suffix and e.market == market
                and e.resell and e.resell > 0 then
                price, from = e.resell, "list"
                break
            end
        end
    end
    if not price then
        return nil
    end
    return price, from, self:FlipCheck(price, self:Entry(itemID, suffix, market), now)
end

Data.FLIP_REASON = {
    bought = "flip resale price the app calculated when you bought it",
    list = "flip resale price of the app's buy list",
}

-- The newest evidence older than this (hours) cannot validate a target:
-- the app's Settings (Flipping, "Original flip target: evidence valid for"),
-- exported as flipTarget.maxAgeH; 6 h when the app does not say.
Data.FLIP_TARGET_MAX_AGE_H = 6

-- Is the original target `target` still supported? The app checks the
-- recent support of each flip's resale price (PR #148, flipsupport.py) and
-- exports, per market + item + suffix, its state (fs: supported /
-- low_volume / low_activity / stale), the resale price checked (fsR) and the
-- newest scan the check read (fsAt). No statistics are made here: the target
-- is supported when that state is "supported", the price checked is at least
-- the target (units bought at fsR or more were also bought at the target or
-- more) and the evidence is fresh. Returns { ok, status, state, price, at,
-- ageH, text }: status "supported", "unsupported" (not selling recently) or
-- "unknown" (cannot be checked: no evidence, e.g. an older app, evidence too
-- old, or the app's own data out of date).
function Data:FlipCheck(target, entry, now)
    now = now or time()
    local app = self.App and self:App() or nil
    local maxAge = tonumber(app and type(app.flipTarget) == "table" and app.flipTarget.maxAgeH)
        or Data.FLIP_TARGET_MAX_AGE_H
    local c = { ok = false, status = "unknown", state = entry and entry.fs or nil,
                price = entry and tonumber(entry.fsR) or nil, at = entry and tonumber(entry.fsAt) or nil }
    if not (c.state and c.at and c.at > 0) then
        c.text = "cannot be checked: the app sent no recent-sales evidence for it"
        return c
    end
    c.ageH = (now - c.at) / 3600
    if c.ageH > maxAge then
        c.text = string.format("cannot be checked: the app's evidence is %d h old", math.floor(c.ageH))
    elseif c.state == "stale" then
        c.text = "cannot be checked: the app's data were out of date"
    elseif c.state == "supported" and c.price and target and target <= c.price then
        c.ok, c.status, c.text = true, "supported", "selling recently"
    else
        c.status, c.text = "unsupported", "not selling recently"
    end
    return c
end

-- Short form of a check for the screen: "not selling recently" or "cannot be checked".
function Data.FlipCheckShort(check)
    if check and check.status == "supported" then
        return "selling recently"
    end
    return (check and check.status == "unsupported") and "not selling recently" or "cannot be checked"
end

-- The note added to the recommendation when flip mode does not use the
-- original target (Journal code FLIP_TARGET_UNSUPPORTED).
function Data.FlipTargetNote(target, check)
    local money = ns.MoneyString or tostring
    return string.format("original target of the flip (%s) not used: %s", money(target),
        check and check.text or "cannot be checked")
end

-- Suggested price ------------------------------------------------------------------

-- Cheapest unit price among the auctions that are not yours.
function Data.LowestCompetitor(auctions)
    local lowest
    for _, a in ipairs(auctions or {}) do
        if not a.mine and a.unitPrice and a.unitPrice > 0 then
            if not lowest or a.unitPrice < lowest then
                lowest = a.unitPrice
            end
        end
    end
    return lowest
end

function Data.Undercut(price, percent)
    local step = ns.PriceStep()
    local value
    if percent and percent > 0 then
        value = math.floor(price * (1 - percent / 100) / step) * step
    else
        value = math.floor((price - 1) / step) * step
    end
    if value >= price then
        value = price - step
    end
    if value < step then
        value = step
    end
    return value
end

-- How long to wait (2.1.0): every Wait has a time. ------------------------------------

-- Units of other sellers listed under `price` in the live search.
function Data.UnitsUnder(auctions, price)
    local n = 0
    for _, a in ipairs(auctions or {}) do
        if not a.mine and a.unitPrice and price and a.unitPrice < price then
            n = n + (a.quantity or 1)
        end
    end
    return n
end

-- Units bought an hour (the app's sales per hour, else a usual day / 24,
-- else a usual 8 h / 8), or nil.
function Data.SalesPerHour(entry)
    if not entry then
        return nil
    end
    for _, f in ipairs({ { "vel", 1 }, { "d24", 24 }, { "d8", 8 } }) do
        local v = tonumber(entry[f[1]])
        if v and v > 0 then
            return v / f[2]
        end
    end
    return nil
end

-- The wait before a price `threshold` (the floor, the crafting cost) can
-- sell: { hours, at, units, rate, source }. source "live": the other
-- sellers' units under the threshold in the live search / the sales per
-- hour; "app": the app's own wait (from its last download); "recheck": no
-- way to count it, wait the app's waitRecheckH and look again.
function Data.WaitEstimate(entry, auctions, threshold, now)
    now = now or time()
    local app = Data.App and ns.Data:App() or nil
    local maxH = app and tonumber(app.waitMaxH) or 72
    local est = { source = "recheck" }
    local units = threshold and Data.UnitsUnder(auctions, threshold) or 0
    local rate = Data.SalesPerHour(entry)
    if units > 0 and rate then
        est.source, est.units, est.rate = "live", units, rate
        est.hours = units / rate
    elseif entry and entry.at and entry.at > now and (entry.when == "queue" or entry.when == "later"
        or entry.when == "days") then
        est.source, est.hours = "app", (entry.at - now) / 3600
    end
    if not est.hours then
        est.hours = app and tonumber(app.waitRecheckH) or 6
    end
    est.long = est.hours > maxH
    est.hours = math.max(1, math.min(est.hours, maxH))
    est.at = now + est.hours * 3600
    return est
end

local function Count(n)
    if n >= 10 then
        local s = tostring(math.floor(n + 0.5))
        return (s:reverse():gsub("(%d%d%d)", "%1,"):reverse():gsub("^,", ""))
    end
    return string.format("%.1f", n)
end

-- "Wait about 3 h, until 14:00" / "Wait about 2 days, until Sat 14:00" /
-- "Wait more than 3 days, check again Sat 14:00".
function Data.WaitHeadline(est)
    local h = est.hours
    if est.long then
        return string.format("Wait more than %d days, check again %s", math.floor(h / 24 + 0.5),
            date("%a %H:%M", est.at))
    elseif h >= 24 then
        local days = math.floor(h / 24 + 0.5)
        return string.format("Wait about %d day%s, until %s", days, days == 1 and "" or "s",
            date("%a %H:%M", est.at))
    end
    return string.format("Wait about %d h, until %s", math.max(1, math.floor(h + 0.5)),
        date("%H:%M", est.at))
end

-- Why that long, in a few words, or nil.
function Data.WaitDetail(est, threshold)
    local money = ns.MoneyString or tostring
    if est.source == "live" then
        return string.format("%s units are listed under %s; buyers take about %s an hour",
            Count(est.units), money(threshold), Count(est.rate))
    elseif est.source == "app" then
        return "the app's estimate at its last download"
    end
    return "no way to count it (no sales rate known): look again then"
end

-- The wall rule for materials (2.3.0, app section 22) --------------------------------

-- The price levels of the other sellers, cheapest first: { {price, units} }.
function Data.Levels(auctions)
    local by = {}
    for _, a in ipairs(auctions or {}) do
        if not a.mine and a.unitPrice and a.unitPrice > 0 then
            by[a.unitPrice] = (by[a.unitPrice] or 0) + (a.quantity or 1)
        end
    end
    local levels = {}
    for price, units in pairs(by) do
        levels[#levels + 1] = { price, units }
    end
    table.sort(levels, function(a, b) return a[1] < b[1] end)
    return levels
end

-- The wall price of a commodity, or nil (rule off, no auctions, no daily
-- sales known). Among the first wall.levels levels the one with the most
-- units is the wall; when the units below it are at most wall.guard of a
-- usual day of sales (entry.d24), the price is just under the wall, else just
-- under the cheapest; never above max(P75 of sales, cheapest) (capP75).
-- Returns price, info = { atWall, wall, below, daily, hours } (hours: the
-- expected time to sell `qty` units at that price, when sales per hour are known).
function Data.WallPrice(entry, auctions, wall, qty)
    wall = wall or {}
    if wall.on == false or not entry then
        return nil
    end
    local daily = tonumber(entry.d24)
    local levels = Data.Levels(auctions)
    if #levels == 0 or not daily or daily <= 0 then
        return nil
    end
    local n = math.min(#levels, wall.levels or 10)
    local w = 1
    for i = 2, n do
        if levels[i][2] > levels[w][2] then
            w = i
        end
    end
    local below = 0
    for i = 1, w - 1 do
        below = below + levels[i][2]
    end
    local level = levels[1][1]
    local atWall = false
    if w > 1 and below <= (wall.guard or 0.25) * daily then
        level, atWall = levels[w][1], true
    end
    local capped = false
    if wall.capP75 ~= false and entry.p75 and entry.p75 > 0 then
        local cap = math.max(entry.p75, levels[1][1])
        if cap < level then
            level, capped = cap, true
        end
    end
    local price = Data.Undercut(level)
    local ahead = 0
    for _, l in ipairs(levels) do
        if l[1] <= price then
            ahead = ahead + l[2]
        end
    end
    local rate = Data.SalesPerHour(entry)
    local info = { atWall = atWall, capped = capped, wall = levels[w][1], below = below, daily = daily,
        ahead = ahead, rate = rate }
    if rate then
        info.hours = (ahead + (qty or 1)) / rate
    end
    return price, info
end

-- Gear by item + suffix (2.2.0, app section 21) ---------------------------------------

local GEAR_HOURS = { 2, 8, 24 }

-- The plan for one piece of gear (an entry with the app's gear fields), or
-- nil: { price, hours, chance, ev, alt, altWhat, post, why }.
-- ctx = { deposits = { [2] = c, [8] = c, [24] = c } (the game's deposit of
-- each listing time), vendor = what a vendor pays, cut = AH cut }.
-- The price is the app's (just under the cheapest auction of the same
-- suffix at its download, capped, stepped down after unsold auctions),
-- moved to just under the cheapest auction now when that is between the
-- app's dump limit (its usual price x dump) and its cap. Each listing time
-- gets its expected gold: chance x price x (1 - cut) - (1 - chance) x deposit;
-- the best one is used. post = false when the vendor or disenchanting value
-- is higher (by the app's minMargin) and the app gives that advice.
-- PR 4: the chance of a gear plan as text. The app's gear figure is the
-- share of this item + suffix sold within the plan's listing time in its
-- history (not conditioned on the price, review P1-10), so no chance at the
-- plan's price is claimed; the expected gold of the plan uses that history.
-- The plan itself (its choice of listing time) is unchanged.
function Data.GearChanceText(entry, plan)
    local money = ns.MoneyString or tostring
    local cs = (entry and Data.IsVariantChance(entry.cs)) and entry.cs or "variant"
    return string.format("%s at %s; %s", Data.NOT_ESTIMATED, money(plan.price),
        Data.VariantText({ cs = cs }, plan.hours, plan.chance))
end

function Data.GearPlan(entry, auctions, ctx, app)
    if not entry or not entry.gpr or entry.gpr <= 0 then
        return nil
    end
    local g = app and app.gear or {}
    if g.on == false then
        return nil
    end
    ctx = ctx or {}
    local price, why = entry.gpr, "app's gear price for this item + suffix"
    local lowest = Data.LowestCompetitor(auctions)
    if lowest then
        local under = Data.Undercut(lowest)
        local dumpLimit = math.floor((entry.gref or entry.gpr) * (g.dump or 0.8))
        local cap = entry.gcap or entry.gpr
        local stepped = (entry.gst or 0) >= (g.stepAfter or 2)
        if under < price and under >= dumpLimit then
            price, why = under, "just under the cheapest auction of this suffix now"
        elseif under > price and under <= cap and not stepped then
            price, why = under, "just under the cheapest auction of this suffix now (above the app's price)"
        elseif under < dumpLimit then
            why = "the cheapest auction now is a dump far below the usual price: app's gear price"
        end
    end
    local cut = ctx.cut or Data.Cut(ctx.market)
    local best
    for _, h in ipairs(GEAR_HOURS) do
        local chance = tonumber(entry["g" .. h])
        if chance then
            local deposit = ctx.deposits and ctx.deposits[h] or 0
            local ev = chance * price * (1 - cut) - (1 - chance) * deposit
            if not best or ev > best.ev + 0.5 then
                best = { hours = h, chance = chance, ev = ev, deposit = deposit }
            end
        end
    end
    if not best then
        return nil
    end
    local vendor = tonumber(ctx.vendor) or tonumber(entry.gvend) or 0
    local de = tonumber(entry.gde) or 0
    local alt, altWhat = vendor, "vendor"
    if de > alt then
        alt, altWhat = de, "disenchant"
    end
    local plan = {
        price = price, hours = best.hours, chance = best.chance, ev = best.ev,
        deposit = best.deposit, alt = alt, altWhat = altWhat, why = why, post = true,
    }
    if g.vendorAdvice ~= false and alt > 0 and best.ev < alt + (g.minMargin or 0) then
        plan.post = false
    end
    return plan
end

-- The price to fill in. Returns price (copper per unit or nil) and the
-- reason as a short sentence. flipPrice, flipFrom, flipCheck: Data:FlipPrice
-- of the item (used by the "flip" mode). craft: CraftCost.Floor of the item (the
-- crafting cost floor, checked after every other rule), or nil.
-- ctx (UI.SuggestContext): { commodity, qty, deposits, vendor, cut } for the
-- wall rule (commodities) and the gear plan (gear), or nil.
-- Report 45, decision 12: the flip mode uses the original target only when
-- its check says it is supported (flipCheck.ok); otherwise, or without a
-- check, the item gets the Smart recommendation (with its floors and Wait)
-- and the reason says that the original target was not used and why.
function Data.Suggest(entry, auctions, settings, flipPrice, flipFrom, craft, now, gear, flipCheck)
    if (settings.priceMode or "smart") ~= "flip" then
        return Data.SuggestPrice(entry, auctions, settings, nil, nil, craft, now, gear)
    end
    if flipPrice and flipCheck and flipCheck.ok then
        return Data.SuggestPrice(entry, auctions, settings, flipPrice, flipFrom, craft, now, gear)
    end
    -- not a flip, or its original target is not supported now: the usual price
    local smart = setmetatable({ priceMode = "smart" }, { __index = settings })
    local price, reason, estimate, plan = Data.SuggestPrice(entry, auctions, smart, nil, nil, craft,
        now, gear)
    if flipPrice and type(reason) == "string" then
        local note = Data.FlipTargetNote(flipPrice, flipCheck)
        reason = reason:find("%.$") and (reason .. " The " .. note .. ".") or (reason .. "; " .. note)
    elseif flipPrice then
        reason = "The " .. Data.FlipTargetNote(flipPrice, flipCheck)
    end
    return price, reason, estimate, plan
end

-- Review R-01 (PO 20-12): an item with a flip's original target that is not
-- supported now (not selling recently, or it cannot be checked) gets its
-- price from the live auctions (the Smart fallback: the cheapest auction,
-- the floor, Wait). Until that search has answered, the app's price alone
-- could be close to the target just discarded (Earthroot: target 146c,
-- app price 145c, floor 82c, cheapest auction 50c -> Wait). So no automatic
-- price is offered while the search runs ("pending") or when it gave no
-- answer ("failed"); a price you type is still yours to post.
-- Only for items with an original target (other items keep today's
-- behaviour), in the Flip, Smart and Undercut price modes: Undercut also
-- needs the live auctions and, before they answer, would fall back to the
-- app's price as if there were "no other auctions" (independent review
-- P1-1). Not in the App mode: posting at the app's price without reading
-- the auction house is what that mode is for, chosen by you in Settings.
-- searchState: the state of the live search of this item ("done",
-- "waiting", "searching", "timeout", or nil when there is none).
-- Returns nil (no live check needed), "pending" or "failed".
function Data.LiveCheck(flipPrice, flipCheck, settings, searchState)
    if not flipPrice or (flipCheck and flipCheck.ok) then
        return nil
    end
    local mode = settings and settings.priceMode or "smart"
    if mode == "app" then
        return nil
    end
    if searchState == "done" then
        return nil
    end
    if searchState == "waiting" or searchState == "searching" then
        return "pending"
    end
    return "failed"
end

Data.LIVE_CHECK_TEXT = {
    pending = "Checking live market...",
    failed = "Could not check the live market: the auction house gave no answer or was not searched."
        .. " Type a price to post anyway, or click Refresh",
}

-- The reason shown while no automatic price is offered (Data.LiveCheck).
function Data.LiveCheckReason(live, flipPrice, flipCheck)
    return Data.LIVE_CHECK_TEXT[live] .. "; " .. Data.FlipTargetNote(flipPrice, flipCheck)
end

function Data.SuggestPrice(entry, auctions, settings, flipPrice, flipFrom, craft, now, gear)
    local hours = settings.sellWithin or 8
    local app = Data.App and ns.Data:App() or nil
    local mode0 = settings.priceMode or "smart"
    -- A/B test of the new rules (app section 24): items of the "old" arm are
    -- priced the old way (no gear plan, no wall), for a fair comparison.
    local newRules = not (entry and entry.abOld == 1)
    local plan = newRules and (mode0 == "smart" or mode0 == "app")
        and Data.GearPlan(entry, auctions, gear, app) or nil
    if entry then
        entry.gearHours = plan and plan.hours or nil
    end
    if plan then
        local money = ns.MoneyString or tostring
        if not plan.post then
            local verb = plan.altWhat == "disenchant" and "Disenchant it" or "Sell it to a vendor"
            return nil, string.format("%s: it is worth %s that way; posting at %s is expected to"
                .. " bring %s (%s, deposit %s). Type a price to post anyway.",
                verb, money(plan.alt), money(plan.price), money(math.max(0, math.floor(plan.ev))),
                Data.GearChanceText(entry, plan), money(plan.deposit or 0)), nil, plan
        end
        local price, reason = plan.price, string.format("gear: %s; %s, expected %s", plan.why,
            Data.GearChanceText(entry, plan), money(math.max(0, math.floor(plan.ev))))
        if craft and craft.price and craft.price > 0 and price < craft.price then
            price, reason = craft.price, "raised to your crafting cost + AH costs"
        end
        return ns.RoundPrice(price), reason, nil, plan
    end
    local wallPrice, wallInfo
    if newRules and mode0 == "smart" and gear and gear.commodity then
        wallPrice, wallInfo = Data.WallPrice(entry, auctions, app and app.wall, gear.qty)
    end
    if entry then
        entry.wallHours = nil
        if wallInfo and wallInfo.hours and not (app and app.wall and app.wall.duration == false) then
            local need = wallInfo.hours * (app and app.wall and app.wall.cover or 1.5)
            entry.wallHours = (need <= 2 and 2) or (need <= 8 and 8) or 24
        end
    end
    local appPrice, used = Data.AppPrice(entry, hours, app and app.objective)
    local lowest = Data.LowestCompetitor(auctions)
    local undercut = lowest and Data.Undercut(lowest, settings.undercutPercent) or nil
    local mode = settings.priceMode or "smart"
    local price, reason

    local appReason
    if appPrice then
        if used == "rec" then
            appReason = string.format("app recommended price (%s)", app and app.objective or "")
        elseif used == hours then
            appReason = string.format("app price for selling within %d h", hours)
        elseif used then
            appReason = string.format("app price for %d h (no %d h price)", used, hours)
        else
            appReason = "app median sale price (no sell-time price)"
        end
    end

    if mode == "flip" and flipPrice then
        -- the original target, checked by Data.Suggest (decision 12)
        price, reason = flipPrice, (Data.FLIP_REASON[flipFrom] or Data.FLIP_REASON.list)
            .. ", still selling recently"
    elseif mode == "flip" then
        mode = "smart"   -- not a flip: the usual price
    end
    if price then
        -- the flip resale price
    elseif mode == "app" then
        price, reason = appPrice, appReason
        if not price and undercut then
            price, reason = undercut, "no app price: undercut the cheapest auction"
        end
    elseif mode == "undercut" then
        price, reason = undercut, "undercut the cheapest auction"
        if not price and appPrice then
            price, reason = appPrice, "no other auctions: " .. appReason
        end
    else -- smart
        if wallPrice and wallInfo.atWall then
            local money = ns.MoneyString or tostring
            price, reason = wallPrice, string.format("%s the wall at %s: only %s units are"
                .. " cheaper (a usual day sells %s)", wallInfo.capped and "toward" or "just under",
                money(wallInfo.wall), Count(wallInfo.below), Count(wallInfo.daily))
            if wallInfo.capped then
                reason = reason .. "; capped at the P75 of the sales"
            end
        elseif appPrice and undercut and undercut < appPrice then
            price, reason = undercut, "the cheapest auction is below the app price: undercut it"
        elseif appPrice then
            price, reason = appPrice, appReason
        elseif undercut then
            price, reason = undercut, "no app price: undercut the cheapest auction"
        end
    end

    -- Every mode: never far below the cheapest auction on sale now. The app's
    -- prices come from its last download; cheaper auctions may have sold since.
    -- The price is raised to undercut the cheapest auction, by at most
    -- maxRaisePercent over the app's price (a lone dear listing).
    if price and undercut and price < undercut and settings.neverBelowCheapest ~= false then
        local raise = settings.maxRaisePercent or 50
        local what = (flipPrice and price == flipPrice) and "flip resale" or "app"
        local limit = math.floor(price * (1 + raise / 100))
        if undercut <= limit then
            price, reason = undercut, "the cheapest auction now is above the " .. what
                .. " price: undercut it (never below the cheapest)"
        elseif raise > 0 then
            price, reason = limit, string.format("the cheapest auction now is far above the %s"
                .. " price: raised by %d %% (the most allowed)", what, raise)
        end
    end

    if price and settings.respectFloor and entry and entry.floor and entry.floor > 0
        and price < entry.floor then
        -- The floor above the cheapest other auction: posting at it would sit
        -- behind cheaper units and hardly sell. Wait instead (no price), unless
        -- waitAboveCheapest is off.
        if lowest and entry.floor > lowest and settings.waitAboveCheapest ~= false then
            local est = Data.WaitEstimate(entry, auctions, entry.floor, now)
            est.detail = Data.WaitDetail(est, entry.floor)
            est.cause = "the app's floor is above the cheapest auction"
            return nil, string.format("Wait: the app's floor (%s) is above the cheapest auction"
                .. " (%s); %s. Type a price to post anyway.",
                ns.MoneyString and ns.MoneyString(entry.floor) or tostring(entry.floor),
                ns.MoneyString and ns.MoneyString(lowest) or tostring(lowest), est.detail), est
        end
        price, reason = entry.floor, "raised to the app's floor price (cheapest sensible price)"
    end
    if craft and craft.price and craft.price > 0 then
        local source = ns.CraftCost and ns.CraftCost.SOURCE_TEXT[craft.source] or craft.source or "cost"
        local money = ns.MoneyString or tostring
        if not price then
            price, reason = craft.price, "no app price and no auctions: your crafting cost ("
                .. source .. ") + AH costs"
        elseif price < craft.price then
            -- Never below what the item cost to make plus the AH costs. Above
            -- the cheapest other auction it would hardly sell: Wait.
            if lowest and craft.price > lowest and craft.wait ~= false then
                local est = Data.WaitEstimate(entry, auctions, craft.price, now)
                est.detail = Data.WaitDetail(est, craft.price)
                est.cause = "your crafting cost is above the cheapest auction"
                return nil, string.format("Wait: your crafting cost + AH costs (%s, %s) is above"
                    .. " the cheapest auction (%s); %s. Type a price to post anyway.",
                    money(craft.price), source, money(lowest), est.detail), est
            end
            price, reason = craft.price, "raised to your crafting cost + AH costs (" .. source .. ")"
        end
    end
    if not price then
        return nil, "No app price and no auctions to compare with: type a price."
    end
    if wallInfo and wallInfo.rate and gear and gear.qty
        and not (app and app.wall and app.wall.batch == false) then
        local hoursL = entry.wallHours or 24
        local sells = wallInfo.rate * hoursL
        if gear.qty > sells and sells >= 1 then
            reason = reason .. string.format(" (the market buys about %s in %d h: post fewer and"
                .. " the rest later)", Count(sells), hoursL)
        end
    end
    return ns.RoundPrice(price), reason
end

local INDEX_OF_HOURS = { [2] = 1, [8] = 2, [24] = 3 }
-- Hours of each auction duration index (the game's three listing times).
Data.HOURS_OF_INDEX = { 2, 8, 24 }

-- PR 4 (truthful display) ----------------------------------------------------

-- The auction house cut by market: faction houses keep 5 %, the neutral
-- (Blackwater) house 15 %. The app sends its values (Settings, Selling);
-- these are used when it sends none.
Data.CUT = { faction = 0.05, neutral = 0.15 }

-- The cut of `market` (a market key such as "pve_neutral"; nil = the market
-- of this character now). Every net, profit and expected gold uses it.
function Data.Cut(market)
    if not market and Data.CurrentMarket then
        market = Data:CurrentMarket()
    end
    local _, faction = Data.SplitMarket(market or "")
    local app = Data.App and Data:App() or nil
    local cuts = app and type(app.cut) == "table" and app.cut or {}
    if faction == "neutral" then
        return tonumber(cuts.neutral) or Data.CUT.neutral
    end
    return tonumber(cuts.faction) or Data.CUT.faction
end

-- What a chance shown to you rests on (the app's field cs).
Data.CHANCE_SOURCE = {
    model = "queue model at this price, not checked against real sales",
    market = "measured at this price's place in the queue, on market sales",
    ["market+own"] = "measured at this price's place in the queue, on market sales, adjusted to your own results",
}
Data.NOT_ESTIMATED = "Chance not estimated"

-- PR 4 review (P1-10): gear chances (cs "variant...") are the share of this
-- item + suffix that sold within 2, 8 or 24 h in its history (the app's
-- rate x share of sales by then). They do not depend on the price, so they
-- are never shown as the chance to sell at a price.
function Data.IsVariantChance(cs)
    return type(cs) == "string" and cs:find("^variant") ~= nil
end

function Data.ChanceSource(cs)
    if Data.IsVariantChance(cs) then
        local text = "not a chance at a price"
        if cs:find("+own", 1, true) then
            text = text .. ", adjusted to your own results"
        end
        if cs:find("+default-timing", 1, true) then
            text = text .. "; time to sell assumed (too little history)"
        end
        return text
    end
    return Data.CHANCE_SOURCE[cs] or "source not stated by the app"
end

-- The quantity a chance was estimated for: one piece for gear history,
-- else the app's usual stack.
function Data.ChanceQuantity(entry)
    if entry and Data.IsVariantChance(entry.cs) then
        return 1
    end
    return (entry and entry.stack and entry.stack > 0 and entry.stack) or 1
end

-- The chance to sell within `hours` that the app estimated for exactly this
-- decision, or nil and why not. The app estimates one chance per item: at
-- its recommended price (rec), for its usual stack, within 2, 8 and 24 h of
-- a listing at least that long. Any other price, quantity or a shorter
-- listing has no estimate: the chance is never carried over to them. Gear
-- history (cs "variant...") is never a chance at a price. Returns chance,
-- source text.
function Data.ChanceFor(entry, price, quantity, hours, listingHours)
    local money = ns.MoneyString or tostring
    if not entry or not entry.rec then
        return nil, "the app sent no chance for this item"
    end
    if Data.IsVariantChance(entry.cs) then
        return nil, "the app's gear figure is this item + suffix's sale history, not a chance at a price"
    end
    local chance = tonumber(entry["c" .. hours])
    if not chance then
        return nil, string.format("the app sent no %d h chance", hours)
    end
    if price ~= entry.rec then
        return nil, "estimated only at the app's price " .. money(entry.rec)
    end
    local basis = Data.ChanceQuantity(entry)
    if quantity ~= basis then
        return nil, string.format("estimated only for %d unit%s", basis, basis == 1 and "" or "s")
    end
    if listingHours and listingHours < hours then
        return nil, string.format("a %d h listing ends before %d h", listingHours, hours)
    end
    return chance, Data.ChanceSource(entry.cs)
end

-- The history of a gear variant as text: share sold within `hours`, with its
-- source. rate defaults to the app's c<hours>. nil when there is none.
function Data.VariantText(entry, hours, rate)
    rate = rate or tonumber(entry and entry["c" .. hours])
    if not rate then
        return nil
    end
    return string.format("this item + suffix sold %d %% within %d h in its history (%s)",
        math.floor(rate * 100 + 0.5), hours, Data.ChanceSource(entry.cs or "variant"))
end

-- Auction duration index for the settings (1, 2 or 3). Auto (0): the listing
-- time the app recommends for the price used (lowest expected cost of
-- posting again, app section 13.1), else the shortest one that covers
-- "Sell within".
function Data.DurationIndex(settings, entry)
    local d = settings.duration or 0
    if d >= 1 and d <= 3 then
        return d
    end
    local hours = settings.sellWithin or 8
    if entry and entry.gearHours and INDEX_OF_HOURS[entry.gearHours] then
        return INDEX_OF_HOURS[entry.gearHours]   -- gear: the listing time of the most gold
    end
    if entry and entry.wallHours and INDEX_OF_HOURS[entry.wallHours] then
        return INDEX_OF_HOURS[entry.wallHours]   -- materials: covers the expected wait
    end
    if entry then
        local _, used = Data.AppPrice(entry, hours)
        local listing = entry["l" .. (used or hours)]
        if listing and INDEX_OF_HOURS[listing] then
            return INDEX_OF_HOURS[listing]
        end
    end
    if hours <= 2 then
        return 1
    elseif hours <= 8 then
        return 2
    end
    return 3
end

-- The app's advice on when to sell (app section 13.2) and your own auctions
-- of the item (13.3), as data for the info cards: (advice, history), each nil
-- when the app has nothing to say. advice = { tone = "now" | "wait" | "stuck",
-- text, forPrice, estimate }; history = { sold, expired, cancelled, unsold }.
-- Every "wait" says how long (2.1.0). `now` is the time (for the tests);
-- `live`: the auctions of the item in the live search, when known.
function Data.Timing(entry, timingHours, now, live)
    if not entry then
        return nil, nil
    end
    now = now or time()
    local advice
    local when = entry.when
    local forPrice = string.format("for the %d h price", timingHours or 8)
    if when == "now" then
        advice = { tone = "now", text = "Sell now", forPrice = forPrice }
    elseif when == "stuck" then
        advice = { tone = "stuck", text = string.format(
            "Sell now at the 2 h price: %d of your auctions came back unsold in a row", entry.unsold or 0) }
    elseif when == "queue" then
        -- too many units under the min price: the wait is counted again from
        -- the live auctions when the tab has them (UI), else the app's time,
        -- else look again in waitRecheckH. Never "Sell now" without a live
        -- search: the cheaper units may still be there. A done live search
        -- with nothing under the min price (or nothing on sale at all) is
        -- "Sell now" (2.10.1: an empty search used to keep the Wait).
        if live and not Data.LowestCompetitor(live) then
            advice = { tone = "now", text = "Sell now", forPrice = "nobody else is selling it now" }
        elseif live and entry.floor and Data.UnitsUnder(live, entry.floor) == 0 then
            advice = { tone = "now", text = "Sell now", forPrice = "the cheaper units the app saw are gone" }
        else
            local est = Data.WaitEstimate(entry, live, entry.floor, now)
            local text = Data.WaitHeadline(est) .. ": too many units are listed under the min price"
            advice = { tone = "wait", text = text, forPrice = forPrice, estimate = est }
        end
    elseif when == "later" or when == "days" then
        local at = entry.at
        if not at and entry.waitH and entry.waitH > 0 then
            at = now + entry.waitH * 3600
        end
        if at and at <= now then
            advice = { tone = "now", text = "Sell now", forPrice = "the wait the app advised is over" }
        elseif not at then
            -- no time from the app: every Wait has one
            local est = Data.WaitEstimate(entry, nil, nil, now)
            advice = { tone = "wait", text = Data.WaitHeadline(est), forPrice = forPrice, estimate = est }
        else
            local wait = (at - now) / 3600
            local text
            if wait >= 24 then
                text = string.format("Wait %d day(s), until %s", math.floor(wait / 24 + 0.5), date("%a %H:00", at))
            else
                text = string.format("Wait %d h, until %s", math.max(1, math.floor(wait + 0.5)), date("%H:00", at))
            end
            if entry.gain and entry.gain > 0 then
                text = text .. string.format(": about +%d %%", math.floor(entry.gain * 100 + 0.5))
            end
            if entry["then"] and entry["then"] > 0 then
                text = text .. " (" .. ns.MoneyString(entry["then"]) .. ")"
            end
            advice = { tone = "wait", text = text, forPrice = forPrice }
        end
    end
    local history
    local sold, expired, cancelled = entry.sold or 0, entry.expired or 0, entry.cancelled or 0
    if sold > 0 or expired > 0 or cancelled > 0 then
        history = { sold = sold, expired = expired, cancelled = cancelled, unsold = entry.unsold or 0 }
    end
    return advice, history
end

Data.TONE_COLOR = { now = "ff40ff40", wait = "ffffd100", stuck = "ffff8040" }

-- The same as one line of text (chat, tooltips), or nil.
-- 2026-12 review P3: the chance of the app's recommended price to sell within
-- 2, 8 and 24 h, as { {hours, chance} }, or nil when the app sent none.
-- For gear (cs "variant...") it is the share of the item + suffix sold by
-- then in its history, not a chance at a price (PR 4 review P1-10).
function Data.Chances(entry)
    if not entry or not (entry.c2 or entry.c8 or entry.c24) then
        return nil
    end
    return { { 2, entry.c2 }, { 8, entry.c8 }, { 24, entry.c24 } }
end

-- True when the three horizons give the same price (then one price and its
-- three chances say more than three equal prices).
function Data.OnePrice(entry)
    return entry and entry.p2 and entry.p2 == entry.p8 and entry.p8 == entry.p24 or false
end

-- P6: a warning when the stack is more than the market usually buys in a
-- day (d24): it will take longer than the app's chances say.
function Data.StackWarning(entry, quantity)
    if not (entry and entry.d24 and quantity and entry.d24 > 0) then
        return nil
    end
    if quantity > entry.d24 then
        return string.format("%d is more than the %s units sold on a usual day: it may take days; post part of it.",
            quantity, entry.d24 >= 10 and string.format("%d", entry.d24) or string.format("%.1f", entry.d24))
    end
    return nil
end

function Data.HistoryText(history)
    if not history then
        return nil
    end
    local text = string.format("Your auctions: %d sold, %d expired, %d cancelled",
        history.sold, history.expired, history.cancelled)
    if history.unsold > 0 then
        text = text .. string.format(", %d unsold in a row", history.unsold)
    end
    return text
end

function Data.TimingText(entry, timingHours, now)
    local advice, history = Data.Timing(entry, timingHours, now)
    local parts = {}
    if advice then
        parts[#parts + 1] = "|c" .. Data.TONE_COLOR[advice.tone] .. advice.text .. "|r"
            .. (advice.forPrice and (" (" .. advice.forPrice .. ")") or "")
    end
    parts[#parts + 1] = Data.HistoryText(history)
    if #parts == 0 then
        return nil
    end
    return table.concat(parts, "   ")
end
