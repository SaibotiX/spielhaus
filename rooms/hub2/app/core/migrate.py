# rooms/hub2/app/core/migrate.py — the per-feature migration runner.
#
# Every feature owns a forward-only list of schema steps (Feature.
# migrations): callables taking a write transaction, or Step objects for a
# step that must run with the foreign key checks off (a table rebuild).
# The version of feature <name> is the number of steps applied, stored in
# `meta` under "schema:<name>" in the same transaction as the step, so a
# step and its version are never one without the other. Append, never
# edit a released step. A database whose stored version is above the
# number of steps the code has is refused: it was written by newer code.
# Core goes first: its step 1 makes `meta` itself, `sessions` and
# `settings`.

from core import db as dbmod


class Step:
    """A migration step with options; a plain callable is a Step with the
    defaults."""

    def __init__(self, apply, foreign_keys_off=False):
        self.apply = apply
        self.foreign_keys_off = foreign_keys_off


class NewerDatabase(RuntimeError):
    """The database holds a schema version this code does not know."""


def _core_1(tx):
    tx.execute("CREATE TABLE meta ("
               " key TEXT PRIMARY KEY,"
               " value TEXT NOT NULL)")
    tx.execute("CREATE TABLE sessions ("
               " token_sha256 TEXT PRIMARY KEY,"
               " created TEXT NOT NULL,"
               " last_seen TEXT NOT NULL,"
               " issued TEXT NOT NULL)")
    tx.execute("CREATE TABLE settings ("
               " key TEXT PRIMARY KEY,"
               " value TEXT NOT NULL)")


# Core's own steps (core/__init__.py hands them to its Feature).
CORE = [_core_1]


def _as_step(step):
    return step if isinstance(step, Step) else Step(step)


def version(database, name):
    """The stored schema version of feature `name` (0 before its first
    step, and before `meta` exists)."""
    row = database.one("SELECT name FROM sqlite_master "
                       "WHERE type = 'table' AND name = 'meta'")
    if row is None:
        return 0
    return int(database.meta_get(dbmod.SCHEMA_PREFIX + name, "0"))


def migrate_feature(database, name, steps):
    """Apply the steps of one feature above its stored version, one
    transaction each; returns the version reached."""
    steps = [_as_step(step) for step in steps]
    current = version(database, name)
    if current > len(steps):
        raise NewerDatabase("the schema of %s is newer than the code" % name)
    for number in range(current + 1, len(steps) + 1):
        step = steps[number - 1]
        with database.write(foreign_keys_off=step.foreign_keys_off) as tx:
            step.apply(tx)
            dbmod.meta_set_tx(tx, dbmod.SCHEMA_PREFIX + name, str(number))
    return len(steps)


def migrate(database, features):
    """Bring every feature's schema up to date, in feature order (core
    first); returns {name: version}. Every feature is checked for a newer
    database before any step runs, so a refusal changes nothing."""
    for feature in features:
        if version(database, feature.name) > len(feature.migrations):
            raise NewerDatabase("the schema of %s is newer than the code"
                                % feature.name)
    reached = {}
    for feature in features:
        reached[feature.name] = migrate_feature(database, feature.name,
                                                feature.migrations)
    return reached
