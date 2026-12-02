# rooms/world/app/vocabulary/kinds/form.py — "Which form is this?": a verb or
# adjective as the sentence conjugates it, four forms to choose from. A form
# is the chain of steps the analysis found from the dictionary form to what
# is written (答えていた: ている, then past); the wrong ones are other chains
# of the same length, made from the steps the room's grammar knows best.

from language import grammar
from vocabulary import kinds

NAME = "form"
ASK = "Which form is this?"
JOIN = " · "
# The steps a learner meets first, by their ids in language/grammar.py.
COMMON = ("past", "negative", "polite", "te", "te_iru", "tai", "potential", "passive",
          "causative", "volitional", "conditional", "tara")


def chain(labels):
    return JOIN.join(labels)


def make(item, others, chance):
    steps = item["steps"]
    if not steps:
        return None
    labels = [grammar.STEPS[name].label for name in COMMON]
    decoys = []
    for _ in range(40):
        made = chance.sample(labels, min(len(steps), 3))
        if len(steps) > 3:
            made = made + steps[3:]
        decoys.append(chain(made))
    picked = kinds.with_decoys(chain(steps), decoys, chance)
    if picked is None:
        return None
    return {"show": item["surface"], "choices": picked[0], "answer": picked[1],
            "context": kinds.context(item)}
