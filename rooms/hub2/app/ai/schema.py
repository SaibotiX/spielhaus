# rooms/hub2/app/ai/schema.py — the AI feature's table and its migration.
#
# ai_sessions: one row per terminal session the hub started in the AI
# room: `name` ("hub" or "pdf-<document id>"), `token` (the SHA-256 hex
# of the session's bearer token; the token itself is never stored),
# `kind` ("hub" or "pdf"), `document` (the PDF of a pdf session; the row
# goes with its document by the cascade, so a reused id never inherits a
# session) and `created`. The table is never exported: a token hash is a
# credential.


def _step_1(tx):
    tx.execute("CREATE TABLE ai_sessions ("
               " name TEXT PRIMARY KEY,"
               " token TEXT NOT NULL UNIQUE,"
               " kind TEXT NOT NULL CHECK (kind IN ('hub', 'pdf')),"
               " document INTEGER NULL REFERENCES documents (id)"
               "  ON DELETE CASCADE,"
               " created TEXT NOT NULL)")


MIGRATIONS = [_step_1]
