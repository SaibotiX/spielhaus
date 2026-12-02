# rooms/world/app/game/trails.py — the trails of the world: the walked strips
# of forest that join one grid to the next. A grid never touches another; it
# offers gates (named tiles on its edge), and the map (www/world/world.json)
# says which gates a trail joins:
#
#   "trails": {"grove-road": ["oasis/east", "kotoba/west"],
#              "glade-path": [[36, 12], "dokusho/north"]}
#
# A trail is a list of stops: a gate ("grid/gate") or a tile of the plane
# ([x, y]). It runs from stop to stop in straight lines, so two stops in a
# row share a column or a row, and a corner is a stop of its own. Only the
# first and the last stop may be gates, and one of them must be: it says
# which plane the trail lies on. A trail may start on another trail's middle
# (a fork); where two trails overlap they are one piece of ground.
#
# A trail is three tiles wide: the road along its middle, a verge to both
# sides. Its tiles are every tile within one step of its middle line that
# belongs to no grid. Which sprites lie there is the plane's own choice
# (world.json, "trail" of the space).
#
# This module lays the trails as tiles and hands each one out in the shape
# of a grid file (rows, legend), so that the page draws and walks a trail
# with the very code it has for a grid. It also keeps the rule that makes
# grids independent of each other: no grid touches another grid, and a
# trail touches no grid but the ones it ends at. And it knows which grids
# lie around the home grid: those that trails alone join to it.

AROUND = ((1, 0), (-1, 0), (0, 1), (0, -1))


class BadTrail(Exception):
    """A trail that cannot be laid; the message says which and why."""


def _line(first, second, where):
    """The tiles from `first` to `second`, both included."""
    (x0, y0), (x1, y1) = first, second
    if x0 != x1 and y0 != y1:
        raise BadTrail("%s: the stops %d, %d and %d, %d share neither a column nor a row "
                       "(add the corner between them as a stop)" % (where, x0, y0, x1, y1))
    step_x = (x1 > x0) - (x1 < x0)
    step_y = (y1 > y0) - (y1 < y0)
    count = max(abs(x1 - x0), abs(y1 - y0))
    return [(x0 + step_x * step, y0 + step_y * step) for step in range(count + 1)]


class Trail:
    """One trail as laid: `name`, `space`, the grids it `ends` at, its
    `middle` (the tiles of the road) and its `reach` (every tile within one
    step of the middle, grids' tiles among them)."""

    def __init__(self, name, stops, gates):
        # gates: (grid id, gate name) -> (space, x, y)
        where = "trail %s" % name
        if not isinstance(stops, list) or len(stops) < 2:
            raise BadTrail("%s: a trail has at least two stops" % where)
        self.name = name
        self.ends = set()
        spaces = set()
        points = []
        for index, stop in enumerate(stops):
            if isinstance(stop, str):
                if index not in (0, len(stops) - 1):
                    raise BadTrail("%s: only its first and last stop may be a gate" % where)
                grid_id, _, gate = stop.partition("/")
                if (grid_id, gate) not in gates:
                    raise BadTrail("%s: there is no gate %s" % (where, stop))
                space, x, y = gates[(grid_id, gate)]
                self.ends.add(grid_id)
                spaces.add(space)
                points.append((x, y))
            elif (isinstance(stop, list) and len(stop) == 2
                  and all(type(part) is int for part in stop)):
                points.append((stop[0], stop[1]))
            else:
                raise BadTrail('%s: a stop is "grid/gate" or [x, y]' % where)
        if not spaces:
            raise BadTrail("%s: one of its ends must be a gate" % where)
        if len(spaces) > 1:
            raise BadTrail("%s: its two gates lie on different planes" % where)
        self.space = spaces.pop()
        self.middle = []
        for first, second in zip(points, points[1:]):
            for tile in _line(first, second, where):
                if tile not in self.middle:
                    self.middle.append(tile)
        self.reach = {(x + dx, y + dy) for x, y in self.middle
                      for dx in (-1, 0, 1) for dy in (-1, 0, 1)}


