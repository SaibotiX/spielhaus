# rooms/butler/app/rooms/readwords.py — the sentences of the read room's
# errands (rooms/read.py, which passes them on): what a row with a gone
# file means, how a new title is waited for, why the room cannot delete,
# and the notes of a find that found a book under another name than the
# words asked. Only words: nothing here reads a row or talks to a room, and
# no sentence carries a title, a name or an address.
#
# The room's search finds a name only when the name holds everything asked
# in one piece (its own source: a "contains" on the series' names, on a
# chapter's title and on a file's path). A book's full title with its
# subtitle therefore misses a book the room lists under the short title,
# and finds only its file; BY_FILE says so, with SHORTER when the name the
# room uses is a part of the words asked and OTHER_NAME when it is not.
#
# A find matches a title, so it cannot wait for one more file of a title
# that is there already: the second issue of a comic would be "done" at
# once, before the room has seen it. With "file" a title counts as there
# only when the room lists that file in it; FIND (read.find's help),
# NO_FILE and FILE_WAIT say so.

GHOST = ("A row with \"file\": \"gone\" is a title the Read room lists "
         "although the Files room has none of its files any more: it "
         "cannot be read. The room leaves a library whose folder became "
         "empty out of every scan, so every title of it that was still "
         "listed then stays (one or several). `butler read.delete` with "
         "the row's \"id\" takes the entry off the room's list (two "
         "calls); no file is touched.")
# the wait a scan's note names: without "book", which only a book of the
# Books room has (a comic moved in by hand has no such id)
AGAIN = "butler read.find '{\"q\": \"<words of the title>\", \"wait\": true}'"
UNASKED = ("No store was asked whether the file is there: for a book, with "
           "\"book\" (the Books room's id, as books.status shows it) the "
           "butler asks the Books room first.")
NO_DELETE = ("The Read room cannot delete a file (it only reads the folders): "
             "books.delete deletes a book with its file, manga.delete "
             "downloaded chapters, files.delete a single file or folder. A "
             "title whose file is gone leaves the list at the room's next "
             "scan. Not so in a library whose folder has become empty: the "
             "room does not scan such a library, so every title of it that "
             "is still listed stays (not only the last one). Each such row "
             "says \"file\": \"gone\", and read.delete takes that entry "
             "off the list.")
INSIDE = ("The room's search has no series by these words, but a book: the "
          "Read room lists a book inside the series its file's own data "
          "names, as a chapter with the book's title. In each row \"title\" "
          "is that series (the name to look for in the Read room) and "
          "\"book\" the title the book has inside it.")
BY_FILE = ("The room's search has no series and no book by these words as a "
           "whole, only a file whose name on the disk carries them: its "
           "search finds a title only when the title holds everything asked "
           "in one piece, and the Read room lists a book under the series "
           "its file's own data names. %s In each row \"title\" is that "
           "series, the name to look for in the Read room, and \"book\" the "
           "title the book has inside it (its file's name when the room "
           "gives it none).")
SHORTER = ("Here that name is a part of these words: the room files the book "
           "under a shorter name than was asked for (without a subtitle, for "
           "instance).")
OTHER_NAME = "Here that is another name than these words."
FILES = ("The room's search finds files by these words (%d) but no title. So "
         "a file by them is in the room, and the room lists it under a name "
         "that does not hold these words in one piece (a shorter title, or "
         "the series its file's own data names). Search again with fewer "
         "words (the first ones of the title, without a subtitle); `butler "
         "read.recent` shows what the room added last.")
RECENT = ("`butler read.recent` (what the Read room added last: it lists a "
          "book under the series its file's own data names, which can be "
          "another name than the book's title)")
SHOWS = ("The Read room shows epub and pdf books (and comic archives and "
         "image folders for manga), so a book file of another kind (an "
         "e-book format of e-readers) is in the library folder but never "
         "shows here.")
# where the room reads (rooms/read/wire.sh)
READS = ("The Read room reads two places only: `books/` and, for manga and "
         "comics, `manga/mangas/<Series>/`. What lies elsewhere (under "
         "`manga/` beside `mangas/`, or in the inbox) never shows here: "
         "`butler files.move` puts it there (two calls).")

# -- read.find's help, and one more file of a title that is there --------

