-- rooms/koreader/app/bridge/2-spielhaus-bridge.lua — the bridge between KOReader and the KOReader room.
--
-- In the room KOReader runs without a window (SDL's "offscreen" driver), so nobody could see or
-- touch it. This file is a KOReader user patch: the room's program copies it into KOReader's
-- patches folder before every start, and KOReader runs it once, after its screen and its input
-- are set up and before the first page is drawn. It does three things:
--
--   1. The screen. Every time KOReader refreshes a part of its screen, the pixels of that part
--      are written to the room's program, which keeps a copy and sends it on to the page.
--   2. The input. While KOReader waits for input it waits on the same connection, and what the
--      page sent (touches, keys, typed text, the wheel, a new screen size) is turned into the
--      very events KOReader's own SDL code makes from a mouse and a keyboard.
--   3. The room's defaults, each only where nothing was chosen in KOReader yet: reading
--      positions are kept in KOReader's own folder (the library is mounted read-only),
--      KOReader starts in the book that was open last, and fonts and plugins that were handed
--      in are found. Always: the Yomu menu sits in the Search menu, where the build of the
--      Yomu plugin's project (reader-for-japanese) puts it, lists show no shortcut letters
--      over their rows, and KOReader is told whether the page in use has a keyboard (with one
--      it behaves as on a desktop: Enter confirms what was typed; without one it shows its own
--      keyboard on the screen, as on a reading device).
--      In a room without a way out, KOReader is told that it is offline.
--
-- The connection is one end of a socket pair which the room's program made and handed down;
-- its number is in SPIELHAUS_BRIDGE_FD. Nothing listens anywhere, so no other program can take
-- part. Without that variable this patch does nothing.
--
-- To the room, one message after another: 8 bytes (the kind, three zero bytes, the size of what
-- follows as a 32 bit number), then that many bytes.
--   "H"  text: the bridge's version, a blank, KOReader's version
--   "F"  16 bytes (x, y, w, h of the part, w and h of the whole screen, each 16 bit; the
--        rotation; the format, always 3; two zero bytes), then w * h * 3 bytes: RGB, row by row,
--        as they lie in the screen's memory (a turned screen arrives turned: see "rotation")
--   "T"  one byte: 1 while a text field takes typed text, else 0
-- From the room, one line each:
--   d|m|u <slot> <x> <y> <ms>   a finger or the mouse goes down, moves, goes up (pixels of the
--                               screen's memory; ms is the page's clock)
--   k <1|0> <code>              a key goes down or up (SDL's key code)
--   t <hex>                     typed text, UTF-8 as hex digits
--   w <dx> <dy>                 the wheel, in notches
--   s <w> <h>                   the screen shall have this size
--   i <1|0>                     the page in use is touched and has no keyboard (1), or has one (0)
--   f                           send the whole screen again
--   q                           close KOReader as the window's close button would
-- A line that begins with another letter belongs to a patch that runs after this one and took
-- the letter (2-spielhaus-lend.lua: what is being read). Such a patch finds what it shares with
-- this one in package.loaded["spielhaus/bridge"]: send(kind, data, size) for a message to the
-- room, lines (letter -> what takes the rest of the line), unhex, and wake(), which lets
-- KOReader run what the patch has just scheduled instead of waiting on for input.
--
-- What this relies on in KOReader (checked against v2026.07.2-320, the room's pin): ffi/SDL3
-- (S.screen, S.SDL), Screen:_render(bb, x, y, w, h) as the one place a refresh reaches the
-- window, Device.input.input.waitForEvent(sec, usec) and the event tables it answers with, and
-- the constants of ffi/posix_h and ffi/linux_input_h. A KOReader that changes one of these
-- needs this file changed together with the pin.

local fd = tonumber(os.getenv("SPIELHAUS_BRIDGE_FD") or "")
if not fd then return end                    -- not started by the room: nothing to do

local ffi = require("ffi")
local C = ffi.C
require("ffi/posix_h")
require("ffi/linux_input_h")
local BB = require("ffi/blitbuffer")
local SDL = require("ffi/SDL3")
local Device = require("device")
local logger = require("logger")

local VERSION = 1
local Screen = Device.screen
local backend = Device.input and Device.input.input
if not (Device:isSDL() and Screen and Screen._render and backend and backend.waitForEvent) then
    logger.warn("spielhaus bridge: this is not the SDL build the bridge knows; nothing was done")
    return
end

-- KOReader's SDL declarations leave this one out; a second, equal declaration would do no harm.
pcall(ffi.cdef, "bool SDL_SetWindowSize(SDL_Window *, int, int);")
ffi.cdef[[
typedef struct { uint8_t kind; uint8_t zero[3]; uint32_t size; } spielhaus_head;
typedef struct { uint16_t x, y, w, h, sw, sh; uint8_t rotation, format; uint8_t zero[2]; } spielhaus_part;
]]

local MSG_DONTWAIT, MSG_NOSIGNAL = 0x40, 0x4000      -- Linux
local KEY_ALT, KEY_F4 = 1073742050, 1073741885       -- SDL's codes, as ffi/SDL3.lua uses them
local alive = true                                    -- false once the room's end is gone
local more_lines = {}                                 -- letter -> a later patch that takes such lines
local woken = false                                   -- a later patch scheduled something

-- The programs KOReader starts (the dictionary lookup, a shell) must not get the connection.
C.fcntl(fd, C.F_SETFD, ffi.cast("int", C.FD_CLOEXEC))

---------------------------------------------------------------------------------------------
-- to the room
---------------------------------------------------------------------------------------------
local head = ffi.new("spielhaus_head[1]")       -- arrays of one: they pass as addresses
local part = ffi.new("spielhaus_part[1]")
local byte_p = ffi.typeof("const uint8_t *")

local function send_all(data, size)
    local p, done = ffi.cast(byte_p, data), 0
    while alive and done < size do
        local n = tonumber(C.send(fd, p + done, size - done, MSG_NOSIGNAL))
        if n > 0 then
            done = done + n
        else
            local e = ffi.errno()
            if e ~= C.EINTR and e ~= C.EAGAIN then alive = false end
        end
    end
    return alive
end

local function send_message(kind, a, a_size, b, b_size)
    if not alive then return end
    head[0].kind = string.byte(kind)
    head[0].size = a_size + (b_size or 0)
    if send_all(head, 8) and send_all(a, a_size) and b then send_all(b, b_size) end
end

local rows, rows_size = nil, 0
local warned = false

-- One refreshed part of the screen. bb is the screen's buffer, x, y, w, h the part as KOReader
-- counts (turned with the screen); what is sent is the part as it lies in memory.
local function send_part(bb, x, y, w, h)
    if not alive then return end
    if bb:getType() ~= BB.TYPE_BBRGB32 then
        if not warned then logger.warn("spielhaus bridge: the screen is not 32 bit RGB; nothing is shown") end
        warned = true
        return
    end
    local px, py, pw, ph = bb:getPhysicalRect(x, y, w, h)
    if pw <= 0 or ph <= 0 then return end
    local size = pw * ph * 3
    if size > rows_size then
        rows, rows_size = ffi.new("uint8_t[?]", size), size
    end
    local stride = bb.stride
    local from = ffi.cast(byte_p, bb.data) + stride * py + 4 * px
    local o = 0
    for row = 0, ph - 1 do
        local s = from + stride * row
        for i = 0, pw - 1 do
            local k = 4 * i
            rows[o], rows[o + 1], rows[o + 2] = s[k], s[k + 1], s[k + 2]
            o = o + 3
        end
    end
    local p = part[0]
    p.x, p.y, p.w, p.h = px, py, pw, ph
    p.sw, p.sh = bb.w, bb.h
    p.rotation, p.format = bb:getRotation(), 3
    send_message("F", part, 16, rows, size)
end

-- Instead of the SDL window, which nobody sees.
Screen._render = function(_, bb, x, y, w, h)
    send_part(bb, x, y, w, h)
end

local function send_whole()
    Screen:refreshFull(0, 0, Screen:getWidth(), Screen:getHeight())
end

-- Whether a text field takes typed text: SDL sends text only then, and so does the bridge.
local typing = false
local one = ffi.new("uint8_t[1]")
local function set_typing(on)
    if typing == on then return end
    typing = on
    one[0] = on and 1 or 0
    send_message("T", one, 1)
end
local start_text, stop_text = Device.startTextInput, Device.stopTextInput
Device.startTextInput = function(...)
    set_typing(true)
    return start_text(...)
end
Device.stopTextInput = function(...)
    set_typing(false)
    return stop_text(...)
end

---------------------------------------------------------------------------------------------
-- from the room
---------------------------------------------------------------------------------------------
local queue                                   -- the events of one answer of waitForEvent
local clock = ffi.new("struct timespec")
local shift, last_us = nil, 0                 -- the page's clock against KOReader's

local function now_us()
    C.clock_gettime(C.CLOCK_MONOTONIC, clock)
    return tonumber(clock.tv_sec) * 1000000 + math.floor(tonumber(clock.tv_nsec) / 1000)
end

-- The time of an event on KOReader's clock. With the page's time (ms) the gaps between the
-- events of one gesture stay as they were on the page, even when several arrive at once; an
-- event is never later than now and never earlier than the one before it.
local function stamp(ms)
    local now = now_us()
    local t = now
    if ms then
        local page = ms * 1000
        if shift then t = page + shift end
        if not shift or t > now or t < now - 300000 then
            shift, t = now - page, now
        end
    end
    if t < last_us then t = last_us end
    last_us = t
    return { sec = math.floor(t / 1000000), usec = t % 1000000 }
end

local function emit(kind, code, value, time)
    queue[#queue + 1] = { type = kind, code = code, value = value, time = time }
end

-- A contact as the Linux multi-touch protocol tells it (what ffi/SDL3.lua makes of a mouse).
local function touch(what, slot, x, y, ms)
    local time = stamp(ms)
    emit(C.EV_ABS, C.ABS_MT_SLOT, slot, time)
    if what == "d" then
        emit(C.EV_ABS, C.ABS_MT_TRACKING_ID, slot, time)
    elseif what == "u" then
        emit(C.EV_ABS, C.ABS_MT_TRACKING_ID, -1, time)
    end
    emit(C.EV_ABS, C.ABS_MT_POSITION_X, x, time)
    emit(C.EV_ABS, C.ABS_MT_POSITION_Y, y, time)
    emit(C.EV_SYN, C.SYN_REPORT, 0, time)
end

-- Whether the page in use has a keyboard. KOReader asks Device:hasKeyboard() whenever it
-- decides to show its own keyboard on the screen or a list's shortcut keys.
local touched = false
Device.hasKeyboard = function() return not touched end

local wanted_w, wanted_h                      -- a size that was asked for and is not there yet

local function resize(w, h)
    if w == SDL.win_w and h == SDL.win_h then return end
    wanted_w, wanted_h = w, h
    SDL.SDL.SDL_SetWindowSize(SDL.screen, w, h)
    SDL.SDL.SDL_SyncWindow(SDL.screen)
end

local function unhex(text)
    return (text:gsub("%x%x", function(pair) return string.char(tonumber(pair, 16)) end))
end

local function take(line)
    local what, rest = line:sub(1, 1), line:sub(3)
    if what == "d" or what == "m" or what == "u" then
        local slot, x, y, ms = rest:match("^(%d+) (%-?%d+) (%-?%d+) (%d+)$")
        if slot then touch(what, tonumber(slot), tonumber(x), tonumber(y), tonumber(ms)) end
    elseif what == "k" then
        local down, code = rest:match("^([01]) (%d+)$")
        if code then emit(C.EV_KEY, tonumber(code), tonumber(down), stamp()) end
    elseif what == "t" then
        if typing and rest:match("^%x+$") then
            emit(C.EV_SDL, SDL.SDL.SDL_EVENT_TEXT_INPUT, unhex(rest), stamp())
        end
    elseif what == "w" then
        local dx, dy = rest:match("^(%-?%d+) (%-?%d+)$")
        if dx then
            emit(C.EV_SDL, SDL.SDL.SDL_EVENT_MOUSE_WHEEL,
                 { integer_x = tonumber(dx), integer_y = tonumber(dy) }, stamp())
        end
    elseif what == "s" then
        local w, h = rest:match("^(%d+) (%d+)$")
        if w then resize(tonumber(w), tonumber(h)) end
    elseif what == "i" then
        if rest == "1" or rest == "0" then touched = rest == "1" end
    elseif what == "f" then
        send_whole()
    elseif what == "q" then
        local time = stamp()                  -- Alt and F4, what SDL's quit event becomes
        emit(C.EV_KEY, KEY_ALT, 1, time)
        emit(C.EV_KEY, KEY_F4, 1, time)
    elseif more_lines[what] then
        more_lines[what](rest)
    end
end

local inbox = ffi.new("char[?]", 8192)
local carry = ""

-- Everything the room has sent by now, turned into events; never waits. Answers the events,
-- or nil when there are none.
local function drain()
    while alive do
        local n = tonumber(C.recv(fd, inbox, 8192, MSG_DONTWAIT))
        if n > 0 then
            carry = carry .. ffi.string(inbox, n)
            if n < 8192 then break end
        elseif n == 0 then
            alive = false                     -- the room closed its end
        else
            local e = ffi.errno()
            if e ~= C.EINTR then
                if e ~= C.EAGAIN then alive = false end
                break
            end
        end
    end
    if carry == "" then return nil end
    queue = {}
    local from = 1
    while true do
        local to = carry:find("\n", from, true)
        if not to then break end
        local ok, err = pcall(take, carry:sub(from, to - 1))
        if not ok then logger.warn("spielhaus bridge: a line was not understood:", err) end
        from = to + 1
    end
    carry = carry:sub(from)
    if #queue > 0 then return queue end
    return nil
end

local sdl_wait = backend.waitForEvent
local watch = ffi.new("struct pollfd[1]")
watch[0].fd, watch[0].events = fd, C.POLLIN
local SLICE = 500                             -- ms: how long SDL goes without a look at most

-- KOReader's wait for input. Answers as ffi/SDL3.lua does: true and a list of events; false and
-- ETIME when the whole time passed (never earlier: KOReader then takes a gesture's timer as
-- run out); false and EINTR to be asked again.
backend.waitForEvent = function(sec, usec)
    local events = drain()
    if events then return true, events end
    if woken then                             -- no event, but KOReader's loop shall run once
        woken = false
        return true, {}
    end
    -- SDL's own events, without waiting: the new size after a resize, the quit after SIGTERM
    while true do
        local ok, ev = sdl_wait(0, 0)
        if ok then
            wanted_w = nil
            return true, ev
        end
        if ev == C.ETIME then break end
    end
    if wanted_w then                          -- this SDL told nothing about the new size: tell it here
        queue = {}
        emit(C.EV_SDL, SDL.SDL.SDL_EVENT_WINDOW_RESIZED, { data1 = wanted_w, data2 = wanted_h }, stamp())
        wanted_w = nil
        return true, queue
    end
    if not alive then                         -- the room is gone: wait as SDL alone would
        if not sec or sec >= 1 then sec, usec = 1, 0 end
        return sdl_wait(sec, usec)
    end
    local whole = sec and math.ceil((sec * 1000000 + usec) / 1000) or -1
    local wait = (whole < 0 or whole > SLICE) and SLICE or whole
    local n = C.poll(watch, 1, wait)
    if n > 0 then
        events = drain()
        if events then return true, events end
        return false, C.EINTR
    end
    if n == 0 and wait == whole then return false, C.ETIME end
    return false, C.EINTR
end

---------------------------------------------------------------------------------------------
-- the room's defaults
---------------------------------------------------------------------------------------------
local function default(name, value)           -- only where nothing was chosen yet
    if G_reader_settings:hasNot(name) then G_reader_settings:saveSetting(name, value) end
end
default("document_metadata_folder", "dir")    -- the library is read-only: nothing is written beside a book
default("start_with", "last")                 -- the room closes KOReader when nobody looks: it comes back in the book
if os.getenv("XDG_DATA_HOME") then default("system_fonts", true) end   -- the fonts that were handed in

-- The plugins that were handed in, beside the ones in KOReader's own folder.
local handed = os.getenv("SPIELHAUS_PLUGINS")
if handed and handed ~= "" then
    local paths = G_reader_settings:readSetting("extra_plugin_paths")
    if type(paths) == "string" then paths = { paths } end
    if type(paths) ~= "table" then paths = { require("datastorage"):getDataDir() .. "/plugins" } end
    local there = false
    for _, path in ipairs(paths) do
        if path == handed then there = true end
    end
    if not there then
        table.insert(paths, handed)
        G_reader_settings:saveSetting("extra_plugin_paths", paths)
    end
end

-- The Yomu menu at the top of the Search menu, where patches/reader_menu_order.patch of the
-- Yomu plugin's project (reader-for-japanese) puts it in that project's own build. Without the
-- plugin the line does nothing.
pcall(function()
    local search = require("ui/elements/reader_menu_order").search
    local at = 1
    for i, id in ipairs(search) do
        if id == "yomu" then return end
        if at == 1 and id:match("^%-+$") then at = i + 1 end
    end
    table.insert(search, at, "yomu")
end)

-- Lists show no shortcut letters over their rows: with a keyboard KOReader draws a boxed
-- letter over the start of every row (a file's cover, a folder's name), which no reading
-- device does. The rows are clicked or touched here.
pcall(function() require("ui/widget/menu").is_enable_shortcut = false end)

-- A room without a way out: KOReader counts as offline, so nothing tries to reach the internet
-- (a plugin that translates, an online lookup), and whatever asks for the network is told why not.
if os.getenv("SPIELHAUS_OFFLINE") == "1" then
    local ok, NetworkMgr = pcall(require, "ui/network/manager")
    if ok then
        local function no() return false end
        NetworkMgr.isWifiOn, NetworkMgr.isConnected, NetworkMgr.isOnline = no, no, no
        NetworkMgr.goOnlineToRun = no
        NetworkMgr.beforeWifiAction = function()
            local UIManager = require("ui/uimanager")
            local InfoMessage = require("ui/widget/infomessage")
            UIManager:show(InfoMessage:new{
                text = "This room has no way out to the internet.",   -- not translated: the room's own words
                timeout = 3,
            })
        end
    end
end

-- What a later patch shares with this one (see the first comment).
package.loaded["spielhaus/bridge"] = {
    send = send_message, lines = more_lines, unhex = unhex,
    wake = function() woken = true end,
}

local hello = VERSION .. " " .. tostring(require("version"):getCurrentRevision())
send_message("H", hello, #hello)
send_whole()
