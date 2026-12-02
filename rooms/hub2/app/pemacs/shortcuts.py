# rooms/hub2/app/pemacs/shortcuts.py — the rules of the one table of
# shortcuts: the table itself, its groups and the refusal lists live in
# shortcuttable.py and are named here for every caller; this module reads
# a typed key into its written form ("Ctrl+Alt+Shift+Key"), holds the
# refusals (the sentences are shortcutwords.py's, named here too), keeps
# the user's changes as the one Settings value pemacs.shortcuts (only
# what differs from the defaults, checked here before the save; a post's
# unposted actions keep their stored change) and makes the JSON of GET
# /hub/shortcuts.json, which Pemacs reads (www/pemacs/pemacs-store.js,
# pemacs-keys.js), and of the Shortcuts page's Try a key. A key is held
# per scope (an action's pages, then its contexts, the modes of the viewer
# page), so two scopes hold one key without a conflict; a mode's action
# may take a key the viewer uses itself and Ctrl+O, every other refusal
# holds for it. No log line.

import json

from pemacs import prefs
# The sentences, named here for every caller.
from pemacs.shortcutwords import (
    ALT_NOTE, ALT_SHIFT_NOTE, ALTGR, BLOCKED, BROWSER, CLIPBOARD, PANEL_KEY,
    RESET_DONE, SAME, SAVED, SHIFT_DIGIT, TAB, TAKEN, TEXT_KEY, UNREADABLE,
    VIEWER)
# The table, its groups and the refusal lists, named here for every caller.
from pemacs.shortcuttable import (
    ACTIONS, BLOCKED_KEY, CLIPBOARD_KEYS, CONTEXT_WORDS, CONTEXTS, GROUPS,
    KEY_MAX, MAX_IDS, MAX_KEYS, MAX_TEXT, PAGES, RESERVED, TEXT_KEYS,
    VIEWER_KEYS)


def scopes(action):
    """The scopes that hold an action's keys: its pages, then its
    contexts."""
    return tuple(action["pages"]) + tuple(action["contexts"])


_BY_ID = {a["id"]: a for a in ACTIONS}
_ORDER = {a["id"]: n for n, a in enumerate(ACTIONS)}
_FIELDS = ["k%d_%s" % (n, a["id"].replace(".", "_")) for a in ACTIONS
           for n in (1, 2)]

# How a typed key is read: names without case or spaces.
_MODIFIERS = dict.fromkeys(("ctrl", "control", "ctl", "cmd", "command",
                            "meta", "⌘"), "Ctrl")
_MODIFIERS.update(alt="Alt", option="Alt", opt="Alt", shift="Shift")
_FUNCTION = frozenset("F%d" % n for n in range(1, 13))
_NAMES = {name.lower(): name for name in list(_FUNCTION) + (
    "Space Enter Esc Tab Backspace Delete Insert Up Down Left Right Home End "
    "PgUp PgDn").split()}
_NAMES.update({
    "escape": "Esc", "return": "Enter", "spacebar": "Space",
    "del": "Delete", "arrowup": "Up",
    "arrowdown": "Down", "arrowleft": "Left", "arrowright": "Right",
    "pageup": "PgUp", "pagedown": "PgDn", "plus": "Plus",
})
_DIGITS = "0123456789"


class Unreadable(ValueError):
    """A typed key the hub cannot read."""


def _base(part):
    """The written form of one typed base key, or None. A letter is upper
    case unless that is longer than one character (ﬁ stays ﬁ)."""
    if len(part) != 1:
        return _NAMES.get(part.lower())
    if part == "+":
        return "Plus"
    if part.lower() != part.upper():
        low = part.lower() if len(part.lower()) == 1 else part
        return low.upper() if len(low.upper()) == 1 else low
    return part if part.isprintable() and not part.isspace() else None


def canonical(text):
    """The written form of a typed key ("Ctrl+Alt+Shift+Key"); raises
    Unreadable. Idempotent."""
    if not isinstance(text, str) or len(text) > KEY_MAX:
        raise Unreadable(text)
    text = "".join(text.split())                # spaces do not matter
    if text.endswith("++") or text == "+":      # the key + itself
        parts, bases = text[:-2].split("+") if len(text) > 2 else [], ["+"]
    else:
        parts, bases = text.split("+"), []
    mods = set()
    for part in parts:
        modifier = _MODIFIERS.get(part.lower())
        if modifier:
            mods.add(modifier)
        elif part:
            bases.append(part)
        else:
            raise Unreadable(text)              # empty after a modifier
    base = _base(bases[0]) if len(bases) == 1 else None
    if base is None:            # a modifier alone, two keys, an unknown name
        raise Unreadable(text)
    if _split(base)[2] == "sign":
        mods.discard("Shift")                   # a sign is read by itself
    return "+".join([m for m in ("Ctrl", "Alt", "Shift") if m in mods]
                    + [base])