FIND = ("q: words of the title.",
        "wait: true when the title is new: if nothing matches, the room is "
        "asked to scan (once) and looked at every 5 seconds for up to 2 "
        "minutes. It waits only while nothing matches, so give words of the "
        "new title. No scan or loop of your own is needed. For one more file "
        "of a title that is there already, give \"file\" too: without it "
        "the title matches and the wait is over before the room saw the file.",
        "file: the name of one file (the last part of its path, as "
        "files.list shows it) of a title the room may list already: a "
        "further issue or volume of a series, or a file that was renamed. A "
        "title then counts as there only when the room lists a file by "
        "exactly this name in it, and \"wait\": true waits for that file. "
        "The answer says \"file_listed\" (true or false); the row of the "
        "title that has it says \"holds\": how the room lists the file "
        "(its number or \"special\", its pages, its size). Looked up in "
        "the first five titles the words find.",
        "book: the Books room's id of the book (books.status and a have hint "
        "give it). With it the butler first asks the Books room whether the "
        "file is in the library and of a kind this room shows; when it is "
        "not, the answer comes at once and names the next step, because "
        "waiting here cannot succeed.",
        "check (with wait): verdict done; fine (miss 1 of 2: run it once "
        "more); exhausted (the second miss: stop, look at what check.what_now "
        "names, read.recent among it, and tell the user); trouble (the Books "
        "room has no file this room can show). waited_seconds: how long it "
        "took.",
        "Rows: id, title, library (Books or Manga), format (epub, pdf, "
        "archive, images). Nothing found without wait: a note says what to do "
        "next. \"file\": \"gone\" on a row: the room lists the title "
        "although none of its files is on the disk any more (looked up for "
        "the first five rows); such a row does not count as there.",
        "A book under another name: the room lists a book inside the series "
        "its file's own data names, so a book can be there and not be a "
        "series of its own title. read.find finds it all the same (the wait "
        "counts it as there): the row is then that series with \"book\", "
        "the title the book has inside it, and a note says so. "
        "\"files_found\": how many of its files the room finds by these "
        "words when it has no series by them (its search finds a title only "
        "when the title holds everything asked in one piece: a full title "
        "with its subtitle misses a book the room lists under the short one). "
        "The butler then asks the room which series such a file belongs to "
        "and answers that series, with \"book\" (a note says so; the wait "
        "counts it as there). Only when the room does not say is there no row "
        "beside it: look at read.recent then.")
NOTHING = "shows nothing for these words"
# what the fetches that end in the Read room add to "then read.find with wait"
ONE_MORE = (" For a further issue or volume of a series the Read room lists "
            "already, give read.find \"file\" (the new file's name) too: "
            "the series alone matches before the room has seen the file.")
NO_FILE = "lists the title but no file by this name"
FILE_WAIT = (" For one more file of a title the room lists already (a further "
             "issue or volume, a renamed file) the title's own name proves "
             "nothing: `butler read.find` with \"q\", \"file\" (that "
             "file's name) and \"wait\": true waits until the room lists "
             "that very file.")
SCAN = ("The room scans every library now (it also watches the folders by "
        "itself). To wait for a new title, use `" + AGAIN + "` instead: it "
        "starts this scan itself and looks for up to two minutes. For a book "
        "of the Books room add \"book\" (that room's id of the book, as "
        "books.status shows it): the butler then asks that room first "
        "whether the file is there. A comic or a manga has no such id and "
        "needs none." + FILE_WAIT)
# the libraries by the folder each reads (rooms/read/wire.sh), and what a
# scan says of one whose folder is empty: the room leaves it out, so every
# title of it that is still listed stays, not only the last one
FOLDERS = (("Books", ("books",)), ("Manga", ("manga", "mangas")))
SKIPPED = (" The folder of the %s library is empty: the room leaves such a "
           "library out of every scan, this one too, so every title of it "
           "that is still listed stays, with its files gone (not only the "
           "last one). `butler read.find` shows such a title with \"file\": "
           "\"gone\" and `butler read.recent` lists what came in last; "
           "`butler read.delete` takes each off the list (two calls).")
LAST_SCAN = ("last_scan is when the room last finished a scan of the whole "
             "library. Right after read.scan it still shows the earlier time "
             "(the scan runs first), and a file the room took up by looking "
             "at one title's folder by itself does not move it: so it is no "
             "proof that a new file was seen or not. read.find with "
             "\"file\" is.")
