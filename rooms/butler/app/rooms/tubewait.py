# rooms/butler/app/rooms/tubewait.py — following the tube room's downloads
# until they have ended (tube.wait) and fetching a failed one again
# (tube.retry), both bounded by the butler's tally (core/tally.py).
#
# A fetch here is a set of addresses: the ones a wait names (its key in the
# tally is a fingerprint of them, never an address), or, for a wait without
# addresses, what was downloading or waiting when it began (the key "all"),
# with the addresses of the adds `butler pending` still lists.
# That set stays as it is until all of it has ended: a followed channel's
# new uploads do not join it, and the next set is a fetch of its own, not
# one more try of the last one. One look turns the set into one state
# (rooms/tubelook.py). The wall, "unavailable", a site that lets no VPN
# address in and a page the house's downloader cannot read end the fetch at
# once (exhausted): none is helped by waiting or by trying again. An address
# is tried again at most three times in two hours, whichever way: fetched
# again with tube.retry, or cancelled and added anew. The tally keeps what
# a fetch spent across a cancel and a new add, tube.retry and tube.add ask
# it before they send anything (tally.may), and the room's own count per
# address (rooms/tubeparts.py) holds when the same address comes back in
# another set.
#
# The sets overlap (an add's addresses followed in a wait over more, or
# over fewer after a cancel), and the tally knows each only by its key. So
# a wait over a new set goes on with what the fetches it covers already
# know, and a wait that was judged settles the other fetches with what it
# saw (rooms/tubesets.py): no download that hangs gets a new patience by
# being waited for in another combination, and `butler pending` keeps no
# add as "not looked at yet" that was followed all along.

from core import shape, tally
from core.opkit import Refused
from rooms import tubelook as looks
from rooms import tubeparts as parts
from rooms import tubesend as send
from rooms import tubesets as sets
from rooms import tubewords as words

ROOM = parts.ROOM
KIND, SOUND = looks.KIND, looks.SOUND   # what this room fetches (core/ways.py)
key, budget = sets.key, sets.budget     # a set's name in the tally, and its tries
ALL = sets.EVERYTHING
AGAIN_ALL = sets.NEXT
AGAIN = "butler tube.wait '{\"urls\": [the same addresses]}'"
WAIT_MAX = 9
RETRY_CAP = 15          # failed entries one tube.retry fetches again (as the house's own recovery)

