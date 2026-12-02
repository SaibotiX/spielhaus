# rooms/butler/app/rooms/tube.py — the tube room (MeTube): save a video or
# its sound from a web address into the library (the Files room shows it
# under tube), see what is downloading, waiting or done, follow a download
# until it has ended, fetch a failed one again, and follow a channel or
# playlist so its new uploads are fetched by themselves. It is also the
# house's second way for music: a song the music room cannot fetch is
# saved here as sound, and its finished row says where the file is.
#
# MeTube has no login, so these errands guard what they send instead
# (rooms/tubesend.py): an address must be a plain http or https address of
# a site on the web, and a request carries exactly the fields MeTube needs,
# never a folder, a name prefix, download options or cookies. The errands
# that take something away (a finished entry with its file, a download on
# its way, a followed channel) are the care errands (rooms/tubecare.py).
#
# The site behind most addresses blocks a VPN exit that asks too fast (its
# bot wall), so every request that makes the room read a page is sent at
# least ten seconds after the last one, across calls (rooms/tubeparts.py),
# a list stops at the first wall, and nothing is sent to a site while a
# download from there failed on its wall within the last hour (the hour is
# counted per site: rooms/tubewall.py). The wall is a verdict, never a
# loop: a wait that meets it says "exhausted" with the sentence for the
# user, and "anyway" opens the gate only as long as the wall does not come
# back. A failure is named in the house's words; the downloader's own
# advice (sign in, pass a browser's login) is cut off and never passed on.
# Every wait is one bounded check of the butler's tally (rooms/tubewait.py).

from core import client as clientmod
from core import shape, tally
from core.opkit import Op, Refused
from rooms import tubelook
from rooms import tubenames as names
from rooms import tubeparts as parts
from rooms import tubesend as send
from rooms import tubewait as wait

ROOM = 'tube'
DOES = 'videos from the web: save one (or its sound), follow a channel'
SECRETS = ()
PING = '/version'
KIND = wait.KIND
LISTED = 30
NOT_LISTED = ("The room lists nothing under this address. A playlist or a "
              "channel is listed by its videos' own addresses and a short "
              "link under the site's full address; a download that was "
              "cancelled left no entry.")
SHOWN = 5               # addresses an add names as the room lists them
restarted = wait.sets.restarted         # what the butler does when it starts
pending = wait.sets.shown               # how `butler pending` shows this room's rows


def _begin(ctx, urls, fields):
    """The room took these addresses: their fetch starts new in the tally,
    and the butler remembers which addresses it is about, so that a wait
    over another combination of them counts for it (rooms/tubewait.py)."""
    kind = wait.SOUND if fields["download_type"] == "audio" else KIND
    ctx.app.tally.begin(ROOM, wait.key(urls), wait.AGAIN, kind)
    parts.began(ctx.app, wait.key(urls), urls)
    wait.sets.anew(ctx.app, wait.key(urls), urls)


