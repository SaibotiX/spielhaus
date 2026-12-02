# rooms/butler/app/rooms/indexerswords.py — the sentences of the indexers
# room's grab and its wait (rooms/indexersgrab.py, which passes them on):
# where a grabbed release goes, why one is refused, and what a check of a
# Usenet job or of a torrent says per verdict and state. Only words:
# nothing here reads a row or talks to a room, and no sentence carries a
# title, a name or an address. What to do with something that lies in the
# library's inbox is the second half (THEN, below).

from core import shape

from rooms.readwords import ONE_MORE     # the Read room's own sentence

# ---- the grab: refusals -------------------------------------------------

PROGRAM = ("Nothing was grabbed: its indexer lists this release as a program "
           "or a game. The house fetches things to watch, hear and read, and "
           "no room runs a program. It would not arrive whole either: the "
           "torrent client never fetches a program's files, and the Usenet "
           "client ends a post that holds one. Tell the user that the house "
           "has no way for it.")
STORE_FIRST = ("Nothing was grabbed: this release is %(what)s, and the "
               "%(room)s room fetches those, takes them into the library and "
               "keeps track of them (`butler %(room)s.add`, then "
               "`%(room)s.wait`; `%(room)s.releases` and `%(room)s.grab` "
               "pick a release by hand). Only when that room cannot bring "
               "it (it does not know the title, or its own list of releases "
               "does not offer this one): the same grab with \"inbox\": "
               "true fetches the release into the library's inbox, where no "
               "room shows it until `butler files.move` puts it into its "
               "library folder.")
WHAT = {"film": "a film", "series": "a series", "music": "music",
        "book": "a book"}
NO_PROTOCOL = ("Nothing was grabbed: the indexers room does not say whether "
               "this release is a Usenet post or a torrent, so no download "
               "client can take it. Another row of the search is the next "
               "thing to try.")
NO_SEEDERS = ("Nothing was grabbed: the indexer lists nobody who has this "
              "torrent (0 seeders), so it would stand still and end as a "
              "failed try. Take a row with seeders, or a Usenet row, which "
              "needs nobody.")
NOT_ASKED = ("Nothing was grabbed: the release would go to the %s client, "
             "and that one cannot be asked. ")
NO_CLIENT = ("Nothing was grabbed: the indexers room has no download client "
             "“%s” that is switched on and saves under the category %s. "
             "The user connects that client with its category in the "
             "indexers room's own page, and no errand changes a room's "
             "download clients: tell the user what is missing.")
STALE_RESULT = ("The indexers room no longer keeps that search result (it "
                "keeps one for half an hour): search with `butler "
                "indexers.search` and grab a row of the new list.")
NOT_GRABBED = ("The indexers room could not hand that release to the "
               "%(client)s client%(said)s. The indexer did not give the file "
               "or the client did not take it: `butler indexers.test` says "
               "whether the indexer works, %(look)s. Another row of the "
               "search is the next thing to try.")
LOOKS = {"Usenet": "`butler usenet.queue` whether the client has room",
         "torrent": "`butler torrents.transfer` whether the client is "
                    "connected"}
# the room failed at a grab and gave no reason of use (HTTP 500), then what
# a look at the download client showed (rooms/indexersgrab.py: _failed)
ROOM_FAILED = ("The indexers room failed at this grab (it answered HTTP "
               "500%(said)s). As a rule its indexer did not give the file "
               "just then, behind a guard page or a time limit, and that "
               "passes. ")
NONE_CAME = ("The %(client)s client was looked at afterwards and holds "
             "nothing that was not there before: this grab started no "
             "download, and no try is counted. Run "
             "the same grab once more in a minute. If it fails again, run "
             "the search again and grab the row from the new list, or take "
             "another row; `butler indexers.test` says whether the indexer "
             "works.")
NOT_SEEN = ("Whether anything reached the %(client)s client could not be "
            "told (it could not be asked, or it holds something new the "
            "butler cannot tell apart): look with %(shows)s before grabbing "
            "again, so that nothing is fetched twice.")
SHOWN = {"Usenet": "`butler usenet.queue`", "torrent": "`butler torrents.list`"}
NO_SPACE = ("Nothing was grabbed: that release is %s and the disk has %s "
            "free. The house pauses such downloads below %d GB free, so it "
            "could not finish. Pick a smaller release, or tell the user that "
            "space has to be freed first.")
