# rooms/butler/app/rooms/seriesviews.py — the lists inside a series status
# (rooms/seriesscope.py) and inside series.queue: the downloads, one row
# per download; the history, with every failed download kept in sight; the
# blocked releases; and one episode's state. No errand lives here.
#
# One name is not one release: the same name is posted more than once (a
# repost, an older post), and the room takes the next post when one fails.
# So a download's row and every event of its history carry the download's
# own short word ("download") and, where its grab is known, the day its
# release was posted ("posted"; rooms/arrparts.py): two failures with one
# name are then two downloads to the reader too, and a blocked name that is
# on its way again is seen to be another post.
#
# The room lists a season pack as one row per episode with one download
# behind them; here that is one row which names its episodes. A download
# all of whose episodes the room no longer looks for says so and names the
# stop that ends it: the room fetches again by itself after a failed
# download without asking what is still wanted, and a search that ran
# while something was unwanted still takes its release.

import json
import re

from core import client as clientmod
from core import shape
from core.opkit import Refused

from rooms import arr, arrfile, arrswap, downloads
from rooms import seriesparts as parts

STORE = parts.STORE
LABELS = 12                             # episodes named per download
EVENTS = 6
FAILED_SHOWN = 12
BLOCKED_NAMED = 3
POSTED_ASKED = 4                        # series whose own history series.queue reads
HISTORY_NOTE = (
    "Downloads of this that failed: %d in all. Each line with \"failed\" is "
    "a download of its own and none is listed twice: \"download\" is that "
    "download's word (its grab carries the same one) and \"posted\" the day "
    "its release was posted, so two posts with one name can be told apart. "
    "Behind the newest %d events only failures are listed, %d at most; %s "
    "left out.")
OTHER_POST = (          # a blocked name that is on its way: one download, several
    "One download that is on its way now has a name from this list: it is "
    "another post with the same name, not the blocked one.",
    "%d downloads that are on their way now have names from this list: they "
    "are other posts with the same names, not the blocked ones.")
OTHER_POST_WHY = (
    "A blocked release is one post; another post with the same name is a "
    "release of its own to the room, and the room may take it. \"posted\" "
    "(in \"downloads\" and in \"history\") is the day a post was made.")
SAME_POST = (           # the blocked post itself is on its way again
    "One download that is on its way now is a blocked post itself, taken "
    "again: it has the same name and was posted at the same moment as the "
    "one that failed.",
    "%d downloads that are on their way now are blocked posts themselves, "
    "taken again: they have the same names and were posted at the same "
    "moments as the ones that failed.")
STRAY_ROW = ("The room does not look for %s any more, yet this download of "
             "it is in the list (a search that ran while it was unwanted "
             "took it, or the room fetched again by itself after a failed "
             "download). `butler series.stop%s` ends it.")


def episode_view(app, series, row, held=None):
    """One episode of a status that names episodes. `held` (held_files)
    adds the file of one that is there."""
    state = ("have" if row.get("hasFile")
             else "not_wanted" if not (row.get("monitored") and series.get("monitored"))
             else "wanted" if parts.aired(app, row) else "not_aired")
    view = {"episode": parts.label(row.get("seasonNumber"), row.get("episodeNumber")),
            "state": state}
    file = (held or {}).get(shape.whole(row.get("episodeFileId"))) if state == "have" else None
    if file:
        view["file"] = file
    return view


SWAP_HELP = arrswap.WAIT_HELP % {"room": "series"}      # for the help of series.wait
FILE_HELP = ("With \"episodes\", each episode that is there names its file "
             "(name, size, quality). " + arrfile.HELP)


