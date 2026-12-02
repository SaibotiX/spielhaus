-- rooms/koreader/app/bridge/2-spielhaus-lend.lua — what KOReader shows, told to the room, and a
-- book opened at the room's word.
--
-- The room lends its reader: a page of the same door (the World room's reading game) shows the
-- room's page in a frame and has to know what is being read there. This file is a KOReader user
-- patch like 2-spielhaus-bridge.lua, which runs first and carries the screen and the input; this
-- one takes two more lines from the room and answers the first with a message of its own. It
-- changes nothing in KOReader: it only asks the open document, and opens a file the way
-- KOReader's own file browser does. Without the bridge it does nothing.
--
-- From the room, one line each:
--   p <id> <hex from> <hex far> <1|0>   what do you show? `from` and `far` are positions in the
--                                       open book (XPointers, as hex digits; may be empty), the
--                                       last word asks for the text too
--   o <hex path>                        open this file (it is open already: nothing happens)
-- To the room, the message "P": one line of words, a line feed, then text.
--   <id> <kind> <page> <pages> <lost> <cut> <hex file> <hex start> <hex end>
--   kind    n: no book is open; o: a book without text positions (a PDF, a comic);
--           b: a book; w: KOReader could not say (it is opening a book)
--   start   where the page shown begins
--   end     the further of `far` and the end of the page shown, never before `from`
--   lost    1 when `from` is no place in this book: the page's start then stands in for it
--   text    the book's text from `from` (or the page's start) to `end`, when asked for; of a
--           very long stretch only the end (cut is 1 then)
--
-- What this relies on in KOReader (checked against v2026.07.2-320, the room's pin): ReaderUI
-- .instance with .document, .rolling and .view.view_mode, ReaderUI:showReader(file), and of a
-- crengine document getXPointer, getCurrentPage, getPageCount, getVisiblePageCount,
-- getPageXPointer, getTextFromPositions, getTextFromXPointers, compareXPointers and
-- isXPointerInDocument. A KOReader that changes one of these needs this file changed with the
-- pin.

local bridge = package.loaded["spielhaus/bridge"]
if not bridge then return end

local Device = require("device")
local logger = require("logger")
local Screen = Device.screen

local TEXT_MAX = 360000                       -- bytes of text in one answer

local function hex(text)
    return (text:gsub(".", function(c) return string.format("%02x", c:byte()) end))
end

local function answer(id, kind, page, pages, lost, cut, file, first, last, text)
    local body = table.concat({ id, kind, page, pages, lost and 1 or 0, cut and 1 or 0,
                                hex(file), hex(first), hex(last) }, " ") .. "\n" .. text
    bridge.send("P", body, #body)
end

-- Where what is shown begins and ends: one page, two pages side by side, or, in a book that is
-- scrolled, the screen. A page ends where the next one begins; the last page and a scrolled
-- screen end with the last text on the screen.
local function shown(ui, doc)
    local first = doc:getXPointer()
    local page, pages = doc:getCurrentPage(), doc:getPageCount()
    local side = doc.getVisiblePageCount and doc:getVisiblePageCount() or 1
    local last
    if ui.view and ui.view.view_mode == "page" and page + side <= pages then
        last = doc:getPageXPointer(page + side)
    else
        local seen = doc:getTextFromPositions({ x = 0, y = 0 },
            { x = Screen:getWidth(), y = Screen:getHeight() }, true)
        last = seen and seen.pos1
    end
    return first, last or first, page, pages
end

local function report(id, from, far, with_text)
    local ui = require("apps/reader/readerui").instance
    local doc = ui and ui.document
    if not doc then return answer(id, "n", 0, 0, false, false, "", "", "", "") end
    if not ui.rolling then return answer(id, "o", 0, 0, false, false, doc.file or "", "", "", "") end
    local first, last, page, pages = shown(ui, doc)
    local lost = false
    if from == "" then
        from = first
    elseif not doc:isXPointerInDocument(from) then
        from, far, lost = first, "", true
    end
    if far ~= "" and doc:isXPointerInDocument(far) and doc:compareXPointers(last, far) == 1 then
        last = far                            -- a page further on was reached before
    end
    if doc:compareXPointers(from, last) ~= 1 then last = from end
    local text, cut = "", false
    if with_text and last ~= from then
        text = doc:getTextFromXPointers(from, last) or ""
        if #text > TEXT_MAX then              -- keep the end, from the start of a character
            text = text:sub(#text - TEXT_MAX + 1)
            text = text:sub(text:find("[%z\1-\127\194-\244]") or 1)
            cut = true
        end
    end
    answer(id, "b", page, pages, lost, cut, doc.file or "", first, last, text)
end

bridge.lines.p = function(rest)
    local id, from, far, with_text = rest:match("^(%d+) (%x*) (%x*) ([01])$")
    if not id then return end
    local ok, err = pcall(report, id, bridge.unhex(from), bridge.unhex(far), with_text == "1")
    if not ok then
        logger.warn("spielhaus lend: what is shown could not be told:", err)
        answer(id, "w", 0, 0, false, false, "", "", "", "")
    end
end

bridge.lines.o = function(rest)
    if not rest:match("^%x+$") then return end
    local path = bridge.unhex(rest)
    -- not from inside the wait for input: KOReader opens the book on its loop's next turn
    require("ui/uimanager"):nextTick(function()
        local ReaderUI = require("apps/reader/readerui")
        local ui = ReaderUI.instance
        if ui and ui.document and ui.document.file == path then return end
        ReaderUI:showReader(path)
    end)
    bridge.wake()
end
