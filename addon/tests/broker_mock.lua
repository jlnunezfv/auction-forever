-- A small fake of the WoW API, enough to load and drive Price Broker Forever.
Mock = { events = {}, printed = {}, timers = {}, posts = {}, confirms = {}, searches = {},
         realm = "Testrealm", npcFaction = "Horde", npcExists = true, bags = {},
         commodity = {}, results = {}, itemResults = {}, throttleReady = true,
         needsConfirmation = false, copper = true, metadata = { Version = "test" } }

local function noop() end

-- Frames: any unknown method is a no-op; a few keep state.
local Frame = {}
function Frame:SetScript(name, fn) self.scripts[name] = fn end
function Frame:GetScript(name) return self.scripts[name] end
function Frame:HookScript(name, fn) local old = self.scripts[name]; self.scripts[name] = function(...) if old then old(...) end fn(...) end end
function Frame:Show() self.shown = true end
function Frame:Hide() self.shown = false end
function Frame:SetShown(v) self.shown = v and true or false end
function Frame:IsShown() return self.shown end
function Frame:IsVisible() return self.shown end
function Frame:SetText(t) self.text = t end
function Frame:GetText() return self.text or "" end
function Frame:SetChecked(v) self.checked = v end
function Frame:GetChecked() return self.checked end
function Frame:HasFocus() return false end
function Frame:Enable() self.enabled = true end
function Frame:Disable() self.enabled = false end
function Frame:SetEnabled(v) self.enabled = v and true or false end
function Frame:IsEnabled() return self.enabled end
function Frame:RegisterEvent(e) Mock.events[e] = Mock.events[e] or {}; table.insert(Mock.events[e], self) end
function Frame:GetParent() return self.parent end
function Frame:SetMinMaxValues(a, b) self.min, self.max = a, b end
function Frame:SetValue(v)
    v = math.max(self.min or 0, math.min(self.max or 0, v))
    self.value = v
    if self.scripts.OnValueChanged then self.scripts.OnValueChanged(self, v) end
end
function Frame:GetValue() return self.value or 0 end
-- Regions keep their parent (not in GetChildren, as in the game) and the
-- font template, for the layout check (layout.py).
function Frame:CreateTexture(_, layer) local t = Mock.NewFrame("Texture"); t.parent = self; t.layer = layer; return t end
function Frame:CreateFontString(_, _, template) local f = Mock.NewFrame("FontString"); f.parent = self; f.font = template; return f end
-- Layout: sizes are kept apart from w / h (which the tests use as the
-- laid-out size the game would answer).
function Frame:SetSize(w, h) self.lw, self.lh = w, h end
function Frame:SetWidth(w) self.lw = w end
function Frame:SetHeight(h) self.lh = h end
function Frame:SetAllPoints(rel) self.allPoints = rel or self.parent or true end
function Frame:SetColorTexture(r, g, b, a) self.color = { r, g, b, a or 1 } end
function Frame:SetFontObject(o) if type(o) == "string" then self.font = o end end
function Frame:SetWordWrap(v) self.wrap = v end
function Frame:SetJustifyH(v) self.justify = v end
function Frame:SetTextColor(r, g, b) self.textColor = { r, g, b } end
function Frame:LockHighlight() self.locked = true end
function Frame:UnlockHighlight() self.locked = false end
function Frame:Click() if self.scripts.OnClick then self.scripts.OnClick(self, "LeftButton") end end
local FrameMeta = { __index = function(t, k) return Frame[k] or noop end }