TIGHT = ("The disk has %s free, and this download needs about twice its "
         "size (%s) at its end, while it is %s: it may stand still near the "
         "end until there is room.")
TWICE = {"usenet": "unpacked", "torrent": "copied into the inbox"}
HELD_INBOX = ("Nothing was grabbed again: the torrent client holds this very "
              "torrent already, in its category inbox. `%s` follows it.")
HELD_STORE = ("Nothing was grabbed: the torrent client holds this very "
              "torrent already, as the %(room)s room's download. `butler "
              "%(room)s.queue` shows it, and that room takes it into the "
              "library; the client cannot hold it a second time for the "
              "inbox.")
HELD_BY_HAND = ("Nothing was grabbed: the torrent client holds this very "
                "torrent already, outside the category inbox (it was added "
                "by hand, in the client's own page). `butler torrents.list` "
                "with \"show\": \"all\" shows it.")

# ---- one torrent in several rows, and one that was fetched before -------
#
# Several indexers list one torrent, often under another name, and a search
# gives each a row. The grab of "another" row can take the very same
# torrent again, one that was cancelled because nobody had it, so the rows
# say so (the stores' release lists say it too).

ONE_TORRENT = ("Rows with the same number in \"one_torrent\" are one and "
               "the same torrent, listed by more than one indexer (often "
               "under another name): a grab of either brings the same thing "
               "from the same people, and their seeders are not to be added "
               "up.")
BEFORE = ("A row with \"grabbed_before\" is a download that was fetched "
          "here before, whichever row or indexer it was taken from then: "
          "\"ended\" says how that went (arrived, stalled, in trouble, "
          "given up; not arrived: it was cancelled or taken out of its "
          "client; still followed: nobody has seen it arrive or fail yet, "
          "`butler pending` names the wait that looks). A grab takes it "
          "again; within two hours of its last try or check that counts as "
          "one more try of the same fetch.")
SAME_AGAIN = ("This is the very torrent that was grabbed here before (%s "
              "ago; it %s), whichever row it was taken from then: several "
              "indexers list one torrent, also under other names. The same "
              "people have it as then%s")
# which of the two holds is what indexersgrab._begun decides: a fetch last
# touched more than two hours ago is not continued
ONE_MORE_TRY = ", and this grab counts as one more try of the same fetch."
NEW_FETCH = ("; that fetch was last touched more than two hours ago, so "
             "this grab begins a new one.")
ENDED = {"done": "arrived", "stalled": "stalled", "trouble": "in trouble",
         "exhausted": "given up"}
FOLLOWED, NOT_ARRIVED = "still followed", "not arrived"
WENT = {"arrived": "arrived", "stalled": "stalled", "in trouble": "was in trouble",
        "given up": "was given up", NOT_ARRIVED: "did not arrive",
        FOLLOWED: "was not seen to arrive"}

# ---- the grab: where it went --------------------------------------------

SENT = {
    "manga": "Sent to the Usenet client under the category manga; it lands "
             "in the manga library, and the Read room shows it after its "
             "next scan.",
    "inbox": "Sent to the Usenet client under the category inbox; it lands "
             "in the library's inbox, which the Files room shows.",
    "torrent": "Sent to the torrent client under the category inbox; when "
               "it is complete the client copies it into the library's "
               "inbox, which the Files room shows.",
}
UNTOLD = (" The butler could not tell which job of the Usenet client it "
          "became (none was new, or more than one): `butler usenet.queue` "
          "(or usenet.history, when it is through already) shows it by its "
          "name with a handle in \"job\", and `butler indexers.wait` with "
          "that handle follows it.")
UNREAD = (" The butler could not tell which job of the Usenet client it "
          "became, because it cannot read the ids the client gives its jobs: "
          "`butler usenet.queue` (or usenet.history) shows it by its name, "
          "without a \"job\" handle, so indexers.wait cannot follow it. %s ")
SHOWS = {"manga": "`butler read.find` with words of the title and \"wait\": "
                  "true says when the Read room shows it.",
         "inbox": "`butler files.list '{\"path\": \"inbox\"}'` shows it "
                  "once it is there."}
