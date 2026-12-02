# rooms/anki/app/bridge/ops_notes.py — notes: the note types a note can be
# made of, reading one, adding, changing and deleting, and how a note that
# is not saved yet would look as a card. A field's content is HTML, as Anki
# keeps it; it is handed to the page as text for a text box and never shown
# as markup outside the shut-off frame.

import os

import kit
import render
from anki.decks import DeckId
from anki.notes import NoteFieldsCheckResult

FIELD_MAX = 200000               # characters of one field
TAG_MAX, TAGS_MAX = 100, 200
MEDIA_MAX = 64 * 1024 * 1024     # bytes of one file attached to a note


def _type(col, args):
    found = col.models.get(kit.whole(args, "type", 1))
    if found is None:
        raise kit.Refused("no_type", "There is no such note type (any more).")
    return found


def _fill(col, note, args):
    fields, tags = args.get("fields"), args.get("tags", [])
    if (not isinstance(fields, list) or len(fields) != len(note.fields)
            or any(not isinstance(value, str) or len(value) > FIELD_MAX for value in fields)):
        raise kit.Refused("bad_request", "The request was not understood (fields).")
    if (not isinstance(tags, list) or len(tags) > TAGS_MAX
            or any(not isinstance(tag, str) or not tag or len(tag) > TAG_MAX
                   or any(char.isspace() for char in tag) for tag in tags)):
        raise kit.Refused("bad_tags", "A tag is one word without blanks.")
    note.fields = list(fields)
    note.tags = col.tags.canonify(list(tags))


def _card_names(notetype, ords):
    if notetype["type"] == 1:
        return ["Cloze %d" % (ord_ + 1) for ord_ in ords]
    names = [template["name"] for template in notetype["tmpls"]]
    return [names[ord_] if ord_ < len(names) else "Card %d" % (ord_ + 1) for ord_ in ords]


@kit.op("notes.types")
def types(engine, args):
    """The note types, the decks, and where a new note starts."""
    col = engine.need()
    found = []
    for notetype in sorted(col.models.all(), key=lambda one: one["name"].casefold()):
        found.append({"id": notetype["id"], "name": notetype["name"],
                      "cloze": notetype["type"] == 1,
                      "fields": [{"name": field["name"], "rtl": bool(field.get("rtl"))}
                                 for field in notetype["flds"]],
                      "cards": [template["name"] for template in notetype["tmpls"]]})
    start = col.defaults_for_adding(current_review_card=None)
    decks = col.decks.all_names_and_ids(skip_empty_default=False, include_filtered=False)
    return {"types": found, "decks": [{"id": deck.id, "name": deck.name} for deck in decks],
            "start": {"type": start.notetype_id, "deck": start.deck_id},
            "tags": col.tags.all()}


@kit.op("notes.get")
def get(engine, args):
    col = engine.need()
    note = col.get_note(kit.whole(args, "note", 1))          # NotFoundError when it is gone
    notetype = note.note_type()
    cards = note.cards()
    names = _card_names(notetype, [card.ord for card in cards])
    return {"id": note.id, "type": {"id": notetype["id"], "name": notetype["name"],
                                    "cloze": notetype["type"] == 1},
            "fields": [{"name": field["name"], "value": note.fields[index],
                        "rtl": bool(field.get("rtl"))}
                       for index, field in enumerate(notetype["flds"])],
            "tags": list(note.tags),
            "cards": [{"id": card.id, "name": names[index],
                       "deck": col.decks.name(card.current_deck_id())}
                      for index, card in enumerate(cards)]}


@kit.op("notes.add")
def add(engine, args):
    col = engine.need()
    note = col.new_note(_type(col, args))
    _fill(col, note, args)
    deck = kit.whole(args, "deck", 1)
    if not col.decks.have(deck) or col.decks.is_filtered(deck):
        raise kit.Refused("no_deck", "Choose a deck that exists and is no filtered deck.")
    state = note.fields_check()
    if state == NoteFieldsCheckResult.EMPTY:
        raise kit.Refused("empty", "The first field is empty.")
    if state == NoteFieldsCheckResult.MISSING_CLOZE:
        raise kit.Refused("no_cloze", "This note type needs a gap: write {{c1::the hidden "
                          "words}} into a field.")
    if state == NoteFieldsCheckResult.DUPLICATE and not kit.flag(args, "again"):
        raise kit.Refused("duplicate", "A note with this first field exists already.")
    col.add_note(note, DeckId(deck))
    return {"note": note.id, "cards": len(note.card_ids())}


@kit.op("notes.update")
def update(engine, args):
    col = engine.need()
    note = col.get_note(kit.whole(args, "note", 1))
    _fill(col, note, args)
    col.update_note(note)
    return {"note": note.id, "cards": len(note.card_ids())}


@kit.op("notes.remove")
def remove(engine, args):
    col = engine.need()
    return {"cards": col.remove_notes(kit.numbers(args, "notes")).count}


@kit.op("notes.preview")
def preview(engine, args):
    """A note as it stands in the page's text boxes, shown as one of its
    cards without saving anything."""
    col = engine.need()
    if "note" in args:
        note = col.get_note(kit.whole(args, "note", 1))
    else:
        note = col.new_note(_type(col, args))
    _fill(col, note, args)
    notetype = note.note_type()
    most = max(1, len(note.cloze_numbers_in_fields())) if notetype["type"] == 1 \
        else len(notetype["tmpls"])
    ord_ = kit.whole(args, "ord", 0, 499)
    if notetype["type"] == 1:
        numbers = sorted(note.cloze_numbers_in_fields()) or [1]
        ord_ = numbers[min(ord_, len(numbers) - 1)] - 1
    else:
        ord_ = min(ord_, most - 1)
    card = note.ephemeral_card(ord_, fill_empty=True)
    return dict(render.sides(col, card), sides=most)


@kit.op("notes.attach")
def attach(engine, args):
    """A file the page sent, put into the collection's media under a name
    Anki chooses (the wanted one, or one beside it when that is taken)."""
    col = engine.need()
    folder = os.path.realpath(os.path.join(engine.data_dir, "uploads"))
    path = os.path.realpath(kit.text(args, "path", 400, 1))
    if os.path.dirname(path) != folder or not os.path.isfile(path):
        raise kit.Refused("bad_request", "The request was not understood (path).")
    try:
        if os.path.getsize(path) > MEDIA_MAX:
            raise kit.Refused("too_large", "The file is too large for a note.")
        with open(path, "rb") as handle:
            data = handle.read()
    finally:
        os.remove(path)
    wanted = os.path.basename(kit.text(args, "name", 200, 1).replace("\\", "/")) or "file"
    return {"name": col.media.write_data(wanted, data)}
