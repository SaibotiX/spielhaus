# rooms/world/app/game/options.py — what the player chose in the options,
# kept across visits. Which options there are is not written here: each part
# of the room declares its own at the start (the game's own "ai" in
# game/routes.py, a game's in its package under games/), so a new game
# brings its options along and nothing here changes.
#
# There are two kinds. A flag is yes or no (the page sends true or false).
# A choice names one thing by its id (an e-book), or "" for none; whoever
# declares it says which ids it takes and may be told when it changed.

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS options (name TEXT PRIMARY KEY, value TEXT NOT NULL)",
)


class BadOption(Exception):
    """A value an option does not take: `status`, a `code` and a `sentence`
    for the player."""

    def __init__(self, status, code, sentence):
        super().__init__(code)
        self.status = status
        self.code = code
        self.sentence = sentence


class Options:
    def __init__(self, store):
        store.ensure(SCHEMA)
        self._store = store
        self._flags = {}              # name -> default (True or False)
        self._choices = {}            # name -> (check, changed)

    def flag(self, name, default):
        """Declare a yes/no option."""
        self._flags[name] = default

    def choice(self, name, check, changed=None):
        """Declare an option that names one thing. check(value) raises
        BadOption for an id it does not take ("" is always taken);
        changed(value) is called after a new value was stored."""
        self._choices[name] = (check, changed)

    def get(self, name):
        """The option as the page sees it: True or False, or a text."""
        row = self._store.one("SELECT value FROM options WHERE name = ?", (name,))
        if name in self._flags:
            return row["value"] == "on" if row is not None else self._flags[name]
        if name not in self._choices:
            raise KeyError(name)
        return row["value"] if row is not None else ""

    def set(self, name, value):
        """Store one option: True or False for a flag, a text for a choice
        (not checked here; put() checks)."""
        if name in self._flags:
            value = "on" if value else "off"
        elif name not in self._choices:
            raise KeyError(name)
        with self._store.tx() as tx:
            tx.execute("INSERT INTO options (name, value) VALUES (?, ?)"
                       " ON CONFLICT (name) DO UPDATE SET value = excluded.value", (name, value))

    def put(self, values):
        """Store what the page sent: {name: value}. All of it is checked
        before any of it is stored; raises BadOption."""
        names = sorted(list(self._flags) + list(self._choices))
        if set(values) - set(names):
            raise BadOption(400, "bad_request", "Only %s can be set." % ", ".join(names))
        for name, value in values.items():
            if name in self._flags:
                if not isinstance(value, bool):
                    raise BadOption(400, "bad_request", "%s must be true or false." % name)
            elif not isinstance(value, str):
                raise BadOption(400, "bad_request", "%s must be a text." % name)
            elif value:
                self._choices[name][0](value)
        for name, value in values.items():
            self.set(name, value)
            if name in self._choices and self._choices[name][1] is not None:
                self._choices[name][1](value)

    def all(self):
        """Every option as the page sees it."""
        return {name: self.get(name) for name in list(self._flags) + list(self._choices)}

    def ai(self):
        """May the AI be used? (Declared by game/routes.py.)"""
        return self.get("ai")
