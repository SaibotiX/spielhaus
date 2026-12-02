# rooms/butler/app/rooms/mangawords.py — the sentences and the help of the
# manga room's errands (rooms/manga.py and rooms/mangacare.py, which pass
# them on). Only words: nothing here reads a row or talks to a room, and no
# sentence carries a title, a name or an address.

from core import tally

# The room keeps its mark on a downloaded chapter when the file is gone,
# so the count is held against the folder.
NOT_THERE = ("The room counts downloaded chapters (the first number of "
             "\"chapters\"), but its folder `manga/mangas/` holds nothing: "
             "they were deleted behind the room's back or never written, "
             "and the room does not notice by itself. `butler manga.delete` "
             "with such a manga's id asks the room to take its mark off (two "
             "calls); `butler manga.fetch` downloads the chapters again.")
NO_SUCH = ("The manga room has nothing with that id; `butler manga.library` "
           "and `manga.find` give the ids.")
REFUSES = ("The manga room does not let the butler in: it signed in afresh "
           "and the room still answers \"unauthorized\" to this. The room's "
           "login or its rights were changed; on the server `bin/spielhaus up "
           "manga` and then `bin/spielhaus up butler` set them up again. "
           "Tell the user.")
NOT_STARTED = ("The chapters are in the queue, but the room did not confirm "
               "that its downloader runs; the wait says so when it does not.")

# -- a long list of chapters --------------------------

FROM = ("“from” of manga.chapters must be a chapter number (the \"number\" of "
        "a row), and it cannot stand beside “last”; see `butler help "
        "manga.chapters`.")
# "the number after the last row" would skip rows: two uploads of one
# chapter share a number, and a chapter 199.5 lies before 200. So the list
# goes on from the last row's own number.
MORE = ("The list is cut at 200 rows. \"from\": %s (the number of the last "
        "row shown) lists on from there: that row comes again, and with it "
        "every other row of its number. \"last\": 20 shows the newest 20.")
MORE_UNNUMBERED = ("The list is cut at 200 rows, and what is left are "
                   "chapters whose source gives them no number, which "
                   "\"from\" cannot name: \"last\" (1 to 200) shows the "
                   "newest so many.")

# -- taking a manga off the list ----------------------

OFF = "It is off the room's list."
STAY = (" Its %d downloaded chapters stay in the library and the Read room "
        "goes on showing them (`butler manga.delete` deletes them).")
NONE_STAY = (" None of its chapters is downloaded, so nothing of it lies in "
             "the library.")
MAY_STAY = (" Chapters of it that are downloaded stay in the library and the "
            "Read room goes on showing them (`butler manga.delete` deletes "
            "them); the room did not say just now whether there are any.")

# -- why a chapter fails ------------------------------

SOURCE_REFUSED = ("Its source did not give this chapter's pages just now; "
                  "\"said\" is what the room passed on of that (a locked or "
                  "paid chapter, a site that refuses the house, a chapter "
                  "its source took down, a source that is down: the words "
                  "tell which, as far as they go). A download of it fails "
                  "the same way. Another source of the room may have the "
                  "manga (`butler manga.sources`, `butler manga.find`).")
SOURCE_LISTS = ("Its source lists %d pages for this chapter: the source "
                "answers and gives the chapter out. A download that failed "
                "all the same broke at the pictures themselves (their host "
                "refused one or was too slow), which the room does not "
                "tell. One more `butler manga.fetch` of it is worth a try; "
                "it is counted.")
SOURCE_EMPTY = ("Its source answered with no page at all for this chapter: "
                "there is nothing to download (a chapter that is announced "
                "and not out yet, or one its source locks without saying "
                "so).")
THERE = (" The chapter is downloaded: the room answered from its own copy, "
         "which says nothing of the source.")
# the room's own no is not its source's: a question the room does not
# know is never told as "its source did not give"
ROOM_REFUSED = ("The room itself did not take this question, so the "
                "chapter's source was not asked: \"said\" is the room's own "
                "word for that, and it says nothing of the chapter or of its "
                "source. When the same comes again, tell the user: the "
                "butler's question may not fit the room's version.")

# -- the help of each errand -----------------------------------------------------

SOURCES_HELP = ("Rows: source (the number manga.find takes), name, lang.",)
FIND_HELP = ("source: the number from manga.sources; q: words of the title.",
             "Rows: id (for manga.want, manga.chapters, manga.fetch), title, "
             "in_library.")
