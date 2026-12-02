# rooms/world/app/pond/sites.py — which ponds the world has. A pond is a
# feature of the plan "pond" in some grid; its tree is the one feature of
# the plan "tree" of the same grid that is `of` it. Both are read from the
# atlas, which has checked them against their plans, so the numbers here
# are the place's own and the page's code gets the very same.
#
# A pond without a tree, or with two, is refused at the room's start: the
# oldest koi of a full pond must have one place to go.

from game import atlas as atlasmod

POND, TREE = "pond", "tree"


def _whole(where, setting, value):
    """A setting that counts things, as a whole number."""
    if value != int(value):
        raise atlasmod.BadWorld("%s sets %s to a number that is not whole" % (where, setting))
    return int(value)


class Site:
    """One pond: `address` (grid/name: what the page calls it by), `each`
    (cards for one koi), `holds` (koi that fit), `daily` (cards a day must
    bring, or the rarest koi leaves; 0: none), `stock` (kind -> its share),
    and of its tree `tree_holds` (brooches that fit), `plants` (old trees
    that may stand planted at once), `tree_tile` (column, row) and `soil`
    (the ground the tree stands on: an old tree is planted on the same)."""

    def __init__(self, atlas, grid, name, about, tree_name, tree):
        where = "grid %s: the feature %s" % (grid, name)
        settings = about["settings"]
        self.grid, self.name = grid, name
        self.address = "%s/%s" % (grid, name)
        self.each = _whole(where, "each", settings["each"])
        self.holds = _whole(where, "holds", settings["holds"])
        self.daily = _whole(where, "daily", settings["daily"])
        self.stock = dict(settings["stock"])
        where = "grid %s: the feature %s" % (grid, tree_name)
        self.tree_holds = _whole(where, "holds", tree["settings"]["holds"])
        self.plants = _whole(where, "plants", tree["settings"]["plants"])
        self.tree_tile = tree["tiles"][0]
        self.soil = atlas.ground(grid, *self.tree_tile)["ground"]


def read(atlas):
    """Every pond of the world: {address: Site}. Raises BadWorld."""
    found = {}
    for grid, features in sorted(atlas.features.items()):
        for name, about in sorted(features.items()):
            if about["plan"] != POND:
                continue
            trees = [(other, its) for other, its in sorted(features.items())
                     if its["plan"] == TREE and its["settings"]["of"] == name]
            if len(trees) != 1:
                raise atlasmod.BadWorld(
                    "grid %s: the pond %s needs one tree that is of it (a feature of the plan "
                    "tree), and has %d" % (grid, name, len(trees)))
            site = Site(atlas, grid, name, about, *trees[0])
            found[site.address] = site
    return found