def _split(key):
    """(modifiers, base key, kind) of a written key; kind is "letter",
    "digit", "sign" or "named"."""
    parts = key.split("+")
    base = parts[-1]
    kind = "sign" if base == "Plus" else "named" if len(base) > 1 else \
        "digit" if base in _DIGITS else "letter" if base.isalpha() else "sign"
    return set(parts[:-1]), base, kind


def field_name(action_id, n):
    """The name of an action's first (n 1) or second (n 2) key field."""
    return "k%d_%s" % (n, action_id.replace(".", "_"))


def _rule(action, key, scope):
    """The refusal sentence of the checks that need no other action, for
    one scope of the action (a page or a context): in a context the
    viewer's own keys and Ctrl+O pass (the mode owns its keys)."""
    mods, base, kind = _split(key)
    for refused, sentence in (
            (scope == "viewer" and not action["panel"]
             and key in VIEWER_KEYS, VIEWER),
            (scope == "viewer" and key == BLOCKED_KEY, BLOCKED),
            (key in RESERVED, BROWSER), (key in CLIPBOARD_KEYS, CLIPBOARD),
            (base == "Tab", TAB),
            ({"Ctrl", "Alt"} <= mods and kind in ("letter", "digit"), ALTGR),
            ("Shift" in mods and kind == "digit", SHIFT_DIGIT),
            (action["panel"] and action["fields"]
             and not mods & {"Ctrl", "Alt"} and base != "Esc"
             and base not in _FUNCTION, PANEL_KEY),
            (action["panel"] and action["fields"] and key in TEXT_KEYS,
             TEXT_KEY)):
        if refused:
            return sentence.format(label=action["label"], key=key)
    return None


def notes(key):
    """The note shown beside an accepted key, or None."""
    mods, _base_key, kind = _split(key)
    if "Alt" in mods and "Ctrl" not in mods and kind == "letter":
        return ALT_SHIFT_NOTE if "Shift" in mods else ALT_NOTE
    return None


