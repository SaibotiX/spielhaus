-- rooms/world/tools/yomu/dump_analysis.lua — what the Yomu plugin itself
-- makes of sentences, as JSON, for the comparison with the World room's
-- Python port (compare_analysis.py). Local machine only; started by original.py,
-- which puts the plugin on package.path.
--
--   luajit dump_analysis.lua <ipadic.dat> [<dictionaries folder> <cache folder>]
--
-- Reads sentences from stdin, one per line: the sentence, then (separated by
-- tabs) the book's furigana as "start,length,reading" with `start` counted
-- in characters from 0. Prints one JSON line per sentence: its tokens, its
-- words and, where the plugin keeps them, the plain tokens. Every position
-- is printed counted from 0, as the port counts (the plugin counts from 1).
-- Without a dictionaries folder the analysis runs without a lexicon (no
-- meanings); with one, the index caches of the plugin's StarDict reader go
-- to the cache folder. A sentence the plugin fails on prints {"error": …}.

local ipadic, dicts, cache = arg[1], arg[2], arg[3]
if not ipadic or (dicts and not cache) then
    io.stderr:write("usage: dump_analysis.lua <ipadic.dat> [<dictionaries folder> <cache folder>]",
        "\n")
    os.exit(2)
end

local Tokenizer = require("yomu/tokenizer")
local Analysis = require("yomu/analysis")
local tk = assert(Tokenizer.open(ipadic))
local lexicon
if dicts then
    local StarDict = require("yomu/stardict")
    StarDict.cache_dir = cache
    local Lexicon = require("yomu/lexicon")
    lexicon = Lexicon.new(Lexicon.discover({ dicts }))
end
local analyzer = Analysis.new(tk, lexicon)

----------------------------------------------------------------------------
-- JSON
----------------------------------------------------------------------------

local function str(s)
    return '"' .. s:gsub('[%c"\\]', function(c)
        if c == '"' then return '\\"' end
        if c == "\\" then return "\\\\" end
        return string.format("\\u%04x", c:byte())
    end) .. '"'
end

local function scalar(v)
    if type(v) == "string" then return str(v) end
    if type(v) == "number" then
        if v == math.floor(v) and math.abs(v) < 2 ^ 53 then return string.format("%d", v) end
        return string.format("%.17g", v)
    end
    if type(v) == "boolean" then return tostring(v) end
    error("cannot print a " .. type(v))
end

