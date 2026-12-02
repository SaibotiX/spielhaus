# rooms/butler/app/rooms/bookswords.py — the sentences of the books room's
# pick (rooms/bookspick.py) and of what follows from it: why a release is
# not plainly the book, the note after the butler picked one or none, the
# hint that sends a reader to the list instead of into another search, and
# the lines of a release list's note. Only words: nothing here reads a row
# or talks to a room, and no sentence carries a title, a name or an address
# (a marker word named in one comes from the pick's own fixed list).

# why a row is not plainly the book ("not_plain" in a release list)
NO_NAME = "it has no name"
NO_TITLE = "its name does not hold the book's title"
NO_AUTHOR = "its name does not hold the author's surname"
# the room takes an author's name from its own source, which may write it
# as another language does
NO_AUTHOR_NOTE = (" Some of these names hold the book's title and not the "
                  "author's surname as the room files the author (\"by\" in "
                  "`butler books.status`). When the releases write that name "
                  "another way (another language's spelling), the butler's "
                  "check misses every one of them: read the names, and "
                  "`butler books.grab` takes the row that is this book.")
ALSO_DID = ("the room files the author as \"%(filed)s\"; books.find showed "
            "\"%(found)s\": a release may give the author's name either way")
ALSO_LISTED = (" The room files this book's author under another spelling "
               "than books.find showed (\"%s\"): a release that gives the "
               "author's name that way names the author too.")
MARKED = "its name says \"%s\", which marks another kind of thing than the book"
MANY = "its name has more than two other words"
NUMBERED = ("its name carries a number that is no year (another volume or an "
            "issue of a series is numbered like this)")
TRANSLATED = "its name says \"%s\", another language than the book's"
SOME_LANGUAGE = ("its name says \"%s\", a language, and the room names no "
                 "language for the book (it may be a translation)")
LONGER = ("its name gives the title with %s more (a sequel, a parody or "
          "another volume is named like this)")
SLIGHT = ("its name has other words, and the book's title is so short (a "
          "number, a word of one or two letters) that it may stand in a name "
          "as something else (a year, a volume of another work)")
LONG_NAME = "its name is longer than 300 characters, which no release of a book is"
NO_FORMAT = ("its name does not say epub or pdf (a wide search also brings "
             "audio books and comics, which often name no format)")
OTHER_LANGUAGE = "it is marked as another language than the book's"

NOT_PLAIN = ("The indexers offer releases of this book, but none that is "
             "plainly this book, so nothing was grabbed. To be taken by the "
             "butler a name must hold the book's title and the author's "
             "surname, have no word that marks another kind of thing (a "
             "summary, a study, a collection, a retelling, a comic), no "
             "number that is no year, no word for a language that is not "
             "plainly the book's, no other word standing "
             "with the title itself and at most two other words apart from "
             "it; anything else may be another work. Searching again finds the "
             "same rows and only spends a try. `butler books.releases` "
             "lists them, each with \"not_plain\" (why) and \"other_words\": "
             "read the names, and `butler books.grab` takes the one that is "
             "this book (a true release whose name adds a subtitle or a "
             "series is among them). When none is, tell the user.")
UNSEEDED = ("The only releases that are plainly this book are torrents "
            "nobody seeds (the indexers list them with 0 seeders), so nothing "
            "was grabbed: such a download would stand at nothing for ever. "
            "`butler books.releases` lists every row with its seeders; a row "
            "that is the book and has seeders, or comes from Usenet, is taken "
            "with `butler books.grab`. Searching again right now finds the "
            "same rows and only spends a try.")
BY_HAND = ("Nothing is on its way, and the butler takes none of the releases "
           "on offer by itself (the \"note\" of the last search said why). "
           "`butler books.releases` lists them and `butler books.grab` "
           "takes the one that is this book; searching once more would find "
           "the same rows and only spend one of the fetch's tries.")
BY_HAND_CHECK = ("Nothing is on its way, and the butler takes none of the "
                 "releases on offer by itself. `butler books.releases` lists "
                 "them with the reason; `butler books.grab` takes the one "
                 "that is this book, then run `%(again)s`. When none is this "
                 "book, tell the user and stop.")