WANT_HELP = ("id: from manga.find. manga.unwant takes it off the list again.",)
CHAPTERS_HELP = ("Rows: chapter (the number manga.fetch takes in "
                 "\"chapters\"), name, number, downloaded. Up to 200 rows, "
                 "from the first chapter on; count and downloaded are "
                 "totals of the whole manga.",
                 "from: a chapter number (a row's \"number\"): the rows from "
                 "that number on, for a manga with more chapters than one "
                 "answer shows (\"more\" says how many were cut; the note "
                 "names the number to go on from). last: 1 to "
                 "200: the newest so many. One of the two, or neither. A "
                 "chapter its source gives no number is listed only without "
                 "\"from\".")
FETCH_HELP = ("chapters: \"missing\" (every chapter not downloaded yet; the "
              "default) or a list of up to 500 chapter values from "
              "manga.chapters.",
              "queued: how many were put in the queue now. A chapter that is "
              "downloaded or in the queue already is left alone "
              "(already_there, already_queued).",
              "retried: how many of them had failed three times and were put "
              "in line once more. Such a fetch is counted: after five the "
              "wait's check says exhausted.")
WAIT_HELP = ("chapters: the same value manga.fetch got (the fetch's answer "
             "names the whole command); left out, every chapter of the manga "
             "is followed.",
             "States: have, downloading, queued (ahead: how many downloads "
             "are before them), stopped (the room's downloader does not "
             "run), failed (the room gave up on chapters after three tries), "
             "not_queued. have, failed and the other counts say how many "
             "chapters stand where.",
             tally.TEN,
             "check.verdict: done (run the hint's command), fine (run the "
             "same wait again), slow, stalled or trouble (take the step "
             "check.what_now and the hint name), exhausted (stop; "
             "check.what_now says what is left to do).",
             "A manga has one fetch. A wait that names only chapters which "
             "are there already, while others of the manga are still in the "
             "queue, is a look and no check of that fetch: its check says "
             "done with \"counted\": false, also_queued says how many are "
             "still on their way, and what_now names the wait for those.",
             "dropped: how many chapters of the fetch the room no longer "
             "lists (its source took them out, or put new ones in their "
             "place). The note says it once; the fetch goes on with the "
             "others, and its row in `butler pending` names only those.",
             "A failed chapter: the room's queue gives no reason. manga.why "
             "asks the chapter's source once and says what it answers.",
             "minutes: 1 to 9, only when a check of another length is "
             "wanted. No shell loop and no sleep is needed.")
QUEUE_HELP = ("Rows: id (the manga's), title, chapter (the number manga.fetch "
              "and manga.cancel take), name, state (queued, downloading, "
              "failed), percent, tries.",
              "failed: the room tried that chapter three times and keeps it "
              "in the queue until manga.cancel takes it out. It gives no "
              "reason: manga.why asks the chapter's source.")
LIBRARY_HELP = ("q: only titles containing this.",
                "Rows: id, title, chapters (\"downloaded/total\"); up to 80, "
                "count is how many matched.")
WHY_HELP = ("id: the manga's; chapter: one chapter value from manga.chapters "
            "or manga.queue.",
            "The room's queue says that a chapter failed and never why. This "
            "errand asks the chapter's source, through the room, for the "
            "list of its pages, once. source: \"refused\" with \"said\" (the "
            "room's own words for what its source answered), \"answers\" "
            "with \"pages\" (how many the source lists), or \"not_asked\" "
            "with \"said\" (the room itself did not take the question: "
            "nothing is known of the source). A site's name or address in "
            "the room's words is shown as \"(a host)\" or \"(an "
            "address)\". in_queue: where the chapter stands in the room's "
            "queue, when it is there.",
            "It downloads no picture and changes nothing in the library. A "
            "source that answers with pages while the download fails leaves "
            "the pictures' own host as the cause, which the room does not "
            "tell.")
DELETE_HELP = ("chapters: a list of up to 500 chapter values from "
               "manga.chapters, or \"downloaded\" (every downloaded chapter "
               "of the manga; the default).",
               "The first call answers \"would\" and a \"confirm\" handle "
               "and does nothing. \"would\": how many chapters, the first "
               "and the last by number, and what lies on the disk for them: "
               "\"files\" (each chapter's file with its size, the first "
               "twelve), \"size\" (of all of them) and \"folder\" (the "
               "manga's folder, as files.list takes it). The room names a "
               "chapter's file itself: when the butler cannot tell which "
               "file is a chapter's, files_found says how many it found and "
               "folder_holds what the whole folder holds; folder_unsure says "
               "so when the same title lies there from two sources and the "
               "room did not say which is this one's. Check \"would\" "
               "against what the user asked for, then run the same errand "
               "with \"confirm\" added. It cannot be undone: the house has "
               "no backup.",
               "The manga stays on the room's list (manga.unwant takes it "
               "off). The Read room drops the chapters at its next scan.")
