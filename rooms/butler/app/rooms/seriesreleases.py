# rooms/butler/app/rooms/seriesreleases.py — the releases the indexers offer
# for an episode or a season of the series room, and series.grab's look
# before it downloads. No errand lives here.
#
# A release is marked for what it brings, not for what was searched. The
# room's search for one episode also answers a pack of the whole season, a
# release of two episodes and now and then one of another episode, and it
# lists the rows it would refuse itself. So every row is placed by the
# season and episode numbers the room parsed from it: a pack is marked for
# its season, a release of episodes for exactly those episodes, a row of
# another season is left out, and only a row that says nothing stands for
# what was asked. The mark is kept with the row's handle (core/handles.py):
# series.grab refuses a release that brings anything the library has or
# that is on its way, and series.replace shows every file a release would
# replace.
#
# A series that shares its name with another one carries its year in its
# title ("A Show (1941)"), and the room reads a release named without a
# year as this series all the same: the first episode of a recent series of
# that name is listed as this one's, refused at most for its size. Such a
# row says so in "doubt" (_view): the room's word that it fits is not
# enough for it.
#
# The room refuses a row as "Wrong season" by the season it read out of the
# release's name, and matches the row to episodes by its own numbering: a
# release that counts by chapter is refused like that and is this season's
# episode all the same. Rows are placed here by the room's match, so such a
# row is listed with a reason that contradicts where it stands; its "doubt"
# says why.

import re

from core import shape
from core.opkit import Refused

from rooms import arr, arrbefore, arrparts
from rooms import seriesparts as parts
from rooms import seriestally as tallies
from rooms.seriesscope import Scope, of_mark

ROOM, STORE = parts.ROOM, parts.STORE
PACKS_SHOWN, PER_EPISODE, OTHER_SHOWN = 8, 3, 5
HAVE_SOME = ("This release also brings %s, in the library already: a grab "
             "fetches only what is missing and never replaces a file. Take a "
             "release for the missing episodes alone (under \"episodes\" in "
             "`butler series.releases` of the season), or `butler "
             "series.replace` with this release: it says which files it "
             "would replace and takes two calls.")
ELSEWHERE = (" %d of the rows are left out: they are for another season, or "
             "for an episode the series does not list.")
BEST = ("Only the best rows are listed (\"shown\" of \"found\"): up to %d "
        "packs, %d rows for each missing episode and %d that do not say "
        "what they bring. `butler series.releases` with \"episode\" lists "
        "more rows for one episode.")
# A season's list leaves a row out for one of three reasons. Each reason is
# counted on its own and names the step that works for it: one sentence for
# all of them would send an episode that is there to a list that refuses
# it, and call a wanted one that is not out by its date "in the library
# already, or not wanted".
SPARE = " %d of the rows found are left out (\"%s\"): %s (%s). %s"
SPARES = (   # why -> (the answer's key, what the rows bring, the step)
    ("there", "not_missing", "they bring only episodes of this season that "
     "are in the library already",
     "`butler series.releases` with \"episode\" and \"replace\": true lists "
     "the rows that could take one's place."),
    ("unwanted", "not_missing", "each brings an episode of this season that "
     "has no file and is not wanted, and none that is missing",
     "`butler series.releases` with \"episode\" lists the rows of one; "
     "`butler series.add` with \"season\" and \"episodes\" wants one first."),
    ("not_out", "not_out", "each brings an episode of this season that is "
     "wanted and not out yet as the room counts (its air date lies ahead, or "
     "the series database gives none: the room does not look for it by "
     "itself), and none that is missing",
     "`butler series.releases` with \"episode\" lists the rows of one."),
    ("no_file", "not_missing", "they bring only episodes of this season "
     "that have no file to replace",
     "`butler series.releases` with \"episode\" lists the rows of one."))
COVERS = ("A row with \"covers\" brings more than this episode, or another "
          "one: `butler series.grab` takes it only while none of that is in "
          "the library or on its way; `butler series.replace` takes it in "
          "place of files that are there (two calls).")
NAMED_BY_YEAR = re.compile(r"\((\d{4})\)\s*$")
DOUBT = ("Its name does not carry %s. This series has its year in its title, "
         "as a series does that shares its name with another one, and the "
         "room reads a name without a year as this series all the same: the "
         "row may be a release of the namesake. Hold its age, size and "
         "source against this series before you take it, and ask the user "
         "when you cannot tell.")
