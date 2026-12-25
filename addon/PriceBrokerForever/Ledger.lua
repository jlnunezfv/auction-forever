-- Price Broker Forever: gold ledger (every change of your gold, by source).
--
-- Each time the gold of the character changes (PLAYER_MONEY) one row is
-- written with what caused it, for the Gold page of the Auction Forever app.
-- The cause is found in this order:
--   1. an action the addon saw just before (hooks): an item sold to or bought
--      from a vendor, a repair, a mail whose money you took (an auction sale
--      is split into the sale price, the auction house cut and the deposit
--      returned), a mail sent, an auction posted (deposit) or bought, a
--      flight, a trainer, a quest turned in (exact reward)... An action is
--      matched for `matchSeconds` seconds, first by its exact amount;
--   2. the window open (or closed less than `matchSeconds` ago): loot (mob,
--      object or container, from the source of the coins), merchant (sale,
--      purchase, repair), mailbox, auction house, trade, flight master,
--      trainer, guild bank, barber, transmogrifier, quest reward;
--   3. else "other".
-- At login a difference between the gold saved at the last logout and the
-- gold now (changed while the addon was not running) is written as
-- "untracked".
--
-- Saved in PriceBrokerForeverGold (same file as PriceBrokerForeverDB, but a
-- variable of its own so /pbf reset never touches it):
--   { formatVersion, rowFormat, settings, chars = { ["Name-Realm"] = {
--       name, realm, faction, class, level, money, updatedAt, seq,
--       rows = { "row", ... },        -- this session, not packed yet
--       chunks = { "row\nrow...", ... } } } }
-- A row is "seq;time;source;amount;balance;itemID;count;zone;detail"
-- (amount signed, copper). Rows are packed CHUNK_ROWS per string, so the file
-- holds few different strings (the game cannot load a file with more than
-- 262,143 of them, see the scanner addon).
local _, ns = ...

local Ledger = {}
ns.Ledger = Ledger

Ledger.FORMAT_VERSION = 1
Ledger.ROW_FORMAT = "seq;time;source;amount;balance;itemID;count;zone;detail"
Ledger.CHUNK_ROWS = 200

Ledger.DEFAULTS = {
    -- An action (or a window just closed) explains a change of gold for this
    -- many seconds.
    matchSeconds = 10,
    -- Rows older than this many days are dropped (the app keeps its own copy).
    keepDays = 400,
    -- At most this many rows per character (oldest dropped first).
    maxRows = 60000,
}

-- Every source, with a short name for the chat.
Ledger.SOURCE_NAMES = {
    loot_mob = "loot from mobs", loot_object = "loot from objects", loot_item = "loot from containers",
    loot = "loot", quest = "quests", vendor_sell = "vendor sales", vendor_buy = "vendor purchases",
    buyback = "buyback", repair = "repairs", ah_sale = "auction sales", ah_cut = "auction house cut",
    ah_deposit = "auction deposits", ah_deposit_back = "deposits returned", ah_buy = "auction purchases",
    ah_refund = "outbid refunds", ah_cancel = "auction cancels", ah_other = "auction house (other)",
    mail = "mail", postage = "postage", cod = "cash on delivery", trade = "trade",
    flight = "flights", training = "training", guild_bank = "guild bank", barber = "barber",
    transmog = "transmogrification", talents = "talent reset", untracked = "untracked",
    other = "other",
}

local function Now()
    return GetTime and GetTime() or time()
end

local function Clean(text)
    if text == nil then
        return ""
    end
    return (tostring(text):gsub("[;\n\r]", ","))
end

local function ItemIDFromLink(link)
    if type(link) ~= "string" then
        return nil
    end
    return tonumber(link:match("|Hitem:(%d+)"))
end
Ledger.ItemIDFromLink = ItemIDFromLink

local function Zone()
    local zone = GetRealZoneText and ns.Readable(GetRealZoneText()) or nil
    return zone or ""
end

local function CharKey()
    local name = UnitName and ns.Readable(UnitName("player")) or "?"
    local realm = GetRealmName and ns.Readable(GetRealmName()) or "?"
    return (name or "?") .. "-" .. (realm or "?"), name or "?", realm or "?"
