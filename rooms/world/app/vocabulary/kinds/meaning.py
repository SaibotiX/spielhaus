# rooms/world/app/vocabulary/kinds/meaning.py — "What does it mean?": the
# word in its dictionary form, four English meanings to choose from. The
# wrong ones are the meanings of other words the player has met, words of
# the same class first (a verb's meaning among verbs' meanings).

from vocabulary import kinds

NAME = "meaning"
ASK = "What does it mean?"


def make(item, others, chance):
    same = [other["short"] for other in others if other["cls"] == item["cls"]]
    rest = [other["short"] for other in others if other["cls"] != item["cls"]]
    chance.shuffle(same)
    chance.shuffle(rest)
    # at least three of the same class when there are that many
    picked = kinds.with_decoys(item["short"], same[:6] if len(set(same)) > 3 else same + rest, chance)
    if picked is None:
        return None
    return {"show": item["word"], "choices": picked[0], "answer": picked[1],
            "context": kinds.context(item)}
