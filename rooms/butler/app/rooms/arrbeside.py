# rooms/butler/app/rooms/arrbeside.py — what lies around a single file of
# the library that a store deletes or replaces: the files beside it under
# its own name (a picture, a data file, subtitles: "also"), and what else
# in its folder the store may take with it ("may_also"). Part of what the
# care errands of the stores share (rooms/arrcare.py passes these names
# on). Only helpers: no errand lives here and nothing registers this
# module. The one thing deleted here is a file "would" named under "also",
# by its exact name, one request each through the Files room and behind
# that room's fence.
#
# A store deletes with a file whatever it has itself tied to that file: the
# side files it noticed in a scan of the folder, and now and then a file of
# another name (a season's data file, which the Watch room writes into every
# season's folder, can go with an episode's file). No store tells what it
# has tied to a file. So "would" names under "may_also" what else lies in
# the folder and does not belong to another video there by its name, a
# delete looks at the folder before and after, and its answer says what went
# that nothing had named. The butler itself never deletes a file of
# "may_also".

import posixpath

from core import shape
from core.opkit import Refused

from rooms import files, filescare

LIBRARY = "/library/"                   # where every room sees the library
VIDEO = (".mkv", ".mp4", ".m4v", ".avi", ".mov", ".wmv", ".ts", ".webm", ".mpg")

BESIDE_FOLDERS = 6                      # folders one look for side files goes into
BESIDE_SHOWN = 12
BESIDE_THEN = ("; what \"also\" names lies beside them under the same name (a "
               "picture, a data file, subtitles) and goes with them")
# ... of a file that another one takes the place of (a replacement, an
# import over a file): nothing of the butler's runs when the room swaps
# the two, so only what the room has noticed goes; the rest stays as the
# old file's leftovers. A picture and a data file may go with the video
# file, so "would" names them too.
BESIDE_OLD = ("; what \"also\" names lies beside the old file under its name "
              "(a picture, a data file, subtitles): the room deletes with "
              "the old file those of them it has noticed, and the Watch room "
              "writes new ones for the new file. `butler files.list` shows "
              "afterwards whether one of the old ones is left")
BESIDE_UNKNOWN = ("not known: the Files room could not be asked. Files of "
                  "the same name that lie beside these (a picture, a data "
                  "file, subtitles) go with them")


# What may lie beside a video under its name and go with it: pictures, data
# files, subtitles. Never a video: "e1-e2.mkv" beside "e1.mkv" is another
# episode's file, however its name begins.
SIDE = (".nfo", ".xml", ".txt", ".edl", ".bif", ".jpg", ".jpeg", ".png", ".webp",
        ".tbn", ".gif", ".srt", ".ass", ".ssa", ".sub", ".idx", ".vtt", ".smi",
        ".sup", ".ttml", ".lrc")


def beside(app, paths, placed=False, seen=None):
    """What lies beside single files of the library under their own names,
    as the Files room shows it: [[name, bytes]] for every file in the
    folder of one of `paths` (as a room writes them, "/library/tv/A
    Series/Season 01/an episode.mkv") whose name is that file's name
    without its ending, followed by "." or "-" and more, and that is a
    picture, a data file or subtitles by its ending (SIDE): what a room
    writes beside an episode. They go with the episode (sweep_beside), so
    they belong into "would" and into the target of the second look.

    Not what belongs to another file there: beside "e1.mkv" and
    "e1-e2.mkv", "e1-e2.nfo" is the second one's, however its name
    begins. A side file is left out when another file of the folder that
    is no side file itself bears a longer name that it begins with in
    the same way (_owned). Two videos of one name (two endings) share
    what lies beside them, and none of it is named.

    None when that is not known: a path is no text or not inside the
    library, the files lie in more than BESIDE_FOLDERS folders, or the
    Files room cannot be asked. With `placed` each row is [the folder's
    parts, name], and only for a path whose own file is gone from its
    folder: a file that is still there keeps what lies beside it. Into
    `seen` (a dict) goes what each folder held: {the folder's parts:
    {name: bytes}}."""
    if not all(isinstance(path, str) and path.startswith(LIBRARY) for path in paths):
        return None
    held, found, named = {} if seen is None else seen, [], set(paths)
    for path in paths:
        where = path[len(LIBRARY):].strip("/").split("/")
        folder, stem = tuple(where[:-1]), posixpath.splitext(where[-1])[0]
        if folder not in held:
            if len(held) >= BESIDE_FOLDERS:
                return None
            try:
                looked = files.look(app, filescare.fence(list(folder)))
            except Refused:
                return None
            held[folder] = looked[1] if looked else {}
        if placed and where[-1] in held[folder]:
            continue
        rivals = [one for name in held[folder]
                  if name != where[-1] and not name.lower().endswith(SIDE)
                  for one in [posixpath.splitext(name)[0]]
                  if len(one) > len(stem) or (
                      len(one) == len(stem) and name.lower().endswith(VIDEO))]
        for other, size in sorted(held[folder].items()):
            full = LIBRARY + "/".join(folder + (other,))
            if (stem and other != where[-1] and _owned(other, stem)
                    and other.lower().endswith(SIDE) and full not in named
                    and not any(_owned(other, one) for one in rivals)):
                named.add(full)
                found.append([list(folder), other] if placed else [other, size])
    return found


def _owned(name, stem):
    """True when the file `name` lies beside the file whose name without
    its ending is `stem`: it begins with that, then "." or "-"."""
    return bool(stem) and name.startswith(stem) and name[len(stem):len(stem) + 1] in (".", "-")