end

-- Saved data ---------------------------------------------------------------------

function Ledger.InitDB()
    if type(PriceBrokerForeverGold) ~= "table" then
        PriceBrokerForeverGold = {}
    end
    local db = PriceBrokerForeverGold
    db.formatVersion = Ledger.FORMAT_VERSION
    db.rowFormat = Ledger.ROW_FORMAT
    db.settings = db.settings or {}
    for key, value in pairs(Ledger.DEFAULTS) do
        if db.settings[key] == nil then
            db.settings[key] = value
        end
    end
    -- The app sends these settings with the prices (Settings, Gold tab).
    local app = type(PriceBrokerForever_AppData) == "table" and PriceBrokerForever_AppData.ledger
    if type(app) == "table" then
        for key in pairs(Ledger.DEFAULTS) do
            if type(app[key]) == "number" and app[key] > 0 then
                db.settings[key] = app[key]
            end
        end
    end
    db.chars = db.chars or {}
    Ledger.db = db
    for _, char in pairs(db.chars) do
        Ledger.Pack(char)
    end
end

function Ledger.Char()
    local key, name, realm = CharKey()
    local char = Ledger.db.chars[key]
    if not char then
        char = { name = name, realm = realm, seq = 0, rows = {}, chunks = {} }
        Ledger.db.chars[key] = char
    end
    char.rows = char.rows or {}
    char.chunks = char.chunks or {}
    char.seq = char.seq or 0
    return char, key
end

local function RowTime(row)
    return tonumber((row or ""):match("^[^;]*;([^;]*)")) or 0
end

local function ChunkRows(chunk)
    local _, lines = chunk:gsub("\n", "")
    return lines + 1
end

