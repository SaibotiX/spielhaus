# rooms/butler/app/core/tallyrepeat.py — the tally's count for an errand
# that could not finish because a room is still busy (core/tally.py passes
# repeat() on as tally.repeat, so the rooms meet one name). A fetch is
# bounded by its checks and its budget; this is the same bound for an
# answer that only says "once more": the room is still loading, its
# database does not answer, a search still runs, a player room does not
# show a title yet. The calls are counted, and after a few of them, or
# after a while, the answer says to stop and names the next way. Kept
# beside the tally so that neither file grows past what one reads in one go.

from core.tallytext import BUDGET, block, span


def repeat(ctx, key, word, again, patience=150.0, most=3, kind="", says=None,
           listed=False):
    """The "check" block for an errand that could not finish because the
    room is still busy with `word` ("loading"). The first calls are "fine"
    (ask once more); once `patience` seconds have passed since the first,
    or `most` calls were made, it is "exhausted" and names the next way.
    `listed` puts the count into `butler pending` (a title a player room
    does not show is worth knowing in the next conversation; a room that
    was busy for a moment is not). Only a listed count keeps `again`, so
    it must then hold ids only: a command with a title's words in it is
    used for this answer and never written down."""
    app, room = ctx.app, ctx.op.room
    fetch = app.tally.fetch(room, key, again if listed else "", kind)
    fetch.followed = fetch.followed or listed
    now = app.clock()
    if fetch.word != word:
        fetch.word, fetch.asked, fetch.since = word, 0, now
    fetch.asked += 1
    fetch.state, fetch.looked = word, now
    over = now - fetch.since >= patience or fetch.asked >= most
    verdict = "exhausted" if over else "fine"
    why = ("the room still said %s after %s and %d calls"
           % (word, span(now - fetch.since), fetch.asked)) if over else ""
    fetch.checks += 1
    fetch.verdict = verdict
    fetch.step = 0
    out = block(fetch, verdict, why, now, 0, BUDGET, says, again,
                own=app.tally.way(room, key))
    out.pop("waited", None)
    app.tally.save()
    return out
