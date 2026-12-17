-- Auction Forever Scanner: what the player sees, as data (10G.2-F3).
--
-- One function, Status:Model(), turns the scanner's state into the status
-- line of the window and of Price Broker's strip (AuctionForeverScanner_API
-- StripLine), so both always say the same thing. It only reads: it never
-- starts a scan or asks the server anything.
--
-- Wording is shared with Synchronization (delivery D) and documented in
-- docs/audit/37_10G2F3_SCANNER_UX.md §5.2.
local _, ns = ...

local Status = {}
ns.Status = Status

-- Scans the app can no longer list in its note (it lists the last 30 days).
local NOTE_DAYS = 30

-- Sync of one scan with the desktop app (as of the last reload).
Status.SYNC_LABEL = {
    memory = "In game memory - not saved yet",
    saved = "Saved - waiting for the app",
    imported = "Imported by the app",
    none = "Nothing to import",
    unknown = "Import status unknown",
    -- 10G.2-F3 P1-114: the retention limit dropped the rows before the app's
    -- note listed the scan; the app may never have read them.
    dropped = "Rows dropped before the app confirmed them",
}

local function Clock(timestamp)
    if not timestamp or timestamp == 0 then
        return "-"
    end
    return date("%H:%M", timestamp)
end
Status.Clock = Clock

-- "14:02" today, "12-15 14:02" another day (note ages can be days).
local function Stamp(timestamp, now)
    if not timestamp or timestamp == 0 then
        return "-"
    end
    if date("%Y-%m-%d", timestamp) == date("%Y-%m-%d", now or time()) then
        return date("%H:%M", timestamp)
    end
    return date("%m-%d %H:%M", timestamp)
end
Status.Stamp = Stamp

-- 389723 -> "389,723"
local function Number(value)
    local text = tostring(math.floor(value or 0))
    local formatted = text:reverse():gsub("(%d%d%d)", "%1,"):reverse()
    return (formatted:gsub("^,", ""))
end
Status.Number = Number

local function Minutes(seconds)
    return math.max(1, math.ceil((seconds or 0) / 60))
end

-- The ids the app's note lists, cached per note table.
local noteCache, noteIds
local function NoteIds(note)
    if note ~= noteCache then
        noteCache = note
        noteIds = {}
        for _, id in ipairs(type(note.scans) == "table" and note.scans or {}) do
            noteIds[tostring(id)] = true
        end
    end
    return noteIds
end

-- The app's note, or nil with the reason ("none" or "newer").
local function UsableNote()
    local note = ns.Imported and ns.Imported:Note()
    if not note then
        return nil, "none"
    end
    if (note.formatVersion or 0) > ns.Imported.FORMAT_VERSION then
        return nil, "newer"
    end
    return note
end

-- Sync state of a scan: memory, saved, imported, none or unknown, and the
-- time the app wrote its note (for imported). Exact scan id only: never a
-- guess from times.
function Status:Sync(scan, now)
    if not scan or scan.status ~= "complete" then
        return "none"
    end
    if ns.sessionScans[scan.id] then
        return "memory"
    end
    local note = UsableNote()
    if scan.rowsImported then
        return "imported", note and note.writtenAt
    end
    if not note then
        now = now or time()
        local recent = (scan.finishedAt or scan.startedAt or 0) >= now - NOTE_DAYS * 86400
        return (scan.rowsDropped and recent) and "dropped" or "unknown"
    end
    if NoteIds(note)[tostring(scan.id)] then
        return "imported", note.writtenAt
    end
    -- The note lists only scans of the last 30 days: older ones cannot be
    -- confirmed either way (with or without rows).
    now = now or time()
    if (scan.finishedAt or scan.startedAt or 0) < now - NOTE_DAYS * 86400 then
        return "unknown"
    end
    if scan.rowsDropped then
        return "dropped"
    end
    return "saved"
end

