-- Auction Forever Scanner: records auction house mails (real sales).
--
-- When the mailbox is open, every auction house mail is recorded once in
-- AuctionForeverScannerDB.mailResults:
--   sold      "Auction successful" invoice (buyer, price, deposit, cut, money)
--   expired   "Auction expired" (items back)
--   cancelled "Auction cancelled" (items back)
--   outbid    "Outbid" (your bid back)
--   won       "Auction won" invoice (what you bought)
-- Mails are only read: the addon never opens, takes or deletes them, so they
-- stay unread in the mailbox.
local _, ns = ...

local Mail = {}
ns.Mail = Mail

-- Auction house mails stay 30 days in the mailbox; the time left gives the
-- time the mail arrived.
local MAIL_LIFETIME_DAYS = 30
-- Two reads of the same mail give arrival times a few seconds apart.
local SAME_MAIL_SECONDS = 600
local KEEP_RESULTS = 5000
Mail.KEEP_RESULTS = KEEP_RESULTS

-- Subject templates. The game provides them in the client language; the
-- English text is a fallback.
local SUBJECTS = {
    { outcome = "sold", template = AUCTION_SOLD_MAIL_SUBJECT or "Auction successful: %s" },
    { outcome = "expired", template = AUCTION_EXPIRED_MAIL_SUBJECT or "Auction expired: %s" },
    { outcome = "cancelled", template = AUCTION_REMOVED_MAIL_SUBJECT or "Auction cancelled: %s" },
    { outcome = "outbid", template = AUCTION_OUTBID_MAIL_SUBJECT or "Outbid on %s" },
    { outcome = "won", template = AUCTION_WON_MAIL_SUBJECT or "Auction won: %s" },
}

-- Neutral auction house towns. Their mails come from the Blackwater house.
local NEUTRAL_SENDER_WORDS = { "Blackwater", "Gadgetzan", "Booty Bay", "Everlook" }

local function TemplateToPattern(template)
    local pattern = template:gsub("([%(%)%.%+%-%*%?%[%]%^%$])", "%%%1")
    pattern = pattern:gsub("%%s", "(.+)")
    return "^" .. pattern .. "$"
end

for _, subject in ipairs(SUBJECTS) do
    subject.pattern = TemplateToPattern(subject.template)
end

-- Returns outcome and item text of an auction house mail subject, or nil.
function Mail.ParseSubject(subject)
    if not subject then
        return nil
    end
    for _, entry in ipairs(SUBJECTS) do
        local item = subject:match(entry.pattern)
        if item then
            return entry.outcome, item
        end
    end
    return nil
end

-- "Linen Cloth (20)" -> "Linen Cloth", 20
local function SplitQuantity(itemText)
    local name, quantity = itemText:match("^(.-)%s*%((%d+)%)$")
    if name then
        return name, tonumber(quantity)
    end
    return itemText, nil
end

local function ItemIDFromLink(link)
    if not link then
        return nil
    end
    return tonumber(link:match("|Hitem:(%d+)"))
end

local function ItemIDFromName(name)
    if not name or not C_Item or not C_Item.GetItemInfoInstant then
        return nil
    end
    local ok, itemID = pcall(C_Item.GetItemInfoInstant, name)
    if ok and type(itemID) == "number" then
        return itemID
    end
    return nil
end

local function HouseFromSender(sender)
    for _, word in ipairs(NEUTRAL_SENDER_WORDS) do
        if sender and sender:find(word, 1, true) then
            return "Blackwater"
        end
    end
    return ns.Readable(UnitFactionGroup("player")) or "unknown"
end

-- Reads mail index i. Returns a result table or nil when it is not an
-- auction house mail.
function Mail.ReadMail(index, now)
    local _, _, sender, subject, money, _, daysLeft, itemCount, _, _, _, _, _,
        firstItemQuantity, firstItemLink = GetInboxHeaderInfo(index)
    sender, subject = ns.Readable(sender), ns.Readable(subject)
    local outcome, itemText = Mail.ParseSubject(subject)

    local invoiceType, invoiceItem, buyer, bid, buyout, deposit, cut, _, _, _, invoiceCount =
        GetInboxInvoiceInfo(index)
    if invoiceType == "seller_temp_invoice" then
        -- Sale whose money has not arrived yet; the final "seller" mail follows.
        return nil
    elseif invoiceType == "seller" then
        outcome = "sold"
    elseif invoiceType == "buyer" then
        outcome = "won"
    end
    if not outcome then
        return nil
    end

    local name, subjectQuantity = SplitQuantity(invoiceItem or itemText or "")
    local link = ns.Readable(firstItemLink)
    local quantity = invoiceCount or firstItemQuantity or subjectQuantity
    local result = {
        outcome = outcome,
        receivedAt = math.floor(now - (MAIL_LIFETIME_DAYS - (daysLeft or MAIL_LIFETIME_DAYS)) * 86400),
        sender = sender or "",
        subject = subject or "",
        house = HouseFromSender(sender),
        itemName = name,
        itemID = ItemIDFromLink(link) or ItemIDFromName(name),
        itemLink = link,
        quantity = quantity,
        money = money or 0,
        attachments = itemCount or 0,
    }
    if invoiceType == "seller" or invoiceType == "buyer" then
        result.otherPlayer = ns.Readable(buyer)
        result.bid = bid
        result.buyout = buyout
        result.deposit = deposit
        result.cut = cut
    end
    return result