BY_ITS_NAME = ("The room refuses this release as \"Wrong season\" by the season "
               "it read out of the release's name, and matched it to this "
               "season all the same, which is why it stands here: a release "
               "that counts its episodes in another way (by chapter, or "
               "straight through) reads like that, and so does a release of "
               "something else. Hold its size and age against the episode "
               "before you take it, and ask the user when you cannot tell.")
NOT_WANTED = ("Nothing of what this release brings is wanted (%s): the room "
              "would call its download unasked for, and a grab wants nothing "
              "by itself. `butler series.add` with this series' tvdb number, "
              "\"season\": %d%s wants it first and starts the room's own "
              "search; follow that with `butler series.wait`, and grab by "
              "hand only when the room takes nothing.")
REPLACING = ("These are listed to replace files that are there: `butler "
             "series.replace` with the id and one of them takes a pack in "
             "place of the season's files, or a row under \"episodes\" in "
             "place of that episode's file. Its first call only says what "
             "would go." + parts.TWICE)


def complete(app, every, season, ids=None):
    """True when a release would bring nothing that is missing: the
    episodes `ids` have their files, or every aired episode of the season
    has."""
    found = [row for row in every
             if shape.whole(row.get("seasonNumber")) == season
             and (ids is None or row.get("id") in ids)
             and (row.get("hasFile") or parts.aired(app, row))]
    return bool(found) and all(row.get("hasFile") for row in found)


def marked(mark):
    """The episode ids a mark names, None for a mark of a whole season."""
    single, several = mark.get("episodeId"), mark.get("episodeIds")
    return ([single] if type(single) is int else
            [one for one in several if type(one) is int]
            if isinstance(several, list) else []) or None


def check_grab(app, mark):
    """series.grab's look before it downloads (arr.grab's `check`):
    nothing of what the release brings (one episode, several, or a whole
    season) may have its file, something of it must be wanted, no download
    of it may be on its way, in the room's list or in a download client
    the list lost, and no search of the room for it may be running."""
    ident, season = mark.get("seriesId"), mark.get("season")
    if type(ident) is not int or type(season) is not int:
        raise arr.have_it()
    ids = marked(mark)
    every = parts.episodes(app, ident)
    mine = [row for row in parts.in_season(every, season)
            if ids is None or row.get("id") in ids]
    there = [row for row in mine if row.get("hasFile")]
    if there and len(there) == len(mine):
        raise arr.have_it()
    if there:
        shown, more = shape.capped(sorted(parts.label(
            season, row.get("episodeNumber")) for row in there), 6)
        raise Refused("have", HAVE_SOME % (", ".join(shown) + (
            " and %d more" % more if more else "")), 409)
    if mine and not any(row.get("monitored") for row in mine):
        # the room lists a download of an unwanted episode as one nobody asked
        # for, and the status would blame a search
        numbers = [row["episodeNumber"] for row in mine
                   if type(row.get("episodeNumber")) is int]
        raise Refused("not_wanted", NOT_WANTED % (
            parts.labels(season, numbers) if ids else "season %d" % season, season,
            " and \"episodes\": %s" % sorted(numbers) if ids else ""), 409)
    rows = parts.queue_rows(app, ident)
    busy = (any(row.get("episodeId") in ids for row in rows) if ids
            else bool(parts.in_season(rows, season)))
    if busy or arr.elsewhere(app, STORE, parts.history_of(
            parts.history(app, ident), every, season, ids), rows)[0]:
        raise arr.on_its_way("episode" if ids else "season", ROOM)
    # the room's own search for it may take a release in this very minute
    arr.no_search(STORE, app, of_mark(app, mark, every).is_search(every))


def _numbers(row):
    """(season, episode numbers) a release row says it is for, the room's
    mapped numbering first; (None, []) when it does not say."""
    season = row.get("mappedSeasonNumber")
    if type(season) is not int:
        season = row.get("seasonNumber")
    numbers = row.get("mappedEpisodeNumbers")
    if not isinstance(numbers, list) or not numbers:
        numbers = row.get("episodeNumbers")
    numbers = sorted({n for n in numbers if type(n) is int and n > 0}) \
        if isinstance(numbers, list) else []
    return (season if type(season) is int else None), numbers


def _placed(row, season, ids):
    """What a release row brings, seen from `season`: "pack" (the whole
    season), a list of episode numbers, "unplaced" (the row does not say),
    or None for a row that is left out: it is of another season, or of an
    episode the series does not list, so nothing could be checked for
    it."""
    number, covered = _numbers(row)
    if number not in (None, season):
        return None
    if row.get("fullSeason") is True:
        return "pack"
    if not covered:
        return "unplaced"
    return covered if all(n in ids for n in covered) else None