class Trails:
    """Every trail of the map. trails: name -> stops, as world.json has
    them; gates: (grid, gate) -> (space, x, y)."""

    def __init__(self, trails, gates):
        if not isinstance(trails, dict):
            raise BadTrail("the trails of world/world.json are a list of stops by name")
        self._laid = [Trail(name, stops, gates) for name, stops in sorted(trails.items())]

    def lay(self, taken, spaces):
        """Lay the trails between the grids. taken: (space, x, y) -> the grid
        on that tile; spaces: the map's planes (each may name the "trail"
        sprites verge and road).

        Answers (pieces, tiles): the trails in the shape of grids, [{"id",
        "space", "x", "y", "width", "height", "data": {"rows", "legend"}}],
        and the tiles they add, (space, x, y) -> True where the road runs."""
        roads = {(trail.space, x, y) for trail in self._laid for x, y in trail.middle}
        allowed = {}              # tile -> the grids a trail on it may touch
        for trail in self._laid:
            for x, y in trail.reach:
                allowed.setdefault((trail.space, x, y), set()).update(trail.ends)
        tiles, pieces = {}, []
        for trail in self._laid:
            where = "trail %s" % trail.name
            look = spaces[trail.space].get("trail")
            if not look:
                raise BadTrail("%s: the plane %s has no trail sprites" % (where, trail.space))
            for x, y in trail.middle:
                crossed = taken.get((trail.space, x, y))
                if crossed is not None and crossed not in trail.ends:
                    raise BadTrail("%s runs through grid %s at %d, %d" % (where, crossed, x, y))
            own = {}
            for x, y in sorted(trail.reach):
                tile = (trail.space, x, y)
                if tile in taken or tile in tiles:
                    continue      # a grid's own tile, or ground an earlier trail laid
                for dx, dy in AROUND:
                    touched = taken.get((trail.space, x + dx, y + dy))
                    if touched is not None and touched not in allowed[tile]:
                        raise BadTrail("%s touches grid %s at %d, %d: lead it past, or end it "
                                       "at one of that grid's gates" % (where, touched, x, y))
                own[(x, y)] = tile in roads
            tiles.update({(trail.space, x, y): road for (x, y), road in own.items()})
            if own:
                pieces.append(_piece(trail, own, look))
        return pieces, tiles

    def around(self, home):
        """The grids that trails alone join to the grid `home`: the ring
        around it. A trail belongs to that ring when it ends at `home` or
        shares ground with a trail that does (a fork)."""
        ring = [trail for trail in self._laid if home in trail.ends]
        for trail in ring:        # grows while it is walked
            for other in self._laid:
                if (other not in ring and other.space == trail.space
                        and other.reach & trail.reach):
                    ring.append(other)
        return {grid_id for trail in ring for grid_id in trail.ends} - {home}


def _piece(trail, own, look):
    """A trail's tiles in the shape of a grid file."""
    left = min(x for x, _ in own)
    top = min(y for _, y in own)
    width = max(x for x, _ in own) - left + 1
    height = max(y for _, y in own) - top + 1
    rows = []
    for row in range(height):
        tiles = ((left + column, top + row) for column in range(width))
        letters = (" " if tile not in own else "r" if own[tile] else "v" for tile in tiles)
        rows.append("".join(letters).rstrip())
    legend = {"v": {"ground": [look["verge"]]}, "r": {"ground": [look["verge"], look["road"]]}}
    return {"id": "trails/%s" % trail.name, "space": trail.space, "x": left, "y": top,
            "width": width, "height": height, "data": {"rows": rows, "legend": legend}}


def keep_apart(taken):
    """No grid touches another: the forest lies between them, and only a
    trail leads across. Raises BadTrail naming the first two that touch."""
    for (space, x, y), grid_id in sorted(taken.items()):
        for dx, dy in ((1, 0), (0, 1)):
            other = taken.get((space, x + dx, y + dy))
            if other is not None and other != grid_id:
                raise BadTrail("grid %s and grid %s touch at %d, %d: grids are joined by "
                               "trails only (world/world.json)" % (grid_id, other, x, y))
