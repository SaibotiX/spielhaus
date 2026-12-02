# rooms/world/app/game/atlas.py — the server's own reading of the world that
# lies in www/world: which grids there are, where the map puts each, which
# trails join them and who waits where. The page gets the outlines from here
# (so it can fetch a grid before the player reaches it), and a game may only
# be started against an encounter that is listed here.
#
# A grid (www/world/grids/<id>/grid.json) describes itself and nothing
# else: its shape, its sprites, its gates, who waits in it, and what can be
# done in it: its features, each a use of a plan (game/plans.py). It does not know
# where it lies or what lies next to it. The map (www/world/world.json) is
# the one place where grids are put together: it gives each grid its plane
# and its place there, and joins their gates with trails (game/trails.py).
# So a grid can be redrawn from end to end without a look at its
# neighbours, as long as its gates, spawns and encounters keep their names.
#
# It is also the world's check. Everything that could be wrong is refused
# here by name, at the room's start, instead of showing up
# as a hole in the ground: a letter without a meaning, a sprite or opponent
# that does not exist, a door that leads nowhere, two grids that share a
# tile or touch, a trail that misses its gate, a keeper nobody can walk up
# to, a grid around the home grid whose keeper can only be met after a
# win elsewhere (the places around home are open to everybody), and a
# feature that does not fit its plan.
#
# The format of a grid.json is described in www/engine/gridmap.js, which
# reads the same files for the page; the map's format is at the top of
# game/trails.py.

import json
import re

from game import plans as plansmod
from game import reach
from game import trails as trailsmod

GRID_FILE = re.compile(r"world/grids/([a-z][a-z0-9-]*)/grid\.json")
WORLD_FILE = "world/world.json"
# A ground sprite says `walk: false` in so many words when nobody can stand
# on it (www/engine/sprites.js); the check reads that from the file.
NO_WALK = re.compile(rb"\bwalk:\s*false\b")


class BadWorld(Exception):
    """The world's files do not fit together; the message says where."""


def _json(files, path):
    body = files.body(path)
    if body is None:
        raise BadWorld("%s is missing" % path)
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise BadWorld("%s is not JSON" % path)


def _folder(grid_id, name):
    return name if "/" in name else "world/grids/%s/sprites/%s" % (grid_id, name)


