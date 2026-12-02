# rooms/hub2/app/core/settings.py — the user's Settings values.
#
# A feature lists its values as Definition rows (Feature.settings). The
# loader binds each to its feature, so a value is stored in the `settings`
# table under "<feature>.<key>" and one feature never reads another's.
# Kinds: switch ("on"/"off"), choice (one of `choices`, shown with
# `choice_labels`), time ("HH:MM"), int (`min` to `max`), text (one
# normalised line of at most `max` characters) and json ("" or JSON of at
# most `max` characters; its shape is checked by the owning feature;
# never drawn).
# A definition with live=False is stored and read but not drawn on the
# Settings page, and a Settings save leaves it as it is.
#
# One storage rule for every save: a value equal to its default leaves no
# row. A save checks every value first and stores nothing when one is
# wrong; each wrong value gets one sentence naming its label and range.
# Reading a stored value that no longer validates (a later version took a
# choice away) gives the default; nothing is written.

import json
import re
import unicodedata

KINDS = ("switch", "choice", "time", "int", "text", "json")
_KEY_RE = re.compile(r"[a-z][a-z0-9_]{0,39}")
_TIME_RE = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")


class Definition:
    """One Settings value of a feature."""

    def __init__(self, key, kind, default, label, hint="", choices=(),
                 choice_labels=None, min=0, max=None, live=True):
        if not _KEY_RE.fullmatch(key or ""):
            raise ValueError("bad settings key %r" % (key,))
        if kind not in KINDS:
            raise ValueError("bad settings kind %r" % (kind,))
        if kind in ("int", "text", "json") and max is None:
            raise ValueError("settings value %s needs a max" % key)
        self.key = key
        self.kind = kind
        self.default = default
        self.label = label
        self.hint = hint
        self.choices = tuple(choices)
        self.choice_labels = dict(choice_labels or {})
        self.min = min
        self.max = max
        self.live = live and kind != "json"
        self.feature = None           # set by bind() when the feature loads
        if self.validate(default) != default:
            raise ValueError("the default of %s does not validate" % key)

    def bind(self, feature):
        """Tie the definition to its feature (once)."""
        if self.feature not in (None, feature):
            raise ValueError("settings value %s belongs to %s"
                             % (self.key, self.feature))
        self.feature = feature

    @property
    def stored_key(self):
        """The row's key: "<feature>.<key>"."""
        if self.feature is None:
            raise ValueError("settings value %s has no feature" % self.key)
        return self.feature + "." + self.key

    def validate(self, text):
        """The stored text for a submitted value, or None when invalid."""
        if not isinstance(text, str):
            return None
        kind = self.kind
        if kind == "switch":
            return "on" if text == "on" else "off"
        if kind == "choice":
            return text if text in self.choices else None
        if kind == "time":
            return text if _TIME_RE.fullmatch(text) else None
        if kind == "int":
            if not re.fullmatch(r"-?[0-9]{1,9}", text):
                return None
            number = int(text)
            if number < self.min or number > self.max:
                return None
            return str(number)
        if kind == "text":
            text = unicodedata.normalize("NFC", text)
            bad = any(unicodedata.category(c) in ("Cc", "Zl", "Zp")
                      for c in text)
            return None if bad or len(text) > self.max else text
        if len(text) > self.max:              # json: "" or JSON
            return None
        try:
            json.loads(text or "0")
        except (ValueError, RecursionError):
            return None
        return text

    def choice_label(self, choice):
        """The words a choice is shown with (the value itself without)."""
        return self.choice_labels.get(choice, choice)

    def range_text(self):
        """The allowed values in words, or ""."""
        if self.kind == "int":
            return "a whole number from %d to %d" % (self.min, self.max)
        if self.kind == "time":
            return "a time such as 07:30"
        if self.kind == "choice":
            words = [self.choice_label(c) for c in self.choices]
            return "one of " + ("; " if "," in "".join(words)
                                else ", ").join(words)
        if self.kind == "text":
            return "a line of at most %d characters" % self.max
        return ""

    def refusal(self):
        """The sentence for a wrong value: its label and its range."""
        allowed = self.range_text()
        return "%s: %s." % (self.label, allowed or "not a valid value")

    def value(self, database):
        """The current text (the default when unset or no longer valid)."""
        stored = database.setting_get(self.stored_key)
        if stored is None or self.validate(stored) != stored:
            return self.default
        return stored

    def int_value(self, database):
        """value() as a whole number (int definitions)."""
        return int(self.value(database))

    def on(self, database):
        """True when a switch is on."""
        return self.value(database) == "on"


def save(database, pairs):
    """Store `pairs`, a list of (Definition, typed text). Returns
    (errors, changed): errors maps a stored key to its sentence (then
    nothing is stored), changed lists the stored keys whose value in
    effect changed. One transaction for all."""
    accepted, errors = [], {}
    for definition, typed in pairs:
        stored = definition.validate((typed or "").strip()
                                     if isinstance(typed, str) else typed)
        if stored is None:
            errors[definition.stored_key] = definition.refusal()
        else:
            accepted.append((definition, stored))
    if errors:
        return errors, []
    changed = []
    with database.write() as tx:
        for definition, text in accepted:
            if _upsert(tx, definition.stored_key, text, definition.default):
                changed.append(definition.stored_key)
    return {}, changed


def _upsert(tx, key, text, default):
    """Inside a write transaction: store `text` under `key` when it differs
    from the stored value; a value equal to its default deletes the row;
    True when the value in effect changed."""
    row = tx.execute("SELECT value FROM settings WHERE key = ?",
                     (key,)).fetchone()
    if row is not None and row["value"] == text:
        return False
    if text == default:
        if row is not None:
            tx.execute("DELETE FROM settings WHERE key = ?", (key,))
        return row is not None
    tx.execute("INSERT INTO settings (key, value) VALUES (?, ?) "
               "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
               (key, text))
    return True


class Registry:
    """Every loaded feature's definitions: `app.settings`."""

    def __init__(self, database, features):
        self._db = database
        self.features = list(features)
        self._by_key = {}
        for feature in self.features:
            for definition in feature.settings:
                self._by_key[definition.stored_key] = definition

    def definition(self, feature, key):
        """The Definition of `feature`'s `key` (KeyError when unknown)."""
        return self._by_key[feature + "." + key]

    def definitions(self, feature=None):
        """All definitions in feature order, or those of one feature."""
        return [d for d in self._by_key.values()
                if feature is None or d.feature == feature]

    def stored_keys(self):
        return frozenset(self._by_key)

    def value(self, feature, key):
        return self.definition(feature, key).value(self._db)

    def int_value(self, feature, key):
        return self.definition(feature, key).int_value(self._db)

    def values(self):
        """{stored key: current text} of every definition."""
        return {k: d.value(self._db) for k, d in self._by_key.items()}

    def save(self, feature, typed):
        """Store {key: text} of one feature (shown or not); see save()."""
        return save(self._db, [(self.definition(feature, key), text)
                               for key, text in typed.items()])

    def shown(self):
        """The definitions the Settings page draws, in feature order."""
        return [d for d in self._by_key.values() if d.live]

    def submitted(self, form):
        """The shown values as typed (stripped), keyed by stored key."""
        return {d.stored_key: (form.get(d.stored_key) or [""])[0].strip()
                for d in self.shown()}

    def apply_form(self, form):
        """Validate and store the Settings form: every shown value (a
        missing switch is "off"). Returns (errors, changed) as save()."""
        return save(self._db, [(d, (form.get(d.stored_key) or [""])[0])
                               for d in self.shown()])
