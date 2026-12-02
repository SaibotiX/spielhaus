# rooms/anki/app/bridge/ops_browse.py — looking through the collection: a
# search in Anki's own search language, its hits as rows (written by Anki
# itself, as the desktop program's browser shows them), a card's sides for a
# look at it, and the browser's actions on the chosen cards.
#
# The browser lists cards or notes. Which of the two is a setting of the
# collection that Anki's own row writer reads, so it is changed here only
# when the page asks for the other kind than the collection has.

import re

import kit
import render
from anki.collection import Config
from anki.scheduler.base import ScheduleCardsAsNew
from anki.utils import ids2str

CARD_COLUMNS = ["noteFld", "template", "cardDue", "deck"]
NOTE_COLUMNS = ["noteFld", "note", "noteTags", "noteMod"]
CELL_MAX = 300                   # characters of one cell that are sent
PAGE_MAX = 200
DUE_RE = re.compile(r"\d{1,4}(-\d{1,4})?!?")


def _labels(col, keys, notes):
    found = {column.key: column for column in col.all_browser_columns()}
    return [kit.plain((found[key].notes_mode_label if notes else found[key].cards_mode_label)
                      if key in found else key) for key in keys]


@kit.op("browse.search")
def search(engine, args):
    col = engine.need()
    query = kit.text(args, "query", 2000)
    offset = kit.whole(args, "offset", 0)
    limit = kit.whole(args, "limit", 1, PAGE_MAX)
    kept = col.get_config_bool(Config.Bool.BROWSER_TABLE_SHOW_NOTES_MODE)
    notes = args.get("notes")
    if notes is None:
        notes = kept
    elif type(notes) is not bool:
        raise kit.Refused("bad_request", "The request was not understood (notes).")
    elif notes != kept:
        col.set_config_bool(Config.Bool.BROWSER_TABLE_SHOW_NOTES_MODE, notes)
    # order=True: sorted as the collection's own browser was sorted last
    ids = col.find_notes(query, order=True) if notes else col.find_cards(query, order=True)
    page = list(ids[offset:offset + limit])
    keys = NOTE_COLUMNS if notes else CARD_COLUMNS
    col._backend.set_active_browser_columns(keys)
    if notes:
        first = dict(col.db.all("select nid, min(id) from cards where nid in %s group by nid"
                                % ids2str(page)))
        pairs = {ident: (ident, first.get(ident, 0)) for ident in page}
    else:
        pairs = {card: (note, card) for card, note in
                 col.db.all("select id, nid from cards where id in %s" % ids2str(page))}
    rows = []
    for ident in page:
        row = col._backend.browser_row_for_id(ident)
        note, card = pairs.get(ident, (0, 0))
        rows.append({"id": ident, "note": note, "card": card, "color": row.color,
                     "cells": [kit.plain(cell.text)[:CELL_MAX] for cell in row.cells]})
    return {"notes": notes, "total": len(ids), "offset": offset, "rows": rows,
            "columns": _labels(col, keys, notes)}


@kit.op("cards.render")
def card(engine, args):
    """A card's two sides for a look at it (no sound is played unasked)."""
    col = engine.need()
    found = col.get_card(kit.whole(args, "card", 1))
    return dict(render.sides(col, found), id=found.id, note=found.nid, flag=found.user_flag())


@kit.op("cards.act")
def act(engine, args):
    """One of the browser's actions on the chosen cards, or on every card of
    the chosen notes."""
    col = engine.need()
    action = kit.text(args, "action", 20)
    if "notes" in args:
        cards = col.db.list("select id from cards where nid in %s"
                            % ids2str(kit.numbers(args, "notes")))
    else:
        cards = kit.numbers(args, "cards")
    if not cards:
        raise kit.Refused("nothing", "None of these cards is there any more.")
    if action == "suspend":
        col.sched.suspend_cards(cards)
    elif action == "unsuspend":
        col.sched.unsuspend_cards(cards)
    elif action == "bury":
        col.sched.bury_cards(cards)
    elif action == "unbury":
        col.sched.unbury_cards(cards)
    elif action == "flag":
        col.set_user_flag_for_cards(kit.whole(args, "value", 0, 7), cards)
    elif action == "deck":
        deck = kit.whole(args, "value", 1)
        if not col.decks.have(deck) or col.decks.is_filtered(deck):
            raise kit.Refused("no_deck", "Choose a deck that exists and is no filtered deck.")
        col.set_deck(cards, deck)
    elif action == "forget":
        col.sched.schedule_cards_as_new(cards, restore_position=True, reset_counts=False,
                                        context=ScheduleCardsAsNew.Context.BROWSER)
    elif action == "due":
        days = kit.text(args, "value", 12, 1)
        if not DUE_RE.fullmatch(days):
            raise kit.Refused("bad_days", "Write the days as a number (3) or a range (3-7).")
        col.sched.set_due_date(cards, days)
    elif action == "delete":
        notes = col.db.list("select distinct nid from cards where id in %s" % ids2str(cards))
        return {"cards": col.remove_notes(notes).count, "notes": len(notes)}
    else:
        raise kit.Refused("bad_request", "The request was not understood (action).")
    return {"cards": len(cards)}


@kit.op("cards.count")
def count(engine, args):
    """How many notes and cards a delete of the chosen ones would take:
    asked before the delete. A note goes with all of its cards."""
    col = engine.need()
    if "notes" in args:
        notes = kit.numbers(args, "notes")
    else:
        notes = col.db.list("select distinct nid from cards where id in %s"
                            % ids2str(kit.numbers(args, "cards")))
    cards = col.db.scalar("select count() from cards where nid in %s" % ids2str(notes))
    return {"notes": len(notes), "cards": cards or 0}