class Atlas:
    """The world as the server knows it: `start`, `home`, `spaces`, `grids`
    (id, space, x, y, width, height; a trail also carries its `data`),
    `encounters` by id (grid/name), `walk` (per encounter: after how many
    wins and steps it is met; game/reach.py) and `features` (per grid, by
    name: {"plan", "settings": the plan's defaults with the grid's own on
    top, "tiles": where it stands, [(column, row)] of the grid's picture})."""

    def __init__(self, files, games):
        # games: what the server can deal for: game name -> its levels of difficulty
        self._games = games
        self._files = files
        self._known = set(files.paths())
        self._unwalkable = {}
        self._sprites = {path[:-len("/sprite.js")] for path in self._known
                         if path.endswith("/sprite.js")}
        try:
            self._plans = plansmod.Plans(files)
        except plansmod.BadPlan as error:
            raise BadWorld(str(error))
        self.features = {}
        self._drawn = {}              # grid id -> its rows and its legend
        world = _json(files, WORLD_FILE)
        self.start = world["start"]
        self.spaces = world["spaces"]
        self.home = world.get("home")
        for name, space in self.spaces.items():
            for part in ("between", "trail"):
                for folder in (space.get(part) or {}).values():
                    self._need_sprite("space %s" % name, folder)
        placed = world.get("grids", {})
        drawn = {found.group(1) for found in map(GRID_FILE.fullmatch, self._known) if found}
        for grid_id in sorted(drawn - set(placed)):
            raise BadWorld("grid %s lies nowhere: give it a place in %s" % (grid_id, WORLD_FILE))
        for grid_id in sorted(set(placed) - drawn):
            raise BadWorld("%s places grid %s, which has no grid.json" % (WORLD_FILE, grid_id))
        if self.home not in placed:
            raise BadWorld("%s names no home grid that it places" % WORLD_FILE)
        self.grids = []
        self.encounters = {}
        self._taken = {}              # (space, x, y) -> the grid on that tile
        self._walkable = set()        # the tiles one can stand on
        self._spawns, self._doors, self._gates, self._keepers = {}, [], {}, {}
        for grid_id in sorted(placed):
            self._read(grid_id, placed[grid_id])
        for where, tile, door in self._doors + [("the start", None, self.start)]:
            if (door.get("grid"), door.get("spawn")) not in self._spawns:
                raise BadWorld("%s leads to a spawn that does not exist" % where)
        try:
            trailsmod.keep_apart(self._taken)
            laid = trailsmod.Trails(world.get("trails", {}), self._gates)
            pieces, tiles = laid.lay(self._taken, self.spaces)
        except trailsmod.BadTrail as error:
            raise BadWorld(str(error))
        self.grids.extend(pieces)
        self._walkable.update(tiles)
        self._survey(laid.around(self.home))

    def _need_sprite(self, where, folder):
        if folder + "/sprite.js" not in self._known:
            raise BadWorld("%s: there is no sprite %s" % (where, folder))

    def _blocks(self, folder):
        """Can nobody stand on the ground sprite `folder`?"""
        if folder not in self._unwalkable:
            body = self._files.body(folder + "/sprite.js") or b""
            self._unwalkable[folder] = NO_WALK.search(body) is not None
        return self._unwalkable[folder]

    def _read(self, grid_id, place):
        data = _json(self._files, "world/grids/%s/grid.json" % grid_id)
        where = "grid %s" % grid_id
        space, at = place.get("space"), place.get("at")
        if space not in self.spaces:
            raise BadWorld("%s: its plane is not among the spaces of %s" % (where, WORLD_FILE))
        if (not isinstance(at, list) or len(at) != 2
                or not all(type(part) is int for part in at)):
            raise BadWorld("%s: its place in %s is [x, y]" % (where, WORLD_FILE))
        rows, legend = data["rows"], data["legend"]
        origin_x, origin_y = at
        rests = set()
        stood = {}                    # a feature's name -> the tiles it stands on
        self._drawn[grid_id] = (rows, legend)
        for row_index, row in enumerate(rows):
            for column, letter in enumerate(row):
                if letter == " ":
                    continue
                entry = legend.get(letter)
                if entry is None:
                    raise BadWorld("%s: the letter %s is not in the legend" % (where, letter))
                tile = (space, origin_x + column, origin_y + row_index)
                if tile in self._taken:
                    raise BadWorld("%s and grid %s both lie on the tile %d, %d"
                                   % (where, self._taken[tile], tile[1], tile[2]))
                self._taken[tile] = grid_id
                folders = [_folder(grid_id, name) for name in entry["ground"]]
                for folder in folders:
                    self._need_sprite(where, folder)
                if not entry.get("solid") and not any(map(self._blocks, folders)):
                    self._walkable.add(tile)
                if "thing" in entry:
                    self._need_sprite(where, _folder(grid_id, entry["thing"]))
                if "spawn" in entry:
                    self._spawns[(grid_id, entry["spawn"])] = tile
                if "door" in entry:
                    self._doors.append((where, tile, entry["door"]))
                if "gate" in entry:
                    if (grid_id, entry["gate"]) in self._gates:
                        raise BadWorld("%s: the gate %s is on two tiles" % (where, entry["gate"]))
                    self._gates[(grid_id, entry["gate"])] = tile
                if "rest" in entry:
                    rests.add(entry["rest"])
                if "feature" in entry:
                    if not isinstance(entry["feature"], str):
                        raise BadWorld("%s: the letter %s names its feature by its name"
                                       % (where, letter))
                    stood.setdefault(entry["feature"], []).append((column, row_index))
                if "encounter" in entry:
                    self._encounter(where, grid_id, entry["encounter"], data)
                    self._keepers["%s/%s" % (grid_id, entry["encounter"])] = tile
        for name in data.get("encounters", {}):
            if "%s/%s" % (grid_id, name) not in self.encounters:
                raise BadWorld("%s: the encounter %s stands nowhere" % (where, name))
            if name not in rests:
                raise BadWorld("%s: the encounter %s has no rest" % (where, name))
        for animal in data.get("wildlife", []):
            self._need_sprite(where, "characters/wildlife/%s" % animal["kind"])
        features = data.get("features", {})
        try:
            self._plans.check(where, lambda name: _folder(grid_id, name), features,
                              {name: len(tiles) for name, tiles in stood.items()}, self._sprites)
        except plansmod.BadPlan as error:
            raise BadWorld(str(error))
        self.features[grid_id] = {
            name: {"plan": about["plan"], "settings": self._plans.settings(about),
                   "tiles": stood[name]}
            for name, about in sorted(features.items())}
        self.grids.append({"id": grid_id, "space": space, "x": origin_x, "y": origin_y,
                           "width": max(len(row) for row in rows), "height": len(rows)})

    def _encounter(self, where, grid_id, name, data):
        about = data.get("encounters", {}).get(name)
        if about is None:
            raise BadWorld("%s: the encounter %s is not described" % (where, name))
        if "characters/opponents/%s/sprite.js" % about["opponent"] not in self._known:
            raise BadWorld("%s: there is no opponent %s" % (where, about["opponent"]))
        if ("games/%s/game.js" % about["game"] not in self._known
                or about["game"] not in self._games):
            raise BadWorld("%s: there is no game %s" % (where, about["game"]))
        if about["difficulty"] not in self._games[about["game"]]:
            raise BadWorld("%s: the game %s has no level %s"
                           % (where, about["game"], about["difficulty"]))
        for field in ("title", "badge"):
            if not isinstance(about.get(field), str) or not about[field]:
                raise BadWorld("%s: the encounter %s has no %s" % (where, name, field))
        self.encounters["%s/%s" % (grid_id, name)] = dict(about, grid=grid_id)

    def _survey(self, around_home):
        """Walk the world: every keeper must be met some day, and the ones
        of the grids around home without a win anywhere else."""
        doors = {tile: self._spawns[(door["grid"], door["spawn"])]
                 for _, tile, door in self._doors}
        start = self._spawns[(self.start["grid"], self.start["spawn"])]
        self.walk = reach.survey(self._walkable, doors, start, self._keepers)
        for name in sorted(self._keepers):
            if name not in self.walk:
                raise BadWorld("the encounter %s cannot be walked up to from the start" % name)
            grid_id = self.encounters[name]["grid"]
            if grid_id in around_home and self.walk[name]["wins"] > 0:
                raise BadWorld("grid %s lies around the home grid, so its encounter %s must be "
                               "met without a win elsewhere" % (grid_id, name))

    def ground(self, grid_id, column, row):
        """What a grid's picture says of one of its tiles: the letter's line
        of the legend ({"ground", ...}), or None where the grid has no tile."""
        rows, legend = self._drawn[grid_id]
        if not 0 <= row < len(rows) or not 0 <= column < len(rows[row]) or rows[row][column] == " ":
            return None
        return legend[rows[row][column]]

    def bringing(self, part):
        """The plans whose folder holds the file `part` (options.js: what a
        plan adds to the phone's settings)."""
        return [name for name in self._plans.names()
                if "plans/%s/%s" % (name, part) in self._known]

    def tile(self, space, x, y):
        """What lies on a tile, for a look at the map: the id of the grid
        there, "trail" for a trail's ground, or None for what is between."""
        found = self._taken.get((space, x, y))
        return found or ("trail" if (space, x, y) in self._walkable else None)

    def for_page(self):
        """What the page needs before it has fetched a single grid."""
        return {"start": self.start, "spaces": self.spaces, "grids": self.grids}