function Mock.NewFrame(kind, parent)
    local f = setmetatable({ kind = kind, scripts = {}, shown = true, parent = parent, enabled = true,
                             children = {}, points = {} }, FrameMeta)
    Mock.all = Mock.all or {}
    Mock.all[#Mock.all + 1] = f
    if parent and type(rawget(parent, "children")) == "table" then
        table.insert(parent.children, f)
    end
    return f
end
-- Geometry: tests set f.cx, f.cy (centre), f.w, f.h; nil = not laid out yet.
function Frame:GetChildren() return unpack(self.children) end
function Frame:GetName() return self.name end
function Frame:IsObjectType(t) return self.kind == t end
function Frame:GetCenter() return rawget(self, "cx"), rawget(self, "cy") end
function Frame:GetRight() local cx = rawget(self, "cx"); return cx and cx + (rawget(self, "w") or 0) / 2 or nil end
function Frame:GetLeft() local cx = rawget(self, "cx"); return cx and cx - (rawget(self, "w") or 0) / 2 or nil end
function Frame:GetHeight() return rawget(self, "h") or 0 end
function Frame:GetWidth() return rawget(self, "w") or 0 end
function Frame:ClearAllPoints() self.points = {} end
function Frame:SetPoint(...) table.insert(self.points, { ... }) end

Mock.named = {}
function CreateFrame(kind, name, parent, template)
    local f = Mock.NewFrame(kind, parent)
    f.template = template
    f.name = name
    if kind == "Frame" and not parent then f.shown = true end
    if name then _G[name] = f; Mock.named[name] = f end
    if template == "AuctionHouseFrameTabTemplate" and parent then
        if type(rawget(parent, "Tabs")) ~= "table" then rawset(parent, "Tabs", {}) end
        table.insert(rawget(parent, "Tabs"), f)
    end
    return f
end

function Mock.FireEvent(event, ...)
    for _, f in ipairs(Mock.events[event] or {}) do
        local handler = f.scripts.OnEvent
        if handler then handler(f, event, ...) end
    end
end

function Mock.RunTimers()
    local timers = Mock.timers
    Mock.timers = {}
    for _, fn in ipairs(timers) do fn() end
end

-- Globals -------------------------------------------------------------------
Mock.now = 1767225600
function time() return Mock.now end
function date(fmt, t) return os.date("!" .. fmt:gsub("^!", ""), t or Mock.now) end
function print(...) local parts = {} for i = 1, select("#", ...) do parts[#parts + 1] = tostring(select(i, ...)) end table.insert(Mock.printed, table.concat(parts, " ")) end
C_Timer = { After = function(_, fn) table.insert(Mock.timers, fn) end }
C_AddOns = { GetAddOnMetadata = function(_, key) return Mock.metadata[key] end }
function GetRealmName() return Mock.realm end
function UnitFactionGroup(unit) if unit == "npc" then return Mock.npcFaction end return "Horde" end
function UnitExists(unit) return Mock.npcExists end
function UnitName() return "Tester" end
function hooksecurefunc(t, name, fn)
    local old = t[name]
    t[name] = function(...) local r = { old(...) } fn(...) return unpack(r) end
end
function GetMoneyString(c) return "M(" .. c .. ")" end
SlashCmdList = {}
NUM_BAG_SLOTS = 4
SOUNDKIT = { IG_CHARACTER_INFO_TAB = 1 }
function PlaySound() end
GameTooltip = Mock.NewFrame("GameTooltip")
StaticPopupDialogs = { AUCTION_HOUSE_POST_WARNING = { OnAccept = function() Mock.blizzardAccepted = true end } }
Mock.tabs = {}
function PanelTemplates_SetTab(frame, id) frame.selectedTab = id end
function PanelTemplates_SelectTab(tab) tab.selected = true end
function PanelTemplates_DeselectTab(tab) tab.selected = false end
function PanelTemplates_TabResize() end
Enum = { ItemCommodityStatus = { Unknown = 0, Item = 1, Commodity = 2 },
         AuctionHouseSortOrder = { Price = 0, Name = 1, Level = 2, Bid = 3, Buyout = 4, TimeRemaining = 5 } }

ItemLocation = {}
local ItemLocationMixin = {
    IsBagAndSlot = function(self) return self.bag ~= nil end,
    GetBagAndSlot = function(self) return self.bag, self.slot end,
}
function ItemLocation:CreateFromBagAndSlot(bag, slot)
    return setmetatable({ bag = bag, slot = slot }, { __index = ItemLocationMixin })
end

-- Bags: Mock.bags[bag][slot] = ContainerItemInfo
C_Container = {
    GetContainerNumSlots = function(bag) return (bag >= 0 and bag <= 4 or Mock.bags[bag]) and 16 or 0 end,
    GetContainerItemInfo = function(bag, slot) return Mock.bags[bag] and Mock.bags[bag][slot] or nil end,
}
Mock.classes = {}   -- itemID -> classID
C_Item = {
    GetItemInfoInstant = function(itemID) return itemID, "t", "s", "", 134400, Mock.classes[itemID] or 7, 0 end,
    GetItemClassInfo = function(classID) return ({ [0] = "Consumable", [2] = "Weapon", [4] = "Armor", [7] = "Trade Goods" })[classID] end,
}

local function LocItem(loc) return Mock.bags[loc.bag] and Mock.bags[loc.bag][loc.slot] end
C_AuctionHouse = {
    IsSellItemValid = function(loc) local i = LocItem(loc); return i ~= nil and not i.isBound end,
    GetItemKeyFromItem = function(loc) local i = LocItem(loc); return { itemID = i.itemID, itemLevel = 0, itemSuffix = 0, battlePetSpeciesID = 0 } end,
    GetItemCommodityStatus = function(loc) local i = LocItem(loc); return Mock.commodity[i.itemID] and 2 or 1 end,
    IsThrottledMessageSystemReady = function() return Mock.throttleReady end,
    SendSearchQuery = function(itemKey, sorts, separate) table.insert(Mock.searches, { itemKey = itemKey, sorts = sorts }) end,
    GetNumCommoditySearchResults = function(itemID) return #(Mock.results[itemID] or {}) end,
    GetCommoditySearchResultInfo = function(itemID, i) return Mock.results[itemID][i] end,
    HasFullCommoditySearchResults = function() return true end,
    GetNumItemSearchResults = function(key) return #(Mock.itemResults[key.itemID] or {}) end,
    GetItemSearchResultInfo = function(key, i) return Mock.itemResults[key.itemID][i] end,
    HasFullItemSearchResults = function() return true end,
    PostCommodity = function(loc, d, q, p) table.insert(Mock.posts, { kind = "commodity", loc = loc, duration = d, quantity = q, price = p }) return Mock.needsConfirmation end,
    PostItem = function(loc, d, q, bid, buyout) table.insert(Mock.posts, { kind = "item", loc = loc, duration = d, quantity = q, bid = bid, price = buyout }) return Mock.needsConfirmation end,
    ConfirmPostCommodity = function(loc, d, q, p) table.insert(Mock.confirms, { kind = "commodity", quantity = q, price = p }) end,
    ConfirmPostItem = function(loc, d, q, bid, buyout) table.insert(Mock.confirms, { kind = "item", quantity = q, price = buyout }) end,
    CalculateCommodityDeposit = function(itemID, d, q) return 15 * q * d end,
    CalculateItemDeposit = function(loc, d, q) return 100 * q * d end,
    SupportsCopperValues = function() return Mock.copper end,
    MakeItemKey = function(itemID) return { itemID = itemID, itemLevel = 0, itemSuffix = 0, battlePetSpeciesID = 0 } end,
    StartCommoditiesPurchase = function(itemID, q) table.insert(Mock.purchases, { step = "start", itemID = itemID, quantity = q }) end,
    ConfirmCommoditiesPurchase = function(itemID, q) table.insert(Mock.purchases, { step = "confirm", itemID = itemID, quantity = q }) end,
    CancelCommoditiesPurchase = function() table.insert(Mock.purchases, { step = "cancel" }) end,
    SendBrowseQuery = function(query) table.insert(Mock.browses, query) end,
    GetBrowseResults = function() return Mock.browseResults end,
    PlaceBid = function(auctionID, amount) table.insert(Mock.purchases, { step = "bid", auctionID = auctionID, amount = amount }) end,
}
Mock.browses, Mock.browseResults = {}, {}
Mock.purchases = {}

-- Mailbox: Mock.inbox[i][a] = { name, itemID, count }
Mock.inbox = {}
BANK_CONTAINER = -1
function GetInboxNumItems() return #Mock.inbox end
function GetInboxItem(i, a) local x = Mock.inbox[i] and Mock.inbox[i][a]; if x then return x.name, x.itemID, 1, x.count end end
function GetInboxItemLink() return nil end

-- The auction house frame (Blizzard_AuctionHouseUI).
function Mock.CreateAuctionHouseFrame()
    local ah = Mock.NewFrame("Frame")
    ah.Tabs = {}
    for i = 1, 3 do
        local tab = Mock.NewFrame("Button", ah)
        tab.cx, tab.cy, tab.w, tab.h = 40 + (i - 1) * 75, 100, 90, 32
        ah.Tabs[i] = tab
    end
    ah.modes = {}
    function ah:SetDisplayMode(mode) self.displayMode = mode; table.insert(self.modes, mode) end
    AuctionHouseFrame = ah
    return ah
end
