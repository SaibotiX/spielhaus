# rooms/butler/app/rooms/torrentswords.py — sentences of the torrent
# client's errands (rooms/torrents.py, which passes them on): what a start
# of the client program means, what a stalled torrent is, what a start by
# hand looks like in its first minute, what a cancel of a store's torrent
# leaves in the library, what torrents.list leaves out and took out. Only
# words: nothing here reads a row or talks to a room, and no sentence
# carries a name or an address.
#
# "Stalled" does not mean that a torrent finds no peers. The
# client calls a torrent stalled whenever no data comes in at that moment:
# also in the first minute after a start, a reannounce or a recheck, which
# ends by itself. And the time left it gives for one is reckoned from what
# came in before it stood still, so it goes out for a downloading torrent
# only (rooms/torrentsparts.py: row_of).

# A store's finished torrent may hold the last copy of a title: its title
# can have been deleted from the store. The torrent client cannot know
# what a store still has, so STORE_S says what holds either way, and COPY
# (the help of torrents.cancel) promises no copy either.
STORE_S = ("it is the %(room)s room's download, and a store's torrent is "
           "ended by a cancel, finished or not, which deletes the client's "
           "files of it. A copy in the library stays only where the "
           "%(room)s room still has the title's file (`butler %(room)s.list` "
           "shows what it has): when the title was deleted there, or its "
           "file replaced by another, the client's files are the last copy, "
           "and the cancel takes them")
COPY = ("A torrent of the categories movies, tv, music or books is a store's "
        "download. A finished one has its copy in the library while its "
        "store still has the title's file, and that copy stays: only the "
        "client's goes. When the title was deleted from its store, or its "
        "file replaced by another, the client's files are the last copy, "
        "and the cancel deletes them all the same. An unfinished one is "
        "lost to its store, which is not told: its status then shows the "
        "download as lost and its .retry searches again. To end a store's "
        "download use the store's own .stop.")

STARTED = ("The client program started %s ago. A torrent client that starts "
           "goes on from what it had last saved: every unfinished torrent "
           "went back to that, so a download can show less than it had "
           "before. Once needs no step: the download goes on from there. A "
           "download that keeps falling back means the client keeps being "
           "started: tell the user; no errand mends that, and another "
           "release would fare no better.")
OF_THE_INBOX = (" It is of the category inbox: once it lies in the library's "
                "inbox, `butler indexers.wait` with the same handle takes it "
                "out of the client and leaves its files.")
GONE = ("The torrent client no longer holds that torrent: it was cancelled, "
        "or its store took it out after the import. `butler torrents.list` "
        "with \"show\": \"all\" shows what is there now.")
STALLED = ("stalled: no data comes in right now. The torrent has found "
           "nobody who sends what it lacks, or it was started, announced "
           "or checked a moment ago and has not been sent anything yet: "
           "that ends by itself within a minute or two. A stalled row "
           "carries no time left (eta). Nothing gives up on a stalled "
           "torrent by itself: when it stays so for minutes, "
           "torrents.reannounce asks its trackers again; when that does "
           "not help, its store's .retry with \"force\": true drops it and "
           "searches for another release.")
# added to the note of a reannounce of a torrent whose grab a wait follows
# (rooms/torrentsasked.py: tried)
A_TRY = (" It is a try of the fetch that `butler indexers.wait` follows for "
         "this torrent: that wait lists it under \"tried\" and gives the "
         "torrent its time again before it calls it stalled. When it stays "
         "stalled after that, the wait names the next step, and it is not "
         "this one again.")
AFTER_START = ("It reads stalled in its first moments: it was started just "
               "now and nobody has sent it anything yet. Look again in a "
               "minute (its wait, or `butler torrents.list`) before any "
               "other step; a reannounce is for one that stays stalled for "
               "minutes.")

# what torrents.list says of the finished torrents it leaves out, of what a
# finished torrent of a store takes on the disk (nobody could tell whether a
# film that still seeds takes its size once or twice), of the torrents it took
# out, and torrents.cancel of files it left
FINISHED = ("%d finished torrents are not in this list (they seed, or have "
            "stopped after it): `\"show\": \"done\"` lists them.")
SECOND_NAME = ("A finished torrent of a store's category (movies, tv, music, "
               "books) is no second copy: the store took its files into the "
               "library as a second name for the same data, so while that "
               "file is in the library the two take their size once. When "
               "the library's file is deleted, or replaced by another copy, "
               "the torrent holds the data alone, until it is removed here "
               "(`butler torrents.cancel`, which deletes its files).")
ARRIVED = ("\"arrived\" lists torrents of the category inbox that lay "
           "complete in the library's inbox: the butler took them out of the "
           "client just now and left their files (\"path\", as the Files "
           "room names the place), so nothing seeds from the inbox. `butler "
           "indexers.wait` with a row's \"torrent\" says what to do with a "
           "thing of its kind.")
LEFT = ("It is out of the client. What it had downloaded was left on the "
        "disk: a cancel deletes files only in the client's own download "
        "folder, and these do not lie there. (A torrent of the inbox that "
        "finds files of an earlier copy at its place goes on in the inbox "
        "itself, and those may be the only copy.) `butler files.list "
        "'{\"path\": \"inbox\"}'` shows what lies in the inbox; `butler "
        "files.delete` takes what is not wanted, in two calls.")
