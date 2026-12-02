# rooms/butler/app/core/ways.py — the ways the house can fetch each kind of
# thing, in the order to try them.
#
# When one room cannot bring a thing in (its search finds nothing, every
# release fails, its database does not answer), the fetch is not over: the
# next way is tried, until one works or none is left. Then Claude stops and
# tells the user what was tried. The order is fixed here so that it does
# not depend on what Claude remembers: an "exhausted" check (core/tally.py)
# names the next way after the room it was in, and `butler ways` shows the
# whole list.
#
# A way is a room and one sentence that says how to go that way and where
# the thing shows afterwards. The same room can be the first way for one
# kind and a later way for another (the tube room: first for a video, last
# for music).
#
# NO_WAY names what the house cannot fetch at all, so that nobody has to
# read three rooms' help to find that out. `butler ways` shows it beside
# the ways. An audio book has a way into the library's inbox, which is
# also the way for whatever else no room fetches (rooms/indexersgrab.py).

from core.opkit import Refused

WAYS = {
    "film": (
        ("movies", "`butler movies.add`, then `movies.wait`: the room "
                   "searches by itself, in the indexers the operator set "
                   "up; when it finds nothing it would take, `movies.releases` and "
                   "`movies.grab` pick a release by hand. Shows in the "
                   "Watch room."),
    ),
    "series": (
        ("series", "`butler series.add` (seasons, or a season's single "
                   "episodes), then `series.wait`; `series.releases` and "
                   "`series.grab` pick a season pack or an episode by hand. "
                   "Shows in the Watch room."),
    ),
    "music": (
        ("music", "`butler music.add`, then `music.wait`: the room searches "
                  "for the whole album; `music.releases` and `music.grab` "
                  "pick a release by hand. Shows in the Listen room."),
        ("tube", "The song or album as sound from the video site. Find its "
                 "address on the web first (the room has no search), then "
                 "`butler tube.add '{\"url\": \"...\", \"kind\": "
                 "\"audio\"}'` and `butler tube.wait '{\"urls\": "
                 "[\"...\"]}'`. The finished row's \"path\" says where the "
                 "file is: `butler files.move '{\"from\": \"tube/<file>\", "
                 "\"to\": \"music/<Artist>/<file>\"}'` (two calls), then "
                 "`butler listen.scan`. It then shows in the Listen room, "
                 "named by the tags inside the files (`butler listen.recent` "
                 "shows what came in; without tags: the file names). "
                 "(A finished row with \"where\" brought several files: "
                 "move that place as a whole.) The Music room may take a "
                 "moved song up as the artist's own track within minutes; "
                 "it then lists it. "
                 "When the Music room still wants the album, `music.stop` "
                 "with \"unwant\": true ends its own search, or it may "
                 "fetch a second copy later. An artist that was added to "
                 "the Music room only for this try is taken out afterwards "
                 "only with `butler music.delete '{\"artist\": <id>, "
                 "\"keep_folder\": true}'` (two calls): its folder, where "
                 "the moved file now lies, stays. Without \"keep_folder\" "
                 "the room deletes that whole folder, the moved file "
                 "included."),
    ),
    "book": (
        ("books", "`butler books.add`, then `books.wait`; `books.retry` "
                  "takes the next release after a failed one (\"skip\" "
                  "passes over a wrong one, `books.stop` with \"block\": "
                  "true blocklists it), "
                  "`books.releases` and `books.grab` pick one by hand, "
                  "`books.import` puts in a finished download the room "
                  "could not import. Shows in the Read room."),
    ),
    "manga": (
        ("indexers", "`butler indexers.search '{\"q\": \"...\", "
                     "\"kind\": \"manga\"}'`, `butler indexers.grab` "
                     "with a row's \"release\", then the `butler "
                     "indexers.wait` the grab's answer names. A Usenet row "
                     "lands in the manga library and shows in the Read "
                     "room after its scan. A torrent row lands in the "
                     "library's inbox: the wait says how it gets into the "
                     "manga library from there."),
        ("manga", "From the web, when the Manga room is awake (`butler "
                  "rooms` says so; the operator wakes it on the server): "
                  "`manga.find`, `manga.want`, `manga.fetch`, then the "
                  "`manga.wait` its answer names. Shows in the Read room."),
    ),
    "video": (
        ("tube", "`butler tube.add` with the address, then `butler "
                 "tube.wait`. Shows on the Tube room's page, and in the "
                 "Files room under `tube/` (the finished row's \"path\")."),
    ),
    "audio book": (
        ("indexers", "`butler indexers.search '{\"q\": \"...\", "
                     "\"kind\": \"audiobooks\"}'`, `butler "
                     "indexers.grab` with a row's \"release\", then the "
                     "`butler indexers.wait` the grab's answer names. It "
                     "lands in the library's inbox (the finished row's "
                     "\"path\"), which the Files room shows. No room of "
                     "the house plays an audio book: say so when it is "
                     "there."),
    ),
    "magazine": (
        ("indexers", "`butler indexers.search '{\"q\": \"...\", "
                     "\"kind\": \"magazines\"}'`, `butler "
                     "indexers.grab` with a row's \"release\", then the "
                     "`butler indexers.wait` the grab's answer names. It "
                     "lands in the library's inbox (the finished row's "
                     "\"path\"), which the Files room shows."),
    ),
}
# A way that fits only some wishes of a kind. It is no next way after the
# kind's own room gave up, so no check names it: `butler ways` shows it
# beside the kind's ways, as the Tube room's own hints describe it for a
# film.
ALSO = {
    "film": (
        ("tube", "Only for a film that is free to share and stands on the "
                 "web as a video (an open film, one its makers put there). "
                 "Find its address on the web first (the room has no "
                 "search), then `butler tube.add` with it and `butler "
                 "tube.wait`. The finished row's \"path\" says where the "
                 "file is: `butler files.move '{\"from\": \"tube/<file>\", "
                 "\"to\": \"movies/<Title (Year)>/<file>\"}'` (two calls), "
                 "then `butler watch.scan`. It then shows in the Watch "
                 "room; the Movies room does not know it (`butler "
                 "files.delete` takes it out again). For any other film "
                 "this is no way."),
    ),
}
ALSO_NOTE = ("\"also\": a way that fits only some wishes of that kind (its "
             "sentence says which). It is not part of the order, and no "
             "check names it as the next way.")