def _add(ctx):
    app = ctx.app
    urls = send.one_or_more(ctx)
    fields = send.options(ctx)
    anyway = ctx.args.flag("anyway")
    wait.may(ctx, urls, adding=True)    # an add of what was tried before is one more try
    state = {"lists": parts.history(app)}
    send.gate(ctx, anyway, urls)
    listed = []

    def took(url):
        """What came of an add the room said yes to: None when something
        new is on its way, else the sentence for an add of which nothing
        new stands in the room's lists."""
        before = send.known(state["lists"])
        try:
            state["lists"], fresh = send.learn(app, url, before)
        except Refused:
            return None                 # the add was taken; only the look after it failed
        if not fresh:
            return send.nothing_new(app, url, state["lists"])
        listed.extend(one for one in fresh if one != url and one not in listed)
        return None

    def kept(url):
        """True when the room keeps an entry for an address it refused: it
        lists such an add as a failed one under what has ended."""
        before = send.known(state["lists"])
        try:
            state["lists"] = parts.history(app)
        except Refused:
            return False
        return any(entry.get("url") == url and entry.get("status") == "error"
                   and "%s|%s" % (url, entry.get("timestamp")) not in before
                   for entry in state["lists"]["done"])

    if ctx.args.has("urls"):
        out = send.batch(
            ctx, urls, "/add", lambda url: send.body(url, fields), "added",
            after=took, kept=kept, spent=lambda url: (
                wait.spent(app, url) if parts.spent(app, url, True) else None))
        taken = [row["url"] for row in out["results"] if row["added"]]
        if taken:
            _begin(ctx, taken, fields)
            out["hint"] = ("Follow them with `butler tube.wait` and the same "
                           "\"urls\" (those that were added).")
        else:                           # as the add of one address says it (send.NOT_ADDED)
            out["did"] = [send.NONE_ADDED]
        return out
    taken, said = send.post(app, "/add", send.body(urls[0], fields))
    if not taken:
        # The room's own no to this address is an answer, as a row of a
        # list has it and as the help says: with its cause and what_now,
        # not a refusal in plain words.
        out = dict({"added": False, "did": [send.NOT_ADDED]}, **parts.problem(said))
        if out["cause"] == "wall":
            parts.walled(app, urls[0])
        return send.declined(out, kept(urls[0]))
    note = parts.cut(said)
    nothing = send.untaken(app, urls[0], note) or took(urls[0])
    if nothing:                         # the room took nothing new: no fetch begins
        return {"added": False, "did": [send.NOT_ADDED], "note": nothing}
    _begin(ctx, urls, fields)
    out = {"added": True}
    if note:
        out["note"] = note
    if listed:                          # the room's own names: never with a login in one
        out.update(shape.listing("listed_as", listed, SHOWN))
        out["listed_as"] = [names.named(app, one) for one in out["listed_as"]]
    out["hint"] = ("Follow it with `%s`; its finished row says where the "
                   "file is." % send.command(urls))
    return out


def _list(ctx):
    one = send.url_arg(ctx, listed=True) if ctx.args.has("url") else None
    skip = ctx.args.whole("skip", 0, 100000, required=False, default=0)
    if one is not None and skip:
        raise Refused("bad_args", "tube.list takes “url” (one address) or "
                      "“skip” (older ended rows), not both; see `butler help "
                      "tube.list`.")
    lists = parts.history(ctx.app)
    out = {}
    fresh = parts.walls(ctx.app)
    if fresh:
        out["wall"] = True
        out["wall_sites"] = sorted(place for place in fresh if place)
        out["what_now"] = parts.WALL
    named = None if one is None else [one] + parts.listed_as(ctx.app, one)
    for name, rows in (("downloading", lists["queue"]),
                       ("waiting", lists["pending"]),
                       ("done", parts.newest_first(lists["done"]))):
        if named is not None:           # the rows of one address, wherever they stand
            rows = [entry for entry in rows if entry.get("url") in named]
        elif name == "done" and skip:
            out["skipped"], rows = min(skip, len(rows)), rows[skip:]
        part = shape.listing(name, rows, LISTED)
        out[name] = [send.row(ctx.app, entry, name == "downloading")
                     for entry in part[name]]
        if name == "done":              # an address that brought several files
            tubelook.several(ctx.app, out[name])
        if "more" in part:
            out["more_" + name] = part["more"]
    if named is not None and not any(out[name] for name in ("downloading", "waiting", "done")):
        out["note"] = NOT_LISTED
    return out


def _follow(ctx):
    url = send.url_arg(ctx)
    fields = send.options(ctx)
    parts.history(ctx.app)
    send.gate(ctx, urls=[url])
    note = send.sent(ctx.app, "/subscribe", send.body(url, fields))
    out = {"following": True}
    if note:
        out["note"] = note
    return out


def _checked(value):
    return parts.when(value) or shape.moment(value) or (
        None if isinstance(value, (bool, int, float)) else shape.clean(value, 40))


