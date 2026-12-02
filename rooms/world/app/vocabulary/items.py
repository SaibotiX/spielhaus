# rooms/world/app/vocabulary/items.py — which words of a sentence are worth a
# card, and what the room keeps of each: an "item". The analysis
# (app/language) finds every word of a sentence; this picks the ones a
# reader may have to look up and for which the dictionary has a meaning and
# a reading, and leaves out names, numbers and the grammar's small words.
#
# An item is a plain dict, so it can wait in the database as JSON:
#   key       the word's identity (one word, however it is conjugated)
#   word      its dictionary form       reading   that form's reading, in kana
#   short     its first meaning         gloss     its meanings, for a list
#   cls       its word class (noun, verb, adj_i, ...)
#   surface   the word as the sentence writes it
#   steps     how the surface is built from the dictionary form: the labels
#             of the conjugation steps, in order ([] for the plain form)
#   sentence  the sentence it was found in
#   start, length   where the surface stands in the sentence, in characters

from ebooks import epub
from language import text as textmod

MAX_SENTENCE = 400           # a run without an end mark is cut at a comma


def sentences(paragraph):
    """A paragraph's sentences: [(text, ruby)], ruby counted in the
    sentence's own characters."""
    found = []
    for span in textmod.split_sentences(paragraph.text, MAX_SENTENCE):
        first, last = span.first, span.last
        ruby = [(start - first, length, reading) for start, length, reading in paragraph.ruby
                if start >= first and start + length - 1 <= last]
        found.append((paragraph.text[first:last + 1], ruby))
    return found


def plain_sentences(texts):
    """Sentences that come as plain strings (the AI's), as sentences() gives
    them."""
    return [pair for text in texts for pair in sentences(epub.Paragraph(text, []))]


def of_sentence(tongue, text, ruby=()):
    """The items of one sentence, in the order the words stand in it."""
    found = []
    for word in tongue.analyze(text, ruby).words:
        if word.kind != "word" or not word.content or not word.key:
            continue
        if not word.dict_form or not word.reading or not word.short:
            continue
        found.append({
            "key": word.key, "word": word.dict_form, "reading": word.reading,
            "short": word.short, "gloss": word.gloss or word.short, "cls": word.cls or "",
            "surface": word.surface, "steps": [step.label for step in word.steps or []],
            "sentence": text, "start": word.start, "length": word.len,
        })
    return found
