# rooms/world/app/game/reach.py — walks the world by tiles, as a player would,
# to say of every keeper how it is reached from the bed: after how many
# steps, and after how many wins against other keepers.
#
# A keeper that has not been beaten lets nobody pass within a tile of it (it
# closes a passage three tiles wide) and greets whoever comes near. So the
# walk goes in rounds: first with every keeper barring its way, which finds
# the keepers anybody can walk up to (0 wins); then with those out of the
# way, which finds the ones behind them (1 win); and so on. A keeper no
# round finds can never be met: the world's check refuses such a world.
#
# The walk knows tiles only: a thing's footprint (a house, a lantern) is
# smaller than a tile and is left out, so a way that only exists between
# two footprints counts as open. The numbers are for building the world
# (tools/map.py prints them), not for the game.

import collections
import math

BAR = 1                      # tiles to every side of a keeper that nobody passes
MEET = 2.3                   # tiles: how near a player comes before being greeted
AROUND = ((1, 0), (-1, 0), (0, 1), (0, -1))


def _flood(open_tiles, doors, start):
    """Steps from `start` to every tile that can be walked to: tile -> n."""
    steps = {start: 0} if start in open_tiles else {}
    queue = collections.deque(steps)
    while queue:
        tile = queue.popleft()
        space, x, y = tile
        near = [(space, x + dx, y + dy) for dx, dy in AROUND]
        if tile in doors:
            near.append(doors[tile])
        for other in near:
            if other in open_tiles and other not in steps:
                steps[other] = steps[tile] + 1
                queue.append(other)
    return steps


def survey(walkable, doors, start, keepers):
    """walkable: the tiles (space, x, y) one can stand on; doors: a door's
    tile -> the tile it leads to; start: where the player wakes up;
    keepers: encounter id -> the tile it stands on.

    Answers {encounter id: {"wins": n, "steps": n}} for every keeper that
    can be met at all."""
    found = {}
    wins = 0
    while len(found) < len(keepers):
        barred = {(space, x + dx, y + dy)
                  for name, (space, x, y) in keepers.items() if name not in found
                  for dx in range(-BAR, BAR + 1) for dy in range(-BAR, BAR + 1)}
        steps = _flood(walkable - barred, doors, start)
        met = {}
        for name, (space, x, y) in keepers.items():
            if name in found:
                continue
            near = [count for (where, tx, ty), count in steps.items()
                    if where == space and math.hypot(tx - x, ty - y) < MEET]
            if near:
                met[name] = {"wins": wins, "steps": min(near)}
        if not met:
            break
        found.update(met)
        wins += 1
    return found