UNTOLD_TORRENT = (" The butler could not tell which torrent it became (none "
                  "was new in the category inbox, or more than one): "
                  "`butler torrents.list` shows it by its name with a handle "
                  "in \"torrent\", and `butler indexers.wait` with that "
                  "handle follows it.")
CLIENT_PAUSED = ("The Usenet client is paused right now, so the download "
                 "does not start: `butler usenet.queue` says why.")

# ---- the wait: refusals -------------------------------------------------

ONE_OF = ("indexers.wait needs “job” (the handle of a Usenet download) or "
          "“torrent” (the handle of a torrent), one of the two; see `butler "
          "help indexers.wait`.")
STORES_OWN = ("That %(thing)s is the %(room)s room's download: `butler "
              "%(room)s.queue` shows it with its title's id, and `butler "
              "%(room)s.wait` follows it.")
GONE = ("The torrent client no longer holds that torrent, and the butler "
        "follows no fetch of it: it was cancelled or deleted there, or its "
        "store took it out. `butler torrents.list` with \"show\": \"all\" "
        "shows what the client holds now, and `butler files.list "
        "'{\"path\": \"inbox\"}'` what lies in the inbox.")
ARRIVED_BEFORE = ("That torrent arrived before: the butler saw it lie "
                  "complete in the library's inbox and took it out of the "
                  "torrent client, so nothing is left to wait for. `butler "
                  "files.list '{\"path\": \"inbox\"}'` shows what lies in "
                  "the inbox now (somebody may have moved it on since).")
JOB_GONE = ("The Usenet client no longer has that job, and the butler follows "
            "no fetch of it: it was cancelled or forgotten there. `butler "
            "usenet.queue` and `butler usenet.history` show what the client "
            "holds, and a row of `butler indexers.search` grabs it anew.")
# a check that finds its download gone is the fetch's last: its row leaves
# `butler pending`, and the sentence says so
LAST_CHECK = (" This was the last check of this fetch: the butler follows it "
              "no longer, and its row has left `butler pending`. Nothing "
              "more is needed; when it is still wanted, grab a row of "
              "`butler indexers.search` once more.")
NOT_A_GRAB = ("That torrent is not of the category inbox: it was added by "
              "hand and not by indexers.grab, so this wait does not follow "
              "it. `butler torrents.list` shows where it stands.")

# ---- the wait: what a check says ----------------------------------------

# a Usenet job, per verdict:state (core/tally.py); "done" is put in by
# rooms/indexersgrab.py, by where the job was saved
JOB = {
    "trouble:failed": "The download failed; \"why\" says how. `butler "
                      "usenet.retry` with the handle in \"job\" tries it "
                      "once more (worth it after a full disk, not for "
                      "missing articles); else grab another row of `butler "
                      "indexers.search`. Either way `butler usenet.forget` "
                      "with that handle takes the failed job out of the "
                      "client's list, with the pieces it left in the "
                      "client's own folder (nothing of the library, and "
                      "nothing anybody could use), and ends its row in "
                      "`butler pending`: do that, a failed job that stays "
                      "is listed there for three days.",
    "trouble:gone": "The Usenet client no longer has this job: it was "
                    "cancelled or forgotten. Nothing is on its way."
                    + LAST_CHECK,
    "stalled:paused": "It stays paused. `butler usenet.queue` says whether "
                      "the whole client is paused and why: a full disk is "
                      "the user's to free, a pause by hand ends with "
                      "`butler usenet.resume`.",
    "stalled:queued": "It waits in the Usenet client without starting. "
                      "`butler usenet.queue` shows what the client is busy "
                      "with; `butler usenet.priority` moves this job up.",
    "stalled:downloading": "The download does not move. `butler "
                           "usenet.cancel` with the handle in \"job\" ends "
                           "it; then grab another row of `butler "
                           "indexers.search`.",
    "stalled:unpacking": "It is downloaded, but the client has not finished "
                         "repairing and unpacking it. `butler usenet.queue` "
                         "shows whether the client is paused or the disk "
                         "full; `butler usenet.cancel` ends the job.",
    "stalled:waiting": "The client still holds the job back although its "
                       "few minutes of delay are long over. `butler "
                       "usenet.queue` shows whether the client is paused.",
}
DONE_MANGA = ("It is downloaded and unpacked into the manga library; "
              "\"path\" is its place there as the Files room names it (for "
              "files.list, and for files.delete should the user want it "
              "gone again). `butler read.find` with words of the title and "
              "\"wait\": true makes the Read room scan and says when it "
              "shows it; only then tell the user it is there." + ONE_MORE)