def held_files(app, ident, rows):
    """{a file's id: what a status shows of it} for the files the episodes
    `rows` have: its name inside the series' folder, its size, its quality
    and what the room read inside it (rooms/arrfile.py: the languages of
    its sound and its subtitles), so a status says more than "have". {}
    when none of them has a file (the room is not asked then)
    and when the room does not answer this: the status stands without it."""
    wanted = {shape.whole(row.get("episodeFileId")) for row in rows
              if row.get("hasFile")} - {None, 0}
    if not wanted:
        return {}
    try:
        files = clientmod.as_list(parts.STORE.get(
            app, "/episodefile", {"seriesId": ident}, timeout=60.0))
    except Refused:
        return {}
    found = {}
    for row in files:
        if row.get("id") in wanted and type(row.get("id")) is int:
            found[row["id"]] = dict({key: value for key, value in {
                "name": shape.clean(row.get("relativePath"), 200),
                "size": shape.size(row.get("size")),
                "quality": shape.clean(shape.field(row, "quality", "quality", "name"), 40),
            }.items() if value is not None}, **arrfile.inside(row))
    return found


def _order(text):
    return [int(number) for number in re.findall(r"\d+", text)]


def _said(row):
    """False when a queue row itself says its episode, or its series, is
    not wanted; None when it does not say."""
    if (shape.field(row, "episode", "monitored") is False
            or shape.field(row, "series", "monitored") is False):
        return False
    return None


def _stray(members, wanted):
    """The note for a download the room no longer looks for (wanted(row)
    is False for every one of its rows), else None. A row nothing is known
    about is taken as wanted."""
    if not all(wanted(row) is False for row in members):
        return None
    seasons = {parts.row_season(row) for row in members}
    numbers = sorted({shape.whole(shape.field(row, "episode", "episodeNumber"))
                      for row in members} - {None})
    ident = members[0].get("seriesId")
    if type(ident) is not int or len(seasons) != 1 or None in seasons:
        return STRAY_ROW % ("this", " with its season")
    named = {"id": ident, "season": seasons.pop()}
    if numbers and len(numbers) <= LABELS:
        named["episodes"] = numbers
    return STRAY_ROW % ("these episodes" if len(numbers) > 1 else "this",
                        " '%s'" % json.dumps(named))


def downloads_view(rows, extra=None, wanted=_said, app=None):
    """One row per download for queue rows as the room gave them. The room
    has a row per episode; the rows of one download (a season pack) become
    one, which names its episodes and shows the state that needs attention
    first. `extra(row)` adds fields. A download of nothing the room still
    looks for carries "not_wanted": true and a note; `wanted(row)` says
    False for such a row (by default what the row itself says). With `app`
    a torrent the room lists without a size is asked about in the torrent
    client (arr.queue_view): it waits its turn there, or nobody has given
    its description yet. At most arr.LOOKUPS downloads of one answer are
    asked about (arr.asker); a further one keeps the room's word."""
    ask = arr.asker(app)
    groups = {}
    for row in rows:
        ident = row.get("downloadId")
        name = ident.upper() if isinstance(ident, str) and ident \
            else "row %s" % row.get("id")
        groups.setdefault(name, []).append(row)
    views = []
    for members in groups.values():
        states = [arr.queue_state(row) for row in members]
        lead = members[states.index(arr.overall(states) or states[0])]
        view = arr.queue_view(lead, extra(lead) if extra else None, ask(lead), app)
        labels = sorted({parts.row_label(row) for row in members} - {None},
                        key=_order)
        if len(labels) == 1:
            view["episode"] = labels[0]
        elif labels:
            view["episodes"], more = shape.capped(labels, LABELS)
            if more:
                view["episodes_more"] = more
        if view["state"] == "stuck" and len(members) > 1:
            lines = []
            for row in members:
                lines += [line for line in arr.problems(row) if line not in lines]
            view["problems"] = lines[:4]
        note = _stray(members, wanted)
        if note:
            view["not_wanted"], view["note"] = True, note
        views.append(view)
    return views


def _kind(row):
    return str(row.get("eventType") or "").lower()


def _counted(number, word):
    return "%d older %s%s" % (number, word, "" if number == 1 else "s")