-- Moves the rows of this session into packed chunks and drops the oldest
-- ones beyond keepDays / maxRows.
function Ledger.Pack(char)
    local rows = char.rows or {}
    for first = 1, #rows, Ledger.CHUNK_ROWS do
        char.chunks[#char.chunks + 1] = table.concat(rows, "\n", first,
            math.min(#rows, first + Ledger.CHUNK_ROWS - 1))
    end
    char.rows = {}
    local settings = Ledger.db.settings
    local cutoff = time() - (settings.keepDays or Ledger.DEFAULTS.keepDays) * 86400
    while #char.chunks > 0 and RowTime(char.chunks[1]:match("([^\n]*)$")) < cutoff do
        table.remove(char.chunks, 1)
    end
    local total = 0
    for _, chunk in ipairs(char.chunks) do
        total = total + ChunkRows(chunk)
    end
    local most = settings.maxRows or Ledger.DEFAULTS.maxRows
    while #char.chunks > 1 and total > most do
        total = total - ChunkRows(char.chunks[1])
        table.remove(char.chunks, 1)
    end
end

function Ledger.RowCount(char)
    local total = #(char.rows or {})
    for _, chunk in ipairs(char.chunks or {}) do
        total = total + ChunkRows(chunk)
    end
    return total
end

-- Recording ------------------------------------------------------------------------

Ledger.session = {}      -- source -> copper this session
Ledger.last = nil        -- the last row written: { index, fields, at }

local function RowText(f)
    return table.concat({ f.seq, f.time, f.source, f.amount, f.balance, f.itemID or "",
        f.count or "", Clean(f.zone), Clean(f.detail) }, ";")
end

-- Writes one row. Returns its fields.
function Ledger.Write(source, amount, balance, itemID, count, detail)
    local char = Ledger.Char()
    char.seq = char.seq + 1
    local f = { seq = char.seq, time = time(), source = source, amount = amount,
                balance = balance, itemID = itemID, count = count, zone = Zone(), detail = detail }
    char.rows[#char.rows + 1] = RowText(f)
    Ledger.last = { index = #char.rows, fields = f, at = Now() }
    if amount ~= 0 then
        Ledger.session[source] = (Ledger.session[source] or 0) + amount
    end
    return f
end

-- A late signal (quest reward, coin loot message) names the cause of the row
-- just written as "other".
function Ledger.Relabel(source, amount, detail)
    local last = Ledger.last
    if not last or Now() - last.at > Ledger.db.settings.matchSeconds then
        return false
    end
    local f = last.fields
    if f.source ~= "other" or (amount and f.amount ~= amount) then
        return false
    end
    local char = Ledger.Char()
    if char.rows[last.index] ~= RowText(f) then
        return false
    end
    Ledger.session.other = (Ledger.session.other or 0) - f.amount
    Ledger.session[source] = (Ledger.session[source] or 0) + f.amount
    f.source = source
    f.detail = detail or f.detail
    char.rows[last.index] = RowText(f)
    return true
end

-- Actions seen just before the gold changes -----------------------------------------

Ledger.pending = {}

-- p = { source, sign (1/-1), expected (copper or nil), itemID, count, detail,
--       parts = { { source, amount }, ... } (a split of the exact amount) }
function Ledger.Expect(p)
    p.at = Now()
    Ledger.pending[#Ledger.pending + 1] = p
end

local function TakePending(delta)
    local window = Ledger.db.settings.matchSeconds
    local now = Now()
    local keep = {}
    for _, p in ipairs(Ledger.pending) do
        if now - p.at <= window then
            keep[#keep + 1] = p
        end
    end
    Ledger.pending = keep
    local sign = delta > 0 and 1 or -1
    local pick
    local exacts = {}                -- every operation that expected exactly this amount
    for _, p in ipairs(keep) do      -- the exact amount first
        if p.sign == sign and p.expected == math.abs(delta) then
            pick = pick or p
            exacts[#exacts + 1] = p
        end
    end
    if not pick then
        for _, p in ipairs(keep) do
            if p.sign == sign and not p.exact then
                pick = p
                break
            end
        end
    end
    if pick then
        for i, p in ipairs(keep) do
            if p == pick then
                table.remove(keep, i)
                break
            end
        end
    end
    return pick, exacts
end

-- Windows open (or closed a moment ago) -----------------------------------------------

Ledger.open = {}     -- context -> true, or the time it closed
Ledger.lootSource = "loot"

-- 2.7.0 (PR 5, A4-36): when the auction house and the mailbox open and
-- close, as rows of no gold (the app counts their minutes).
Ledger.WINDOW_ROWS = { auction = { "ah_open", "ah_close" }, mail = { "mail_open", "mail_close" } }

function Ledger.SetOpen(context, isOpen)
    local rows = Ledger.WINDOW_ROWS[context]
    if rows and Ledger.money ~= nil and Ledger.db then
        local was = Ledger.open[context] == true
        if isOpen ~= was then
            Ledger.Write(rows[isOpen and 1 or 2], 0, Ledger.money)
        end
    end
    if isOpen then
        Ledger.open[context] = true
    elseif Ledger.open[context] then
        Ledger.open[context] = Now()
    end
end

local function IsOpen(context)
    local state = Ledger.open[context]
    if state == true then
        return true
    end
    return state ~= nil and Now() - state <= Ledger.db.settings.matchSeconds
end

local function InRepair()
    return InRepairMode and InRepairMode() and true or false
end

-- Source of a change of gold with no action seen, from the open windows.
function Ledger.ContextSource(delta)
    if IsOpen("loot") then
        return Ledger.lootSource
    elseif IsOpen("merchant") then
        if delta > 0 then
            return "vendor_sell"
        end
        return InRepair() and "repair" or "vendor_buy"
    elseif IsOpen("quest") then
        return "quest"
    elseif IsOpen("mail") then
        return "mail"
    elseif IsOpen("auction") then
        return "ah_other"
    elseif IsOpen("trade") then
        return "trade"
    elseif IsOpen("taxi") then
        return "flight"
    elseif IsOpen("trainer") then
        return "training"
    elseif IsOpen("guildbank") then
        return "guild_bank"
    elseif IsOpen("barber") then
        return "barber"
    elseif IsOpen("transmog") then
        return "transmog"
    elseif IsOpen("coins") then
        return "loot"
    end
    return "other"
end

-- The change of gold -------------------------------------------------------------------

Ledger.money = nil

function Ledger.OnMoney()
    if Ledger.money == nil or not GetMoney then
        return
    end
    local now = GetMoney()
    local delta = now - Ledger.money
    Ledger.money = now
    if delta == 0 then
        return
    end
    local char = Ledger.Char()
    char.money, char.updatedAt = now, time()
    local p, exacts = TakePending(delta)
    -- PR 8 (review P0-35): the decision journal judges its own attempts (a
    -- unique exact match, the merchant really open, then the bags); the
    -- ledger's choice above is not changed by it
    if ns.Journal and ns.Journal.LedgerMoney and ((p and p.journal) or #exacts > 1) then
        pcall(ns.Journal.LedgerMoney, p, exacts, delta, Ledger.open.merchant == true)
    end
    if p and p.parts and p.expected == math.abs(delta) then
        -- an exact split (auction sale: price, cut, deposit back)
        local balance = now - delta
        for _, part in ipairs(p.parts) do
            if part[2] ~= 0 then
                balance = balance + part[2]
                Ledger.Write(part[1], part[2], balance, p.itemID, p.count, p.detail)
            end
        end
        return
    end
    if p then
        Ledger.Write(p.source, delta, now, p.itemID, p.count, p.detail)
        return
    end
    local source = Ledger.ContextSource(delta)
    Ledger.Write(source, delta, now, nil, nil, source == "trade" and Ledger.tradeWith or nil)
end

-- The gold after the last row that saw it (logout rows of 1.11-1.13 saved 0:
-- GetMoney() already answers 0 at PLAYER_LOGOUT on Forever). nil: no row.
function Ledger.LastBalance(char)
    local function scan(lines)
        for i = #lines, 1, -1 do
            local source, balance = (lines[i] or ""):match("^[^;]*;[^;]*;([^;]*);[^;]*;([^;]*)")
            if source and source ~= "logout" and tonumber(balance) then
                return tonumber(balance)
            end
        end
    end
    local found = scan(char.rows or {})
    local chunks = char.chunks or {}
    for c = #chunks, 1, -1 do
        if found then
            break
        end
        local lines = {}
        for line in (chunks[c] .. "\n"):gmatch("([^\n]*)\n") do
            lines[#lines + 1] = line
        end
        found = scan(lines)
    end
    return found
end

-- Login: the gold now against the gold at the last logout. 2.7.0 (PR 5,
-- A4-35): the game writes a logout at every /reload; a "resume" row after it
-- tells the app that the session went on.
function Ledger.OnEnterWorld(isLogin, isReload)
    if not GetMoney then
        return
    end
    local char = Ledger.Char()
    local now = GetMoney()
    char.faction = ns.Readable(UnitFactionGroup("player")) or char.faction
    if UnitClass then
        local _, classFile = UnitClass("player")
        char.class = ns.Readable(classFile) or char.class
    end
    if UnitLevel then
        char.level = ns.Readable(UnitLevel("player")) or char.level
    end
    local first = Ledger.money == nil
    local known = Ledger.money
    if known == nil then
        known = Ledger.LastBalance(char) or char.money
    end
    if known and known ~= now then
        Ledger.Write("untracked", now - known, now)
        if first and ns.Intent then   -- report 45 B2a Q5: gold gone without a record (login, /reload)
            ns.Intent.MoneyGap(UnitName and UnitName("player") or nil, now - known, now)
        end
    end
    Ledger.money = now
    char.money, char.updatedAt = now, time()
    if first and isLogin ~= false then
        Ledger.Write("login", 0, now)
    elseif first and isReload then
        Ledger.Write("resume", 0, now)
    end
end

function Ledger.OnLogout()
    if Ledger.money == nil then
        return
    end
    -- GetMoney() answers 0 at PLAYER_LOGOUT on Forever: keep the gold of the
    -- last change (PLAYER_MONEY keeps Ledger.money exact).
    local char = Ledger.Char()
    char.money = Ledger.money
    char.updatedAt = time()
    Ledger.Write("logout", 0, Ledger.money)
    Ledger.Pack(char)
end

-- Chat ----------------------------------------------------------------------------------

function Ledger.LoadReport()
    local chars, rows = 0, 0
    for _, char in pairs(Ledger.db.chars) do
        chars = chars + 1
        rows = rows + Ledger.RowCount(char)
    end
    if chars == 0 then
        return "Gold ledger: recording every change of your gold from now on (the app's Gold page reads it after /reload or logout)."
    end
    return string.format("Gold ledger: %d character(s), %d gold changes saved. /pbf gold shows this session.", chars, rows)
end

-- This session's income and expenses by source.
function Ledger.SessionReport()
    local lines, income, spent = {}, 0, 0
    local sources = {}
    for source, amount in pairs(Ledger.session) do
        if amount ~= 0 then
            sources[#sources + 1] = source
            if amount > 0 then
                income = income + amount
            else
                spent = spent - amount
            end
        end
    end
    table.sort(sources, function(a, b) return Ledger.session[a] > Ledger.session[b] end)
    lines[1] = string.format("Gold this session: +%s earned, -%s spent, net %s%s. Balance %s.",
        ns.MoneyText(income), ns.MoneyText(spent), income >= spent and "+" or "-",
        ns.MoneyText(math.abs(income - spent)), ns.MoneyText(Ledger.money or 0))
    for _, source in ipairs(sources) do
        local amount = Ledger.session[source]
        lines[#lines + 1] = string.format("  %s: %s%s", Ledger.SOURCE_NAMES[source] or source,
            amount > 0 and "+" or "-", ns.MoneyText(math.abs(amount)))
    end
    return lines
end

-- Hooks: what is being done just before the gold changes --------------------------------

local function Hook(owner, name, fn)
    if type(owner) == "table" and type(owner[name]) == "function" and hooksecurefunc then
        hooksecurefunc(owner, name, function(...)
            local ok, err = pcall(fn, ...)
            if not ok and ns.debug then
                ns.Print("ledger hook " .. name .. ": " .. tostring(err))
            end
        end)
    end
end

local function SellPrice(link)
    if not (GetItemInfo or (C_Item and C_Item.GetItemInfo)) then
        return nil
    end
    local info = (C_Item and C_Item.GetItemInfo) or GetItemInfo
    local price = select(11, info(link))
    return type(price) == "number" and price or nil
end

local function MailHeader(index)
    if not GetInboxHeaderInfo then
        return nil
    end
    local _, _, sender, subject, money, cod = GetInboxHeaderInfo(index)
    return ns.Readable(sender), ns.Readable(subject), money or 0, cod or 0
end

-- Money taken from mail `index`: an auction sale is split into the sale
-- price, the cut and the deposit returned.
function Ledger.ExpectMail(index)
    local sender, subject, money, cod = MailHeader(index)
    if not sender and not subject then
        return
    end
    if cod and cod > 0 then
        Ledger.Expect({ source = "cod", sign = -1, expected = cod, detail = sender })
    end
    if not money or money <= 0 then
        return
    end
    local kind, item, other, bid, buyout, deposit, cut, count
    if GetInboxInvoiceInfo then
        local _
        kind, item, other, bid, buyout, deposit, cut, _, _, _, count = GetInboxInvoiceInfo(index)
    end
    local itemID
    if item and C_Item and C_Item.GetItemInfoInstant then
        local ok, id = pcall(C_Item.GetItemInfoInstant, item)
        itemID = ok and type(id) == "number" and id or nil
    end
    if kind == "seller" then
        local price = (bid and bid > 0) and bid or (buyout or 0)
        cut, deposit = cut or 0, deposit or 0
        local parts
        if price > 0 and price - cut + deposit == money then
            parts = { { "ah_sale", price }, { "ah_cut", -cut }, { "ah_deposit_back", deposit } }
        end
        Ledger.Expect({ source = "ah_sale", sign = 1, expected = money, itemID = itemID,
                        count = count, detail = ns.Readable(other) or item, parts = parts })
    elseif ns.Mail and ns.Mail.ParseSubject and ns.Mail.ParseSubject(subject) == "outbid" then
        Ledger.Expect({ source = "ah_refund", sign = 1, expected = money, detail = subject })
    elseif subject and subject:find("^Outbid") then
        Ledger.Expect({ source = "ah_refund", sign = 1, expected = money, detail = subject })
    else
        Ledger.Expect({ source = "mail", sign = 1, expected = money, detail = sender })
    end
end

function Ledger.InstallHooks()
    -- Vendors
    Hook(_G, "BuyMerchantItem", function(index, quantity)
        local link = GetMerchantItemLink and GetMerchantItemLink(index)
        local _, _, price, stack = GetMerchantItemInfo(index)
        stack = (stack and stack > 0) and stack or 1
        quantity = quantity or stack
        local expected = price and math.floor(price * quantity / stack + 0.5) or nil
        Ledger.Expect({ source = "vendor_buy", sign = -1, expected = expected,
                        itemID = ItemIDFromLink(link), count = quantity })
    end)
    Hook(_G, "BuybackItem", function(index)
        local link = GetBuybackItemLink and GetBuybackItemLink(index)
        local _, _, price, quantity = GetBuybackItemInfo(index)
        local p = { source = "buyback", sign = -1, expected = price,
                    itemID = ItemIDFromLink(link), count = quantity }
        Ledger.Expect(p)
        -- PR 8: a buyback attempt; a sale is reversed only once its gold and
        -- the units back in the bags show it happened (review P0-35)
        if ns.Journal and ns.Journal.Buyback then
            p.journal = ns.Journal.Buyback(link, quantity)
        end
    end)
    local function UseItem(bag, slot)
        if not IsOpen("merchant") or not (C_Container and C_Container.GetContainerItemInfo) then
            return
        end
        local info = C_Container.GetContainerItemInfo(bag, slot)
        if not info or not info.itemID or info.hasNoValue then
            return
        end
        local count = info.stackCount or 1
        local each = SellPrice(info.hyperlink or info.itemID)
        local p = { source = "vendor_sell", sign = 1,
                    expected = each and each > 0 and each * count or nil,
                    itemID = info.itemID, count = count }
        Ledger.Expect(p)
        -- PR 8: the decision journal's VENDOR of this stack (only for an item
        -- evaluated in the Price Broker tab); the gold decides its execution
        if ns.Journal and ns.Journal.Vendor then
            p.journal = ns.Journal.Vendor(info, count, each and each > 0 and each or nil)
        end
    end
    Hook(C_Container, "UseContainerItem", UseItem)
    Hook(_G, "UseContainerItem", UseItem)
    Hook(_G, "RepairAllItems", function(guildBank)
        if guildBank then
            return
        end
        local cost = Ledger.repairCost
        if GetRepairAllCost then
            local now = GetRepairAllCost()
            if now and now > 0 then
                cost = now
            end
        end
        Ledger.Expect({ source = "repair", sign = -1, expected = cost })
    end)
    -- Mail
    Hook(_G, "TakeInboxMoney", Ledger.ExpectMail)
    Hook(_G, "AutoLootMailItem", Ledger.ExpectMail)
    Hook(_G, "TakeInboxItem", function(index)
        local sender, _, _, cod = MailHeader(index)
        if cod and cod > 0 then
            Ledger.Expect({ source = "cod", sign = -1, expected = cod, detail = sender })
        end
    end)
    Hook(_G, "SendMail", function(recipient)
        local money = GetSendMailMoney and GetSendMailMoney() or 0
        local postage = GetSendMailPrice and GetSendMailPrice() or 0
        Ledger.Expect({ source = money > 0 and "mail" or "postage", sign = -1,
                        expected = money + postage, detail = recipient,
                        parts = { { "mail", -money }, { "postage", -postage } } })
    end)
    -- Auction house
    local function Posted(loc, duration, quantity, commodity)
        local itemID = C_Item and C_Item.GetItemID and C_Item.GetItemID(loc) or nil
        local deposit
        if commodity and C_AuctionHouse.CalculateCommodityDeposit and itemID then
            deposit = C_AuctionHouse.CalculateCommodityDeposit(itemID, duration, quantity)
        elseif C_AuctionHouse.CalculateItemDeposit then
            deposit = C_AuctionHouse.CalculateItemDeposit(loc, duration, quantity)
        end
        Ledger.Expect({ source = "ah_deposit", sign = -1, expected = deposit, itemID = itemID,
                        count = quantity })
    end
    if C_AuctionHouse then
        Hook(C_AuctionHouse, "PostItem", function(loc, d, q) Posted(loc, d, q, false) end)
        Hook(C_AuctionHouse, "ConfirmPostItem", function(loc, d, q) Posted(loc, d, q, false) end)
        Hook(C_AuctionHouse, "PostCommodity", function(loc, d, q) Posted(loc, d, q, true) end)
        Hook(C_AuctionHouse, "ConfirmPostCommodity", function(loc, d, q) Posted(loc, d, q, true) end)
        Hook(C_AuctionHouse, "PlaceBid", function(auctionID, amount)
            local itemID, count
            if C_AuctionHouse.GetAuctionInfoByID then
                local info = C_AuctionHouse.GetAuctionInfoByID(auctionID)
                if info then
                    itemID = info.itemKey and info.itemKey.itemID or ItemIDFromLink(info.itemLink)
                    count = info.quantity
                end
            end
            Ledger.Expect({ source = "ah_buy", sign = -1, expected = amount, itemID = itemID,
                            count = count })
        end)
        Hook(C_AuctionHouse, "ConfirmCommoditiesPurchase", function(itemID, quantity)
            local expected = Ledger.commodityTotal and Ledger.commodityTotal.itemID == itemID
                and Ledger.commodityTotal.total or nil
            Ledger.Expect({ source = "ah_buy", sign = -1, expected = expected, itemID = itemID,
                            count = quantity })
        end)
        Hook(C_AuctionHouse, "StartCommoditiesPurchase", function(itemID)
            Ledger.commodityTotal = { itemID = itemID }
        end)
        Hook(C_AuctionHouse, "CancelAuction", function()
            Ledger.Expect({ source = "ah_cancel", sign = -1 })
        end)
    end
    -- Services
    Hook(_G, "TakeTaxiNode", function(slot)
        local cost = TaxiNodeCost and TaxiNodeCost(slot) or nil
        local name = TaxiNodeName and ns.Readable(TaxiNodeName(slot)) or nil
        Ledger.Expect({ source = "flight", sign = -1, expected = cost, detail = name })
    end)
    Hook(_G, "BuyTrainerService", function(index)
        local name = GetTrainerServiceInfo and ns.Readable(GetTrainerServiceInfo(index)) or nil
        Ledger.Expect({ source = "training", sign = -1, detail = name })
    end)
    Hook(_G, "ConfirmTalentWipe", function()
        Ledger.Expect({ source = "talents", sign = -1 })
    end)
    Hook(_G, "DepositGuildBankMoney", function(amount)
        Ledger.Expect({ source = "guild_bank", sign = -1, expected = amount })
    end)
    Hook(_G, "WithdrawGuildBankMoney", function(amount)
        Ledger.Expect({ source = "guild_bank", sign = 1, expected = amount })
    end)
end

-- Loot: who the coins come from (a mob, an object such as a chest, or a
-- container item such as a lockbox).
local function LootSource()
    if not (GetNumLootItems and GetLootSlotType and GetLootSourceInfo) then
        return "loot"
    end
    local money = (Enum and Enum.LootSlotType and Enum.LootSlotType.Money) or 2
    for slot = 1, GetNumLootItems() do
        if GetLootSlotType(slot) == money then
            local guid = ns.Readable(GetLootSourceInfo(slot))
            if type(guid) == "string" then
                local kind = guid:match("^(%a+)%-")
                if kind == "Creature" or kind == "Vehicle" or kind == "Pet" then
                    return "loot_mob"
                elseif kind == "GameObject" then
                    return "loot_object"
                elseif kind == "Item" then
                    return "loot_item"
                end
            end
            return "loot"
        end
    end
    return "loot"
end

-- Events ------------------------------------------------------------------------------------

-- Windows: event that opens -> context, event that closes -> context.
local OPENS = {
    MERCHANT_SHOW = "merchant", MAIL_SHOW = "mail", AUCTION_HOUSE_SHOW = "auction",
    TRADE_SHOW = "trade", TAXIMAP_OPENED = "taxi", TRAINER_SHOW = "trainer",
    GUILDBANKFRAME_OPENED = "guildbank", BARBER_SHOP_OPEN = "barber",
    TRANSMOGRIFY_OPEN = "transmog", QUEST_COMPLETE = "quest", LOOT_OPENED = "loot",
}
local CLOSES = {
    MERCHANT_CLOSED = "merchant", MAIL_CLOSED = "mail", AUCTION_HOUSE_CLOSED = "auction",
    TRADE_CLOSED = "trade", TAXIMAP_CLOSED = "taxi", TRAINER_CLOSED = "trainer",
    GUILDBANKFRAME_CLOSED = "guildbank", BARBER_SHOP_CLOSE = "barber",
    TRANSMOGRIFY_CLOSE = "transmog", QUEST_FINISHED = "quest", LOOT_CLOSED = "loot",
}

local frame = CreateFrame("Frame")
Ledger.frame = frame

local function Register(event)
    -- An event this client does not know raises an error: skip it.
    pcall(frame.RegisterEvent, frame, event)
end

local function OnEvent(_, event, ...)
    if event == "PLAYER_MONEY" then
        Ledger.OnMoney()
    elseif OPENS[event] then
        local context = OPENS[event]
        Ledger.SetOpen(context, true)
        if context == "loot" then
            Ledger.lootSource = LootSource()
        elseif context == "trade" then
            Ledger.tradeWith = UnitName and ns.Readable(UnitName("NPC")) or nil
        elseif context == "merchant" and GetRepairAllCost then
            Ledger.repairCost = GetRepairAllCost()
        end
    elseif CLOSES[event] then
        Ledger.SetOpen(CLOSES[event], false)
    elseif event == "UPDATE_INVENTORY_DURABILITY" then
        if IsOpen("merchant") and GetRepairAllCost then
            Ledger.repairCost = GetRepairAllCost()
        end
    elseif event == "QUEST_TURNED_IN" then
        local questID, _, money = ...
        if money and money ~= 0 then
            local detail = questID and ("quest " .. questID) or nil
            if not Ledger.Relabel("quest", money, detail) then
                Ledger.Expect({ source = "quest", sign = money > 0 and 1 or -1,
                                expected = math.abs(money), detail = detail })
            end
        end
    elseif event == "CHAT_MSG_MONEY" then
        -- coins looted or a share of a party's loot
        if not Ledger.Relabel(IsOpen("loot") and Ledger.lootSource or "loot") then
            Ledger.SetOpen("coins", true)
            Ledger.SetOpen("coins", false)
        end
    elseif event == "COMMODITY_PRICE_UPDATED" then
        local _, total = ...
        if Ledger.commodityTotal then
            Ledger.commodityTotal.total = total
        end
    elseif event == "PLAYER_ENTERING_WORLD" then
        local isLogin, isReload = ...
        Ledger.OnEnterWorld(isLogin, isReload)
    elseif event == "PLAYER_LOGOUT" then
        Ledger.OnLogout()
    end
end
frame:SetScript("OnEvent", OnEvent)
Ledger.OnEvent = OnEvent

function Ledger.Start()
    Ledger.InitDB()
    for event in pairs(OPENS) do
        Register(event)
    end
    for event in pairs(CLOSES) do
        Register(event)
    end
    for _, event in ipairs({ "PLAYER_MONEY", "PLAYER_ENTERING_WORLD", "PLAYER_LOGOUT",
                             "QUEST_TURNED_IN", "CHAT_MSG_MONEY", "UPDATE_INVENTORY_DURABILITY",
                             "COMMODITY_PRICE_UPDATED" }) do
        Register(event)
    end
    Ledger.InstallHooks()
end

ns.On("DB_READY", Ledger.Start)
