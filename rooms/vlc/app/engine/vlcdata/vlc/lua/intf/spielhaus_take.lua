-- rooms/vlc/app/engine/vlcdata/vlc/lua/intf/spielhaus_take.lua — runs inside
-- VLC (as its interface, `-I luaintf --lua-intf spielhaus_take`) at the start
-- of a run that names a sound track or a subtitle by VLC's own number
-- (--audio-track-id, --sub-track-id; engine/command.py says for which runs).
--
-- Told such a number at its start, VLC takes that track only if it is one it
-- would also take by itself. Some tracks it lists and never takes unasked:
-- every sound track but the first of most MP4 and MOV films (the programs
-- that write such films mark the others as switched off), the second-screen
-- sound of a film on a disc. Asked for one of those, VLC brings no sound at
-- all. A choice made while VLC runs is always taken, as in VLC's own menu. So the
-- run is started held (--start-paused, and told to read nothing ahead while
-- held), this script makes that choice as soon as VLC lists the track, and
-- then lets the film run: sound and picture begin together. A run that
-- begins in the middle of a film is sent to its place once more after the
-- choice (VLC had gone there before the track was taken, and the track would
-- begin where VLC stood by then, seconds on).
--
-- It reads nothing of the film and takes no command; the numbers are the
-- run's own words. Whatever happens, the film is let go after two seconds at
-- the latest: a held run would hand nothing over.

local WAIT_STEP = 5000       -- microseconds between two looks
local WAIT_MOST = 400        -- looks before the film is let go as it is (two seconds)
local PLAYING, HELD = 2, 3   -- VLC's numbers for "plays" and "is held"

local function told(name)
  -- the number the run was started with (not what a kept configuration says)
  local ok, value = pcall(vlc.var.inherit, nil, name)
  if ok and type(value) == "number" and value >= 0 then return value end
  return nil
end

local function listed(input, name, id)
  local ok, values = pcall(vlc.var.get_list, input, name)
  if ok and type(values) == "table" then
    for _, value in ipairs(values) do
      if value == id then return true end
    end
  end
  return false
end

local function state(input)
  local ok, value = pcall(vlc.var.get, input, "state")
  return ok and value or nil
end

local takes = { ["audio-es"] = told("audio-track-id"), ["spu-es"] = told("sub-track-id") }

local input = nil
for _ = 1, WAIT_MOST do
  input = vlc.object.input()
  if input and state(input) == HELD then
    local known = true
    for name, id in pairs(takes) do
      if not listed(input, name, id) then known = false end
    end
    if known then break end
  end
  vlc.misc.mwait(vlc.misc.mdate() + WAIT_STEP)
end

if input then
  local chose = false
  for name, id in pairs(takes) do
    local ok, chosen = pcall(vlc.var.get, input, name)
    if listed(input, name, id) and not (ok and chosen == id) then
      pcall(vlc.var.set, input, name, id)
      chose = true
    end
  end
  local begins = told("start-time")
  if chose and begins and begins > 0 then
    pcall(vlc.var.set, input, "time", math.floor(begins * 1000000 + 0.5))
  end
  pcall(vlc.var.set, input, "state", PLAYING)
else
  vlc.misc.quit()            -- VLC opened nothing: the run has failed, and says so by ending
end