DONE_INBOX = ("It is downloaded and unpacked into the library's inbox; "
              "\"path\" is its place there as the Files room names it (for "
              "files.list and files.move, and for files.delete should the "
              "user want it gone again).")

# a torrent of the category inbox, per verdict:state
TORRENT = {
    "fine:paused": "It is stopped in the torrent client. The house's disk "
                   "guard stops downloading torrents while the disk has "
                   "less than " + str(shape.DISK_LOW_GB) + " GB free and "
                   "starts those again above " + str(shape.DISK_OK_GB) + " "
                   "GB; a torrent stopped by hand (torrents.stop, or in the "
                   "client's own page) stays stopped until `butler "
                   "torrents.start` with the handle in \"torrent\". Run "
                   "`%(again)s` again when it is to go on by itself.",
    "fine:moving": "It is complete, and the client is copying it into the "
                   "library's inbox. Run `%(again)s` again; it comes back "
                   "within %(next)s, or sooner when it lies there.",
    "fine:landed": "It lies complete in the library's inbox (\"path\"), but "
                   "the torrent client did not let the butler take the "
                   "torrent out just now, so it still seeds from there: "
                   "move nothing yet. Run `%(again)s` again: every look "
                   "tries once more.",
    "trouble:failed": "The torrent client reports an error for this torrent: "
                      "it cannot write its files, or they are missing (a "
                      "full disk does this: `butler usenet.queue` says how "
                      "much room the disk has). `butler torrents.recheck` "
                      "with the handle in \"torrent\" lets the client read "
                      "its files again; when it stays so, `butler "
                      "torrents.delete` takes it out (two calls) and "
                      "another row of `butler indexers.search` is the next "
                      "thing to try.",
    "trouble:gone": "The torrent client no longer holds this torrent: it "
                    "was cancelled or deleted there. Nothing is on its way."
                    + LAST_CHECK,
    "stalled:paused": "It stays stopped. Below " + str(shape.DISK_LOW_GB)
                      + " GB free the house's disk "
                      "guard holds every downloading torrent (`butler "
                      "usenet.queue` says how much room the disk has; that "
                      "is the user's to free); one stopped by hand starts "
                      "only with `butler torrents.start` with the handle in "
                      "\"torrent\".",
    "stalled:queued": "It waits in the torrent client without starting: the "
                      "client runs three downloads at a time. `butler "
                      "torrents.list` shows what it is busy with.",
    "stalled:getting_info": "Nobody the torrent client can reach has given "
                            "it this torrent's description, whatever number "
                            "of seeders the indexer listed. `butler "
                            "torrents.reannounce` with the handle in "
                            "\"torrent\" asks once more; when that does not "
                            "help, `butler torrents.cancel` ends it, and "
                            "another row of `butler indexers.search` (more "
                            "seeders, or a Usenet row, which needs nobody) "
                            "is the next thing to try.",
    "stalled:downloading": "The download does not move: it finds no peers, "
                           "or they give nothing. `butler "
                           "torrents.reannounce` with the handle in "
                           "\"torrent\" asks its trackers again (the butler "
                           "counts those); else `butler torrents.cancel` "
                           "ends it, and another row of `butler "
                           "indexers.search` is the next thing to try.",
    "stalled:checking": "The client is still reading this torrent's files. "
                        "`butler torrents.list` with \"show\": \"all\" shows "
                        "whether it gets on; `butler torrents.transfer` "
                        "says whether the client program was started anew.",
    "stalled:moving": "The torrent is complete, but the client does not "
                      "show it in the library's inbox: it is still copying "
                      "it there, could not (a full disk: `butler "
                      "usenet.queue` says how much room there is), or "
                      "saved it somewhere else. The butler leaves it in the "
                      "client, so nothing is lost: `butler torrents.list` "
                      "with \"show\": \"done\" shows it. Tell the user; the "
                      "client's own page says where it lies.",
    "stalled:landed": "It lies complete in the library's inbox (\"path\"), "
                      "and the torrent client keeps refusing to let the "
                      "butler take the torrent out, so it still seeds from "
                      "there. Its files are whole and can be opened where "
                      "they lie; moving them would break the torrent in the "
                      "client. `butler torrents.stop` with the handle in "
                      "\"torrent\" ends the seeding. Tell the user: the "
                      "client's own page removes the torrent (without its "
                      "files).",
}
# the butler has stopped following a torrent that the client still holds:
# the client goes on by itself, and somebody has to say so
GOES_ON = ("Stop following this here: %(why)s. The torrent client still "
           "holds the torrent and goes on with it by itself (one that is "
           "stopped: once it is started again), so it can still arrive: "
           "`butler torrents.list` shows where it stands, and takes "
           "it out of the client once it lies in the inbox (\"arrived\" "
           "then names its place). `butler torrents.cancel` with the handle "
           "in \"torrent\" ends it when it is to be given up. %(way)s")