SHOWN_GONE = ("The indexers offer this book in a format the Read room can "
              "show, but every such release was passed over with \"skip\" or "
              "is blocklisted, so nothing was grabbed. `butler "
              "books.releases` lists them; `butler books.blocklist` shows the "
              "blocked ones.")
PICKED = ("The butler picked this release by its name; \"did\" names it. If "
          "it is another work than the book: `butler books.retry` with "
          "\"force\": true takes it out, blocklists it and grabs the next "
          "one; `butler books.stop` with \"block\": true takes it out and "
          "blocklists it without grabbing another; and `books.retry` with "
          "\"skip\": [handles from `books.releases`] passes single releases "
          "over without blocklisting them.")
FLAGGED = (" Look at it now: its name has %s that %s neither the book's "
           "title nor its author's name (another volume, a translation or "
           "another work can look like this).")

# the notes of a search that grabbed nothing (rooms/booksparts.py passes them on)
NOTHING = ("The indexers offer nothing for this book right now, by Usenet or "
           "by torrent (the room asked them with the author's name and the "
           "title, the butler with the title alone), so nothing was grabbed. "
           "Another search now finds the same nothing and only spends one of "
           "the fetch's five tries: do not run `butler books.retry` again now. "
           "Tell the user that nobody offers the book at the moment. "
           "(`butler indexers.search` with \"kind\": \"books\" and words of "
           "your own, another spelling or the original title, shows whether "
           "they have it under another name.) It stays wanted in the room, "
           "which does not search for it by itself: a `books.retry` on "
           "another day asks the indexers again.")
NOTHING_UNSURE = ("The room's own search (with the author's name and the "
                  "title) found nothing for this book, and the butler's second "
                  "search, with the title alone, was not answered just now: "
                  "whether the indexers offer the book is not known. `butler "
                  "books.releases` asks both once more; `butler books.retry` "
                  "does too and grabs what is plainly the book (one of the "
                  "fetch's tries).")
HAD_BEFORE = ("The room would not take the releases the butler picked: it has "
              "had them before (in its list, or imported once). `butler "
              "books.releases` lists what is on offer and `books.grab` takes "
              "one by hand; the room's own words then say why not.")
ONLY_UNSHOWN = ("The indexers offer this book only as %s, which the Read room "
                "cannot show (it shows epub and pdf), so nothing was grabbed. "
                "`butler books.releases` lists them; grab one with "
                "`books.grab` only when the user wants the file anyway.")
NONE_APPROVED = ("The indexers offer releases of this book, but the room "
                 "approves none that is not blocklisted (or passed over "
                 "with \"skip\"), so nothing was grabbed. `butler "
                 "books.releases` shows them with the room's reason.")
# after a search that found nothing at all (no answer names the retry,
# which would find the same nothing)
NOTHING_LISTED = ("The indexers offer nothing for this book right now, by "
                  "Usenet or by torrent: the room asked them with the "
                  "author's name and the title, the butler with the title "
                  "alone. `butler books.retry` would find the same nothing "
                  "and only spend one of the fetch's tries: tell the user "
                  "that nobody offers the book at the moment. (`butler "
                  "indexers.search` with \"kind\": \"books\" and words of "
                  "your own, another spelling or the original title, shows "
                  "whether they have it under another name.) It stays wanted "
                  "in the room, which does not search for it by itself; a "
                  "`books.retry` on another day asks the indexers again.")
NOTHING_HINT = ("Nothing is on its way: the last search, less than two hours "
                "ago, found that the indexers offer nothing for this book. "
                "`butler books.retry` now would find the same and only spend "
                "a try. Tell the user that nobody offers the book at the "
                "moment; it stays wanted in the room, and a `books.retry` on "
                "another day asks the indexers again.")
NOTHING_CHECK = ("Nothing is on its way, and the last search found that the "
                 "indexers offer nothing for this book. Do not search again "
                 "now (`butler books.retry` would find the same and only "
                 "spend a try) and do not wait again (a wait finds the same "
                 "and only ends the fetch). Tell the user that nobody offers "
                 "the book at the moment; it stays wanted in the room, and a "
                 "`books.retry` on another day asks the indexers again.")

