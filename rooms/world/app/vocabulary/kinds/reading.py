# rooms/world/app/vocabulary/kinds/reading.py — "How is it read?": a word
# written with kanji, four readings in kana to choose from. The four differ
# only in what the kanji are read as: the kana the word itself writes (the
# べる of 食べる, the お of お茶) stand in every choice, or the right one could
# be picked by them without knowing the kanji. What the wrong ones read the
# kanji as is taken from the kanji of other words, the readings nearest in
# length first, so the right one cannot be told by counting either.

import re

from language import text
from vocabulary import kinds

NAME = "reading"
ASK = "How is it read?"
NEAREST = 8          # how many readings a kanji's wrong ones are drawn from


def parts(word, reading):
    """The reading cut along the word: [(piece of the reading, True when it
    is what a run of kanji is read as)]. None for a word without kanji and
    when the reading does not follow the kana the word writes."""
    runs = []                    # [characters of the word, are they kanji]
    for char in word:
        kanji = text.is_kanji(char)
        if runs and runs[-1][1] == kanji:
            runs[-1][0] += char
        else:
            runs.append([char, kanji])
    if not any(kanji for _, kanji in runs):
        return None
    # kana are compared as hiragana, which changes no character's place
    pattern = "".join("(.+?)" if kanji else "(%s)" % re.escape(text.to_hiragana(run))
                      for run, kanji in runs)
    fit = re.fullmatch(pattern, text.to_hiragana(reading), re.DOTALL)
    if fit is None:
        return None
    return [(reading[fit.start(n + 1):fit.end(n + 1)], kanji) for n, (_, kanji) in enumerate(runs)]


def make(item, others, chance):
    cut = parts(item["word"], item["reading"])
    if cut is None or item["reading"] == item["word"]:
        return None
    known = [piece for other in others
             for piece, kanji in parts(other["word"], other["reading"]) or () if kanji]
    known = list(dict.fromkeys(known))
    chance.shuffle(known)

    def wrong(right):
        near = sorted((piece for piece in known if piece != right),
                      key=lambda piece: abs(len(piece) - len(right)))[:NEAREST]
        chance.shuffle(near)
        return near

    columns = [wrong(piece) if kanji else None for piece, kanji in cut]
    count = min(len(column) for column in columns if column is not None)
    decoys = ["".join(piece if column is None else column[n] for (piece, _), column in zip(cut, columns))
              for n in range(count)]
    picked = kinds.with_decoys(item["reading"], decoys, chance)
    if picked is None:
        return None
    # no sentence: the book's own furigana must not be asked for and shown
    return {"show": item["word"], "choices": picked[0], "answer": picked[1], "context": None}
