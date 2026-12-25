-- Price Broker Forever: the Buy tab's screen (10G.2-F2, docs/audit/36,
-- mockups docs/audit/ux/f2). The purchase logic stays in Buy.lua; this file
-- only draws it and calls the same functions as before (Buy:Select,
-- Buy:Start, Buy:Confirm, Buy:Cancel, Buy.Resolve).
--
--   +------------+--------------------------------+----------------------+
--   | buy list   | item, decision (one verb),      | YOUR PURCHASE        |
--   | (sections) | the four binding terms,         | units / the quote /  |
--   |            | evidence tabs: Listings, Prices,| the checks as rows / |
--   | today      | My purchases, Why               | the one buy button   |
--   +------------+--------------------------------+----------------------+
--
-- Same three columns as the Sell tab (F1), tokens from ns.Style (doc 31).
-- Every guard of a purchase is still applied by Buy.lua; what this screen
-- adds is display only: it dims a button whose click Buy.lua would refuse
-- (a quote older than QUOTE_MAX_AGE, units the entry no longer wants) and
-- says why before the click. The daily budget is information, never a check.
local _, ns = ...

local Buy = ns.Buy
local Style = ns.Style
local BuyUI = {}
Buy.UI = BuyUI
ns.BuyUI = BuyUI

local W = function() return ns.Widgets end
local function C(name, text) return Style.Wrap(name, text) end
local function Money(v) return ns.MoneyString(v or 0) end
local function Mark(kind, word) return Style.StatusText(kind, word) end

BuyUI.TABS = { "Listings", "Prices", "My purchases", "Why" }
BuyUI.ROWS = 10        -- key/value rows of the purchase column
BuyUI.LIST_W, BuyUI.TICKET_W, BuyUI.TOP_H = 205, 236, 24
BuyUI.evTab = "Listings"
BuyUI.doneAt = setmetatable({}, { __mode = "k" })  -- search -> when it finished (gear search age)

-- Texts of an UNKNOWN purchase, shared with the Diagnostics control of the
-- Auction Forever window (10G.2-E): both call only Buy.Resolve.
BuyUI.RESOLVE = {
    title = "Did it arrive?",
    check = "Check your bags and your mailbox (a mail from the auction house) before you answer.",
    arrived = "It arrived",
    arrivedYes = "Yes, it arrived",
    notArrived = "It did not arrive",
    notArrivedYes = "Yes, it did not arrive",
    arrivedConfirm = "%d x %s for %s will be logged as bought (your answer). The app counts it in your"
        .. " holdings and results.",
    notArrivedConfirm = "The %d units of %s go back to this entry: they are wanted again. Nothing is logged"
        .. " as bought (your answer).",
    notSure = "Not sure? Cancel and check your mail first. The addon cannot change the answer afterwards.",
    reload = "Opened before a reload: the game can no longer answer it.",
    stale = "Nothing was recorded: the purchase changed or was resolved elsewhere. Check it and answer again.",
    cancel = "Cancel",
}

-- Display-only helpers (tested on their own) -----------------------------------------

-- Seconds since the game quoted a commodity; nil for gear (no game quote).
function BuyUI.QuoteAge(p, now)
    if not (p and p.kind ~= "item" and p.state == "quoted" and p.at) then
        return nil
    end
    return (now or time()) - p.at
end

-- The same rule as the refusal inside Buy:Confirm (age > QUOTE_MAX_AGE).
function BuyUI.QuoteExpired(p, now)
    local age = BuyUI.QuoteAge(p, now)
    return age ~= nil and age > Buy.QUOTE_MAX_AGE
end

function BuyUI.CanConfirm(p, now)
    return p ~= nil and p.state == "quoted" and not BuyUI.QuoteExpired(p, now)
end

-- An UNKNOWN (or pre-reload) purchase can be answered: one is open and the
-- game is not still expected to answer it (Buy.Resolve refuses then too).
function BuyUI.CanResolve()
    local p = Buy.inflight
    return Buy.OpenPurchase() ~= nil and not (p and p.state == "buying")
end

-- The two-step answer (review 10G.2, P0-112). Step 1 binds the chosen
-- outcome to the identity of the purchase on screen; step 2 checks that
-- identity again and passes it to Buy.Resolve, which refuses when the open
-- purchase is another one. Diagnostics (10G.2-E) uses the same two calls.
-- Nothing here buys, and nothing is inferred from bag counts.
function BuyUI.BeginResolve(outcome)
    if (outcome ~= "bought" and outcome ~= "failed") or not BuyUI.CanResolve() then
        return nil
    end
    return { outcome = outcome, id = Buy.OpenId() }
end

-- The choice still applies: same purchase, still answerable.
function BuyUI.AskValid(ask)
    return ask ~= nil and ask.id ~= nil and BuyUI.CanResolve() and Buy.OpenId() == ask.id
end

function BuyUI.FinishResolve(ask)
    if not BuyUI.AskValid(ask) then
        return false, BuyUI.RESOLVE.stale
    end
    -- this two-step answer is the confirmation; it showed Buy.ResolveImpact
    return Buy.Resolve(ask.outcome, ask.id, true)
end

-- Why Ask price would be refused for these units, as Buy:Start would say
-- it; nil when the units are fine. Display only: Buy:Start checks again.
function BuyUI.QtyProblem(s, text)
    if not (s and s.state == "done" and s.isCommodity ~= false) then
        return nil
    end
    local e = s.entry
    local remaining = Buy.Remaining(e)
    if remaining == 0 then
        return "Nothing left to buy for this entry."
    end
    local q = math.floor(tonumber(text) or 0)
    if q < 1 then
        return "Type how many to buy."
    end
    if remaining and q > remaining then
        return string.format("Only %d still wanted for this entry: type %d or fewer.", remaining, remaining)
    end
    local _, under = Buy.CheapestCost(s.auctions, e.maxPrice or 0, q)
    if q > under then
        return string.format("Only %d listed at or under your limit: type %d or fewer.", under, under)
    end
    return nil
end

-- Purchases of the buy log since midnight: count and cost.
function BuyUI.Today(now)
    now = now or time()
    local t = date("*t", now)
    local midnight = now - ((t.hour or 0) * 3600 + (t.min or 0) * 60 + (t.sec or 0))
    local n, cost = 0, 0
    for _, b in ipairs(ns.db and ns.db.buyLog or {}) do
        if (b.at or 0) >= midnight then
            n = n + 1
            cost = cost + (b.quantity or 0) * (b.unitPrice or 0)
        end
    end
    return n, cost
end

