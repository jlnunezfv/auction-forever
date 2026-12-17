-- Price Broker Forever: info cards, the visual boxes that show what the app
-- knows about an item (Price Broker tab and Broker Buy tab).
--
-- A card is drawn from a list of blocks, plain tables built by the tabs
-- (UI.SellBlocks, Buy.InfoBlocks), so what is shown can be tested without
-- the game:
--
--   { kind = "header", text, right, icon }        section title, line under it
--   { kind = "tiles", tiles = { { label, value, color, highlight, weight } } }
--                                                  boxes side by side (weight = relative width)
--   { kind = "grid", columns, rows = { { label, value, color } } }
--                                                  label left, value right, aligned
--   { kind = "range", lo, hi, loLabel, hiLabel, marks = { { value, label, color } } }
--                                                  a price bar from lo to hi with marks
--   { kind = "meter", label, value, fraction, color }   a filled bar
--   { kind = "chances", label, items = { { label, value, fraction, color } } }
--                                                  small filled bars side by side, one row
--   { kind = "segments", label, value, parts = { { count, color } } }
--                                                  a bar split in coloured parts
--   { kind = "banner", text, tone }                a coloured advice band
--   { kind = "note", text, color }                 wrapped text
--   { kind = "space", height }
--
-- Colours are names of Card.COLORS. Card.Flatten(blocks) gives the same
-- content as plain "label: value" lines (tests, and the card's .text).
local _, ns = ...

local Card = {}
ns.Card = Card

Card.COLORS = {
    gold = { 1, 0.82, 0 }, white = { 1, 1, 1 }, gray = { 0.62, 0.62, 0.62 },
    green = { 0.25, 1, 0.25 }, lime = { 0.65, 1, 0.3 }, yellow = { 1, 0.9, 0.3 },
    orange = { 1, 0.5, 0.25 }, red = { 1, 0.38, 0.38 }, blue = { 0.31, 0.76, 0.97 },
    purple = { 0.75, 0.5, 1 },
}
-- 10G.2 design system (report 31): the Style.lua colours under their own
-- names, for new blocks (the names above stay for existing cards).
for _, name in ipairs({ "ok", "warning", "error", "info", "muted", "text" }) do
    if ns.Style and ns.Style.color[name] then
        Card.COLORS[name] = ns.Style.color[name]
    end
end
Card.TONES = { now = "green", wait = "gold", stuck = "orange", warn = "orange", info = "blue" }
Card.GRADE_COLOR = { A = "green", B = "lime", C = "orange" }
Card.GRADE_FILL = { A = 1, B = 0.66, C = 0.33 }

Card.ICONS = {
    market = "Interface\\Icons\\INV_Misc_Spyglass_02",
    coins = "Interface\\Icons\\INV_Misc_Coin_01",
    entry = "Interface\\Icons\\INV_Misc_Note_01",
    clock = "Interface\\Icons\\INV_Misc_PocketWatch_01",
    warn = "Interface\\DialogFrame\\UI-Dialog-Icon-AlertNew",
}

local HEADER_H, TILE_H, ROW_H, BAR_H = 20, 32, 15, 8

function Card.Hex(name)
    local c = Card.COLORS[name] or Card.COLORS.white
    return string.format("ff%02x%02x%02x", c[1] * 255, c[2] * 255, c[3] * 255)
end

function Card.Colored(text, name)
    if not name then
        return text
    end
    return "|c" .. Card.Hex(name) .. text .. "|r"
end

-- How fast an item sells, as a 0..1 bar: log scale, 10 sales per hour = full.
function Card.SpeedFraction(perHour)
    if not perHour or perHour <= 0 then
        return 0
    end
    return math.min(1, math.log(1 + perHour) / math.log(11))
end

function Card.SpeedColor(perHour)
    perHour = perHour or 0
    if perHour >= 2 then
        return "green"
    elseif perHour >= 0.3 then
        return "yellow"
    end
    return "orange"
end

-- Where `value` falls on the bar from lo to hi, clamped to 0..1.
function Card.Position(value, lo, hi)
    if not value or not lo or not hi or hi <= lo then
        return 0.5
    end
    return math.max(0, math.min(1, (value - lo) / (hi - lo)))
end

-- Plain text ------------------------------------------------------------------------

local function Pair(label, value)
    if label and label ~= "" then
        return label .. ": " .. tostring(value or "-")
    end
    return tostring(value or "")
end

function Card.Flatten(blocks)
    local lines = {}
    for _, b in ipairs(blocks or {}) do
        local k = b.kind
        if k == "header" then
            lines[#lines + 1] = b.text .. (b.right and (" (" .. b.right .. ")") or "")
        elseif k == "tiles" then
            local parts = {}
            for _, t in ipairs(b.tiles) do
                parts[#parts + 1] = Pair(t.label, t.value)
            end
            lines[#lines + 1] = table.concat(parts, "   ·   ")
        elseif k == "grid" then
            local parts = {}
            for _, r in ipairs(b.rows) do
                parts[#parts + 1] = Pair(r.label, r.value)
            end
            lines[#lines + 1] = table.concat(parts, "   ·   ")
        elseif k == "range" then
            local parts = { Pair(b.loLabel, b.loText), Pair(b.hiLabel, b.hiText) }
            for _, m in ipairs(b.marks) do
                parts[#parts + 1] = Pair(m.label, m.text)
            end
            lines[#lines + 1] = table.concat(parts, "   ·   ")
        elseif k == "chances" then
            local parts = {}
            for _, it in ipairs(b.items) do
                parts[#parts + 1] = Pair(it.label, it.value)
            end
            lines[#lines + 1] = (b.label and (b.label .. ": ") or "") .. table.concat(parts, "   ·   ")
        elseif k == "meter" or k == "segments" then
            lines[#lines + 1] = Pair(b.label, b.value)
        elseif k == "banner" or k == "note" then
            lines[#lines + 1] = b.text
        end
    end
    return table.concat(lines, "\n")
end

-- Drawing ----------------------------------------------------------------------------

local Methods = {}

function Card.New(parent, width)
    local card = CreateFrame("Frame", nil, parent)
    card.fallbackWidth = width or 400
    card.fonts, card.textures = {}, {}
    card.nFonts, card.nTextures = 0, 0
    card.text = ""
    card.blocks = {}
    for name, fn in pairs(Methods) do
        card[name] = fn
    end
    -- draw again when the width changes (the first layout, a resized window)
    card:SetScript("OnSizeChanged", function(self, w)
        if w and w >= 50 and math.abs(w - (self.drawnWidth or 0)) > 1 then
            self:Render(self.blocks)
        end
    end)
    return card
end

function Methods:Font(template, colorName)
    self.nFonts = self.nFonts + 1
    local fs = self.fonts[self.nFonts]
    if not fs then
        fs = self:CreateFontString(nil, "OVERLAY", template)
        self.fonts[self.nFonts] = fs
    end
    if fs.SetFontObject and _G[template] then
        fs:SetFontObject(_G[template])
    end
    fs:ClearAllPoints()
    fs:SetJustifyH("LEFT")
    if fs.SetWordWrap then
        fs:SetWordWrap(false)
    end
    fs:SetWidth(0)
    local c = Card.COLORS[colorName or "white"] or Card.COLORS.white
    fs:SetTextColor(c[1], c[2], c[3])
    fs:Show()
    return fs
end

function Methods:Texture(colorName, alpha, layer)
    self.nTextures = self.nTextures + 1
    local tex = self.textures[self.nTextures]
    if not tex then
        tex = self:CreateTexture(nil, "ARTWORK")
        self.textures[self.nTextures] = tex
    end
    tex:ClearAllPoints()
    tex:SetDrawLayer(layer or "ARTWORK")
    tex:SetTexture(nil)
    local c = Card.COLORS[colorName or "white"] or Card.COLORS.white
    tex:SetColorTexture(c[1], c[2], c[3], alpha or 1)
    tex:Show()
    return tex
end

-- A box at (x, y) from the card's top left, y going down.
function Methods:Box(tex, x, y, w, h)
    tex:SetPoint("TOPLEFT", self, "TOPLEFT", x, -y)
    tex:SetSize(math.max(1, w), math.max(1, h))
end

local function TextWidth(fs, guess)
    local w = fs.GetStringWidth and fs:GetStringWidth()
    if type(w) == "number" and w > 0 then
        return w
    end
    return guess
end

local function TextHeight(fs, guess)
    local h = fs.GetStringHeight and fs:GetStringHeight()
    if type(h) == "number" and h > 0 then
        return h
    end
    return guess
end

local Draw = {}

function Draw.header(card, b, y, width)
    local x = 0
    if b.icon then
        local icon = card:Texture("white", 1)
        icon:SetTexture(Card.ICONS[b.icon] or b.icon)
        if icon.SetTexCoord then
            icon:SetTexCoord(0.08, 0.92, 0.08, 0.92)
        end
        card:Box(icon, 0, y + 1, 15, 15)
        x = 20
    end
    local title = card:Font("GameFontNormal", "gold")
    title:SetText(b.text)
    title:SetPoint("TOPLEFT", card, "TOPLEFT", x, -(y + 2))
    if b.right then
        local right = card:Font("GameFontDisableSmall", "gray")
        right:SetText(b.right)
        right:SetJustifyH("RIGHT")
        right:SetPoint("TOPRIGHT", card, "TOPLEFT", width, -(y + 4))
    end
    local line = card:Texture("gold", 0.35)
    card:Box(line, 0, y + 17, width, 1)
    return HEADER_H + 2
end

function Draw.tiles(card, b, y, width)
    local n = #b.tiles
    if n == 0 then
        return 0
    end
    local gap, weights = 4, 0
    for _, t in ipairs(b.tiles) do
        weights = weights + (t.weight or 1)
    end
    local unit = (width - gap * (n - 1)) / weights
    local x = 0
    for _, t in ipairs(b.tiles) do
        local w = unit * (t.weight or 1)
        local bg = card:Texture(t.highlight and "gold" or "white", t.highlight and 0.16 or 0.06, "BACKGROUND")
        card:Box(bg, x, y, w, TILE_H)
        if t.highlight then
            local edge = card:Texture("gold", 0.9)
            card:Box(edge, x, y + TILE_H - 2, w, 2)
        end
        local label = card:Font("GameFontDisableSmall", t.highlight and "gold" or "gray")
        label:SetText(t.label)
        label:SetJustifyH("CENTER")
        label:SetWidth(w - 4)
        label:SetPoint("TOPLEFT", card, "TOPLEFT", x + 2, -(y + 3))
        local value = card:Font("GameFontHighlightSmall", t.color or (t.highlight and "gold") or "white")
        value:SetText(t.value or "-")
        value:SetJustifyH("CENTER")
        value:SetWidth(w - 4)
        value:SetPoint("TOPLEFT", card, "TOPLEFT", x + 2, -(y + 17))
        x = x + w + gap
    end
    return TILE_H + 5
end

function Draw.grid(card, b, y, width)
    local columns = b.columns or 2
    local colW = width / columns
    local rows = 0
    for i, r in ipairs(b.rows) do
        local col = (i - 1) % columns
        local row = math.floor((i - 1) / columns)
        rows = row + 1
        local top = y + row * ROW_H
        local value = card:Font("GameFontHighlightSmall", r.color or "white")
        value:SetText(r.value or "-")
        value:SetJustifyH("RIGHT")
        value:SetPoint("TOPRIGHT", card, "TOPLEFT", (col + 1) * colW - 10, -top)
        -- the label never runs under the value: it is cut ("...") instead
        local valueW = TextWidth(value, 5.6 * #tostring(r.value or "-"))
        local label = card:Font("GameFontDisableSmall", "gray")
        label:SetText(r.label)
        label:SetWidth(math.max(20, colW - valueW - 18))
        label:SetPoint("TOPLEFT", card, "TOPLEFT", col * colW + 2, -(top + 1))
        if col < columns - 1 then
            local sep = card:Texture("white", 0.08)
            card:Box(sep, (col + 1) * colW - 4, top + 1, 1, ROW_H - 3)
        end
    end
    return rows * ROW_H + 3
end

-- [lo label] |=====|====|===| [hi label]   then a legend of the marks.
function Draw.range(card, b, y, width)
    local gutter = 74
    local lo = card:Font("GameFontDisableSmall", "gray")
    lo:SetText((b.loLabel or "") .. "\n" .. (b.loText or "-"))
    if lo.SetWordWrap then
        lo:SetWordWrap(true)
    end
    lo:SetJustifyH("RIGHT")
    lo:SetWidth(gutter - 6)
    lo:SetPoint("TOPLEFT", card, "TOPLEFT", 0, -y)
    local hi = card:Font("GameFontDisableSmall", "gray")
    hi:SetText((b.hiLabel or "") .. "\n" .. (b.hiText or "-"))
    if hi.SetWordWrap then
        hi:SetWordWrap(true)
    end
    hi:SetWidth(gutter - 6)
    hi:SetPoint("TOPLEFT", card, "TOPLEFT", width - gutter + 6, -y)
    local barX, barW = gutter, width - 2 * gutter
    local barY = y + 9
    local track = card:Texture("white", 0.12, "BACKGROUND")
    card:Box(track, barX, barY, barW, BAR_H)
    local fill = card:Texture("gold", 0.18, "BORDER")
    card:Box(fill, barX, barY, barW, BAR_H)
    for _, m in ipairs(b.marks) do
        if m.value then
            local pos = Card.Position(m.value, b.lo, b.hi)
            local tick = card:Texture(m.color or "white", 1)
            card:Box(tick, barX + pos * (barW - 3), barY - 4, 3, BAR_H + 8)
        end
    end
    -- legend: a swatch and "label value" per mark, on more lines when needed
    local x, legendY = barX, y + 26
    for _, m in ipairs(b.marks) do
        if m.value then
            local label = m.label .. " " .. (m.text or "-")
            local text = card:Font("GameFontHighlightSmall", m.color or "white")
            text:SetText(label)
            local w = 11 + TextWidth(text, 5.6 * #label) + 12
            if x > barX and x + w > width then
                x, legendY = barX, legendY + 13
            end
            local swatch = card:Texture(m.color or "white", 1)
            card:Box(swatch, x, legendY + 2, 8, 8)
            text:SetPoint("TOPLEFT", card, "TOPLEFT", x + 11, -legendY)
            x = x + w
        end
    end
    return legendY - y + 16
end

local function BarRow(card, b, y, width)
    local label = card:Font("GameFontDisableSmall", "gray")
    label:SetText(b.label)
    label:SetPoint("TOPLEFT", card, "TOPLEFT", 2, -(y + 1))
    -- the bar starts after the label (at least 110 px, at most 45 % of the
    -- card), so a long label never runs under the bar
    local maxLabelW = math.floor(width * 0.45)
    local labelW = math.max(110, math.min(maxLabelW, TextWidth(label, 5.2 * #(b.label or "")) + 10))
    label:SetWidth(labelW - 6)
    local value = card:Font("GameFontHighlightSmall", b.color or "white")
    value:SetText(b.value or "-")
    value:SetJustifyH("RIGHT")
    value:SetPoint("TOPRIGHT", card, "TOPLEFT", width, -y)
    local valueW = math.min(width - labelW - 60, TextWidth(value, 5.6 * #(b.value or "-")) + 10)
    local barX, barW = labelW, width - labelW - valueW
    local track = card:Texture("white", 0.12, "BACKGROUND")
    card:Box(track, barX, y + 3, barW, BAR_H)
    return barX, barW
end

function Draw.meter(card, b, y, width)
    local barX, barW = BarRow(card, b, y, width)
    local f = math.max(0, math.min(1, b.fraction or 0))
    if f > 0 then
        local fill = card:Texture(b.color or "gold", 0.85)
        card:Box(fill, barX, y + 3, barW * f, BAR_H)
    end
    return ROW_H
end

-- "Sells within 2 h  13 %" cells side by side, each with its bar under it.
function Draw.chances(card, b, y, width)
    local n = #b.items
    if n == 0 then
        return 0
    end
    local gap = 8
    local cellW = (width - gap * (n - 1)) / n
    local x = 0
    for _, it in ipairs(b.items) do
        local value = card:Font("GameFontHighlightSmall", it.color or "white")
        value:SetText(it.value or "-")
        value:SetJustifyH("RIGHT")
        value:SetPoint("TOPRIGHT", card, "TOPLEFT", x + cellW, -y)
        local label = card:Font("GameFontDisableSmall", "gray")
        label:SetText(it.label)
        label:SetWidth(math.max(20, cellW - TextWidth(value, 30) - 6))
        label:SetPoint("TOPLEFT", card, "TOPLEFT", x + 2, -(y + 1))
        local track = card:Texture("white", 0.12, "BACKGROUND")
        card:Box(track, x, y + 14, cellW, 6)
        local f = math.max(0, math.min(1, it.fraction or 0))
        if f > 0 then
            local fill = card:Texture(it.color or "gold", 0.85)
            card:Box(fill, x, y + 14, cellW * f, 6)
        end
        x = x + cellW + gap
    end
    return 25
end

function Draw.segments(card, b, y, width)
    local barX, barW = BarRow(card, b, y, width)
    local total = 0
    for _, p in ipairs(b.parts) do
        total = total + (p.count or 0)
    end
    local x = barX
    for _, p in ipairs(b.parts) do
        if total > 0 and (p.count or 0) > 0 then
            local w = barW * p.count / total
            local fill = card:Texture(p.color or "white", 0.85)
            card:Box(fill, x, y + 3, w, BAR_H)
            x = x + w
        end
    end
    return ROW_H
end

function Draw.banner(card, b, y, width)
    local color = Card.TONES[b.tone] or b.tone or "gold"
    local text = card:Font("GameFontHighlightSmall", color)
    if text.SetWordWrap then
        text:SetWordWrap(true)
    end
    text:SetWidth(width - 14)
    text:SetText(b.text)
    text:SetPoint("TOPLEFT", card, "TOPLEFT", 9, -(y + 4))
    local h = math.max(18, TextHeight(text, 12) + 8)
    local bg = card:Texture(color, 0.14, "BACKGROUND")
    card:Box(bg, 0, y, width, h)
    local strip = card:Texture(color, 1)
    card:Box(strip, 0, y, 3, h)
    return h + 4
end

function Draw.note(card, b, y, width)
    local text = card:Font("GameFontHighlightSmall", b.color or "gray")
    if text.SetWordWrap then
        text:SetWordWrap(true)
    end
    text:SetWidth(width - 4)
    text:SetText(b.text)
    text:SetPoint("TOPLEFT", card, "TOPLEFT", 2, -y)
    return TextHeight(text, 12) + 4
end

function Draw.space(_, b)
    return b.height or 6
end

function Methods:Render(blocks)
    blocks = blocks or {}
    self.blocks = blocks
    self.text = Card.Flatten(blocks)
    self.nFonts, self.nTextures = 0, 0
    local width = self:GetWidth()
    if not width or width < 50 then
        width = self.fallbackWidth
    else
        self.drawnWidth = width
    end
    local y = 0
    for _, b in ipairs(blocks) do
        local draw = Draw[b.kind]
        if draw then
            y = y + draw(self, b, y, width)
        end
    end
    for i = self.nFonts + 1, #self.fonts do
        self.fonts[i]:Hide()
    end
    for i = self.nTextures + 1, #self.textures do
        self.textures[i]:Hide()
    end
    self:SetHeight(math.max(1, y))
    self.height = y
end

function Methods:Clear()
    self:Render({})
end
