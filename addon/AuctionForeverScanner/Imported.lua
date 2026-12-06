-- Auction Forever Scanner: frees the data the desktop app already imported.
--
-- Addons cannot read files while the game runs, and the app never edits this
-- addon's SavedVariables file (only the game writes it). So the app writes
-- what it has stored as a tiny separate addon, AuctionForeverScanner_Imported
-- (folder in Interface\AddOns, see the README), that defines the global table
-- AuctionForeverScanner_Imported:
--   formatVersion = 1,
--   writtenAt = unix time,
--   prune = true,                    -- false: the app's Settings switched it off
--   scans = { "1767225600-Horde", ... },        -- scans stored with every auction
--   mails = { ["Character"] = { "mailKey", ... } }, -- mail results stored
-- This addon lists it as an optional dependency, so WoW loads it first, and
-- reads it once when it loads (login or /reload).
--
-- What is freed:
--   scans  the auction rows (auctionChunks) of imported scans; the summary
--          stays (rowsImported = true), as for the scans older than the
--          newest keepFullScans.
--   mails  an imported mail result keeps only what recognises its mail on the
--          next mailbox visit (mailKey, signature, receivedAt, character,
--          realm): without it the same mail would be recorded again under a
--          new key and counted twice. Once the mail cannot be in the mailbox
--          any more (auction mails last 30 days), the record is removed.
local _, ns = ...

local Imported = {}
ns.Imported = Imported

Imported.FORMAT_VERSION = 1
-- Auction house mails stay 30 days in the mailbox; one day of margin.
Imported.MAIL_KEEP_SECONDS = 31 * 86400
-- Fields an imported mail result keeps while its mail may still be in the mailbox.
local STUB_FIELDS = { "mailKey", "signature", "receivedAt", "character", "realm", "region" }

function Imported:Note()
    local note = AuctionForeverScanner_Imported
    if type(note) ~= "table" then
        return nil
    end
    return note
end

-- Frees what the app imported. Returns a table with the counts and a status:
-- "none" (no note from the app), "newer" (note from a newer app), "off"
-- (switched off in the app) or "done".
function Imported:Prune(db, now)
    local result = { status = "none", scans = 0, mailsTrimmed = 0, mailsRemoved = 0 }
    now = now or time()
    local note = self:Note()
    if note then
        result.writtenAt = note.writtenAt
        if (note.formatVersion or 0) > self.FORMAT_VERSION then
            result.status = "newer"
            note = nil
        elseif note.prune == false then
            result.status = "off"
            note = nil
        else
            result.status = "done"
        end
    end

    local trimmedNow = {}
    if note then
        local scanIds = {}
        for _, id in ipairs(type(note.scans) == "table" and note.scans or {}) do
            scanIds[tostring(id)] = true
        end
        for _, scan in ipairs(db.scans) do
            if scan.auctionChunks and scanIds[tostring(scan.id)] then
                scan.auctionChunks = nil
                scan.rowsImported = true
                result.scans = result.scans + 1
            end
        end

        local mailKeys = {}
        for character, keys in pairs(type(note.mails) == "table" and note.mails or {}) do
            local set = {}
            for _, key in ipairs(type(keys) == "table" and keys or {}) do
                set[key] = true
            end
            mailKeys[character] = set
        end
        for _, record in ipairs(db.mailResults) do
            local set = mailKeys[record.character]
            if not record.imported and set and set[record.mailKey] then
                local stub = { imported = true }
                for _, field in ipairs(STUB_FIELDS) do
                    stub[field] = record[field]
                end
                for key in pairs(record) do
                    record[key] = nil
                end
                for key, value in pairs(stub) do
                    record[key] = value
                end
                trimmedNow[record] = true
                result.mailsTrimmed = result.mailsTrimmed + 1
            end
        end
    end

    -- Imported records whose mail cannot be in the mailbox any more.
    local kept = {}
    for _, record in ipairs(db.mailResults) do
        if record.imported and (record.receivedAt or 0) < now - self.MAIL_KEEP_SECONDS then
            result.mailsRemoved = result.mailsRemoved + 1
            if trimmedNow[record] then
                -- Counted once: as removed.
                result.mailsTrimmed = result.mailsTrimmed - 1
            end
        else
            kept[#kept + 1] = record
        end
    end
    if result.mailsRemoved > 0 then
        db.mailResults = kept
    end
    return result
end

-- The chat line about it, printed when the addon loads.
function Imported:LoadText(result)
    if result.status == "none" then
        return "Nothing freed yet: the Auction Forever app has not told this addon what it imported (it does after reading this file; then type /reload)."
    elseif result.status == "newer" then
        return "|cffff4040The app's import note is newer than this addon: update Auction Forever Scanner.|r"
    elseif result.status == "off" then
        return "Freeing imported data is switched off in the app (Settings)."
    end
    local when = ns.FormatTime(result.writtenAt)
    if result.scans == 0 and result.mailsTrimmed == 0 and result.mailsRemoved == 0 then
        return string.format("Nothing new to free (the app's import note is from %s).", when)
    end
    return string.format("Freed what the app already imported (note from %s): the auctions of %d scans, %d mail results trimmed, %d removed.",
        when, result.scans, result.mailsTrimmed, result.mailsRemoved)
end
