# rooms/hub2/app/files/schema.py — the files feature's tables, as its
# forward-only migration steps (append, never edit a released step).
#
# folders: a tree; `parent` NULL is the root. Siblings never share a name:
# UNIQUE (parent, name) for folders with a parent, and a unique index on
# (ifnull(parent, 0), name) so the root counts as one parent too. A folder
# that still has folders or documents cannot be deleted (RESTRICT): the
# recursive delete removes what is inside first.
# documents: the file's title, folder, note, its last version number
# (never reused) and its place among the files of its folder.
# document_versions: one row per version; `document` goes with its
# document (CASCADE); the stored file is documents/<sha256>.<ext>.

def _files_1(tx):
    tx.execute("CREATE TABLE folders ("
               " id INTEGER PRIMARY KEY,"
               " parent INTEGER NULL REFERENCES folders (id)"
               "  ON DELETE RESTRICT,"
               " name TEXT NOT NULL,"
               " position INTEGER NOT NULL DEFAULT 0,"
               " created TEXT NOT NULL,"
               " UNIQUE (parent, name))")
    tx.execute("CREATE UNIQUE INDEX folders_one_root ON folders "
               "(ifnull(parent, 0), name)")
    tx.execute("CREATE TABLE documents ("
               " id INTEGER PRIMARY KEY,"
               " title TEXT NOT NULL,"
               " folder INTEGER NULL REFERENCES folders (id)"
               "  ON DELETE RESTRICT,"
               " note TEXT NOT NULL DEFAULT '',"
               " last_number INTEGER NOT NULL DEFAULT 0,"
               " position INTEGER NOT NULL DEFAULT 0,"
               " created TEXT NOT NULL,"
               " updated TEXT NOT NULL)")
    tx.execute("CREATE INDEX documents_folder ON documents (folder)")
    tx.execute("CREATE TABLE document_versions ("
               " id INTEGER PRIMARY KEY,"
               " document INTEGER NOT NULL REFERENCES documents (id)"
               "  ON DELETE CASCADE,"
               " number INTEGER NOT NULL,"
               " sha256 TEXT NOT NULL,"
               " ext TEXT NOT NULL,"
               " ctype TEXT NOT NULL,"
               " size INTEGER NOT NULL,"
               " origin TEXT NOT NULL CHECK (origin IN ('upload', 'viewer',"
               "  'restore', 'pages', 'text', 'unpack', 'dump')),"
               " restored_from INTEGER NULL,"
               " created TEXT NOT NULL,"
               " description TEXT NOT NULL DEFAULT '',"
               " after_page INTEGER NULL,"
               " inserted INTEGER NULL,"
               " UNIQUE (document, number))")
    tx.execute("CREATE INDEX document_versions_file ON document_versions "
               "(sha256, ext)")


MIGRATIONS = [_files_1]
