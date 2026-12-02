# rooms/world/app/game/plans.py — the building plans of the world, as the
# server reads them: what each plan lets a place set, and whether the
# features of a grid fit their plans.
#
# A plan (www/plans/<name>/) is the logic of one kind of thing a place can
# have: a screen that shows films, a tile to plant on, a container to feed.
# A grid uses a plan by describing a feature ("features" in its grid.json:
# a name, the plan, the settings) and putting it on a tile with a letter of
# its legend. The plan's code runs in the page; its plan.json says, for the
# server and the page alike:
#
#   about      one sentence: what the plan is
#   stands     "once" (a feature of it stands on one tile), "many" (every
#              tile that carries its letter is a feature of its own) or
#              "area" (one feature that lies on every tile that carries its
#              letter: a pond)
#   settings   what a feature may set: name -> {"kind", "default"?, "of"?,
#              "least"?, "most"?, "length"?, "plan"?, "in"?}. A setting
#              without a default must be given.
#              The kinds: number, text, flag (true or false), numbers and
#              texts (lists, never empty), feature (the name of another
#              feature of the same grid, which is one feature; "plan" names
#              the plan that one must be of), sprite (a sprite's name: one
#              of the grid's own, a path from www/, or a folder of "in"),
#              shares (what there is of something, and how much of each:
#              {name: number above 0}; each name a folder of "in").
#              "of" lists the values a text or the texts may have, "least"
#              and "most" are the smallest and the largest a number or one
#              of the numbers may be, "length" how many a list takes. ""
#              names nothing, where the default is "".
#
# Everything a feature could get wrong is refused here by name, at the
# room's start: a plan that does not exist, a setting the
# plan does not have, of the wrong kind or beyond what the plan allows, a
# feature that stands nowhere, one that names a neighbour that is not
# there. Whatever stands in a file, the refusal is a BadPlan with a
# sentence, never another fault.

import json
import math
import re

PLAN_FILE = re.compile(r"plans/([a-z][a-z0-9-]*)/plan\.json")
NAME = re.compile(r"[a-z][a-z0-9-]*")
SETTING = re.compile(r"[a-z][a-z0-9_]*")
STANDS = ("once", "many", "area")
KINDS = ("number", "text", "flag", "numbers", "texts", "feature", "sprite", "shares")
# What a plan may say of a setting, and of which kinds of setting.
SAYS = {"kind": KINDS, "default": KINDS, "of": ("text", "texts"), "least": ("number", "numbers"),
        "most": ("number", "numbers"), "length": ("numbers", "texts"), "plan": ("feature",),
        "in": ("sprite", "shares")}
MEANS = {"of": "lists the texts a text or the texts may be",
         "least": "is the smallest a number or one of the numbers may be",
         "most": "is the largest a number or one of the numbers may be",
         "length": "is how many a list of numbers or texts takes",
         "plan": "names the plan a feature that is named must be of",
         "in": "names the folder of www/ its sprites lie in"}


class BadPlan(Exception):
    """A plan or a feature that does not fit; the message says which and why."""


def _number(value):
    """A number the page reads as the same number: no true or false, and none
    beyond what the page holds (JSON spells an integer of any length; the
    page would read it as endless)."""
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(float(value))
    except OverflowError:
        return False


def _name(value):
    return isinstance(value, str) and bool(value)


def _texts(value):
    return isinstance(value, list) and bool(value) and all(map(_name, value))


def _fits(kind, value):
    """Is `value` of the kind a setting asks for?"""
    if kind == "number":
        return _number(value)
    if kind == "flag":
        return type(value) is bool
    if kind == "numbers":
        return isinstance(value, list) and bool(value) and all(map(_number, value))
    if kind == "texts":
        return _texts(value)
    if kind == "shares":
        return (isinstance(value, dict) and bool(value)
                and all(NAME.fullmatch(name) and _number(share) and share > 0
                        for name, share in value.items()))
    return isinstance(value, str)            # text, feature, sprite


