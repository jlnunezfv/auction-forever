-- Price Broker Forever: the Test Center's screens (10G.2-B, docs/audit/27
-- §7.2, §17.4, §17.9; mockups docs/audit/ux/03 and 07).
--
--   * The Tests page of the Auction Forever window: the prepared session,
--     each test with its state, prerequisites (with their origin), effort,
--     gold at risk, and Start / Resume / Run next compatible test / ad-hoc.
--   * The test panel: the current step and its reload rule, Done, Pause,
--     Mark, Screenshot, Save evidence (Reload UI), Stop. It can be collapsed
--     to a strip, docked beside the auction house (outside its frame, so it
--     never covers Post, Buy or Confirm) or detached and moved; it stays on
--     screen at a vendor or the mailbox.
-- Nothing here posts, buys or decides a result: the buttons only drive the
-- run and record what the player says.
local _, ns = ...

local TC = ns.TestCenter
local AF = ns.AF
local UIx = {}
ns.TestUI = UIx

local OK, NO, UNK = "|cff40ff40OK|r", "|cffff6060NO|r", "|cffffd200?|r"

local function Mark(r)
    if r.ok == true then
        return OK
    elseif r.ok == false then
        return NO
    end
    return UNK
end

local function Money(copper)
    return (copper or 0) > 0 and ns.MoneyText(copper) or "none"
end