SAYS = {
    "fine": "On its way. Run `%(again)s` again; it comes back within "
            "%(next)s, or sooner when all of it has ended or something "
            "needs a decision.",
    "slow": "It is alive but has come no closer for a long time. Keep "
            "following it with `%(again)s`, or end it with `butler "
            "tube.cancel`.",
    "done": "All of it has ended. What is under \"finished\" is saved, "
            "and its \"path\" is where the room wrote the file, as the "
            "Files room names it (a row with \"on_disk\": false has left "
            "that place since). Nothing more to wait for.",
    "hold": "An upcoming live stream (\"starts\" says when): the room "
            "records it by itself once it begins. Nothing to do until "
            "then: tell the user and stop waiting. `butler tube.cancel` "
            "takes it out of the room's line.",
    "stalled": "Nothing about it has moved. Look once at `butler "
               "tube.list`: while another download of the room's line "
               "moves, this one only waits its turn and `%(again)s` follows "
               "it on. When the whole line stands still, the room itself "
               "hangs: tell the user. One download that hangs while others "
               "move can be ended with `butler tube.cancel` and added anew "
               "with `butler tube.add`: that is one of the "
               + str(parts.RETRIES) + " tries an address has in two hours, "
               "and when they are spent the butler refuses the add.",
    "trouble": "It needs a decision: read \"failed\" and \"waiting\" in "
               "this answer and take the step a row names, then run "
               "`%(again)s`.",
    "trouble:failed": "Read \"failed\": each row has its cause and its own "
                      "what_now, which names the step for that row. Where "
                      "it names `butler tube.retry`, that fetches the row's "
                      "url again (one address at most "
                      + str(parts.RETRIES) + " times); then run "
                      "`%(again)s`. When a row's what_now says fetching "
                      "again does not help, or that the butler does not "
                      "fetch it again, tell the user.",
    "trouble:held": "It waits for a start: it was added on the Tube page "
                    "without one. The user starts it there, or `butler "
                    "tube.cancel` takes it out. Waiting here does not "
                    "start it.",
    "trouble:unknown": "The room has no entry for these addresses. A "
                       "playlist or a channel is listed by its videos' own "
                       "addresses, and a short link under the site's full "
                       "address: `butler tube.list` shows what the room "
                       "has, and `butler tube.wait` without urls follows "
                       "whatever is on its way. When tube.list does not "
                       "show it either, tell the user: the room did not "
                       "keep it.",
    "exhausted:wall": "Stop here: add nothing and retry nothing. "
                      + parts.WALL + " Tell the user exactly that. After "
                      "the hop the house fetches the failed ones again by "
                      "itself, and `butler tube.list` shows them.",
    "exhausted:unavailable": "Stop following this address. "
                             + parts.UNAVAILABLE + " One other address of "
                             "the same thing may be tried: find it on the "
                             "web and give it to `butler tube.add`. When "
                             "that one is not available either, or there "
                             "is none, tell the user and stop.",
    "exhausted:blocked": "Stop following this address. " + parts.BLOCKED,
    "exhausted:reader": "Stop following this address. " + parts.READER,
}
# A download that was cancelled leaves no entry, so the refusal says that
# tube.list shows one only when the room has it, and names the time from
# which the address goes out again.
SPENT = ("That address was tried again %d times within two hours (fetched "
         "again, or ended and added anew), and that is as often as the "
         "butler sends one address: nothing more is sent for it %s. `butler "
         "tube.list` shows its entry when the room has one: a finished one "
         "is saved (\"path\" says where), a failed one carries what the "
         "downloader said; a download that was cancelled left none. Tell the "
         "user where it stands.")


def spent(app, url=None):
    """The sentence for an address whose tries are spent, with the time
    from which it goes out again when one address is meant."""
    until = parts.free_at(app, url) if url is not None else None
    return SPENT % (parts.RETRIES, "before %s (two hours after its last try)" % until
                    if until else "until two hours after its last try")


def may(ctx, urls, adding=False):
    """Refused when one more try for these addresses is one too many: the
    tally's budget of their fetch is spent, or the address itself was
    tried RETRIES times within two hours. An errand that tries once more
    asks here before it sends anything. A fetch that ended well is no
    reason to refuse a new add."""
    app, name = ctx.app, key(urls)
    past = app.tally.peek(ROOM, name)
    if past is not None and not (adding and past.verdict == "done"):
        # the budget alone: the wall has its own gate ("anyway")
        app.tally.may(ROOM, name, budget(urls), given_up=False)
    if len(urls) == 1 and parts.spent(app, urls[0], adding):
        raise Refused("spent", spent(app, urls[0]), 409)


def _everything(app, lists):
    """The addresses a wait without urls follows: what was downloading or
    waiting when it began, kept until all of that has ended, so that what
    comes later does not join. A new set begins a new fetch, and it is no
    further try of the last set: what that one spent is not carried on."""
    kept = parts.memory(app)
    now = list(parts.by_url(lists["queue"] + lists["pending"]))
    with kept.lock:
        have = kept.everything
        new = have is None or (have["settled"] and sorted(now) != sorted(have["urls"]))
        if new:
            have = kept.everything = {"urls": now, "settled": False}
    if new:
        past = app.tally.peek(ROOM, ALL)
        if past is not None:            # other downloads: it owes them nothing
            past.tries, past.fails, past.verdict = 0, [], ""
            app.tally.close(ROOM, ALL)
        app.tally.begin(ROOM, ALL, AGAIN_ALL, KIND)
    return have