def _view(app, series, row, mark, before=None):
    """One release row as an errand shows it (arr.release_view), with this
    room's own "doubt" for a row whose name lacks the year by which the
    series is told from a namesake (a series whose title ends in no year
    has no namesake to doubt), and for a row the room calls "Wrong season"
    by its name although it matched it to the season it is listed for."""
    view = arr.release_view(app, ROOM, row, mark, before)
    doubts = []
    year = NAMED_BY_YEAR.search(str(series.get("title") or ""))
    if year and not re.search(r"(?<!\d)%s(?!\d)" % year.group(1),
                              str(row.get("title") or "")):
        doubts.append(DOUBT % year.group(1))
    refused = row.get("rejections") if row.get("rejected") else None
    if any(isinstance(line, str) and line.strip().lower() == "wrong season"
           for line in (refused if isinstance(refused, list) else [])):
        doubts.append(BY_ITS_NAME)
    if doubts:
        view["doubt"] = " ".join(doubts)
    return view


def _mark(ident, season, ids, covered=None):
    mark = {"seriesId": ident, "season": season}
    if covered and len(covered) == 1:
        mark["episodeId"] = ids[covered[0]]
    elif covered:
        mark["episodeIds"] = [ids[n] for n in covered]
    return mark


def _ids(mine):
    return {shape.whole(row.get("episodeNumber")): row.get("id") for row in mine
            if type(row.get("id")) is int}


def episode_releases(app, series, season, number, every, replace=False, via=None):
    """What the indexers offer for one episode of `series` (the room's own
    row of it). A row that brings more than that episode, or another one,
    says so in "covers" and is marked for what it brings. Without `replace`
    a grab of a row is one more try for the episode: the note says so when
    no try is made any more."""
    ident = series["id"]
    ids = _ids(parts.in_season(every, season))
    rows = arr.release_rows(STORE, app, {"episodeId": ids[number]}, via)
    before = arrbefore.grabs(parts.history(app, ident))    # what the series had before
    shown, wider, mine = [], False, []
    for row in rows:
        placed = _placed(row, season, ids)
        if placed is not None:
            mine.append(row)
        if placed is None or len(shown) >= arr.RELEASES_SHOWN:
            continue
        covered = None if placed == "pack" else \
            [number] if placed == "unplaced" else placed
        view = _view(app, series, row, _mark(ident, season, ids, covered), before)
        if covered != [number]:
            wider = True
            view["covers"] = ("%s, the whole season" % parts.label(season)
                              if covered is None else ", ".join(
                                  parts.label(season, n) for n in covered))
        shown.append(view)
    out = arr.offered(STORE, app, {"releases": shown}, rows, via)
    if wider:
        out["note"] = COVERS
    arrbefore.noted(out, shown)
    # how many rows are listed, and what stands last (rooms/arrparts.py)
    arrparts.cut_note(out, mine, len(shown))
    if len(mine) < len(rows):
        out["shown"] = len(shown)
        out["note"] = (out.get("note") or "").strip() + ELSEWHERE % (
            len(rows) - len(mine))
    return out if replace else tallies.over_note(
        app, Scope(ident, season, [number]), out)


def _note(gone, out_of, there):
    if not gone:
        return ("No wanted episode of this season is missing; `butler "
                "series.add` with this season wants it first." + parts.TWICE)
    if 2 * len(gone) > out_of and there:
        return ("Most of this season is missing (%d of %d aired episodes), "
                "but %d of it %s in the library, and a pack brings those "
                "too: take one ok row per missing episode (under "
                "\"episodes\"); a pack only with `butler series.replace`, "
                "which says what it would replace and takes two calls."
                % (len(gone), out_of, there, "is" if there == 1 else "are")
                + parts.TWICE)
    if 2 * len(gone) > out_of:
        return ("Most of this season is missing (%d of %d aired episodes): "
                "take a pack that is ok first, one download brings them all; "
                "single episodes only when no pack is ok." % (len(gone), out_of)
                + parts.TWICE)
    one = len(gone) == 1
    if not there:
        # nothing of the season is there: a pack replaces nothing, it only
        # brings more than is wanted
        return ("%d of the %d aired episodes of this season %s wanted, and "
                "none of the season is in the library: take one ok row per "
                "wanted episode (under \"episodes\"). A pack brings the %d "
                "others too; `butler series.grab` takes one all the same, "
                "since no file is there to replace: only when the user "
                "wants the whole season."
                % (len(gone), out_of, "is" if one else "are", out_of - len(gone))
                + parts.TWICE)
    return ("%d wanted episode%s of this season %s missing, and %d of its %d "
            "aired episodes %s in the library: take one ok row per missing "
            "episode (under \"episodes\"); a pack would bring those that "
            "are there too and goes only through `butler series.replace`."
            % (len(gone), "" if one else "s", "is" if one else "are", there,
               out_of, "is" if there == 1 else "are") + parts.TWICE)


