# rooms/butler/app/core/opkit.py — the pieces every errand shares: Op (one
# row of the registry, with its help), Args (an errand's arguments, checked
# by name and type with one plain sentence per refusal, never echoing a
# value) and Refused (the refusal an errand raises: error code, sentence,
# HTTP status). It follows the shape of the hub's opkit (rooms/hub2/app/ai/
# opkit.py), so Claude meets one shape of help and refusal in both
# commands; the two files are separate copies and differ in details.


class Refused(Exception):
    """An errand's refusal: `error` code, one `sentence`, HTTP `status`."""

    def __init__(self, error, sentence, status=400):
        super().__init__(error)
        self.error = error
        self.sentence = sentence
        self.status = status


class Op:
    """One errand: its name ("<room>.<verb>", or a bare word for the
    butler's own), the function run(ctx), the argument example shown by
    `butler help` (`usage`), a one-sentence summary, more lines of help, an
    example command and the argument names it takes."""

    def __init__(self, name, run, usage, summary, details=(), example="",
                 keys=()):
        self.name = name
        self.run = run
        self.usage = usage
        self.summary = summary
        # one line written without its comma is one line, not its letters
        self.details = (details,) if isinstance(details, str) else tuple(details)
        self.example = example
        self.keys = tuple(keys)

    @property
    def room(self):
        """The room an errand belongs to ("" for the butler's own)."""
        return self.name.partition(".")[0] if "." in self.name else ""


_MISSING = object()
# what the refusal of an argument called "timeout" adds (a wait's ten minutes
# belong to the terminal's timeout, not to the errand)
TIME_LIMIT = (" A time limit is set on the terminal command (the timeout of "
              "the tool that runs it; ten minutes for a wait), never in an "
              "errand's arguments.")


class Args:
    """The arguments of one call of `op`."""

    def __init__(self, op, values):
        self.op = op
        self.values = values

    def _bad(self, name, what):
        raise Refused("bad_args", "“%s” of %s must be %s; see `butler help "
                      "%s`." % (name, self.op.name, what, self.op.name))

    def only(self, keys):
        """Refuse a call that names an argument the errand does not take.
        The name that was typed is the caller's own text (any words, a
        title), and a refusal never repeats what it refuses: it says which of
        the arguments it is by its place, and names the ones the errand takes,
        which is what a slip of the finger needs."""
        for place, name in enumerate(self.values, 1):
            if name not in keys:
                takes = ("it takes %s" % ", ".join("“%s”" % key for key in keys)
                         if keys else "it takes none")
                raise Refused("bad_args", "%s does not know argument %d of "
                              "the %d given; %s. See `butler help %s`.%s" % (
                                  self.op.name, place, len(self.values), takes,
                                  self.op.name,
                                  TIME_LIMIT if name == "timeout" else ""))

    def has(self, name):
        return self.values.get(name) is not None

    def get(self, name, required):
        value = self.values.get(name, _MISSING)
        if value is _MISSING or value is None:
            if required:
                raise Refused("bad_args", "%s needs “%s”; see `butler help "
                              "%s`." % (self.op.name, name, self.op.name))
            return _MISSING
        return value

    def text(self, name, cap, required=True, default=""):
        """A text of at most `cap` characters; a required one may not be
        blank. Control characters are refused."""
        value = self.get(name, required)
        if value is _MISSING:
            return default
        if not isinstance(value, str) or len(value) > cap:
            self._bad(name, "a text of at most %d characters" % cap)
        if any(ord(char) < 32 or 127 <= ord(char) < 160 for char in value):
            self._bad(name, "a text without control characters")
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
        if not isinstance(value, str) or value not in choices:
            self._bad(name, "one of " + ", ".join(choices))
        return value

    def items(self, name, cap, required=True):
        """A list of 1 to `cap` items ([] when left out and not required)."""
        value = self.get(name, required)
        if value is _MISSING:
            return []
        if not isinstance(value, list) or not 1 <= len(value) <= cap:
            self._bad(name, "a list of 1 to %d items" % cap)
        return value

    def raw(self, name, default=None):
        value = self.get(name, False)
        return default if value is _MISSING else value