# What no room fetches and no kind above names (a recording, a talk, a
# release a store does not know) goes the same way as an audio book, with
# "kind": "any" in the search: OTHER says so beside the ways.
OTHER = ("Something else that no room fetches, or a release its own room "
         "does not know: `butler indexers.search` with \"kind\": \"any\" "
         "(or the kind it is), `butler indexers.grab` with a row's "
         "\"release\", then the `butler indexers.wait` the grab's answer "
         "names. It lands in the library's inbox, which the Files room "
         "shows and no player room reads. A film, a series, music or a "
         "book goes this way only after its own room could not bring it, "
         "and then with \"inbox\": true.")
NO_WAY = {
    "program or game": "The house fetches things to watch, hear and read. "
                       "No room fetches or runs a program or a game: "
                       "`butler indexers.grab` refuses a release its "
                       "indexer lists as one, the torrent client never "
                       "fetches a program's files and the Usenet client "
                       "ends a post that holds one. Tell the user that the "
                       "house has no way for it.",
}
ROOM_KIND = {"movies": "film", "series": "series", "music": "music",
             "books": "book", "manga": "manga"}
NO_OTHER = ("The house has no other way for %s: tell the user what was "
            "tried and how each try ended, and stop.")
# after a room that is none of a kind's own ways: the inbox, for a film,
# a series, music or a book that its own room could not bring
BESIDE = ("The inbox was a side road for %(what)s. `butler ways '{\"kind\": "
          "\"%(kind)s\"}'` lists its own ways: one that was not tried for "
          "this yet is left. When each of them was tried, the house has no "
          "other way for %(what)s: tell the user what was tried and how "
          "each try ended, and stop.")
UNKNOWN = ("`butler ways` lists the other ways the house has for each kind "
           "of thing; when none is left, tell the user what was tried and "
           "how each try ended, and stop.")


def after(kind, room):
    """One sentence: the next way for `kind` after `room`, or that none is
    left. With no `kind`, the room's own one is taken."""
    kind = kind or ROOM_KIND.get(room, "")
    rows = WAYS.get(kind)
    if not rows:
        return UNKNOWN
    names = [name for name, _ in rows]
    what = "music" if kind == "music" else (
        "an " if kind[:1] in "aeiou" else "a ") + kind
    if room not in names:
        return BESIDE % {"what": what, "kind": kind}
    place = names.index(room)
    if rows[place + 1:]:
        return "The next way for %s is the %s room: %s" % (
            what, rows[place + 1][0], rows[place + 1][1])
    if place:
        # the last way in the list was gone first: the earlier one is left
        return ("If the %s room was not tried for this yet, that way is "
                "left: %s If it was, the house has no other way for %s: tell "
                "the user what was tried and how each try ended, and stop."
                % (rows[0][0], rows[0][1], what))
    return NO_OTHER % what


def listed(kind=None):
    """The answer of `butler ways`: every kind's ways in order, or one
    kind's."""
    if kind is not None and kind not in WAYS:
        raise Refused("bad_args", "“kind” of ways must be one of %s; see "
                      "`butler help ways`." % ", ".join(WAYS))
    out = {}
    for name in ([kind] if kind else list(WAYS)):
        out[name] = [{"try": number, "room": room, "how": how}
                     for number, (room, how) in enumerate(WAYS[name], 1)]
    found = {"ways": out,
             "then": "Try them in this order. A way is over when its check "
                     "says exhausted or its room does not answer at all. "
                     "When the last one is over, tell the user what was "
                     "tried and how each try ended, and stop."}
    also = {name: [{"room": room, "how": how} for room, how in ALSO[name]]
            for name in out if name in ALSO}
    if also:
        found["also"], found["also_note"] = also, ALSO_NOTE
    if kind is None:
        found["other"] = OTHER          # what no kind above names
        found["no_way"] = dict(NO_WAY)  # what the house cannot fetch at all
    return found