-- One test, as the detail of the Tests page shows it.
function UIx.TestLines(test)
    local lines = {}
    local state, run = TC.TestState(test)
    lines[#lines + 1] = string.format("|cffffd200%s %s|r (version %d, %s, %s)", test.id, test.title,
        test.version or 0, tostring(test.type):gsub("_", " "), tostring(test.severity or ""))
    lines[#lines + 1] = string.format("Active effort about %d min. Gold at risk: %s. %s%s", test.effort or 0,
        Money(test.gold), test.needsOther and "Needs another player. " or "",
        test.finishInSession == false and "Cannot be finished in one session." or "")
    if test.risk then
        lines[#lines + 1] = "Risk: " .. test.risk .. "."
    end
    lines[#lines + 1] = "State: " .. (run and (TC.STATE_LABEL[run.state] or run.state) or state)
        .. (run and string.format(" (run %s, step %d)", run.id, run.step) or "")
    if run then
        lines[#lines + 1] = "Evidence: " .. TC.SyncLabel(run.id) .. "."
    end
    lines[#lines + 1] = " "
    lines[#lines + 1] = "|cffffd200Before you start|r"
    if #test.prereqs == 0 then
        lines[#lines + 1] = "  nothing to prepare"
    end
    for _, p in ipairs(test.prereqs) do
        local r = TC.CheckPrereq(test, p)
        lines[#lines + 1] = string.format("  %s %s [%s]%s%s", Mark(r), p.text, r.label,
            p.required and "" or " (optional)", r.why and (" - " .. r.why) or "")
    end
    lines[#lines + 1] = " "
    lines[#lines + 1] = "|cffffd200Steps|r"
    local rules = { expected = "reload expected", allowed = "reload allowed", not_allowed = "no reload" }
    for i, s in ipairs(test.steps) do
        lines[#lines + 1] = string.format("  %d. %s (%s%s)", i, s.text, rules[s.reload] or s.reload,
            s.wait and (", waits for " .. (s.wait == "event" and "an event" or "time to pass")) or "")
    end
    if #test.observations > 0 then
        lines[#lines + 1] = " "
        lines[#lines + 1] = "|cffffd200You will be asked|r"
        for _, q in ipairs(test.observations) do
            lines[#lines + 1] = "  - " .. q
        end
    end
    lines[#lines + 1] = " "
    lines[#lines + 1] = "Doing the steps never passes a test: the app checks the evidence"
        .. (#test.assertions > 0 and (" (" .. #test.assertions .. " technical check(s))") or " (no technical check: your answer and acceptance)")
        .. " and the Product Owner accepts."
    return lines
end

-- -- the Tests page -------------------------------------------------------------------

local function ListEntries()
    local entries = {}
    for _, test in ipairs(TC.catalog and TC.catalog.tests or {}) do
        entries[#entries + 1] = test
    end
    for _, run in ipairs(TC.runs) do      -- ad-hoc runs and runs of tests no longer prepared
        if (run.adhoc == 1 or (not run.broken and not (TC.catalog and TC.catalog.byId[run.test])))
            and not TC.TERMINAL[run.state] then
            entries[#entries + 1] = { run = run }
        end
    end
    return entries
end

-- A button as wide as its label needs (at least `minWidth`): the game's
-- measure when it has one, else about 6.6 px a character (GameFontNormal).
function UIx.FitButton(button, minWidth, text)
    local fs = button.GetFontString and button:GetFontString()
    local measure = fs and (fs.GetUnboundedStringWidth or fs.GetStringWidth)
    local w = measure and measure(fs)
    if type(w) ~= "number" or w <= 0 then
        w = #(text or "") * 6.6
    end
    button:SetWidth(math.max(minWidth or 0, math.ceil(w) + 24))
end

-- The Tests page (568 x 440 inside the 720 x 480 window, S1 18-12): the
-- header has a fixed six-line box, the controls sit on two rows under it,
-- the list and the details start below them; nothing is placed over the
-- header whatever its text.
UIx.HEADER_H, UIx.ROW1_Y, UIx.ROW2_Y, UIx.LIST_Y = 84, -92, -120, -150
-- The bottom block, laid out from the bottom up (RefreshTestsPage): the
-- buttons, one line per "you said" check, the reason line, then the
-- details end above them.
UIx.CHECK_Y, UIx.CHECK_H, UIx.WHY_H = 34, 22, 39

function UIx.BuildTestsPage(page)
    page.st = {}   -- selection and last message (plain table: frames may answer any key)
    page.header = AF.Label(page, "GameFontHighlight")
    page.header:SetPoint("TOPLEFT", page, "TOPLEFT", 4, -4)
    page.header:SetWidth(556)
    page.header:SetHeight(UIx.HEADER_H)
    page.nextButton = AF.Button(page, "Run next compatible test", 180, function()
        local test = TC.NextCompatible()
        if test then
            UIx.Select(page, test)
            UIx.StartTest(page, test)
        end
    end)
    page.nextButton:SetPoint("TOPLEFT", page, "TOPLEFT", 4, UIx.ROW1_Y)
    UIx.FitButton(page.nextButton, 180, "Run next compatible test")
    page.saveButton = AF.Button(page, "Save evidence (Reload UI)", 180, function()
        local ok, why = TC.SaveEvidence()
        if not ok then
            page.st.message = why
            AF.Refresh()
        end
    end)
    page.saveButton:SetPoint("LEFT", page.nextButton, "RIGHT", 8, 0)
    UIx.FitButton(page.saveButton, 180, "Save evidence (Reload UI)")
    UIx.SaveTooltip(page.saveButton)
    page.adhocLabel = AF.Label(page)
    page.adhocLabel:SetPoint("TOPLEFT", page, "TOPLEFT", 4, UIx.ROW2_Y - 5)
    page.adhocLabel:SetWordWrap(false)
    page.adhocLabel:SetText("Ad-hoc run title:")
    page.adhocBox = CreateFrame("EditBox", nil, page, "InputBoxTemplate")
    page.adhocBox:SetSize(150, 20)
    page.adhocBox:SetAutoFocus(false)
    page.adhocBox:SetPoint("TOPLEFT", page, "TOPLEFT", 110, UIx.ROW2_Y - 1)
    page.adhocButton = AF.Button(page, "Ad-hoc run", 90, function()
        local title = page.adhocBox:GetText()
        local run, why = TC.Start(TC.AdhocTest(title ~= "" and title or nil))
        page.st.message = run and ("Started " .. run.id .. ".") or why
        if run then
            UIx.ShowPanel(true)
        end
        AF.Refresh()
    end)
    page.adhocButton:SetPoint("LEFT", page.adhocBox, "RIGHT", 6, 0)
    page.rows = {}
    -- 16 rows (the whole catalog, review rc4b P2-c), 17 px apart
    for i = 1, 16 do
        local b = CreateFrame("Button", nil, page)
        b:SetSize(200, 16)
        b:SetPoint("TOPLEFT", page, "TOPLEFT", 4, UIx.LIST_Y - (i - 1) * 17)
        b.text = AF.Label(b)
        b.text:SetAllPoints(b)
        b.text:SetWordWrap(false)
        b.st = {}
        b:SetScript("OnClick", function(self)
            if self.st.entry then
                UIx.Select(page, self.st.entry)
            end
        end)
        page.rows[i] = b
    end
    page.detail = AF.TextPage(page, UIx.LIST_Y)
    page.detail:ClearAllPoints()
    page.detail:SetPoint("TOPLEFT", page, "TOPLEFT", 214, UIx.LIST_Y)
    page.detail:SetPoint("BOTTOMRIGHT", page, "BOTTOMRIGHT", -26, UIx.CHECK_Y + UIx.WHY_H + 10)
    page.detail.text:SetWidth(330)
    page.checks = {}
    page.start = AF.Button(page, "Start", 90, function()
        if page.st.test then
            UIx.StartTest(page, page.st.test)
        end
    end)
    page.start:SetPoint("BOTTOMLEFT", page, "BOTTOMLEFT", 214, 8)
    page.resume = AF.Button(page, "Resume", 90, function()
        local run = page.st.run
        if run then
            local ok, why = TC.Resume(run)
            page.st.message = ok and ("Resumed " .. run.id .. ".") or why
            if ok then
                UIx.ShowPanel(true)
            end
            AF.Refresh()
        end
    end)
    page.resume:SetPoint("LEFT", page.start, "RIGHT", 6, 0)
    page.panelButton = AF.Button(page, "Show test panel", 120, function() UIx.ShowPanel(true) end)
    page.panelButton:SetPoint("LEFT", page.resume, "RIGHT", 6, 0)
    page.why = AF.Label(page)
    page.why:SetWidth(326)
    page.why:SetHeight(UIx.WHY_H)
    if page.why.SetMaxLines then
        page.why:SetMaxLines(3)   -- a longer reason ends in "..." (review rc4b P2-a)
    end
    UIx.LayoutBottom(page, 0)
end

-- Places the reason line above `n` check lines and ends the details above
-- it, so neither runs over the other whatever their number (review rc4 P1-1).
function UIx.LayoutBottom(page, n)
    local whyBottom = UIx.CHECK_Y + n * UIx.CHECK_H + 4
    page.why:ClearAllPoints()
    page.why:SetPoint("BOTTOMLEFT", page, "BOTTOMLEFT", 214, whyBottom)
    page.detail:ClearAllPoints()
    page.detail:SetPoint("TOPLEFT", page, "TOPLEFT", 214, UIx.LIST_Y)
    page.detail:SetPoint("BOTTOMRIGHT", page, "BOTTOMRIGHT", -26, whyBottom + UIx.WHY_H + 6)
end

function UIx.StartTest(page, test)
    local run, why = TC.Start(test)
    page.st.message = run and ("Started " .. test.id .. " (" .. run.id .. ").") or why
    if run then
        UIx.ShowPanel(true)
    end
    AF.Refresh()
    return run, why
end

function UIx.Select(page, entry)
    if entry.run then
        page.st.test, page.st.run = TC.TestOf(entry.run), entry.run
    else
        page.st.test = entry
        local _, run = TC.TestState(entry)
        page.st.run = run
    end
    page.st.message = nil
    AF.Refresh()
end

-- Check boxes for the "you said" prerequisites of the selected test.
local function PlayerChecks(page, test)
    for _, c in ipairs(page.checks) do
        c:Hide()
    end
    local i = 0
    for _, p in ipairs(test and test.prereqs or {}) do
        if p.origin == "player" then
            i = i + 1
            local c = page.checks[i]
            if not c then
                c = CreateFrame("CheckButton", nil, page, "UICheckButtonTemplate")
                c:SetSize(22, 22)
                c.label = AF.Label(c)
                c.label:SetPoint("LEFT", c, "RIGHT", 2, 0)
                c.label:SetWidth(300)
                c.label:SetWordWrap(false)   -- one line each; the whole text is in the tooltip
                c.st = {}
                c:SetScript("OnEnter", function(self)
                    if GameTooltip and self.st.text then
                        GameTooltip:SetOwner(self, "ANCHOR_TOP")
                        GameTooltip:SetText(self.st.text, 1, 1, 1, 1, true)
                        GameTooltip:Show()
                    end
                end)
                c:SetScript("OnLeave", function() if GameTooltip then GameTooltip:Hide() end end)
                page.checks[i] = c
            end
            c:ClearAllPoints()
            c:SetPoint("BOTTOMLEFT", page, "BOTTOMLEFT", 214, UIx.CHECK_Y + (i - 1) * UIx.CHECK_H)
            c.st.text = "I confirm: " .. p.text
            c.label:SetText(c.st.text)
            TC.confirmed[test.id] = TC.confirmed[test.id] or {}
            c:SetChecked(TC.confirmed[test.id][p.id] == true)
            c:SetScript("OnClick", function(self)
                TC.confirmed[test.id][p.id] = self:GetChecked() and true or nil
                AF.Refresh()
            end)
            c:Show()
        end
    end
    UIx.LayoutBottom(page, i)
end

function UIx.RefreshTestsPage(page)
    local cat = TC.catalog
    local head = cat and string.format("Test session prepared by the app %s (catalog %s): %d test(s).",
        date("%Y-%m-%d %H:%M", cat.preparedAt), cat.version, #cat.tests)
        or "No test session prepared in the app. Prepare one in the app's Validation Center, or start an ad-hoc run."
    page.header:SetText(head .. "\nEvidence: " .. TC.SyncLabel(nil) .. ". " .. TC.ReceiptLine())
    local nextTest = TC.NextCompatible()
    page.nextButton:SetEnabled(nextTest ~= nil)
    local canSave, saveWhy = TC.ReloadCheck()
    page.saveButton:SetEnabled(canSave)
    page.saveButton.why = saveWhy
    local entries = ListEntries()
    for i, row in ipairs(page.rows) do
        local e = entries[i]
        row.st.entry = e
        if e then
            local test, run = e, nil
            if e.run then
                run = e.run
                row.text:SetText(string.format("%s %s - %s", run.test, run.title ~= "" and run.title or "",
                    TC.STATE_LABEL[run.state] or run.state))
            else
                local state
                state, run = TC.TestState(test)
                local color = state == "ready" and "|cff40ff40" or (state == "blocked" and "|cff909090" or "|cffffd200")
                row.text:SetText(string.format("%s%s|r %s", color, test.id,
                    run and (TC.STATE_LABEL[run.state] or run.state) or state))
            end
            row:Show()
        elseif i == 1 then
            -- an empty list says why instead of showing nothing (S1 18-12)
            row.st.entry = nil
            row.text:SetText("|cff909090No tests yet (see above).|r")
            row:Show()
        else
            row:Hide()
        end
    end
    local test, run = page.st.test, page.st.run
    if test and not page.st.run then
        local _, r = TC.TestState(test)
        run = r
        page.st.run = r
    end
    if test then
        page.detail:SetLines(UIx.TestLines(test))
        local blocked = TC.Blocked(test)
        page.start:SetEnabled(blocked == nil and not (run and not TC.TERMINAL[run.state]))
        page.why:SetText(page.st.message or (blocked and ("Cannot start: " .. blocked) or ""))
    else
        page.detail:SetLines({ "Select a test on the left to see what it needs and its steps.",
            " ", "Prerequisites show where they come from: checked now (in the game), at planning (the app,"
            .. " when it prepared the session), you said (your confirmation, recorded as a statement) or"
            .. " not verifiable." })
        page.start:SetEnabled(false)
        page.why:SetText(page.st.message or "")
    end
    page.resume:SetEnabled(run ~= nil and (run.state == "paused" or run.state == "interrupted"))
    PlayerChecks(page, test)
end

function UIx.SaveTooltip(button)
    button:SetScript("OnEnter", function(self)
        if GameTooltip then
            GameTooltip:SetOwner(self, "ANCHOR_TOP")
            GameTooltip:SetText("Save evidence (Reload UI)", 1, 1, 1)
            GameTooltip:AddLine("The game writes what the addon recorded only at a reload or a logout. The app"
                .. " imports it within about 5 minutes; its answer appears after the next reload.", 1, 1, 1, true)
            if self.why then
                GameTooltip:AddLine(self.why, 1, 0.4, 0.4, true)
            end
            GameTooltip:Show()
        end
    end)
    button:SetScript("OnLeave", function() if GameTooltip then GameTooltip:Hide() end end)
end

AF.RegisterSection("tests", "Tests", 20, UIx.BuildTestsPage, UIx.RefreshTestsPage)

-- -- the test panel -----------------------------------------------------------------------

UIx.WIDTH, UIx.HEIGHT, UIx.STRIP = 300, 196, 26

local function PanelSettings()
    local s = ns.settings and ns.settings.testPanel
    if type(s) ~= "table" then
        s = { detached = false, collapsed = false }
        if ns.settings then
            ns.settings.testPanel = s
        end
    end
    return s
end

-- Where the panel goes: docked = beside the auction house, outside its
-- frame (left of it); detached = where the player left it.
function UIx.Place()
    local p = UIx.panel
    if not p then
        return
    end
    local s = PanelSettings()
    p:ClearAllPoints()
    local ah = AuctionHouseFrame
    if not s.detached and ah and ah:IsShown() then
        p:SetPoint("TOPRIGHT", ah, "TOPLEFT", -6, 0)
        UIx.where = "docked"
    elseif s.detached and s.x and s.y then
        p:SetPoint("TOPLEFT", UIParent, "BOTTOMLEFT", s.x, s.y)
        UIx.where = "detached"
    else
        p:SetPoint("TOPLEFT", UIParent, "TOPLEFT", 20, -180)
        UIx.where = s.detached and "detached" or "docked_away"
    end
end

function UIx.BuildPanel()
    if UIx.panel then
        return UIx.panel
    end
    local p = CreateFrame("Frame", "AuctionForeverTestPanel", UIParent)
    p:SetSize(UIx.WIDTH, UIx.HEIGHT)
    p:SetFrameStrata("HIGH")
    p:SetClampedToScreen(true)
    p:SetMovable(true)
    p:EnableMouse(true)
    p:RegisterForDrag("LeftButton")
    p:SetScript("OnDragStart", function(self)
        if PanelSettings().detached then
            self:StartMoving()
        end
    end)
    p:SetScript("OnDragStop", function(self)
        self:StopMovingOrSizing()
        local s = PanelSettings()
        if s.detached and self.GetLeft and self.GetTop then
            s.x, s.y = self:GetLeft(), self:GetTop()
        end
    end)
    local bg = p:CreateTexture(nil, "BACKGROUND")
    bg:SetAllPoints()
    bg:SetColorTexture(0.05, 0.07, 0.1, 0.94)
    local head = p:CreateTexture(nil, "ARTWORK")
    head:SetPoint("TOPLEFT", p, "TOPLEFT", 0, 0)
    head:SetPoint("TOPRIGHT", p, "TOPRIGHT", 0, 0)
    head:SetHeight(UIx.STRIP)
    head:SetColorTexture(0.12, 0.2, 0.28, 1)
    p.title = AF.Label(p, "GameFontNormalSmall")
    p.title:SetPoint("TOPLEFT", p, "TOPLEFT", 6, -7)
    p.title:SetWidth(UIx.WIDTH - 90)
    p.title:SetWordWrap(false)
    p.collapse = AF.Button(p, "-", 24, function()
        local s = PanelSettings()
        s.collapsed = not s.collapsed
        UIx.RefreshPanel()
    end)
    p.collapse:SetPoint("TOPRIGHT", p, "TOPRIGHT", -54, -2)
    p.detach = AF.Button(p, "D", 24, function()
        local s = PanelSettings()
        s.detached = not s.detached
        if s.detached and p.GetLeft and p:GetLeft() then
            s.x, s.y = p:GetLeft(), p:GetTop()
        end
        UIx.Place()
        UIx.RefreshPanel()
    end)
    p.detach:SetPoint("TOPRIGHT", p, "TOPRIGHT", -28, -2)
    p.close = AF.Button(p, "x", 24, function()
        UIx.hidden = true
        p:Hide()
    end)
    p.close:SetPoint("TOPRIGHT", p, "TOPRIGHT", -2, -2)
    local body = CreateFrame("Frame", nil, p)
    body:SetPoint("TOPLEFT", p, "TOPLEFT", 6, -UIx.STRIP - 4)
    body:SetPoint("BOTTOMRIGHT", p, "BOTTOMRIGHT", -6, 6)
    p.body = body
    p.step = AF.Label(body, "GameFontHighlightSmall")
    p.step:SetPoint("TOPLEFT", body, "TOPLEFT", 0, 0)
    p.step:SetWidth(UIx.WIDTH - 12)
    p.rule = AF.Label(body)
    p.rule:SetPoint("TOPLEFT", body, "TOPLEFT", 0, -64)
    p.rule:SetWidth(UIx.WIDTH - 12)
    p.sync = AF.Label(body)
    p.sync:SetPoint("TOPLEFT", body, "TOPLEFT", 0, -92)
    p.sync:SetWidth(UIx.WIDTH - 12)
    local function Row(y, specs)
        local previous
        local out = {}
        for _, spec in ipairs(specs) do
            local b = AF.Button(body, spec[1], spec[2], spec[3])
            if previous then
                b:SetPoint("LEFT", previous, "RIGHT", 3, 0)
            else
                b:SetPoint("BOTTOMLEFT", body, "BOTTOMLEFT", 0, y)
            end
            out[#out + 1] = b
            previous = b
        end
        return out
    end
    local function Current()
        return UIx.Current()
    end
    local r1 = Row(26, {
        { "Done", 66, function()
            local run = Current()
            if run then
                local ok, why = UIx.DoneAction(run)
                UIx.message = not ok and why or nil
                UIx.RefreshPanel()
            end
        end },
        { "Pause", 66, function()
            local run = Current()
            if run then
                if run.state == "paused" or run.state == "interrupted" then
                    local ok, why = TC.Resume(run)
                    UIx.message = not ok and why or nil
                else
                    TC.Pause(run)
                end
                UIx.RefreshPanel()
            end
        end },
        { "Mark", 66, function() local run = Current(); if run then TC.Mark(run, "player mark"); UIx.RefreshPanel() end end },
        { "Shot", 66, function() local run = Current(); if run then TC.Screenshot(run); UIx.RefreshPanel() end end },
    })
    p.done, p.pause, p.mark, p.shot = r1[1], r1[2], r1[3], r1[4]
    local r2 = Row(0, {
        { "Save evidence (Reload UI)", 190, function()
            local ok, why = TC.SaveEvidence()
            UIx.message = not ok and why or nil
            UIx.RefreshPanel()
        end },
        { "Stop", 85, function()
            local run = Current()
            if run then
                TC.Abandon(run)
                UIx.RefreshPanel()
            end
        end },
    })
    p.save, p.stop = r2[1], r2[2]
    UIx.SaveTooltip(p.save)
    -- the questions after the last step
    p.answers = Row(26, {
        { "As expected", 92, function() UIx.AnswerCurrent("as expected") end },
        { "Not as expected", 112, function() UIx.AnswerCurrent("not as expected") end },
        { "Unsure", 70, function() UIx.AnswerCurrent("unsure") end },
    })
    p.finish = AF.Button(body, "Finish", 85, function()
        local run = Current()
        if run then
            TC.FinishRun(run)
            UIx.RefreshPanel()
        end
    end)
    p.finish:SetPoint("LEFT", p.save, "RIGHT", 3, 0)
    p:Hide()
    UIx.panel = p
    UIx.Place()
    return p
end

-- The run the panel follows: the running one, else the newest open one.
function UIx.Current()
    local active = TC.Active()
    if active then
        return active
    end
    local open = TC.OpenRuns()
    return open[#open]
end

function UIx.AnswerCurrent(answer)
    local run = UIx.Current()
    if not (run and TC.Observing(run)) then
        return
    end
    local test = TC.TestOf(run)
    local given = TC.Answers(run)
    for i = 1, #test.observations do
        if not given[i] then
            TC.Answer(run, i, answer)
            break
        end
    end
    UIx.RefreshPanel()
end

-- What the Done button does for the current step: a step that ends with a
-- reload is done only by the reload (Save evidence); any other step by
-- TC.StepDone, which says why not when it cannot (time still to pass).
function UIx.DoneLabel(run)
    local test = run and TC.TestOf(run)
    local step = test and test.steps[run.step]
    if step and step.reload == "expected" then
        return "Reload"
    elseif step and step.wait == "event" then
        return "It happened"
    end
    return "Done"
end

function UIx.DoneAction(run)
    local test = TC.TestOf(run)
    local step = test and test.steps[run.step]
    if step and step.reload == "expected" and run.state == "running" then
        return TC.SaveEvidence()
    end
    return TC.StepDone(run)
end

-- What the panel says now (also used by the tests): title, step text, rule
-- line, evidence line.
function UIx.PanelText(run)
    if not run then
        return "Test panel", "No open test run.", "", TC.SyncLabel(nil)
    end
    local test, defWhy = TC.TestOf(run)
    if not test then
        return run.test .. " (cannot continue)",
            "This run cannot resume safely: " .. tostring(defWhy) .. ". Press Stop and start the test again.",
            "", TC.SyncLabel(run.id)
    end
    local title = string.format("%s %s", test.id, test.title)
    if TC.DefinitionChanged(run) then
        title = title .. " (old version kept)"
    end
    local step = test.steps[run.step]
    local text, rule
    if TC.Observing(run) then
        local given = TC.Answers(run)
        local nextQ
        for i, q in ipairs(test.observations) do
            if not given[i] then
                nextQ = q
                break
            end
        end
        text = nextQ and ("Question: " .. nextQ) or "All steps done. Press Finish (the app checks the evidence;"
            .. " doing the steps never passes the test)."
        rule = "Reload allowed."
    else
        text = string.format("Step %d/%d: %s", run.step, #test.steps, step and step.text or "?")
        local rules = { expected = "A reload is part of this step.", allowed = "A reload is allowed.",
                        not_allowed = "Do not reload or log out during this step." }
        rule = (TC.STATE_LABEL[run.state] or run.state) .. ". " .. (step and rules[step.reload] or "")
        if run.cont then
            rule = "|cffffd100" .. tostring(run.why) .. ".|r The step continues once the reload, the character,"
                .. " the market and the standing prerequisites are checked (a confirmation goes on the Tests page)."
        elseif run.state == "paused" and (run.why or "") ~= "" then
            rule = "Paused: " .. tostring(run.why) .. "."
        elseif run.state == "interrupted" then
            rule = "|cffff9020Interrupted: " .. tostring(run.why) .. " (recorded as a deviation).|r Resume continues"
                .. " this step; the evidence keeps the interruption."
        elseif run.state == "waiting_event" then
            rule = "Waiting for an event. Capture is off while waiting; press It happened when you saw it"
                .. " (recorded as your statement)."
        elseif run.state == "waiting_maturity" then
            local why = TC.DoneBlocked(run, test)
            rule = "Waiting: time must pass (" .. (step and step.minHours or 0) .. " h, by the game's clock). "
                .. (why or "The time has passed: press Done.")
        elseif step and step.reload == "expected" and run.state == "running" then
            rule = "This step ends with a reload: press Reload (Save evidence). Done alone cannot finish it."
        end
        if TC.capture and TC.capture.run == run.id then
            rule = rule .. " Recording."
        end
    end
    local problems = {}
    if (run.dev or 0) > 0 then
        problems[#problems + 1] = string.format("%d deviation(s) from the procedure", run.dev)
    end
    if (run.overflow or 0) + (run.lost or 0) > 0 then
        problems[#problems + 1] = string.format("%d record(s) not kept", (run.overflow or 0) + (run.lost or 0))
    end
    if (run.cerr or 0) > 0 then
        problems[#problems + 1] = string.format("%d capture error(s)", run.cerr)
    end
    if (run.cov or "") ~= "" then
        problems[#problems + 1] = "cannot capture " .. run.cov
    end
    local warn = #problems > 0 and (" |cffff9020" .. table.concat(problems, "; ") .. ".|r") or ""
    return title, text, rule, "Evidence: " .. TC.SyncLabel(run.id) .. (TC.full and " |cffff6060Buffer full.|r" or "") .. warn
end

function UIx.RefreshPanel()
    local p = UIx.panel
    if not p then
        return
    end
    local run = UIx.Current()
    local s = PanelSettings()
    local title, text, rule, sync = UIx.PanelText(run)
    p.title:SetText(title)
    p.step:SetText(text)
    p.rule:SetText(UIx.message and ("|cffff6060" .. UIx.message .. "|r") or rule)
    p.sync:SetText(sync)
    p.collapse:SetText(s.collapsed and "+" or "-")
    p.detach:SetText(s.detached and "A" or "D")
    p:SetHeight(s.collapsed and UIx.STRIP or UIx.HEIGHT)
    p.body:SetShown(not s.collapsed)
    local observing = run and TC.Observing(run)
    local waiting = run and (run.state == "paused" or run.state == "interrupted")
    for _, b in ipairs({ p.done, p.pause, p.mark, p.shot }) do
        b:SetShown(not observing)
    end
    for _, b in ipairs(p.answers) do
        b:SetShown(observing and true or false)
    end
    p.finish:SetShown(observing and true or false)
    p.stop:SetShown(not observing)
    p.done:SetText(UIx.DoneLabel(run))
    p.done:SetEnabled(run ~= nil and not observing and run.state ~= "paused" and run.state ~= "interrupted")
    p.pause:SetText(waiting and "Resume" or "Pause")
    p.pause:SetEnabled(run ~= nil)
    p.mark:SetEnabled(run ~= nil)
    p.shot:SetEnabled(run ~= nil and Screenshot ~= nil)
    p.stop:SetEnabled(run ~= nil)
    local canSave, why = TC.ReloadCheck()
    p.save:SetEnabled(canSave)
    p.save.why = why
end

-- Shows the panel (force: also when the player closed it this session).
-- One line about the current run, for a host layout (report 31 §4.8):
-- F1 and F2 may draw it as an 18-unit line in their own frames and call
-- UIx.ShowPanel(true) when it is clicked. Returns text and a status kind
-- of ns.Style ("info" running, "pending" waiting or paused, "warning"
-- interrupted or with problems), or nil when there is no open run. The
-- panel itself stays TestUI's.
function UIx.StripLine()
    local run = UIx.Current()
    if not run then
        return nil
    end
    local title, _text, _rule, sync = UIx.PanelText(run)
    local test = TC.TestOf(run)
    local steps = test and #test.steps or 0
    local kind = "info"
    if run.state == "interrupted" or (run.dev or 0) > 0 or (run.cerr or 0) > 0
            or (run.overflow or 0) + (run.lost or 0) > 0 then
        kind = "warning"
    elseif run.state ~= "running" then
        kind = "pending"
    end
    local stepText = run.step > steps and "questions" or string.format("step %d/%d", run.step, steps)
    return string.format("Test %s, %s, %s. %s", title, stepText, TC.STATE_LABEL[run.state] or run.state,
        (sync or ""):gsub("|c%x%x%x%x%x%x%x%x", ""):gsub("|r", "")), kind
end

function UIx.ShowPanel(force)
    if force then
        UIx.hidden = false
    end
    local p = UIx.BuildPanel()
    UIx.Place()
    UIx.RefreshPanel()
    p:Show()
end

-- At load and whenever a run changes: the panel shows while a run is open.
function UIx.Update()
    TC.CheckExpiry()
    if #TC.OpenRuns() > 0 then
        if not UIx.hidden then
            UIx.ShowPanel(false)
        else
            UIx.RefreshPanel()
        end
    elseif UIx.panel then
        UIx.RefreshPanel()
    end
end

ns.On("TESTS_CHANGED", function() pcall(UIx.Update) end)
ns.On("AH_SHOW", function() if UIx.panel then UIx.Place() end end)
ns.On("AH_CLOSED", function() if UIx.panel then UIx.Place() end end)
