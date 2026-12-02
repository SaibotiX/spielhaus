# rooms/hub2/app/dump/schema.py — the dump import's tables, as its
# forward-only migration steps (append, never edit a released step).
#
# dumps: one pile the user dropped. `state` open (files still coming in),
# planned (the user saved the plan or a proposal sorted a row), applying (an
# apply is running or stopped half-way), done (everything applied, the
# staging removed) or discarded (staging removed, nothing applied).
# `target_folder` is the base folder path ("Inbox", "A / B"; '' the top),
# `keep_folders` whether the pile's own folders are kept below it,
# `calendar` the calendar slug found dates go to ('' the default),
# `counts` JSON: {"refused": [[name, sentence], ...]} of the uploads the
# hub did not take.
# dump_items: one file of the pile. `relpath` is its own folders inside
# the pile ("A/B", cleaned names), `name` its file name, `kind` the
# ending it is stored with ("pdf", "txt"; "ics" for a calendar file the
# files feature does not store), `storable` whether the files feature
# takes it, `cal_kind` "ics"/"csv" when it is a calendar file and
# `cal_entries` how many entries it holds. `staged` is the random file
# name under dump/<id>/, never the uploaded name. The plan: `folder_text`
# (the target path "A / B", '' the top), `title` (the final name without
# its ending), `action` file|calendar|skip. `state` staged|planned|
# applied|failed, `error` the failure's sentence, `ai` JSON of the stored
# proposal ({reason, notes}) or NULL while none came, `result` JSON of
# what the apply did ({document, folder} or {added, existing}).
# dump_dates: the entries a proposal found in a file, tick-able.

def _dump_1(tx):
    tx.execute("CREATE TABLE dumps ("
               " id INTEGER PRIMARY KEY,"
               " name TEXT NOT NULL,"
               " state TEXT NOT NULL CHECK (state IN ('open', 'planned',"
               "  'applying', 'done', 'discarded')),"
               " target_folder TEXT NOT NULL DEFAULT '',"
               " keep_folders INTEGER NOT NULL DEFAULT 1,"
               " calendar TEXT NOT NULL DEFAULT '',"
               " created TEXT NOT NULL,"
               " updated TEXT NOT NULL,"
               " counts TEXT NOT NULL DEFAULT '{}')")
    tx.execute("CREATE TABLE dump_items ("
               " id INTEGER PRIMARY KEY,"
               " dump INTEGER NOT NULL REFERENCES dumps (id)"
               "  ON DELETE CASCADE,"
               " relpath TEXT NOT NULL DEFAULT '',"
               " name TEXT NOT NULL,"
               " size INTEGER NOT NULL,"
               " kind TEXT NOT NULL,"
               " storable INTEGER NOT NULL DEFAULT 1,"
               " cal_kind TEXT NOT NULL DEFAULT '',"
               " cal_entries INTEGER NOT NULL DEFAULT 0,"
               " sha256 TEXT NOT NULL,"
               " staged TEXT NOT NULL,"
               " folder_text TEXT NOT NULL DEFAULT '',"
               " title TEXT NOT NULL,"
               " action TEXT NOT NULL CHECK (action IN ('file', 'calendar',"
               "  'skip')),"
               " state TEXT NOT NULL CHECK (state IN ('staged', 'planned',"
               "  'applied', 'failed')),"
               " reason TEXT NOT NULL DEFAULT '',"
               " ai TEXT NULL,"
               " error TEXT NOT NULL DEFAULT '',"
               " result TEXT NOT NULL DEFAULT '')")
    tx.execute("CREATE INDEX dump_items_dump ON dump_items (dump)")
    tx.execute("CREATE TABLE dump_dates ("
               " id INTEGER PRIMARY KEY,"
               " item INTEGER NOT NULL REFERENCES dump_items (id)"
               "  ON DELETE CASCADE,"
               " title TEXT NOT NULL,"
               " day TEXT NOT NULL,"
               " start TEXT NOT NULL DEFAULT '',"
               " \"end\" TEXT NOT NULL DEFAULT '',"
               " all_day INTEGER NOT NULL DEFAULT 0,"
               " place TEXT NOT NULL DEFAULT '',"
               " notes TEXT NOT NULL DEFAULT '',"
               " chosen INTEGER NOT NULL DEFAULT 1,"
               " uid TEXT NOT NULL DEFAULT '')")
    tx.execute("CREATE INDEX dump_dates_item ON dump_dates (item)")


MIGRATIONS = [_dump_1]


def export(db):
    """The dump tables for GET /hub/api/export.json."""
    return {
        "dumps": db.dicts("SELECT * FROM dumps ORDER BY id"),
        "dump_items": db.dicts("SELECT * FROM dump_items ORDER BY id"),
        "dump_dates": db.dicts("SELECT * FROM dump_dates ORDER BY id"),
    }