-- The latest purchases of an entry's item in the buy log, newest first.
function BuyUI.ItemPurchases(e, max)
    local out = {}
    local log = ns.db and ns.db.buyLog or {}
    for i = #log, 1, -1 do
        local b = log[i]
        if b.itemID == e.itemID and (b.suffix or "") == (e.suffix or "") then
            out[#out + 1] = b
            if #out >= (max or 8) then
                break
            end
        end
    end
    return out
end

local function Profit(e)
    if not (e.resell and e.resell > 0) then
        return nil
    end
    local keep = 1 - ns.Data.Cut(e.market)
    return math.floor(e.resell * keep - e.maxPrice)
end

-- The one-verb decision of the screen: { verb, kind, why, sub }. `kind` is
-- a Style.status kind. Reads the state, never changes it.
function BuyUI.Decision(s, now)
    local p, inflight, open = Buy.pending, Buy.inflight, Buy.OpenPurchase()
    if inflight and inflight.state == "buying" then
        return { verb = "BUYING", kind = "pending",
                 why = string.format("%d x %s for %s: waiting for the game", inflight.quantity or 0,
                     Buy.Name(inflight.entry), ns.MoneyText(inflight.total or 0)),
                 sub = "Counted as bought now; given back only if the game says it failed." }
    end
    if open then
        return { verb = "UNKNOWN", kind = "error",
                 why = string.format("Did %d x %s (%s) arrive?", open.quantity or 0, open.name or "?",
                     ns.MoneyText(open.total or 0)),
                 sub = open.unknown and ("Cause: " .. open.unknown .. ".") or BuyUI.RESOLVE.reload }
    end
    if not s then
        return { verb = "", kind = "unknown", why = "Choose an item of the buy list.", sub = "" }
    end
    local e = s.entry
    if p and p.state == "quoting" then
        return { verb = "ASKING", kind = "pending", why = string.format("Asking the game for the price of %d", p.quantity),
                 sub = "Nothing is bought until you click Confirm." }
    end
    if p and p.state == "quoted" then
        if BuyUI.QuoteExpired(p, now) then
            return { verb = "EXPIRED", kind = "warning",
                     why = string.format("The quote is older than %d s: ask again", Buy.QUOTE_MAX_AGE),
                     sub = "Nothing was bought." }
        end
        if BuyUI.before and BuyUI.qp == p then
            return { verb = "CHECK", kind = "warning",
                     why = string.format("The price changed to %s (was %s)", ns.MoneyText(p.total),
                         ns.MoneyText(BuyUI.before)),
                     sub = "Still within your limit and the search: check it and confirm again." }
        end
        local what = p.kind == "item" and string.format("Buy out %d for %s", p.quantity, ns.MoneyText(p.total))
            or string.format("%d for %s", p.quantity, ns.MoneyText(p.total))
        return { verb = "CONFIRM?", kind = "info", why = what .. ", all checks pass",
                 sub = p.kind == "item" and "Nothing is spent if someone buys it first."
                     or "Confirm buys them; Cancel drops the quote." }
    end
    if s.state ~= "done" then
        return { verb = "SEARCHING", kind = "pending", why = "Searching the auction house", sub = "" }
    end
    local locked = Buy.AutoLocked(e)
    if locked then   -- report 45 §18
        return { verb = "LOCKED", kind = "warning", why = locked,
                 sub = "Your own entries and crafting materials are not affected." }
    end
    local tooOld = Buy.AutoExpired(e, now)
    if tooOld then   -- review R-02
        return { verb = "TOO OLD", kind = "warning", why = tooOld,
                 sub = "Your own entries and crafting materials are not affected." }
    end
    if e.units and Buy.Remaining(e) == 0 then
        return { verb = "DONE", kind = "ok", why = string.format("%d of %d bought for this entry", e.units, e.units),
                 sub = "If the app raises the units, it opens again." }
    end
    if #s.auctions == 0 then
        return { verb = "NOT LISTED", kind = "unknown", why = "Not listed in this auction house now",
                 sub = s.noAnswer and "The auction house did not answer: Refresh to try again." or "Refresh later." }
    end
    local under = Buy.UnderLimit(s.auctions, e.maxPrice)
    local item = s.isCommodity == false and Buy.CheapestItemAuction(s)
    if (s.isCommodity ~= false and under == 0) or (s.isCommodity == false and not item) then
        return { verb = "NOT NOW", kind = "warning", why = "Every listing costs more than your limit",
                 sub = string.format("Cheapest %s, your limit %s. Refresh later.",
                     ns.MoneyText(s.auctions[1] and s.auctions[1].unitPrice or 0), ns.MoneyText(e.maxPrice)) }
    end
    local profit = Profit(e)
    local units = Buy.Remaining(e)
    return { verb = "BUY", kind = "info",
             why = (units and ("Up to " .. units .. " at most ") or "At most ") .. ns.MoneyText(e.maxPrice) .. " each",
             sub = profit and string.format("Resale %s (app estimate): about %s per unit after the cut.",
                 ns.MoneyText(e.resell), ns.MoneyText(math.max(0, profit)))
                 or (Buy.SOURCE_TEXT[e.source] or Buy.SOURCE_TEXT.list) }
end

-- The rows of the purchase column for a quote: { key, value } with the
-- checks the code applies, then what is not checked, labelled so.
function BuyUI.QuoteRows(p, now)
    local e = p.entry
    local ok, bad = Mark("ok", "yes"), Mark("error", "no")
    local rows = {}
    local function add(k, v) rows[#rows + 1] = { k, v } end
    if p.kind == "item" then
        add(string.format("%d x %s", p.quantity, Buy.Name(e)), ns.MoneyText(p.total))
    else
        add(string.format("%d x %s", p.quantity, Buy.Name(e)), ns.MoneyText(p.total))
        add("Unit price (average)", ns.MoneyText(p.unitPrice))
    end
    add(C("muted", "Checked before it is bought"), "")
    add("At or under your limit " .. ns.MoneyText(e.maxPrice),
        (p.unitPrice <= e.maxPrice and p.total <= e.maxPrice * p.quantity) and ok or bad)
    if p.kind ~= "item" and p.expected then
        add("At or under the search " .. ns.MoneyText(p.expected), p.total <= p.expected and ok or bad)
    end
    if p.kind == "item" then
        add("Not your own listing", ok)      -- CheapestItemAuction never picks one
    end
    local remaining = Buy.Remaining(e)
    if remaining then
        add(string.format("Still wanted (%d)", remaining), p.quantity <= remaining and ok or bad)
    end
    local age = BuyUI.QuoteAge(p, now)
    if age then
        add(string.format("Quote younger than %d s", Buy.QUOTE_MAX_AGE),
            age > Buy.QUOTE_MAX_AGE and Mark("warning", age .. " s") or Mark("ok", age .. " s"))
    end
    add(C("muted", "Not checked, for information"), "")
    local b = Buy.Budget(e.market, now)
    add("Budget left today", b and (Money(b.left) .. C("muted", " info")) or C("muted", "none"))
    local profit = Profit(e)
    if profit then
        add("If resold, after the cut", "~" .. Money(math.max(0, math.floor(p.quantity * e.resell * (1 - ns.Data.Cut(e.market)) - p.total)))
            .. C("muted", " est."))
    end
    return rows
end

-- The rows of an UNKNOWN purchase: what to check.
function BuyUI.UnknownRows(o)
    local rows = {}
    local count = (C_Item and C_Item.GetItemCount and C_Item.GetItemCount(o.itemID))
        or (GetItemCount and GetItemCount(o.itemID))
    rows[1] = { "In your bags now", count and tostring(count) or C("muted", "not known") }
    rows[2] = { "  before sending", C("muted", "not recorded") }
    rows[3] = { "Auction house mail", C("muted", "at a mailbox") }
    rows[4] = { "Gold now", GetMoney and Money(GetMoney()) or C("muted", "not known") }
    rows[5] = { "  before sending", C("muted", "not recorded") }
    return rows
end

-- The Why tab: where the entry comes from and what the app knows.
function BuyUI.WhyText(e, now)
    now = now or time()
    local lines = {}
    lines[#lines + 1] = "Source: " .. (Buy.SOURCE_TEXT[e.source] or Buy.SOURCE_TEXT.list)
        .. (e.added and (", added " .. ns.FormatAge(now - e.added) .. " ago") or "") .. "."
    lines[#lines + 1] = "Pay at most " .. Money(e.maxPrice) .. " each (your limit; Confirm never pays more on average)."
    local profit = Profit(e)
    if profit then
        lines[#lines + 1] = string.format("Resale %s %s: %s per unit after the cut %s.", Money(e.resell),
            C("muted", "(app estimate)"), Money(math.max(0, profit)), C("muted", "(estimated)"))
    end
    local entry = ns.Data:Entry(e.itemID, e.suffix or "", e.market)
    if entry then
        lines[#lines + 1] = string.format("App: usual price %s, %s sales per hour, confidence %s.",
            entry.p50 and Money(entry.p50) or "-", entry.vel and string.format("%.2f", entry.vel) or "-",
            entry.grade or "-")
    end
    if e.units then
        lines[#lines + 1] = string.format("Units: %d wanted, %d still to buy (counted when you confirm).",
            e.units, Buy.Remaining(e) or e.units)
    end
    lines[#lines + 1] = C("muted", "The budget is a guide: it never stops a purchase.")
    return table.concat(lines, "\n")
end

-- The screen -----------------------------------------------------------------------------

local function Tile(parent, x, y, w)
    local t = CreateFrame("Frame", nil, parent)
    t:SetPoint("TOPLEFT", parent, "TOPLEFT", x, y)
    t:SetSize(w, 30)
    W().Background(t, 0.25)
    t.label = W().Line(t, "", Style.font.label, w - 8)
    t.label:SetPoint("TOPLEFT", t, "TOPLEFT", 4, -2)
    t.value = W().Line(t, "", Style.font.small, w - 8)
    t.value:SetPoint("TOPLEFT", t, "TOPLEFT", 4, -16)
    return t
end

function BuyUI:BuildList(panel)
    local w = W()
    local left = CreateFrame("Frame", nil, panel)
    left:SetPoint("TOPLEFT", panel, "TOPLEFT", 0, -BuyUI.TOP_H - 2)
    left:SetPoint("BOTTOMLEFT", panel, "BOTTOMLEFT", 0, 0)
    left:SetWidth(BuyUI.LIST_W)
    w.Background(left)
    self.title = w.Line(left, "Buy list", Style.font.heading, BuyUI.LIST_W - 12)
    self.title:SetPoint("TOPLEFT", left, "TOPLEFT", 6, -6)
    local list = w.ScrollList(left, 20, function(parent)
        local row = CreateFrame("Button", nil, parent)
        row:RegisterForClicks("LeftButtonUp")
        row.highlight = row:CreateTexture(nil, "HIGHLIGHT")
        row.highlight:SetAllPoints()
        row.highlight:SetColorTexture(1, 1, 1, 0.08)
        row.selected = row:CreateTexture(nil, "BACKGROUND")
        row.selected:SetAllPoints()
        row.selected:SetColorTexture(Style.RGB("raised"))
        row.name = w.Line(row, "", Style.font.small, 112)
        row.name:SetPoint("LEFT", row, "LEFT", 4, 0)
        row.price = w.Line(row, "", Style.font.small, 70)
        row.price:SetPoint("RIGHT", row, "RIGHT", -2, 0)
        row.price:SetJustifyH("RIGHT")
        row.line = row:CreateTexture(nil, "ARTWORK")
        row.line:SetPoint("BOTTOMLEFT", row, "BOTTOMLEFT", 2, 1)
        row.line:SetPoint("BOTTOMRIGHT", row, "BOTTOMRIGHT", -2, 1)
        row.line:SetHeight(1)
        local r, g, b = Style.RGB("edge")
        row.line:SetColorTexture(r, g, b, 0.8)
        row:SetScript("OnClick", function(self)
            if not self.entry.header then
                BuyUI.resolveAsk = nil
                Buy:Select(self.entry)
            end
        end)
        return row
    end, function(row, e)
        row.entry = e
        row.line:SetShown(e.header == true)
        if e.header then
            row.name:SetText(C("gold", e.text))
            row.price:SetText(C("gold", e.count))
            row.selected:Hide()
            return
        end
        row.name:SetText(" " .. Buy.Name(e) .. (e.suffix and e.suffix ~= "" and (" " .. e.suffix) or ""))
        row.price:SetText(BuyUI.RowStatus(e))
        row.selected:SetShown(Buy.current ~= nil and Buy.current.entry == e)
    end)
    list:SetPoint("TOPLEFT", left, "TOPLEFT", 2, -24)
    list:SetPoint("BOTTOMRIGHT", left, "BOTTOMRIGHT", -2, 22)
    self.list = list
    self.empty = w.Label(left, "", Style.font.muted)
    self.empty:SetPoint("TOPLEFT", left, "TOPLEFT", 8, -30)
    self.empty:SetWidth(BuyUI.LIST_W - 16)
    self.today = w.Line(left, "", Style.font.label, BuyUI.LIST_W - 12)
    self.today:SetPoint("BOTTOMLEFT", left, "BOTTOMLEFT", 6, 5)
    self.left = left
end

-- A list row's state: Buy.Status in words and marks, else the limit.
function BuyUI.RowStatus(e)
    local left = Buy.Remaining(e)
    if e.units and left == 0 then
        return C("ok", string.format("[OK] %d/%d", e.units, e.units))
    end
    local seen = Buy.seen[e]
    if seen == "above" then
        return C("warning", "[!] over limit")
    elseif seen == "gone" then
        return C("muted", "[-] not listed")
    elseif seen == "none" then
        return C("muted", "[?] no answer")
    end
    return "<= " .. Money(e.maxPrice)
end

function BuyUI:BuildMid(panel)
    local w = W()
    local mid = CreateFrame("Frame", nil, panel)
    mid:SetPoint("TOPLEFT", self.left, "TOPRIGHT", 4, 0)
    mid:SetPoint("BOTTOMRIGHT", self.ticket, "BOTTOMLEFT", -4, 0)
    w.Background(mid)
    local MW = 786 - BuyUI.LIST_W - BuyUI.TICKET_W - 8 - 16   -- inner width of the middle column
    local d = self.d
    d.name = w.Line(mid, "Choose an item of the buy list.", Style.font.title, MW)
    d.name:SetPoint("TOPLEFT", mid, "TOPLEFT", 8, -6)
    d.source = w.Line(mid, "", Style.font.muted, MW)
    d.source:SetPoint("TOPLEFT", mid, "TOPLEFT", 8, -24)
    d.band = mid:CreateTexture(nil, "BACKGROUND")
    d.band:SetPoint("TOPLEFT", mid, "TOPLEFT", 6, -38)
    d.band:SetSize(MW + 4, 38)
    d.verb = w.Line(mid, "", Style.font.title, 86)
    d.verb:SetPoint("TOPLEFT", mid, "TOPLEFT", 10, -49)
    d.why = w.Line(mid, "", Style.font.body, MW - 92)
    d.why:SetPoint("TOPLEFT", mid, "TOPLEFT", 100, -42)
    d.sub = w.Line(mid, "", Style.font.muted, MW - 92)
    d.sub:SetPoint("TOPLEFT", mid, "TOPLEFT", 100, -60)
    local tw = math.floor((MW - 4) / 2)
    d.tiles = { Tile(mid, 8, -80, tw), Tile(mid, 12 + tw, -80, tw), Tile(mid, 8, -112, tw), Tile(mid, 12 + tw, -112, tw) }
    -- the state of the search (the texts of 2.x, kept)
    d.market = w.Line(mid, "", Style.font.small, MW)
    d.market:SetPoint("TOPLEFT", mid, "TOPLEFT", 8, -146)
    -- the last result or refusal, until the next action
    d.message = w.Label(mid, "", Style.font.small)
    d.message:SetPoint("TOPLEFT", mid, "TOPLEFT", 8, -162)
    d.message:SetWidth(MW)
    if d.message.SetMaxLines then
        d.message:SetMaxLines(2)             -- never runs into the tabs under it
    end
    d.tabs = {}
    local tabW = math.floor((MW - 6) / #BuyUI.TABS)
    for i, name in ipairs(BuyUI.TABS) do
        local b = w.Button(mid, name, tabW, function()
            BuyUI.evTab = name
            BuyUI:Refresh()
        end)
        b:SetPoint("TOPLEFT", mid, "TOPLEFT", 8 + (i - 1) * (tabW + 2), -192)
        b.tabName = name
        d.tabs[i] = b
    end
    local ev = CreateFrame("Frame", nil, mid)
    ev:SetPoint("TOPLEFT", mid, "TOPLEFT", 8, -214)
    ev:SetPoint("BOTTOMRIGHT", mid, "BOTTOMRIGHT", -8, 6)
    w.Background(ev, 0.3)
    d.ev = ev
    d.listings = w.ScrollList(ev, 12, function(parent)
        local row = CreateFrame("Frame", nil, parent)
        row.price = w.Line(row, "", Style.font.small, 110)
        row.price:SetPoint("LEFT", row, "LEFT", 4, 0)
        row.qty = w.Line(row, "", Style.font.small, 50)
        row.qty:SetPoint("LEFT", row, "LEFT", 116, 0)
        row.qty:SetJustifyH("RIGHT")
        row.mark = w.Line(row, "", Style.font.small, 110)
        row.mark:SetPoint("RIGHT", row, "RIGHT", -2, 0)
        row.mark:SetJustifyH("RIGHT")
        return row
    end, function(row, a)
        row.price:SetText(Money(a.unitPrice))
        row.qty:SetText(tostring(a.quantity or 0))
        row.mark:SetText(a.mine and C("info", "yours, skipped")
            or (a.unitPrice <= (BuyUI.limit or 0) and C("ok", "[OK] <= limit") or C("muted", "over")))
    end)
    d.listings:SetPoint("TOPLEFT", ev, "TOPLEFT", 2, -2)
    d.listings:SetPoint("BOTTOMRIGHT", ev, "BOTTOMRIGHT", -2, 2)
    -- What the app knows about the item (Buy.InfoBlocks), as a card.
    d.info = ns.Card.New(ev, MW - 4)
    d.info:SetPoint("TOPLEFT", ev, "TOPLEFT", 2, -2)
    d.info:SetWidth(MW - 4)
    d.mine = w.Label(ev, "", Style.font.small)
    d.mine:SetPoint("TOPLEFT", ev, "TOPLEFT", 4, -4)
    d.mine:SetWidth(MW - 8)
    d.whyText = w.Label(ev, "", Style.font.small)
    d.whyText:SetPoint("TOPLEFT", ev, "TOPLEFT", 4, -4)
    d.whyText:SetWidth(MW - 8)
    self.mid = mid
end

function BuyUI:BuildTicket(panel)
    local w = W()
    local t = CreateFrame("Frame", nil, panel)
    t:SetPoint("TOPRIGHT", panel, "TOPRIGHT", 0, -BuyUI.TOP_H - 2)
    t:SetPoint("BOTTOMRIGHT", panel, "BOTTOMRIGHT", 0, 0)
    t:SetWidth(BuyUI.TICKET_W)
    w.Background(t)
    local TW = BuyUI.TICKET_W - 16
    local d = self.d
    d.ticketTitle = w.Line(t, "YOUR PURCHASE", Style.font.heading, TW)
    d.ticketTitle:SetPoint("TOPLEFT", t, "TOPLEFT", 8, -6)
    d.qtyLabel = w.Label(t, "Units", Style.font.label)
    d.qtyLabel:SetPoint("TOPLEFT", t, "TOPLEFT", 8, -30)
    d.qty = w.NumberBox(t, 50, function() BuyUI:Refresh() end)
    d.qty:SetPoint("TOPLEFT", t, "TOPLEFT", 48, -26)
    d.qtyOf = w.Line(t, "", Style.font.muted, 70)
    d.qtyOf:SetPoint("TOPLEFT", t, "TOPLEFT", 104, -30)
    d.max = w.Button(t, "Max", 44, function()
        local s = Buy.current
        if s and s.state == "done" then
            local left = Buy.Remaining(s.entry)
            local under = Buy.UnderLimit(s.auctions, s.entry.maxPrice)
            d.qty:SetText(tostring(left and math.min(left, under) or under))
            BuyUI:Refresh()
        end
    end)
    d.max:SetPoint("TOPRIGHT", t, "TOPRIGHT", -8, -26)
    d.hint = w.Label(t, "", Style.font.small)
    d.hint:SetPoint("TOPLEFT", t, "TOPLEFT", 8, -52)
    d.hint:SetWidth(TW)
    d.rows = {}
    for i = 1, BuyUI.ROWS do
        local k = w.Line(t, "", Style.font.small, 150)
        k:SetPoint("TOPLEFT", t, "TOPLEFT", 8, -52 - (i - 1) * 14)
        local v = w.Line(t, "", Style.font.small, 66)
        v:SetPoint("TOPRIGHT", t, "TOPRIGHT", -8, -52 - (i - 1) * 14)
        v:SetJustifyH("RIGHT")
        d.rows[i] = { k = k, v = v }
    end
    d.note = w.Label(t, "", Style.font.muted)
    d.note:SetPoint("TOPLEFT", t, "TOPLEFT", 8, -196)
    d.note:SetWidth(TW)
    d.timer = w.Line(t, "", Style.font.small, TW)
    d.timer:SetPoint("TOPLEFT", t, "TOPLEFT", 8, -228)
    d.meterBg = t:CreateTexture(nil, "ARTWORK")
    d.meterBg:SetPoint("TOPLEFT", t, "TOPLEFT", 8, -244)
    d.meterBg:SetSize(TW, 5)
    d.meterBg:SetColorTexture(Style.RGB("raised"))
    d.meter = t:CreateTexture(nil, "OVERLAY")
    d.meter:SetPoint("TOPLEFT", t, "TOPLEFT", 8, -244)
    d.meter:SetSize(TW, 5)
    -- the buttons: one primary at the bottom
    d.buy = w.Button(t, "Ask price", TW, function()
        BuyUI.before = nil
        BuyUI:Say(Buy:Start(d.qty:GetText()))
    end)
    d.buy:SetPoint("BOTTOMLEFT", t, "BOTTOMLEFT", 8, 8)
    d.cancel = w.Button(t, "Cancel", 64, function() Buy:Cancel() end)
    d.cancel:SetPoint("BOTTOMLEFT", t, "BOTTOMLEFT", 8, 8)
    d.confirm = w.Button(t, "Confirm", TW - 68, function() BuyUI:Say(Buy:Confirm()) end)
    d.confirm:SetPoint("BOTTOMRIGHT", t, "BOTTOMRIGHT", -8, 8)
    d.again = w.Button(t, "Ask price again", TW, function()
        BuyUI.before = nil
        -- the units of the expired quote on screen (the hidden box may have
        -- been reset meanwhile); Buy:Start checks them again
        local p = Buy.pending
        local qty = p and p.quantity and tostring(p.quantity) or d.qty:GetText()
        Buy:Cancel()                       -- the game drops the old quote first
        d.qty:SetText(qty)
        BuyUI:Say(Buy:Start(qty))
    end)
    d.again:SetPoint("BOTTOMLEFT", t, "BOTTOMLEFT", 8, 34)
    -- while buying: today's Cancel, renamed (it may already be bought)
    d.stop = w.Button(t, "Ask the game to stop", TW, function() Buy:Cancel() end)
    d.stop:SetPoint("BOTTOMLEFT", t, "BOTTOMLEFT", 8, 34)
    local R = BuyUI.RESOLVE
    local half = math.floor((TW - 4) / 2)
    d.arrived = w.Button(t, R.arrived, half, function() BuyUI.resolveAsk = BuyUI.BeginResolve("bought"); BuyUI:Refresh() end)
    d.arrived:SetPoint("BOTTOMLEFT", t, "BOTTOMLEFT", 8, 8)
    d.notArrived = w.Button(t, R.notArrived, half, function() BuyUI.resolveAsk = BuyUI.BeginResolve("failed"); BuyUI:Refresh() end)
    d.notArrived:SetPoint("BOTTOMRIGHT", t, "BOTTOMRIGHT", -8, 8)
    d.resolveNo = w.Button(t, R.cancel, 64, function() BuyUI.resolveAsk = nil; BuyUI:Refresh() end)
    d.resolveNo:SetPoint("BOTTOMLEFT", t, "BOTTOMLEFT", 8, 8)
    d.resolveYes = w.Button(t, R.arrivedYes, TW - 68, function()
        local ask = BuyUI.resolveAsk
        BuyUI.resolveAsk = nil
        if ask then
            BuyUI:Say(BuyUI.FinishResolve(ask))
        else
            BuyUI:Refresh()
        end
    end)
    d.resolveYes:SetPoint("BOTTOMRIGHT", t, "BOTTOMRIGHT", -8, 8)
    self.ticket = t
end

function BuyUI:Build()
    if self.panel or not AuctionHouseFrame or not ns.UI.tab then
        return
    end
    local w = W()
    local ah = AuctionHouseFrame
    local panel = CreateFrame("Frame", "PriceBrokerForeverBuyPanel", ah)
    panel:SetPoint("TOPLEFT", ah, "TOPLEFT", 8, -28)
    panel:SetPoint("BOTTOMRIGHT", ah, "BOTTOMRIGHT", -6, 30)
    ns.UI.MakeSolid(panel)
    panel:Hide()
    self.panel = panel
    self.d = {}
    local d = self.d

    -- top bar: budget (information), test strip, data age, Refresh
    local top = CreateFrame("Frame", nil, panel)
    top:SetPoint("TOPLEFT", panel, "TOPLEFT", 0, 0)
    top:SetPoint("TOPRIGHT", panel, "TOPRIGHT", 0, 0)
    top:SetHeight(BuyUI.TOP_H)
    w.Background(top)
    d.refresh = w.Button(top, "Refresh", 70, function() BuyUI.resolveAsk = nil; Buy:Refresh() end)
    d.refresh:SetPoint("TOPRIGHT", top, "TOPRIGHT", -3, -2)
    d.budget = w.Line(top, "", Style.font.small, 330)
    d.budget:SetPoint("TOPLEFT", top, "TOPLEFT", 6, -6)
    w.Tooltip(d.budget, "Budget (information)", "The gold you picked in the app for today's buying. It is never"
        .. " checked: a purchase over it is not stopped.")
    d.test = w.Line(top, "", Style.font.small, 200)
    d.test:SetPoint("TOPLEFT", top, "TOPLEFT", 342, -6)
    d.age = w.Line(top, "", Style.font.small, 150)
    d.age:SetPoint("TOPRIGHT", top, "TOPRIGHT", -78, -6)
    d.age:SetJustifyH("RIGHT")

    self:BuildList(panel)
    self:BuildTicket(panel)
    self:BuildMid(panel)

    local holder = CreateFrame("Frame", nil, ah)
    local tab = CreateFrame("Button", "PriceBrokerForeverBuyTab", holder, "AuctionHouseFrameTabTemplate")
    tab:SetText(ns.TabLabel("buy"))
    tab:SetScript("OnClick", function()
        if PlaySound and SOUNDKIT then
            PlaySound(SOUNDKIT.IG_CHARACTER_INFO_TAB)
        end
        BuyUI:ShowTab()
    end)
    if PanelTemplates_TabResize then
        PanelTemplates_TabResize(tab, 20, nil, 70)
    end
    if PanelTemplates_DeselectTab then
        PanelTemplates_DeselectTab(tab)
    end
    self.tab = tab
    ns.UI:PlaceTabs()
    hooksecurefunc(ah, "SetDisplayMode", function(_, displayMode)
        if displayMode ~= Buy.DISPLAY_MODE then
            BuyUI:HideTab()
        end
    end)
end

function BuyUI:Say(ok, message)
    Buy.lastMessage = message
    self:Refresh()
end

function BuyUI:ShowTab()
    local ah = AuctionHouseFrame
    ah:SetDisplayMode(Buy.DISPLAY_MODE)
    if PanelTemplates_SetTab then
        PanelTemplates_SetTab(ah, 0)
    end
    if PanelTemplates_SelectTab then
        PanelTemplates_SelectTab(self.tab)
    end
    ns.UI:PlaceTabs()
    ns.UI.RaiseOver(self.panel)
    self.panel:Show()
    self:Refresh()
end

function BuyUI:HideTab()
    if not self.panel then
        return
    end
    self.panel:Hide()
    if PanelTemplates_DeselectTab then
        PanelTemplates_DeselectTab(self.tab)
    end
end

function BuyUI:IsShown()
    return self.panel ~= nil and self.panel:IsShown()
end

-- Redraws once a second while a quote or a purchase is open (the countdown
-- and the waiting time); stops by itself.
function BuyUI:Tick()
    local p, i = Buy.pending, Buy.inflight
    local live = (p and p.state == "quoted" and p.kind ~= "item") or (i and i.state == "buying")
    if not (live and self:IsShown()) then
        self.ticking = false
        return
    end
    self.ticking = true
    C_Timer.After(1, function()
        if BuyUI.ticking then
            BuyUI.ticking = false
            BuyUI:Refresh()
        end
    end)
end

local function Rows(d, rows)
    for i, r in ipairs(d.rows) do
        local row = rows and rows[i]
        r.k:SetText(row and row[1] or "")
        r.v:SetText(row and row[2] or "")
        r.k:SetShown(row ~= nil)
        r.v:SetShown(row ~= nil)
    end
end

local function ResultText(message)
    if not message or message == "" then
        return ""
    end
    if message:find("^Bought") then
        return C("ok", "[OK] ") .. message
    elseif message:find("UNKNOWN") or message:find("failed") or message:find("not bought")
        or message:find("could not") then
        return C("error", "[X] ") .. message
    elseif message:find("changed") or message:find("Only %d") or message:find("more than") then
        return C("warning", "[!] ") .. message
    end
    return message
end

local function Show(d, names)
    for _, n in ipairs({ "buy", "cancel", "confirm", "again", "stop", "arrived", "notArrived", "resolveYes",
                         "resolveNo", "qtyLabel", "qty", "qtyOf", "max", "hint", "note", "timer", "meterBg", "meter" }) do
        d[n]:SetShown(names[n] == true)
    end
end

function BuyUI:Refresh()
    if not self.panel then
        return
    end
    local now = time()
    local market = ns.Data:CurrentMarket()
    local rows = Buy.Rows(market)
    local entries = 0
    for _, r in ipairs(rows) do
        entries = entries + (r.header and 0 or 1)
    end
    local locked = Buy.inflight ~= nil or Buy.OpenPurchase() ~= nil
    self.title:SetText(string.format("Buy list: %s (%d)", ns.Data.MarketName(market), entries))
    self.list:SetData(rows)
    rows = Buy.List(market)
    self.empty:SetText(#rows == 0 and ("Nothing to buy in this auction house. Add items in the"
        .. " app (Opportunities, right-click) or wait for a clear flip, then /reload.") or "")
    local n, cost = BuyUI.Today(now)
    self.today:SetText(string.format("Today: %d bought, %s", n, Money(cost)))
    local d, s, p = self.d, Buy.current, Buy.pending
    d.budget:SetText(Buy.BudgetText(Buy.Budget(market)))
    local app = ns.Data:App()
    local ageS, ageKind = ns.Data:MarketAge(market, now)   -- PR A0: this market's scan
    d.age:SetText(not app and C("muted", "[?] no app data")
        or ageKind == "unknown" and C("warning", "[?] app data age ?")
        or ((ageS > 86400 and C("warning", "[!] app ") or C("muted", "app "))
            .. ns.Data.AgeWords(ageS, ageKind, true)))
    local strip, kind
    if ns.TestUI and ns.TestUI.StripLine then
        strip, kind = ns.TestUI.StripLine()
    end
    d.test:SetText(strip and Style.Wrap((Style.status[kind] or Style.status.info).color, strip) or "")

    -- requote: remember the first total of this quote to show the change
    if p ~= self.qp then
        self.qp, self.qTotal, BuyUI.before = p, p and p.total, nil
    elseif p and p.total and not self.qTotal then
        self.qTotal = p.total                -- the first price the game quoted
    elseif p and p.total and p.total ~= self.qTotal then
        BuyUI.before, self.qTotal = self.qTotal, p.total
    end
    if s and s.state == "done" and not BuyUI.doneAt[s] then
        BuyUI.doneAt[s] = now
    end

    local dec = BuyUI.Decision(s, now)
    local st = Style.status[dec.kind] or Style.status.unknown
    d.verb:SetText(Style.Wrap(st.color, dec.verb))
    d.why:SetText(dec.why or "")
    d.sub:SetText(dec.sub or "")
    local r, g, b = Style.RGB(st.color)
    d.band:SetColorTexture(r, g, b, dec.verb == "" and 0 or 0.12)
    local msg = Buy.lastMessage
    if msg and ((msg:find("^Asking the game") and not (p and p.state == "quoting"))
        or (msg == "Buying..." and not (Buy.inflight and Buy.inflight.state == "buying"))) then
        msg = nil                            -- a step message that is over
    end
    if Buy.OpenPurchase() and not (Buy.inflight and Buy.inflight.state == "buying") and msg
        and msg:find("UNKNOWN") then
        msg = nil                            -- the decision and the purchase column say it
    end
    d.message:SetText(ResultText(msg))

    -- the purchase column
    local open = Buy.OpenPurchase()
    local inflight = Buy.inflight
    if inflight and inflight.state == "buying" then
        d.ticketTitle:SetText("YOUR PURCHASE")
        local waited = now - (inflight.sentAt or now)
        Rows(d, { { string.format("%d x %s", inflight.quantity, Buy.Name(inflight.entry)), Money(inflight.total) } })
        d.note:SetText("No answer in " .. Buy.INFLIGHT_WAIT .. " s, or an auction call by another addon or the"
            .. " Blizzard tabs meanwhile, makes it UNKNOWN. Do not buy, post or cancel elsewhere until it ends.")
        d.timer:SetText(string.format("Waiting for the game's answer: %d of %d s", math.min(waited, Buy.INFLIGHT_WAIT),
            Buy.INFLIGHT_WAIT))
        d.meter:SetWidth(math.max(1, (BuyUI.TICKET_W - 16) * math.min(1, waited / Buy.INFLIGHT_WAIT)))
        d.meter:SetColorTexture(Style.RGB("info"))
        d.buy:Disable()
        Show(d, { buy = true, stop = inflight.kind ~= "item", note = true, timer = true, meterBg = true, meter = true })
    elseif open then
        d.ticketTitle:SetText("RESOLVE THE PURCHASE")
        local R = BuyUI.RESOLVE
        local ask = self.resolveAsk
        if ask and not BuyUI.AskValid(ask) then
            self.resolveAsk, ask = nil, nil      -- chosen for another purchase: ask again
            Buy.lastMessage = R.stale
            d.message:SetText(ResultText(R.stale))
        end
        if ask then
            Rows(d, nil)
            local text = ask.outcome == "bought"
                and string.format(R.arrivedConfirm, open.quantity or 0, open.name or "?", ns.MoneyText(open.total or 0))
                or string.format(R.notArrivedConfirm, open.quantity or 0, open.name or "?")
            local impact = Buy.ResolveImpact and Buy.ResolveImpact(ask.outcome, open)
            if impact then
                text = text .. "\n\n" .. impact
            end
            d.hint:SetText((ask.outcome == "bought" and "Record that it arrived?" or "Record that it did not arrive?")
                .. "\n\n" .. text .. "\n\n" .. C("muted", R.notSure))
            d.resolveYes:SetText(ask.outcome == "bought" and R.arrivedYes or R.notArrivedYes)
            Show(d, { resolveYes = true, resolveNo = true, hint = true })
        else
            self.resolveAsk = nil
            Rows(d, BuyUI.UnknownRows(open))
            d.note:SetText(R.check .. " \"" .. R.arrived .. "\" logs it as bought; \"" .. R.notArrived
                .. "\" gives the units back.")
            Show(d, { arrived = true, notArrived = true, note = true })
        end
    elseif p and (p.state == "quoted" or p.state == "quoting") then
        d.ticketTitle:SetText("YOUR PURCHASE")
        if p.state == "quoting" then
            Rows(d, nil)
            d.hint:SetText(string.format("Asking the game for the price of %d units...", p.quantity))
            d.buy:Disable()
            Show(d, { buy = true, hint = true })
        else
            Rows(d, BuyUI.QuoteRows(p, now))
            if p.kind == "item" then
                d.confirm:SetText(string.format("Buy out %d for %s", p.quantity, ns.MoneyText(p.total)))
                local at = s and BuyUI.doneAt[s]
                d.note:SetText("Gear has no game quote and no time limit: the bid is the listed buyout"
                    .. (at and (", searched " .. (now - at) .. " s ago.") or "."))
                d.confirm:Enable()
                Show(d, { cancel = true, confirm = true, note = true })
            else
                d.confirm:SetText(string.format("Confirm %d for %s", p.quantity, ns.MoneyText(p.total)))
                local age = BuyUI.QuoteAge(p, now) or 0
                local left = Buy.QUOTE_MAX_AGE - age
                local expired = BuyUI.QuoteExpired(p, now)
                d.confirm:SetEnabled(not expired)
                if expired then
                    d.timer:SetText(C("warning", string.format("[!] Quote expired %d s ago", -left)))
                else
                    d.timer:SetText(string.format("Quote valid for %d s", left) .. (left <= 10 and C("warning", " [!]") or ""))
                end
                d.meter:SetWidth(math.max(1, (BuyUI.TICKET_W - 16) * math.max(0, math.min(1, left / Buy.QUOTE_MAX_AGE))))
                d.meter:SetColorTexture(Style.RGB((expired or left <= 10) and "warning" or "info"))
                Show(d, { cancel = true, confirm = true, again = expired, timer = true, meterBg = true, meter = true })
            end
        end
    else
        d.ticketTitle:SetText("YOUR PURCHASE")
        Rows(d, nil)
        Show(d, {})
    end

    if not s then
        d.name:SetText("Choose an item of the buy list.")
        d.source:SetText("")
        d.market:SetText("")
        for _, t in ipairs(d.tiles) do
            t:Hide()
        end
        for _, b in ipairs(d.tabs) do
            b:Hide()
        end
        d.ev:Hide()
        d.info:Clear()
        if not (inflight or open) then
            d.hint:SetText("Buying is always two clicks: Ask price (the game quotes; nothing is bought),"
                .. " then Confirm.")
            d.buy:Disable()
            Show(d, { buy = true, hint = true })
        end
        self:Tick()
        return
    end

    local e = s.entry
    BuyUI.limit = e.maxPrice
    d.info:Render(Buy.InfoBlocks(e))
    d.name:SetText(Buy.Name(e) .. (e.suffix and e.suffix ~= "" and (" " .. e.suffix) or ""))
    d.source:SetText((Buy.SOURCE_TEXT[e.source] or Buy.SOURCE_TEXT.list)
        .. (e.added and (", added " .. ns.FormatAge(now - e.added) .. " ago") or ""))
    local left = e.units and Buy.Remaining(e)
    local under, underCost = Buy.UnderLimit(s.auctions, e.maxPrice)
    local cheapest = s.auctions[1] and s.auctions[1].unitPrice
    local terms = {
        { "PAY AT MOST", C("info", Money(e.maxPrice) .. " each") },
        { "STILL WANTED", e.units and string.format("%d of %d", left, e.units) or "no unit limit" },
        { "LISTED AT OR UNDER LIMIT", s.state ~= "done" and C("muted", "searching...")
            or (s.isCommodity == false and (under .. " listed") or (under .. " units, " .. Money(underCost))) },
        { "CHEAPEST NOW", s.state ~= "done" and "-" or (cheapest and (Money(cheapest)
            .. (BuyUI.doneAt[s] and C("muted", " " .. (now - BuyUI.doneAt[s]) .. " s ago") or "")) or "none") },
    }
    for i, t in ipairs(d.tiles) do
        t.label:SetText(terms[i][1])
        t.value:SetText(terms[i][2])
        t:Show()
    end
    if s.state ~= "done" then
        d.market:SetText(s.step == "direct" and "Searching the auction house..."
            or ("Searching the auction house by name (" .. (s.browseName or "?") .. ")..."))
    elseif #s.auctions == 0 then
        d.market:SetText(s.noAnswer and C("warning", "[!] The auction house did not answer. Click Refresh to try again.")
            or (s.others and e.suffix and e.suffix ~= "" and C("muted", "No \"" .. e.suffix
                .. "\" listed right now (other variants of this item are): nothing to buy."))
            or C("muted", "Not listed in this auction house right now: nothing to buy."))
    else
        d.market:SetText(string.format("Listed at or under the limit: %d units (%s)  -  cheapest %s",
            under, Money(underCost), cheapest and Money(cheapest) or "-"))
        if s.isCommodity ~= false and (self.qtyFor ~= e or self.qtyLeft ~= left) then
            local want = left and math.min(left, under) or under
            d.qty:SetText(tostring(want))
            self.qtyFor, self.qtyLeft = e, left
        end
    end

    -- evidence tabs
    d.ev:Show()
    for _, b in ipairs(d.tabs) do
        b:Show()
        if b.tabName == BuyUI.evTab then
            b:LockHighlight()
        else
            b:UnlockHighlight()
        end
        if b.tabName == "Listings" then
            b:SetText("Listings (" .. #s.auctions .. ")")
        end
    end
    d.listings:SetData(s.auctions)
    d.listings:SetShown(BuyUI.evTab == "Listings")
    d.info:SetShown(BuyUI.evTab == "Prices")
    local mineLines = {}
    for _, b in ipairs(BuyUI.ItemPurchases(e)) do
        mineLines[#mineLines + 1] = string.format("%s  %d x %s = %s", date("%d-%m %H:%M", b.at or 0), b.quantity or 0,
            Money(b.unitPrice), Money((b.quantity or 0) * (b.unitPrice or 0)))
    end
    d.mine:SetText(#mineLines > 0 and table.concat(mineLines, "\n") or C("muted", "No purchase of this item in the log."))
    d.mine:SetShown(BuyUI.evTab == "My purchases")
    d.whyText:SetText(BuyUI.WhyText(e, now))
    d.whyText:SetShown(BuyUI.evTab == "Why")

    -- nothing open: the units and Ask price
    if not (inflight or open or (p and (p.state == "quoted" or p.state == "quoting"))) then
        local itemAuction = s.state == "done" and s.isCommodity == false and Buy.CheapestItemAuction(s) or nil
        local base = s.state == "done" and not p and not locked and
            ((s.isCommodity == true and #s.auctions > 0) or itemAuction ~= nil)
        -- report 45 §18 lock / review R-02 age first: the reason shown even with no quantity yet
        local problem = Buy.AutoBlocked(s.entry, now) or (base and BuyUI.QtyProblem(s, d.qty:GetText())) or nil
        d.buy:SetEnabled(base and not problem)
        d.buy:SetText("Ask price")
        local show = { buy = true, hint = true }
        if s.isCommodity ~= false then
            show.qtyLabel, show.qty, show.qtyOf, show.max = true, true, true, true
            d.qtyOf:SetText(s.state == "done" and ("of " .. (left and math.min(left, under) or under)) or "")
        end
        local hint
        if problem then
            hint = C("warning", "[!] " .. problem)
        elseif s.state == "done" and e.units and left == 0 then
            hint = C("ok", "[OK] You already bought the units the app asked for.")
        elseif s.state == "done" and #s.auctions > 0 and not base then
            hint = C("warning", "[!] Every listing costs more than your limit: Ask price stays off. Refresh later.")
            if not Buy.lastMessage then
                d.message:SetText("Every listing costs more than your limit: Ask price stays off. Refresh later.")
            end
        elseif itemAuction then
            hint = string.format("Ask price picks the cheapest listing at or under your limit (%d for %s)."
                .. " Nothing is bought until you click Buy out.", itemAuction.quantity, ns.MoneyText(itemAuction.buyout))
        elseif base then
            hint = string.format("Ask price asks the game for the exact price of %s units. Nothing is bought until"
                .. " you click Confirm.", d.qty:GetText())
        else
            hint = ""
        end
        d.hint:SetText(hint)
        Show(d, show)
    end
    self:Tick()
end

ns.On("AH_UI_LOADED", function()
    ns.UI:Build()
    BuyUI:Build()
end)
ns.On("AH_SHOW", function()
    ns.UI:Build()
    BuyUI:Build()
    Buy.lastMessage = nil
end)
ns.On("AH_CLOSED", function()
    BuyUI:HideTab()
    BuyUI.resolveAsk = nil
end)
ns.On("BUY_UPDATED", function()
    if BuyUI:IsShown() then
        BuyUI:Refresh()
    end
end)
ns.On("SETTINGS_CHANGED", function(key)
    if (key == "market" or key == nil) and BuyUI:IsShown() then
        Buy:Select(nil)
    end
end)
