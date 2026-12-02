# rooms/hub2/app/pemacs/schema.py — the tables of Pemacs and their export.
# Each row belongs to a document of the files feature and goes with it
# (ON DELETE CASCADE); the pemacs feature comes after files in
# app/features.py, so `documents` exists when these steps run. Append
# steps, never edit a released one.
#   pemacs_files    one JSON state per document with its revision
#   viewer_layouts  the split screen of one document


def _step_1(tx):
    tx.execute("CREATE TABLE pemacs_files ("
               " document INTEGER PRIMARY KEY REFERENCES documents (id)"
               " ON DELETE CASCADE,"
               " data TEXT NOT NULL,"
               " rev INTEGER NOT NULL,"
               " updated TEXT NOT NULL)")
    tx.execute("CREATE TABLE viewer_layouts ("
               " document INTEGER PRIMARY KEY REFERENCES documents (id)"
               " ON DELETE CASCADE,"
               " layout TEXT NOT NULL,"
               " updated TEXT NOT NULL)")


MIGRATIONS = [_step_1]


def export(db):
    """The two tables for GET /hub/api/export.json."""
    return {
        "pemacs_files": db.dicts("SELECT document, data, rev, updated FROM "
                                 "pemacs_files ORDER BY document"),
        "viewer_layouts": db.dicts("SELECT document, layout, updated FROM "
                                   "viewer_layouts ORDER BY document"),
    }