def _dump(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def check_stored(text):
    """The canonical text of a stored value that has the right shape, ""
    for "", None for anything else. It does not judge the keys."""
    if text == "":
        return ""
    if not isinstance(text, str) or len(text) > 4 * MAX_TEXT:
        return None
    try:
        value = json.loads(text)
    except (ValueError, RecursionError):
        return None
    if not isinstance(value, dict) or set(value) != {"v", "keys"} \
            or type(value["v"]) is not int or value["v"] != 1:
        return None
    table = value["keys"]
    if not isinstance(table, dict) or len(table) > MAX_IDS:
        return None
    for action_id, keys in table.items():
        if not 0 < len(action_id) <= KEY_MAX or not isinstance(keys, list) \
                or len(keys) > MAX_KEYS or not all(
                    isinstance(k, str) and len(k) <= KEY_MAX for k in keys):
            return None
    text = _dump(value)
    return text if len(text) <= MAX_TEXT else None


def _readable(action, keys):
    """The written keys of one stored change, or None when it is stale."""
    try:
        written = tuple(canonical(k) for k in keys)
    except Unreadable:
        return None
    if len(set(written)) != len(written) or any(
            _rule(action, key, scope)
            for key in written for scope in scopes(action)):
        return None
    return written


def effective(text):
    """Every action id -> its written keys (table order). A stale change
    (an unknown id, a key that no longer reads or passes) is dropped; of
    two actions of one scope holding one key, a change beats a default,
    else the earlier action wins and the other goes without that key."""
    keys = {a["id"]: a["keys"] for a in ACTIONS}
    changed = set()
    for action_id, typed in _stored(text).items():
        written = _readable(_BY_ID[action_id], typed)
        if written is not None:
            keys[action_id] = written
            changed.add(action_id)
    taken, final = set(), {}
    for action in sorted(ACTIONS, key=lambda a: (a["id"] not in changed,
                                                 _ORDER[a["id"]])):
        mine = []
        for key in keys[action["id"]]:
            if not any((s, key) in taken for s in scopes(action)):
                mine.append(key)
                taken.update((s, key) for s in scopes(action))
        final[action["id"]] = tuple(mine)
    return {a["id"]: final[a["id"]] for a in ACTIONS}


def _stored(text):
    """id -> keys of every known action with a change in a stored text, as
    stored."""
    stored = check_stored(text)
    return {i: keys for i, keys in json.loads(stored)["keys"].items()
            if i in _BY_ID} if stored else {}


def load(database):
    """Every action id -> the written keys of the user's shortcuts."""
    return effective(prefs.SHORTCUTS.value(database) or "")


def _typed(form, name):
    value = form.get(name)
    value = (value or [""])[0] if isinstance(value, (list, tuple)) else value
    return value.strip() if isinstance(value, str) else ""


def _read_post(form, current, errors):
    """(proposed, fields, posted): the keys the post proposes for every
    action, the field each proposed key came from, the ids posted."""
    proposed = dict(current)
    fields, posted = {}, []
    for action in ACTIONS:
        action_id, words = action["id"], {"label": action["label"]}
        names = (field_name(action_id, 1), field_name(action_id, 2))
        if not (names[0] in form or names[1] in form):
            continue
        posted.append(action_id)
        written = []
        for name in names:
            try:
                if _typed(form, name):
                    written.append((canonical(_typed(form, name)), name))
            except Unreadable:
                errors[name] = UNREADABLE.format(**words)
        if len(written) == 2 and written[0][0] == written[1][0]:
            errors[names[1]] = SAME.format(**words)
            written = written[:1]
        proposed[action_id] = tuple(k for k, _n in written)
        fields.update({(action_id, k): n for k, n in written})
    return proposed, fields, posted


def apply_form(database, form):
    """(errors, notes, changed) for a post of the Shortcuts page (`form`
    a parse_qs dict). Nothing is stored when `errors` is not empty."""
    current = load(database)
    errors = {}
    proposed, fields, posted = _read_post(form, current, errors)
    touched = {i for i in posted if proposed[i] != current[i]}
    for action_id in posted:
        action = _BY_ID[action_id]
        for key in proposed[action_id]:
            refusal = next(filter(None, (_rule(action, key, scope)
                                         for scope in scopes(action))), None)
            if refusal:
                errors.setdefault(fields[(action_id, key)], refusal)
    seen = {}       # (scope, key) -> the first action holding it
    for action in ACTIONS:
        for key in proposed[action["id"]]:
            for scope in scopes(action):
                first = seen.setdefault((scope, key), action)
                if first is action or not {first["id"], action["id"]} \
                        & touched:
                    continue
                loser, other = (action, first) if action["id"] in touched \
                    else (first, action)
                errors.setdefault(fields[(loser["id"], key)], TAKEN.format(
                    label=loser["label"], key=key, other=other["label"]))
    if errors:              # in table order, nothing stored
        return {n: errors[n] for n in _FIELDS if n in errors}, {}, []
    # A posted action stores what differs from its default; any other keeps
    # its stored change as it was (a default lost to another action is not
    # written down as no key).
    changes = {i: k for i, k in _stored(
        prefs.SHORTCUTS.value(database) or "").items()
        if i not in posted}
    changes.update({a["id"]: list(proposed[a["id"]]) for a in ACTIONS
                    if a["id"] in posted and proposed[a["id"]] != a["keys"]})
    text = check_stored(_dump({"v": 1, "keys": changes})) if changes else ""
    if text is None or not prefs.save(database, prefs.SHORTCUTS, text):
        raise ValueError("the Settings value refused the shortcuts")
    after = effective(text)
    accepted = {fields[(i, key)]: notes(key) for i in posted
                for key in after[i] if (i, key) in fields and notes(key)}
    changed = [a["id"] for a in ACTIONS if after[a["id"]] != current[a["id"]]]
    return {}, accepted, changed


def reset(database):
    """Every shortcut back to its default."""
    prefs.save(database, prefs.SHORTCUTS, "")


def page_json(database, page):
    """The shortcuts for GET /hub/shortcuts.json ("viewer": every action,
    each with its `contexts`) or for the Shortcuts page's Try a key
    ("all": the same actions, then the viewer's own keys, the refusal
    lists and their sentences)."""
    if page not in PAGES and page != "all":
        raise ValueError(page)
    keys = load(database)
    answer = {"v": 1, "page": page, "groups": [list(g) for g in GROUPS],
              "actions": [dict(a, pages=list(a["pages"]),
                               keys=list(keys[a["id"]]),
                               contexts=list(a["contexts"]))
                          for a in ACTIONS],
              "modes": [[c, CONTEXT_WORDS[c]] for c in CONTEXTS]}
    if page == "all":
        answer.update({
            "viewer_keys": sorted(VIEWER_KEYS), "reserved": sorted(RESERVED),
            "blocked": BLOCKED_KEY, "clipboard": sorted(CLIPBOARD_KEYS),
            "sentences": {"VIEWER": VIEWER, "BLOCKED": BLOCKED,
                          "BROWSER": BROWSER, "CLIPBOARD": CLIPBOARD,
                          "TAB": TAB, "ALTGR": ALTGR,
                          "SHIFT_DIGIT": SHIFT_DIGIT}})
    return answer
