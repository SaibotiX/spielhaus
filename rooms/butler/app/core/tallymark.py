# rooms/butler/app/core/tallymark.py — how the tally (core/tally.py) reads
# one answer of a status: what it says (a fingerprint), how far along it is
# (a number), what its trouble is, which of its downloads failed, and how
# far each download has come, so that one which goes backwards is noticed.
# Kept beside the tally so that neither file grows past what one reads in
# one go; core/tally.py passes these names on.
#
# A room's view may carry fields for this file alone (OWN): what tells one
# download from the next, what moves while its percent stands, and how long
# a download has been in its state already (HELD, read by held()). They are
# read here and nowhere else, and public() takes them out before an answer
# leaves the butler (core/registry.py: run).

import hashlib
import json
import time

SILENT = ("hint", "note", "what_now", "warning", "disk_free", "disk_note",
          "waited_seconds", "check", "again", "did")
HELD = "_held"                          # seconds a download has been in its state (held)
# they change while nothing comes closer; "job" and "torrent" are a
# download's handle in its client, which is a new one every twenty minutes,
# and "seeds" is how many the torrent client is connected to at the moment.
# "ended" (what became of a grab, on its line of the history) comes by the
# clock alone where it says "not arrived", and with a line or a row of its
# own everywhere else
DRIFT = ("time_left", "held_until", "eta", "speed", "job", "torrent", "seeds", "ended",
         HELD)
FALL = 10.0                             # percent a download must lose to count as fallen back
MOVING = DRIFT + ("percent", "state", "_left", "problems", "note", "why", "tries")
OWN = ("_row", "_left", HELD)           # a view's fields for the tally alone (rooms/arrqueue.py)
PARTS = 24                              # downloads of one fetch whose percent is remembered


def public(value):
    """`value` as it leaves the butler: without the fields a view carries
    for the tally alone (OWN), wherever they stand in it."""
    if isinstance(value, dict):
        return {key: public(item) for key, item in value.items()
                if key not in OWN}
    if isinstance(value, list):
        return [public(item) for item in value]
    return value


def fingerprint(value):
    text = json.dumps(value, sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:20]


def number(value):
    """True for a number one can reckon with: no truth value, not NaN, not
    without end and not too large to be a time or a percent."""
    return type(value) in (int, float) and abs(value) < 1e12


def _rows(value):
    """The dicts of a list; nothing for anything else."""
    return [row for row in value if isinstance(row, dict)] \
        if isinstance(value, list) else []


def _steady(value, top=False):
    """`value` without the fields that change while nothing comes closer
    and, at the top, without an answer's sentences."""
    if isinstance(value, dict):
        return {key: _steady(item) for key, item in value.items()
                if key not in DRIFT and not (top and key in SILENT)}
    if isinstance(value, list):
        return [_steady(item) for item in value]
    return value


def mark_of(answer):
    """(a fingerprint of what the answer says, without its sentences and
    without what only drifts; how far along it is as a number; a
    fingerprint of the trouble alone). The number adds the percents of the
    downloads and counts 100 for each part that is there ("have"). The
    trouble is the state with the downloads that are in that state and
    what failed or was lost: a download that moves beside a stuck one does
    not make the stuck one new."""
    said = _steady(answer, True)
    far = 0.0
    for row in _rows(answer.get("downloads")):
        if number(row.get("percent")):
            far += row["percent"]
    for name in ("have", "percent"):
        if number(answer.get(name)):
            far += answer[name] * (100.0 if name == "have" else 1.0)
    state = said.get("state")
    sore = [state, [row for row in _rows(said.get("downloads"))
                    if row.get("state") == state],
            said.get("history"), said.get("lost")]
    return fingerprint(said), far, fingerprint(sore)


def held(answer):
    """For how many seconds the answer's state has held already, by its
    room's own word: HELD of the answer itself (a room that follows one
    download), or the least HELD among its downloads that are in that
    state (the youngest decides). None when the room does not say it, or
    not for each of them. A room says it only where it knows: a torrent
    without its description has been asked for one for as long as its
    client has been at work on it (rooms/torrentsparts.py: asking)."""
    state = answer.get("state")
    told = [answer.get(HELD)] if HELD in answer else [
        row.get(HELD) for row in _rows(answer.get("downloads"))
        if row.get("state") == state]
    if not told or not all(number(one) and one >= 0 for one in told):
        return None
    return float(min(told))


def failures(answer):
    """The failed downloads an answer's "history" names (the stores' own
    shape), as texts to fingerprint. A row that names its download (the
    short word in "download", the same on every event of one download) is
    that download: it counts once however often the room writes it down,
    and a second post with the same name is another one. A row without
    that word is told by its time and its release."""
    return [str(row.get("download")
                or "%s|%s" % (row.get("when"), row.get("release")))
            for row in _rows(answer.get("history"))
            if row.get("what") == "failed"]


def before(answer, since):
    """`answer` with only those rows of its "history" that are dated up to
    `since` (seconds): what had happened when the first try of a fetch was
    made. The rooms' views write a history time to the minute, in UTC
    ("2030-05-20T20:31Z"). A row of that same minute counts as before (it
    cannot be told, and a failure too few is the smaller harm: one too
    many ends a fetch early), and so does a row that says no such time."""
    cut = time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime(since))
    return dict(answer, history=[
        row for row in _rows(answer.get("history"))
        if not (isinstance(row.get("when"), str) and len(row["when"]) == len(cut)
                and row["when"] > cut)])


def shares(answer):
    """{a download: its percent} for the downloads of an answer that say
    how far they are ("" for a percent of the answer itself). A download
    is told by everything its row says that does not move (its place in
    the room's list, its release, its size); only a fingerprint of that is
    kept, never a name. Two rows that cannot be told apart are left out."""
    rows = [row for row in _rows(answer.get("downloads"))
            if number(row.get("percent"))]
    names = [fingerprint({key: value for key, value in row.items()
                          if key not in MOVING})[:12] for row in rows]
    found = {name: float(row["percent"]) for name, row in zip(names, rows)
             if names.count(name) == 1}
    if number(answer.get("percent")):
        found[""] = float(answer["percent"])
    return dict(list(found.items())[:PARTS])


def fall(before, after):
    """[from, to] for the download that lost the most percent between two
    looks, when that is more than FALL; else []. Only a download that is
    in both looks can fall back: a new one starts at nothing by right."""
    worst = []
    for name, now in after.items():
        was = before.get(name)
        if number(was) and number(now) and was - now > FALL and (
                not worst or was - now > worst[0] - worst[1]):
            worst = [float(was), float(now)]
    return worst