# one way only (rooms/bookskept.py)
NOT_SEARCHED_DID = "nothing searched, as asked (\"search\": false)"
NOT_SEARCHED = ("Nothing was searched, as asked, and the room does not search "
                "for this book by itself. `butler books.releases` (with "
                "\"via\": \"usenet\" or \"torrent\" for one way) shows what "
                "the indexers offer and `books.grab` takes a row; `butler "
                "books.retry` with \"via\" has the butler pick among that "
                "way's rows (\"any\": among both).")
NOT_SEARCHED_CHECK = ("Nothing is on its way: this book was wanted without a "
                      "search (\"search\": false), and the room does not "
                      "search for it by itself. `butler books.releases` "
                      "(with \"via\" for one way) lists what the indexers "
                      "offer and `butler books.grab` takes a row, or `butler "
                      "books.retry` with \"via\" has the butler pick. Then "
                      "run `%(again)s`.")
NAME_WAY = ("This book was wanted without a search (books.add with "
            "\"search\": false), so the butler picks no release for it until "
            "it is told from which way: give books.retry \"via\": "
            "\"usenet\", \"torrent\" or \"any\" (both ways), or take a row "
            "yourself with `butler books.releases` and `butler books.grab`. "
            "Nothing was changed.")
ONE_WAY = (" Only the %(via)s rows were looked at: this book is fetched by "
           "that way alone (\"via\", named when it was wanted or at a "
           "retry). `butler books.retry` with \"via\": \"any\" picks among "
           "both ways, when the user agrees to that.")
ONE_WAY_NOTHING = ("The indexers offer nothing for this book by %(via)s right "
                   "now, so nothing was grabbed: it is fetched by that way "
                   "alone (\"via\"). The other way (%(other)s) has "
                   "%(count)d. Tell the user that; with the user's word "
                   "`butler books.retry` with \"via\": \"any\" picks among "
                   "both ways, and without it a `books.retry` on another day "
                   "asks again by %(via)s.")
ONE_WAY_HINT = ("Nothing is on its way: the last search, less than two hours "
                "ago, found no release of this book by %(via)s, the one way "
                "it is fetched by (\"via\"), while the other way "
                "(%(other)s) had some. `butler books.retry` now would find "
                "the same and only spend a try. Tell the user that; with "
                "the user's word `butler books.retry` with \"via\": "
                "\"any\" picks among both ways, and without it a "
                "`books.retry` on another day asks again by %(via)s.")
ONE_WAY_CHECK = ("Nothing is on its way, and the last search found no release "
                 "of this book by %(via)s, the one way it is fetched by "
                 "(\"via\"), while the other way (%(other)s) had some. Do "
                 "not search again now (`butler books.retry` would find the "
                 "same and only spend a try) and do not wait again (a wait "
                 "finds the same and only ends the fetch). Tell the user "
                 "that; with the user's word `butler books.retry` with "
                 "\"via\": \"any\" picks among both ways, and without it "
                 "a `books.retry` on another day asks again by %(via)s.")
RETRY_WAY = (" (This book was wanted with \"search\": false and no way has "
             "been named for it: `books.retry` picks for it only with "
             "\"via\": \"usenet\", \"torrent\" or \"any\".)")
NO_WAY_DID = ("nothing searched: this book was wanted with \"search\": false "
              "and no way has been named for it since (\"via\": "
              "\"usenet\", \"torrent\" or \"any\", here or at "
              "books.retry)")
OTHER_CALL = ("nothing grabbed by this call: a download of this book came "
              "into the room's list while it searched (another call was "
              "faster)")
ONE_WAY_LISTED = (" This book is fetched by %s alone (\"via\", named when it "
                  "was wanted or at a retry): the butler's own pick takes no "
                  "row of the other way; `books.grab` takes any row by hand.")
