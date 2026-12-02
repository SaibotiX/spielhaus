# rooms/anki/app/bridge/ops_study.py — studying: which card is next, what
# its sides are, what the four answers would do, and the answer itself. It
# follows Anki's own reviewer in the desktop program, on Anki's own
# scheduler; nothing about when a card comes back is decided here.
#
# Nothing is remembered between two calls. The scheduler's queue says which
# card is on top, and asking twice gives the same card; so every call that
# answers or changes a card names the card it means, and a call that names
# another one than the queue's top (another device answered it meanwhile)
# changes nothing and is told what the top is now.

import re

import kit
import render
from anki.cards import Card
from anki.errors import UndoEmpty
from anki.scheduler.base import ScheduleCardsAsNew, UnburyDeck
from anki.scheduler.v3 import CardAnswer
from anki.tags import MARKED_TAG
from anki.utils import int_time

QUEUES = ("new", "learn", "review")
RATINGS = (CardAnswer.AGAIN, CardAnswer.HARD, CardAnswer.GOOD, CardAnswer.EASY)
DUE_RE = re.compile(r"\d{1,4}(-\d{1,4})?!?")
UNBURY = {"all": UnburyDeck.ALL, "sched": UnburyDeck.SCHED_ONLY, "user": UnburyDeck.USER_ONLY}


def undo_name(col):
    return kit.plain(col.undo_status().undo)


def _scheduler(col):
    if not col.v3_scheduler():
        raise kit.Refused("old_scheduler", "This collection still uses an old scheduler. "
                          "Open it once in Anki on a computer, which updates it, and sync.")
    return col.sched


def _finished(col):
    info = col.sched.congratulations_info()
    return {"learn_remaining": info.learn_remaining,
            "secs_until_next_learn": info.secs_until_next_learn,
            "review_remaining": info.review_remaining, "new_remaining": info.new_remaining,
            "buried_by_scheduler": info.have_sched_buried, "buried_by_hand": info.have_user_buried,
            "filtered": info.is_filtered_deck}


def now(col):
    """The card on top of the queue with everything the page needs to show
    and answer it, or that the deck is finished for now."""
    queued = _scheduler(col).get_queued_cards()
    deck = col.decks.get_current_id()
    base = {"deck": {"id": deck, "name": col.decks.name(deck)}, "undo": undo_name(col),
            "counts": {"new": queued.new_count, "learn": queued.learning_count,
                       "review": queued.review_count}}
    if not queued.cards:
        return dict(base, done=True, finished=_finished(col))
    top = queued.cards[0]
    card = Card(col, backend_card=top.card)
    conf = col.decks.config_dict_for_deck_id(card.current_deck_id())
    labels = [kit.plain(label) for label in col.sched.describe_next_states(top.states)]
    names = (col.tr.studying_again(), col.tr.studying_hard(), col.tr.studying_good(),
             col.tr.studying_easy())
    shown = render.sides(col, card)
    shown.update(id=card.id, note=card.nid, flag=card.user_flag(),
                 marked=card.note().has_tag(MARKED_TAG), queue=QUEUES[top.queue],
                 home=col.decks.name(card.current_deck_id()),
                 autoplay=bool(conf["autoplay"]), replayq=bool(conf.get("replayq", True)),
                 seconds=int(conf["maxTaken"]) if conf["timer"] else 0,
                 buttons=[{"ease": ease + 1, "name": kit.plain(names[ease]), "due": labels[ease]}
                          for ease in range(4)])
    return dict(base, done=False, card=shown)


def _on_top(col, args):
    """The queue's top when it is the card the call names, else None."""
    queued = _scheduler(col).get_queued_cards()
    if queued.cards and queued.cards[0].card.id == kit.whole(args, "card", 1):
        return queued.cards[0]
    return None


@kit.op("study.open")
def open_deck(engine, args):
    col = engine.need()
    deck = kit.whole(args, "deck", 1)
    if not col.decks.have(deck):
        raise kit.Refused("no_deck", "There is no such deck (any more).")
    if col.decks.get_current_id() != deck:
        col.decks.set_current(deck)
    return now(col)


