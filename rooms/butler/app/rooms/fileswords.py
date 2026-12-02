# rooms/butler/app/rooms/fileswords.py — sentences of the Files room's
# care errands (rooms/filescare.py and rooms/filespick.py, which pass them
# on): what a move says of the room that shows or does not show its
# target, and the words of files.move with "only" and "rest". Only words:
# nothing here reads a path or talks to a room, and no sentence carries a
# name of the library.

NOT_READ = ("The Read room does not read this place: of `manga/` it reads "
            "`manga/mangas/<Series>/` only, and what lies elsewhere under "
            "`manga/` never shows there, whatever scan runs. `butler "
            "files.move` it on into `manga/mangas/<Series>/` (two calls), "
            "then `butler read.scan`.")
NOT_READ_THEN = ("; the Read room does not read that place (of `manga/` only "
                 "`manga/mangas/<Series>/`): it will not show there")

# The Listen room reads the tags inside a music file and never its folder
# names: a moved download without tags is not found by its artist's name.
TAKE_UP = (" `butler series.import` with the series' \"id\" and this place "
           "as \"path\" makes the Series room take an episode up now (two "
           "calls for each file).")
BY_TAGS = (" It names music by the tags inside the files, not by the folders: "
           "files without tags (a download of the Tube room often has none) "
           "stand under their file names with an unknown artist and album, "
           "and `butler listen.recent` shows what came in last. No errand "
           "writes tags.")

# The Watch room's program skips a library folder that holds nothing (its
# guard against a disk that is gone), so the last title deleted stays listed.
EMPTIED = (" `%s/` holds nothing else now, and the Watch room skips a library "
           "folder that is empty: it goes on listing what was in it, whatever "
           "scan runs. `butler watch.find` with words of the title shows the "
           "entry, and `butler watch.delete` takes it out (its folder is "
           "gone, so only the entry goes).")

# A delete takes no more files than were counted, and the room deletes in
# its own order: when the folder held more than the listing showed, what is
# left can be a file that was counted, not only one that is hidden or new.
STILL_THERE = ("The room deleted no more than the %d files that were "
               "counted, and “path” is still there: it held more than was "
               "counted (files the listing does not show, whose names start "
               "with a dot, or new ones), so something of it is left, and "
               "not always those. `butler files.list` shows what it shows "
               "of that, and the same errand takes it; the user removes "
               "what the listing does not show in the Files room's own "
               "page.")

# ---- files.move with "only" and "rest" (rooms/filespick.py) ---------------

BAD_KIND = ("“only” of files.move is the ending of one kind of file, as "
            "\"mp3\" or \"flac\": letters and digits, at most ten. See "
            "`butler help files.move`.")
NEEDS_FOLDER = ("“only” of files.move takes the files of one kind out of a "
                "folder, and “from” is a file here. Leave “only” out to move "
                "the file itself.")
NONE_SUCH = ("No file whose name ends in “%s” lies directly in “from”: files "
             "in the folders below it are not taken. `butler files.list` "
             "shows what it holds.")
TOO_MANY = ("%d files of that kind lie in “from”: more than the %d one such "
            "move takes. Move the whole folder (leave “only” out), or the "
            "user does it in the Files room's own page.")
INSIDE_FROM = ("“to” of files.move lies inside “from”. With “only” the files "
               "go into a folder outside the one they are taken from.")
INSIDE_REST = ("“to” of files.move lies inside the folder that \"rest\": "
               "\"delete\" deletes after the move: what was moved would go "
               "with it. Name a place outside that folder.")
REST_WHERE = ("\"rest\": \"delete\" of files.move is for a download's folder "
              "in the library's inbox: “from” is a file or a folder inside "
              "such a folder, or with “only” that folder itself. Beside a "
              "file in another library folder lie a title's other files, and "
              "beside one in the inbox itself lie other downloads: `butler "
              "files.delete` (two calls) takes exactly what is named.")
ODD_NAMES = ("%d of the %d files of that kind have a name no errand sends (a "
             "backslash or a control character in it, a blank at its start "
             "or end, or longer than 255 bytes), so nothing was moved. The "
             "user moves such files in the Files room's own page; a move of "
             "the whole folder (without “only”) takes them along.")