def _failed(row):
    """A download that failed (one that was dropped on purpose did not)."""
    return _kind(row) == "downloadfailed" and not arr.dropped(row)


def history_view(rows, known=None):
    """(events, note): the events like arr.history_view, with one event
    per download and kind (a pack writes one per episode) and, behind the
    newest six, every older failed download: a failure must not fall out
    of sight because six newer things happened. Every event names its
    download and, when its grab is among `known` (more rows of the same
    series; `rows` when left out), the day its release was posted. `note`
    is the line that says how many downloads failed in all when grabs or
    failures are left out, else None."""
    seen, kept = set(), []
    for row in sorted(clientmod.as_list(rows), key=lambda r: str(r.get("date")),
                      reverse=True):
        ident = row.get("downloadId")
        mark = (_kind(row), ident.upper() if isinstance(ident, str) and ident
                else parts.number(row, "id")
                or (str(row.get("sourceTitle")), str(row.get("date"))))
        if mark not in seen:
            seen.add(mark)
            kept.append(row)
    known = kept if known is None else known
    events = arr.history_view(kept, EVENTS, known)
    older = [row for row in kept[EVENTS:] if _failed(row)]
    events += arr.history_view(older, FAILED_SHOWN, known)
    failed = sum(1 for row in kept if _failed(row))
    out = [_counted(number, word) for number, word in (
        (sum(1 for row in kept[EVENTS:] if _kind(row) == "grabbed"), "grab"),
        (max(0, len(older) - FAILED_SHOWN), "failure")) if number]
    note = None
    if failed and out:
        note = HISTORY_NOTE % (failed, EVENTS, FAILED_SHOWN, " and ".join(out) + (
            " is" if out[0].startswith("1 ") and len(out) == 1 else " are"))
    return events, note


def open_ids(app, history):
    """{(release, moment of its grab): the download's id} for the grabs
    among `history` that have no outcome yet (downloads.open_grabs: the
    ones arr.elsewhere looks up in the clients, which names a row it
    found by these two). A grab that failed or was imported is not among
    them, however equal its name and minute; and when two open grabs
    share both, neither is named: a guess would give one download the
    other's word."""
    found = {}
    for grab in downloads.open_grabs(app, history):
        found.setdefault((grab["release"], grab["when"]), []).append(grab["id"])
    return {key: ids[0] for key, ids in found.items() if len(ids) == 1}


def worded(app, found, history, posted):
    """The rows arr.elsewhere found in a download client (`found`), each
    with its download's word and the day its release was posted when its
    grab can be told (open_ids); `posted` is arr.posted_days of the
    series' history."""
    ids = open_ids(app, history)
    for view in found:
        ident = ids.get((view.get("release"), view.get("grabbed")))
        if ident:
            view.update(arr.download_words({"downloadId": ident}, posted))
    return found


def queue_posted(app, rows, recent):
    """{a download's id: the day its release was posted} for the rows of
    the room's whole list: read from the room's recent history (`recent`)
    and, for a download whose grab is older than that, from the own
    history of its series. At most POSTED_ASKED series are asked."""
    posted, asked = arr.posted_days(recent), []
    for row in rows:
        ident, series = row.get("downloadId"), parts.number(row, "seriesId")
        if (not isinstance(ident, str) or ident.upper() in posted or series is None
                or series in asked or len(asked) >= POSTED_ASKED):
            continue
        asked.append(series)
        try:
            posted.update(arr.posted_days(parts.history(app, series)))
        except Refused:
            pass
    return posted