def _stems(names, but=()):
    """The names without their endings of the files in a folder that are
    no side files by their ending (videos, and whatever else lies there),
    leaving out the names `but`."""
    return [posixpath.splitext(name)[0] for name in names
            if name not in but and not name.lower().endswith(SIDE)]


MAYBE_THEN = (". What \"may_also\" names lies in the same folder and does "
              "not belong to another video there by its name: the room "
              "deletes with a file what it has tied to it by itself (such as a "
              "data file the Watch room wrote next to it), and "
              "does not tell what. The answer says what went that \"would\" "
              "did not name")
MAYBE_OLD = (". What \"may_also\" names lies in the same folder and does not "
             "belong to another video there by its name: the room deletes "
             "with the old file what it has tied to it by itself, and does "
             "not tell what, so one of these may go as well")
ALSO_GONE = ("%d further files are gone from the folder with %s: %s. The "
             "room deletes with a file what it has tied to it by itself")
GONE_NAMED = 6


def old_then(also, maybe):
    """The end of a "then" for a file that another one takes the place
    of: what is said of "also" and of "may_also", when there are any."""
    return (BESIDE_OLD if also else "") + (MAYBE_OLD if maybe else "")


def around(app, paths):
    """One look at the folders of `paths` (as beside() takes them): (what
    lies beside them under their names, what else there a store may take
    with them, what each folder held). (None, [], None) when that is not
    known."""
    seen = {}
    also = beside(app, paths, seen=seen)
    if also is None:
        return None, [], None
    return also, loose(paths, seen, also), seen


def loose(paths, seen, also):
    """[[name, bytes]] for what else lies in the folders of `paths` (`seen`
    is what they held) that a store may have tied to one of them: every
    file that is no video, is not named by `also`, and does not lie
    beside a file other than `paths` by its name (_owned)."""
    own = {}
    for path in paths:
        where = path[len(LIBRARY):].strip("/").split("/")
        own.setdefault(tuple(where[:-1]), set()).add(where[-1])
    named, found = {name for name, _size in also or ()}, []
    for folder, names in seen.items():
        mine = own.get(folder, ())
        others = _stems(names, mine)
        for name, size in sorted(names.items()):
            if (name.lower().endswith(VIDEO) or name in named or name in mine
                    or any(_owned(name, stem) for stem in others)):
                continue
            found.append([name, size])
    return found


SWEPT = ("deleted %d files that lay beside %s under the same name (a "
         "picture, a data file, subtitles)")
NOT_SWEPT = ("what lay beside %s under the same name (\"also\" named it) "
             "could not be looked at again: the Files room did not answer. "
             "`butler files.list` shows whether a picture or a data file is "
             "left there; `butler files.delete` takes it out")
NOT_SEEN = ("whether the room took anything else out of that folder could "
            "not be looked at: the Files room did not answer. `butler "
            "files.list` shows what is there")
KEPT = ("%d of the files that lay beside %s are still there: the Files room "
        "did not delete them (it said no). `butler files.list` shows them; "
        "`butler files.delete` takes one out")


def sweep_beside(app, paths, shown, what="them", before=None):
    """After a store deleted the files `paths`: take out what is left of
    the files that lay beside them (`shown`: beside()'s answer at the first
    look, which "would" named under "also"). The Watch room writes a
    picture and a data file beside an episode, and a store deletes with an
    episode's file only those of them it has noticed by then: an episode
    that came in minutes before keeps both, although "would" says they go.
    Only a file "would" named is deleted, and only beside a file that is
    gone now: by its exact name in its own folder, one request each
    through the Files room and behind that room's fence. `before` is what
    the folders held just before the store deleted (around()): what is
    gone from them now and was neither one of `paths` nor named by `shown`
    is said too (ALSO_GONE). The lines for "did" ([] when there is nothing
    to say)."""
    if not shown and not before:
        return []
    names, taken, kept = {name for name, _size in shown or ()}, 0, 0
    after = {}
    left = beside(app, paths, placed=True, seen=after)      # what is there now
    try:
        for folder, name in left or ():
            if name in names:
                answer = filescare._send_delete(app, folder + [name], 1)
                taken += answer.status in (200, 201, 204)
                kept += answer.status not in (200, 201, 204)
    except Refused:
        left = None
    if left is None:                    # "would" promised a word on what went
        return ([NOT_SWEPT % what] if shown else []) + ([NOT_SEEN] if before else [])
    lines = [text % (count, what) for text, count in ((SWEPT, taken), (KEPT, kept))
             if count]
    own = {path[len(LIBRARY):].strip("/") for path in paths}
    lost = sorted(name for folder, was in (before or {}).items() for name in was
                  if name not in after.get(folder, ()) and name not in names
                  and "/".join(folder + (name,)) not in own)
    if lost:
        said = ", ".join(shape.clean(name, 120) for name in lost[:GONE_NAMED])
        more = len(lost) - GONE_NAMED
        lines.append(ALSO_GONE % (len(lost), what,
                                  said + (" and %d more" % more if more > 0 else "")))
    return lines


def beside_view(found):
    """beside()'s answer as a "would" shows it under "also": the first
    names with their sizes (and how many more), the sentence for "not
    known", or None for nothing."""
    if found is None:
        return BESIDE_UNKNOWN
    shown, more = shape.capped(found, BESIDE_SHOWN)
    rows = [{"name": shape.clean(name, 200), "size": shape.size(size)}
            for name, size in shown]
    return (rows + ([{"more": more}] if more else [])) or None