def _wait(ctx):
    app = ctx.app
    named = send.urls_arg(ctx, listed=True) if ctx.args.has("urls") else []
    minutes = ctx.args.whole("minutes", 1, WAIT_MAX, required=False)
    first = [parts.history(app)]
    everything = None if named else _everything(app, first[0])
    # without urls: what was on its way, and what the butler's own adds
    # brought and `butler pending` still lists (rooms/tubesets.py: followed)
    tracked = named or everything["urls"] + [
        url for url in sets.followed(app) if url not in everything["urls"]]
    name, again = (key(named), AGAIN) if named else (ALL, AGAIN_ALL)
    fetch = app.tally.fetch(ROOM, name, again)
    most = budget(tracked)
    seen = {}

    def read():
        seen["quiet"] = True            # until this look has come back
        lists = first.pop() if first else parts.history(app)
        answer, kind, later = looks.look(app, lists, tracked)
        if not fetch.checks and not fetch.mark:
            # nobody has looked at this set yet: it goes on with what the
            # fetches it covers know, not with a patience of its own
            sets.seed(app, fetch, name, tracked, lists, answer)
        seen.update(lists=lists, later=later, quiet=False)
        fetch.kind = kind or fetch.kind or KIND
        return answer

    # the room's percent is of one file: a lower one is the next file, no
    # fall; and it has one download per address, so only tries are counted
    answer = tally.wait(ctx, name, read, again, minutes=minutes, budget=most,
                        says=SAYS, quiet=sets.QUIET, failed=None, falls=False)
    looks.told(app, answer, seen["later"])
    saved = looks.several(app, answer.get("finished") or ())
    if saved and all(row.get("on_disk") is False for row in saved):
        answer.pop("hint", None)        # nothing lies at a "path" for the hint's move
    why = looks.FINAL.get(answer["state"])
    if why and answer["check"]["verdict"] != "exhausted":
        # neither waiting nor trying again helps: the fetch ends here, and
        # the tally says so at once for as long as nothing changes
        fetch.over, fetch.over_why, fetch.verdict = fetch.mark, why, "exhausted"
        answer["check"] = tally.block(fetch, "exhausted", why, app.clock(),
                                      answer["waited_seconds"], most, SAYS,
                                      fails=False)
        app.tally.save()
    done = answer["state"] == "done"
    # which addresses this fetch is about, for the waits that come after it
    parts.began(app, name, tracked if tracked and not done else None)
    if not seen["quiet"]:               # a wait whose last look failed knows nothing new
        sets.settle(app, name, tracked, seen["lists"],
                    answer["check"]["verdict"] == "exhausted")
        if answer["state"] == "unknown":
            # the room lists none of these (any more): this answer says so,
            # and nothing is left that `butler pending` could send anybody to
            sets.gone(app, seen["lists"])
            app.tally.close(ROOM, name)
            parts.began(app, name)
    if everything is not None:
        with parts.memory(app).lock:
            everything["settled"] = answer["state"] not in looks.MOVING
        if not tracked and done:
            app.tally.close(ROOM, ALL)      # nothing was followed
    return answer


def _one(ctx, url, anyway, on_way, ended):
    """tube.retry with one address."""
    app = ctx.app
    if url not in on_way and url not in ended:
        listed = parts.listed_as(app, url)
        url = listed[0] if len(listed) == 1 else url
        if not send.fine(url):          # the room's own name for it is one the door refuses
            raise Refused("not_sent", words.NO_RETRY, 409)
        may(ctx, [url])                 # asked again under the room's own address
    follow = "Follow it with `%s`." % send.command([url])
    if url in on_way:
        return {"retried": False, "did": ["nothing: it is on its way already"],
                "hint": follow,
                "note": "Nothing was sent: that one is on its way already."}
    entry = ended.get(url)
    if entry is None:
        raise Refused("unknown", "The room has no failed entry with that "
                      "address; `butler tube.list` shows them with their "
                      "url (a row that has a \"handle\" is named by that).",
                      404)
    if entry.get("status") != "error":
        raise Refused("not_failed", "That entry did not fail, so there is "
                      "nothing to fetch again. `butler tube.add` fetches an "
                      "address anew.", 409)
    hopeless = parts.cause(parts.said(entry))
    if hopeless[0] in parts.HOPELESS:
        raise Refused(hopeless[0], "Nothing was sent, and no try was "
                      "counted. " + hopeless[1], 409)
    kind = SOUND if entry.get("download_type") == "audio" else KIND
    send.gate(ctx, anyway, [url])
    send.sent(app, "/retry", {"id": url})
    count = parts.tries(app, url, retried=1)[0]
    fetch = app.tally.act(ROOM, key([url]), "retry", AGAIN, kind)
    parts.began(app, key([url]), [url])     # a wait over more addresses counts for it
    sets.anew(app, key([url]), [url])
    return {"retried": True, "hint": follow,
            "tries": "%d of %d" % (max(count, fetch.tries), parts.RETRIES)}


