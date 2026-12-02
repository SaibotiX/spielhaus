# rooms/hub2/app/ai/opkit.py — the pieces every op of the AI link shares
# (agent.py and the ops_*.py modules): Op (one row of the registry, with
# its help), Args (an op's arguments, checked by name and type with one
# plain sentence per refusal, never echoing a value) and Refused (the
# refusal an op raises: error code, sentence, HTTP status).


class Refused(Exception):
    """An op's refusal: `error` code, one `sentence`, HTTP `status`."""

    def __init__(self, error, sentence, status=400):
        super().__init__(error)
        self.error = error
        self.sentence = sentence
        self.status = status


class Op:
    """One op: its name, function run(ctx), the argument example shown by
    `hub help` (`usage`), a one-sentence summary, more lines of help, an
    example command, whether a pdf session may call it, its mode ("call",
    "upload" for --file, "file" for --out) and the argument names it
    takes."""

    def __init__(self, name, run, usage, summary, details=(), example="",
                 pdf=False, mode="call", keys=()):
        if mode not in ("call", "upload", "file"):
            raise ValueError(mode)
        self.name = name
        self.run = run
        self.usage = usage
        self.summary = summary
        self.details = tuple(details)
        self.example = example
        self.pdf = pdf
        self.mode = mode
        self.keys = tuple(keys)


_MISSING = object()


class Args:
    """The arguments of one call of `op`."""

    def __init__(self, op, values):
        self.op = op
        self.values = values

    def _bad(self, name, what):
        raise Refused("bad_args", "“%s” of %s must be %s; see `hub help %s`."
                      % (name, self.op.name, what, self.op.name))

    def only(self, keys):
        for name in self.values:
            if name not in keys:
                shown = name[:40] if isinstance(name, str) else "?"
                raise Refused("bad_args", "%s takes no argument “%s”; see "
                              "`hub help %s`." % (self.op.name, shown,
                                                  self.op.name))

    def has(self, name):
        return name in self.values

    def get(self, name, required):
        value = self.values.get(name, _MISSING)
        if value is _MISSING or value is None:
            if required:
                raise Refused("bad_args", "%s needs “%s”; see `hub help "
                              "%s`." % (self.op.name, name, self.op.name))
            return _MISSING
        return value

    def text(self, name, cap, required=True, default=""):
        """A text of at most `cap` characters; a required one may not be
        blank."""
        value = self.get(name, required)
        if value is _MISSING:
            return default
        if not isinstance(value, str) or len(value) > cap:
            self._bad(name, "a text of at most %d characters" % cap)
        if required and not value.strip():
            self._bad(name, "a text that is not empty")
        return value

    def whole(self, name, low, high, required=True, default=None):
        value = self.get(name, required)
        if value is _MISSING:
            return default
        if type(value) is not int or not low <= value <= high:
            self._bad(name, "a whole number from %d to %d" % (low, high))
        return value

    def flag(self, name, default=False):
        value = self.get(name, False)
        if value is _MISSING:
            return default
        if not isinstance(value, bool):
            self._bad(name, "true or false")
        return value

    def choice(self, name, choices, default):
        value = self.get(name, False)
        if value is _MISSING:
            return default
        if value not in choices:
            self._bad(name, "one of " + ", ".join(choices))
        return value

    def items(self, name, cap):
        """A list of 1 to `cap` items."""
        value = self.get(name, True)
        if not isinstance(value, list) or not 1 <= len(value) <= cap:
            self._bad(name, "a list of 1 to %d items" % cap)
        return value

    def raw(self, name, default=None):
        value = self.get(name, False)
        return default if value is _MISSING else value
