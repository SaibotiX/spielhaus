# rooms/world/app/language — what the World room knows about Japanese: the
# logic of the Yomu plugin of reader-for-japanese
# (https://github.com/SaibotiX/reader-for-japanese), a KOReader plugin,
# carried over to Python so that
# this room cuts a sentence into dictionary words by itself and neither room
# depends on the other. Each module names the Lua file it comes from.
#
#   text, grammar, numerals       characters and kana; what each conjugation
#                                 step and particle is; numbers
#   tokenizer, ipadic, lattice,   morphological analysis over IPADIC (the
#   spellings, furigana           file, the cheapest path, words IPADIC only
#                                 has with kanji, a book's furigana)
#   stardict, dictzip             a StarDict dictionary, read directly
#   lexicon, entries, markup,     the dictionaries by role, an entry and its
#   levels                        meanings, the two small tables
#   analysis, words, readings,    a sentence's words as a reader would look
#   choice, compounds, names,     them up: analysis.Analyzer is the way in
#   counting, singles,
#   conjugation
