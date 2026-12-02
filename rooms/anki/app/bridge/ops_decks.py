# rooms/anki/app/bridge/ops_decks.py — the decks: the tree with what is due
# in each today (as the desktop program's first screen shows it), and making,
# renaming, folding and deleting a deck. The counts are the scheduler's own.

import kit
import ops_study
from anki.decks import DeckCollapseScope

DEFAULT_DECK = 1
NAME_MAX = 200


def _node(node):
    return {"id": node.deck_id, "name": node.name, "collapsed": node.collapsed,
            "new": node.new_count, "learn": node.learn_count, "review": node.review_count,
            "cards": node.total_including_children, "filtered": node.filtered,
            "children": [_node(child) for child in node.children]}


def _name(args):
    name = kit.text(args, "name", NAME_MAX).strip()
    if not name or any(not part.strip() for part in name.split("::")):
        raise kit.Refused("bad_name", "A deck needs a name (A::B makes B inside A).")
    return name


def _deck(col, args):
    deck = kit.whole(args, "deck", 1)
    if not col.decks.have(deck):
        raise kit.Refused("no_deck", "There is no such deck (any more).")
    return deck


@kit.op("decks.tree")
def tree(engine, args):
    col = engine.need()
    root = col.sched.deck_due_tree()
    # the Default deck is not shown while it is empty and there are others
    shown = [child for child in root.children
             if not (child.deck_id == DEFAULT_DECK and len(root.children) > 1
                     and child.total_including_children == 0)]
    return {"decks": [_node(child) for child in shown],
            "due": {name: sum(getattr(child, name + "_count") for child in shown)
                    for name in ("new", "learn", "review")},
            "current": col.decks.get_current_id(),
            "studied": kit.plain(col.studied_today()),
            "cards": col.card_count(), "notes": col.note_count(),
            "undo": ops_study.undo_name(col)}


@kit.op("decks.names")
def names(engine, args):
    """Every deck a note can be put into, by its whole name."""
    col = engine.need()
    return {"decks": [{"id": deck.id, "name": deck.name} for deck in
                      col.decks.all_names_and_ids(skip_empty_default=False,
                                                  include_filtered=False)]}


@kit.op("decks.create")
def create(engine, args):
    col = engine.need()
    return {"deck": col.decks.add_normal_deck_with_name(_name(args)).id}


@kit.op("decks.rename")
def rename(engine, args):
    col = engine.need()
    col.decks.rename(_deck(col, args), _name(args))
    return {}


@kit.op("decks.collapse")
def collapse(engine, args):
    col = engine.need()
    col.decks.set_collapsed(deck_id=_deck(col, args), collapsed=kit.flag(args, "collapsed"),
                            scope=DeckCollapseScope.REVIEWER)
    return {}


@kit.op("decks.look")
def look(engine, args):
    """What deleting a deck would take along: asked before the delete."""
    col = engine.need()
    deck = _deck(col, args)
    inside = col.decks.deck_and_child_ids(deck)
    return {"deck": deck, "name": col.decks.name(deck), "decks": len(inside),
            "cards": col.decks.card_count(deck, include_subdecks=True),
            "filtered": bool(col.decks.is_filtered(deck))}


@kit.op("decks.remove")
def remove(engine, args):
    col = engine.need()
    return {"cards": col.decks.remove([_deck(col, args)]).count}
