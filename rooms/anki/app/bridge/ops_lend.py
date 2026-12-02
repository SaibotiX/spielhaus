# rooms/anki/app/bridge/ops_lend.py — what the room tells a page of the same
# door (the World room; the README's "Lending the screens"): which cards
# were answered, a few cards as one line of text each, which decks there
# are, and a deck's cards in the order it is read through. All four calls
# only read: nothing is answered, and nothing of the collection changes.
#
# A day here is a day of studying as Anki counts it: it begins at the hour
# the user set in Anki (four in the morning unless changed), so a card
# answered at one at night still belongs to the day before. A day is named
# by the date it began on (2030-05-20). An answer is one press of Again,
# Hard, Good or Easy, whatever the card's interval; what Anki notes when a
# card is moved by hand (forgotten, given a due date) is no answer.
#
# A deck is read through deck by deck, as Anki lists it and the decks inside
# it; in each, the notes in the order they were added, a note's cards in
# their own order. A filtered deck is no deck to read: it holds other decks'
# cards for a while, and such a card still counts as its own deck's.

import datetime
import re
import time

import kit
from anki.errors import NotFoundError
from anki.sound import strip_av_refs

DAY_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
PAGE_MAX = 500                   # answers in one reply
CARDS_MAX = 20                   # cards in one reply
LINE_MAX = 300                   # characters of one side that are sent of a card that was answered
READ_MAX = 2500                  # and of a card of a deck that is read through
SHARED = 24                      # characters two sides must share before that counts as a repeat


def _hour(col):
    """The hour at which a day of studying begins, read from the moment
    Anki's scheduler says the next day begins at."""
    return datetime.datetime.fromtimestamp(col.sched.day_cutoff).hour


def _day(seconds, hour):
    """The day of studying a moment belongs to."""
    moment = datetime.datetime.fromtimestamp(seconds) - datetime.timedelta(hours=hour)
    return moment.date().isoformat()


def _begins(day, hour):
    """The first moment of a day of studying, in milliseconds."""
    start = datetime.datetime.combine(datetime.date.fromisoformat(day), datetime.time(hour))
    return int(start.timestamp() * 1000)


@kit.op("studied.reviews")
def reviews(engine, args):
    """The answers given, oldest first: those after the answer `after` (an
    answer's number is the moment it was given), those of the day `since`
    and later, both together, or with neither today's. At most `limit`;
    `more` says that there are further ones (ask again with `after`)."""
    col = engine.need()
    limit = kit.whole(args, "limit", 1, PAGE_MAX)
    hour = _hour(col)
    today = _day(time.time(), hour)
    since = kit.text(args, "since", 10) if "since" in args else ""
    bounds = []
    if "after" in args:
        bounds.append(kit.whole(args, "after", 0) + 1)
    if since or not bounds:
        try:
            if since and not DAY_RE.fullmatch(since):
                raise ValueError(since)
            bounds.append(_begins(since or today, hour))
        except (ValueError, OverflowError, OSError):
            raise kit.Refused("bad_request", "A day is written as 2030-05-20.")
    rows = col.db.all("select id, cid, ease from revlog where id >= ? and ease between 1 and 4"
                      " order by id limit ?", max(bounds), limit + 1)
    return {"today": today, "more": len(rows) > limit,
            "reviews": [{"id": ident, "card": card, "ease": ease, "day": _day(ident / 1000, hour)}
                        for ident, card, ease in rows[:limit]]}


def _line(col, html):
    """One side of a card as a line of text, as Anki's own browser shows it:
    no markup, no sound, no script."""
    text = col._backend.html_to_text_line(text=strip_av_refs(html), preserve_media_filenames=False)
    return " ".join(kit.plain(text).split())


def _beyond(question, answer):
    """What the back says beyond the front. Most backs show the front again
    before their own text (the template says so), and some show the front's
    parts with their own between them: a heading, then the answer, then the
    question once more. Told as it is, such a back would begin with the
    question, and what is sent of it would hold little else. So the
    beginning the two sides share is left out, and so is the rest of the
    front where the back repeats it further on. The sides are compared as
    text: as markup they differ wherever the back wraps the front in
    something. A beginning shared by chance (a few words) stays."""
    if not question:
        return answer
    if answer.startswith(question):
        return answer[len(question):].strip()
    same = 0
    for ours, theirs in zip(question, answer):
        if ours != theirs:
            break
        same += 1
    while same > 0 and not question[same - 1].isspace():      # back to the last whole word
        same -= 1
    if same < SHARED:
        return answer
    rest, own = question[same:].strip(), answer[same:]
    at = own.find(rest) if len(rest) >= SHARED else -1
    if at >= 0:
        own = own[:at] + " " + own[at + len(rest):]
    return " ".join(own.split())


