# rooms/butler/app/rooms/musicimportwords.py — sentences of music.import
# (rooms/musicimport.py, which passes them on; rooms/musiccare.py takes
# its help from here): the import of a finished download, and of an album
# that lies in the library's inbox ("path").
# Only words: nothing here reads a row or talks to a room, and no sentence
# carries a name.

FILES = ("These are the audio files of this album's finished downloads; "
         "\"matched\" says whether the room knows which track a file is, "
         "\"problems\" why it did not take one by itself.")
NO_FILE = ("No finished download of this album holds an audio file the room "
           "has matched to one of its tracks.")
LISTED = ("`butler music.import` with \"album\" and \"all\": true puts every "
          "matched file into the library as this album; with one of these as "
          "\"file\", that one. \"problems\" is why the room did not take a "
          "file by itself. A file that is not matched cannot be imported "
          "here. \"replaces\": the track has a file already, which the "
          "imported one replaces (then it takes two calls).")
NO_FILE_THEN = (" `butler music.status` shows what is on its way; `butler "
                "music.retry` with \"force\": true drops a download that "
                "cannot be used and searches again. An album that lies in "
                "the library's inbox is listed with \"path\".")
NO_MATCH = ("The room has not matched that to a track of this album, and the "
            "butler does not guess which track a file is. `butler "
            "music.retry` with \"force\": true drops the download and "
            "searches again; the user can match it by hand in the room's "
            "own page.")
OTHER = ("That handle is not a file listed for this album; list the files "
         "again with `butler music.import`.")
ONE_OF = ("music.import takes “file” (one of the handles a list gave) "
          "alone, or “all” (with “path” for an album in the inbox): not "
          "“file” beside one of those. See `butler help music.import`.")

# ---- an album that lies in the inbox ---------------------------------------

AT_PLACE = ("These are the audio files in that folder as the music room "
            "matches them, asked for this album's artist: \"matched\" says "
            "that it takes a file for a track of this album, \"track\" for "
            "which, and \"problems\" what it holds against the file (it "
            "would not take such a file by itself; an import by hand takes "
            "a matched one all the same). `butler music.import` with "
            "\"album\", this \"path\" and \"all\": true shows what would "
            "happen, file by file, and gives a \"confirm\" handle; the same "
            "call with it makes the room take every matched file in as "
            "this album. A file that is not matched is not taken and stays "
            "where it is.")
# what the room does with files moved into its folder by hand is said as
# rooms/keepers.py says it (BY_HAND_MUSIC): it reads its folder by itself
MOVE_THEM = (" `butler files.move` puts them into `music/<Artist>/<Album>` "
             "as they are (two calls): the Listen room plays them there. The "
             "Music room reads its folder by itself and takes up what it can "
             "match to a track then; a song of an artist it does not list "
             "brings that artist in with no album wanted.")
NONE_MATCHED = ("The music room matched none of the audio files in that "
                "folder to a track of this album: \"problems\" says what it "
                "holds against each (the tags inside the files name another "
                "album, or none). The butler does not guess which track a "
                "file is, so nothing of them can be taken in here; the user "
                "can match them by hand in the room's own page." + MOVE_THEM)
# one file, by its handle, while others in its folder may well be matched
NOT_THIS = ("The music room has not matched this file to a track of this "
            "album (its row in the list says what it holds against it), and "
            "the butler does not guess which track a file is: this one is "
            "not taken in here. `butler music.import` with \"album\" and "
            "\"path\" lists the folder again; \"all\": true takes what is "
            "matched. The user can match a file by hand in the room's own "
            "page.")
FILE_GONE = ("The music room no longer shows that file in its folder: it was "
             "taken in or moved since it was listed. `butler music.import` "
             "with \"album\" and \"path\" lists what lies there now.")
NOTHING_THERE = ("The music room sees no audio file in that folder. `butler "
                 "files.list` shows what lies there; \"path\" is written as "
                 "that errand shows it, and names a folder: for one file, "
                 "name the folder it lies in and take the file by its handle "
                 "in the list.")
ONLY_INBOX = ("“path” of music.import is a folder in the library's inbox: "
              "only an album that lies there is taken in by hand. What lies "
              "under music/ the room reads by itself at its next look at its "
              "folder. `butler files.move` brings a folder into the inbox "
              "(two calls).")
ITSELF = ("“path” of music.import names a folder inside the library's "
          "inbox, never the inbox itself: `butler files.list` with \"inbox\" "
          "as \"path\" shows what lies in it, and a folder of those is named "
          "here. Songs that lie in the inbox with no folder of their own "
          "are first moved into one there (`butler files.move`, two calls).")
THEN = ("the music room moves these files into the artist's folder under its "
        "own names for them and lists them as tracks of this album; they "
        "leave the place they lie in now. What it did not match, and what is "
        "no music (a picture, a list), stays there")
THEN_PROBLEMS = ("; a file with \"problems\" is one the room would not have "
                 "taken by itself, and it is taken all the same, as the track "
                 "\"becomes\" names")
THEN_OVER = "; the files those tracks have now are deleted"
THEN_REPLACE = ("; every file the album has now is deleted, also that of a "
                "track that gets no new one")
TAKEN = ("The room takes the files in now: `butler music.status` with this "
         "album shows its tracks with their files within a minute or two, "
         "and `butler listen.find` with words of the album and \"wait\": "
         "true says when the Listen room shows it. The room stops looking "
         "for an album that has its files. What it did not take is still at "
         "the place: `butler files.list` shows it, and `butler files.delete` "
         "takes it out (two calls).")

# ---- the help (rooms/musiccare.py) -----------------------------------------

HELP_PATH = ("path: a folder in the library's inbox (as files.list shows "
             "it) whose audio files are to become this album: for an album "
             "that came through the inbox because no search of the room "
             "finds it (its releases bear another name of the artist), once "
             "the album is in the room (music.add, with \"search\": false "
             "when nothing is to be fetched). Alone it lists the files as "
             "the room matches them to tracks of this album; with \"all\": "
             "true the room takes every matched file in and moves it into "
             "the artist's folder under its own name (with one handle as "
             "\"file\", without \"path\": that one). That always takes two "
             "calls, and the first names every file with the track it "
             "becomes; it counts against the hour like a move in the Files "
             "room, and is no try of the fetch's five. A file the room did "
             "not match is not taken.")
