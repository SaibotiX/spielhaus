# rooms/world/app/vocabulary/kinds — what a card can ask about one word, one
# module per kind of question. Each module has NAME, ASK (the question as
# the card shows it) and make(item, others, chance): the card's parts
# {"show", "choices", "answer", "context"} for this word, or None when this
# kind of question does not fit it (a word without kanji has no reading to
# ask for) or there is not enough to make three wrong choices from.
#
#   item    the word (vocabulary/items.py)
#   others  other words the player has met: dicts with word, reading, short, cls
#   chance  a random.Random, so a test can ask for the same card twice
#
# A new kind of question is a new module here, added to ALL below; which
# kinds a level of difficulty uses is said in vocabulary/cards.py.

from vocabulary.kinds import form, meaning, reading

ALL = {kind.NAME: kind for kind in (meaning, reading, form)}
CHOICES = 4


def with_decoys(right, decoys, chance):
    """(choices, answer): `right` among three of `decoys` in a random order,
    or None when there are fewer than three different ones."""
    different = []
    for decoy in decoys:
        if decoy != right and decoy not in different:
            different.append(decoy)
    if len(different) < CHOICES - 1:
        return None
    choices = chance.sample(different, CHOICES - 1) + [right]
    chance.shuffle(choices)
    return choices, choices.index(right)


def context(item):
    """Where the word stands in its sentence, for the card to show."""
    return {"text": item["sentence"], "start": item["start"], "length": item["length"]}
