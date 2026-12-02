# rooms/butler/app/rooms/leftovers.py — what a download client still holds
# of a title after its store let go of it. Part of what the stores share
# (rooms/arr.py passes the two names on); no errand lives here and nothing
# registers this module.
#
# A store and its download clients do not move as one. Two places where
# that leaves something behind on the data disk:
#   - a drop (a forced retry) takes a Usenet job out of the client's queue
#     only; one that finished in that very moment stays in the client.
#     swept() ends what the client still holds. The Usenet client deletes
#     nothing a completed job downloaded, by no call it has, so for such a
#     job the answer says that its files stay in the house's download
#     folder, which no room shows;
#   - a delete takes a title's files out of the library, and a torrent of
#     it that still seeds keeps a copy of its own. `butler torrents.list`
#     shows only what downloads, so a clean-up does not see those:
#     seeding() names them with the errand that removes one. old_copies()
#     does so for a file that another one takes the place of.
# Nothing here deletes a file in the download folder itself: no room shows
# that folder and no errand reaches it, on purpose. What lies there without
# a client that holds it is the operator's to delete on the server.

from core import client as clientmod
from core.opkit import Refused

from rooms import clientparts, torrents, usenet

ASKED = 24                              # torrents of one title asked about after an act


def swept(app, row):
    """After a room dropped a download (`row`, its queue row): what the
    download client still holds of it is ended there, with its files; the
    line for "did", or none. The room takes a Usenet job out of its
    client's queue only: one that finished in that very moment stays in
    the client's history, with its files on the disk, and those nobody
    but the user can delete."""
    ident = row.get("downloadId")
    if not isinstance(ident, str) or not ident:
        return []
    client = torrents if torrents.HASH.fullmatch(ident) else usenet
    try:
        had = client.remove(app, ident)
    except Refused:
        return []
    if had == "completed":              # the row is out of the client's list, the files are not
        return ["in the moment of the drop " + usenet.parts.FILES_STAY]
    if had == "failed":                 # it lay in the client's history: nothing had gone on
        return ["took its failed job out of the %s room's list too, with what it "
                "had left on the disk" % client.ROOM]
    return ["ended in the %s room too, where it had gone on" % client.ROOM] if had else []


SEEDS = ("its torrent is still in the torrent client (%s, %s) and keeps a copy "
         "of its own on the disk, which no room shows: `butler torrents.cancel "
         "'{\"torrent\": \"%s\"}'` removes it there with its files")


# ... and of a file that another one takes the place of (a replacement, an
# import over a file): the old file's torrent then holds the old data
# alone, and the answer names it. The torrent of the file that comes in is
# not meant.
REPLACED = ("a torrent of this title that is through is still in the torrent "
            "client (%s, %s) and keeps a copy of its own on the disk, which "
            "no room shows. When the file that goes came by it, that copy is "
            "all that is left of the old file once the new one is in: "
            "`butler torrents.cancel '{\"torrent\": \"%s\"}'` then removes "
            "it there with its files (`butler torrents.list` with \"show\": "
            "\"all\" names it again when this handle has grown too old)")


UNASKED = ("%d %storrents this title was fetched with were not asked about "
           "(%s): `butler torrents.list` with \"show\": \"all\" shows every "
           "torrent the client holds")


def _asked(app, history_rows, but, words):
    """(the lines about the finished torrents of a title, the line about
    the torrents that were not asked about or None, how many were asked).
    Every torrent the history names is asked about, the newest grab
    first, so that the words "each torrent" hold: a torrent that is gone
    from the client never stands in for one that seeds. Past ASKED of
    them, or once the torrents room does not answer, the rest is counted
    and not asked."""
    idents = []
    for row in sorted(clientmod.as_list(history_rows),
                      key=lambda row: str(row.get("date")), reverse=True):
        ident = row.get("downloadId")
        if (isinstance(ident, str) and torrents.HASH.fullmatch(ident)
                and ident.upper() not in but and ident.upper() not in idents):
            idents.append(ident.upper())
    found, asked, why = [], 0, "the butler asks about %d at most" % ASKED
    for ident in idents[:ASKED]:
        try:
            seen = torrents.lookup(app, ident)
        except Refused:
            why = "the torrents room did not answer"
            break
        asked += 1
        if seen and seen.get("percent") == 100:
            found.append(words % (seen.get("state") or "complete", seen.get("size") or "its size unknown",
                                  clientparts.handle(app, torrents.ROOM, "hash", ident.lower())))
    rest = len(idents) - asked
    return found, UNASKED % (rest, "more " * bool(asked), why) if rest else None, asked


def seeding(app, history_rows, but=(), words=SEEDS):
    """The lines for "did" about the torrents of a title that the torrent
    client still holds although they are through: they seed, or have
    stopped after it. A delete takes the title's files out of the library;
    such a torrent keeps a copy of its own until it is removed in the
    client, and `butler torrents.list` shows only what downloads, so a
    clean-up does not see it. `but` are the ids (upper case) of downloads
    that are not meant: the one that comes in, for a replacement (`words`:
    REPLACED). A last line counts the torrents that were not asked about
    (_asked); nothing at all when the torrents room could not be asked
    about a single one: the answer's own note says then what a torrent
    keeps."""
    found, rest, asked = _asked(app, history_rows, but, words)
    return found + [rest] * bool(rest and asked)


OLD_COPY_HELP = ("\"old_copy\" in the second call's answer names each finished "
                 "torrent of the title that the torrent client still holds, "
                 "but for the one that comes in: once the new file is in, "
                 "such a torrent holds the old file alone, and its line "
                 "gives the torrents.cancel that removes it with its files. "
                 "A line that names no torrent says what was not looked at "
                 "(the title's history or the torrents room did not answer, "
                 "or the history names more than %d torrents)." % ASKED)
UNREAD = ("not looked for: the room's history could not be read just now, so "
          "no torrent of the old file is named here. `butler torrents.list` "
          "with \"show\": \"all\" shows every torrent the client holds")


def after(read):
    """A title's history rows (`read()`) for a look after an act that is
    done: None when the room does not answer or answers what cannot be
    read. The act is done by then, its confirm handle used up: a look that
    fails must not turn its answer into a refusal (a replace that has
    grabbed would read as failed, and its second try meet a stale
    handle)."""
    try:
        return read()
    except Refused:
        return None


def old_copies(app, history_rows, incoming=None):
    """{"old_copy": the lines (REPLACED) about the finished torrents of a
    title whose file another one takes the place of}, or {}. `incoming` is
    the download that comes in (the id its store keeps for it): that one's
    torrent holds the new file, and is left out. `history_rows` None is a
    history that could not be read (after): one line says so."""
    if history_rows is None:
        return {"old_copy": [UNREAD]}
    but = {incoming.upper()} if isinstance(incoming, str) else set()
    found, rest, _asked_about = _asked(app, history_rows, but, REPLACED)
    found += [rest] * bool(rest)        # also when none could be asked: no line reads as "none"
    return {"old_copy": found} if found else {}
