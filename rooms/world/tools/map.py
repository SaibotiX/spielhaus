#!/usr/bin/env python3
# rooms/world/tools/map.py — the world as letters, for whoever builds it: where
# the map (www/world/world.json) puts each grid, how the trails run between
# them, and how far a player walks from the bed to each keeper.
#
#   python3 rooms/world/tools/map.py
#
# It reads the world's files with the server's own check (app/game/atlas.py),
# so a world that does not fit is refused here with the same sentence the
# room would give at its start. Each plane is printed with a letter for
# every grid, ":" for a trail's ground and "." for what lies between. The
# table below it says of every encounter how many steps it is from the bed,
# how many seconds that is on foot, and how many keepers must be beaten on
# the way ("open" for none): the numbers the world's rules about walking
# time and about the open ring around home are checked against. Last it
# lists what can be done in each grid: its features, each with its plan.
# Standard library only; never mounted into the container.

import os
import string
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOM = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOM, "app"))

import main
from core import static
from game import atlas as atlasmod

TILES_A_SECOND = 4.4         # the player's pace (www/characters/player/options.js)


def run():
    games = {game.NAME: game.LEVELS for game in main.GAMES}
    try:
        atlas = atlasmod.Atlas(static.Files(os.path.join(ROOM, "www")), games)
    except (atlasmod.BadWorld, static.BadName) as error:
        sys.exit("map: the world does not fit: %s" % error)
    grids = [place for place in atlas.grids if "data" not in place]
    letters = {}                 # a grid's own first letter where no other grid took it
    spare = [letter for letter in string.ascii_uppercase]
    for grid_id in sorted(place["id"] for place in grids):
        taken = grid_id[0] in letters.values()
        letters[grid_id] = spare.pop(0) if taken else grid_id[0]
    for space in atlas.spaces:
        here = [place for place in atlas.grids if place["space"] == space]
        if not here:
            continue
        left = min(place["x"] for place in here) - 1
        top = min(place["y"] for place in here) - 1
        right = max(place["x"] + place["width"] for place in here) + 1
        bottom = max(place["y"] + place["height"] for place in here) + 1
        print("\nthe plane %s (%d x %d tiles, its top-left corner at %d, %d)"
              % (space, right - left, bottom - top, left, top))
        for y in range(top, bottom):
            found = (atlas.tile(space, x, y) for x in range(left, right))
            print("  " + "".join("." if what is None else ":" if what == "trail"
                                 else letters[what] for what in found))
        print("  " + "   ".join("%s %s" % (letters[place["id"]], place["id"])
                                for place in here if "data" not in place))
    print("\non foot from the bed, at %.1f tiles a second:" % TILES_A_SECOND)
    for name, walk in sorted(atlas.walk.items(), key=lambda item: item[1]["steps"]):
        gated = "open" if walk["wins"] == 0 else "after %d win(s)" % walk["wins"]
        print("  %-22s %3d steps  %4.0f s  %s"
              % (name, walk["steps"], walk["steps"] / TILES_A_SECOND, gated))
    print("\nwhat can be done where (a grid's features, each with its plan):")
    for grid_id, features in sorted(atlas.features.items()):
        if features:
            print("  %-10s %s" % (grid_id, ", ".join("%s (%s)" % (name, about["plan"])
                                                    for name, about in features.items())))


if __name__ == "__main__":
    run()