# Whether what a plan says of a setting ("of", "least", ...) is said rightly.
RIGHT = {"of": _texts, "least": _number, "most": _number,
         "length": lambda said: type(said) is int and said > 0, "plan": _name, "in": _name}


def _beyond(rule, value):
    """What `value`, which is of the rule's kind, is beyond what the rule
    allows, as the end of a sentence ("sets x ..."); "" when it keeps to it."""
    if isinstance(value, dict):
        return ""                              # shares: no bound a plan could say
    items = value if isinstance(value, list) else [value]
    if "length" in rule and len(items) != rule["length"]:
        return "to a list of %d, and it takes %d" % (len(items), rule["length"])
    for item in items:
        if "least" in rule and item < rule["least"]:
            return "below %s" % rule["least"]
        if "most" in rule and item > rule["most"]:
            return "above %s" % rule["most"]
        if "of" in rule and item not in rule["of"]:
            return "to %s, which is none of %s" % (item, ", ".join(rule["of"]))
    return ""


def _rule(where, setting, rule):
    """Is what a plan says of one of its settings sound? Raises BadPlan."""
    what = "%s: the setting %s" % (where, setting)
    if not SETTING.fullmatch(setting) or setting == "plan":
        raise BadPlan("%s: a setting has a name in small letters, and \"plan\" is the plan's own (%s)"
                      % (where, setting))
    if not isinstance(rule, dict) or rule.get("kind") not in KINDS:
        raise BadPlan("%s has no kind (%s)" % (what, ", ".join(KINDS)))
    kind = rule["kind"]
    for said in sorted(set(rule) - set(SAYS)):
        raise BadPlan("%s says %s, which no setting says (%s)" % (what, said, ", ".join(SAYS)))
    for said, right in RIGHT.items():
        if said in rule and (kind not in SAYS[said] or not right(rule[said])):
            raise BadPlan("%s: \"%s\" %s" % (what, said, MEANS[said]))
    if "default" in rule:
        default = rule["default"]
        if not _fits(kind, default):
            raise BadPlan("%s: the default of %s is no %s" % (where, setting, kind))
        if default != "" and _beyond(rule, default):
            raise BadPlan("%s: the default of %s is not what the plan itself allows" % (where, setting))