def _spare_why(numbered, placed, replace):
    """Why a row is left out none of whose episodes the list is for, as (a
    key of SPARES, the episodes that reason is about): in a list to replace
    they have no file; else one of them is wanted and has none (it is not
    out by its date), or has none and is not wanted, or all of them are in
    the library."""
    if replace:
        return "no_file", placed
    lacking = [n for n in placed if n in numbered and not numbered[n].get("hasFile")]
    early = [n for n in lacking if numbered[n].get("monitored")]
    if early:
        return "not_out", early
    return ("unwanted", lacking) if lacking else ("there", placed)


def season_releases(app, series, season, every, replace=False, via=None):
    """What the indexers offer for a whole season of `series`, sorted by
    what each row brings: packs, the single episodes still missing, and the
    rows that do not say. With `replace` the single episodes are the ones
    that have their file. A row of another season is left out."""
    ident = series["id"]
    rows = arr.release_rows(STORE, app, {"seriesId": ident, "seasonNumber": season}, via)
    mine = parts.in_season(every, season)
    gone = {row["episodeNumber"]: row for row in (
        [row for row in mine if row.get("hasFile") and type(row.get("id")) is int
         and type(row.get("episodeNumber")) is int] if replace
        else parts.lacking(app, mine))}
    ids = _ids(mine)
    before = arrbefore.grabs(parts.history(app, ident))    # what the series had before
    packs, per, other = [], {}, []
    away, spare = 0, {}                 # rows left out, and why: counted for the note
    numbered = {row.get("episodeNumber"): row for row in mine}
    for row in rows:
        placed = _placed(row, season, ids)
        if placed is None:
            away += 1                   # of another season, or of no listed episode
            continue
        if placed in ("pack", "unplaced"):
            into, cap = (packs, PACKS_SHOWN) if placed == "pack" \
                else (other, OTHER_SHOWN)
            if len(into) < cap:
                into.append(_view(app, series, row, _mark(ident, season, ids), before))
            continue
        places = [n for n in placed if n in gone
                  and len(per.get(n, [])) < PER_EPISODE]
        if not places:
            if not any(n in gone for n in placed):  # for episodes nothing is listed for
                why, about = _spare_why(numbered, placed, replace)
                spare.setdefault(why, []).append(about)
            continue
        view = _view(app, series, row, _mark(ident, season, ids, placed), before)
        view["covers"] = ", ".join(parts.label(season, n) for n in placed)
        for n in places:
            per.setdefault(n, []).append(view)
    out = {"packs": packs,
           "episodes": {parts.label(season, n): per[n] for n in sorted(per)},
           "nothing_for": [parts.label(season, n) for n in sorted(gone)
                           if n not in per],
           "other": other,
           "note": REPLACING if replace else _note(
               gone, sum(1 for row in mine if parts.aired(app, row)),
               sum(1 for row in mine if row.get("hasFile")))}
    out = arrbefore.noted(arr.offered(STORE, app, out, rows, via), packs + other + [
        view for views in per.values() for view in views])
    listed = len(packs) + len(other) + len({
        view["release"] for views in per.values() for view in views})
    if listed < len(rows):              # a list says when it shows fewer rows than it found
        out["shown"] = listed
        if listed + away + sum(map(len, spare.values())) < len(rows):   # a cap cut some
            out["note"] = "%s %s" % (out["note"], BEST % (
                PACKS_SHOWN, PER_EPISODE, OTHER_SHOWN))
        for why, key, are, step in SPARES:
            found = spare.get(why)
            if not found:
                continue
            out[key] = out.get(key, 0) + len(found)
            named, more = shape.capped(sorted({n for one in found for n in one}), 6)
            out["note"] += SPARE % (
                len(found), key, are, ", ".join(parts.label(season, n) for n in named)
                + (" and %d more" % more if more else ""), step)
        if away:
            out["elsewhere"] = away
            out["note"] += ELSEWHERE % away
    return out if replace else tallies.over_note(app, Scope(ident, season), out)