BELOW = ("%s ending in “%s” lie in the folders below “from”. “only” takes the "
         "files that lie directly in “from”, and \"rest\": \"delete\" would "
         "delete those others with the rest: nothing was done. Take them "
         "out first (this errand with such a folder as “from”, without "
         "\"rest\"), or leave \"rest\" out here and delete what is left "
         "with `butler files.delete` once everything wanted is out (two "
         "calls).")
STAYS = "%s and %s directly in “from”; what the folders hold stays too"
TAKEN = ("%d of the %d files have names that are taken in “to” already. A "
         "move never overwrites: name another folder, or take those in “to” "
         "away first. `butler files.list` shows what “to” holds.")
A_FILE_THERE = ("Part %d of “to” is a file, where a folder is needed. A move "
                "never overwrites one: name another folder.")
THEN_ONLY = ("these files are moved into “to”, each under its own name; "
             "everything else in “from” stays where it is, and nothing is "
             "overwritten")
THEN_ONLY_REST = ("these files are moved into “to”, each under its own name; "
                  "nothing is overwritten. What is left of “from” is the "
                  "next row")
THEN_REST = ("after the move it is deleted from the disk with everything "
             "that is left in it (what the first row moves is not counted "
             "here); nothing brings it back")
# a rest that counts no file is deleted with a limit of one: the room takes
# no limit of none (rooms/filescare.py: _send_delete)
THEN_REST_EMPTY = ("after the move the folder itself is deleted: it holds no "
                   "file the listing shows then. A file the listing does not "
                   "show (a name starting with a dot) goes with it, one at "
                   "most; nothing brings it back")
PARTLY = ("%d of the %d files are at the new place: the files room %s, and "
          "nothing was sent after that. The others are still in “from”: "
          "`butler files.list` shows both folders, and the same errand once "
          "more takes them (it begins with a new first call).")
PARTLY_UNSURE = ("%d of the %d files are at the new place right now: the "
                 "files room %s in time and may still be at it; nothing was "
                 "sent after that. Look with `butler files.list` at both "
                 "folders before anything else, and do not send this call "
                 "again. What is still in “from” then, the same errand takes "
                 "(it begins with a new first call).")
NOT_ARRIVED = ("The room said yes, but “to” does not show everything that "
               "was to move. `butler files.list` shows both folders; tell the "
               "user what they hold.")
REST_KEPT = (" Nothing was deleted: the rest of the folder goes only after "
             "everything has arrived.")
REST_GONE = " What was left of the folder it came from is deleted."
REST_STAYS = (" The room deleted no more than the %d files that were counted "
              "for the rest, and the folder is still there: it held more "
              "than was counted (files the listing does not show, whose "
              "names start with a dot, or new ones), so something of it is "
              "left, and not always those. `butler files.list` shows what "
              "it shows of that, and `butler files.delete` takes it (two "
              "calls); the user removes what the listing does not show in "
              "the Files room's own page.")
REST_REFUSED = (" The move is done, but the files room did not delete the "
                "rest of the folder. `butler files.list` shows it, and "
                "`butler files.delete` takes it (two calls).")
REST_UNSURE = (" The move is done. The files room did not answer the delete "
               "of the rest in time and may still be at it: the folder was "
               "still there a moment ago. Look with `butler files.list` "
               "before anything else, and do not send this call again; what "
               "is still there then, `butler files.delete` takes (two "
               "calls).")

# the two arguments in the help of files.move
HELP_ONLY = ("only: of a folder, the files of one kind alone, by the ending "
             "of their names. \"from\": \"inbox/An Album\", \"to\": "
             "\"music/An Artist/An Album\", \"only\": \"mp3\" moves every "
             "mp3 file that lies directly in “from” into the folder “to”, "
             "each under its own name; that folder may be there already, and "
             "a name that is taken in it stops the errand before anything "
             "moves. Everything else stays where it is. One \"would\" and "
             "one confirm for all of them, up to 500 files.")
HELP_REST = ("rest: \"delete\" also deletes, in the same errand, what is "
             "left of the folder the moved things lay in: one track of an "
             "album kept and the album's folder gone (\"from\": the track, "
             "\"to\": its new path), or with “only” everything else in "
             "“from”, the folders below it with all they hold included "
             "(refused while files of the asked kind lie in those: “only” "
             "would leave them, and the rest would take them). \"would\" "
             "then has a second row that counts what goes, and it goes only "
             "after everything has arrived. Only when the user wants the "
             "rest gone, and only for a download's folder inside the inbox; "
             "anywhere else files.delete takes exactly what is named.")