TORRENT.update({"exhausted:" + state: GOES_ON for state in (
    "getting_info", "queued", "downloading", "paused", "checking", "moving")})
# A stalled torrent whose trackers were asked again and which is no
# further than it was then (rooms/torrentsasked.py: in_vain): the check
# does not name the reannounce as the step to take again, and "tried"
# lists it.
ASKED_IN_VAIN = {
    "stalled:getting_info": "Nobody the torrent client can reach has given "
                            "it this torrent's description, and asking once "
                            "more did not help (\"tried\" lists the "
                            "reannounce). `butler torrents.cancel` with the "
                            "handle in \"torrent\" ends it, and another row "
                            "of `butler indexers.search` (more seeders, or a "
                            "Usenet row, which needs nobody) is the next "
                            "thing to try.",
    "stalled:downloading": "The download still does not move: its trackers "
                           "were asked again (\"tried\" lists the "
                           "reannounce) and it has come no closer since, so "
                           "asking them once more is not the step now. "
                           "`butler torrents.cancel` with the handle in "
                           "\"torrent\" ends it, and another row of `butler "
                           "indexers.search` (more seeders, or a Usenet row, "
                           "which needs nobody) is the next thing to try.",
}
DONE_TORRENT = ("It is complete and lies in the library's inbox; \"path\" is "
                "its place there as the Files room names it (for files.list "
                "and files.move, and for files.delete should the user want "
                "it gone again). The butler took the torrent out of the "
                "torrent client and left its files: nothing seeds from the "
                "inbox, and moving the files breaks nothing.")
NO_PEERS = ("No data comes in right now: the torrent has found nobody who "
            "sends what it lacks, or it was started, announced or checked a "
            "moment ago (that ends by itself within a minute or two).")

# A search with the title's words, a quality and a source tag can find
# nothing, although every one of those words stands in the names of rows a
# search with fewer words lists. The butler passes the words on as they
# are; what they match is each indexer's own matter.
OWN_SEARCH = ("Each indexer searches in its own way and may pass over a row "
              "although every word stands in its name (a quality like 1080p "
              "or a source tag is such a word on some): search with the "
              "title's words alone and tell the rows apart by their names.")

# ---- an indexer that gave a search no answer ------------------------------

# The room pauses an indexer that failed, for a while that grows. The room
# answers a search that names such an indexer alone with a bare HTTP 400,
# and a search across all of them lists no row of it and says nothing of
# it. So a search reads the room's list of paused indexers when it is done.
NOTHING = ("The indexers found nothing for this. Other words can find more "
           "(the original title, fewer words, the number written another "
           "way); the same search will not. ")
NOTHING_OF_SOME = ("The indexers that answered found nothing for this. Other "
                   "words can find more (the original title, fewer words, "
                   "the number written another way). ")
NO_ANSWER = ("%s this search asks gave it no answer (\"no_answer\"): the "
             "room has paused %s after a failure, so what is listed here "
             "says nothing about what %s. The same search after "
             "\"failing_until\" asks %s again.")
NO_ANSWER_HOW = {True: ("One indexer", "it", "it holds", "it"),
                 False: ("%d indexers", "them", "they hold", "them")}
PAUSED_ONE = ("The indexers room has paused indexer %d after a failure%s "
              "(`butler indexers.status` shows it): a search that asks it "
              "alone does not run until then, and this says nothing about "
              "what it lists. Leave \"indexer\" out to ask the others now, "
              "or ask it again after that time.")
