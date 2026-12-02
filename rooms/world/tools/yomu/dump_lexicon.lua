-- rooms/world/tools/yomu/dump_lexicon.lua — what the Yomu plugin's own
-- lexicon (yomu/lexicon.lua over yomu/stardict.lua) answers for words, as
-- JSON, for the comparison with the World room's Python port
-- (compare_lexicon.py, which starts this script). Local machine only.
--
--   cd <KOReader's folder> && YOMU_PLUGIN=<yomu.koplugin> YOMU_DICTS=<folder>
--       YOMU_CACHE=<empty folder> ./luajit dump_lexicon.lua < words
--
-- Reads words from stdin, one per line, and prints one JSON line per word:
-- for every role the entries found (the hit, the index entry, the parsed
-- entry with heads, readings, senses, classes, the meanings as the analysis
-- asks for them, the word's level and the ranks of its spellings, and for
-- words the parts of speech from the table, also for the entry read without
-- its part-of-speech lines), whether a headword begins with the word, and
-- what the lexicon's plain functions make of the word itself (hash, role
-- guessed from it as a name, text without tags, the word parsed as if it
-- were an entry). A value the plugin leaves nil is left out of its object.
--
-- The plugin's StarDict reader caches the positions of the index entries on
-- disk: YOMU_CACHE names the folder for that, so that nothing is ever
-- written into KOReader's own folders.

require("ffi").log = function() end -- KOReader's library loader stays quiet
require("setupkoenv")

local plugin, dicts = os.getenv("YOMU_PLUGIN"), os.getenv("YOMU_DICTS")
local cache = os.getenv("YOMU_CACHE")
if not (plugin and dicts and cache) then
    io.stderr:write("dump_lexicon.lua: set YOMU_PLUGIN, YOMU_DICTS and YOMU_CACHE\n")
    os.exit(2)
end
package.path = plugin .. "/?.lua;" .. package.path

local StarDict = require("yomu/stardict")
StarDict.cache_dir = cache
local Lexicon = require("yomu/lexicon")
local Text = require("yomu/text")