def _following(ctx):
    rows = []
    found = clientmod.as_list(parts.client(ctx.app).get("/subscriptions"))
    for item in found[:LISTED]:
        url = item.get("url")
        view = {"name": names.title(item.get("name"), url),
                "url": names.shown(url),
                "url_note": None if url is None or names.plain(url) else names.ODD,
                "enabled": (bool(item.get("enabled"))
                            if item.get("enabled") is not None else None),
                "every_minutes": shape.whole(item.get("check_interval_minutes")),
                "last_checked": _checked(item.get("last_checked")),
                "seen": shape.whole(item.get("seen_count"))}
        error = names.without(item.get("error"), names.login(url))
        if parts.cut(error):
            view.update(parts.problem(error))
        rows.append(names.handled(ctx.app, {
            key: value for key, value in view.items() if value is not None}, url))
    out = {"following": rows, "count": len(found)}
    if len(found) > len(rows):
        out["more"] = len(found) - len(rows)
    return out


def _check(ctx):
    parts.history(ctx.app)
    send.gate(ctx)
    try:
        send.sent(ctx.app, "/subscriptions/check", {})
    except Refused as refused:
        if refused.error != "slow":
            raise
        return {"checking": True,
                "note": refused.sentence + " Nothing more is needed: it "
                        "goes on by itself, and new uploads show in `butler "
                        "tube.list`. Do not start the check a second time."}
    return {"checking": True}


ARGS = ("url: an http:// or https:// address of a video, playlist or "
        "channel.",
        "kind: video (default) or audio (only the sound, always m4a in the "
        "best quality).",
        "quality: for video one of best (default), 2160, 1440, 1080, 720, "
        "480.")
WALLED = ("Nothing is sent to a site while a download from there failed on "
          "its wall within the last hour: the refusal then is the sentence "
          "for the user. An address on another site is not held back.")