def _retry(ctx):
    app = ctx.app
    if ctx.args.has("url") == ctx.args.flag("failed"):
        raise Refused("bad_args", "tube.retry takes either “url” (one failed "
                      "entry) or \"failed\": true (every failed one the site "
                      "did not call unavailable); see `butler help "
                      "tube.retry`.")
    anyway = ctx.args.flag("anyway")
    url = send.retry_arg(ctx) if ctx.args.has("url") else None
    if url is not None:
        may(ctx, [url])                 # before anything is asked of the room
    lists = parts.history(app)
    on_way = parts.by_url(lists["queue"] + lists["pending"])
    if url is not None:
        return _one(ctx, url, anyway, on_way,
                    parts.by_url(parts.newest_first(lists["done"])))
    urls, seen, left = [], [], {"unavailable": 0, "blocked": 0, "reader": 0,
                                "on_its_way": 0, "spent": 0, "not_sent": 0}
    for entry in parts.newest_first(lists["done"]):
        url = entry.get("url")
        if entry.get("status") != "error" or url in seen:
            continue
        seen.append(url)
        if not send.fine(url):          # the butler has the room fetch no such address
            left["not_sent"] += 1
            continue
        if parts.cause(parts.said(entry))[0] in parts.HOPELESS:
            left[parts.cause(parts.said(entry))[0]] += 1
        elif url in on_way:     # fetched again already: its old entry stays until that ends
            left["on_its_way"] += 1
        elif parts.spent(app, url):
            left["spent"] += 1
        else:
            urls.append(url)
    urls, more = shape.capped(urls, RETRY_CAP)
    if urls:
        send.gate(ctx, anyway, urls)
        out = send.batch(ctx, urls, "/retry", lambda url: {"id": url}, "retried",
                         after=lambda url: parts.tries(app, url, retried=1))
        if any(row["retried"] for row in out["results"]):
            out["hint"] = "Follow them with `%s`." % AGAIN_ALL
    else:
        out = {"results": [], "did": ["nothing: no failed entry was sent again"],
               "note": "No failed entry that fetching again can help."}
    if more:
        out["more"] = more
        out["more_note"] = (
            "%d more failed entries are left. The same call fetches the "
            "next ones: what was sent now is skipped while it is on its "
            "way, and no address is fetched again more than %d times."
            % (more, parts.RETRIES))
    if left["on_its_way"]:
        out["on_its_way"] = left["on_its_way"]
    if left["spent"]:
        out["left_spent"] = left["spent"]
        out["spent_note"] = spent(app)
    if left["unavailable"]:
        out["left_unavailable"] = left["unavailable"]
        out["unavailable_note"] = parts.UNAVAILABLE
    if left["blocked"]:
        out["left_blocked"] = left["blocked"]
        out["blocked_note"] = parts.BLOCKED
    if left["reader"]:
        out["left_unreadable"] = left["reader"]
        out["unreadable_note"] = parts.READER
    if left["not_sent"]:
        out["left_not_sent"] = left["not_sent"]
        out["not_sent_note"] = words.NOT_SWEPT
    return out
