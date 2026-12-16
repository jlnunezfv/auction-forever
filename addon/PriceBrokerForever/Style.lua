-- Auction Forever shared design tokens (docs/audit/31 §3). Style version 1.
--
-- Each addon carries its own identical copy of this file (Price Broker
-- Forever and Auction Forever Scanner): the two addons share conventions,
-- never code, so neither needs the other installed. A test checks that the
-- copies are identical. Change it only through the programme coordinator.
--
-- Pure data and small helpers: no frames, no events, no saved variables.

local _, ns = ...
ns = ns or {}

local Style = { version = 1 }
ns.Style = Style

-- Colours (r, g, b in 0..1) and their hex. Contrast against `panel` is in
-- report 31 §3.3; every colour used for text is at least 5.9:1, `disabled`
-- (3.2:1) is only for text that is not needed to act.
Style.hex = {
    bg = "0d0b08",       -- window background
    panel = "16130e",    -- panels and cards
    raised = "2a241a",   -- chips, selected rows, expandable headers
    edge = "5a4a2a",     -- borders and dividers
    gold = "f2c55c",     -- titles, the one primary action, the selected item
    text = "e8e2d4",     -- body text and numbers
    muted = "9a917e",    -- labels, secondary values, help text
    disabled = "6b6457", -- disabled controls (never the only cue)
    ok = "4fd16a",       -- done, received, SELL, within limits
    warning = "f0a030",  -- needs attention (always with [!]); also the WAIT advice word
    error = "ff6464",    -- blocked, failed, refused, UNKNOWN purchase
    info = "6aa8ff",     -- information, links to details, pending work
}

Style.color = {}
for name, hex in pairs(Style.hex) do
    Style.color[name] = { tonumber(hex:sub(1, 2), 16) / 255, tonumber(hex:sub(3, 4), 16) / 255,
                          tonumber(hex:sub(5, 6), 16) / 255 }
end

-- r, g, b of a colour name (text when unknown).
function Style.RGB(name)
    local c = Style.color[name] or Style.color.text
    return c[1], c[2], c[3]
end

-- `text` wrapped in a colour escape (|cffRRGGBB...|r).
function Style.Wrap(name, text)
    return "|cff" .. (Style.hex[name] or Style.hex.text) .. tostring(text) .. "|r"
end

-- Status: every state has a colour, a word and an ASCII mark, so it never
-- depends on colour alone (the game font has no reliable symbol glyphs, so
-- marks are plain characters). `dot` is a texture for a small dot beside
-- the word, where a frame can show one.
Style.status = {
    ok = { color = "ok", mark = "OK", word = "Ready", dot = "Interface\\COMMON\\Indicator-Green" },
    info = { color = "info", mark = "i", word = "Info", dot = "Interface\\COMMON\\Indicator-Gray" },
    pending = { color = "info", mark = "...", word = "Pending", dot = "Interface\\COMMON\\Indicator-Gray" },
    warning = { color = "warning", mark = "!", word = "Attention", dot = "Interface\\COMMON\\Indicator-Yellow" },
    error = { color = "error", mark = "X", word = "Blocked", dot = "Interface\\COMMON\\Indicator-Red" },
    unknown = { color = "muted", mark = "?", word = "Unknown", dot = "Interface\\COMMON\\Indicator-Gray" },
    disabled = { color = "disabled", mark = "-", word = "Off", dot = "Interface\\COMMON\\Indicator-Gray" },
}

-- "[!] word" in the status colour; `word` overrides the default word.
function Style.StatusText(kind, word)
    local s = Style.status[kind] or Style.status.unknown
    return Style.Wrap(s.color, "[" .. s.mark .. "] " .. (word or s.word))
end

-- Font templates of the game (no custom font files: they follow the
-- player's UI scale and language).
Style.font = {
    title = "GameFontNormalLarge",     -- window and card titles (gold)
    heading = "GameFontNormal",        -- section headings (gold)
    body = "GameFontHighlight",        -- decision values (white)
    small = "GameFontHighlightSmall",  -- rows, terms, most text
    label = "GameFontNormalSmall",     -- field labels (gold, small)
    muted = "GameFontDisableSmall",    -- help and secondary text
}

-- Spacing on a 4-pixel grid; sizes in UI units (scaled by the UI scale).
Style.space = { xs = 2, s = 4, m = 8, l = 12, xl = 16 }
Style.size = {
    row = 18,          -- list row
    button = 22,       -- button height
    buttonMin = 64,    -- narrowest button
    header = 26,       -- window title bar
    detailHeader = 20, -- an expandable section's header
    icon = 16,         -- row icon
    iconLarge = 30,    -- the selected item's icon
}

-- Advice words (report 31 §4.2, Product Owner decision 16-12-2026): SELL in
-- `ok`, WAIT in `warning` orange. WAIT is always the word WAIT, never the
-- [!] mark, so it is not read as a warning. The Post button takes the
-- advice colour; the colour never changes the button's label or whether
-- it can be pressed.
Style.advice = {
    SELL = { color = "ok", word = "SELL" },
    WAIT = { color = "warning", word = "WAIT" },
}

-- The advice word in its colour; nil for an unknown advice.
function Style.AdviceText(advice)
    local a = Style.advice[advice]
    return a and Style.Wrap(a.color, a.word) or nil
end

-- Button roles (report 31 §4.4): one primary per view. The Post button is
-- the one exception to `primary`: it is drawn in Style.advice[advice].color.
Style.button = {
    primary = "gold",    -- the one next action (Ask price, Confirm purchase, Start scan)
    secondary = "text",  -- other actions
    danger = "error",    -- actions that cannot be undone; always confirmed
}

return Style