end

-- The same mail read again gives the same signature and nearly the same time.
-- The signature is part of the mail key the desktop app stores: its form
-- must not change.
local function Signature(result)
    return table.concat({
        result.outcome, result.subject, result.money, result.quantity or "",
        result.bid or "", result.buyout or "", result.otherPlayer or "",
    }, "|")
end

-- What stays the same when the gold or the items of the mail are taken: the
-- signature without its money and quantity (fields 3 and 4). Recognises the
-- mail again then, so it is not recorded a second time (before 1.7.0 it was).
function Mail.StableSignature(signature)
    if type(signature) ~= "string" then
        return nil
    end
    local parts = {}
    for part in (signature .. "|"):gmatch("(.-)|") do
        parts[#parts + 1] = part
    end
    local n = #parts
    if n < 7 then
        return signature
    end
    -- the subject may hold "|": the last five fields are counted from the end
    local head = table.concat(parts, "|", 1, n - 5)
    return table.concat({ head, parts[n - 2], parts[n - 1], parts[n] }, "|")
end

function Mail:ScanInbox()
    local db = ns.db
    if not db or not GetInboxNumItems then
        return 0
    end
    local now = time()
    local character = ns.Readable(UnitName("player")) or ""
    local realm = ns.Readable(GetRealmName()) or ""

    -- Index known results of this character by signature.
    local known = {}
    for _, record in ipairs(db.mailResults) do
        local stable = Mail.StableSignature(record.signature)
        if record.character == character and record.realm == realm and stable then
            local list = known[stable]
            if not list then
                list = {}
                known[stable] = list
            end
            list[#list + 1] = record
        end
    end

    local added = {}
    local used = {}
    local numItems = GetInboxNumItems()
    for index = 1, numItems do
        local result = Mail.ReadMail(index, now)
        if result then
            local signature = Signature(result)
            local match
            for _, record in ipairs(known[Mail.StableSignature(signature)] or {}) do
                if not used[record] and math.abs(record.receivedAt - result.receivedAt) <= SAME_MAIL_SECONDS then
                    match = record
                    break
                end
            end
            if match then
                used[match] = true
            else
                result.signature = signature
                result.mailKey = string.format("%d:%s", result.receivedAt, signature)
                result.recordedAt = now
                result.character = character
                result.realm = realm
                result.region = ns.RegionCode()
                result.playerFaction = ns.Readable(UnitFactionGroup("player")) or ""
                -- Two identical mails get different keys.
                while self:HasKey(result.mailKey) do
                    result.mailKey = result.mailKey .. "+"
                end
                table.insert(db.mailResults, 1, result)
                ns.unsentMail = (ns.unsentMail or 0) + 1
                used[result] = true
                added[#added + 1] = result
            end
        end
    end

    while #db.mailResults > KEEP_RESULTS do
        table.remove(db.mailResults)
    end

    if #added > 0 then
        local counts = {}
        for _, result in ipairs(added) do
            counts[result.outcome] = (counts[result.outcome] or 0) + 1
        end
        local parts = {}
        for _, entry in ipairs(SUBJECTS) do
            if counts[entry.outcome] then
                parts[#parts + 1] = counts[entry.outcome] .. " " .. entry.outcome
            end
        end
        ns.Print(string.format("Mailbox: recorded %d new auction results (%s).", #added, table.concat(parts, ", ")))
    end
    return #added
end

function Mail:HasKey(key)
    for _, record in ipairs(ns.db.mailResults) do
        if record.mailKey == key then
            return true
        end
    end
    return false
end

-- Events ---------------------------------------------------------------------

local frame = CreateFrame("Frame")
local scanPending = false
frame:RegisterEvent("MAIL_SHOW")
frame:RegisterEvent("MAIL_CLOSED")
frame:SetScript("OnEvent", function(self, event)
    if event == "MAIL_SHOW" then
        self:RegisterEvent("MAIL_INBOX_UPDATE")
    elseif event == "MAIL_CLOSED" then
        self:UnregisterEvent("MAIL_INBOX_UPDATE")
    elseif event == "MAIL_INBOX_UPDATE" then
        -- The event fires in bursts; read the inbox once it calms down.
        if not scanPending then
            scanPending = true
            C_Timer.After(0.5, function()
                scanPending = false
                Mail:ScanInbox()
            end)
        end
    end
end)