def _same_name(names, shown, history):
    """(the sentences for the "blocked" block when a blocked name is also
    the name of a download that is on its way, those names in lower
    case); (None, set()) when none is. `shown` are the status' download
    rows. The room blocks a post, not a name: such a download is another
    post, unless it is the very download that failed or its release was
    posted at the same moment as a failed one of that name (then it is
    the blocked post, taken again; how that came about is not seen)."""
    blocked = {name.lower() for name in names}
    moments, failed = {}, {}
    for row in clientmod.as_list(history):
        word = arr.download_words(row, {}).get("download")
        data = row.get("data") if isinstance(row.get("data"), dict) else {}
        if word and _kind(row) == "grabbed" and data.get("publishedDate"):
            moments.setdefault(word, str(data["publishedDate"]))
        elif word and _kind(row) == "downloadfailed":
            failed.setdefault((shape.name(row.get("sourceTitle"), 160)
                               or "").lower(), set()).add(word)
    other, again, going = 0, 0, set()
    for view in shown:
        name = (view.get("release") or "").lower()
        if name not in blocked or view.get("state") == "stuck":
            continue                    # a stuck one may be the blocked one, still listed
        going.add(name)
        word, before = view.get("download"), failed.get(name, set())
        if word and (word in before or moments.get(word) in {
                moments[one] for one in before if one in moments}):
            again += 1
        else:
            other += 1
    said = []
    if other:
        said += [OTHER_POST[0] if other == 1 else OTHER_POST[1] % other,
                 OTHER_POST_WHY]
    if again:
        said.append(SAME_POST[0] if again == 1 else SAME_POST[1] % again)
    return " ".join(said) or None, going


def _about(history):
    """{a release name in lower case: the ids of the episodes the
    history rows of that name are for}."""
    found = {}
    for row in clientmod.as_list(history):
        name, episode = shape.name(row.get("sourceTitle"), 160), parts.number(
            row, "episodeId")
        if name and episode is not None:
            found.setdefault(name.lower(), set()).add(episode)
    return found


def blocked(app, scope, every, shown=(), history=()):
    """{"count", "newest", "see"}: the releases of the scope that are on
    the room's blocklist (they failed, or a retry dropped them: the room
    does not take that same post again); None for none, and when the room
    does not say. "count" counts the posts, as series.blocklist lists
    them; "names" is there when fewer names than posts are blocked (one
    name was posted more than once). With "same_name" when a blocked name is also the name of
    a download that is on its way (`shown`: the status' download rows,
    `history`: the series' history rows as the room gave them); such a
    name is named first. A blocked row's episodes are its own
    "episodeIds" or, as the room's rows carry none, those of the history
    rows of its name. For a season or for episodes, a row that cannot be
    placed either way counts only when a download of the scope has its
    name; the status of the whole series and series.blocklist show it."""
    try:
        value = clientmod.as_dict(STORE.get(app, "/blocklist", {
            "page": 1, "pageSize": 200, "sortKey": "date",
            "sortDirection": "descending", "seriesIds": scope.ident}))
    except Refused:
        return None
    ids = None if scope.season is None else scope.ids(every)
    about = _about(history) if ids is not None else {}
    going = {(view.get("release") or "").lower() for view in shown}
    names, posts = [], 0
    for row in clientmod.as_list(value.get("records")):
        if row.get("seriesId") != scope.ident:
            continue
        name = shape.name(row.get("sourceTitle"), 160) or "a release"
        own = row.get("episodeIds")
        own = {one for one in own if type(one) is int} if isinstance(own, list) else set()
        own = own or about.get(name.lower(), set())
        if ids is not None and not (own & ids if own else name.lower() in going):
            continue
        posts += 1                      # each row is one post, whatever its name
        if name not in names:
            names.append(name)
    if not names:
        return None
    same, first = _same_name(names, shown, history)
    names.sort(key=lambda name: name.lower() not in first)  # those on their way first
    out = {"count": posts, "newest": names[:BLOCKED_NAMED],
           "see": "butler series.blocklist '{\"id\": %d}'" % scope.ident}
    if posts > len(names):
        out["names"] = len(names)       # two posts with one name are two releases
    if same:
        out["same_name"] = same
    return out
