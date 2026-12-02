# rooms/butler/app/rooms/torrentsasked.py — a reannounce as a step of a
# fetch. When the trackers of a torrent are asked again (torrents.reannounce)
# and a grab of the indexers room follows that torrent, the asking is one of
# the fetch's tries. Only helpers: rooms/torrents.py tells it here (tried),
# rooms/indexerswait.py asks whether it helped (in_vain), and
# rooms/indexersgrab.py tells such a step from a grab (a_step). Nothing
# registers this module.
#
# So the wait right after a reannounce lists it under "tried" and does not
# name it as the step to take once more.
#
# What is kept is one line of the fetch's log in the tally ("reannounce at
# 80 percent"): the step, and how far the torrent was when it was taken, as
# the client said it at that moment. Whether the step helped is asked of
# that number alone: the torrent is further now, or it is not. (The
# tally's own "when did it last come closer" also moves when a look merely
# finds another state word, so it cannot tell.) And the step is taken for
# the very download that is on its way:
# what the tally knows of how far it had come stays (core/tally.py: act
# with `same`), so that one which loses what it had after the step is still
# told as fallen back.

import re

from core import tally

from rooms import torrentsparts as parts

GRABS = parts.GRABS
ASKED_AGAIN = "reannounce"              # how the line of such a step begins under "tried"
AT = ASKED_AGAIN + " at %d percent"     # ... and how it says how far the torrent was then
READ = re.compile(re.escape(ASKED_AGAIN) + r" at (\d{1,3}) percent")


def a_step(what):
    """True for the line a reannounce left in a fetch's log: a step for
    the download that is there, not a grab of one."""
    return isinstance(what, str) and what.startswith(ASKED_AGAIN)


def tried(app, download_id, row):
    """The trackers of one torrent were asked again; `row` is the torrent
    as an errand shows it, read from the client just before. When a grab of
    the indexers room follows it, that is a try of its fetch: the wait's
    check lists it under "tried" and gives the torrent a full patience
    again. True when it was counted. Not for a torrent no fetch follows,
    not for a fetch that has ended or has arrived (a reannounce takes
    nothing up again that nobody follows), and not for a torrent that is
    not of the inbox: no wait of the indexers room follows another one."""
    key = parts.fetch_key(download_id)
    past = app.tally.peek(GRABS, key)
    if (past is None or not past.followed or past.verdict == "done"
            or past.ended(tally.BUDGET) or row.get("category") != parts.INBOX):
        return False
    percent = row.get("percent")
    app.tally.act(GRABS, key, AT % percent if type(percent) is int else ASKED_AGAIN,
                  same=True)
    return True


def in_vain(app, key, percent):
    """True when the trackers of the torrent the fetch `key` follows were
    asked again and the torrent, at `percent` now, is no further than it
    was at the last such step. A stalled check then says that asking did
    not help and names the next step, not the same one once more. False
    when no such step was taken, or when one of the two numbers is not
    known: then the check's plain sentence stands."""
    past = app.tally.peek(GRABS, key)
    steps = [what for _when, what in past.log if a_step(what)] if past is not None else []
    then = READ.fullmatch(steps[-1]) if steps else None
    return then is not None and type(percent) is int and percent <= int(then.group(1))
