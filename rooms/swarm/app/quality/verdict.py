# rooms/swarm/app/quality/verdict.py — what a check's numbers mean, and when
# the same torrent is looked at again.
#
# Four states, from the best news to the worst:
#   seeded        a peer that holds every piece answered the prober. This is
#                 the only state the room calls alive: somebody reachable
#                 can hand over the whole torrent.
#   partial       peers answered, none of them complete (union_have says how
#                 much they hold together)
#   unreachable   the DHT named peers, none answered a call
#   silent        the DHT named no peer at all
# The house's download room sits behind the same kind of VPN exit as the
# prober (no port can be opened from outside), so "reachable for the
# prober" is "reachable for a download" here.
#
# A torrent that stays the same is looked at less and less often; any
# change starts again at the short end. One check without a seed proves
# little (a seed at home sleeps at night), so "dead" is said only after
# DEAD_MISSES checks in a row without a seed, the last seed more than
# DEAD_AFTER ago. The steps are fixed starting values; the audit
# (stats.py) counts how often a verdict of a given age still holds, which
# shows whether they fit.

import random

from db.schema import PARTIAL, SEEDED, SILENT, UNREACHABLE

HOUR = 3600.0
SEEDED_STEPS = (6 * HOUR, 12 * HOUR, 24 * HOUR, 48 * HOUR, 96 * HOUR, 168 * HOUR)
MISS_STEPS = (2 * HOUR, 8 * HOUR, 24 * HOUR, 72 * HOUR, 168 * HOUR)
DEAD_MISSES = 3
DEAD_AFTER = 72 * HOUR
FRESH = 24 * HOUR                     # a "seeded" this young is shown without a question mark


def state_of(result):
    """The state a check's numbers stand for."""
    if result["seeds"] >= 1:
        return SEEDED
    if result["connected"] >= 1:
        return PARTIAL
    if result["peers_found"] >= 1:
        return UNREACHABLE
    return SILENT


def follow_up(state, previous, spread=random.random):
    """(step, misses, seconds until the next check) after a check that found
    `state`; `previous` is (state, step, misses) of the check before, or None."""
    before_state, before_step, before_misses = previous or (None, 0, 0)
    if state == SEEDED:
        step = min(before_step + 1, len(SEEDED_STEPS) - 1) if before_state == SEEDED else 0
        wait, misses = SEEDED_STEPS[step], 0
    else:
        misses = min(before_misses + 1, 1000)
        step = 0
        wait = MISS_STEPS[min(misses, len(MISS_STEPS)) - 1]
    return step, misses, wait * (0.9 + 0.2 * spread())    # spread: not all at the same minute


def is_dead(state, misses, seeded_age):
    """True for a torrent the room calls a dead end. `seeded_age` is how
    many seconds ago a seed was last seen, None for never."""
    return state != SEEDED and misses >= DEAD_MISSES and (seeded_age is None or seeded_age > DEAD_AFTER)