@kit.op("study.card")
def card(engine, args):
    return now(engine.need())


@kit.op("study.answer")
def answer_side(engine, args):
    """The answer side of a card whose answer was typed."""
    col = engine.need()
    top = _on_top(col, args)
    if top is None:
        return dict(now(col), stale=True)
    shown = render.sides(col, Card(col, backend_card=top.card), kit.text(args, "typed", 2000))
    return {"stale": False, "answer": shown["answer"]}


@kit.op("study.rate")
def rate(engine, args):
    col = engine.need()
    ease = kit.whole(args, "ease", 1, 4)
    taken = kit.whole(args, "taken", 0, 24 * 3600 * 1000)
    top = _on_top(col, args)
    if top is None:
        return dict(now(col), stale=True)
    states = top.states
    states.current.custom_data = top.card.custom_data
    new_state = (states.again, states.hard, states.good, states.easy)[ease - 1]
    col.sched.answer_card(CardAnswer(
        card_id=top.card.id, current_state=states.current, new_state=new_state,
        rating=RATINGS[ease - 1], answered_at_millis=int_time(1000),
        milliseconds_taken=taken))        # the scheduler caps it at the deck's limit
    leech = bool(col.sched.state_is_leech(new_state))
    suspended = leech and col.db.scalar("select queue from cards where id = ?", top.card.id) == -1
    return dict(now(col), stale=False, leech=leech, suspended=bool(suspended))


@kit.op("study.act")
def act(engine, args):
    """One of the reviewer's own actions on one card; then what is on top."""
    col = engine.need()
    action = kit.text(args, "action", 20)
    found = col.get_card(kit.whole(args, "card", 1))        # NotFoundError when it is gone
    said = ""
    if action == "bury_card":
        said = "%d card(s) buried until tomorrow." % col.sched.bury_cards([found.id]).count
    elif action == "bury_note":
        said = "%d card(s) buried until tomorrow." % col.sched.bury_notes([found.nid]).count
    elif action == "suspend_card":
        col.sched.suspend_cards([found.id])
        said = "The card is suspended."
    elif action == "suspend_note":
        col.sched.suspend_notes([found.nid])
        said = "The note's cards are suspended."
    elif action == "flag":
        wanted = kit.whole(args, "value", 0, 7)
        col.set_user_flag_for_cards(0 if found.user_flag() == wanted else wanted, [found.id])
    elif action == "mark":
        if found.note().has_tag(MARKED_TAG):
            col.tags.bulk_remove([found.nid], MARKED_TAG)
        else:
            col.tags.bulk_add([found.nid], MARKED_TAG)
    elif action == "forget":
        col.sched.schedule_cards_as_new([found.id], restore_position=True, reset_counts=False,
                                        context=ScheduleCardsAsNew.Context.REVIEWER)
        said = "The card is new again."
    elif action == "due":
        days = kit.text(args, "value", 12, 1)
        if not DUE_RE.fullmatch(days):
            raise kit.Refused("bad_days", "Write the days as a number (3) or a range (3-7).")
        col.sched.set_due_date([found.id], days)
        said = "The due date is set."
    elif action == "delete_note":
        said = "The note and its %d card(s) are deleted." % col.remove_notes([found.nid]).count
    else:
        raise kit.Refused("bad_request", "The request was not understood (action).")
    return dict(now(col), said=said)


@kit.op("study.unbury")
def unbury(engine, args):
    col = engine.need()
    mode = UNBURY.get(args.get("mode", "all"))
    if mode is None:
        raise kit.Refused("bad_request", "The request was not understood (mode).")
    col.sched.unbury_deck(deck_id=col.decks.get_current_id(), mode=mode)
    return now(col)


@kit.op("undo")
def undo(engine, args):
    col = engine.need()
    try:
        out = col.undo()
    except UndoEmpty:
        raise kit.Refused("nothing_to_undo", "There is nothing to undo.")
    return {"undone": kit.plain(out.operation), "undo": kit.plain(out.new_status.undo)}