class Plans:
    """Every plan of www/plans. files: the page's files (paths(), body())."""

    def __init__(self, files):
        known = set(files.paths())
        self._plans = {}
        for path in sorted(known):
            found = PLAN_FILE.fullmatch(path)
            if not found:
                continue
            name = found.group(1)
            where = "plan %s" % name
            if "plans/%s/plan.js" % name not in known:
                raise BadPlan("%s has no www/plans/%s/plan.js" % (where, name))
            try:
                plan = json.loads(files.body(path).decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                raise BadPlan("%s: its plan.json is not JSON" % where)
            if not isinstance(plan, dict) or not _name(plan.get("about")):
                raise BadPlan("%s: its plan.json says in \"about\" what the plan is" % where)
            if plan.get("stands") not in STANDS:
                raise BadPlan("%s: \"stands\" is once, many or area" % where)
            settings = plan.get("settings", {})
            if not isinstance(settings, dict):
                raise BadPlan("%s: \"settings\" lists what a feature may set, by name" % where)
            for setting, rule in settings.items():
                _rule(where, setting, rule)
            self._plans[name] = {"stands": plan["stands"], "settings": settings}
        for name, plan in self._plans.items():
            for setting, rule in plan["settings"].items():
                if "plan" in rule and rule["plan"] not in self._plans:
                    raise BadPlan("plan %s: the setting %s names a plan there is not (%s)"
                                  % (name, setting, rule["plan"]))

    def names(self):
        return sorted(self._plans)

    def stands(self, name):
        """How features of the plan `name` stand: once, many or area."""
        return self._plans[name]["stands"]

    def settings(self, about):
        """A feature's settings as its plan's code gets them: the plan's
        defaults with the feature's own on top. about: the feature as its
        grid describes it ({"plan", settings...}), already checked."""
        rules = self._plans[about["plan"]]["settings"]
        values = {name: rule["default"] for name, rule in rules.items() if "default" in rule}
        values.update({name: value for name, value in about.items() if name != "plan"})
        return values

    def check(self, where, grid_folder, features, stood, sprites):
        """Do the features of one grid fit their plans? features: the
        grid's "features" (name -> {"plan", settings...}); stood: name ->
        on how many tiles its letter stands; grid_folder(name): the folder
        of one of the grid's own sprites; sprites: the folders that hold a
        sprite. Raises BadPlan."""
        if not isinstance(features, dict):
            raise BadPlan("%s: \"features\" describes its features by name" % where)
        for name in sorted(set(stood) - set(features)):
            raise BadPlan("%s: the feature %s is not described" % (where, name))
        # every feature is looked at before any setting is: a setting may name a neighbour
        for name, about in sorted(features.items()):
            if not NAME.fullmatch(name) or not isinstance(about, dict):
                raise BadPlan("%s: a feature has a name in small letters and is described by "
                              "its plan and its settings (%s)" % (where, name))
            if not isinstance(about.get("plan"), str) or about["plan"] not in self._plans:
                raise BadPlan("%s: the feature %s names no plan there is (www/plans)" % (where, name))
        for name, about in sorted(features.items()):
            plan = self._plans[about["plan"]]
            count = stood.get(name, 0)
            if count == 0:
                raise BadPlan("%s: the feature %s stands nowhere" % (where, name))
            if plan["stands"] == "once" and count > 1:
                raise BadPlan("%s: the feature %s stands on %d tiles, and its plan %s stands once"
                              % (where, name, count, about["plan"]))
            for setting in sorted(set(about) - {"plan"} - set(plan["settings"])):
                raise BadPlan("%s: the plan %s has no setting %s (feature %s)"
                              % (where, about["plan"], setting, name))
            for setting, rule in sorted(plan["settings"].items()):
                if setting not in about:
                    if "default" not in rule:
                        raise BadPlan("%s: the feature %s must set %s" % (where, name, setting))
                    continue
                self._setting(where, name, setting, rule, about[setting], features, stood,
                              grid_folder, sprites)

    def _setting(self, where, name, setting, rule, value, features, stood, grid_folder, sprites):
        what = "%s: the feature %s" % (where, name)
        kind = rule["kind"]
        if not _fits(kind, value):
            raise BadPlan("%s sets %s to something that is no %s" % (what, setting, kind))
        if value == "":
            if rule.get("default") != "":
                raise BadPlan("%s must set %s" % (what, setting))
            return
        beyond = _beyond(rule, value)
        if beyond:
            raise BadPlan("%s sets %s %s" % (what, setting, beyond))
        if kind == "feature":
            other = features.get(value)
            if other is None or value == name:
                raise BadPlan("%s names with %s a feature its grid does not have" % (what, setting))
            if "plan" in rule and other["plan"] != rule["plan"]:
                raise BadPlan("%s names with %s a feature that is no %s" % (what, setting, rule["plan"]))
            # one feature: on one tile, or of a plan whose features lie on many
            if stood.get(value, 0) != 1 and self._plans[other["plan"]]["stands"] != "area":
                raise BadPlan("%s names with %s a feature that does not stand on one tile"
                              % (what, setting))
        if kind in ("sprite", "shares"):
            names = [value] if kind == "sprite" else sorted(value)
            for one in names:
                folder = "%s/%s" % (rule["in"], one) if "in" in rule else grid_folder(one)
                if folder not in sprites:
                    raise BadPlan("%s: there is no sprite %s" % (what, folder))
