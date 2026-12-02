# rooms/butler/app/rooms/tubewall.py — the wall of a site: what the butler
# remembers about a site that refused the house's VPN exit (its bot wall
# or a rate limit), and for how long nothing more is sent there.
#
# A wall is one site's word about the house's exit, and another site has
# not said it: an address on another site is not held back for it. So the
# hour is counted per site (site()): the last two parts of an address's host, and
# the video site's short and cookie-less hosts as that site.
#
# Helpers only: no errand lives here and nothing here talks to a room. The
# memory (Walls) is a part of the tube room's (rooms/tubeparts.py: Memory),
# guarded by that one's lock, kept in the butler's own head and forgotten
# by a restart.

import urllib.parse

from core.opkit import Refused
from rooms.tubewords import STILL_WALL

HOUR = 3600.0
INSIST = 2              # sends with "anyway" that may end on the wall within an hour
SAME = {"youtu.be": "youtube.com", "youtube-nocookie.com": "youtube.com"}
SECOND = ("co", "com", "org", "net", "ac", "gov", "edu", "or", "ne")     # example.co.uk


def site(url):
    """The site of an address, as a wall is counted: the last two parts of
    its host (three for a name like example.co.uk), so that every host of
    one site is that site. "" when the address names no host."""
    try:
        host = urllib.parse.urlsplit(url).hostname if isinstance(url, str) else None
    except ValueError:
        host = None
    labels = (host or "").rstrip(".").lower().split(".")
    keep = 3 if len(labels) > 2 and len(labels[-1]) == 2 and labels[-2] in SECOND else 2
    name = ".".join(labels[-keep:])
    return SAME.get(name, name)


class Walls:
    """The walls the butler knows of."""

    def __init__(self):
        self.looked = None      # when the room's lists were last read
        self.failed = {}        # a wall failure ("address|time") -> when it happened, as far as known
        self.struck = {}        # a site -> when it last refused a send with its wall
        self.insisting = None   # when a send went out with "anyway", the wall not seen since
        self.insisted = []      # when such a send ended on the wall


def minutes(left):
    """Seconds as whole minutes, rounded up, at least one."""
    return max(1, int((left + 59.0) // 60))


def _insisting(kept, now):
    """True when a send with "anyway" went out within the last hour and
    the wall was not seen since."""
    return kept.insisting is not None and now - kept.insisting < HOUR


def _counted(kept, now):
    """The wall was seen: a send that went out with "anyway" ended on it."""
    if _insisting(kept, now):
        kept.insisted.append(now)
        kept.insisting = None


def note(kept, now, failures):
    """Remember when each wall failure the room lists happened; `failures`
    is [("address|time" of the entry, the entry's own time in seconds or
    None)]. An entry only carries the time it was added, and a download
    can wait in the room's line for hours before the site refuses it. So
    a failure that was not there when the butler looked less than an hour
    ago counts from now; one the butler cannot know better counts from its
    own time."""
    recent = kept.looked is not None and now - kept.looked < HOUR
    seen = {}
    for name, own in failures:
        when = kept.failed.get(name)
        if when is None:
            when = now if recent else min(now, own or 0.0)
            if recent:
                _counted(kept, now)
        seen[name] = when
    kept.failed, kept.looked = seen, now


def fresh(kept, now):
    """{site: for how many seconds its wall still counts as fresh}: a
    download from there failed on it, or the site refused a send with it,
    within the last hour. A site that is not in it is not held back."""
    left = {}
    marks = [(site(name.rsplit("|", 1)[0]), when) for name, when in kept.failed.items()]
    for place, when in marks + list(kept.struck.items()):
        if when + HOUR > now:
            left[place] = max(left.get(place, 0.0), when + HOUR - now)
    return left


def holds(fresh, url):
    """Whether one of the walls in `fresh` (fresh()) holds back the
    address `url`: the wall of its own site, or one whose site the butler
    does not know (a send without an address, an entry without one), which
    holds back every address, because it may be this one's."""
    return "" in fresh or site(url) in fresh


def insist(kept, now):
    """A send is about to go out although the wall is fresh ("anyway").
    Refused when INSIST such sends ended on the wall within an hour: the
    hop that was reported did not help, and more would make it worse."""
    kept.insisted = [when for when in kept.insisted if now - when < HOUR]
    if len(kept.insisted) >= INSIST:
        left = kept.insisted[0] + HOUR - now
        raise Refused("wall", STILL_WALL % (len(kept.insisted), minutes(left)), 503)
    kept.insisting = now


def strike(kept, now, url):
    """The site of `url` refused a send with its wall. Such a refusal
    leaves no entry in the room's lists, so it is remembered here: that
    site is held back for an hour from now. It also counts against
    "anyway" when the send went out with it."""
    kept.struck = {place: when for place, when in kept.struck.items()
                   if when + HOUR > now}
    kept.struck[site(url)] = now
    _counted(kept, now)