-- "Imported by the app (note 12-16 14:40, as of the last reload)" and so on.
-- An import is a past confirmation in the app's note, never a live view of
-- what the app is doing now.
function Status:SyncText(scan, now)
    local state, writtenAt = self:Sync(scan, now)
    local label = self.SYNC_LABEL[state]
    if state == "imported" and writtenAt then
        return label .. " (app note " .. Stamp(writtenAt, now) .. ", as of the last reload)", state
    elseif state == "saved" or state == "imported" or state == "dropped" then
        return label .. " (as of the last reload)", state
    end
    return label, state
end

-- What the game holds of a scan (the Scanner's own, local view).
function Status:Local(scan)
    if not scan then
        return "-"
    elseif scan.status ~= "complete" then
        return "summary only: the scan did not finish"
    elseif ns.sessionScans[scan.id] then
        return "in game memory, not saved yet"
    elseif scan.auctionChunks then
        return "saved on disk with every auction"
    elseif scan.rowsImported then
        return "summary only: rows freed after the app's import"
    elseif scan.rowsDropped then
        return "summary only: rows dropped by the limit of scans kept"
    end
    return "summary only"
end

-- Scans in the history whose rows were dropped before the app confirmed
-- them, newest first.
function Status:DroppedScans(now)
    local list = {}
    for _, scan in ipairs(ns.db and ns.db.scans or {}) do
        if self:Sync(scan, now) == "dropped" then
            list[#list + 1] = scan
        end
    end
    return list
end

-- Newest scan the app's note confirms it imported (nil when none).
function Status:LastImported(now)
    for _, scan in ipairs(ns.db and ns.db.scans or {}) do
        if self:Sync(scan, now) == "imported" then
            return scan
        end
    end
    return nil
end

-- Rows the game could not read and rows saved without item data.
function Status:Gaps(scan)
    if not scan or scan.status ~= "complete" then
        return 0, 0
    end
    return math.max(0, scan.holes or 0), math.max(0, scan.missingInfoCount or 0)
end

-- Newest scan with status complete (the one the app keeps using).
function Status:LastComplete()
    for _, scan in ipairs(ns.db and ns.db.scans or {}) do
        if scan.status == "complete" then
            return scan
        end
    end
    return nil
end

-- Result word for a scan in the history: kind (Style status) and text.
function Status:Result(scan)
    if scan.status == "complete" then
        local holes, missing = self:Gaps(scan)
        if holes > 0 or missing > 0 then
            return "warning", string.format("Gaps (%d + %d)", holes, missing)
        end
        return "ok", "Complete"
    elseif scan.status == "aborted" then
        if (scan.expected or 0) > 0 then
            return "error", string.format("Stopped %d %%", math.floor((scan.auctionCount or 0) * 100 / scan.expected))
        end
        return "error", "Stopped"
    elseif scan.status == "failed" then
        return "error", "Failed"
    elseif scan.status == "running" then
        return "pending", "Running"
    end
    return "unknown", tostring(scan.status or "?")
end

-- Scans and mail results recorded this session, not yet written to disk.
-- Only scans whose rows the game still holds count: rows dropped by the
-- retention limit are lost, not waiting (see ns.droppedUnconfirmed).
function Status:Unsaved()
    local scans = 0
    for _, scan in ipairs(ns.db and ns.db.scans or {}) do
        if ns.sessionScans[scan.id] and scan.auctionChunks then
            scans = scans + 1
        end
    end
    return scans, ns.unsentMail or 0
end

-- The scan action: label, enabled, tooltip.
local function ScanAction(label)
    if not ns.ahOpen then
        return { id = "scan", label = "Scan all auctions", enabled = false,
            tip = "Open the auction house to scan." }
    end
    local wait = ns.CooldownLeft()
    if wait > 0 then
        return { id = "scan", label = "Scan in " .. ns.FormatDuration(wait), enabled = false,
            tip = "The server sends one full scan per account about every 15 minutes (the addon's estimate). Type /afs scan force to ask anyway." }
    end
    return { id = "scan", label = label or "Scan all auctions", enabled = true,
        tip = "Downloads every auction of this house. Keep the auction house open until it finishes." }
end

local SEND_ACTION = { id = "send", label = "Send to the app", enabled = true,
    tip = "Reloads the interface: the game writes saved data to disk only then (or at logout), and the app imports it a few minutes later." }

-- What the app is known to have: only what its note confirms (P1-113).
-- "The newest scan the app confirmed importing is 14:02 (app note 14:40,
-- as of the last reload)." Never what the app is using now.
local function AppHas(now)
    local imported = Status:LastImported(now)
    if not imported then
        return "No scan listed here is confirmed imported by the app."
    end
    local _, writtenAt = Status:Sync(imported, now)
    return string.format("The newest scan the app confirmed importing is %s (%s).",
        Stamp(imported.finishedAt or imported.startedAt, now),
        writtenAt and ("app note " .. Stamp(writtenAt, now) .. ", as of the last reload") or "as of the last reload")
end
Status.AppHas = AppHas

-- " with gaps (12 unreadable, 30 without item data)" or "".
local function GapText(scan)
    local holes, missing = Status:Gaps(scan)
    if holes > 0 or missing > 0 then
        return string.format(" with gaps (%s unreadable, %s without item data)", Number(holes), Number(missing))
    end
    return ""
end

-- Last complete scan: the game's view and the app's view, apart; and the
-- newest imported scan when it is another one.
local function LastLine(now)
    local last = Status:LastComplete()
    if not last then
        return "No full scan saved yet. " .. AppHas(now)
    end
    local line = string.format("Last full scan %s%s, %s auctions. In game: %s. App: %s.",
        Stamp(last.finishedAt or last.startedAt, now), GapText(last), Number(last.auctionCount),
        Status:Local(last), (Status:SyncText(last, now)))
    if Status:Sync(last, now) ~= "imported" then
        line = line .. " " .. AppHas(now)
    end
    return line
end

-- The status line. Returns a table:
--   state    ready, cooldown, reuse, waiting, receiving, reading, finishing,
--            unsaved, gaps, stopped, failed, unavailable
--   kind     Style status kind (ok, info, pending, warning, error, unknown, disabled)
--   word     the state word ("Scanning 44 %")
--   text     the rest of the first line
--   detail   the second line (also the strip's tooltip)
--   progress 0..1 while the progress is known, else nil
--   action   main action { id = scan|send, label, enabled, tip } or nil
--   secondary another action or nil
local ModelCore

function Status:Model(now)
    now = now or time()
    local m = ModelCore(self, now)
    -- P1-114 (review B3): a scan whose rows were dropped before the app
    -- confirmed them is named on the status line's detail, by start time,
    -- until the app's note lists it (or it is older than the note's window).
    if m.state ~= "unavailable" and not ns.Scanner:IsBusy() then
        local dropped = self:DroppedScans(now)
        if #dropped > 0 then
            local more = #dropped > 1 and string.format(" (and %d older)", #dropped - 1) or ""
            m.detail = string.format("[!] The rows of the scan of %s%s were dropped before the app confirmed them. ",
                Stamp(dropped[1].startedAt, now), more) .. (m.detail or "")
        end
    end
    return m
end

ModelCore = function(self, now)
    local m = {}
    if not ns.db then
        m.state, m.kind, m.word, m.text = "unavailable", "unknown", "Not ready", "the addon has not loaded its data"
        m.detail = ""
        return m
    end

    -- 1. A scan is running.
    if ns.Scanner:IsBusy() then
        local p = ns.Scanner:Progress()
        local keepOpen = "Keep the auction house open: closing it now loses this scan."
        m.kind = "pending"
        if p.phase == "waiting" then
            local s = ns.db.settings
            m.state, m.word = "waiting", "Asking the server"
            m.text = string.format("%s waited, asked %d %s", ns.FormatDuration(p.waited), p.asks, p.asks == 1 and "time" or "times")
            m.detail = string.format("Asks again every %d s, gives up after %d min. %s",
                s.retrySeconds, math.floor(s.maxWaitSeconds / 60), keepOpen)
        elseif p.phase == "settling" then
            m.state, m.word = "receiving", "Receiving"
            m.text = Number(p.count) .. " auctions so far"
            m.detail = (p.reuse and "Saving the full scan another addon received. " or "")
                .. "Reading starts when the count stops changing. " .. keepOpen
        elseif p.phase == "reading" then
            m.state = "reading"
            m.word = string.format("Scanning %d %%", math.floor(p.fraction * 100))
            m.text = string.format("%s of %s auctions read", Number(p.read), Number(p.total))
            m.progress = p.fraction
            m.detail = (p.secondsLeft and ("About " .. ns.FormatDuration(p.secondsLeft) .. " left (estimate). ") or "") .. keepOpen
        else
            m.state, m.word = "finishing", "Finishing"
            m.text = string.format("loading item data for %s auctions", Number(p.missing))
            m.progress = 1
            m.detail = "Up to 20 s. Rows still without item data are saved and counted, not dropped. " .. keepOpen
        end
        return m
    end

    -- 2. This session's scan did not finish: it stays the main line until
    -- the next scan starts.
    local result = ns.lastResult
    if result and (result.status == "aborted" or result.status == "failed") then
        m.kind = "error"
        m.action = ScanAction(result.status == "failed" and "Try again" or "Scan again")
        local wait = ns.CooldownLeft()
        local nextText = wait > 0 and string.format(" The server already sent this account's scan: the next one in about %d min.", Minutes(wait)) or ""
        if result.status == "aborted" then
            m.state = "stopped"
            if (result.expected or 0) > 0 then
                m.word = string.format("Stopped at %d %%", math.floor((result.auctionCount or 0) * 100 / result.expected))
            else
                m.word = "Stopped"
            end
            m.text = "the auction house was closed"
            m.detail = "Nothing saved (" .. self.SYNC_LABEL.none .. "). " .. AppHas(now) .. nextText
        else
            m.state, m.word = "failed", "Failed"
            m.text = "no full scan from the server in " .. ns.FormatDuration((result.finishedAt or now) - (result.startedAt or now))
            m.detail = "Nothing saved. " .. AppHas(now)
                .. " Another character or addon probably used this account's scan; failed requests do not start the 15 minutes."
        end
        -- P1-114: an earlier scan still in game memory stays visible and
        -- its Send to the app stays one click away.
        local scans, mails = self:Unsaved()
        if scans > 0 or mails > 0 then
            m.detail = string.format("Still in game memory, not saved yet: %d %s and %d mail %s. ",
                scans, scans == 1 and "scan" or "scans", mails, mails == 1 and "result" or "results") .. m.detail
            m.secondary = SEND_ACTION
        end
        return m
    end

    -- 3. Something waits in game memory for a reload.
    local scans, mails = self:Unsaved()
    if scans > 0 or mails > 0 then
        m.kind = "warning"
        m.action = SEND_ACTION
        m.secondary = ScanAction()
        local mailText = mails > 0 and string.format("%d mail %s", mails, mails == 1 and "result" or "results") or nil
        local holes, missing = self:Gaps(result)
        if result and ns.sessionScans[result.id] and (holes > 0 or missing > 0) then
            m.state, m.word = "gaps", "Complete with gaps"
            m.text = string.format("%s of %s read", Number(result.auctionCount), Number(result.expected))
            m.detail = string.format("%s unreadable, %s saved without item data. Saved as it is: the app sees the counts, nothing is filled in. %s.",
                Number(holes), Number(missing), self.SYNC_LABEL.memory)
        else
            m.state, m.word = "unsaved", "Not sent"
            if result and ns.sessionScans[result.id] then
                m.text = string.format("full scan %s complete, %s auctions", Clock(result.finishedAt), Number(result.auctionCount))
                    .. (mailText and (", and " .. mailText) or "")
            else
                local what = {}
                if scans > 0 then
                    what[#what + 1] = string.format("%d %s", scans, scans == 1 and "scan" or "scans")
                end
                what[#what + 1] = mailText
                m.text = table.concat(what, " and ") .. " in game memory"
            end
            m.detail = self.SYNC_LABEL.memory .. ". The game writes it to disk only at a reload, logout or exit; the app sees it then."
        end
        return m
    end

    -- 4. Another addon's full scan can be saved without a new request.
    local reuseAt = ns.Scanner:ReusableData()
    if reuseAt then
        m.state, m.kind, m.word = "reuse", "info", "Save it"
        m.text = string.format("another addon received a full scan of %s auctions at %s",
            Number(ns.Scanner.replicateCount), Clock(reuseAt))
        m.detail = string.format("It can be saved without asking the server for %s more, while the auction house stays open.",
            ns.FormatDuration(ns.db.settings.reuseSeconds - (now - reuseAt)))
        m.action = { id = "scan", label = "Save this scan", enabled = true,
            tip = "Saves the full scan already received; no new request to the server." }
        return m
    end

    -- 5. The server's limit (estimated).
    local wait = ns.CooldownLeft()
    if wait > 0 then
        m.state, m.kind, m.word = "cooldown", "pending", "Wait"
        m.text = string.format("next full scan in about %d min (%s)", Minutes(wait), Clock(now + wait))
        m.detail = string.format("Full scan data seen %s, received by %s. One full scan per account about every 15 min, shared with your other characters and addons. %s",
            Clock(ns.db.lastReplicateAt), ns.db.lastReplicateBy == "other" and "another addon" or "this addon", LastLine(now))
        m.action = ScanAction()
        return m
    end

    -- 6. Ready.
    m.state, m.kind, m.word = "ready", "ok", "Ready"
    m.text = ns.ahOpen and "a full scan is available now" or "open the auction house to scan"
    m.detail = LastLine(now)
    m.action = ScanAction()
    return m
end

-- Runs an action of the model: "scan" or "send". Returns ok, message.
function Status:Run(id, trigger)
    if id == "scan" then
        local ok = ns.Scanner:Start(false, trigger or "a click on the Scanner's scan button")
        return ok and true or false, (not ok) and ns.Scanner.message or nil
    elseif id == "send" then
        return ns.SendToApp()
    end
    return false, "Unknown action."
end

-- Problems worth a line in Diagnostics: { severity, text, action, checkedAt }.
function Status:Issues(now)
    now = now or time()
    local issues = {}
    local function add(severity, text, action)
        issues[#issues + 1] = { severity = severity, text = text, action = action, checkedAt = now }
    end
    if not ns.db then
        add("error", "The Scanner has not loaded its data.", "reload")
        return issues
    end
    if ns.loadFailed then
        add("error", "The game could not load the saved scans at login; they are lost. Scan again and reload.", "scan")
    end
    local result = ns.lastResult
    if result and (result.status == "aborted" or result.status == "failed") then
        local _, word = self:Result(result)
        add("error", string.format("Last scan (%s): %s. Nothing saved. %s", Clock(result.startedAt), word,
            AppHas(now)), "scan")
    end
    for _, lost in ipairs(ns.droppedUnconfirmed) do
        add("error", string.format("The rows of scan %s were dropped %s before the app confirmed importing them (limit of scans kept with every auction).",
            tostring(lost.id), lost.neverSaved and "without ever being written to disk" or "in game"), nil)
    end
    local droppedInHistory = 0
    for _, scan in ipairs(ns.db.scans) do
        if self:Sync(scan, now) == "dropped" then
            droppedInHistory = droppedInHistory + 1
        end
    end
    if droppedInHistory > #ns.droppedUnconfirmed then
        add("warning", string.format("%d scans in the history lost their rows before the app's note listed them; the app may not have them.",
            droppedInHistory), nil)
    end
    local scans, mails = self:Unsaved()
    if scans > 0 or mails > 0 then
        add("warning", string.format("%d scans and %d mail results are in game memory, not yet on disk.", scans, mails), "send")
    end
    local last = self:LastComplete()
    if last then
        local holes, missing = self:Gaps(last)
        if holes > 0 or missing > 0 then
            add("warning", string.format("Last full scan (%s) has gaps: %d unreadable, %d without item data.",
                Clock(last.finishedAt), holes, missing), nil)
        end
        local state = self:Sync(last, now)
        if state == "unknown" then
            local _, why = UsableNote()
            add("info", why == "newer" and "The app's import note is newer than this addon: update Auction Forever Scanner."
                or "Import status unknown: no note from the app yet (it writes one after its next import; then reload).", nil)
        end
    else
        add("info", "No full scan saved yet.", "scan")
    end
    local house, source = ns.DetectHouse()
    if source == "manual" then
        add("info", "The auction house is set by you to " .. house .. ", not Auto: every scan is labelled with it.", nil)
    end
    return issues
end

-- Settings shown in Settings (delivery E) through the API.
local HOUSES = { "auto", "Alliance", "Horde", "Blackwater" }
local SETTINGS = {
    { key = "houseOverride", label = "Auction house", editable = true, choices = HOUSES,
        help = "Auto finds the house from the auctioneer you talk to. A fixed house labels every scan with it." },
    { key = "keepFullScans", label = "Scans kept with every auction", editable = true, min = 1, max = 3,
        help = "Older scans keep only their summary. At most 3: more can make the saved file too big for the game to load." },
    { key = "cooldownSeconds", label = "Server limit (estimate), seconds", editable = false,
        help = "One full scan per account about every 15 minutes; the server decides." },
    { key = "retrySeconds", label = "Ask the server again every, seconds", editable = false },
    { key = "maxWaitSeconds", label = "Give up after, seconds", editable = false },
    { key = "reuseSeconds", label = "Save another addon's scan within, seconds", editable = false },
    { key = "keepHistory", label = "Scans listed in the history", editable = false },
}

function Status:GetSettings()
    local list = {}
    for _, def in ipairs(SETTINGS) do
        local entry = {}
        for k, v in pairs(def) do
            entry[k] = v
        end
        entry.value = ns.db and ns.db.settings[def.key]
        entry.default = ns.DEFAULTS[def.key]
        list[#list + 1] = entry
    end
    return list
end

function Status:SetSetting(key, value)
    if not ns.db then
        return false, "The Scanner has not loaded its data."
    end
    for _, def in ipairs(SETTINGS) do
        if def.key == key then
            if not def.editable then
                return false, "This value is shown only."
            end
            if def.choices then
                local wanted = tostring(value or ""):lower()
                if wanted == "neutral" then
                    wanted = "blackwater"
                end
                for _, choice in ipairs(def.choices) do
                    if choice:lower() == wanted then
                        ns.db.settings[key] = choice
                        if ns.UI then
                            ns.UI:Refresh()
                        end
                        return true
                    end
                end
                return false, "Not a choice: Auto, Alliance, Horde or Neutral (Blackwater)."
            end
            local number = tonumber(value)
            if not number or number ~= math.floor(number) or number < def.min or number > def.max then
                return false, string.format("Must be a whole number from %d to %d.", def.min, def.max)
            end
            -- P1-114: a lower limit must not silently drop rows the app has
            -- not confirmed. The next scan keeps number - 1 older full scans.
            if key == "keepFullScans" and number < (ns.db.settings.keepFullScans or number) then
                local full, atRisk = 0, 0
                for _, scan in ipairs(ns.db.scans) do
                    if scan.auctionChunks then
                        full = full + 1
                        if full >= number and self:Sync(scan) ~= "imported" then
                            atRisk = atRisk + 1
                        end
                    end
                end
                if atRisk > 0 then
                    return false, string.format("%d %s with every auction %s not confirmed imported by the app yet; a lower limit would drop %s rows at the next scan. Send to the app, let it import, reload, then lower it.",
                        atRisk, atRisk == 1 and "scan" or "scans", atRisk == 1 and "is" or "are", atRisk == 1 and "its" or "their")
                end
            end
            ns.db.settings[key] = number
            if ns.UI then
                ns.UI:Refresh()
            end
            return true
        end
    end
    return false, "Unknown setting."
end
