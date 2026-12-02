# rooms/world/app/games/reading/sentences.py — how much reading a stretch of
# text is: its sentences, counted the way the room cuts a paragraph into
# sentences everywhere else (language/text.py, the Yomu plugin's rule).
#
# A reader's page is no measure: it holds what fits on a screen, and a page
# may be all but empty. So a task asks for sentences. What counts as one is
# a run of text with at least one letter in it that ends at a full stop, a
# question or exclamation mark, or at the end of its paragraph (a heading
# has no full stop). A row of dots or a divider counts as nothing.

from language import text as textmod

MAX_SENTENCE = 400           # a run without an end mark is cut at a comma


def count(text):
    """The number of sentences in `text` (paragraphs on lines of their own)."""
    found = 0
    for line in text.splitlines():
        for span in textmod.split_sentences(line, MAX_SENTENCE):
            if textmod.has_word_char(line[span.first:span.last + 1]):
                found += 1
    return found