local found = Lexicon.discover({ dicts })
local lex, failed = Lexicon.new(found)
if #failed > 0 then
    io.stderr:write("dump_lexicon.lua: ", #failed, " dictionaries could not be loaded\n")
    os.exit(1)
end

-- The widths and counts yomu/analysis.lua asks meanings with.
local GLOSS_CHARS = 56
local OTHER_CLASSES = { "counter", "particle", "aux", "noun", "verb" }

----------------------------------------------------------------------------
-- JSON: a table marked with A{} is a list, any other table an object
----------------------------------------------------------------------------

local LIST = {}
local NULL = {}
local function A(t) return setmetatable(t, LIST) end

local function str(s)
    return '"' .. s:gsub('[%c"\\]', function(c)
        if c == '"' then return '\\"' end
        if c == "\\" then return "\\\\" end
        return string.format("\\u%04x", c:byte())
    end) .. '"'
end

local function json(v)
    local kind = type(v)
    if v == NULL then return "null" end
    if kind == "string" then return str(v) end
    if kind == "boolean" then return tostring(v) end
    if kind == "number" then
        assert(v == math.floor(v), "not a whole number")
        return string.format("%d", v)
    end
    assert(kind == "table", "cannot print a " .. kind)
    local out = {}
    if getmetatable(v) == LIST then
        for i = 1, #v do out[i] = json(v[i]) end
        return "[" .. table.concat(out, ",") .. "]"
    end
    for k, x in pairs(v) do out[#out + 1] = str(k) .. ":" .. json(x) end
    table.sort(out)
    return "{" .. table.concat(out, ",") .. "}"
end

local function opt(v) -- for a place in a list
    if v == nil then return NULL end
    return v
end

local function list(t)
    local out = A{}
    for i, v in ipairs(t or {}) do out[i] = v end
    return out
end

-- The keys of a table used as a set, sorted; nil stays nil.
local function keys(t)
    if t == nil then return nil end
    local out = A{}
    for k in pairs(t) do out[#out + 1] = k end
    table.sort(out)
    return out
end

----------------------------------------------------------------------------
-- An entry
----------------------------------------------------------------------------

local function posInfos(e)
    local out = {}
    for _, sense in ipairs(e.senses) do
        for _, pos in ipairs(sense.pos) do
            if not out[pos] then
                local copy = {}
                for k, v in pairs(Lexicon.posInfo(pos)) do copy[k] = v end
                out[pos] = copy
            end
        end
    end
    return out
end

local function glosses(e, role)
    local classes = keys(e.classes)
    classes[#classes + 1] = ""
    if role == "vocab" then
        for _, c in ipairs(OTHER_CLASSES) do
            if not e.classes[c] then classes[#classes + 1] = c end
        end
    end
    local out = {}
    for _, c in ipairs(classes) do
        local cls = c ~= "" and c or nil
        out[c] = A{ Lexicon.gloss(e, GLOSS_CHARS, 3, cls), Lexicon.gloss(e, GLOSS_CHARS, 2, cls),
            opt(Lexicon.firstGloss(e, cls)), opt(Lexicon.briefGloss(e, cls)) }
    end
    return out
end

local function entry(e, role)
    local senses = A{}
    for i, s in ipairs(e.senses) do
        senses[i] = { pos = list(s.pos), gloss = s.gloss, tags = list(s.tags),
            classes = keys(s.classes) }
    end
    local a, b = Lexicon.PosTable.keys(e)
    return {
        word = e.word, heads = list(e.heads), readings = list(e.readings), senses = senses,
        generic = e.generic, kana_only = e.kana_only, usually_kana = e.usually_kana,
        conj = keys(e.conj), godan = keys(e.godan), irregular = e.irregular,
        suru_noun = e.suru_noun, temporal = e.temporal, name_type = e.name_type,
        classes = keys(e.classes),
        first_class = e.first_class, functional = e.functional, rare = e.rare, marked = e.marked,
        usually_kana_first = e.usually_kana_first, dict_name = e.dict_name, role = e.role,
        pos_info = posInfos(e), gloss = glosses(e, role), keys = A{ a, b },
        long = A{ Lexicon.gloss(e, 110, 4), Lexicon.gloss(e, 48, 3), Lexicon.gloss(e, 30, 2),
            Lexicon.gloss(e), opt(Lexicon.briefGloss(e, nil, 40)), Lexicon.gloss(e, 0, 1),
            Lexicon.gloss(e, 5, 9) },
    }
end

-- The parts of speech the table has for an entry, sense by sense.
local function fromTable(e)
    local senses = lex.pos_table and lex.pos_table:lookup(e)
    if not senses then return nil end
    local out = A{}
    for i, names in ipairs(senses) do out[i] = list(names) end
    return out
end

-- An entry's id names its dictionary by the path of its files: printed
-- from the dictionaries folder on.
local function relative(id)
    if id:sub(1, #dicts + 1) == dicts .. "/" then return id:sub(#dicts + 2) end
    return id
end

local function candidate(hit, e, term)
    local sd = hit.sd
    local word, offset, size = sd:entryInfo(hit.index)
    local html, kind = sd:definition(hit.index)
    local out = {
        dict = sd.name, index = hit.index, syn = hit.syn, order = hit.order, term = hit.term,
        info = A{ word, offset, size }, type = kind, divs = list(Lexicon.divTexts(html)),
        clean = Lexicon.cleanText(html), entry = entry(e, sd.role), id = relative(e.id),
        level = A{ lex:wordLevel(e) }, levels = A{}, ranks = A{}, term_ranks = A{},
    }
    for i, r in ipairs(e.readings) do
        out.levels[i] = A{ r, lex:wordLevel(e, r) }
        if i <= 4 then out.term_ranks[i] = lex:spellingRank(term, r) end
    end
    for h = 1, math.min(#e.heads, 4) do
        for r = 1, math.min(#e.readings, 4) do
            out.ranks[#out.ranks + 1] = lex:spellingRank(e.heads[h], e.readings[r])
        end
    end
    if sd.role == "vocab" then
        out.from_table = fromTable(e)
        -- as the plugin's scripts/build-jmdict-pos.lua strips the part-of-speech lines
        local stripped = html:gsub("<i>[^<]*</i><br>", "")
        out.bare = entry(Lexicon.parseEntry(stripped, word, lex.pos_table), "vocab")
    end
    return out
end

----------------------------------------------------------------------------
-- A word
----------------------------------------------------------------------------

local function levelOf(key)
    if not lex.levels then return nil end
    local rank, jlpt = lex.levels:get(key)
    return rank and A{ rank, jlpt } or nil
end

local function word(term)
    local roles, prefix = {}, {}
    local chars = Text.chars(term)
    local prefixes = { term, chars[1] or "", (chars[1] or "") .. (chars[2] or "") }
    for _, role in ipairs(Lexicon.ROLES) do
        local cands = A{}
        if lex:has(role) then
            -- entries() is lookup() with each hit's entry parsed
            local entries = lex:entries(role, term)
            for i, hit in ipairs(lex:lookup(role, term)) do
                local c = entries[i]
                assert(c.syn == hit.syn and c.order == hit.order, "entries() and lookup() disagree")
                cands[i] = candidate(hit, c.entry, term)
            end
            assert(#entries == #cands, "entries() and lookup() disagree")
        end
        roles[role] = cands
        local begins = A{}
        for i, p in ipairs(prefixes) do
            begins[i] = false
            for _, sd in ipairs(lex.dicts[role]) do
                if sd:hasPrefix(p) then begins[i] = true end
            end
        end
        prefix[role] = begins
    end
    local h1, h2 = Lexicon.hash(term)
    return {
        roles = roles, prefix = prefix, hash = A{ h1, h2 }, guess = Lexicon.guessRole(term),
        clean = Lexicon.cleanText(term), divs = list(Lexicon.divTexts(term)),
        parsed = entry(Lexicon.parseEntry(term, "x"), nil),
        parsed_with_table = entry(Lexicon.parseEntry(term, "x", lex.pos_table), nil),
        pair = levelOf(term .. "\t" .. term), whole = levelOf("=\t" .. term),
    }
end

for term in io.lines() do
    local ok, result = pcall(word, term)
    if ok then
        io.write(json(result), "\n")
    else
        io.write(json({ error = tostring(result):gsub("^.*/", "") }), "\n")
    end
end