ONE_WAY_DID = "looked at the %s rows only: the way this book is fetched by"
# How the check's sentence about a torrent whose description nobody has
# ends (rooms/booksroom.py: SAYS): with the other way, or, for a book that
# keeps to torrents, without it (rooms/bookskept.py: says): the sentence
# never sends the reader of a torrents-only book to a Usenet row, the way
# the user ruled out.
ANY_ROW = " (a Usenet row needs nobody to have it)."
TORRENTS_ALONE = (". This book is fetched by torrents alone (\"via\", named "
                  "when it was wanted or at a retry): the retry picks another "
                  "torrent, and no Usenet row is taken for it without the "
                  "user's word (`butler books.retry` with \"via\": \"any\" "
                  "then picks among both ways).")
SHARED = ("its download stays in the download client: another download in "
          "the room's list is the very same one, and goes on")

LOST = ("A download of this book was ended in the download client itself "
        "(torrents.cancel, usenet.cancel, or in the client's own page) and "
        "is lost: nothing is on its way, though the room still lists it. "
        "`butler books.retry` takes it out of the room's list, blocklists "
        "nothing and grabs another release; `butler books.stop` only takes "
        "it out.")
TOOK_LOST = "took out a download that was ended in the download client itself"

WIDE_LEFT = (" The butler's second search (under the book's short title, "
             "or its title alone) found %d more "
             "rows that the room has not judged (\"wide\" in `butler "
             "books.releases`). The butler takes such a row by itself only "
             "when its name is plainly the book and says epub or pdf: read "
             "them there, and `butler books.grab` takes the one that is the "
             "book.")

# the lines a release list adds to its note
CUT = (" Only the first %d of the %d rows are listed: the ones the room "
       "approves and whose name is plainly this book first.")
WIDE_NOTE = (" A row with \"wide\": true comes from the butler's second "
             "search: under the book's short title when the title has a "
             "subtitle (the room searches with the whole title and misses "
             "the releases that are named without it), or under the title "
             "alone when the room's own search, which asks with the "
             "author's name in front, found nothing. The room has not "
             "judged such a row, so its "
             "\"ok\" is the butler's own word, by the rule of its own "
             "pick: the name is plainly this book, says epub or pdf and is "
             "not marked as another language. A wide search also brings "
             "audio books and comics: \"not_plain\" says what speaks "
             "against a row. Take one that is not ok with `butler "
             "books.grab` only when its name and its size are the book's "
             "(an e-book is seldom larger than some tens of MB; hundreds "
             "of MB are sound or pictures).")
WORDS_NOTE = (" \"other_words\" counts the words of a release's name that are "
              "neither the book's title nor its author's name (formats, "
              "years and edition words left out; a number, a volume and "
              "another language are counted). \"not_plain\" says why the "
              "butler would not take a row by itself: read its title before "
              "grabbing it. A row with \"other_words\" and no \"not_plain\" "
              "is one the butler would take when no plainer row is left (its "
              "other words stand apart from the title, like a publisher in "
              "brackets): read its name too.")
SEEDERS_NOTE = (" The \"seeders\" of a torrent row are what the indexers room "
                "lists for a release of the same name (the books room does "
                "not pass them on); a torrent row without \"seeders\" could "
                "not be matched there, so nothing is known about it.")
SEEDERS_NONE = (" No torrent row has \"seeders\": the indexers room did not "
                "answer in time, or lists none of these releases by its name, "
                "so nothing is known about them. The next `butler "
                "books.releases` asks it again.")

# a failed download the room still lists for a book that has its file
HAD = ("The books room will not take this release: %s. A release it imported "
       "once is taken again by the butler when the book has no file now; "
       "this one it cannot take again (it is in the room's list, or the "
       "book has a file). `butler books.status` shows what the room has of "
       "this book, `butler books.releases` what else is on offer.")
STILL_LISTED = ("A failed download of this book is still in the room's list "
                "(`butler books.queue` shows it as stuck); `butler "
                "books.stop` takes it out.")


def worded(count):
    """The note that goes with a release the butler picked, whose name has
    `count` other words."""
    if not count:
        return PICKED
    return PICKED + FLAGGED % (("one word", "is") if count == 1
                               else ("%d words" % count, "are"))
