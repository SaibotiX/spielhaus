# rooms/world/app/pond/planting.py — an old tree planted out in its place.
# A tree that went into the book can be put on a tile of the place, to be
# looked at there, and taken back into the book.
#
# Where: on plain ground only, the ground the pond's standing tree stands
# on, with nothing else on the tile (no water, no road, no thing, no
# feature, no way in or out). So a tree never stands in the pond or on the
# road, and the place decides what plain ground is by where it puts its
# tree. A tile takes one tree, and the place takes `plants` of them at
# once. A place is written as (dx, dy), tiles from the standing tree, so
# that a grid that is moved or redrawn keeps its trees around its tree.

from pond.refusals import Refused

NO_TREE = "The book holds no such tree."
NO_ROOM = "No tree can stand there: an old tree is planted on plain ground, where nothing else is."
TAKEN = "Another old tree stands there already."


def free(atlas, site, dx, dy):
    """Is the tile (dx, dy) from the standing tree plain ground?"""
    entry = atlas.ground(site.grid, site.tree_tile[0] + dx, site.tree_tile[1] + dy)
    return entry is not None and set(entry) == {"ground"} and entry["ground"] == site.soil


def plant(store, atlas, site, tree, dx, dy):
    """Plant the old tree `tree` at (dx, dy), or move it there."""
    if not free(atlas, site, dx, dy):
        raise Refused(409, "no_room", NO_ROOM)
    with store.tx() as tx:
        pond = site.address
        row = tx.execute("SELECT dx FROM pond_trees WHERE pond = ? AND id = ? AND full IS NOT NULL",
                         (pond, tree)).fetchone()
        if row is None:
            raise Refused(404, "no_tree", NO_TREE)
        there = tx.execute("SELECT id FROM pond_trees WHERE pond = ? AND dx = ? AND dy = ?",
                           (pond, dx, dy)).fetchone()
        if there is not None and there["id"] != tree:
            raise Refused(409, "taken", TAKEN)
        standing = tx.execute("SELECT count(*) FROM pond_trees WHERE pond = ? AND dx IS NOT NULL"
                              " AND id != ?", (pond, tree)).fetchone()[0]
        if standing >= site.plants:
            raise Refused(409, "full", "No more than %d old tree(s) stand in the place at once. "
                          "Take one back into the book first." % site.plants)
        tx.execute("UPDATE pond_trees SET dx = ?, dy = ? WHERE pond = ? AND id = ?",
                   (dx, dy, pond, tree))


def take_back(store, site, tree):
    """Take the old tree `tree` back into the book."""
    with store.tx() as tx:
        done = tx.execute("UPDATE pond_trees SET dx = NULL, dy = NULL WHERE pond = ? AND id = ?"
                          " AND full IS NOT NULL", (site.address, tree))
        if done.rowcount == 0:
            raise Refused(404, "no_tree", NO_TREE)


def clear(store, atlas, site):
    """Take back every tree whose ground is no longer plain (the place was
    redrawn). Run once at the room's start."""
    with store.tx() as tx:
        rows = tx.execute("SELECT id, dx, dy FROM pond_trees WHERE pond = ? AND dx IS NOT NULL",
                          (site.address,)).fetchall()
        for row in rows:
            if not free(atlas, site, row["dx"], row["dy"]):
                tx.execute("UPDATE pond_trees SET dx = NULL, dy = NULL WHERE pond = ? AND id = ?",
                           (site.address, row["id"]))
