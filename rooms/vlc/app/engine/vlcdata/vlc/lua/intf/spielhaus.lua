-- rooms/vlc/app/engine/vlcdata/vlc/lua/intf/spielhaus.lua — runs inside VLC
-- (as its interface, `-I luaintf --lua-intf spielhaus`) when the room asks
-- what a film holds: it waits until VLC has opened the film, writes what
-- VLC knows about it as one line of JSON to the standard output, and ends
-- VLC. The room's side is engine/probe.py, which reads that line as hostile
-- text: everything in it comes from a file of the library.
--
-- What is written: {"length": microseconds, "streams": {"Stream 0": {"Type":
-- ..., "Codec": ..., "Language": ..., ...}, ...} (VLC's own table, as its
-- "Media information" window shows it), "meta": {...}, "chapters": [{"name"}],
-- "ids": {"audio": [...], "spu": [...], "video":
-- [...]} (the numbers VLC knows each track by)}. It reads nothing and takes
-- no command.

local dkjson = require("dkjson")

local WAIT_STEP = 50000      -- microseconds between two looks
local WAIT_MOST = 100        -- looks before it gives up (five seconds)
local SETTLE = 3             -- looks the table must stay the same before it is believed

local function ids(input, name)
  local found = {}
  local ok, values = pcall(vlc.var.get_list, input, name)
  if ok and type(values) == "table" then
    for _, value in ipairs(values) do
      if type(value) == "number" and value >= 0 then found[#found + 1] = value end
    end
  end
  return found
end

local function chapters(input)
  local found = {}
  local ok, values, texts = pcall(vlc.var.get_list, input, "chapter")
  if ok and type(values) == "table" and type(texts) == "table" then
    for index, _ in ipairs(values) do
      found[#found + 1] = { name = tostring(texts[index] or "") }
    end
  end
  return found
end

local function count(tab)
  local n = 0
  for _ in pairs(tab or {}) do n = n + 1 end
  return n
end

local last, same, answer = -1, 0, nil
for _ = 1, WAIT_MOST do
  local input = vlc.object.input()
  local item = vlc.input.item()
  if input and item then
    local streams = item:info() or {}
    local seen = count(streams)
    if seen == last and seen > 0 then same = same + 1 else same = 0 end
    last = seen
    if same >= SETTLE then
      answer = {
        length = vlc.var.get(input, "length") or 0,
        streams = streams,
        meta = item:metas() or {},
        chapters = chapters(input),
        ids = { audio = ids(input, "audio-es"), spu = ids(input, "spu-es"), video = ids(input, "video-es") },
      }
      break
    end
  end
  vlc.misc.mwait(vlc.misc.mdate() + WAIT_STEP)
end

io.stdout:write(dkjson.encode(answer or { failed = true }), "\n")
io.stdout:flush()
-- The room started VLC paused, so that a short film is not over before this
-- script has looked at it. Now let it run for a moment: the picture's own
-- description goes out with its first pictures, through the pipe the room
-- reads. The room ends VLC as soon as it has both; the line below ends it
-- when the room does not.
if answer then
  vlc.playlist.pause()
  vlc.misc.mwait(vlc.misc.mdate() + 1500000)
end
vlc.misc.quit()
