# rooms/anki/app/bridge/ops_files.py — what comes in and goes out as a file:
# a deck package (.apkg) is merged into the collection, a collection package
# (.colpkg, also one of Anki's own backups) takes its place, a deck or the
# whole collection is written out, a backup is made, and the collection is
# checked. All of it is Anki's own code; this file only calls it.
#
# The house has no backup of its own. So before the collection is replaced
# (a collection package, a backup put back, a download of everything from
# AnkiWeb in ops_sync.py) Anki's own backup is made first, and the replacing
# does not start when that fails. A path is only ever taken from the room's
# own folders for uploads, exports and backups.

import os
import re

import kit
from anki.collection import (DeckIdLimit, ExportAnkiPackageOptions, ImportAnkiPackageOptions,
                             ImportAnkiPackageRequest)
from anki.import_export_pb2 import ImportAnkiPackageUpdateCondition as Condition

BACKUP_RE = re.compile(r"backup-[0-9]{4}-[0-9]{2}-[0-9]{2}-[0-9]{2}\.[0-9]{2}\.[0-9]{2}\.colpkg")
CONDITIONS = {"newer": Condition.IMPORT_ANKI_PACKAGE_UPDATE_CONDITION_IF_NEWER,
              "always": Condition.IMPORT_ANKI_PACKAGE_UPDATE_CONDITION_ALWAYS,
              "never": Condition.IMPORT_ANKI_PACKAGE_UPDATE_CONDITION_NEVER}
LOG_PARTS = ("new", "updated", "duplicate", "conflicting", "first_field_match",
             "missing_notetype", "missing_deck", "empty_first_field")


def inside(engine, folder, path, must_exist=True):
    """`path` when it lies directly in the room's folder `folder`."""
    base = os.path.realpath(os.path.join(engine.data_dir, folder))
    real = os.path.realpath(path)
    if os.path.dirname(real) != base or (must_exist and not os.path.isfile(real)):
        raise kit.Refused("bad_request", "The request was not understood (path).")
    return real


def backup_first(engine):
    """Anki's own backup of the collection as it is now; raises when it
    could not be made (nothing is replaced then)."""
    engine.need().create_backup(backup_folder=engine.backups, force=True,
                                wait_for_completion=True)


def replace_collection(engine, package):
    """Put a collection package in the collection's place and open it."""
    backup_first(engine)
    col = engine.need()
    media_folder, media_db = col.media.dir(), col.media.dir() + ".db2"
    col.close()
    try:
        engine.backend.import_collection_package(col_path=engine.path, backup_path=package,
                                                 media_folder=media_folder, media_db=media_db)
    finally:
        engine.col = None
        engine.open()                   # the new one, or the old one after a failure
    return {"replaced": True, "notes": engine.need().note_count(),
            "cards": engine.need().card_count()}


@kit.op("files.import")
def import_package(engine, args):
    path = inside(engine, "uploads", kit.text(args, "path", 400, 1))
    try:
        if kit.flag(args, "replace"):
            return replace_collection(engine, path)
        col = engine.need()
        condition = lambda name: CONDITIONS.get(args.get(name, "newer"), CONDITIONS["newer"])
        options = ImportAnkiPackageOptions(
            merge_notetypes=kit.flag(args, "merge_notetypes"),
            update_notes=condition("update_notes"),
            update_notetypes=condition("update_notetypes"),
            with_scheduling=kit.flag(args, "with_scheduling", True),
            with_deck_configs=kit.flag(args, "with_deck_configs", True))
        log = col.import_anki_package(
            ImportAnkiPackageRequest(package_path=path, options=options)).log
        return {"replaced": False, "found": log.found_notes,
                "log": {part: len(getattr(log, part)) for part in LOG_PARTS}}
    finally:
        if os.path.isfile(path):
            os.remove(path)


@kit.op("files.export")
def export_deck(engine, args):
    """A deck (or, with deck 0, every deck) as a deck package."""
    col = engine.need()
    out = inside(engine, "exports", kit.text(args, "out", 400, 1), must_exist=False)
    deck = kit.whole(args, "deck", 0)
    if deck and not col.decks.have(deck):
        raise kit.Refused("no_deck", "There is no such deck (any more).")
    options = ExportAnkiPackageOptions(with_scheduling=kit.flag(args, "with_scheduling", True),
                                       with_deck_configs=kit.flag(args, "with_scheduling", True),
                                       with_media=kit.flag(args, "with_media", True),
                                       legacy=False)
    notes = col.export_anki_package(out_path=out, options=options,
                                    limit=DeckIdLimit(deck) if deck else None)
    return {"notes": notes}


@kit.op("files.export_all")
def export_collection(engine, args):
    """The whole collection as a collection package. Anki closes the
    collection for it; it is opened again afterwards."""
    col = engine.need()
    out = inside(engine, "exports", kit.text(args, "out", 400, 1), must_exist=False)
    notes = col.note_count()
    try:
        col.export_collection_package(out, kit.flag(args, "with_media", True), False)
    finally:
        engine.col = None
        engine.open()
    return {"notes": notes}


@kit.op("backups.make")
def backup(engine, args):
    """Anki's own backup. Without `force` Anki makes one only when the
    collection changed and the last one is old enough (its own setting)."""
    made = engine.need().create_backup(backup_folder=engine.backups,
                                       force=kit.flag(args, "force"),
                                       wait_for_completion=True)
    return {"made": bool(made)}


@kit.op("backups.restore")
def restore(engine, args):
    name = kit.text(args, "name", 80, 1)
    if not BACKUP_RE.fullmatch(name):
        raise kit.Refused("bad_request", "The request was not understood (name).")
    return replace_collection(engine, inside(engine, "backups",
                                             os.path.join(engine.backups, name)))


@kit.op("check.database")
def check(engine, args):
    report, fine = engine.need().fix_integrity()
    return {"fine": bool(fine), "report": kit.plain(report)[:20000]}