-- { { key, value }, … } as an object; a pair whose value is nil is left out.
-- A value that is a table is JSON text already.
local function obj(pairs_list)
    local out = {}
    for _, kv in ipairs(pairs_list) do
        local v = kv[2]
        if v ~= nil then
            out[#out + 1] = str(kv[1]) .. ":" .. (type(v) == "table" and v.json or scalar(v))
        end
    end
    return { json = "{" .. table.concat(out, ",") .. "}" }
end

-- A list (items 1..n; nil prints as null); each item goes through `item` if given.
local function arr(list, item, n)
    if list == nil then return nil end
    local out = {}
    for k = 1, n or #list do
        local v = list[k]
        if v ~= nil and item then v = item(v) end
        if v == nil then
            out[k] = "null"
        else
            out[k] = type(v) == "table" and v.json or scalar(v)
        end
    end
    return { json = "[" .. table.concat(out, ",") .. "]" }
end

-- A table of flags as an object with its keys in order.
local function flags(t)
    if t == nil then return nil end
    local keys = {}
    for k in pairs(t) do keys[#keys + 1] = k end
    table.sort(keys)
    local list = {}
    for i, k in ipairs(keys) do list[i] = { k, t[k] } end
    return obj(list)
end

----------------------------------------------------------------------------
-- Tokens and words
----------------------------------------------------------------------------

local function piece(p)
    return obj({ { "text", p.text }, { "rt", p.rt } })
end

local function token(t)
    return obj({
        { "surface", t.surface }, { "start", t.start - 1 }, { "len", t.len }, { "known", t.known },
        { "pos", t.pos }, { "pos1", t.pos1 }, { "pos2", t.pos2 }, { "pos3", t.pos3 },
        { "ctype", t.ctype }, { "cform", t.cform }, { "base", t.base }, { "reading", t.reading },
        { "ruby", arr(t.ruby, piece) }, { "kana_spelling", t.kana_spelling }, { "kanji", t.kanji },
    })
end

-- An entry by what identifies it: the dictionary's file name and the entry's
-- number there, and its spellings and readings.
local function entry(e)
    local id = e.id and e.id:gsub("^.*/", ""):gsub("%z", ":") or nil
    return obj({ { "id", id }, { "word", e.word }, { "heads", arr(e.heads) },
        { "readings", arr(e.readings) } })
end

local function particle(p)
    return obj({ { "gloss", p.gloss }, { "role", p.role }, { "link", p.link },
        { "ending", p.ending } })
end

local function word(w, index_of)
    local function step_id(s) return s.id end
    local function token_index(t) return index_of[t] end
    return obj({
        { "kind", w.kind }, { "cls", w.cls }, { "first", w.first - 1 }, { "last", w.last - 1 },
        { "head_last", w.head_last - 1 }, { "start", w.start - 1 }, { "len", w.len },
        { "surface", w.surface }, { "lemma", w.lemma }, { "dict_form", w.dict_form },
        { "kanji_form", w.kanji_form }, { "reading", w.reading },
        { "surface_reading", w.surface_reading }, { "entry", w.entry and entry(w.entry) or nil },
        { "alternatives", arr(w.alternatives, entry) },
        { "gloss", w.gloss }, { "short", w.short }, { "brief", w.brief },
        { "steps", arr(w.steps, step_id) },
        { "step_tokens", w.step_tokens and arr(w.step_tokens, token_index, #w.steps) or nil },
        { "token_readings", arr(w.token_readings) }, { "form", flags(w.form) },
        { "content", w.content }, { "key", w.key }, { "rank", w.rank }, { "jlpt", w.jlpt },
        { "index", w.index - 1 }, { "compound", w.compound }, { "fixed", w.fixed },
        { "value", w.value },
        { "counter", w.counter }, { "particle", w.particle and particle(w.particle) or nil },
        { "attributive", w.attributive }, { "explaining", w.explaining }, { "formal", w.formal },
        { "stutter", w.stutter }, { "unknown", w.unknown }, { "honorific", w.honorific },
        { "potential", w.potential }, { "kanji_entry", w.kanji_entry }, { "suru", w.suru },
        { "noun_cls", w.noun_cls }, { "copula", w.copula },
    })
end

local function analyse(line)
    local fields = {}
    for field in (line .. "\t"):gmatch("(.-)\t") do fields[#fields + 1] = field end
    local ruby
    for k = 2, #fields do
        local start, len, rt = fields[k]:match("^(%d+),(%d+),(.*)$")
        if start then
            ruby = ruby or {}
            ruby[#ruby + 1] = { start = tonumber(start) + 1, len = tonumber(len), rt = rt }
        end
    end
    local a = analyzer:analyze(fields[1] or "", ruby)
    local index_of = {}
    for k, t in ipairs(a.tokens) do index_of[t] = k - 1 end
    local function one_word(w) return word(w, index_of) end
    return obj({
        { "tokens", arr(a.tokens, token) }, { "words", arr(a.words, one_word) },
        { "plain_tokens", arr(a.plain_tokens, token) },
    }).json
end

for line in io.lines() do
    local ok, result = pcall(analyse, line)
    if not ok then
        -- the message names a file of the plugin: without the folders it lies in
        result = obj({ { "error", (tostring(result):gsub("[^%s:]*/", "")) } }).json
    end
    io.write(result, "\n")
end