PAUSED_ALL = ("The indexers room has paused every indexer this search asks, "
              "after failures: nothing was searched, and this says nothing "
              "about what they list. `butler indexers.status` shows until "
              "when each is paused (\"failing_until\").")
OK_MEANS = (" \"ok\" says that an indexer answered that one request: a "
            "search can fail all the same, and the room then pauses the "
            "indexer for a while (\"failing_until\", here and in "
            "indexers.status).")

# ---- what to do with something that lies in the inbox, per kind ---------

# added to DONE_INBOX and DONE_TORRENT (the kinds of core/ways.py; "" for a
# release whose indexer does not say what it is)
THEN = {
    "": " No room of the house shows what lies in the inbox: tell the user "
        "where it is. The Files room is where the user opens it or moves "
        "it. Its indexer did not say what it is: when it is something a "
        "room shows, `butler files.move` puts it where that room reads "
        "(two calls): a comic or a manga into `manga/mangas/<Series>/`, a "
        "book (epub, pdf) into `books/<Author>/`, then `butler read.find` "
        "with \"wait\": true; `butler ways` names the rooms of the other "
        "kinds." + ONE_MORE,
    "audio book": " No room of the house plays an audio book: tell the "
                  "user that it lies in the inbox, where the Files room "
                  "shows it.",
    "magazine": " No room of the house shows a magazine by itself: tell the "
                "user that it lies in the inbox, where the Files room shows "
                "it. As a pdf or an epub it can be read in the Read room "
                "once `butler files.move` has put it into `books/` (two "
                "calls), when the user wants that.",
    "film": " The Watch room does not read the inbox: `butler files.move` "
            "the film's file into `movies/<Title (Year)>/` (two calls), "
            "then `butler watch.scan`. Tell the user that the Movies room "
            "does not know this film (`butler files.delete` takes it out "
            "again).",
    "series": " The Watch room does not read the inbox. When the series is "
              "in the Series room (`butler series.add`, with \"search\": "
              "false when nothing else is to be fetched): `butler "
              "series.import` with its \"id\" and this \"path\" lists the "
              "video files, and with one of them as \"file\", \"season\" "
              "and \"episode\" the room takes it in as that episode (two "
              "calls each): it then knows the file and no longer looks for "
              "the episode; `butler watch.has` with \"wait\": true says "
              "when it shows. For a series that room does not know: "
              "`butler files.move` "
              "the episodes into `tv/<Series>/Season <number>/` (two calls "
              "for each move), then `butler watch.scan`, and tell the user "
              "that the Series room does not know them (`butler "
              "files.delete` takes them out again).",
    # an album can be made the Music room's own from the inbox,
    # and one kind of file taken out of a folder in one errand
    "music": " The Listen room does not read the inbox. When its album is "
             "in the Music room (`butler music.add`, with \"search\": false "
             "when nothing else is to be fetched): `butler music.import` "
             "with the album's id as \"album\" and this \"path\" lists the "
             "audio files as the room matches them, and with \"all\": true "
             "the room takes the matched ones in as that album (two calls): "
             "it then knows them and no longer looks for the album. For "
             "music that room does not list, or files it did not match: "
             "`butler files.move` it into `music/<Artist>/<Album>` (two "
             "calls; with \"only\": \"mp3\" the files of that one kind "
             "alone, with \"rest\": \"delete\" what is left of the "
             "download goes too), then `butler listen.scan`; `butler "
             "listen.recent` shows under which names it stands (the room "
             "goes by the tags inside the files).",
    "book": " The Read room does not read the inbox: `butler files.move` "
            "the book's file (epub or pdf) into `books/<Author>/` (two "
            "calls), then `butler read.find` with words of the title and "
            "\"wait\": true says when the Read room shows it. The Books "
            "room does not know it.",
    "manga": " The Read room does not read the inbox: `butler files.move` "
             "it into `manga/mangas/<Series>/` (two calls), then `butler "
             "read.find` with words of the title and \"wait\": true says "
             "when the Read room shows it (it shows comic archives, pdf "
             "and epub). No store keeps it: `butler files.delete` takes it out "
             "again." + ONE_MORE,
}