def _sides(col, ident, most):
    """A card's question and its answer, each as a line of text of at most
    `most` characters, the answer without what it repeats of the question;
    None for a card that is gone."""
    try:
        shown = col.get_card(ident).render_output(browser=True)
    except NotFoundError:
        return None
    question = _line(col, shown.question_text)
    return question[:most], _beyond(question, _line(col, shown.answer_text))[:most]


@kit.op("studied.cards")
def cards(engine, args):
    """The named cards, each with its question and its answer as a line of
    text. A card that is gone, or that cannot be shown, is left out."""
    col = engine.need()
    found = []
    for ident in kit.numbers(args, "cards", CARDS_MAX):
        sides = _sides(col, ident, LINE_MAX)
        if sides is not None:
            found.append({"card": ident, "question": sides[0], "answer": sides[1]})
    return {"cards": found}


def _own(col):
    """How many cards each deck holds itself: {deck: count}. A card that
    lies in a filtered deck for a while is counted for the deck it is
    from."""
    return dict(col.db.all("select (case when odid != 0 then odid else did end) as home, count()"
                           " from cards group by home"))


def _find(node, deck):
    """The deck `deck` in Anki's tree of decks below `node`, or None."""
    for child in node.children:
        found = child if child.deck_id == deck else _find(child, deck)
        if found is not None:
            return found
    return None


def _through(node):
    """The deck `node` and the decks inside it, by their numbers, in the
    order Anki lists them; no filtered one."""
    found = [node.deck_id]
    for child in node.children:
        if not child.filtered:
            found.extend(_through(child))
    return found


@kit.op("lent.decks")
def decks(engine, args):
    """The decks cards can be read from, as Anki lists them: each with its
    own name, how many cards it holds together with the decks inside it,
    and those decks. A deck that holds none is left out, and so is a
    filtered one."""
    col = engine.need()
    own = _own(col)

    def lent(node):
        inside = [lent(child) for child in node.children if not child.filtered]
        inside = [child for child in inside if child["cards"] > 0]
        return {"id": node.deck_id, "name": kit.plain(node.name), "children": inside,
                "cards": own.get(node.deck_id, 0) + sum(child["cards"] for child in inside)}

    found = [lent(node) for node in col.decks.deck_tree().children if not node.filtered]
    return {"decks": [deck for deck in found if deck["cards"] > 0]}


@kit.op("lent.cards")
def through(engine, args):
    """The cards of the deck `deck` and of the decks inside it, in the order
    a deck is read through, from the `start`-th on, at most `limit`: each
    with the deck it belongs to and its two sides as lines of text of at
    most READ_MAX characters (empty for a card that cannot be shown).
    `total` says how many there are; past the last one no cards are
    answered."""
    col = engine.need()
    deck = kit.whole(args, "deck", 1)
    skip = start = kit.whole(args, "start", 0)
    limit = kit.whole(args, "limit", 1, CARDS_MAX)
    top = _find(col.decks.deck_tree(), deck)
    if top is None or top.filtered:
        raise kit.Refused("no_deck", "There is no such deck (any more).")
    own = _own(col)
    order = _through(top)
    found = []
    for home in order:
        count = own.get(home, 0)
        if skip >= count:
            skip -= count
            continue
        if len(found) >= limit:
            break
        for ident in col.db.list(
                "select id from cards where (case when odid != 0 then odid else did end) = ?"
                " order by nid, ord, id limit ? offset ?", home, limit - len(found), skip):
            question, answer = _sides(col, ident, READ_MAX) or ("", "")
            found.append({"card": ident, "deck": home, "question": question, "answer": answer})
        skip = 0
    return {"deck": deck, "total": sum(own.get(home, 0) for home in order), "from": start,
            "cards": found}