OPS = [
    Op("tube.add", _add, '\'{"url": "https://...", "kind": "video"}\'',
       "Save a video (or only its sound) from the web into the library; the "
       "Files room shows it under tube.",
       details=ARGS + (
           "urls: instead of url, a list of 1 to %d addresses, added one "
           "after another." % send.URLS_CAP,
           "Music the music room cannot fetch: \"kind\": \"audio\" with "
           "the address of the song, then tube.wait. The finished row's "
           "\"path\" (tube/...) is the file's place in the Files room; "
           "files.move puts it under music/<Artist>/ and listen.scan shows "
           "it in the Listen room.",
           "anyway: true sends the add although a download from that site "
           "failed on its wall within the last hour; give it only after the user "
           "said the exit was hopped. When %d such sends end on the wall "
           "again, nothing more is sent for the rest of the hour."
           % parts.INSIST,
           "Several addresses go in one call with urls, then tube.wait with "
           "the same urls follows them until they have ended. The site "
           "blocks a VPN exit that asks too fast, so the butler sends one "
           "add every ten seconds at most (a loop of single adds waits just "
           "the same), and a list stops at the first refusal by the site's "
           "wall: the answer has \"added\" per address, \"not_tried\" and "
           "the house's sentence in \"stopped\".",
           "The room reads the address while it answers; the butler gives "
           "it two minutes. A playlist or channel can take longer: the "
           "refusal then says so, and the add must not be sent again "
           "(tube.list shows the videos once they are there, tube.wait "
           "without urls follows them).",
           "An address can bring more than one file (the tracks of an "
           "album page, one clip its page offers in several formats): "
           "the room takes all of them as one row, nothing tells that "
           "before the add, and no errand takes just one. The finished "
           "row says what came (\"where\", \"files\", \"others\"); "
           "files.delete takes what is not wanted.",
           "\"listed_as\": the room lists a short link under the site's "
           "full address and a playlist under its videos' own addresses; "
           "tube.wait takes either.",
           "An address that was added before is added again at most %d "
           "times in two hours (a tube.retry counts the same): after that "
           "the add is refused and nothing is sent, whether its last "
           "download failed or was saved. Cancelling a download and adding "
           "it anew does not start the count over."
           % parts.RETRIES,
           "\"added\": false with a note: the room took nothing new. "
           "It has the address in its line already (a download cancelled "
           "a moment ago takes up to fifteen seconds to end: add it again "
           "then): such a call is not counted as a try, begins no fetch, "
           "and tube.wait follows what is there. Or the room said yes and "
           "nothing new stands in its lists (a playlist whose videos are "
           "all listed already, a page with nothing to save): the note "
           "says so, and that call is counted.",
           "\"added\": false with \"problem\", \"cause\" and "
           "\"what_now\": the room could not take the address (the causes "
           "are those of tube.list). Nothing is on its way then; when the "
           "room keeps a failed entry for it all the same, a note says so "
           "and tube.delete takes that entry out."),
       example='butler tube.add \'{"url": "https://...", "kind": "audio"}\'',
       keys=("url", "urls", "kind", "quality", "anyway")),
    Op("tube.list", _list, "",
       "What the tube room is downloading, what waits for a start and what "
       "has ended (newest first), with percent, time left, the place of a "
       "finished file and the problem of a failed one.",
       details=("States: queued (it waits in the room's line, which fetches "
                "one at a time), preparing, downloading, postprocessing, "
                "finishing (the room has fetched a file of it and is not "
                "through with the entry: the next file of an address that "
                "brings several follows, or its last steps), finished, "
                "error, scheduled (an upcoming live stream; \"starts\" "
                "says when), pending (added on the Tube page without a "
                "start).",
                "\"percent\" is that of the file being fetched right now: "
                "it starts again at 0 for each file of an address that "
                "brings several, and for the sound after the picture.",
                "\"path\" of a finished row is where the room wrote the "
                "file (tube/..., as the Files room names it); \"size\" and "
                "\"bytes\" are that file's as the room weighed it (files.list "
                "shows the same count while the file is whole); \"kind\": "
                "\"audio\" marks a download of sound. \"on_disk\": false: "
                "the file is no longer at \"path\" (moved or deleted since); "
                "the row is then only the room's memory of the download. "
                "An address that brought several files (the tracks "
                "of an album page) is one row: it then has \"where\" "
                "(the place they all lie in), \"files\" (how many) and "
                "\"others\" (their names beside \"file\").",
                "A failed download (state error) has \"problem\" (the "
                "downloader's words, or that the room gives none), "
                "\"cause\" (wall: the usual site's bot wall against the "
                "house's exit; blocked: another site that lets no VPN or "
                "data-center address in; no_name_service (the name was not "
                "looked up: a wrong name, or the tunnel's name service was "
                "away); no_such_name (the name service knows no such "
                "site); unavailable; "
                "reader: the house's downloader cannot read that site; or "
                "other), \"what_now\", the house's sentence of what to do, "
                "and \"tried_at\", when the room took this try of it (UTC; "
                "a later time after a tube.retry is the new try).",
                "\"wall\": true at the top: a download failed on a site's "
                "wall within the last hour, and tube.add sends nothing to "
                "that site until then. \"wall_sites\" names the sites it "
                "is about; an address on another site is not held back.",
                "Up to %d rows of each part are shown; more_downloading, "
                "more_waiting and more_done count the rest. skip: N leaves "
                "out the N newest ended rows and shows the next %d (older "
                "ones); \"skipped\" says how many were left out. url: only "
                "the rows of that one address, wherever they stand (also "
                "under what a short link or a playlist is listed as, as "
                "far as the butler added it); one of the two, not both."
                % (LISTED, LISTED),
                "A row's \"url\" is what tube.delete, tube.cancel, "
                "tube.wait and tube.retry take. A row whose address cannot "
                "be given back as it is shown (longer than %d characters, "
                "or with a login, a blank or a quote in it) says so in "
                "\"url_note\" and has a \"handle\": those errands, and "
                "this one's url, take the handle in place of the url, for "
                "half an hour. A login inside an address is never shown."
                % names.SHOWN),
       example='butler tube.list \'{"skip": 30}\'', keys=("url", "skip")),
    Op("tube.wait", wait._wait, '\'{"urls": ["https://..."]}\'',
       "One check of the named downloads: it comes back when all of them "
       "have ended, when one needs a decision, when nothing has moved for "
       "too long, or when this check's time is over, and says in \"check\" "
       "what to do next.",
       details=("urls: the addresses given to tube.add (1 to %d), or as "
                "tube.list shows them (a row's \"handle\" where it has one). "
                "Without it the errand follows what was downloading or "
                "waiting when the first such wait began; what a followed "
                "channel adds later does not join (\"others\" counts it)."
                % send.URLS_CAP,
                "The addresses of several adds can be followed in one wait: "
                "it counts for every add of which all that is not saved or "
                "cancelled is among them. `butler pending` then shows such "
                "an add with what this wait saw of it, and no longer once "
                "its downloads are saved. Naming a download that hangs "
                "together with other addresses buys it no new patience: "
                "the wait goes on with what the butler knows of it. After "
                "the butler itself was started anew, `butler pending` lists "
                "such a set again only once a wait names the same "
                "addresses; tube.list shows every download all the same.",
                tally.TEN,
                "minutes: 1 to %d, only when a check of another length is "
                "wanted. No shell loop and no sleep is needed." % wait.WAIT_MAX,
                "state: downloading, queued, done, failed, unavailable, "
                "blocked (that site lets no VPN address in), reader (the "
                "house's downloader cannot read that site), "
                "wall, held (it waits for a start on the Tube page), "
                "not_released (an upcoming live stream), unknown (the room "
                "has no such entry). The rows are in finished (with "
                "\"path\"), failed (with cause and what_now), running and "
                "waiting. \"percent\" is that of the file being fetched "
                "right now, so it starts again for the next file of an "
                "address that brings several: that is no trouble.",
                "check.verdict: done, fine (run the same wait again), slow, "
                "stalled or trouble (take the step check.what_now names), "
                "hold (a live stream that has not begun), exhausted (stop; "
                "check.what_now says what to tell the user).",
                "The site's wall, a video the site calls unavailable, a "
                "site that lets no VPN address in and a page the house's "
                "downloader cannot read are exhausted at once: none is "
                "helped by waiting or by fetching again. check.spent "
                "counts the tries (this room has one download per address, "
                "so no failed downloads are counted beside them)."),
       keys=("urls", "minutes")),
    Op("tube.retry", wait._retry, '\'{"url": "https://..."}\'',
       "Fetch a failed download again (one address at most %d times)."
       % parts.RETRIES,
       details=("url: the url of the failed entry, as tube.list shows it "
                "(its \"handle\" where the row has one). "
                "Then tube.wait with that url follows it. An entry the site "
                "calls unavailable, one of a site that lets no VPN address "
                "in, or one the house's downloader cannot read, is refused "
                "and not counted: fetching it again cannot help.",
                "An entry under an address the butler's door refuses (a "
                "number, a login inside it: typed on the Tube page) is not "
                "fetched again either: its row's what_now says so, and "
                "tube.delete takes it out.",
                "failed: true instead of url fetches again every failed "
                "entry whose cause is neither of those (at most %d in one "
                "call), ten seconds apart, stopping at the site's wall. An "
                "entry that is on its way again is skipped, so the same "
                "call later takes the next ones." % wait.RETRY_CAP,
                "A failure on the wall is fetched again by the house itself "
                "after it hopped to another exit. " + WALLED + " anyway: "
                "true sends it all the same, only after the user said the "
                "exit was hopped."),
       keys=("url", "failed", "anyway")),
    Op("tube.follow", _follow, '\'{"url": "https://...", "kind": "video"}\'',
       "Follow a channel or playlist: its new uploads are fetched by "
       "themselves (checked every few hours).",
       details=ARGS + (
           "What it has uploaded so far is not fetched (tube.add with the "
           "same address does that); tube.unfollow ends the following.",
           WALLED),
       keys=("url", "kind", "quality")),
    Op("tube.following", _following, "",
       "The channels and playlists the room follows, when each was last "
       "checked and its problem, if any.",
       details=("\"url\" is what tube.unfollow takes (a row's \"handle\" "
                "where it has one: \"url_note\" then says why).",)),
    Op("tube.check", _check, "",
       "Check every followed channel and playlist for new uploads now.",
       details=("The room reads each of them from the site, which takes a "
                "while; one call is enough. " + WALLED,)),
]
